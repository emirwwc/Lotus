"""Yedek beyin: Gemini'nin kotası dolunca Lotus susmasın diye Groq (OpenAI uyumlu API, httpx ile).

Akış (Yonlendirici): komut → Gemini Live → olmazsa Gemini klasik → olmazsa Groq.
- Gemini kota/hız sınırı hatası (429 / RESOURCE_EXHAUSTED) verirse YEDEK_BEKLEME_DK (10) dakika boyunca Gemini hiç
  denenmez, doğrudan Groq kullanılır. Süre dolunca Gemini yeniden denenir; hâlâ doluysa bir 10 dakika daha.
  Sadece Live'ın kotası dolduysa o süre boyunca yalnızca Live atlanır, Gemini klasik denenmeye devam eder.
- Ağ hatası gibi kota dışı hatalarda bekleme başlamaz; Groq da denenir, o da olmazsa anlaşılır bir mesaj verilir.
- GROQ_API_KEY yoksa Groq ve bekleme hiç devreye girmez: Lotus eskisi gibi çalışır.
- BEYIN (deneme/sorun giderme): otomatik (varsayılan), groq (Gemini hiç denenmez), gemini (Groq hiç kullanılmaz).

İki kez çalışma koruması (KomutKaydi): bir komut boyunca (Live → klasik → Groq geçişleri dahil) aynı araç aynı
argümanlarla ikinci kez çağrılırsa araç yeniden çalışmaz, ilk sonuç döner. Bu kodla sağlanır, modele güvenilmez.
Groq'a geçerken o komutta zaten çalışmış araçlar ve sonuçları ayrıca "tekrar yapma" diye bağlam olarak verilir.

Groq'a Lotus'un aynı (onay kapısıyla sarılmış) araç fonksiyonları verilir; şemalar adı, tip ipuçları ve
docstring'den üretilir. Sistem talimatı ve hafıza Gemini'ninkiyle aynıdır (beyin.sistem_metni).

Doğrulanmış bilgiler (console.groq.com/docs, 2026-12): adres https://api.groq.com/openai/v1; openai/gpt-oss-120b
üretim modeli, araç çağırmayı destekler (paralel araç çağırma yok); reasoning_effort (low/medium/high) ve
include_reasoning gpt-oss'ta desteklenir; hız sınırında 429 döner.
"""
import functools
import inspect
import json
import logging
import re
import threading
import time
import types as _types
import typing
from dataclasses import dataclass

import httpx

from . import config, dis_icerik, durum, zaman
from .model_koruma import groq_hata_turu

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
AZAMI_ARAC_TURU = 5  # Gemini'deki maximum_remote_calls ile aynı

# İstek boyutu: Groq'un dakikalık jeton sınırı küçük (gpt-oss-120b'de 8000 TPM; gerçek kullanımda görüldü). 73 aracın
# şeması tek başına ~7-8 bin jeton ettiği için her istekte sadece çekirdek araçlar + komuta en uygun EK_ARAC tanesi
# (yerelde kelime eşleşmesiyle) kısa açıklamalarla gönderilir; sistem talimatı kısadır (beyin.sistem_metni_kisa),
# araç sonuçları kısaltılır. Hedef (tahmini): araçsız istek ~1500, araçlı istek en fazla ~2500 jeton.
CEKIRDEK = ("internette_ara", "saat_ve_tarih", "duygu_goster")  # duygu: konuşmaya göre, kelimeyle seçilemez
EK_ARAC = 5  # çekirdek (3) + 5 = istekte en fazla 8 araç
ACIKLAMA_SINIRI = 160     # Groq'a giden araç açıklaması (karakter)
SONUC_SINIRI = 1200       # Groq'a giden araç sonucu (karakter)
ARACSIZ_SINIR = 1500      # tahmini jeton
ARACLI_SINIR = 2500
CIKTI_SINIRI = 512        # max_completion_tokens (kısa sesli cevap + az düşünme)
BEKLEME_SINIRI_SN = 15    # 429'da "X sn sonra dene" bundan kısaysa bekleyip bir kez daha denenir
groq_log = logging.getLogger("lotus.groq")
groq_log.setLevel(logging.INFO)  # tahmini jeton sayıları lotus.log'a yazılsın
_ONEMSIZ = {"lotus", "bana", "beni", "benim", "icin", "sunu", "bunu", "simdi", "lutfen", "acaba", "nasil", "neler",
            "olan", "gibi", "daha", "kadar", "biraz", "hemen", "sistem", "kullanici", "kisaca", "soyle", "durum"}

