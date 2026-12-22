"""Sistem: HUD göstergeleri (CPU/RAM/GPU/ağ), oyun modu, ağır programlar, Windows ile açılma."""
import ctypes
import logging
import os
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

import psutil

from .. import config, durum

u = ctypes.windll.user32
# Eski sürümlerin (1.3.0 ve öncesi) Başlangıç klasörüne koyduğu kısayol: yalnız taşımak/kaldırmak için
BASLANGIC = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup" / "Lotus.lnk"
# Windows ile açılma artık kabuksuz: HKCU\...\Run altında "Lotus" değeri (PowerShell/COM kısayolu yok)
RUN_ANAHTARI = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_ADI = "Lotus"
_kayit_defteri = None  # testler için sahte winreg (gerçek kayıt defterine yazılmasın)


class Sistem:
    def __init__(self, arayuz, oyun_degisti=None):
        """oyun_degisti(acik: bool): oyun modu açılıp kapanınca çağrılır."""
        self.arayuz = arayuz
        self.oyun_degisti = oyun_degisti or (lambda acik: None)
        self._gpu = None
        try:
            import pynvml
            pynvml.nvmlInit()
            self._nvml = pynvml
            self._gpu = pynvml.nvmlDeviceGetHandleByIndex(0)
        except Exception:
            logging.info("GPU bilgisi okunamıyor (NVIDIA yok ya da sürücü eski)")
        self._ag = psutil.net_io_counters()
        self._ag_zaman = time.time()
        psutil.cpu_percent(None)

    def basla(self) -> None:
        try:
            eski_kisayolu_tasi()  # 1.3.0 ve öncesinden: Başlangıç kısayolu -> Run değeri
        except Exception:  # noqa: BLE001  açılışı durdurmasın
            logging.warning("Eski Başlangıç kısayolu taşınamadı")
        threading.Thread(target=self._gosterge_dongusu, daemon=True).start()
        if config.OTOMATIK_OYUN_MODU:
            threading.Thread(target=self._oyun_dongusu, daemon=True).start()

    def olc(self) -> dict:
        simdi, ag = time.time(), psutil.net_io_counters()
        gecen = max(0.1, simdi - self._ag_zaman)
        olcum = {
            "cpu": round(psutil.cpu_percent(None)),
            "ram": round(psutil.virtual_memory().percent),
            "indir": round((ag.bytes_recv - self._ag.bytes_recv) / gecen / 1024),
            "yukle": round((ag.bytes_sent - self._ag.bytes_sent) / gecen / 1024),
            "gpu": None, "gpu_sicaklik": None,
        }
        self._ag, self._ag_zaman = ag, simdi
        if self._gpu is not None:
            try:
                olcum["gpu"] = self._nvml.nvmlDeviceGetUtilizationRates(self._gpu).gpu
                olcum["gpu_sicaklik"] = self._nvml.nvmlDeviceGetTemperature(self._gpu, 0)
            except Exception:
                pass
        return olcum

    def _gosterge_dongusu(self) -> None:
        while True:
            try:
                self.arayuz.sistem(self.olc())
            except Exception:
                logging.exception("Sistem göstergesi")
            time.sleep(2)

    # ---- oyun modu
    def oyun_modu(self, acik: bool, elle: bool) -> None:
        if elle:
            durum.oyun_modu_elle = acik
        if durum.oyun_modu != acik:
            durum.oyun_modu = acik
            self.arayuz.oyun(acik)
            self.oyun_degisti(acik)

    @staticmethod
    def tam_ekran_mi() -> bool:
        h = u.GetForegroundWindow()
        if not h:
            return False
        sinif = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(h, sinif, 64)
        if sinif.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return False
        baslik = ctypes.create_unicode_buffer(64)
        u.GetWindowTextW(h, baslik, 64)
        if baslik.value == "Lotus":
            return False
        r = wintypes.RECT()
        u.GetWindowRect(h, ctypes.byref(r))

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        u.GetMonitorInfoW(u.MonitorFromWindow(h, 2), ctypes.byref(mi))
        m = mi.rcMonitor
        return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom

    def _oyun_dongusu(self) -> None:
        while True:
            time.sleep(3)
            try:
                tam = self.tam_ekran_mi()
                if durum.oyun_modu_elle is None:
                    self.oyun_modu(tam, elle=False)
                elif durum.oyun_modu_elle is False and not tam:
                    durum.oyun_modu_elle = None  # elle kapatılan mod, tam ekrandan çıkınca otomatiğe döner
            except Exception:
                logging.exception("Oyun modu algılama")

    # ---- araçlar
    def araclar(self) -> list:
        def sistem_durumu() -> str:
            """Bilgisayarın anlık durumu: işlemci, RAM, ekran kartı kullanımı ve sıcaklığı, ağ hızı, disk."""
            o = self.olc()
            gpu = f", ekran kartı yüzde {o['gpu']} ({o['gpu_sicaklik']} derece)" if o["gpu"] is not None else ""
            disk = psutil.disk_usage("C:\\")
            return (f"İşlemci yüzde {o['cpu']}, RAM yüzde {o['ram']}{gpu}, indirme {o['indir']} KB/s, "
                    f"yükleme {o['yukle']} KB/s, C: diski yüzde {round(disk.percent)} dolu. "
                    f"Oyun modu {'açık' if durum.oyun_modu else 'kapalı'}.")

        def agir_programlar() -> str:
            """En çok RAM kullanan programları listeler (oyun öncesi bilgisayarı rahatlatmak için)."""
            toplam = {}
            for p in psutil.process_iter(["name", "memory_info"]):
                try:
                    ad = p.info["name"] or "?"
                    toplam[ad] = toplam.get(ad, 0) + p.info["memory_info"].rss
                except (psutil.Error, AttributeError):
                    continue
            sirali = sorted(toplam.items(), key=lambda x: x[1], reverse=True)[:10]
            return "\n".join(f"{ad}: {round(b / 2**20)} MB" for ad, b in sirali)

        def oyun_modu_ayarla(acik: bool) -> str:
            """Oyun modunu açar/kapatır. Açıkken Lotus HUD'u küçültür ve çok kısa cevap verir.
            Tam ekran bir oyun açılınca kendiliğinden de açılır."""
            self.oyun_modu(bool(acik), elle=True)
            return f"Oyun modu {'açıldı' if acik else 'kapatıldı'}."

        def windows_ile_acilsin(acik: bool) -> str:
            """Lotus'un bilgisayar açılınca kendiliğinden (küçültülmüş) başlayıp başlamayacağını ayarlar."""
            return baslangic_ayarla(bool(acik))[1]

        return [sistem_durumu, agir_programlar, oyun_modu_ayarla, windows_ile_acilsin]


