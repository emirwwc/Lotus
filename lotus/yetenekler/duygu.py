"""Anlık duygular: Lotus konuşmanın gidişine göre HUD'daki nilüferde birkaç saniyelik bir duygu gösterir
(renk, hareket ve gözler). Günün ruh hali kalıcı ifade olarak kalır; anlık duygu birkaç saniye onun üstüne biner.

duygu_goster yalnızca ekrandaki ifadeyi değiştirir: hiçbir şey açmaz, göndermez, onay gerektirmez ve anında döner.
"""
import time

from .. import durum
from ..yardimci import tr_sade

ANLIK_DUYGULAR = ("mutlu", "utangac", "kiskanc", "uzgun", "kus", "saskin", "heyecanli", "endiseli")
# Şakacı duygular: ciddi anlarda (deprem bildirimi), ciddi kişilik modunda ve espri seviyesi 0 iken gösterilmez.
SAKACI = frozenset({"kiskanc", "kus", "heyecanli"})
EN_AZ_SN, EN_COK_SN, VARSAYILAN_SN = 2.0, 8.0, 4.0
CIDDI_AN_SN = 120  # deprem kartından sonra bu kadar saniye şakacı duygu yok


def ciddi_an(sure: float = CIDDI_AN_SN) -> None:
    """Deprem bildirimi ya da deprem listesi gösterildi: bir süre şakacı duygu gösterilmesin."""
    durum.ciddi_an_bitis = time.monotonic() + sure


def ciddi_an_mi() -> bool:
    return time.monotonic() < durum.ciddi_an_bitis


def duygu_adi(duygu) -> str:
    """'Kıskanç', 'ÜZGÜN', ' şaşkın ' → ANLIK_DUYGULAR'daki ad; tanınmazsa 'normal'."""
    ad = tr_sade(str(duygu or "")).strip().replace(" ", "")
    return ad if ad in ANLIK_DUYGULAR else "normal"


def sure_sinirla(sure) -> float:
    try:
        s = float(sure)
    except (TypeError, ValueError):
        return VARSAYILAN_SN
    if s != s:  # NaN
        return VARSAYILAN_SN
    return max(EN_AZ_SN, min(EN_COK_SN, s))


ONCEKI_SOZ = 4           # dönüş metnine eklenen önceki cümle sayısı
DONUS_SINIRI = 700       # dönüş metninin en fazla uzunluğu (karakter)
BEKLEME_SN = 90          # duygu_goster'dan sonra cevap bu sürede gelmezse cümle kaydedilmez

_dinleyici = None  # etkin Duygu'nun cevap_geldi'si (tum_araclar her kuruluşta yenisini bağlar)


def cevap_verildi(metin: str) -> None:
    """Lotus'un bir cevabı kesinleşti (Live: tur sonu transkripti; klasik/Groq: cevap metni)."""
    if _dinleyici is not None and metin:
        try:
            _dinleyici(metin)
        except Exception:
            import logging
            logging.exception("Duygu cümlesi kaydedilemedi")  # içerik yazılmaz


def ilk_cumle(metin: str) -> str:
    """Cevabın ilk cümlesi (çok kısaysa ikincisiyle birlikte), en fazla 120 karakter."""
    import re
    metin = " ".join(str(metin or "").split())
    parcalar = re.split(r"(?<=[.!?…])\s+", metin)
    cumle = parcalar[0]
    if len(cumle) < 12 and len(parcalar) > 1:
        cumle += " " + parcalar[1]
    return cumle[:120].strip()


class Duygu:
    def __init__(self, arayuz=None, sakaya_acik=lambda: True, kisilik=None):
        """sakaya_acik(): kişilik şakaya izin veriyor mu (ciddi mod ya da espri 0 ise False).
        kisilik: duygu cümlelerinin saklandığı Kisilik (duygu_sozleri / duygu_sozu_kaydet); None ise saklanmaz."""
        global _dinleyici
        self.arayuz = arayuz
        self.sakaya_acik = sakaya_acik
        self.kisilik = kisilik
        self._bekleyen = None  # (duygu, zaman): sonraki cevabın ilk cümlesi bu duyguya kaydedilecek
        _dinleyici = self.cevap_geldi

    def cevap_geldi(self, metin: str) -> None:
        bekleyen, self._bekleyen = self._bekleyen, None
        if bekleyen is None or self.kisilik is None or time.monotonic() - bekleyen[1] > BEKLEME_SN:
            return
        cumle = ilk_cumle(metin)
        if cumle:
            self.kisilik.duygu_sozu_kaydet(bekleyen[0], cumle)

    def _onceki_sozler(self, ad: str) -> str:
        if self.kisilik is None:
            return ""
        sozler = self.kisilik.duygu_sozleri(ad)[-ONCEKI_SOZ:]
        if not sozler:
            return ""
        return (" Bu duyguda daha önce şunları söyledin, bunları ve benzerlerini tekrar etme: "
                + " | ".join(f"“{x}”" for x in sozler) + ".")

    def araclar(self) -> list:
        def duygu_goster(duygu: str, sure: float = 4) -> str:
            """Ekrandaki nilüferde birkaç saniyelik bir duygu gösterir; başka hiçbir şey yapmaz. Gerçekten bir
            duygu yaşadığında cevabının BAŞINDA çağır, sonra normal konuş; her cevapta değil. Duyguyu kelimeye
            değil cümlenin anlamına göre seç: olumsuz ya da reddedici sözler (seni sevmiyorum, sıkıcısın) sevgi
            ya da iltifat değildir; söz belirsiz duyulduysa çağırma. duygu: 'mutlu' (iltifat), 'utangac' (sevgi
            sözü), 'kiskanc' (başka asistanla kıyaslama; şakacı), 'uzgun' (kötü haber ya da kırıcı söz), 'kus'
            (kabalık; birkaç saniye), 'saskin' (ilginç bilgi), 'heyecanli' (oyun daveti), 'endiseli' (kullanıcının
            sağlığı ya da endişesi). sure: saniye (2-8, varsayılan 4)."""
            ad, sn = duygu_adi(duygu), sure_sinirla(sure)
            if ad in SAKACI and (ciddi_an_mi() or not self.sakaya_acik()):
                self._bekleyen = None
                return "Şu an şakacı duygu gösterilmedi; sakin ve ciddi konuş."
            if self.arayuz is not None:
                self.arayuz.ifade(ad, sn)
            if ad == "normal":
                self._bekleyen = None
                return "Bu duygu tanınmadı; ifade normal kaldı. Konuşmaya devam et."
            self._bekleyen = (ad, time.monotonic())
            bas, son = f"Ekranda {ad} gösteriliyor.", " Şimdi cevabını o ana özgü, yeni bir cümleyle ver."
            onceki = self._onceki_sozler(ad)[:DONUS_SINIRI - len(bas) - len(son)]
            return bas + onceki + son

        return [duygu_goster]