# Gemini'ye bağlı olup Groq'ta karşılığı olmayan araçlar: çağrılmaz, kullanıcıya söylenecek cevap döner.
GEMINI_GEREKEN = {
    "ekrana_bak": "Şu an ekrana bakamıyorum, ana beynim kotada. Bunu kullanıcıya aynen söyle; biraz sonra tekrar "
                  "denemesini öner.",
    "kamerayla_bak": "Şu an kameraya bakamıyorum: görüntüye bakmak için ana beynim Gemini gerekiyor, ona şu an "
                     "ulaşamıyorum. Bunu kullanıcıya aynen söyle; biraz sonra tekrar denemesini öner.",
}

KOTA_MESAJI = "İki beynimin de kotası doldu, biraz sonra tekrar dene."
AG_MESAJI = "İnternete bağlanamıyorum. Bağlantını kontrol edip tekrar dene."
GENEL_MESAJ = "Şu an iki beynime de ulaşamadım, biraz sonra tekrar dene."
YEDEK_KOTA_MESAJI = "Yedek beynimin kotası doldu, biraz sonra tekrar dene."  # BEYIN=groq iken
MODEL_YOK_MESAJI = "Kullandığım yapay zekâ modeli kapanmış, yenisini arıyorum. Biraz sonra tekrar dene."
YEDEK_ANA_MESAJI = "Yedek beynimin kotası doldu, ana beynime de ulaşamadım. Biraz sonra tekrar dene."


class YedekHatasi(Exception):
    """Groq isteği başarısız: tur = "kota", "ag", "anahtar" ya da "diger"."""

    def __init__(self, tur: str, ayrinti: str = ""):
        super().__init__(f"{tur}: {ayrinti}")
        self.tur = tur


# ---------------------------------------------------------------- hata sınıflandırma


def kota_hatasi_mi(e: BaseException) -> bool:
    """Gemini (klasik ya da Live) kota / hız sınırı hatası mı?"""
    if isinstance(e, YedekHatasi):
        return e.tur == "kota"
    if getattr(e, "code", None) == 429 or getattr(e, "status_code", None) == 429:
        return True
    metin = str(e).upper()
    return (metin.startswith("429") or any(k in metin for k in (
        "RESOURCE_EXHAUSTED", "RESOURCE EXHAUSTED", "QUOTA", "RATE LIMIT", "RATE_LIMIT", "TOO MANY REQUESTS")))


def ag_hatasi_mi(e: BaseException) -> bool:
    """İnternete ulaşılamadı mı (DNS, bağlantı, zaman aşımı)?"""
    if isinstance(e, YedekHatasi):
        return e.tur == "ag"
    if isinstance(e, (httpx.TransportError, ConnectionError, TimeoutError, OSError)):
        return True
    ad = type(e).__name__
    return any(k in ad for k in ("Connect", "Timeout", "Network"))


# ---------------------------------------------------------------- araç şeması


def _tip_semasi(t) -> dict:
    if t is inspect.Parameter.empty or t is typing.Any:
        return {"type": "string"}
    koken, argumanlar = typing.get_origin(t), typing.get_args(t)
    if koken in (typing.Union, _types.UnionType):
        dolu = [a for a in argumanlar if a is not type(None)]
        if len(dolu) == 1:
            return _tip_semasi(dolu[0])
        raise TypeError(f"desteklenmeyen birleşik tip: {t}")
    if koken is typing.Literal:
        return {"type": "string", "enum": [str(a) for a in argumanlar]}
    if t is str:
        return {"type": "string"}
    if t is bool:
        return {"type": "boolean"}
    if t is int:
        return {"type": "integer"}
    if t is float:
        return {"type": "number"}
    if t is list or koken is list:
        return {"type": "array", "items": _tip_semasi(argumanlar[0]) if argumanlar else {"type": "string"}}
    if t is dict or koken is dict:
        return {"type": "object"}
    raise TypeError(f"desteklenmeyen tip: {t}")


