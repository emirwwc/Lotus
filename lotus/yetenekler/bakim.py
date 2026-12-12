"""Bilgisayar bakımı: rapor (salt okunur) ve onaylı temizlik."""
import ctypes
import os
import shutil
import time
import winreg
from pathlib import Path

import psutil

from ..onay import RED_MESAJI, Hata

TEMP = Path(os.environ.get("TEMP", r"C:\Windows\Temp"))
EV = Path.home()


def _boyut(yol: Path) -> int:
    toplam = 0
    for kok, _, dosyalar in os.walk(yol, onerror=lambda e: None):
        for d in dosyalar:
            try:
                toplam += os.path.getsize(os.path.join(kok, d))
            except OSError:
                pass
    return toplam


def _mb(b: int) -> str:
    return f"{b / 2**30:.1f} GB" if b >= 2**30 else f"{round(b / 2**20)} MB"


def _eski_temp_dosyalari(gun: float = 1):
    """TEMP içindeki, en az `gun` gündür değişmemiş dosyalar (yeni dosyalar çalışan programlarındır)."""
    sinir = time.time() - gun * 86400
    for kok, _, dosyalar in os.walk(TEMP, onerror=lambda e: None):
        for d in dosyalar:
            yol = os.path.join(kok, d)
            try:
                st = os.stat(yol)
                if st.st_mtime < sinir:
                    yield yol, st.st_size
            except OSError:
                pass


class _SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("i64Size", ctypes.c_int64), ("i64NumItems", ctypes.c_int64)]


def _geri_donusum() -> tuple:
    bilgi = _SHQUERYRBINFO()
    bilgi.cbSize = ctypes.sizeof(bilgi)
    ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(bilgi))
    return bilgi.i64Size, bilgi.i64NumItems


def _baslangic_programlari() -> list:
    adlar = []
    for kok, yol in [(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"),
                     (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run")]:
        try:
            with winreg.OpenKey(kok, yol) as anahtar:
                i = 0
                while True:
                    try:
                        adlar.append(winreg.EnumValue(anahtar, i)[0])
                        i += 1
                    except OSError:
                        break
        except OSError:
            pass
    klasor = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup"
    if klasor.is_dir():
        adlar += [p.stem for p in klasor.iterdir() if p.suffix.lower() == ".lnk"]
    return sorted(set(adlar))


def araclar(onay) -> list:
    def bakim_raporu() -> str:
        """Bilgisayarın bakım raporu: disk doluluğu, geçici dosyalar, geri dönüşüm kutusu, ne zamandır açık olduğu,
        başlangıçta açılan programlar, RAM. 'Bilgisayarıma bakım yap', 'bilgisayar neden yavaş' gibi isteklerde kullan
        ve sonuca göre öneri sun (temizlik için gecici_dosyalari_temizle / geri_donusum_kutusunu_bosalt)."""
        satirlar = []
        for d in psutil.disk_partitions():
            try:
                k = psutil.disk_usage(d.mountpoint)
                uyari = " (DOLMAK ÜZERE)" if k.percent >= 90 else ""
                satirlar.append(f"{d.mountpoint} diski: yüzde {round(k.percent)} dolu, {_mb(k.free)} boş{uyari}")
            except OSError:
                pass
        temp_boyut = sum(b for _, b in _eski_temp_dosyalari())
        satirlar.append(f"Silinebilir geçici dosyalar (1 günden eski): {_mb(temp_boyut)}")
        rb_boyut, rb_adet = _geri_donusum()
        satirlar.append(f"Geri dönüşüm kutusu: {rb_adet} öğe, {_mb(rb_boyut)}")
        acik_gun = (time.time() - psutil.boot_time()) / 86400
        satirlar.append(f"Bilgisayar {acik_gun:.1f} gündür yeniden başlatılmadı"
                        + (" (yeniden başlatmak iyi olur)" if acik_gun > 5 else ""))
        bellek = psutil.virtual_memory()
        satirlar.append(f"RAM: yüzde {round(bellek.percent)} dolu ({_mb(bellek.available)} boş)")
        baslangic = _baslangic_programlari()
        satirlar.append(f"Başlangıçta açılan programlar ({len(baslangic)}): " + ", ".join(baslangic))
        return "\n".join(satirlar)

    def buyuk_dosyalari_bul() -> str:
        """Kişisel klasörlerde ve D: sürücüsünde 300 MB'tan büyük en büyük 15 dosyayı listeler (yer açmak için)."""
        from .. import araclar as temel
        bulunan = []
        for kok in temel._arama_kokleri():
            for p in temel._gez(kok, 5, 30000):
                try:
                    b = p.stat().st_size
                    if b > 300 * 2**20:
                        bulunan.append((b, str(p)))
                except OSError:
                    pass
        bulunan.sort(reverse=True)
        return "\n".join(f"{_mb(b)}  {yol}" for b, yol in bulunan[:15]) or "300 MB'tan büyük dosya yok."

    def gecici_dosyalari_temizle() -> str:
        """Windows'un geçici dosyalar klasöründeki (TEMP) 1 günden eski dosyaları siler. Önce kullanıcıya ne kadar
        yer açılacağı gösterilip onay sorulur. Kullanımdaki dosyalar atlanır."""
        dosyalar = list(_eski_temp_dosyalari())
        toplam = sum(b for _, b in dosyalar)
        if not dosyalar:
            return Hata("Silinecek eski geçici dosya yok.")
        if onay is not None and not onay.iste(
                "Geçici dosyalar silinsin mi?",
                f"{len(dosyalar)} dosya, toplam {_mb(toplam)}\nKlasör: {TEMP}\n"
                "Sadece 1 günden eski dosyalar. Kullanımda olanlar atlanır.\n\nÖrnekler:\n"
                + "\n".join(os.path.relpath(y, TEMP) for y, _ in dosyalar[:15])):
            return RED_MESAJI
        silinen = 0
        for yol, b in dosyalar:
            try:
                os.remove(yol)
                silinen += b
            except OSError:
                pass
        for kok, klasorler, _ in os.walk(TEMP, topdown=False, onerror=lambda e: None):  # boş klasörler
            for k in klasorler:
                try:
                    os.rmdir(os.path.join(kok, k))
                except OSError:
                    pass
        return f"{_mb(silinen)} geçici dosya silindi."

    def geri_donusum_kutusunu_bosalt() -> str:
        """Geri dönüşüm kutusunu boşaltır (geri alınamaz). Önce onay sorulur."""
        boyut, adet = _geri_donusum()
        if adet == 0:
            return Hata("Geri dönüşüm kutusu zaten boş.")
        if onay is not None and not onay.iste("Geri dönüşüm kutusu boşaltılsın mı?",
                                              f"{adet} öğe, {_mb(boyut)}. Bu işlem GERİ ALINAMAZ."):
            return RED_MESAJI
        ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x7)  # onay penceresi/ses/ilerleme yok
        return f"Geri dönüşüm kutusu boşaltıldı, {_mb(boyut)} yer açıldı."

    gecici_dosyalari_temizle.kendi_onayi = True
    geri_donusum_kutusunu_bosalt.kendi_onayi = True
    return [bakim_raporu, buyuk_dosyalari_bul, gecici_dosyalari_temizle, geri_donusum_kutusunu_bosalt]
