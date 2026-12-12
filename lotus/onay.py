"""Onay kapısı: hassas bilgiler gönderilmeden ya da riskli işlemler yapılmadan önce kullanıcıya sorulur.

"Yapay zekâ önerir, uygulama karar verir": model bir aracı çağırabilir ama son söz kullanıcınındır.
İki tür onay var:
- sonra (config.ONAY_GEREKEN): araç sonucu yerelde hazırlanır, HUD'da aynen gösterilir; onaylanmazsa Gemini'ye gitmez.
- önce  (config.ONAY_ONCE): işlem (yazı yazma, pencere kapatma...) yapılmadan önce ne yapılacağı gösterilir.
"""
import functools
import threading

from . import config

EVET = ("evet", "onay", "veriyorum", "gönder", "gonder", "tamam", "olur", "izin", "yap", "tabi", "tabii",
        "elbette", "peki", "aynen", "kabul", "devam")
HAYIR = ("hayır", "hayir", "reddet", "iptal", "gönderme", "vazgeç", "istemiyorum", "olmaz", "yapma",
         "vermiyorum", "verme", "yok", "dur", "kalsın", "gerek yok")
RED_MESAJI = "Kullanıcı bunu onaylamadı. Saygı göster, ısrar etme; başka şekilde yardım etmeyi öner."


class Hata(str):
    """Araçların döndürdüğü hata/boş sonuç: bunun için onay sorulmaz."""


class Onay:
    def __init__(self, arayuz):
        self.arayuz = arayuz
        self.bekliyor = False
        self._olay = threading.Event()
        self._sonuc = False
        self._kilit = threading.Lock()  # aynı anda tek onay kartı
        self._sayac = 0

    def iste(self, baslik: str, ayrinti: str, resim: str | None = None, zaman_asimi: float = 90) -> bool:
        """resim: HUD'da gösterilecek önizleme (data:image/... URL)."""
        with self._kilit:
            self._sayac += 1
            self._olay.clear()
            self._sonuc = False
            self.bekliyor = True
            onceki = self.arayuz.mevcut
            self.arayuz.durum("onay")
            self.arayuz.onay_goster(self._sayac, baslik, ayrinti, resim)
            try:
                cevaplandi = self._olay.wait(zaman_asimi)
                return self._sonuc if cevaplandi else False
            finally:
                self.bekliyor = False
                self.arayuz.onay_gizle()
                self.arayuz.durum(onceki)

    def cevapla(self, evet: bool) -> None:
        if self.bekliyor and not self._olay.is_set():  # ilk cevap geçerli; arkadan gelen bozamaz
            self._sonuc = bool(evet)
            self._olay.set()

    def sesli_cevap(self, metin: str) -> bool:
        """Konuşma metninde evet/hayır varsa onayı cevaplar."""
        m = metin.lower()
        if any(h in m for h in HAYIR):
            self.cevapla(False)
            return True
        if any(e in m for e in EVET):
            self.cevapla(True)
            return True
        return False


class KonsolOnay(Onay):
    """Yazı modunda (konsol) onay."""

    def __init__(self):
        self.bekliyor = False

    def iste(self, baslik: str, ayrinti: str, resim: str | None = None, zaman_asimi: float = 90) -> bool:
        print(f"\n[ONAY] {baslik}\n{ayrinti[:800]}{' …' if len(ayrinti) > 800 else ''}")
        try:
            return input("Onaylıyor musun? (e/h): ").strip().lower().startswith("e")
        except EOFError:
            return False


def _parametreler(args, kwargs) -> str:
    satirlar = [str(a) for a in args] + [f"{k}: {v}" for k, v in kwargs.items()]
    return "\n".join(satirlar) or "(parametre yok)"


def onayli(f, onay: Onay | None, baslik_yap):
    """Aracı onay kapısıyla sarar. Adı, docstring'i ve imzası korunur (Gemini aynı aracı görür)."""
    if onay is None or getattr(f, "kendi_onayi", False):  # ör. ekrana_bak onayı kendisi (önizlemeyle) sorar
        return f
    ad = f.__name__
    if ad in config.ONAY_ONCE:
        @functools.wraps(f)
        def once(*args, **kwargs):
            if not onay.iste(baslik_yap(*args, **kwargs), _parametreler(args, kwargs)):
                return RED_MESAJI
            return f(*args, **kwargs)
        return once
    if ad in config.ONAY_GEREKEN:
        @functools.wraps(f)
        def sonra(*args, **kwargs):
            sonuc = f(*args, **kwargs)
            if isinstance(sonuc, Hata):
                return sonuc
            if onay.iste(baslik_yap(*args, **kwargs), str(sonuc)):
                return sonuc
            return RED_MESAJI
        return sonra
    return f
