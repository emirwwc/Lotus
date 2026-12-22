"""Bir uygulamaya hedefli kısayol (Spotify, Discord): öne getir, tuştan HEMEN önce öndeki pencereyi yeniden denetle,
bas, önceki pencereye dön. Pencereler işlem adıyla bulunur; başlıkları OKUNMAZ (Discord'un başlığında mesaj
önizlemesi olabilir). Testlerde bu modülün işlevleri sahteyle değiştirilir; gerçek tuşa basılmaz."""
import ctypes
import time
from ctypes import wintypes

u = ctypes.windll.user32
dwm = ctypes.windll.dwmapi
GWL_EXSTYLE, WS_EX_TOOLWINDOW, GW_OWNER, DWMWA_CLOAKED = -20, 0x80, 4, 14
VK_CTRL, VK_SHIFT, VK_ALT = 0x11, 0x10, 0x12

YOK = "yok"            # uygulamanın görünür penceresi yok
ONDE_DEGIL = "onde_degil"  # öne gelmedi ya da tuştan hemen önce başka pencere öndeydi: basılmadı


def islem_adi(h) -> str:
    from .. import kapilar
    return kapilar._pencere_bilgisi(h)[1] if h else ""


def on_pencere() -> int:
    return int(u.GetForegroundWindow() or 0)


def uygulama_pencereleri(islemler, gorunur: bool = True) -> list:
    """Bu işlemlerin üst düzey ana pencereleri (sahibi olmayan, araç penceresi olmayan), Z sırasıyla.
    gorunur=False: tepsiye gizlenmiş pencereler de (yalnız mesaj göndermek için)."""
    bulunan = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if islem_adi(h) not in islemler or u.GetWindow(h, GW_OWNER):
            return True
        if u.GetWindowLongW(h, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
            return True
        if gorunur:
            gizli = ctypes.c_int(0)
            dwm.DwmGetWindowAttribute(h, DWMWA_CLOAKED, ctypes.byref(gizli), ctypes.sizeof(gizli))
            if not u.IsWindowVisible(h) or gizli.value:
                return True
        r = wintypes.RECT()
        u.GetWindowRect(h, ctypes.byref(r))
        if u.IsIconic(h) or (r.right - r.left >= 200 and r.bottom - r.top >= 150):
            bulunan.append(int(h))
        return True
    u.EnumWindows(cb, 0)
    return bulunan


def one_getir(h) -> bool:
    from .spotify import _one_getir
    return _one_getir(h)


def bas(tuslar: tuple) -> None:
    for vk in tuslar:
        u.keybd_event(vk, 0, 0, 0)
    for vk in reversed(tuslar):
        u.keybd_event(vk, 0, 2, 0)  # KEYEVENTF_KEYUP


def kisayol(islemler, tuslar: tuple, geri_don: bool = True) -> str | None:
    """Uygulamaya kısayol gönderir. None = basıldı; YOK ya da ONDE_DEGIL = basılmadı."""
    onceki = on_pencere()
    hedef = onceki if islem_adi(onceki) in islemler else next(iter(uygulama_pencereleri(islemler)), 0)
    if not hedef:
        return YOK
    if hedef != onceki:
        one_getir(hedef)
        time.sleep(0.05)
    on = on_pencere()
    if on != hedef or islem_adi(on) not in islemler:  # tuştan hemen önce yeniden denetim
        return ONDE_DEGIL
    bas(tuslar)
    if geri_don and onceki and onceki != hedef:
        time.sleep(0.15)
        one_getir(onceki)  # kullanıcının çalıştığı pencereye dön
    return None