def _reg():
    if _kayit_defteri is not None:
        return _kayit_defteri
    import winreg
    return winreg


def baslangic_komutu() -> str:
    """Run değerine yazılacak komut: .exe'de Lotus.exe, kaynak koddan pythonw.exe main.py (eski kısayolun karşılığı;
    çalışma klasörü gerekmez, main.py tam yoluyla verilir). Yollar tırnaklı (boşluklu klasörler)."""
    if config.PAKET:
        return f'"{Path(sys.executable)}" --arka-plan'
    return f'"{Path(sys.executable).with_name("pythonw.exe")}" "{config.KOK / "main.py"}" --arka-plan'


def baslangic_degeri() -> str | None:
    """Run altındaki "Lotus" değeri (yoksa None)."""
    r = _reg()
    try:
        with r.OpenKey(r.HKEY_CURRENT_USER, RUN_ANAHTARI, 0, r.KEY_READ) as k:
            deger, _ = r.QueryValueEx(k, RUN_ADI)
            return str(deger) if deger else None
    except OSError:  # anahtar ya da değer yok
        return None


def baslangic_ayarla(acik: bool) -> tuple[bool, str]:
    """Run değerini açar/kapatır (araç ve ⚙ ayarlarındaki düğme aynı yoldan geçer). (başarılı mı, mesaj)"""
    onceki = baslangicta_acik_mi()
    try:
        if acik:
            baslangica_ekle()
        else:
            baslangictan_kaldir()
    except OSError as e:
        logging.warning("Windows açılış ayarı değiştirilemedi: %s", type(e).__name__)
        return False, "Windows açılış ayarını değiştiremedim (kayıt defterine yazılamadı)."
    eski_kisayolu_kaldir()  # eski sürümün kısayolu kalırsa Lotus iki kez açılırdı
    if acik:
        return True, ("Lotus zaten Windows açılınca başlıyordu." if onceki
                      else "Lotus artık Windows açılınca kendiliğinden başlayacak.")
    return True, ("Lotus zaten Windows açılınca başlamıyordu." if not onceki
                  else "Lotus artık Windows açılınca başlamayacak.")


