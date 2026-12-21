"""Mikrofona erişim: Windows gizlilik izni, mikrofonun olup olmadığı, başka uygulamanın özel kullanımı.

Mikrofon açılamazsa Lotus çökmez ve sessizce de beklemez: HUD'da nedenini söyleyen kalıcı bir uyarı görünür,
yazı kutusuyla kullanım sürer ve mikrofon arka planda YENIDEN_DENEME saniyede bir yeniden denenir. İzin kapalıyken
yalnız kayıt defterine bakılır (mikrofon açılmaz, Windows'un "mikrofon kullanılıyor" simgesi yanıp sönmez).
"""
import logging
import threading

log = logging.getLogger("lotus.mikrofon")

TAMAM, IZIN_YOK, YOK, MESGUL, HATA = "tamam", "izin_yok", "yok", "mesgul", "hata"
YAZI_ILE = "Bu arada yazı kutusunu kullanabilirsin."
MESAJLAR = {
    IZIN_YOK: ("Mikrofona erişemiyorum. Windows Ayarlar › Gizlilik ve güvenlik › Mikrofon › Masaüstü "
               f"uygulamalarının erişmesine izin ver. İzni açınca kendiliğinden yeniden denerim. {YAZI_ILE}"),
    YOK: f"Mikrofon bulunamadı. Bir mikrofon takılı ve açık mı? Kendiliğinden yeniden denerim. {YAZI_ILE}",
    MESGUL: ("Mikrofon şu an başka bir uygulama tarafından özel olarak kullanılıyor, Lotus erişemiyor. O uygulama "
             f"mikrofonu bırakınca kendiliğinden yeniden denerim. {YAZI_ILE}"),
    HATA: f"Mikrofon açılamadı. Kendiliğinden yeniden denerim. {YAZI_ILE}",
}
BAGLANDI = "Mikrofon bağlandı, artık sesle de konuşabilirsin."
YENIDEN_DENEME = 10.0  # saniye

# PortAudio hata kodları (PaErrorCode) ve Windows'un ses hata kodları
_PA_GECERSIZ_AYGIT, _PA_AYGIT_YOK, _PA_KANAL = -9996, -9985, -9998
_MME_KULLANIMDA, _MME_AYGIT_YOK, _MME_SURUCU_YOK = 4, 2, 6  # MMSYSERR_ALLOCATED / BADDEVICEID / NODRIVER
_WASAPI_KULLANIMDA = 0x8889000A - 2 ** 32  # AUDCLNT_E_DEVICE_IN_USE (işaretli)
_ERISIM_REDDI = 0x80070005 - 2 ** 32       # E_ACCESSDENIED: gizlilik ayarı WASAPI'de böyle döner


def gizlilik_engeli(winreg=None) -> bool:
    """Windows gizlilik ayarı masaüstü uygulamalarının mikrofonunu kapatmış mı? (gorme.gizlilik_engeli'nin
    mikrofon karşılığı; okunamazsa False)"""
    if winreg is None:
        try:
            import winreg
        except ImportError:
            return False
    yol = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    for kok, alt in ((winreg.HKEY_LOCAL_MACHINE, yol), (winreg.HKEY_CURRENT_USER, yol),
                     (winreg.HKEY_CURRENT_USER, yol + r"\NonPackaged")):
        try:
            with winreg.OpenKey(kok, alt) as k:
                if str(winreg.QueryValueEx(k, "Value")[0]).lower() == "deny":
                    return True
        except OSError:
            continue
    return False


def hata_turu(e: BaseException) -> str:
    """Mikrofonu açarken çıkan hatanın türü: YOK, MESGUL, IZIN_YOK ya da HATA (str(e) kullanılmaz: sounddevice
    oradan ses sürücüsünü sorgular)."""
    argumanlar = getattr(e, "args", ()) or ()
    metin = str(argumanlar[0]) if argumanlar else type(e).__name__
    kod = argumanlar[1] if len(argumanlar) > 1 and isinstance(argumanlar[1], int) else None
    ana_kod, ana_metin = None, ""
    if len(argumanlar) > 2 and isinstance(argumanlar[2], tuple) and len(argumanlar[2]) == 3:
        _, ana_kod, ana_metin = argumanlar[2]
    kucuk = f"{metin} {ana_metin}".lower()
    if ana_kod == _ERISIM_REDDI or "access is denied" in kucuk or "erişim engellendi" in kucuk:
        return IZIN_YOK
    if (kod == _PA_AYGIT_YOK or ana_kod in (_MME_KULLANIMDA, _WASAPI_KULLANIMDA)
            or "in use" in kucuk or "already allocated" in kucuk or "kullanımda" in kucuk):
        return MESGUL
    if (kod in (_PA_GECERSIZ_AYGIT, _PA_KANAL) or ana_kod in (_MME_AYGIT_YOK, _MME_SURUCU_YOK)
            or "querying device -1" in kucuk or "no input device" in kucuk or "no default" in kucuk):
        return YOK
    return HATA


def dene(ac, engel=None):
    """(durum, akış). ac(): mikrofon akışını açıp döndürür (hata fırlatabilir). İzin kapalıysa ac çağrılmaz."""
    if (engel or gizlilik_engeli)():
        return IZIN_YOK, None
    try:
        return TAMAM, ac()
    except Exception as e:  # noqa: BLE001  ses sürücüsü ne fırlatırsa fırlatsın Lotus çökmesin
        tur = hata_turu(e)
        log.warning("Mikrofon açılamadı: %s (%s)", tur, type(e).__name__)
        return tur, None


class YenidenDeneyici:
    """Mikrofon açılana kadar arka planda aralikla yeniden dener. dene_bir() True dönünce durur."""

    def __init__(self, dene_bir, aralik: float = YENIDEN_DENEME):
        self.dene_bir, self.aralik = dene_bir, aralik
        self._dur = threading.Event()
        self._is = None

    def basla(self) -> None:
        if self._is is not None and self._is.is_alive():
            return
        self._dur.clear()
        self._is = threading.Thread(target=self._dongu, daemon=True, name="mikrofon")
        self._is.start()

    def _dongu(self) -> None:
        while not self._dur.wait(self.aralik):
            try:
                if self.dene_bir():
                    return
            except Exception:  # noqa: BLE001  deneme hatası döngüyü bitirmesin
                log.exception("Mikrofon yeniden denenemedi")

    def durdur(self) -> None:
        self._dur.set()

    @property
    def calisiyor(self) -> bool:
        return self._is is not None and self._is.is_alive()
