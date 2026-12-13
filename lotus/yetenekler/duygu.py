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


class Duygu:
    def __init__(self, arayuz=None, sakaya_acik=lambda: True):
        """sakaya_acik(): kişilik şakaya izin veriyor mu (ciddi mod ya da espri 0 ise False)."""
        self.arayuz = arayuz
        self.sakaya_acik = sakaya_acik

    def araclar(self) -> list:
        def duygu_goster(duygu: str, sure: float = 4) -> str:
            """Ekrandaki nilüferde birkaç saniyelik bir duygu gösterir; başka hiçbir şey yapmaz. Gerçekten bir
            duygu yaşadığında cevabının BAŞINDA çağır, sonra normal konuş; her cevapta değil. duygu: 'mutlu'
            (iltifat), 'utangac' (sevgi sözü), 'kiskanc' (başka asistanla kıyaslama; şakacı), 'uzgun' (kötü haber),
            'kus' (kabalık; birkaç saniye), 'saskin' (ilginç bilgi), 'heyecanli' (oyun daveti), 'endiseli'
            (kullanıcının sağlığı ya da endişesi). sure: saniye (2-8, varsayılan 4)."""
            ad, sn = duygu_adi(duygu), sure_sinirla(sure)
            if ad in SAKACI and (ciddi_an_mi() or not self.sakaya_acik()):
                return "Şu an şakacı duygu gösterilmedi; sakin ve ciddi konuş."
            if self.arayuz is not None:
                self.arayuz.ifade(ad, sn)
            if ad == "normal":
                return "Bu duygu tanınmadı; ifade normal kaldı. Konuşmaya devam et."
            return f"Ekranda {ad} gösteriliyor. Şimdi cevabını ver."

        return [duygu_goster]