def baslangicta_acik_mi() -> bool:
    """Windows ile açılma açık mı (durum Run değerinden okunur)."""
    return baslangic_degeri() is not None


def baslangica_ekle() -> None:
    r = _reg()
    with r.CreateKeyEx(r.HKEY_CURRENT_USER, RUN_ANAHTARI, 0, r.KEY_SET_VALUE) as k:
        r.SetValueEx(k, RUN_ADI, 0, r.REG_SZ, baslangic_komutu())


def baslangictan_kaldir() -> None:
    r = _reg()
    try:
        with r.OpenKey(r.HKEY_CURRENT_USER, RUN_ANAHTARI, 0, r.KEY_SET_VALUE) as k:
            r.DeleteValue(k, RUN_ADI)
    except FileNotFoundError:
        pass


def _kisayol_turu(yol: Path = None) -> str | None:
    """Başlangıç klasöründeki Lotus.lnk'yi Lotus mu koymuş? "exe" / "kaynak" ya da None (başkasının kısayolu ya da
    okunamadı). Eski sürüm kısayolu hedef olarak Lotus.exe ya da pythonw.exe + main.py ve '--arka-plan' taşır."""
    yol = yol or BASLANGIC
    try:
        veri = yol.read_bytes()[:65536].lower()
    except OSError:
        return None
    metin = veri.decode("latin-1") + " " + veri.decode("utf-16-le", errors="ignore")
    if "--arka-plan" not in metin:
        return None
    if "lotus.exe" in metin:
        return "exe"
    if "pythonw.exe" in metin and "main.py" in metin:
        return "kaynak"
    return None


def eski_kisayolu_kaldir() -> bool:
    """Eski sürümün Başlangıç kısayolunu (yalnız Lotus'a aitse) kaldırır. Kaldırdıysa True."""
    if _kisayol_turu() is None:
        return False
    try:
        BASLANGIC.unlink()
        return True
    except OSError:
        logging.warning("Eski Başlangıç kısayolu kaldırılamadı")
        return False


def eski_kisayolu_tasi() -> None:
    """Açılışta: eski sürümün kısayolu bu Lotus'unsa (exe/kaynak aynı) seçim Run değerine taşınır ve kısayol
    kaldırılır. Başka bir kopyanın (ör. exe kısayolu, kaynak koddan çalışırken) kısayoluna dokunulmaz."""
    tur = _kisayol_turu()
    if tur is None or tur != ("exe" if config.PAKET else "kaynak"):
        return
    try:
        baslangica_ekle()  # önce yeni yöntem; yazılamazsa kısayol kalır (seçim kaybolmasın)
    except OSError:
        logging.warning("Windows açılış ayarı taşınamadı")
        return
    eski_kisayolu_kaldir()