def arac_semasi(f) -> dict:
    """Bir araç fonksiyonundan Groq (OpenAI) araç şeması. Sarılmış fonksiyonlarda (onay kapısı) asıl imza kullanılır."""
    ad = f.__name__
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", ad):
        raise ValueError(f"geçersiz araç adı: {ad!r}")
    asil = inspect.unwrap(f)
    try:
        ipuclari = typing.get_type_hints(asil)
    except Exception:
        ipuclari = {}
    ozellikler, gerekli = {}, []
    for p in inspect.signature(asil).parameters.values():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        ozellikler[p.name] = _tip_semasi(ipuclari.get(p.name, p.annotation))
        if p.default is inspect.Parameter.empty:
            gerekli.append(p.name)
    aciklama = inspect.cleandoc(asil.__doc__ or f.__doc__ or "") or ad.replace("_", " ")
    return {"type": "function", "function": {
        "name": ad, "description": aciklama,
        "parameters": {"type": "object", "properties": ozellikler, "required": gerekli}}}


# ---------------------------------------------------------------- iki kez çalışma koruması


class KomutKaydi:
    """Bir komut boyunca çalışan araç çağrılarını kaydeder; aynı araç + aynı argümanlar tekrar çağrılırsa aracı
    yeniden çalıştırmadan ilk sonucu döndürür. Hata sonuçları (Hata) saklanmaz: onlar yeniden denenebilir."""

    def __init__(self):
        self._kilit = threading.Lock()
        self.basla()

    def basla(self) -> None:
        """Yeni komut: önceki komutun kayıtları silinir (farklı komutlarda aynı çağrı engellenmez). Dış içerik
        korumasının tur sayacı da ilerler (lotus/dis_icerik.py)."""
        from . import dis_icerik
        dis_icerik.yeni_tur()
        with self._kilit:
            self._sonuclar = {}   # anahtar -> sonuç
            self._suren = {}      # anahtar -> threading.Event (aynı anda iki kez çağrıldıysa ikincisi bekler)
            self.yapilanlar = []  # [(ad, argümanlar, sonuç)] çalışma sırasıyla

    @staticmethod
    def _anahtar(f, args, kwargs):
        try:
            bag = inspect.signature(inspect.unwrap(f)).bind(*args, **kwargs)
            bag.apply_defaults()
            argumanlar = dict(bag.arguments)
        except TypeError:
            return None, None  # argümanlar uymuyor: araç kendi hatasını versin
        return (f.__name__, json.dumps(argumanlar, sort_keys=True, ensure_ascii=False, default=str)), argumanlar

    def sar(self, f):
        """Aracı korumayla sarar; adı, docstring'i, imzası ve öznitelikleri (kendi_onayi...) korunur."""
        from .onay import Hata

        @functools.wraps(f)
        def korumali(*args, **kwargs):
            anahtar, argumanlar = self._anahtar(f, args, kwargs)
            if anahtar is None:
                return f(*args, **kwargs)
            while True:
                with self._kilit:
                    sonuclar, suren = self._sonuclar, self._suren
                    if anahtar in sonuclar:
                        logging.info("Araç tekrar çağrıldı, yeniden çalıştırılmadı: %s", anahtar[0])
                        return sonuclar[anahtar]
                    olay = suren.get(anahtar)
                    if olay is None:
                        suren[anahtar] = olay = threading.Event()
                        break
                olay.wait(120)  # aynı çağrı şu an çalışıyor: bitmesini bekle, sonucunu al
                with self._kilit:
                    if anahtar in self._sonuclar or suren is not self._suren:
                        continue
                return f(*args, **kwargs)  # ilk çağrı hata verdi: bu çağrı kendisi denesin
            try:
                sonuc = f(*args, **kwargs)
            finally:
                with self._kilit:
                    suren.pop(anahtar, None)
                olay.set()
            with self._kilit:
                if suren is self._suren:  # bu arada yeni komut başlamadıysa
                    if getattr(f, "gizli_argumanlar", False):  # link/SMS kontrolü: mesaj yedek beyne gitmez
                        argumanlar = {k: "[gizli]" for k in argumanlar}
                    self.yapilanlar.append((f.__name__, argumanlar, sonuc))
                    if not isinstance(sonuc, Hata):
                        sonuclar[anahtar] = sonuc
            return sonuc

        return korumali

    def ozet(self, sinir: int = 300) -> str:
        """Groq'a verilecek bağlam: bu komutta zaten çalışmış araçlar ve sonuçları (yoksa boş metin)."""
        with self._kilit:
            yapilanlar = list(self.yapilanlar)
        if not yapilanlar:
            return ""
        satirlar = []
        for ad, argumanlar, sonuc in yapilanlar:
            arg = ", ".join(f"{k}={v!r}" for k, v in argumanlar.items())
            # dış içerik işaretleri kırpılsa da yerinde kalır (kırpma işaretlerin içinde yapılır)
            satirlar.append(f"- {ad}({arg}) → {dis_icerik.kirp(_metin(sonuc), sinir, _kirp)}")
        return ("Bu komut için ana beyin kesilmeden önce şu araçlar ZATEN ÇALIŞTI. Bunları TEKRAR YAPMA; "
                "sonuçlarını kullanarak cevap ver:\n" + "\n".join(satirlar))


