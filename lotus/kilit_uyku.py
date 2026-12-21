"""Windows kilidi ve uyku: açık kamera ikisinde de kapanır (lotus/yetenekler/gorme.py).

Pencere ya da yönetici izni gerekmez:
- kilitli_mi(): oturumun kilit durumu WTS'den sorulur.
- UykuIzle: uykudan hemen önce Windows haber verir (PowerRegisterSuspendResumeNotification). Haber gelmezse
  uyudu_mu() uyanınca anlar: uykuda geçen süre "yansız" sayaçta (QueryUnbiasedInterruptTime) sayılmaz.
"""
import ctypes
import logging
from ctypes import wintypes

PBT_APMSUSPEND = 0x0004
_UYKU_PAYI = 2.0  # sn: iki sayaç arasındaki fark bundan çok büyürse bilgisayar uyumuştur


def kilitli_mi() -> bool:
    """Windows oturumu kilitli mi? (okunamazsa False)"""
    try:
        wts = ctypes.WinDLL("wtsapi32")
        sor = wts.WTSQuerySessionInformationW
        sor.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p),
                        ctypes.POINTER(wintypes.DWORD)]
        wts.WTSFreeMemory.argtypes = [ctypes.c_void_p]
        tampon, boyut = ctypes.c_void_p(), wintypes.DWORD()
        if not sor(None, 0xFFFFFFFF, 25, ctypes.byref(tampon), ctypes.byref(boyut)):  # 25: WTSSessionInfoEx
            return False
        try:
            veri = ctypes.string_at(tampon, min(boyut.value, 20))
        finally:
            wts.WTSFreeMemory(tampon)
        # WTSINFOEXW: Level(0) | 8: SessionId, 12: SessionState, 16: SessionFlags (0 kilitli, 1 açık)
        return (len(veri) == 20 and int.from_bytes(veri[:4], "little") == 1
                and int.from_bytes(veri[16:20], "little") == 0)
    except (OSError, AttributeError):
        return False


def _sayaclar() -> tuple[float, float]:
    """(uyku dahil, uyku hariç) açılıştan beri geçen saniye."""
    k = ctypes.windll.kernel32
    k.GetTickCount64.restype = ctypes.c_ulonglong
    yansiz = ctypes.c_ulonglong()
    k.QueryUnbiasedInterruptTime(ctypes.byref(yansiz))
    return k.GetTickCount64() / 1000, yansiz.value / 1e7


class UykuIzle:
    """Kamera açıkken kurulur, kapanınca birak() ile kaldırılır. uyuyor(): uykudan hemen önce çağrılır."""

    def __init__(self, uyuyor, sayaclar=_sayaclar):
        self._sayaclar = sayaclar
        self._fark = self._olc()
        self._tutamac = None
        try:
            tur = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG, ctypes.c_void_p)

            def haber(_baglam, olay, _ayar):
                if olay == PBT_APMSUSPEND:
                    try:
                        uyuyor()
                    except Exception:  # noqa: BLE001  Windows'un iş parçacığına hata kaçmasın
                        pass
                return 0

            class Abone(ctypes.Structure):
                _fields_ = [("geri", tur), ("baglam", ctypes.c_void_p)]
            self._abone = Abone(tur(haber), None)  # başvuru tutulmalı: Windows bu adresi çağırır
            self._dll = ctypes.WinDLL("powrprof")
            tutamac = ctypes.c_void_p()
            if self._dll.PowerRegisterSuspendResumeNotification(2, ctypes.byref(self._abone),  # 2: geri çağırma
                                                                ctypes.byref(tutamac)) == 0:
                self._tutamac = tutamac
        except (OSError, AttributeError):
            logging.info("Uyku bildirimi kurulamadı; uyku uyanınca anlaşılacak")

    def _olc(self) -> float:
        toplam, uyanik = self._sayaclar()
        return toplam - uyanik

    def uyudu_mu(self) -> bool:
        return self._olc() - self._fark > _UYKU_PAYI

    def birak(self) -> None:
        tutamac, self._tutamac = self._tutamac, None
        if tutamac is not None:
            self._dll.PowerUnregisterSuspendResumeNotification(tutamac)
