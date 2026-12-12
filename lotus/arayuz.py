"""Arayüz köprüsü: asistanın durumunu konsola ya da HUD penceresine iletir."""
import json
import queue
import threading
import time


class Arayuz:
    """Konsol arayüzü (yazı modu)."""

    def __init__(self):
        self.mevcut = "baslatiliyor"

    def durum(self, d: str) -> None:
        self.mevcut = d

    def seviye(self, x: float) -> None:
        pass

    def mesaj(self, kim: str, metin: str) -> None:
        print(f"{kim}: {metin}")

    def bilgi(self, metin: str) -> None:
        print(f"  [{metin}]")

    def onay_goster(self, kimlik: int, baslik: str, ayrinti: str, resim: str | None = None) -> None:
        pass

    def onay_gizle(self) -> None:
        pass

    def sistem(self, olcum: dict) -> None:
        pass

    def oyun(self, acik: bool) -> None:
        print(f"  [oyun modu {'açık' if acik else 'kapalı'}]")

    def ifade(self, ad: str, sure: float = 0) -> None:
        """Nilüfer animasyonunun ifadesi. sure > 0 ise o kadar saniye sonra kalıcı ifadeye döner."""


class HudArayuz(Arayuz):
    """pywebview penceresindeki HUD'u günceller (ui/index.html içindeki window.lotus)."""

    def __init__(self):
        super().__init__()
        self.pencere = None
        self.hazir = threading.Event()
        self._seviye = 0.0
        threading.Thread(target=self._seviye_dongusu, daemon=True).start()

    def _js(self, kod: str) -> None:
        if self.pencere is None or not self.hazir.is_set():
            return
        try:
            self.pencere.evaluate_js(kod)
        except Exception:
            pass  # pencere kapanırken vs.

    def durum(self, d: str) -> None:
        self.mevcut = d
        self._js(f"lotus.durum({json.dumps(d)})")

    def seviye(self, x: float) -> None:
        self._seviye = x

    def mesaj(self, kim: str, metin: str) -> None:
        print(f"{kim}: {metin}")
        self._js(f"lotus.mesaj({json.dumps(kim)}, {json.dumps(metin)})")

    def bilgi(self, metin: str) -> None:
        print(f"  [{metin}]")
        self._js(f"lotus.bilgi({json.dumps(metin)})")

    def onay_goster(self, kimlik: int, baslik: str, ayrinti: str, resim: str | None = None) -> None:
        print(f"  [onay istendi] {baslik}")
        self._js(f"lotus.onay({kimlik}, {json.dumps(baslik)}, {json.dumps(ayrinti)}, {json.dumps(resim)})")

    def onay_gizle(self) -> None:
        self._js("lotus.onayGizle()")

    def sistem(self, olcum: dict) -> None:
        self._js(f"lotus.sistem({json.dumps(olcum)})")

    def oyun(self, acik: bool) -> None:
        print(f"  [oyun modu {'açık' if acik else 'kapalı'}]")
        self._js(f"lotus.oyun({json.dumps(acik)})")

    def ifade(self, ad: str, sure: float = 0) -> None:
        self._js(f"lotus.ifade({json.dumps(ad)}, {float(sure)})")

    def _seviye_dongusu(self) -> None:
        son = -1.0
        while True:
            time.sleep(0.05)
            x = round(self._seviye, 2)
            if x != son:
                son = x
                self._js(f"lotus.seviye({x})")


class Api:
    """HUD'daki JavaScript'in çağırabildiği fonksiyonlar (window.pywebview.api.*).
    Alt çizgili alanlar pywebview tarafından JS'e açılmaz."""

    def __init__(self):
        self._kuyruk: queue.Queue = queue.Queue()
        self._pencere = None
        self._kulak = None
        self._onay = None
        self._sus = None
        self._kurulum_bitti = None  # ilk kurulumda anahtar kaydedilince set edilir

    def sus(self):
        """HUD'daki sustur düğmesi."""
        if self._sus is not None:
            self._sus()

    def onay(self, kimlik, evet):
        """HUD'daki Gönder / Gönderme düğmeleri."""
        if self._onay is not None:
            self._onay.cevapla(bool(evet))

    def yaz(self, metin):
        metin = str(metin).strip()
        if metin:
            self._kuyruk.put(metin)

    def mikrofon(self):
        """Mikrofonu aç/kapat; yeni durumu döndürür (True = açık)."""
        if self._kulak is None:
            return True
        self._kulak.susturuldu = not self._kulak.susturuldu
        return not self._kulak.susturuldu

    def kucult(self):
        self._pencere.minimize()

    def kapat(self):
        self._pencere.destroy()

    # ---- kurulum ve ayarlar ekranı
    def anahtar_sitesi(self):
        """'Anahtar al' düğmesi: Google AI Studio'nun anahtar sayfasını tarayıcıda açar."""
        import webbrowser
        from .kurulum import ANAHTAR_SAYFASI
        webbrowser.open(ANAHTAR_SAYFASI)

    def ayar_bilgisi(self):
        from . import kurulum
        return kurulum.bilgi()

    def ayar_kaydet(self, anahtar, sehir):
        """Anahtarı (girildiyse) dener, geçerliyse kaydeder. {'ok', 'mesaj', 'yeniden'} döndürür."""
        from . import kurulum
        anahtar, sehir = str(anahtar or "").strip(), str(sehir or "").strip()
        if anahtar:
            gecerli, mesaj = kurulum.anahtar_dene(anahtar)
            if not gecerli:
                return {"ok": False, "mesaj": mesaj, "yeniden": False}
        else:
            from . import config
            if not config.GEMINI_API_KEY:
                return {"ok": False, "mesaj": "Önce anahtarı kutuya yapıştır.", "yeniden": False}
            mesaj = "Ayarlar kaydedildi."
        kurulum.kaydet(anahtar or None, sehir or None)
        ilk = self._kurulum_bitti is not None and not self._kurulum_bitti.is_set()
        if ilk:
            self._kurulum_bitti.set()  # ilk kurulum: Lotus hemen başlasın
        return {"ok": True, "mesaj": mesaj + (" Lotus başlatılıyor…" if ilk else ""), "yeniden": not ilk}

    def yeniden_baslat(self):
        """Ayarlar değişince Lotus'u kapatıp yeniden açar."""
        from . import kurulum
        kurulum.yeniden_baslat()
        self._pencere.destroy()
