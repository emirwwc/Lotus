"""Sistem: HUD göstergeleri (CPU/RAM/GPU/ağ), oyun modu, ağır programlar, Windows ile açılma."""
import ctypes
import logging
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

import psutil

from .. import config, durum

u = ctypes.windll.user32
BASLANGIC = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup" / "Lotus.lnk"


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
            if acik:
                baslangic_kisayolu_olustur()
                return "Lotus artık Windows açılınca kendiliğinden başlayacak."
            BASLANGIC.unlink(missing_ok=True)
            return "Lotus artık Windows açılınca başlamayacak."

        return [sistem_durumu, agir_programlar, oyun_modu_ayarla, windows_ile_acilsin]


def baslangic_kisayolu_olustur() -> None:
    if config.PAKET:  # .exe: kısayol doğrudan Lotus.exe'yi açar
        hedef, argumanlar, klasor, simge = Path(sys.executable), "--arka-plan", Path(sys.executable).parent, Path(sys.executable)
    else:
        hedef, argumanlar = Path(sys.executable).with_name("pythonw.exe"), "main.py --arka-plan"
        klasor, simge = config.KOK, config.KAYNAK / "ui" / "lotus.ico"
    komut = (f"$k=(New-Object -ComObject WScript.Shell).CreateShortcut('{BASLANGIC}');"
             f"$k.TargetPath='{hedef}';$k.Arguments='{argumanlar}';$k.WorkingDirectory='{klasor}';"
             f"$k.IconLocation='{simge}';$k.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", komut], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True)
