"""Lotus'un kendiliğinden konuşması: uzun oyun, gece geç saat, mola vermeden çalışma, sabah ilk karşılaşma.

Kullanıcı hareketsizken (klavye/fare) ya da Lotus o an meşgulken konuşmaz. Sıklık 0-3 arası ayarlanır
(veri/takilma.json); 0 tamamen kapatır.
"""
import ctypes
import json
import logging
import threading
import time
from datetime import datetime

from .. import config, durum
from ..onay import Hata

DOSYA = config.VERI / "takilma.json"
SIKLIK_ADLARI = {0: "kapalı", 1: "az", 2: "normal", 3: "çok"}
# sıklık -> (iki takılma arası en az dakika, uzun oyun eşiği saat, molasız kullanım eşiği saat)
AYARLAR = {1: (120, 4, 3), 2: (60, 3, 2), 3: (30, 2, 1.5)}


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def bosta_saniye() -> float:
    """Kullanıcının klavye/fareye son dokunuşundan bu yana geçen süre."""
    bilgi = _LASTINPUTINFO()
    bilgi.cbSize = ctypes.sizeof(bilgi)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(bilgi))
    return (ctypes.windll.kernel32.GetTickCount() - bilgi.dwTime) / 1000


class Takilma:
    def __init__(self, gonder, musait=lambda: True):
        """gonder(durum_metni): Lotus'a kendiliğinden konuşma isteği iletir. musait(): Lotus şu an boşta mı."""
        self.gonder = gonder
        self.musait = musait
        self.siklik = 2
        if DOSYA.exists():
            try:
                self.siklik = int(json.loads(DOSYA.read_text(encoding="utf-8")).get("siklik", 2))
            except (json.JSONDecodeError, ValueError):
                pass
        simdi = time.time()
        self.son_takilma = simdi  # açılır açılmaz konuşmasın
        self.oyun_baslangic = None
        self.oyun_son_uyari = 0.0
        self.aktif_baslangic = simdi
        self.mola_son_uyari = 0.0
        self.gece_son = 0.0
        self.son_gunaydin = datetime.now().date()  # bugünkü ilk açılışta zaten selam verir
        self.uzun_bosta = False

    def _yaz(self) -> None:
        DOSYA.write_text(json.dumps({"siklik": self.siklik}), encoding="utf-8")

    def basla(self) -> None:
        threading.Thread(target=self._dongu, daemon=True, name="takilma").start()

    def _dongu(self) -> None:
        while True:
            time.sleep(30)
            try:
                self._kontrol()
            except Exception:
                logging.exception("Takılma kontrolü")

    def _kontrol(self) -> None:
        simdi, an = time.time(), datetime.now()
        bosta = bosta_saniye()

        # oyun süresini ve molasız kullanımı takip et (konuşmasa da)
        if durum.oyun_modu:
            self.oyun_baslangic = self.oyun_baslangic or simdi
            self.oyun_kapanis = None
        else:
            self.oyun_kapanis = getattr(self, "oyun_kapanis", None) or simdi
            if simdi - self.oyun_kapanis > 600:  # 10 dk oyun dışı = oyun oturumu bitti
                self.oyun_baslangic = None
        if bosta > 300:  # 5 dk ara = mola sayılır
            self.aktif_baslangic = simdi
        if bosta > 4 * 3600:
            self.uzun_bosta = True
        elif an.hour >= 12:
            self.uzun_bosta = False  # sabah selamı sadece öğleye kadar

        if self.siklik <= 0 or bosta > 120 or not self.musait():
            return
        ara_dk, oyun_saat, mola_saat = AYARLAR.get(self.siklik, AYARLAR[2])
        if simdi - self.son_takilma < ara_dk * 60:
            return

        neden = None
        # sabah ilk karşılaşma (gece uzun süre bilgisayar başında değilse)
        if 6 <= an.hour < 12 and self.uzun_bosta and an.date() != self.son_gunaydin:
            neden = (f"Kullanıcı bu sabah bilgisayarın başına ilk kez geldi (saat {an:%H:%M}). "
                     "Kısa ve neşeli bir günaydın de, istersen gunun_ozeti aracını kullan.")
            self.son_gunaydin = an.date()
        # gece geç saat
        elif 1 <= an.hour < 5 and simdi - self.gece_son > 90 * 60:
            neden = (f"Saat gece {an:%H:%M} ve kullanıcı hâlâ bilgisayarda"
                     + (" oyun oynuyor." if durum.oyun_modu else ".")
                     + " Ona uyuması gerektiğini esprili bir şekilde söyle.")
            self.gece_son = simdi
        # uzun oyun
        elif (durum.oyun_modu and self.oyun_baslangic and simdi - self.oyun_baslangic > oyun_saat * 3600
              and simdi - self.oyun_son_uyari > 3600):
            saat = (simdi - self.oyun_baslangic) / 3600
            neden = (f"Kullanıcı yaklaşık {saat:.0f} saattir aralıksız oyunda. Su içmesini, gözlerini "
                     "dinlendirmesini ya da biraz esnemesini esprili, tek cümleyle hatırlat (oyunu bölme).")
            self.oyun_son_uyari = simdi
        # molasız kullanım (oyundayken yukarıdaki oyun hatırlatması yeterli)
        elif (not durum.oyun_modu and simdi - self.aktif_baslangic > mola_saat * 3600
              and simdi - self.mola_son_uyari > 2 * 3600):
            saat = f"{(simdi - self.aktif_baslangic) / 3600:.1f}".replace(".", ",").replace(",0", "")
            neden = (f"Kullanıcı yaklaşık {saat} saattir hiç mola vermeden bilgisayar başında. "
                     "Kısa bir mola vermesini esprili bir şekilde öner.")
            self.mola_son_uyari = simdi

        if neden:
            self.uzun_bosta = False
            self.son_takilma = simdi
            self.gonder(neden)

    def araclar(self) -> list:
        def takilma_ayarla(siklik: int) -> str:
            """Lotus'un kendiliğinden konuşma sıklığını ayarlar (uzun oyunda su iç hatırlatması, gece geç saatte
            uyku takılması, molasız çalışmada mola önerisi, sabah günaydın). 0 = kapalı, 1 = az, 2 = normal, 3 = çok.
            'Bana takılma', 'kendi kendine konuşma' denirse 0 yap."""
            self.siklik = max(0, min(3, int(siklik)))
            self._yaz()
            return f"Kendiliğinden konuşma sıklığı: {SIKLIK_ADLARI[self.siklik]}."

        return [takilma_ayarla]
