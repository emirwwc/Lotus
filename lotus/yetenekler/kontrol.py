"""Bilgisayar kontrolü: pano, klavye ve pencereler."""
import ctypes
import time
from ctypes import wintypes

import keyboard
import pyperclip

from .. import kapilar
from ..onay import Hata

u = ctypes.windll.user32
dwm = ctypes.windll.dwmapi
WM_CLOSE, SW_MIN, SW_MAX, SW_RESTORE = 0x0010, 6, 3, 9
GWL_EXSTYLE, WS_EX_TOOLWINDOW, DWMWA_CLOAKED = -20, 0x80, 14
GIZLI_BASLIKLAR = {"Program Manager", "Lotus", "Windows Input Experience", "Microsoft Text Input Application"}


def _baslik(h) -> str:
    n = u.GetWindowTextLengthW(h)
    tampon = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(h, tampon, n + 1)
    return tampon.value


def _gercek_pencere(h) -> bool:
    if not u.IsWindowVisible(h) or not _baslik(h).strip() or _baslik(h) in GIZLI_BASLIKLAR:
        return False
    if u.GetWindowLongW(h, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
        return False
    gizli = ctypes.c_int(0)
    dwm.DwmGetWindowAttribute(h, DWMWA_CLOAKED, ctypes.byref(gizli), ctypes.sizeof(gizli))
    return gizli.value == 0


def pencereler() -> list:
    """Görünür pencereler, en üstteki önce."""
    sonuc = []
    geri = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _):
        if _gercek_pencere(h):
            sonuc.append(h)
        return True

    u.EnumWindows(geri(cb), 0)
    return sonuc


def hedef_pencere():
    """Kullanıcının üzerinde çalıştığı pencere (Lotus'un kendi penceresi hariç)."""
    on = u.GetForegroundWindow()
    if on and _gercek_pencere(on):
        return on
    liste = pencereler()
    return liste[0] if liste else None


def _bul(baslik_parcasi: str):
    aranan = baslik_parcasi.lower().strip()
    if not aranan:
        return hedef_pencere()
    return next((h for h in pencereler() if aranan in _baslik(h).lower()), None)


def _one_getir(h) -> None:
    u.keybd_event(0x12, 0, 0, 0)  # Alt: Windows'un odak çalma kısıtını aşmak için
    u.keybd_event(0x12, 0, 2, 0)
    if u.IsIconic(h):
        u.ShowWindow(h, SW_RESTORE)
    u.SetForegroundWindow(h)
    # pencere gerçekten öne gelene ve klavye odağını alana kadar bekle (yoksa ilk tuşlar kaybolur)
    bitis = time.time() + 1.0
    while u.GetForegroundWindow() != h and time.time() < bitis:
        time.sleep(0.03)
    time.sleep(0.25)


def _pencere_engeli(h):
    """Bu pencereye yazı/tuş gönderilmemeliyse kullanıcıya söylenecek Hata, yoksa None."""
    from .. import dis_icerik
    ne = kapilar.yasak_pencere(h, kirli=dis_icerik.kirli())
    return Hata(kapilar.PENCERE_RED.format(ne=ne)) if ne else None


