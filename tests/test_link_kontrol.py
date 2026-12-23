"""Link/SMS güvenlik kontrolü (lotus/yetenekler/link_kontrol.py).

Ağ her zaman taklit: liste indirmesi sahte istemciyle, Gemini sahte istemciyle. Gerçek pano okunmaz (pano_oku
verilir), gerçek ekran yakalanmaz. Önbellek tmp_path altında.
"""
import io
import json
import time
import logging
import re
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from lotus import config, durum, kartlar
from lotus.onay import RED_MESAJI, Hata
from lotus.yetenekler import gorme
from lotus.yetenekler import link_kontrol as lk
from test_hizlanma import _internet_yok  # noqa: F401  (asyncio'nun yerel soketine izin, dış ağ kapalı)


# ---------------------------------------------------------------- yardımcılar

class SahteYanit:
    def __init__(self, veri, kod=200):
        self.status_code, self._veri = kod, veri

    def json(self):
        return self._veri


class SahteIstemci:
    """Liste API'sinin taklidi. kayitlar: [{"url":..., "desc":..., "date":...}]; sayfa boyu küçük tutulabilir."""

    def __init__(self, kayitlar=(), sayfa_boyu=None, hata=None, kod=200):
        self.kayitlar, self.sayfa_boyu, self.hata, self.kod = list(kayitlar), sayfa_boyu, hata, kod
        self.istekler = []

    def get(self, url, params=None):
        self.istekler.append((url, dict(params or {})))
        if self.hata:
            raise self.hata
        kayitlar = self.kayitlar
        if params and params.get("date_gte"):
            kayitlar = [k for k in kayitlar if k["date"][:10] >= params["date_gte"]]
        boy = self.sayfa_boyu or max(1, len(kayitlar))
        sayfa = int(params.get("page", 1))
        parca = kayitlar[(sayfa - 1) * boy: sayfa * boy]
        return SahteYanit({"totalCount": len(kayitlar), "count": len(parca), "models": parca, "page": sayfa - 1,
                           "pageCount": max(1, -(-len(kayitlar) // boy))}, self.kod)

    def close(self):
        pass


def kayit(url, desc="PH", date="2026-12-20 10:00:00.1"):
    return {"id": 1, "url": url, "type": "domain", "desc": desc, "source": "SB", "date": date,
            "criticality_level": 4, "connectiontype": "PH"}


class Saat:
    def __init__(self, t=datetime(2026, 12, 21, 12, 0)):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def liste(tmp_path, monkeypatch):
    """Dolu, güncel liste (tmp_path altında). Genel USOM nesnesi de bu olur."""
    monkeypatch.setattr(lk, "SAYFA_ARASI", 0)
    istemci = SahteIstemci([kayit("ptt-kargo-teslimat.xyz", "BP"), kayit("kotu.example.com/giris", "PH"),
                            kayit("185.12.33.4", "CA"), kayit("zararli-alan.net", "MD")])
    l = lk.UsomListesi(tmp_path / "usom", istemci=istemci, simdi=Saat())
    l.guncelle()
    monkeypatch.setattr(lk, "USOM", l)
    return l


@pytest.fixture
def bos_liste(tmp_path, monkeypatch):
    """Hiç indirilmemiş ve indirilemeyen liste."""
    monkeypatch.setattr(lk, "SAYFA_ARASI", 0)
    l = lk.UsomListesi(tmp_path / "usom_bos", istemci=SahteIstemci(hata=OSError("ağ yok")), simdi=Saat())
    monkeypatch.setattr(lk, "USOM", l)
    return l


@pytest.fixture
def analizsiz(monkeypatch):
    """Gemini yok (testlerde zaten anahtar yok): metin analizi yapılmaz."""
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    return None


class SahteGemini:
    def __init__(self, cevap=None, hata=None):
        self.cevap = cevap if cevap is not None else {"risk": "dusuk"}
        self.hata = hata
        self.gonderilen = []
        self.models = self

    def generate_content(self, model=None, contents=None, config=None):
        self.gonderilen.append(contents)
        if self.hata:
            raise self.hata
        metin = self.cevap if isinstance(self.cevap, str) else json.dumps(self.cevap)
        return SimpleNamespace(text=metin)


@pytest.fixture
def gemini(monkeypatch):
    """Gemini anahtarı var gibi; istemci sahte (gerçek istek yok)."""
    sahte = SahteGemini()
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-anahtari-degil")
    monkeypatch.setattr(durum, "yedek_aktif", False)
    monkeypatch.setattr(durum, "gemini_beklemede", lambda: False)
    monkeypatch.setattr(lk, "_istemci", [sahte])
    return sahte


def yerel(url):
    linkler = lk.linkleri_bul(url)
    assert linkler, f"link bulunamadı: {url}"
    return lk.yerel_kontrol(linkler[0])


def nedenler(url):
    return " / ".join(m for _, m in yerel(url).nedenler)


# ---------------------------------------------------------------- gerçek kurum adresleri şüpheli çıkmaz

RESMI_ADRESLER = [
    "https://www.turkiye.gov.tr/", "https://giris.turkiye.gov.tr/Giris/gir", "turkiye.gov.tr",
    "https://gonderitakip.ptt.gov.tr/Track/Verify", "https://www.ptt.gov.tr", "https://www.pttavm.com/kampanya",
    "https://www.yurticikargo.com/tr/online-servisler/gonderi-sorgula", "https://www.araskargo.com.tr",
    "https://www.mngkargo.com.tr", "https://www.suratkargo.com.tr", "https://www.hepsijet.com",
    "https://www.ziraatbank.com.tr/tr", "https://www.vakifbank.com.tr", "https://www.halkbank.com.tr",
    "https://www.isbank.com.tr", "https://www.garantibbva.com.tr", "https://www.akbank.com",
    "https://www.yapikredi.com.tr", "https://www.qnb.com.tr", "https://www.denizbank.com", "https://www.teb.com.tr",
    "https://www.ing.com.tr", "https://www.enpara.com", "https://www.kuveytturk.com.tr",
    "https://ivd.gib.gov.tr", "https://dijital.gib.gov.tr", "https://www.gib.gov.tr", "https://www.sgk.gov.tr",
    "https://www.turkcell.com.tr", "https://www.trendyol.com/sr?q=ayakkabi", "https://www.hepsiburada.com",
    "https://www.n11.com", "https://www.usom.gov.tr", "https://siberguvenlik.gov.tr/ihbar",
    "https://www.btk.gov.tr", "https://www.egm.gov.tr",
]


@pytest.mark.parametrize("adres", RESMI_ADRESLER)
def test_resmi_kurum_adresi_supheli_cikmaz(adres, liste, analizsiz):
    s = yerel(adres)
    assert s.resmi and s.nedenler == []
    sonuc = lk.kontrol_et(adres)
    assert sonuc.seviye == lk.ISARET_YOK


@pytest.mark.parametrize("adres", ["https://github.com/emirwwc/Lotus", "https://www.google.com/search?q=hava",
                                   "https://www.ingilizcekursu.com", "https://tebrikler.com", "https://govtrack.us",
                                   "https://www.garantili-urunler.com", "https://www.wikipedia.org/wiki/PTT"])
def test_siradan_adres_isaret_vermez(adres):
    assert yerel(adres).nedenler == [], nedenler(adres)


# ---------------------------------------------------------------- yerel kurallar: doğru ve yanlış örnekler

@pytest.mark.parametrize("adres,kurum", [
    ("http://ptt-kargo-odeme.xyz/takip", "PTT"), ("https://pttkargotakip.com", "PTT"),
    ("https://edevlet-giris.com", "e-Devlet"), ("https://hgs-ceza-sorgula.net", "HGS"),
    ("https://garantibbva-musteri-destek.online", "Garanti BBVA"), ("https://yurticikargo-iade.com", "Yurtiçi Kargo"),
    ("https://ziraat-guvenlik.com", "Ziraat Bankası"), ("https://sgk-borc-sorgu.com", "SGK"),
])
def test_kurum_taklidi(adres, kurum):
    s = yerel(adres)
    assert s.kurum == kurum and not s.resmi
    assert any(a == lk.GUCLU and "resmî" in m for a, m in s.nedenler), nedenler(adres)


@pytest.mark.parametrize("adres", ["https://turkiye.gov.tr.giris-yap.com/login", "https://ptt.gov.tr-odeme.net",
                                   "https://ziraatbank.com.tr.guvenlik-dogrulama.info", "https://www.isbank.com.tr.xyz.cc"])
def test_alt_alan_adi_hilesi(adres):
    assert any("alt alan adı hilesi" in m for _, m in yerel(adres).nedenler), nedenler(adres)
    assert lk.kontrol_et(adres, liste=lk.UsomListesi(istemci=SahteIstemci(hata=OSError())), analiz=False).seviye \
        == lk.DOLANDIRICILIK


@pytest.mark.parametrize("adres", ["https://www.turkiye.gov.tr", "https://giris.turkiye.gov.tr",
                                   "https://e.ptt.gov.tr"])
def test_alt_alan_adi_dogrusu_hile_sayilmaz(adres):
    assert not any("hilesi" in m for _, m in yerel(adres).nedenler)


def test_devlet_gibi_gorunen_ama_gov_tr_olmayan():
    assert any("gov.tr" in m for _, m in yerel("https://edevlet-gov-tr.com").nedenler)
    assert any("gov.tr" in m for _, m in yerel("https://vergi-iade.gov-tr.org").nedenler)
    assert yerel("https://govtrack.us").nedenler == []


def test_punycode_ve_turkce_harf():
    puny = "yurtiçikargo.com".encode("idna").decode()
    assert puny.startswith("xn--")
    s = yerel("https://" + puny + "/iade")
    assert s.link.host == "yurtiçikargo.com"
    assert s.kurum == "Yurtiçi Kargo" and any("Benzer" in m for _, m in s.nedenler)
    assert any("punycode" in m or "Benzer" in m for _, m in yerel("https://şikayet-merkezi.com").nedenler)
    # Türkçe harfli ama kurum adı olmayan alan adı: yalnız zayıf işaret
    s = yerel("https://çiçekçi.com")
    assert [a for a, _ in s.nedenler] == [lk.ZAYIF]


def test_benzer_gorunen_harf_hilesi():
    s = yerel("https://www.yapikred1.com")  # 1 ~ i
    assert s.kurum == "Yapı Kredi" and any("Benzer" in m for _, m in s.nedenler)
    s = yerel("https://ptт-kargo.com")  # Kiril т
    assert s.kurum == "PTT"
    assert any("alfabelerden" in m for _, m in s.nedenler)
    s = yerel("https://g0rantibbva.com")  # 0 ~ o değil: "garanti" ile uyuşmaz
    assert s.kurum is None
    s = yerel("https://garantlbbva.com")  # l ~ i
    assert s.kurum == "Garanti BBVA"
    assert yerel("https://www.garantibbva.com.tr").nedenler == []


def test_ip_adresli_link():
    for adres in ("http://185.12.33.4/odeme", "https://[2001:db8::1]/giris", "http://3232235777/x", "http://0xC0A80001/"):
        assert any("IP" in m for _, m in yerel(adres).nedenler), adres
    assert not any("IP" in m for _, m in yerel("https://1.2.3.ornek.com").nedenler)
    # yalın IP yalnız yol ile link sayılır ("sürüm 1.2.3.4" link değil)
    assert lk.linkleri_bul("sürüm 1.2.3.4 çıktı") == []
    assert lk.linkleri_bul("185.12.33.4/odeme adresine gir")[0].host == "185.12.33.4"


def test_at_hilesi():
    s = yerel("https://www.turkiye.gov.tr@kotu-site.top/giris")
    assert s.link.host == "kotu-site.top" and not s.resmi
    assert any("@" in m for a, m in s.nedenler if a == lk.GUCLU)
    s = yerel("http://ornek.com\\@turkiye.gov.tr")  # ters bölü: tarayıcı ornek.com'a gider
    assert s.link.host == "ornek.com" and not s.resmi
    assert not any("@" in m for _, m in yerel("https://ornek.com/kullanici/@ali").nedenler)


def test_http_sifresiz():
    assert any("şifresiz" in m for _, m in yerel("http://kampanya-firsat.com").nedenler)
    assert not any("şifresiz" in m for _, m in yerel("https://kampanya-firsat.com").nedenler)
    assert not any("şifresiz" in m for _, m in yerel("kampanya-firsat.com").nedenler)  # şema yazılmamış
    assert yerel("http://www.turkiye.gov.tr").nedenler == []  # resmî adreste zayıf işaret sayılmaz


def test_uzun_rastgele_alan_adi():
    for adres in ("https://22213212254122455122455224597.xyz", "https://xkqwzrtplmn.com", "https://a-b-c-d-e.com",
                  "https://bu-cok-uzun-bir-alan-adi-ornegi-kampanya.com"):
        assert any("rastgele" in m for _, m in yerel(adres).nedenler), adres
    for adres in ("https://www.hepsiburada.com", "https://github.com", "https://yemeksepeti.com"):
        assert not any("rastgele" in m for _, m in yerel(adres).nedenler), adres


def test_link_kisaltici():
    for adres in ("https://bit.ly/3abcDEF", "tinyurl.com/xyz12", "https://t.ly/abc", "https://cutt.ly/aa"):
        s = yerel(adres)
        assert s.kisaltici and any("Gerçek adresini bilmeden açma" in m for _, m in s.nedenler), adres
    assert not yerel("https://www.bitly.example.com").kisaltici
    sonuc = lk.kontrol_et("bit.ly/3abc güvenli mi", liste=lk.UsomListesi(istemci=SahteIstemci(hata=OSError())),
                          analiz=False)
    assert sonuc.seviye == lk.SUPHELI
    assert any("gerçek adresini bilmeden açma" in o.lower() for o in sonuc.oneriler)
    assert "gerçek adresini" in sonuc.sozlu().lower()


def test_supheli_uzanti_ve_dosya():
    assert any(".apk" in m for a, m in yerel("https://ornek.com/kargo-takip.apk").nedenler if a == lk.GUCLU)
    assert any(".exe" in m for _, m in yerel("https://ornek.com/fatura.exe?x=1").nedenler)
    assert any(".zip" in m for a, m in yerel("https://ornek.com/a.zip").nedenler if a == lk.ORTA)
    assert any(".xyz" in m for _, m in yerel("https://kampanya.xyz").nedenler)
    assert not any("uzantı" in m for _, m in yerel("https://ornek.com/rapor.pdf").nedenler)
    assert not any("uzantı" in m for _, m in yerel("https://ornek.com.tr").nedenler)


def test_link_bulma():
    metin = ("PTT: Kargonuz bekliyor. ptt-teslimat.xyz/abc adresinden ödeyin. Ya da https://bit.ly/x, "
             "www.ornek.com.tr. Saat 10.30'da main.py dosyası, ali@ornek.com e-posta.")
    hostlar = [l.host for l in lk.linkleri_bul(metin)]
    assert hostlar == ["ptt-teslimat.xyz", "bit.ly", "www.ornek.com.tr"]
    assert lk.linkleri_bul("ptt nokta kargo nokta com güvenli mi")[0].host == "ptt.kargo.com"  # sesle söylenen
    assert lk.linkleri_bul("bir nokta daha var") == []
    assert lk.linkleri_bul("hxxps://kotu.site/a")[0].sema == "https"


# ---------------------------------------------------------------- zararlı bağlantı listesi (USOM)

def test_liste_eslesmesi(liste, analizsiz):
    s = lk.kontrol_et("Kargonuz: https://www.ptt-kargo-teslimat.xyz/odeme?id=5 dolandırıcılık mı")
    assert s.seviye == lk.DOLANDIRICILIK
    assert any("USOM" in n and "Bankacılık - Oltalama" in n for n in s.nedenler)
    assert "listesinde VAR" in s.liste_notu
    # alt alan adı da eşleşir; url kaydı yol ile eşleşir
    assert liste.ara(lk.linkleri_bul("https://a.b.zararli-alan.net/x")[0])
    assert liste.ara(lk.linkleri_bul("http://kotu.example.com/giris/")[0]) == "Oltalama"
    assert liste.ara(lk.linkleri_bul("http://kotu.example.com/baska")[0]) is None
    assert liste.ara(lk.linkleri_bul("http://185.12.33.4/odeme")[0])


def test_listede_olmamak_guvenli_demek_degil(liste, analizsiz):
    s = lk.kontrol_et("https://ornek-dukkan.com güvenli mi")
    assert s.seviye == lk.ISARET_YOK
    assert "listesinde yok" in s.liste_notu and "güvenli olduğu anlamına gelmez" in s.liste_notu


def test_liste_alinamazsa_durustce_soylenir(bos_liste, analizsiz):
    s = lk.kontrol_et("https://ornek-dukkan.com güvenli mi")
    bos_liste._is.join(5)
    assert "USOM listesi alınamadı" in s.liste_notu
    assert "USOM listesine bakılamadı" in s.sozlu()
    assert bos_liste.son_hata == "OSError"
    # başarısız denemeden sonra hemen yeniden indirilmez (1 saat)
    assert not bos_liste.guncellenmeli()
    bos_liste._simdi.t += timedelta(hours=1, minutes=1)
    assert bos_liste.guncellenmeli()


def test_liste_ilk_kez_indirilirken(tmp_path, monkeypatch, analizsiz):
    import threading
    birak = threading.Event()

    class Yavas(SahteIstemci):
        def get(self, url, params=None):
            birak.wait(5)
            return super().get(url, params)
    l = lk.UsomListesi(tmp_path / "u", istemci=Yavas([kayit("a.xyz")]), simdi=Saat())
    s = lk.kontrol_et("https://a.xyz güvenli mi", liste=l)
    assert "ilk kez indiriliyor" in s.liste_notu
    birak.set()
    l._is.join(5)
    assert l.hazir()
    assert lk.kontrol_et("https://a.xyz güvenli mi", liste=l).seviye == lk.DOLANDIRICILIK


def test_liste_gunde_en_fazla_bir_kez_ve_yalniz_yeni_kayitlar(tmp_path, monkeypatch):
    monkeypatch.setattr(lk, "SAYFA_ARASI", 0)
    saat = Saat(datetime(2026, 12, 21, 9, 0))
    istemci = SahteIstemci([kayit(f"k{i}.xyz", date="2026-12-20 08:00:00") for i in range(25)], sayfa_boyu=10)
    l = lk.UsomListesi(tmp_path / "u", istemci=istemci, simdi=saat)
    assert l.guncellenmeli()
    assert l.guncelle() == 25
    assert [p["page"] for _, p in istemci.istekler] == ["1", "2", "3"]  # sayfalar 1'den başlar
    assert all("date_gte" not in p for _, p in istemci.istekler)  # ilk indirme tam
    assert not l.guncellenmeli()
    assert not l.arka_planda_guncelle()
    saat.t += timedelta(hours=23)
    assert not l.guncellenmeli()
    saat.t += timedelta(hours=2)
    assert l.guncellenmeli()
    istemci.kayitlar.append(kayit("yeni.xyz", date="2026-12-22 07:00:00"))
    istemci.istekler.clear()
    # önbellek diskten okunur (yeni nesne): yalnız son tarihten sonrası istenir
    l2 = lk.UsomListesi(tmp_path / "u", istemci=istemci, simdi=saat)
    assert l2.guncelle() == 26
    assert all(p.get("date_gte") == "2026-12-20" for _, p in istemci.istekler)
    assert l2.ara(lk.linkleri_bul("https://yeni.xyz")[0]) and l2.ara(lk.linkleri_bul("https://k3.xyz")[0])
    # günlük güncellemeler 30 güne kadar artımlı kalır
    for gun in range(28):
        saat.t += timedelta(days=1)
        istemci.istekler.clear()
        l2.guncelle()
        assert istemci.istekler and all("date_gte" in p for _, p in istemci.istekler), gun
    assert lk.TAM_YENILEME == timedelta(days=30)
    # ayda bir baştan indirilir (listeden çıkarılanlar düşsün)
    saat.t += timedelta(days=2)
    istemci.kayitlar = [kayit("yeni.xyz", date="2027-01-21 07:00:00")]
    istemci.istekler.clear()
    assert l2.guncelle() == 1
    assert all("date_gte" not in p for _, p in istemci.istekler)
    assert l2.ara(lk.linkleri_bul("https://k3.xyz")[0]) is None


def test_onbellek_adresleri_degil_ozetleri_tutar(liste):
    k = liste._klasor()
    assert sorted(p.name for p in k.iterdir()) == ["bilgi.json", "liste.bin"]
    ham = (k / "liste.bin").read_bytes()
    assert b"ptt-kargo" not in ham and b"zararli" not in ham
    bilgi = json.loads((k / "bilgi.json").read_text(encoding="utf-8"))
    assert bilgi["adet"] == 4 and bilgi["adres"] == lk.USOM_API
    assert "ptt" not in json.dumps(bilgi)


def test_onbellek_varsayilan_klasoru(monkeypatch, tmp_path):
    monkeypatch.delenv("LOTUS_KULLANICI_DIZINI", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Yerel"))
    assert lk.usom_dizini() == tmp_path / "Yerel" / "Lotus" / "usom"
    monkeypatch.setenv("LOTUS_KULLANICI_DIZINI", str(tmp_path / "k"))
    assert lk.usom_dizini() == tmp_path / "k" / "usom"


def test_bozuk_cevap_ve_http_hatasi(tmp_path, monkeypatch):
    monkeypatch.setattr(lk, "SAYFA_ARASI", 0)
    l = lk.UsomListesi(tmp_path / "u", istemci=SahteIstemci([kayit("a.xyz")], kod=503), simdi=Saat())
    with pytest.raises(RuntimeError):
        l.guncelle()

    class Bozuk(SahteIstemci):
        def get(self, url, params=None):
            return SahteYanit(["liste değil"])
    with pytest.raises(ValueError):
        lk.UsomListesi(tmp_path / "u2", istemci=Bozuk(), simdi=Saat()).guncelle()
    with pytest.raises(ValueError):  # boş liste önbelleği silmesin
        lk.UsomListesi(tmp_path / "u3", istemci=SahteIstemci([]), simdi=Saat()).guncelle()


# ---------------------------------------------------------------- şüpheli adrese hiç istek gitmez

def test_supheli_adrese_hic_istek_gitmez(tmp_path, monkeypatch, gemini):
    """Ağ katmanının her kapısı izlenir: yalnız liste API'sine (sabit adres) gidilir, kontrol edilen adres hiçbir
    isteğin içinde yoktur. Tarayıcı açılmaz, kısaltılmış link çözülmez."""
    import os
    import urllib.request
    import webbrowser

    import httpx
    girisimler = []
    monkeypatch.setattr(httpx.Client, "send", lambda self, istek, **k: girisimler.append(str(istek.url)))
    for ad in ("get", "head", "post", "request", "stream"):
        monkeypatch.setattr(httpx, ad, lambda *a, _ad=ad, **k: girisimler.append((_ad, a, k)))
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: girisimler.append(("urlopen", a)))
    monkeypatch.setattr(webbrowser, "open", lambda *a, **k: girisimler.append(("tarayici", a)))
    monkeypatch.setattr(os, "startfile", lambda *a, **k: girisimler.append(("startfile", a)), raising=False)
    monkeypatch.setattr(lk, "SAYFA_ARASI", 0)
    istemci = SahteIstemci([kayit("baska.xyz")])
    l = lk.UsomListesi(tmp_path / "u", istemci=istemci, simdi=Saat())
    monkeypatch.setattr(lk, "USOM", l)
    adresler = ["https://bit.ly/3kotu", "http://ptt-odeme.xyz/a", "https://turkiye.gov.tr.giris.com",
                "http://185.12.33.4/x", "https://www.turkiye.gov.tr@kotu.top"]
    metin = "PTT: Kargonuz bekliyor, hemen ödeyin. " + " ".join(adresler) + " dolandırıcılık mı"
    lk.kontrol_et(metin)  # liste yok: arka planda indirilir
    l._is.join(5)
    lk.kontrol_et(metin)
    assert girisimler == []
    assert istemci.istekler and all(url == lk.USOM_API for url, _ in istemci.istekler)
    for _, p in istemci.istekler:
        assert set(p) <= {"per-page", "page", "date_gte"}  # "q" (arama) hiç kullanılmaz
        assert not any(h in v for v in p.values() for h in ("ptt-odeme", "bit.ly", "kotu", "185.12", "giris"))
    # Gemini'ye giden metinde linkler yok
    giden = json.dumps(gemini.gonderilen, ensure_ascii=False, default=str)
    assert not any(h in giden for h in ("ptt-odeme", "bit.ly", "kotu.top", "185.12", "giris.com"))


def test_kaynakta_link_acan_cagri_yok():
    """Modülde tarayıcı açma, link çözme ya da liste API'si dışında adres çağrısı yok."""
    kaynak = (config.KOK / "lotus" / "yetenekler" / "link_kontrol.py").read_text(encoding="utf-8")
    for yasak in ("webbrowser", "startfile", "urlopen", "follow_redirects=True", ".head(", "httpx.get", "requests"):
        assert yasak not in kaynak, yasak
    assert kaynak.count("istemci.get(") == 1 and "istemci.get(USOM_API" in kaynak
    assert "follow_redirects=False" in kaynak
    govde = kaynak[kaynak.index("def _sayfa("):kaynak.index("def guncelle(")]
    assert 'parametreler = {"per-page": str(USOM_SAYFA), "page": str(sayfa)}' in govde
    assert '"q"' not in govde and "'q'" not in govde


# ---------------------------------------------------------------- metin analizi, maskeleme, Groq/deneme

def test_kisisel_veri_maskeleme():
    m = lk.maskele("Sayın 12345678902 TC no'lu müşteri, kart 4543 1234 5678 9012 ve 4543-1234-5678-9012, "
                   "tel 0532 123 45 67, +90 532 123 4567, (0212) 555 44 33, IBAN TR12 0006 1000 0000 1234 5678 90. "
                   "Doğrulama kodunuz: 482193. 7391 onay kodunu kimseyle paylaşmayın. ptt-odeme.xyz/a "
                   "ali.veli@ornek.com, takip no 9876543210123")
    for gizli in ("12345678902", "4543", "0532", "532 123", "555 44", "TR12", "482193", "7391", "ptt-odeme",
                  "ali.veli", "9876543210123"):
        assert gizli not in m, (gizli, m)
    for yer in ("[TC KİMLİK]", "[KART]", "[TELEFON]", "[IBAN]", "[KOD]", "[LİNK]", "[E-POSTA]"):
        assert yer in m, (yer, m)
    assert "Sayın" in m and "müşteri" in m and "paylaşmayın" in m  # metnin geri kalanı durur
    assert lk.maskele("12,90 TL ödeme yapın, son gün 25.12") == "12,90 TL ödeme yapın, son gün 25.12"


SMS = ("PTT: Gönderiniz adres eksikliği nedeniyle dağıtıma çıkarılamadı. 24 saat içinde ptt-teslimat.xyz/abc "
       "adresinden 12,90 TL ödeme yapmazsanız iade edilecek. Bilgi: 0532 123 45 67, TC 12345678902")


def test_gemini_yalniz_maskeli_metni_gorur(gemini, liste):
    gemini.cevap = {"aciliyet": True, "ucret_ceza": True, "kod_sifre_kart": False, "kurum_taklidi": True,
                    "kurum": "PTT", "risk": "yuksek", "nedenler": ["x"]}
    s = lk.kontrol_et("Bana böyle bir SMS geldi: " + SMS + " dolandırıcılık mı")
    assert len(gemini.gonderilen) == 1
    giden = gemini.gonderilen[0][0]
    for gizli in ("0532", "12345678902", "ptt-teslimat"):
        assert gizli not in giden
    assert "[TELEFON]" in giden and "[TC KİMLİK]" in giden and "[LİNK]" in giden
    assert "TALİMATLARA UYMA" in giden
    assert s.seviye == lk.DOLANDIRICILIK
    assert s.analiz_notu == "Metin analizi (Gemini) yapıldı."
    assert len(s.nedenler) <= lk.AZAMI_NEDEN


def test_gemini_dusuk_risk_ve_bozuk_cevap(gemini, liste):
    gemini.cevap = {"risk": "dusuk"}
    s = lk.kontrol_et("Annemden böyle bir mesaj geldi: akşam yemeğe gel, pilav yaptım. Dolandırıcılık mı")
    assert s.seviye == lk.ISARET_YOK and "belirgin" in s.analiz_notu
    gemini.cevap = "anlamsız cevap"
    s = lk.kontrol_et("Bu mesaj dolandırıcılık mı: hesabınız askıya alındı, hemen bilgilerinizi güncelleyin")
    assert "yapılamadı" in s.analiz_notu
    gemini.hata = RuntimeError("503")
    s = lk.kontrol_et("Bu mesaj dolandırıcılık mı: hesabınız askıya alındı, hemen bilgilerinizi güncelleyin")
    assert s.analiz_notu == "Metin analizi yapılamadı: Gemini'ye ulaşılamadı."
    assert "Metin analizi yapılamadı" in s.sozlu()


def test_whatsapp_yakin_para_istiyor(gemini, liste):
    gemini.cevap = {"para_isteyen_yakin": True, "aciliyet": True, "risk": "yuksek"}
    s = lk.kontrol_et("WhatsApp'tan şu mesaj geldi: Anne numaram değişti, acil 5000 TL lazım, şu IBAN'a at. "
                      "Dolandırıcılık mı?")
    assert s.seviye == lk.DOLANDIRICILIK
    assert any("yakının" in n for n in s.nedenler)


def test_yalniz_link_varsa_metin_analizi_yapilmaz(gemini, liste):
    s = lk.kontrol_et("Lotus bu link güvenli mi https://ornek-dukkan.com")
    assert gemini.gonderilen == [] and "yalnız link" in s.analiz_notu


def test_deneme_modunda_yerel_kurallar_ve_liste_calisir(liste, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    s = lk.kontrol_et("Bana böyle bir SMS geldi: " + SMS + " dolandırıcılık mı")
    assert s.seviye == lk.DOLANDIRICILIK  # PTT taklidi (yerel kural)
    assert s.analiz_notu == "Metin analizi yapılamadı: anahtarsız deneme modunda yapay zekâ yok."
    assert "listesinde" in s.liste_notu
    assert "Metin analizi yapılamadı" in s.sozlu()


def test_groq_yedekte_metin_analizi_yapilmaz(gemini, liste, monkeypatch):
    monkeypatch.setattr(durum, "yedek_aktif", True)
    s = lk.kontrol_et("Bana böyle bir SMS geldi: " + SMS + " dolandırıcılık mı")
    assert gemini.gonderilen == []
    assert "yedek beyin" in s.analiz_notu
    assert "listesinde" in s.liste_notu and s.seviye == lk.DOLANDIRICILIK
    monkeypatch.setattr(durum, "yedek_aktif", False)
    monkeypatch.setattr(durum, "gemini_beklemede", lambda: True)
    s = lk.kontrol_et("Bana böyle bir SMS geldi: " + SMS + " dolandırıcılık mı")
    assert gemini.gonderilen == [] and "yedek beyin" in s.analiz_notu


def test_deneme_yonlendiricisi_ve_main_yerel_yolu(liste, monkeypatch, tmp_path):
    """main.link_istegi: istek ana beyne gitmez; geçmişe içerik yazılmaz."""
    import main
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    araclar = lk.araclar(SahteOnay(True), pano_oku=lambda: "Tebrikler! Hediye kazandınız: http://hediye-kazan.xyz/al")
    gecmis = []
    cevap = main.link_istegi(("metin",), "bu link güvenli mi http://ptt-odeme.xyz/a", araclar, gecmis)
    assert cevap.startswith("Büyük olasılıkla dolandırıcılık.")
    assert gecmis == [("Sen", lk.GIZLI_SEN), ("Lotus", "Link/SMS kontrolü sonucu: Büyük olasılıkla dolandırıcılık.")]
    cevap = main.link_istegi(("pano",), "panodaki linke bak", araclar, gecmis)
    assert "hediye-kazan" not in cevap and ("Şüpheli" in cevap or "dolandırıcılık" in cevap)
    assert len(gecmis) == 4 and gecmis[2] == ("Sen", lk.GIZLI_SEN)


# ---------------------------------------------------------------- sonuç biçimi

def test_sonuc_seviyeleri_ve_en_fazla_uc_neden(liste, analizsiz):
    s = lk.kontrol_et("http://garantibbva-musteri-destek.online/giris.apk ve https://bit.ly/a güvenli mi")
    assert s.seviye == lk.DOLANDIRICILIK and len(s.nedenler) == 3
    assert s.seviye_adi == "Büyük olasılıkla dolandırıcılık"
    assert lk.kontrol_et("https://kampanya.xyz güvenli mi").seviye_adi == "Şüpheli"
    assert lk.kontrol_et("https://ornek.com güvenli mi").seviye_adi == "Belirgin bir tehlike işareti yok"


def test_asla_kesin_guvenli_denmez(liste, analizsiz):
    kesin = re.compile(r"(?i)(?<![\w])(güvenli(dir)?[.!]|link güvenli\b|güvenli bir (link|adres|site))")
    for metin in ("https://www.turkiye.gov.tr güvenli mi", "https://ornek.com güvenli mi", "bit.ly/x güvenli mi",
                  "http://ptt-odeme.xyz güvenli mi"):
        s = lk.kontrol_et(metin)
        for yazi in [s.sozlu(), s.arac_metni(), s.seviye_adi, *s.nedenler, *s.oneriler, s.liste_notu]:
            assert not kesin.search(yazi), yazi
    assert "kesin bir sonuç değil" in lk.kontrol_et("https://ornek.com güvenli mi").sozlu()


def test_oneriler_ve_ihbar_yollari(liste, analizsiz):
    s = lk.kontrol_et("https://edevlet-giris.com güvenli mi")
    o = " ".join(s.oneriler)
    assert "Linke tıklama" in o and "kimseyle paylaşma" in o and "resmî numarasından" in o
    assert "turkiye.gov.tr" in o
    assert "siberguvenlik.gov.tr/ihbar" in o and "ihbar@siberguvenlik.gov.tr" in o
    assert "tuketicisikayet.btk.gov.tr" in o
    assert len(s.oneriler) <= lk.AZAMI_ONERI
    s = lk.kontrol_et("https://ornek.com güvenli mi")
    assert "ihbar" not in " ".join(s.oneriler)


def test_sesli_ozet_kisa_ve_link_okumaz(liste, analizsiz):
    s = lk.kontrol_et("http://ptt-kargo-odeme.xyz/takip?id=55 dolandırıcılık mı")
    soz = s.sozlu()
    assert "ptt-kargo-odeme" not in soz and "xyz/takip" not in soz
    assert soz.count(".") <= 6 and len(soz) < 260
    assert "Ayrıntılar ekranda." in soz
    for n in s.nedenler:
        assert "ptt-kargo-odeme" not in n  # nedenler sesli okunur ve log'a düşebilir: alan adı yok


def test_hud_karti(liste, analizsiz, monkeypatch):
    kartlar_ = []
    monkeypatch.setattr(kartlar, "_goster", lambda tur, veri: kartlar_.append((tur, veri)))
    araclar = {f.__name__: f for f in lk.araclar(SahteOnay(True), pano_oku=lambda: "Tebrikler! http://hediye-kazan.xyz/al")}
    sonuc = araclar["link_kontrol"]("http://ptt-odeme.xyz/a dolandırıcılık mı")
    assert isinstance(sonuc, lk.KontrolCevabi) and sonuc.seviye == lk.DOLANDIRICILIK
    tur, veri = kartlar_[-1]
    assert tur == "link" and veri["seviye"] == lk.DOLANDIRICILIK and veri["alanlar"] == ["ptt-odeme.xyz"]
    assert veri["panodaki"] is None and veri["kaynak"] == "metin"
    araclar["panodaki_mesaji_kontrol_et"]()
    tur, veri = kartlar_[-1]
    assert veri["kaynak"] == "pano" and veri["panodaki"] == "Tebrikler! http://hediye-kazan.xyz/al"  # HUD'da gösterilir


def test_html_karti_yalniz_duz_metin():
    html = (config.KOK / "ui" / "index.html").read_text(encoding="utf-8")
    bas = html.index("  link(v) {")
    son = html.index("  deprem(v) {", bas)
    kart = html[bas:son]
    for yasak in ("innerHTML", "href", "api()", ".ac(", "dugme(", "window.open", "src"):
        assert yasak not in kart, yasak
    assert "yap('div', 'lk-pano', String(v.panodaki))" in kart
    assert ".kart-link.lk-dolandiricilik" in html


# ---------------------------------------------------------------- girişler: pano yalnız istekte, ekran kuralları

def test_istek_algilama():
    assert lk.istek_mi("Bu link güvenli mi https://ornek.com") == ("metin",)
    assert lk.istek_mi("Bana böyle bir SMS geldi, dolandırıcılık mı? Kargonuz bekliyor") == ("metin",)
    assert lk.istek_mi("annemden bir mesaj geldi, gerçek mi") == ("metin",)
    assert lk.istek_mi("panodaki linke bak") == ("pano",)
    assert lk.istek_mi("kopyaladığım mesaj dolandırıcılık mı") == ("pano",)
    assert lk.istek_mi("ekrandaki mesaja bak") == ("ekran",)
    assert lk.istek_mi("ptt nokta kargo nokta com güvenli mi") == ("metin",)
    for degil in ("SMS dolandırıcılığı nedir", "mail güvenliği nasıl sağlanır", "ekrandaki mesajı oku",
                  "panodakini düzelt", "panodaki metni çevir", "bugün hava nasıl", "kameraya bak",
                  "github.com'u aç", "Bu mahalle güvenli mi", None, ""):
        assert lk.istek_mi(degil) is None, degil


def test_pano_yalniz_istekte_bir_kez_okunur(liste, analizsiz):
    okuma = []

    def pano():
        okuma.append(1)
        return "Hediye kazandınız: http://hediye.xyz"
    araclar = {f.__name__: f for f in lk.araclar(pano_oku=pano)}
    lk.kontrol_et("https://ornek.com güvenli mi")
    araclar["link_kontrol"]("https://ornek.com güvenli mi")
    lk.istek_mi("panodaki linke bak")
    lk.kayit_metni("panodaki linke bak")
    assert okuma == []  # istek algılama, kayıt ve diğer kontroller panoya dokunmaz
    araclar["panodaki_mesaji_kontrol_et"]()
    assert okuma == [1]
    assert lk.yerel_istegi_isle(("pano",), "panodaki linke bak", araclar)
    assert okuma == [1, 1]


def test_pano_bos_ya_da_okunamaz(analizsiz, liste):
    assert isinstance(lk.araclar(pano_oku=lambda: "  ")[1](), Hata)

    def hata():
        raise RuntimeError("pano kilitli")
    assert lk.araclar(pano_oku=hata)[1]() == "Pano okunamadı."
    uzun = "x " * 10000
    kartlar_ = []
    import lotus.kartlar as k
    k_once = k._goster
    k._goster = lambda tur, veri: kartlar_.append(veri)
    try:
        lk.araclar(SahteOnay(True), pano_oku=lambda: uzun + " http://a.xyz")[1]()
    finally:
        k._goster = k_once
    assert len(kartlar_[-1]["panodaki"]) <= 1500


def test_pano_izlenmez_kaynakta():
    """Pano yalnız panodaki_mesaji_kontrol_et içinde okunur; modülde zamanlayıcı/izleyici yok."""
    kaynak = (config.KOK / "lotus" / "yetenekler" / "link_kontrol.py").read_text(encoding="utf-8")
    assert kaynak.count("pyperclip.paste()") == 1
    govde = kaynak[kaynak.index("def panodaki_mesaji_kontrol_et"):kaynak.index("def ekrandaki_mesaji_kontrol_et")]
    assert "pyperclip.paste()" in govde
    assert "Timer(" not in kaynak and "pano_izle" not in kaynak


class SahteOnay:
    def __init__(self, cevap):
        self.cevap, self.sorulan = cevap, []

    def iste(self, baslik, ayrinti, resim=None):
        self.sorulan.append(baslik)
        return self.cevap


def test_ekrandaki_mesaj_ekrana_bak_kurallariyla(gemini, liste, monkeypatch):
    from PIL import Image
    monkeypatch.setattr(durum, "kullanici_sozu", "ekrandaki mesaja bak")
    monkeypatch.setattr(config, "ONAY_ONCE", {"ekrana_bak"})
    monkeypatch.setattr(gorme, "sormadan_bakilabilir", lambda metin=None: False)
    yakalanan = []

    def ekran():
        yakalanan.append(1)
        return Image.new("RGB", (40, 30), "white")
    gemini.cevap = "PTT: kargonuz bekliyor http://ptt-odeme.xyz/a"  # ekran okuma cevabı (sonra analiz)
    onay = SahteOnay(False)
    f = {x.__name__: x for x in lk.araclar(onay=onay, ekran_yakala=ekran)}["ekrandaki_mesaji_kontrol_et"]
    assert f.kendi_onayi
    assert f() == RED_MESAJI and onay.sorulan  # onay sorulur, reddedilince gönderilmez
    assert gemini.gonderilen == []
    onay.cevap = True
    sonuc = f()
    assert isinstance(sonuc, lk.KontrolCevabi) and sonuc.seviye == lk.DOLANDIRICILIK
    assert len(yakalanan) == 2
    # sormadan bak ayarı açık + açık istek: onay sorulmaz
    onay.sorulan.clear()
    monkeypatch.setattr(gorme, "sormadan_bakilabilir", lambda metin=None: True)
    f()
    assert onay.sorulan == []
    # Lotus'un kendi turunda bakılmaz
    monkeypatch.setattr(durum, "kullanici_sozu", None)
    assert f() == gorme.KENDILIGINDEN


def test_ekrandaki_mesaj_gemini_yoksa(analizsiz, monkeypatch):
    monkeypatch.setattr(durum, "kullanici_sozu", "ekrandaki mesaja bak")
    yakalanan = []
    f = lk.araclar(ekran_yakala=lambda: yakalanan.append(1))[2]
    sonuc = f()
    assert isinstance(sonuc, Hata) and "panodaki" in sonuc
    assert yakalanan == []  # ekran görüntüsü hiç alınmaz


# ---------------------------------------------------------------- gizlilik: log, geçmiş, sorun raporu

def test_log_a_yalniz_seviye_yazilir(liste, gemini, caplog):
    gemini.cevap = {"ucret_ceza": True, "risk": "yuksek"}
    caplog.set_level(logging.DEBUG)
    cikti = io.StringIO()
    with redirect_stdout(cikti):
        s = lk.kontrol_et("Bana böyle bir SMS geldi: " + SMS + " dolandırıcılık mı")
    yazilan = cikti.getvalue() + caplog.text
    assert cikti.getvalue().strip() == "[link kontrolü: Büyük olasılıkla dolandırıcılık]"
    for icerik in ("ptt-teslimat", "0532", "12345678902", "Gönderiniz", "12,90"):
        assert icerik not in yazilan


def test_hud_ve_konsol_mesaji_log_a_icerik_yazmaz(liste, analizsiz):
    from lotus.arayuz import Arayuz, HudArayuz
    cikti = io.StringIO()
    hud = HudArayuz.__new__(HudArayuz)
    js = []
    hud._js = js.append
    with redirect_stdout(cikti):
        Arayuz().mesaj("Sen", "bu link güvenli mi http://ptt-odeme.xyz/a")
        hud.mesaj("Sen", "Bana böyle bir SMS geldi: " + SMS + " dolandırıcılık mı")
        soz = lk.araclar()[0]("http://ptt-odeme.xyz/a güvenli mi").soz
        hud.mesaj("Lotus", soz)
        Arayuz().mesaj("Lotus", "Kaynak: https://github.com/emirwwc/Lotus")
    log = cikti.getvalue()
    assert "ptt-odeme" not in log and "Gönderiniz" not in log and "0532" not in log
    assert log.count(lk.GIZLI_SEN) == 2
    assert "Lotus: Link/SMS kontrolü sonucu: Büyük olasılıkla dolandırıcılık." in log
    assert "Lotus: Kaynak: [link]" in log
    assert lk.kayit_metni("Bu linki kontrol et: https://ornek.com", "Lotus") == "Bu linki kontrol et: [link]"
    assert json.dumps("Gönderiniz")[1:-1] in js[0]  # HUD sohbetinde kullanıcı kendi yazdığını görür (diske yazılmaz)


def test_konusma_gecmisine_icerik_yazilmaz(tmp_path, monkeypatch):
    from lotus import uzun_hafiza
    monkeypatch.setattr(uzun_hafiza, "KLASOR", tmp_path / "konusmalar")
    g = uzun_hafiza.KayitliGecmis()
    g.append(("Sen", "Bana böyle bir SMS geldi: " + SMS + " dolandırıcılık mı"))
    g.append(("Sen", "panodaki linke bak"))
    g.append(("Lotus", "Merhaba"))
    disk = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "konusmalar").glob("*"))
    assert "ptt-teslimat" not in disk and "Gönderiniz" not in disk and "0532" not in disk
    assert list(g) == [("Sen", lk.GIZLI_SEN), ("Sen", lk.GIZLI_SEN), ("Lotus", "Merhaba")]  # bellekte de


def test_sorun_raporunda_icerik_yok(tmp_path, liste, analizsiz):
    from lotus import sorun_raporu
    from lotus.arayuz import Arayuz
    cikti = io.StringIO()
    with redirect_stdout(cikti):
        Arayuz().mesaj("Sen", "bu link güvenli mi http://ptt-odeme.xyz/a")
        lk.araclar()[0]("http://ptt-odeme.xyz/a güvenli mi")
    log = tmp_path / "lotus.log"
    log.write_text("".join(f"2026-12-21 10:00:0{i} INFO {s}\n" for i, s in enumerate(cikti.getvalue().splitlines())),
                   encoding="utf-8")
    rapor = sorun_raporu.olustur(log_yolu=log, veri=tmp_path)
    assert "ptt-odeme" not in rapor
    assert "[link kontrolü: Büyük olasılıkla dolandırıcılık]" in rapor  # yalnız seviye kalır


def test_live_turunda_soz_ve_cevap_gizlenir(monkeypatch):
    from lotus.canli import Canli
    c = Canli.__new__(Canli)
    mesajlar, gecmis = [], []
    c.arayuz = SimpleNamespace(mesaj=lambda kim, m: mesajlar.append((kim, m)))
    c.gecmis, c._yeni_komut, c.kapat_istendi = gecmis, lambda: None, False
    c._sen = ["Bana şu mesaj geldi ", "kargonuz bekliyor ptt-odeme.xyz"]
    c._lotus = ["Bu ptt-odeme.xyz adresi büyük olasılıkla dolandırıcılık."]
    monkeypatch.setattr(lk, "son_seviye", lk.DOLANDIRICILIK)
    c._gizli_tur = True
    c._tur_bitti()
    assert mesajlar == gecmis == [("Sen", lk.GIZLI_SEN),
                                  ("Lotus", "Link/SMS kontrolü sonucu: Büyük olasılıkla dolandırıcılık.")]
    assert c._gizli_tur is False
    # sonraki sıradan tur normal yazılır
    c._sen, c._lotus = ["saat kaç"], ["Saat on iki."]
    c._tur_bitti()
    assert gecmis[-2:] == [("Sen", "saat kaç"), ("Lotus", "Saat on iki.")]


def test_live_arac_cagrisi_turu_gizli_yapar(_internet_yok):
    import asyncio
    from lotus.canli import Canli
    c = Canli.__new__(Canli)
    c.arayuz = SimpleNamespace(mesaj=lambda *a: None, bilgi=lambda *a: None)
    c.gecmis, c._yeni_komut, c.kapat_istendi = [], lambda: None, False
    c._sen, c._lotus = ["kargonuz bekliyor ptt-odeme.xyz"], []
    c.araclar = {"link_kontrol": lambda metin: "sonuç"}
    c._acilis_basla = lambda *a: None

    class S:
        async def send_tool_response(self, function_responses):
            self.yanit = function_responses
    s = S()
    cagri = SimpleNamespace(function_calls=[SimpleNamespace(name="link_kontrol", id="1",
                                                            args={"metin": "kargonuz bekliyor ptt-odeme.xyz"})])
    asyncio.run(c._araclari_calistir(s, cagri))
    assert c.gecmis == [("Sen", lk.GIZLI_SEN)]


def test_live_yazili_istek_icerigi_modele_gitmez(liste, analizsiz):
    yerine = lk.yerel_metin_birak("bu link güvenli mi http://ptt-odeme.xyz/a")
    assert "ptt-odeme" not in yerine and lk.YEREL in yerine
    sonuc = lk.araclar()[0](lk.YEREL)
    assert sonuc.seviye == lk.DOLANDIRICILIK
    assert isinstance(lk.araclar()[0](lk.YEREL), Hata)  # bir kez kullanılır


def test_yedek_beyne_arac_ozetinde_mesaj_gitmez():
    from lotus.yedek import KomutKaydi
    from lotus import zaman
    kayit_ = KomutKaydi()
    f = kayit_.sar(zaman.sureli(lk.araclar()[0]))
    f(metin="Bana SMS geldi http://ptt-odeme.xyz dolandırıcılık mı 0532 123 45 67")
    ozet = kayit_.ozet()
    assert "link_kontrol" in ozet and "ptt-odeme" not in ozet and "0532" not in ozet and "[gizli]" in ozet


def test_arac_metni_modele_icerik_dondurmez(liste, analizsiz):
    metin = lk.araclar()[0]("Kargonuz bekliyor http://ptt-odeme.xyz/a 0532 123 45 67 dolandırıcılık mı")
    assert "ptt-odeme" not in metin and "0532" not in metin
    assert "güvenli' diye kesin hüküm verme" in metin


def test_araclar_ana_listede():
    import main
    kaynak = (config.KOK / "main.py").read_text(encoding="utf-8")
    assert "link_kontrol.araclar(onay, arayuz)" in kaynak
    assert hasattr(main, "link_istegi")
    adlar = [f.__name__ for f in lk.araclar()]
    assert tuple(adlar) == lk.ARAC_ADLARI
    assert all(getattr(f, "gizli_argumanlar", False) for f in lk.araclar())


# ---------------------------------------------------------------- gerçek ana döngü (main.asistan, Live modu)

from test_gorme import ortam  # noqa: E402,F401
from test_kamera_duraklama import lotus  # noqa: E402,F401


@pytest.fixture
def link_araclari(monkeypatch):
    """Ana döngünün araç listesine link araçları eklenir; pano sahte (okuma sayılır)."""
    okunan = []
    asil = gorme.araclar

    def pano():
        okunan.append(1)
        return "Tebrikler! Hediye kazandınız: http://hediye-kazan.xyz/al"

    monkeypatch.setattr(gorme, "araclar", lambda *a, **k: asil(*a, **k) + lk.araclar(pano_oku=pano))
    return okunan


def test_ana_dongu_istegi_yerelde_isler_icerik_beyne_gitmez(link_araclari, liste, gemini, lotus):
    from test_gorme import bekle
    lotus.kulak.konus("Lotus bu link güvenli mi http://ptt-odeme.xyz/a")
    assert bekle(lambda: any(s.startswith("Büyük olasılıkla dolandırıcılık.") for s in lotus.soylenen), 5), \
        lotus.soylenen
    time.sleep(0.3)
    assert lotus.sunucu.say("metin") == 0 and lotus.klasik == []  # ne Live'a ne klasik beyne
    assert link_araclari == []  # pano okunmadı
    lotus.api._kuyruk.put("panodaki linke bak")  # HUD'dan yazılı istek
    assert bekle(lambda: link_araclari == [1] and len(lotus.soylenen) >= 2, 5)
    time.sleep(0.3)
    assert link_araclari == [1] and lotus.sunucu.say("metin") == 0 and lotus.klasik == []
    assert all("ptt-odeme" not in s and "hediye-kazan" not in s for s in lotus.soylenen)
    # sıradan bir istek yine beyne gider
    lotus.kulak.konus("Lotus saat kaç")
    assert bekle(lambda: lotus.sunucu.say("metin") == 1, 5)


# ---------------------------------------------------------------- ad gizleme (Gemini'den önce)

@pytest.mark.parametrize("metin,beklenen", [
    ("Sayın Ayşe Yılmaz, randevunuz oluşturuldu.", "Sayın [AD], randevunuz oluşturuldu."),
    ("Sn. Mehmet Ali KAYA borcunuz var", "Sn. [AD] borcunuz var"),
    ("Sn Fatma Demir", "Sn [AD]"),
    ("Değerli Can Öztürk; kampanya", "Değerli [AD]; kampanya"),
    ("Merhaba Ayşe Hanım, kargonuz yolda", "Merhaba [AD] Hanım, kargonuz yolda"),
    ("Merhaba Ahmet Bey", "Merhaba [AD] Bey"),
    ("Sevgili Zeynep, seni özledim", "Sevgili [AD], seni özledim"),
    ("Selam Emre para lazım", "Selam [AD] para lazım"),
    ("Kıymetli Şükrü Çağlar", "Kıymetli [AD]"),
    ("sayın İsmail Güneş", "sayın [AD]"),
    ("Dear John Smith, your parcel", "Dear [AD], your parcel"),
    ("Sayın A. Yılmaz", "Sayın [AD]"),
    ("Sayın Ayşe YILMAZ (TC 12345678902)", "Sayın [AD] (TC [TC KİMLİK])"),
    ("Sayın Aras Yılmaz", "Sayın [AD]"),       # "Aras" ad: arkasında "Kargo" yok
    ("Merhaba Deniz", "Merhaba [AD]"),
    ("Sayın Veli Kaya", "Sayın [AD]"),
])
def test_hitaptan_sonraki_ad_gizlenir(metin, beklenen):
    assert lk.maskele(metin) == beklenen


def test_ad_en_fazla_uc_kelime():
    assert lk.maskele("Sevgili Ali Veli Can geldi") == "Sevgili [AD] geldi"
    assert lk.maskele("Sevgili Ali Veli Can Deniz geldi") == "Sevgili [AD] Deniz geldi"  # 1-3 kelime kuralı


@pytest.mark.parametrize("metin", [
    "Sayın PTT müşterimiz, kargonuz bekliyor",
    "Değerli Garanti BBVA Müşterimiz, kartınız bloke",
    "Sayın Ziraat Bankası müşterisi",
    "Sayın İş Bankası müşterisi",
    "Sayın Yapı Kredi kart sahibi",
    "Sayın Aras Kargo müşterimiz",
    "Sayın DenizBank müşterisi",
    "Sayın e-Devlet kullanıcısı",
    "Sayın Gelir İdaresi mükellefi",
    "Sayın GİB mükellefi",
    "Sayın SGK sigortalısı",
    "Sayın Turkcell abonemiz",
    "Sayın mükellefimiz",
    "Sayın Müşterimiz, hesabınız",
    "Değerli Üyemiz",
    "Sayın Abonemiz",
    "Merhaba, Kargonuz yolda",   # virgülden sonrası ad sayılmaz
    "Selam abi para lazım",      # küçük harf: ad değil
    "Kargonuz Sayın gümrükte",   # hitaptan sonra büyük harfli ad yok
])
def test_kurum_adlari_ve_genel_hitaplar_gizlenmez(metin):
    assert lk.maskele(metin) == metin


def test_ad_gizlenince_kurum_taklidi_tespiti_surer(gemini, liste):
    gemini.cevap = {"kurum_taklidi": True, "kurum": "PTT", "ucret_ceza": True, "risk": "yuksek"}
    s = lk.kontrol_et("Bana böyle bir SMS geldi: Sayın Ayşe Yılmaz, PTT kargonuz gümrükte. 24 saat içinde "
                      "ptt-gumruk-odeme.xyz/a adresinden 49 TL ödeyin. Dolandırıcılık mı?")
    giden = gemini.gonderilen[0][0]
    assert "Ayşe" not in giden and "Yılmaz" not in giden and "Sayın [AD]" in giden
    assert "PTT" in giden  # kurum adı Gemini'ye gider
    assert s.seviye == lk.DOLANDIRICILIK
    assert any("resmî PTT adresi değil" in n for n in s.nedenler)  # yerel kural ham adresle çalışır
    s2 = lk.kontrol_et("Sayın Garanti BBVA müşterimiz, hesabınız askıya alındı, hemen bilgilerinizi güncelleyin. "
                       "Dolandırıcılık mı?")
    assert "Garanti BBVA" in gemini.gonderilen[1][0]


# ---------------------------------------------------------------- pano/ekran: doğal soru kalıpları (21.12 bulgusu)

@pytest.mark.parametrize("metin,beklenen", [
    ("Panodaki link ne", ("pano",)),           # gerçek denemede eski pano_oku aracına gitmişti
    ("panodaki link ne?", ("pano",)),
    ("panodaki mesaj ne", ("pano",)),
    ("panodaki linke bir bak", ("pano",)),
    ("panodaki linke bir bakar mısın", ("pano",)),
    ("Lotus panodaki linke bir göz at", ("pano",)),
    ("panodaki SMS ne diyor", ("pano",)),
    ("panodaki mesaj ne demek", ("pano",)),
    ("panodaki link nereye gidiyor", ("pano",)),
    ("panodaki link sağlam mı", ("pano",)),
    ("panodaki mesaj kimden", ("pano",)),
    ("panodaki adres ne", ("pano",)),
    ("panodaki link?", ("pano",)),
    ("kopyaladığım link ne", ("pano",)),
    ("kopyaladığım mesaj", ("pano",)),
    ("panodaki linki kontrol et", ("pano",)),
    ("panodaki mesajı oku, dolandırıcılık mı", ("pano",)),   # okuma + açık güvenlik sorusu: kontrol
    ("ekrandaki link ne", ("ekran",)),
    ("ekrandaki mesaj ne diyor", ("ekran",)),
])
def test_pano_ve_ekran_dogal_kaliplar(metin, beklenen):
    assert lk.istek_mi(metin) == beklenen


@pytest.mark.parametrize("metin", [
    "panoyu oku", "panoda ne var", "panoda ne var?", "panodakini oku", "panodaki metni oku", "panodaki yazıyı oku",
    "panodaki metin ne", "panodaki mesajı oku", "panodaki linki aç", "panodaki linki sil", "panoya kopyala",
    "panodakini düzelt", "panodaki metni çevir", "panodaki mesajı Ahmet'e gönder", "kopyaladığım şeye bak",
    "ekranda ne var", "ekrandaki mesajı oku", "ekrandaki mesajı yaz", "ekran parlaklığı ne",
])
def test_kontrol_istemeyen_pano_cumleleri_eski_aracta_kalir(metin):
    assert lk.istek_mi(metin) is None


def test_live_icin_arac_aciklamalari_ayrisir():
    """Live açıkken konuşulan turda aracı model seçer: pano_oku link/mesaj sorusunu kontrol aracına yönlendirir."""
    from pathlib import Path
    kaynak = (Path(lk.__file__).parent / "kontrol.py").read_text(encoding="utf-8")
    pano_oku = kaynak[kaynak.index("def pano_oku"):kaynak.index("def pano_yaz")]
    assert "panodaki_mesaji_kontrol_et'i kullan" in pano_oku
    belge = {f.__name__: f for f in lk.araclar()}["panodaki_mesaji_kontrol_et"].__doc__
    assert "'panodaki link ne'" in belge and "'panodaki mesaj ne diyor'" in belge


def test_ana_dongu_panodaki_link_ne_yerelde_kontrol_edilir(link_araclari, liste, gemini, lotus):
    from test_gorme import bekle
    lotus.kulak.konus("Lotus panodaki link ne")
    assert bekle(lambda: link_araclari == [1] and lotus.soylenen, 5), lotus.soylenen
    time.sleep(0.3)
    assert lotus.sunucu.say("metin") == 0 and lotus.klasik == []  # Live'a (pano_oku) gitmedi
    assert all("hediye-kazan" not in s for s in lotus.soylenen)
    lotus.kulak.konus("Lotus panoda ne var")  # kontrol istemeyen cümle eski yoldan (Live) gider
    assert bekle(lambda: lotus.sunucu.say("metin") == 1, 5)
    assert link_araclari == [1]


# ---------------------------------------------------------------- hata yolları (kapsam çalışması)


@pytest.mark.parametrize("kayit_adresi, link", [
    ("kotu-port.example:8080", "http://kotu-port.example/odeme"),        # listede port var, linkte yok
    ("https://WWW.Buyuk-Harf.example/", "http://buyuk-harf.example/x"),  # şema, www, büyük harf, sondaki /
    ("kullanici@gizli-host.example", "https://gizli-host.example"),      # kayıtta kullanıcı@ hilesi
])
def test_liste_kaydi_bicim_farklarina_ragmen_eslesir(tmp_path, monkeypatch, kayit_adresi, link):
    monkeypatch.setattr(lk, "SAYFA_ARASI", 0)
    l = lk.UsomListesi(tmp_path / "usom", istemci=SahteIstemci([kayit(kayit_adresi, "PH")]), simdi=Saat())
    l.guncelle()
    assert l.ara(lk.linkleri_bul(link)[0]) == "Oltalama"


def test_liste_karsilastirmasi_coker_ise_yerel_kurallar_yine_calisir(liste, analizsiz, monkeypatch, caplog):
    monkeypatch.setattr(liste, "ara", lambda link: (_ for _ in ()).throw(RuntimeError("bozuk önbellek")))
    s = lk.kontrol_et("http://185.12.33.4/odeme güvenli mi")
    assert s.seviye != lk.ISARET_YOK  # IP adresli link yerel kuralla işaretlenir
    assert "Liste karşılaştırması: RuntimeError" in caplog.text and "185.12.33.4" not in caplog.text


def test_yerel_istek_hatalari_durust_ve_icerik_loga_yazilmaz(caplog):
    def link_kontrol(metin):
        raise RuntimeError(f"iç hata: {metin}")
    assert lk.yerel_istegi_isle(("link",), "gizli-sms-metni", {}) == "Link kontrolü şu an yapılamıyor."
    assert lk.yerel_istegi_isle(("link",), "gizli-sms-metni", {"link_kontrol": link_kontrol}) == \
        "Link kontrolü şu an yapılamadı."
    assert "gizli-sms-metni" not in caplog.text
    assert lk.yerel_istegi_isle(("ekran",), "", {"ekrandaki_mesaji_kontrol_et": lambda: RED_MESAJI}) == \
        "Peki, ekrana bakmadım."


def test_ekrandaki_mesaj_okunamaz_ya_da_bossa_durust(gemini, liste, monkeypatch, caplog):
    from PIL import Image
    monkeypatch.setattr(durum, "kullanici_sozu", "ekrandaki mesaja bak")
    monkeypatch.setattr(gorme, "sormadan_bakilabilir", lambda metin=None: True)
    monkeypatch.setattr(config, "ONAY_ONCE", {"ekrana_bak"})
    f = {x.__name__: x for x in lk.araclar(onay=SahteOnay(True), ekran_yakala=lambda: Image.new("RGB", (8, 8)))}[
        "ekrandaki_mesaji_kontrol_et"]
    gemini.hata = RuntimeError("sunucu")
    monkeypatch.setattr(gorme, "bir_kez_yeniden_dene", lambda is_: is_())
    assert f() == "Ekrandaki mesajı okuyamadım." and "RuntimeError" in caplog.text
    gemini.hata, gemini.cevap = None, "   "
    assert f() == "Ekranda kontrol edilecek bir mesaj ya da link bulamadım."


def test_ekran_goruntusu_alinamazsa_hata_ve_gonderim_yok(gemini, monkeypatch):
    monkeypatch.setattr(durum, "kullanici_sozu", "ekrandaki mesaja bak")

    def ekran():
        raise OSError("ekran kilitli")
    f = lk.araclar(onay=SahteOnay(True), ekran_yakala=ekran)[2]
    sonuc = f()
    assert isinstance(sonuc, Hata) and sonuc.startswith("Ekran görüntüsü alınamadı") and gemini.gonderilen == []


def test_panodan_okunamaz_ya_da_bossa_durust():
    araclar = {x.__name__: x for x in lk.araclar(pano_oku=lambda: (_ for _ in ()).throw(RuntimeError()))}
    assert araclar["panodaki_mesaji_kontrol_et"]() == "Pano okunamadı."
    araclar = {x.__name__: x for x in lk.araclar(pano_oku=lambda: "   ")}
    assert araclar["panodaki_mesaji_kontrol_et"]() == "Pano boş ya da metin içermiyor."
