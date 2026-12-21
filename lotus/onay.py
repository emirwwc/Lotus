"""Onay kapısı: hassas bilgiler gönderilmeden ya da riskli işlemler yapılmadan önce kullanıcıya sorulur.

"Yapay zekâ önerir, uygulama karar verir": model bir aracı çağırabilir ama son söz kullanıcınındır.
İki tür onay var:
- sonra (config.ONAY_GEREKEN): araç sonucu yerelde hazırlanır, HUD'da aynen gösterilir; onaylanmazsa Gemini'ye gitmez.
- önce  (config.ONAY_ONCE): işlem (yazı yazma, pencere kapatma...) yapılmadan önce ne yapılacağı gösterilir.
"""
import functools
import re
import threading

from . import config
from .yardimci import tr_sade

# Sesli cevap kuralları (yanlışlıkla ONAY vermek, yanlışlıkla reddetmekten daha tehlikeli):
# 1) "sorun yok", "sakıncası yok" gibi açık onay kalıpları önce ayıklanır (içlerindeki "yok" ret sayılmasın).
# 2) Kalan metinde ret kelimesi (tam kelime) varsa RED. "evet ama hayır", "yok yok dur" gibi karışık cevaplar da RED.
#    Tam kelime: "durum", "duruş" ret sayılmaz; "dur", "durdur", "dursun"... sayılır.
# 3) Soru gibi söylenmişse ("tamam mı?") karar verilmez.
# 4) Onay kelimesi tam kelime olarak geçerse ONAY ("yapamam" içindeki "yap" onay sayılmaz). Hiçbiri yoksa karar yok.
EVET = ("evet", "onay", "onayla", "onaylı", "onaylıyorum", "onaylarım", "veriyorum", "gönder", "gönderin",
        "gönderebilirsin", "gönderelim", "tamam", "tamamdır", "olur", "izin", "yap", "yapın", "yapabilirsin",
        "yapalım", "tabi", "tabii", "tabiki", "elbette", "peki", "aynen", "kabul", "devam")
HAYIR = (
    "hayır", "yok", "olmaz", "olmasın", "değil", "değilim", "sakın", "kalsın", "iptal", "asla",
    "reddet", "reddediyorum", "reddettim",
    "vazgeç", "vazgeçtim", "vazgeçelim", "vazgeçiyorum",
    "istemiyorum", "istemem", "istemez", "istemiyoruz",
    "dur", "durdur", "dursun", "durun", "duralım", "durdurun", "durdursun",
    "bekle", "bekleyin", "bekleyelim", "beklesin",
    "yapma", "yapmayın", "yapmayalım", "yapmasın",
    "verme", "vermeyin", "vermiyorum", "vermeyelim",
    "gönderme", "göndermeyin", "göndermeyelim", "gönderilmesin", "göndermesin",
    "etme", "etmeyin", "etmeyelim",
    "silme", "silmeyin", "kapatma", "kapatmayın", "açma", "açmayın",
    "boşver",
)
_EVET_SADE = {tr_sade(k) for k in EVET}
_HAYIR_SADE = {tr_sade(k) for k in HAYIR}
_OLUMLU_YOK = re.compile(r"(?:\bhic(?:bir)?\s+)?\b(?:sorun|problem|sakincasi|mahsuru|mahzuru|beis|itirazim|engel)"
                         r"\s+(?:da\s+|de\s+)?yok\b(?!\s*m[iu]\b)")
_SORU = {"mi", "mu"}  # mı/mi/mu/mü (sade yazımla)


def sesli_karar(metin: str) -> bool | None:
    """Konuşma metninden onay kararı: True (onay), False (ret) ya da None (anlaşılmadı, karar verilmez)."""
    m = _OLUMLU_YOK.sub(" evet ", tr_sade(metin))
    kelimeler = set(re.findall(r"\w+", m.replace("bos ver", "bosver")))  # m sade yazımda: "boş ver" -> "bos ver"
    if kelimeler & _HAYIR_SADE:
        return False
    if kelimeler & _SORU:
        return None
    if kelimeler & _EVET_SADE:
        return True
    return None


RED_MESAJI = "Kullanıcı bunu onaylamadı. Saygı göster, ısrar etme; başka şekilde yardım etmeyi öner."


def _uyarili(ayrinti: str) -> str:
    from . import dis_icerik
    return f"{dis_icerik.UYARI}\n\n{ayrinti}" if dis_icerik.kirli() else ayrinti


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
        """resim: HUD'da gösterilecek önizleme (data:image/... URL). Dış içerik okunduktan sonra (kirli tur) kartın
        başına uyarı eklenir."""
        ayrinti = _uyarili(ayrinti)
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
        """Konuşma metninde açık bir evet/hayır varsa onayı cevaplar (kurallar: sesli_karar)."""
        karar = sesli_karar(metin)
        if karar is None:
            return False
        self.cevapla(karar)
        return True


class KonsolOnay(Onay):
    """Yazı modunda (konsol) onay."""

    def __init__(self):
        self.bekliyor = False

    def iste(self, baslik: str, ayrinti: str, resim: str | None = None, zaman_asimi: float = 90) -> bool:
        ayrinti = _uyarili(ayrinti)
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