def araclar() -> list:
    def pano_oku() -> str:
        """Panoya kopyalanmış metni okur (kullanıcı 'kopyaladığım şeye bak', 'panodakini düzelt' dediğinde).
        Panodaki LİNK ya da MESAJ soruluyorsa ('panodaki link ne', 'panodaki mesaja bak') bunu değil
        panodaki_mesaji_kontrol_et'i kullan."""
        metin = pyperclip.paste()
        return metin[:6000] if metin.strip() else Hata("Pano boş ya da metin içermiyor.")

    def pano_yaz(metin: str) -> str:
        """Verilen metni panoya kopyalar (kullanıcı Ctrl+V ile yapıştırabilir)."""
        pyperclip.copy(metin)
        return "Panoya kopyalandı."

    def yazi_yaz(metin: str) -> str:
        """Kullanıcının çalıştığı pencereye (Lotus hariç en öndeki) klavyeyle yazı yazar. Konsol/terminal, Çalıştır
        kutusu, Başlat araması, Dosya Gezgini ve Görev Yöneticisi'ne güvenlik nedeniyle yazmaz."""
        h = hedef_pencere()
        if not h:
            return Hata("Yazı yazılacak bir pencere bulamadım.")
        engel = _pencere_engeli(h)
        if engel:
            return engel
        _one_getir(h)
        engel = _pencere_engeli(u.GetForegroundWindow())  # öne gelen pencere değiştiyse (ör. Başlat açıldı)
        if engel:
            return engel
        keyboard.write(metin, delay=0.004)
        return f"'{_baslik(h)}' penceresine yazıldı."

    def tus_bas(kombinasyon: str) -> str:
        """Kullanıcının çalıştığı pencerede bir tuş ya da kısayol basar. Örnekler: 'enter', 'ctrl+s', 'ctrl+shift+t',
        'alt+tab', 'space', 'f5'. Birden fazla adım için virgülle ayır: 'ctrl+a, ctrl+c'."""
        try:
            keyboard.parse_hotkey(kombinasyon)
        except ValueError:
            return Hata(f"'{kombinasyon}' geçerli bir tuş kombinasyonu değil.")
        neden = kapilar.yasak_tus(kombinasyon)
        if neden:
            return Hata(kapilar.TUS_RED.format(neden=neden))
        h = hedef_pencere()
        engel = _pencere_engeli(h)
        if engel:
            return engel
        if h:
            _one_getir(h)
            engel = _pencere_engeli(u.GetForegroundWindow())
            if engel:
                return engel
        keyboard.send(kombinasyon)
        return f"{kombinasyon} basıldı" + (f" ('{_baslik(h)}')." if h else ".")

    def pencereleri_listele() -> str:
        """Açık pencerelerin başlıklarını listeler (en öndeki önce)."""
        return "\n".join(_baslik(h) for h in pencereler()[:25]) or "Açık pencere yok."

    def pencereye_gec(baslik_parcasi: str) -> str:
        """Başlığında verilen metin geçen pencereyi öne getirir (ör. 'chrome', 'discord', 'not defteri')."""
        h = _bul(baslik_parcasi)
        if not h:
            return Hata(f"Başlığında '{baslik_parcasi}' geçen pencere yok.")
        _one_getir(h)
        return f"'{_baslik(h)}' öne getirildi."

    def pencere_ayarla(islem: str, baslik_parcasi: str) -> str:
        """Bir pencereyi küçültür, büyütür ya da eski boyutuna getirir. islem: 'kucult', 'buyut' veya 'eski_boyut'.
        baslik_parcasi: pencere başlığından bir parça; boş metin verirsen kullanıcının çalıştığı pencere."""
        h = _bul(baslik_parcasi)
        if not h:
            return Hata("Pencere bulunamadı.")
        komut = {"kucult": SW_MIN, "buyut": SW_MAX, "eski_boyut": SW_RESTORE}.get(islem.strip().lower())
        if komut is None:
            return Hata("islem 'kucult', 'buyut' ya da 'eski_boyut' olmalı.")
        u.ShowWindow(h, komut)
        return f"'{_baslik(h)}': {islem}."

    def pencere_kapat(baslik_parcasi: str) -> str:
        """Bir pencereyi normal şekilde kapatır (kaydedilmemiş iş varsa uygulama sorar).
        baslik_parcasi boşsa kullanıcının çalıştığı pencere. Tarayıcıda bir video ya da sekme için KULLANMA
        (bütün tarayıcı kapanır): video için video_kapat, sekme için sekme_kapat."""
        h = _bul(baslik_parcasi)
        if not h:
            return Hata("Pencere bulunamadı.")
        ad = _baslik(h)
        u.PostMessageW(h, WM_CLOSE, 0, 0)
        return f"'{ad}' penceresine kapat komutu gönderildi."

    return [pano_oku, pano_yaz, yazi_yaz, tus_bas, pencereleri_listele, pencereye_gec, pencere_ayarla, pencere_kapat]
