"""Gerçek web araması. Kaynaklar sırayla denenir:

1) Gemini'nin Google Arama bağlantısı (grounding). Ücretsiz API anahtarında kapalıdır (429); bir kez
   kapalı olduğu görülünce oturum boyunca atlanır. Faturalandırma açılırsa kendiliğinden çalışır.
2) Tavily (yapay zekâ ajanları için arama API'si) — .env'de TAVILY_API_KEY varsa. Ücretsiz katman ayda 1000 arama.
3) Anahtarsız, otomatik kullanıma açık kaynaklar: Google Haberler RSS + Vikipedi API'si.
Bulunan kaynaklardan cevabı Gemini yazar. Döviz/kripto için ayrıca kur_bilgisi aracı vardır.

Yedek beyin (Groq) modunda Gemini hiç kullanılmaz: Google araması atlanır, Tavily ya da Haberler + Vikipedi
kaynakları kısaltılıp araç sonucu olarak döndürülür, cevabı Groq kendisi yazar.
"""
import html
import logging
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlparse

import httpx
from google import genai
from google.genai import types

from .. import config, durum, kartlar
from ..onay import Hata
from . import tcmb as tcmb_mod

KIMLIK = {"User-Agent": "Lotus/1.0 (kisisel sesli asistan; https://github.com/)", "Accept-Language": "tr-TR,tr;q=0.9"}
CEVAP_KURALI = ("Türkçe, kısa ve net cevap ver (en fazla 4 cümle; cevap sesli okunacak: markdown, liste, link "
                "kullanma). Sayı/fiyat/skor varsa ne zamana ait olduğunu söyle. Kaynaklarda cevap yoksa "
                "uydurma; bulamadığını ve ne bulduğunu kısaca söyle.")
YEDEK_KAYNAK_SINIRI = 900  # yedek modda Groq'a giden kaynak metni (dakikalık jeton sınırı küçük: 8000 TPM)
TAVILY_ANAHTARI = config.TAVILY_API_KEY

KRIPTO = {"bitcoin": "bitcoin", "btc": "bitcoin", "ethereum": "ethereum", "eth": "ethereum", "solana": "solana",
          "sol": "solana", "dogecoin": "dogecoin", "doge": "dogecoin", "xrp": "ripple", "ripple": "ripple",
          "bnb": "binancecoin", "tether": "tether", "usdt": "tether"}
DOVIZ_ADLARI = {"dolar": "USD", "usd": "USD", "euro": "EUR", "avro": "EUR", "eur": "EUR", "sterlin": "GBP",
                "pound": "GBP", "gbp": "GBP", "tl": "TRY", "lira": "TRY", "try": "TRY", "yen": "JPY",
                "frank": "CHF", "ruble": "RUB", "yuan": "CNY", "manat": "AZN"}