# ---------------------------------------------------------------- Groq beyni

def tahmini_jeton(veri) -> int:
    """Kaba ve temkinli jeton tahmini: Türkçe metin + JSON'da ~3 karakter/jeton (gerçeği genelde daha az)."""
    metin = veri if isinstance(veri, str) else json.dumps(veri, ensure_ascii=False, separators=(",", ":"))
    return -(-len(metin) // 3)


def kisa_aciklama(metin: str, sinir: int = ACIKLAMA_SINIRI) -> str:
    """Docstring'in ilk cümleleri (sınır içinde); Groq'a giden kısa açıklama."""
    metin = " ".join(metin.split())
    if len(metin) <= sinir:
        return metin
    kesit = metin[:sinir]
    nokta = max(kesit.rfind(". "), kesit.rfind("? "), kesit.rfind("! "))
    return kesit[:nokta + 1] if nokta >= sinir * 0.4 else kesit.rsplit(" ", 1)[0] + "…"


def _kirp(metin: str, sinir: int) -> str:
    return metin if len(metin) <= sinir else metin[:sinir - 1].rstrip() + "…"


_TEKRAR_SURESI = re.compile(r"try again in (?:(\d+)m)?(\d+(?:\.\d+)?)(ms|s)\b", re.I)


def bekleme_suresi(hata: str, basliklar) -> float | None:
    """429 cevabından kaç saniye sonra tekrar denenebileceği; günlük sınırsa ya da bilinmiyorsa None."""
    h = hata.lower()
    if "per day" in h or "(tpd)" in h or "(rpd)" in h:
        return None  # günlük sınır: beklemenin anlamı yok
    m = _TEKRAR_SURESI.search(hata)
    if m:
        dakika, sayi, birim = int(m[1] or 0), float(m[2]), m[3].lower()
        return dakika * 60 + (sayi / 1000 if birim == "ms" else sayi)
    try:
        deger = (basliklar or {}).get("retry-after")
        return float(deger) if deger is not None else None
    except (TypeError, ValueError):
        return None


def _kokler(metin: str) -> list:
    """Kelime kökleri (sade yazım, ilk 5 harf): 'sekmeyi kapat' -> ['sekme', 'kapat']."""
    from .yardimci import tr_sade
    return [k[:5] for k in re.findall(r"\w+", tr_sade(metin)) if len(k) >= 3]


def _metin(sonuc) -> str:
    if isinstance(sonuc, str):
        return sonuc
    try:
        return json.dumps(sonuc, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(sonuc)


class GroqBeyin:
    def __init__(self, araclar: list, hafiza, gecmis: list, anahtar: str | None = None, model: str | None = None,
                 post=None, uyku=None):
        """post: httpx.post yerine (testlerde sahte cevap için). uyku: time.sleep yerine (testlerde sahte)."""
        self.anahtar = anahtar if anahtar is not None else config.GROQ_API_KEY
        self._model = model  # None: config.GROQ_MODEL (model koruması değiştirebilir)
        self.hafiza = hafiza
        self.gecmis = gecmis
        self.araclar = {f.__name__: f for f in araclar}
        self.semalar = {}
        for f in araclar:
            sema = arac_semasi(f)
            sema["function"]["description"] = kisa_aciklama(sema["function"]["description"])
            self.semalar[f.__name__] = sema
        self._kelimeler = {ad: (set(_kokler(ad.replace("_", " "))), set(_kokler(s["function"]["description"])))
                           for ad, s in self.semalar.items()}
        self._post = post or httpx.post
        self._uyku = uyku or time.sleep
        self.son_tahminler = []  # her isteğin tahmini jetonu (testler ve log için)

    @property
    def model(self) -> str:
        return self._model or config.GROQ_MODEL

    def sec(self, metin: str) -> list:
        """Bu komut için gönderilecek araç şemaları: çekirdek + en uygun EK_ARAC tanesi."""
        kokler = [k for k in _kokler(metin) if k not in _ONEMSIZ]
        puanlar = []
        for ad, (ad_kok, aciklama_kok) in self._kelimeler.items():
            if ad in CEKIRDEK:
                continue
            puan = sum(3 * any(a.startswith(k) or k.startswith(a) for a in ad_kok)
                       + any(a.startswith(k) for a in aciklama_kok) for k in kokler)
            if puan:
                puanlar.append((-puan, ad))
        secilen = [ad for ad in CEKIRDEK if ad in self.semalar] + [ad for _, ad in sorted(puanlar)[:EK_ARAC]]
        return [self.semalar[ad] for ad in secilen]

    def _sigdir(self, mesajlar: list, semalar: list) -> list:
        """İstek tahmini jeton sınırını aşıyorsa küçültür: önce eski araç sonuçları, sonra çekirdek dışı araçlar."""
        sinir = ARACLI_SINIR if semalar else ARACSIZ_SINIR
        ek = 100  # gövdenin geri kalanı (model adı, parametreler, araç seçimi) için pay
        boyut = lambda: tahmini_jeton(mesajlar) + tahmini_jeton(semalar) + ek  # noqa: E731
        for m in mesajlar:
            if boyut() <= sinir:
                break
            if m.get("role") == "tool" and len(m.get("content", "")) > 300:
                m["content"] = dis_icerik.kirp(m["content"], 300, _kirp)
        semalar = list(semalar)
        while boyut() > sinir and len(semalar) > len(CEKIRDEK):
            semalar.pop()
        return semalar

    def _gonder(self, govde: dict):
        try:
            return self._post(GROQ_URL, content=json.dumps(govde, ensure_ascii=False, separators=(",", ":")).encode(),
                              timeout=30,
                              headers={"Authorization": f"Bearer {self.anahtar}", "Content-Type": "application/json"})
        except httpx.TransportError as e:
            raise YedekHatasi("ag", type(e).__name__) from e

    def _istek(self, mesajlar: list, semalar: list | None = None) -> dict:
        semalar = self._sigdir(mesajlar, semalar or [])
        govde = {"model": self.model, "messages": mesajlar, "temperature": 0.7, "max_completion_tokens": CIKTI_SINIRI}
        if self.model.startswith("openai/gpt-oss"):
            govde.update(reasoning_effort="low", include_reasoning=False)  # sesli asistan: hızlı ve az jeton
        if semalar:
            govde.update(tools=semalar, tool_choice="auto")
        tahmin = tahmini_jeton(govde)
        self.son_tahminler.append(tahmin)
        zaman.isaret("gonderildi")
        r = self._gonder(govde)
        kod = r.status_code
        if kod == 429:
            hata = self._hata_metni(r)
            sure = bekleme_suresi(hata, getattr(r, "headers", None))
            if sure is not None and sure <= BEKLEME_SINIRI_SN:
                groq_log.info("Groq dakikalık sınırda, %.1f sn bekleyip bir kez daha deneniyor", sure)
                self._uyku(sure + 0.25)  # HUD "düşünüyor" durumunda kalır
                r = self._gonder(govde)
                kod = r.status_code
        if kod == 200:
            try:
                veri = r.json()
                mesaj = veri["choices"][0]["message"]
            except (ValueError, KeyError, IndexError, TypeError) as e:
                raise YedekHatasi("diger", "beklenmeyen cevap biçimi") from e
            zaman.isaret("cevap_geldi", ilk=False)
            gercek = (veri.get("usage") or {}).get("prompt_tokens")
            groq_log.info("Groq isteği: tahmini %d jeton (araç: %d, çıktı sınırı: %d), gerçek girdi: %s",
                          tahmin, len(semalar), CIKTI_SINIRI, gercek if gercek is not None else "?")
            return mesaj
        hata = self._hata_metni(r)
        groq_log.info("Groq isteği başarısız (%d), tahmini %d jeton: %s", kod, tahmin, hata[:200])
        if kod in (429, 498):  # hız/kota sınırı, kapasite dolu
            raise YedekHatasi("kota", f"{kod} {hata}")
        if kod in (401, 403):
            raise YedekHatasi("anahtar", f"{kod} {hata}")
        if kod == 413:  # istek, dakikalık jeton sınırından büyük
            raise YedekHatasi("boyut", f"{kod} {hata}")
        if groq_hata_turu(kod, hata) == "model":  # model kapatılmış / yok (lotus/model_koruma.py)
            raise YedekHatasi("model", f"{kod} {hata}")
        if kod == 400 and semalar and "tool" in hata.lower():
            # model geçersiz bir araç çağrısı üretti: araçsız bir kez daha dene, en azından cevap versin
            logging.warning("Groq geçersiz araç çağrısı üretti, araçsız tekrar deneniyor: %s", hata[:200])
            return self._istek(mesajlar)
        raise YedekHatasi("diger", f"{kod} {hata}")

    @staticmethod
    def _hata_metni(r) -> str:
        try:
            return str((r.json().get("error") or {}).get("message", ""))
        except Exception:
            return ""

    def _arac_calistir(self, cagri: dict) -> str:
        fonk = cagri.get("function") or {}
        ad = fonk.get("name", "")
        if ad in GEMINI_GEREKEN:
            return GEMINI_GEREKEN[ad]
        f = self.araclar.get(ad)
        if f is None:
            return f"Hata: '{ad}' adında bir araç yok."
        try:
            argumanlar = json.loads(fonk.get("arguments") or "{}")
            if not isinstance(argumanlar, dict):
                raise ValueError("argümanlar bir nesne değil")
        except ValueError as e:
            return f"Hata: argümanlar geçerli JSON değil ({e}). Aracı doğru argümanlarla yeniden çağır."
        try:
            return dis_icerik.kirp(_metin(f(**argumanlar)), SONUC_SINIRI, _kirp)
        except TypeError as e:
            return f"Hata: argümanlar uymadı ({e})."
        except Exception as e:
            logging.exception("Araç hatası (Groq): %s", ad)
            return f"Hata: {e}"

    def sor(self, metin: str, onceki: str = "") -> str:
        """Cevap metni; olmazsa YedekHatasi. Araç çağrıları aynı (onaylı) fonksiyonlarla yerelde çalışır.
        onceki: bu komutta Gemini'nin zaten çalıştırdığı araçlar (KomutKaydi.ozet)."""
        from .beyin import sistem_metni_kisa
        mesajlar = [{"role": "system", "content": sistem_metni_kisa(self.hafiza, self.gecmis)}]
        if onceki:
            mesajlar.append({"role": "system", "content": _kirp(onceki, 800)})
        mesajlar.append({"role": "user", "content": metin})
        semalar = self.sec(metin)
        for _ in range(AZAMI_ARAC_TURU + 1):
            m = self._istek(mesajlar, semalar)
            cagrilar = m.get("tool_calls") or []
            if not cagrilar:
                return (m.get("content") or "").strip() or "Tamamdır."
            mesajlar.append({"role": "assistant", "content": m.get("content") or "", "tool_calls": cagrilar})
            for c in cagrilar:
                mesajlar.append({"role": "tool", "tool_call_id": c.get("id", ""),
                                 "content": self._arac_calistir(c)})
        m = self._istek(mesajlar)  # çok fazla araç turu: son sözü araçsız söylesin
        return (m.get("content") or "").strip() or "Tamamdır."


# ---------------------------------------------------------------- bekleme ve yönlendirme


class Bekleme:
    """Gemini kota beklemesi. saat: time.monotonic yerine (testlerde sahte saat)."""

    def __init__(self, dakika: float | None = None, saat=None):
        self.dakika = config.YEDEK_BEKLEME_DK if dakika is None else dakika
        self._saat = saat or time.monotonic
        self._bitis = {"gemini": 0.0, "live": 0.0}

    def beklemede(self, kim: str = "gemini") -> bool:
        simdi = self._saat()
        return simdi < self._bitis["gemini"] or (kim == "live" and simdi < self._bitis["live"])

    def kota_doldu(self, kim: str = "gemini") -> None:
        self._bitis[kim] = self._saat() + self.dakika * 60
        logging.info("Gemini %s kotası doldu: %s dakika yedek beyin kullanılacak", kim, self.dakika)

    def temizle(self, kim: str = "gemini") -> None:
        self._bitis[kim] = 0.0


@dataclass
class Sonuc:
    yol: str          # "live" (cevabı Live kendisi söyledi), "klasik", "groq" ya da "hata"
    cevap: str = ""   # live dışındakilerde söylenecek metin


class Yonlendirici:
    def __init__(self, live=None, klasik=None, groq=None, bekleme: Bekleme | None = None,
                 yedek_goster=None, bilgi=None, gemini_mesaji=None, komut_kaydi: KomutKaydi | None = None,
                 mod: str | None = None, koruma=None):
        """live(metin): Live oturumu (cevabı kendisi söyler), olmazsa hata fırlatır. klasik(metin) -> cevap,
        olmazsa hata fırlatır. groq(metin) -> cevap ya da YedekHatasi; None ise yedek yok (bugünkü davranış).
        yedek_goster(bool): HUD'daki "Yedek beyin: Groq" yazısı. gemini_mesaji(hata): Groq yokken söylenecek mesaj.
        komut_kaydi: araçları saran iki kez çalışma koruması (her komutta sıfırlanır).
        mod: "otomatik" | "groq" (Gemini hiç denenmez) | "gemini" (Groq hiç kullanılmaz); varsayılan config.BEYIN.
        koruma: model emekliliği koruması (lotus/model_koruma.py): model kapandıysa yeni model aranır; kapanmış ve
        yenisi bulunamamışsa o beyin hiç denenmez (doğrudan yedek akış)."""
        mod = (mod or config.BEYIN or "otomatik").strip().lower()
        if mod not in ("otomatik", "groq", "gemini"):
            logging.warning("Bilinmeyen BEYIN ayarı %r, otomatik kullanılıyor", mod)
            mod = "otomatik"
        if mod == "groq" and groq is None:
            logging.warning("BEYIN=groq ama GROQ_API_KEY yok: otomatik (sadece Gemini) kullanılıyor")
            if bilgi:
                bilgi("BEYIN=groq ama Groq anahtarı yok; Gemini kullanılıyor")
            mod = "otomatik"
        if mod == "gemini":
            groq = None
        self.mod = mod
        self.koruma = koruma
        self.komut_kaydi = komut_kaydi
        self.live, self.klasik, self.groq = live, klasik, groq
        # Gemini hiç yok (sadece Groq anahtarı): Groq yedek değil, tek beyin. HUD "Beyin: Groq" yazar.
        self.yalniz_groq = groq is not None and live is None and klasik is None
        self.bekleme = bekleme or Bekleme()
        self._yedek_goster = yedek_goster or (lambda acik, tek=False: None)
        self._bilgi = bilgi or (lambda m: None)
        self._gemini_mesaji = gemini_mesaji or (lambda e: "Bağlantıda bir sorun oldu.")
        self._yedekte = False  # HUD yazısı başta gizli
        durum.gemini_beklemede = lambda: self.groq is not None and (self.mod == "groq" or self.bekleme.beklemede())
        if self.mod == "groq":
            self._yedek(True)  # elle seçildi: yazı baştan görünsün

    def _yedek(self, acik: bool) -> None:
        durum.yedek_aktif = acik
        if acik != self._yedekte:
            self._yedekte = acik
            if self.yalniz_groq:
                self._yedek_goster(acik, tek=True)
            else:
                self._yedek_goster(acik)

    def _kullanilamaz(self, tur: str) -> bool:
        return self.koruma is not None and self.koruma.kullanilamaz(tur)

    def _model_hatasi(self, tur: str, e: BaseException) -> None:
        if self.koruma is not None:
            try:
                self.koruma.model_hatasi(tur, e)
            except Exception:  # noqa: BLE001  koruma asla cevap akışını bozmasın
                logging.exception("model koruması")

    def live_denenecek(self) -> bool:
        """Bir sonraki komut Live ile denenecek mi? (önceden bağlanma kararı için; calistir ile aynı koşullar)"""
        yedek_var = self.groq is not None
        return (self.mod != "groq" and self.live is not None and not self._kullanilamaz("live")
                and not (yedek_var and (self.bekleme.beklemede() or self.bekleme.beklemede("live"))))

    def calistir(self, metin: str) -> Sonuc:
        if self.komut_kaydi is not None:
            self.komut_kaydi.basla()  # yeni komut: önceki komutun araç kayıtları silinir
        yedek_var = self.groq is not None
        gemini_hatalari = []
        if self.mod != "groq" and not (yedek_var and self.bekleme.beklemede()):
            if (self.live is not None and not self._kullanilamaz("live")
                    and not (yedek_var and self.bekleme.beklemede("live"))):
                try:
                    self._yedek(False)
                    self.live(metin)
                    return Sonuc("live")
                except Exception as e:
                    logging.warning("Canlı bağlantı kurulamadı: %s: %s", type(e).__name__, e)
                    self._bilgi(f"Canlı bağlantı kurulamadı, klasik moda geçildi ({type(e).__name__})")
                    gemini_hatalari.append(e)
                    self._model_hatasi("live", e)
                    if yedek_var and kota_hatasi_mi(e):
                        self.bekleme.kota_doldu("live")
            if self.klasik is not None and not self._kullanilamaz("klasik"):
                try:
                    self._yedek(False)
                    cevap = self.klasik(metin)
                    return Sonuc("klasik", cevap)
                except Exception as e:
                    logging.warning("Gemini klasik başarısız: %s: %s", type(e).__name__, e)
                    gemini_hatalari.append(e)
                    self._model_hatasi("klasik", e)
                    if yedek_var and kota_hatasi_mi(e):
                        self.bekleme.kota_doldu("gemini")
        if not yedek_var or self._kullanilamaz("groq"):
            self._yedek(False)
            if not gemini_hatalari and self._kullanilamaz("klasik"):
                return Sonuc("hata", MODEL_YOK_MESAJI)
            return Sonuc("hata", self._gemini_mesaji(gemini_hatalari[-1]) if gemini_hatalari else GENEL_MESAJ)
        try:
            self._yedek(True)
            if not self.yalniz_groq:
                self._bilgi("Yedek beyin: Groq")
            onceki = self.komut_kaydi.ozet() if self.komut_kaydi is not None else ""
            return Sonuc("groq", self.groq(metin, onceki) if onceki else self.groq(metin))
        except Exception as e:
            logging.warning("Groq da başarısız: %s", e)
            self._model_hatasi("groq", e)
            return Sonuc("hata", self._mesaj(gemini_hatalari, e))

    def _mesaj(self, gemini_hatalari: list, groq_hatasi: BaseException) -> str:
        if self.mod == "groq":  # Gemini hiç denenmedi: "ana beynime de ulaşamadım" deme
            if ag_hatasi_mi(groq_hatasi):
                return AG_MESAJI
            if kota_hatasi_mi(groq_hatasi):
                return YEDEK_KOTA_MESAJI
            if isinstance(groq_hatasi, YedekHatasi) and groq_hatasi.tur == "anahtar":
                return "Yedek beyin (Groq) anahtarım geçersiz görünüyor. Ayarlardan kontrol et."
            if isinstance(groq_hatasi, YedekHatasi) and groq_hatasi.tur == "boyut":
                return "Bu istek yedek beynin dakikalık sınırına sığmadı. Biraz bekleyip daha kısa bir şey sor."
            return "Yedek beynime şu an ulaşamadım, biraz sonra tekrar dene."
        gemini_kotada = self.bekleme.beklemede() or any(kota_hatasi_mi(h) for h in gemini_hatalari)
        if kota_hatasi_mi(groq_hatasi) and gemini_kotada:
            return KOTA_MESAJI
        if ag_hatasi_mi(groq_hatasi) and (not gemini_hatalari or all(ag_hatasi_mi(h) for h in gemini_hatalari)):
            return AG_MESAJI
        if kota_hatasi_mi(groq_hatasi):
            return YEDEK_ANA_MESAJI
        if isinstance(groq_hatasi, YedekHatasi) and groq_hatasi.tur == "boyut":
            return "Bu istek yedek beynin dakikalık sınırına sığmadı. Biraz bekleyip daha kısa bir şey sor."
        if isinstance(groq_hatasi, YedekHatasi) and groq_hatasi.tur == "anahtar":
            return "Yedek beyin (Groq) anahtarım geçersiz görünüyor. Ayarlardan kontrol et."
        return GENEL_MESAJ