def _temiz(metin: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", metin or ""))).strip()


def haber_ara(sorgu: str, adet: int = 8) -> list:
    """Google Haberler RSS: [(başlık, kaynak, tarih, bağlantı)]."""
    url = f"https://news.google.com/rss/search?q={quote(sorgu)}&hl=tr&gl=TR&ceid=TR:tr"
    yanit = httpx.get(url, headers=KIMLIK, timeout=10, follow_redirects=True)
    yanit.raise_for_status()
    sonuc = []
    for oge in ET.fromstring(yanit.content).iter("item"):
        baslik = _temiz(oge.findtext("title"))
        kaynak = _temiz(oge.findtext("source")) or ""
        try:
            tarih = parsedate_to_datetime(oge.findtext("pubDate")).astimezone().strftime("%d.%m.%Y %H:%M")
        except (TypeError, ValueError):
            tarih = ""
        sonuc.append((baslik, kaynak, tarih, (oge.findtext("link") or "").strip()))
        if len(sonuc) >= adet:
            break
    return sonuc


def _json_ya_da_bos(yanit) -> dict:
    """Vikipedi yanıtı JSON değilse (boş gövde, HTML hata/bakım sayfası, 4xx/5xx) boş sözlük: "sonuç yok" sayılır,
    JSONDecodeError log'u kirletmez ve öbür dil yine denenir."""
    if not (200 <= getattr(yanit, "status_code", 200) < 300):
        return {}
    try:
        veri = yanit.json()
    except ValueError:
        return {}
    return veri if isinstance(veri, dict) else {}


def vikipedi(sorgu: str, dil: str = "tr") -> tuple | None:
    """Vikipedi'de en uygun maddenin (başlık, özet, bağlantı); bulunamazsa ya da yanıt okunamazsa None."""
    api = f"https://{dil}.wikipedia.org/w/api.php"
    ara = _json_ya_da_bos(httpx.get(api, params={"action": "query", "list": "search", "srsearch": sorgu,
                                                 "format": "json", "srlimit": 1}, headers=KIMLIK, timeout=8))
    bulunan = (ara.get("query") or {}).get("search") or []
    if not bulunan or not isinstance(bulunan[0], dict) or not bulunan[0].get("title"):
        return None
    baslik = bulunan[0]["title"]
    ozet = _json_ya_da_bos(httpx.get(f"https://{dil}.wikipedia.org/api/rest_v1/page/summary/{quote(baslik, safe='')}",
                                     headers=KIMLIK, timeout=8, follow_redirects=True))
    if not ozet.get("extract"):
        return None
    baglanti = (ozet.get("content_urls") or {}).get("desktop", {}).get("page") \
        or f"https://{dil}.wikipedia.org/wiki/{quote(baslik.replace(' ', '_'))}"
    return baslik, (ozet.get("extract") or "")[:2500], baglanti


def tavily(sorgu: str) -> list:
    yanit = httpx.post("https://api.tavily.com/search", timeout=15, json={
        "api_key": TAVILY_ANAHTARI, "query": sorgu, "max_results": 5, "search_depth": "basic"})
    yanit.raise_for_status()
    return [(r.get("title", ""), r.get("url", ""), (r.get("content") or "")[:1500]) for r in yanit.json().get("results", [])]


def _kur_karti(ad: str, kripto_id: str | None, b_kod: str | None, h_kod: str, deger: float,
               degisim: float | None, kaynak: str) -> None:
    """Kur kartını son 7 günün grafiğiyle birlikte HUD'a gönderir (arka planda çalışır)."""
    seri = []
    try:
        if kripto_id:
            fiyatlar = httpx.get(f"https://api.coingecko.com/api/v3/coins/{kripto_id}/market_chart", headers=KIMLIK,
                                 params={"vs_currency": h_kod.lower(), "days": 7}, timeout=8).json()["prices"]
            seri = [p for _, p in fiyatlar[::max(1, len(fiyatlar) // 48)]]
        else:
            from datetime import timedelta
            bas = (datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d")
            oranlar = httpx.get(f"https://api.frankfurter.dev/v1/{bas}..", params={"base": b_kod, "symbols": h_kod},
                                timeout=8, follow_redirects=True).json()["rates"]
            seri = [oranlar[g][h_kod] for g in sorted(oranlar)]
            if len(seri) >= 2:
                degisim = (seri[-1] / seri[0] - 1) * 100
                kaynak += f" · {len(seri)} iş günü"
    except Exception as e:
        logging.warning("Kur grafiği alınamadı: %s", e)
    kartlar.goster("kur", ad=ad, birim=(b_kod or ad.upper()), hedef=h_kod, deger=deger, degisim=degisim,
                   seri=seri, kaynak=kaynak)


def _tl_bicim(x: float) -> str:
    """Türkçe sayı: 51,1107 / 1.234,5678 / 0,019566."""
    metin = f"{x:,.4f}" if x >= 1 else f"{x:.6f}"
    return metin.replace(",", "X").replace(".", ",").replace("X", ".")


def _tcmb_karti(tcmb, ad: str, b_kod: str, h_kod: str, tur: str, deger: float, tarih) -> None:
    """TCMB kur kartı: son 7 iş gününün grafiği TCMB arşivinden (tatiller atlanır). Arka planda çalışır."""
    yabanci = h_kod if b_kod == "TRY" else b_kod
    seri = []
    try:
        for b in tcmb.son_gunler(7):
            d = b.deger(yabanci, tur)
            if d:
                seri.append(1 / d if b_kod == "TRY" else d)
    except tcmb_mod.TcmbHatasi as e:
        logging.warning("TCMB kur grafiği alınamadı: %s", e)
    degisim = (seri[-1] / seri[0] - 1) * 100 if len(seri) >= 2 else None
    kaynak = f"TCMB · {tarih:%d.%m.%Y} · {tcmb_mod.TURLER[tur][1]}" + (f" · {len(seri)} iş günü" if len(seri) >= 2 else "")
    kartlar.goster("kur", ad=ad, birim=b_kod, hedef=h_kod, deger=deger, degisim=degisim, seri=seri, kaynak=kaynak)


def _tcmb_cevabi(tcmb, birim: str, b_kod: str, h_kod: str, tur: str):
    """TCMB'den TL karşılığı: (cevap metni, None) ya da (None, ECB'ye düşme nedeni)."""
    yabanci = h_kod if b_kod == "TRY" else b_kod
    try:
        bulten, ulasim_notu = tcmb.sor()
    except tcmb_mod.TcmbHatasi as e:
        logging.warning("TCMB: %s", e)
        return None, "Merkez Bankası'na (TCMB) şu an ulaşılamadı"
    notlar = [ulasim_notu] if ulasim_notu else []
    deger = bulten.deger(yabanci, tur)
    if deger is None and tur.startswith("efektif_"):
        doviz = "doviz_" + tur.split("_", 1)[1]
        if bulten.deger(yabanci, doviz) is not None:
            notlar.append(f"TCMB {yabanci} için efektif (banknot) kur yayımlamıyor, {tcmb_mod.TURLER[doviz][1]} "
                          "kuru verildi; bunu söyle.")
            tur, deger = doviz, bulten.deger(yabanci, doviz)
    if deger is None:
        if yabanci in bulten.kurlar:
            return None, f"Merkez Bankası (TCMB) {yabanci} için {tcmb_mod.TURLER[tur][1]} kuru yayımlamıyor"
        return None, f"{yabanci} Merkez Bankası (TCMB) listesinde yok"
    oran = 1 / deger if b_kod == "TRY" else deger
    tur_adi = tcmb_mod.TURLER[tur][1]
    satir = f"1 {b_kod} = {_tl_bicim(oran)} {h_kod}"
    birim_sayisi = bulten.kurlar[yabanci]["birim"]
    if birim_sayisi > 1 and b_kod != "TRY":
        satir += f" ({birim_sayisi} {b_kod} = {_tl_bicim(deger * birim_sayisi)} {h_kod})"
    ifade = tcmb_mod.tarih_ifadesi(bulten.tarih, tcmb.bugun())
    if ifade and ulasim_notu:
        notlar.append(f"Cevapta mutlaka söyle: '{ifade} Merkez Bankası kuruna göre'.")
    if ifade and not ulasim_notu:
        notlar.insert(0, "Bugün için yayımlanmış kur yok (TCMB sadece iş günlerinde, günde bir kez yayımlar; hafta "
                         f"sonu, tatil ya da henüz yayımlanmadı). Cevapta mutlaka söyle: '{ifade} Merkez Bankası "
                         "kuruna göre'.")
    notlar.append("Bu, Merkez Bankası'nın günde bir kez yayımladığı gösterge kurdur, anlık piyasa kuru değildir; "
                  "kullanıcı 'şu an', 'anlık' dediyse ya da sorarsa bunu kısaca söyle.")
    kartlar.arkada(_tcmb_karti, tcmb, birim, b_kod, h_kod, tur, oran, bulten.tarih)
    return f"{satir} (TCMB {tur_adi} kuru, {bulten.tarih:%d.%m.%Y}). " + " ".join(notlar), None


TCMB = None  # araclar()'ın kurduğu Tcmb (main.py arka plan indirmesini bununla başlatır)


def araclar(tcmb=None) -> list:
    """tcmb: tcmb.Tcmb yerine (testlerde sahte veriyle)."""
    global TCMB
    tcmb = TCMB = tcmb or tcmb_mod.Tcmb()
    istemci_ = []  # Gemini istemcisi ilk kullanımda kurulur: anahtarsız/Groq'la çalışırken hiç kurulmaz
    google_acik = [True]

    def istemci():
        if not istemci_:
            istemci_.append(genai.Client(api_key=config.GEMINI_API_KEY))
        return istemci_[0]

    def gemini_yok() -> bool:
        """Gemini kullanılamaz: yedek beyin (Groq) cevap veriyor ya da Gemini anahtarı hiç yok."""
        return durum.yedek_aktif or not config.GEMINI_API_KEY

    def _yaz(soru: str, kaynak_metni: str) -> str:
        if gemini_yok():  # Gemini'siz: kaynakları (kısaltılmış) cevabı yazacak olan Groq'a ver
            kaynak = " ".join(kaynak_metni.split())
            return ("Bu kaynaklara dayanarak 1-3 cümleyle cevap ver, uydurma; sayı/skor varsa tarihini söyle:\n"
                    + (kaynak[:YEDEK_KAYNAK_SINIRI] + ("…" if len(kaynak) > YEDEK_KAYNAK_SINIRI else "")))
        yanit = istemci().models.generate_content(
            model=config.GEMINI_MODEL,
            contents=(f"Bugünün tarihi: {datetime.now():%d.%m.%Y %H:%M}. Kullanıcının sorusu: {soru}\n\n"
                      "Aşağıdaki güncel kaynaklara dayanarak cevapla. " + CEVAP_KURALI + "\n\n" + kaynak_metni),
            config=types.GenerateContentConfig(temperature=0.2))
        return (yanit.text or "").strip()

    def _google(soru: str):
        yanit = istemci().models.generate_content(
            model=config.ARAMA_MODEL,
            contents=f"Bugünün tarihi: {datetime.now():%d.%m.%Y %H:%M}. Soru: {soru}\nGoogle'da ara. {CEVAP_KURALI}",
            config=types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())], temperature=0.3))
        kaynaklar = []  # [(ad, bağlantı)]
        try:
            for parca in yanit.candidates[0].grounding_metadata.grounding_chunks or []:
                ad = parca.web.title or urlparse(parca.web.uri).netloc
                if ad and ad not in (k for k, _ in kaynaklar):
                    kaynaklar.append((ad, parca.web.uri))
        except (AttributeError, IndexError, TypeError):
            pass
        return (yanit.text or "").strip(), kaynaklar

    def _acik_kaynaklar(soru: str, anahtar: str):
        parcalar, kaynaklar = [], []
        try:
            haberler = haber_ara(anahtar)
            if haberler:
                parcalar.append("Güncel haber başlıkları (Google Haberler):\n" + "\n".join(
                    f"- [{t}] {b} ({k})" for b, k, t, _ in haberler))
                # Kartta sadece aranan kelimeleri içeren haberler gösterilsin (RSS bazen ilgisiz sonuç da döndürür)
                kelimeler = [w for w in re.findall(r"\w+", anahtar.lower()) if len(w) >= 3]
                puan = lambda b: sum(w in b.lower() for w in kelimeler)
                ilgili = sorted((h for h in haberler if puan(h[0])), key=lambda h: -puan(h[0]))
                kaynaklar += [(f"{k}: {b}" if k else b, u) for b, k, _, u in ilgili[:3]]
        except Exception as e:
            logging.warning("Haber araması: %s", e)
        try:
            madde = vikipedi(anahtar) or vikipedi(anahtar, "en")
            if madde:
                parcalar.append(f"Vikipedi - {madde[0]}:\n{madde[1]}")
                kaynaklar.append((f"Vikipedi: {madde[0]}", madde[2]))
        except Exception as e:
            logging.warning("Vikipedi araması: %s", e)
        if not parcalar:
            return "", []
        return _yaz(soru, "\n\n".join(parcalar)), kaynaklar

    def internette_ara(soru: str, anahtar_kelimeler: str) -> str:
        """İnternette arar ve güncel cevabı döndürür. Güncel ya da bilmediğin her şey için kullan:
        haberler, maç skorları, yeni çıkan oyunlar/güncellemeler/filmler, bir kişinin/şirketin son durumu,
        olaylar, 'X nedir/kimdir' gibi araştırma soruları. (Döviz/kripto fiyatı için kur_bilgisi kullan.)
        soru: kullanıcının sorusu, açık ve tam cümle (ör. 'Galatasaray'ın son maçı kaç kaç bitti?').
        anahtar_kelimeler: arama motoruna yazılacak 2-5 kelime (ör. 'Galatasaray maç skoru')."""
        anahtar = anahtar_kelimeler.strip() or soru
        metin, kaynaklar = "", []
        if google_acik[0] and not gemini_yok():
            try:
                metin, kaynaklar = _google(soru)
            except Exception as e:
                if any(k in str(e) for k in ("429", "RESOURCE_EXHAUSTED", "403", "PERMISSION")):
                    google_acik[0] = False  # ücretsiz anahtarda Google araması yok; bu oturumda tekrar deneme
                else:
                    logging.warning("Google araması: %s", e)
        if not metin and TAVILY_ANAHTARI:
            try:
                sonuclar = tavily(anahtar)
                if sonuclar:
                    metin = _yaz(soru, "Web arama sonuçları:\n" + "\n\n".join(
                        f"[{i + 1}] {b} ({urlparse(u).netloc})\n{c}" for i, (b, u, c) in enumerate(sonuclar)))
                    kaynaklar = [(b or urlparse(u).netloc.removeprefix("www."), u) for b, u, _ in sonuclar[:4]]
            except Exception as e:
                logging.warning("Tavily araması: %s", e)
        if not metin:
            try:
                metin, kaynaklar = _acik_kaynaklar(soru, anahtar)
            except Exception as e:
                return Hata(f"İnternet araması yapılamadı: {e}")
        if not metin:
            return Hata("Aramada bir sonuç bulunamadı.")
        ozet = metin
        if gemini_yok():  # metin kaynakların kendisi; kartta okunur bir özet olsun
            ozet = "Kaynaklar yedek beyne (Groq) verildi; cevap sesli okunuyor."
        kartlar.goster("arama", soru=soru, ozet=ozet,
                       kaynaklar=[{"ad": a, "url": u} for a, u in kaynaklar[:4] if u.startswith("http")])
        adlar = list(dict.fromkeys(a.split(":")[0] for a, _ in kaynaklar))
        return metin + (f"\n(Kaynaklar: {', '.join(adlar[:4])})" if adlar else "")

    def kur_bilgisi(birim: str, hedef: str, tur: str = "satış") -> str:
        """Döviz kuru ya da kripto para fiyatı. birim: 'dolar', 'euro', 'sterlin', 'yen', 'bitcoin'...
        hedef: genellikle 'TL' (ya da 'dolar'). tur: kullanıcı 'alış', 'efektif' ya da 'banknot' dediyse onu yaz
        ('alış', 'satış', 'efektif satış', 'efektif alış'); demediyse 'satış'.
        TL karşılıkları Merkez Bankası'nın (TCMB) iş günlerinde günde bir kez yayımladığı kurdur, anlık piyasa
        kuru değildir. TCMB'de olmayan para birimleri ve TL'siz çiftler Avrupa Merkez Bankası'ndan gelir."""
        b, h = birim.strip().lower(), (hedef.strip().lower() or "tl")
        h_kod = DOVIZ_ADLARI.get(h, h.upper())
        try:
            if b in KRIPTO:
                kimlik = KRIPTO[b]
                veri = httpx.get("https://api.coingecko.com/api/v3/simple/price", headers=KIMLIK, timeout=8,
                                 params={"ids": kimlik, "vs_currencies": h_kod.lower(),
                                         "include_24hr_change": "true"}).json()[kimlik]
                fiyat, degisim = veri[h_kod.lower()], veri.get(f"{h_kod.lower()}_24h_change")
                kartlar.arkada(_kur_karti, birim, kimlik, None, h_kod, fiyat, degisim, "CoinGecko · 24 saat")
                return (f"1 {birim} = {fiyat:,.2f} {h_kod}".replace(",", "X").replace(".", ",").replace("X", ".")
                        + (f", son 24 saatte yüzde {degisim:+.1f}" if degisim is not None else "")
                        + f" (CoinGecko, {datetime.now():%H:%M})")
            b_kod = DOVIZ_ADLARI.get(b, b.upper())
            if b_kod == h_kod:
                return Hata("Aynı para birimi.")
            neden = ""
            if "TRY" in (b_kod, h_kod):
                cevap, neden = _tcmb_cevabi(tcmb, birim, b_kod, h_kod, tcmb_mod.tur_sec(tur))
                if cevap:
                    return cevap
            veri = httpx.get("https://api.frankfurter.dev/v1/latest", params={"base": b_kod, "symbols": h_kod},
                             timeout=8, follow_redirects=True).json()
            if "rates" not in veri or h_kod not in veri["rates"]:
                return Hata(f"{birim} → {hedef} kuru bulunamadı.")
            oran = veri["rates"][h_kod]
            kartlar.arkada(_kur_karti, birim, None, b_kod, h_kod, oran, None,
                           f"Avrupa Merkez Bankası · {veri.get('date', '')}")
            return (f"1 {b_kod} = {oran:.4f} {h_kod}".replace(".", ",")
                    + f" (Avrupa Merkez Bankası, {veri.get('date', '')} günü kuru)"
                    + (f". {neden}; bu yüzden Avrupa Merkez Bankası kuru verildi, bunu kullanıcıya söyle."
                       if neden else ""))
        except (httpx.HTTPError, KeyError, ValueError) as e:
            return Hata(f"Kur bilgisi alınamadı: {e}")

    return [internette_ara, kur_bilgisi]
