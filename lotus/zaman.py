"""Konuşma turu zaman çizelgesi: her tur için lotus.log'a TEK satır (ms). Sadece log; HUD'da ya da sesli hiçbir
yerde görünmez. Amaç: birkaç günlük kullanımdan sonra en yavaş aşamayı bulmak.

Örnek satır:
  TUR kaynak=ses yol=klasik | sessizlik=1000 on_kontrol=1420(+420) yazi=3510(+2090) gonderildi=3512(+2)
  cevap_geldi=5240(+1728) tts_hazir=5900(+660) ilk_ses=5905(+5) cevap_bitti=9100(+3195) | araclar: kur_bilgisi=3100
  | toplam=9100

Süreler turun başlangıcından (sesli turda "konuşma bitti" anı) itibaren ms; parantez içi bir önceki aşamadan farkı.
Aşamalar: konusma_bitti → sessizlik (cümle bitti sayıldı) → on_kontrol (uyandırma ön kontrolü) → yazi (yazıya
dökme) → gonderildi (Gemini/Groq'a) → ilk_ses (Live: ilk ses parçası; klasik: cevap_geldi + tts_hazir sonrası
çalmaya başlama) → cevap_bitti. Araç süreleri ayrıca listelenir.

Tek seferde bir tur izlenir (ana döngü sıralı). Araçlar başka iş parçacığında çalışabildiği için kilitli.
"""
import functools
import logging
import threading
import time

log = logging.getLogger("lotus.zaman")
log.setLevel(logging.INFO)
log.propagate = False  # konsola / HUD'a gitmesin; sadece dosyaya (dosyaya_bagla)

_kilit = threading.Lock()
_aktif = None


class Cizelge:
    def __init__(self, baslangic: float | None = None, saat=time.time, **bilgi):
        self._saat = saat
        self.baslangic = baslangic if baslangic is not None else saat()
        self.bilgi = dict(bilgi)
        self.olaylar = []   # (ad, zaman)
        self.araclar = []   # (ad, ms)

    def isaret(self, ad: str, t: float | None = None, ilk: bool = True) -> None:
        """ilk=True: aşama zaten işaretlendiyse dokunma; ilk=False: son zamanla değiştir."""
        var = any(a == ad for a, _ in self.olaylar)
        if var and ilk:
            return
        if var:
            self.olaylar = [(a, z) for a, z in self.olaylar if a != ad]
        self.olaylar.append((ad, self._saat() if t is None else t))

    def satir(self) -> str:
        ms = lambda t: round((t - self.baslangic) * 1000)  # noqa: E731
        parcalar, onceki = [], None
        for ad, t in sorted(self.olaylar, key=lambda x: x[1]):
            deger = ms(t)
            parcalar.append(f"{ad}={deger}" + (f"(+{deger - onceki})" if onceki is not None else ""))
            onceki = deger
        bilgi = " ".join(f"{k}={v}" for k, v in self.bilgi.items() if v not in (None, ""))
        satir = f"TUR {bilgi} | {' '.join(parcalar)}"
        if self.araclar:
            satir += " | araclar: " + " ".join(f"{a}={m}" for a, m in self.araclar)
        son = max((t for _, t in self.olaylar), default=self.baslangic)
        return satir + f" | toplam={ms(son)}"


def basla(baslangic: float | None = None, **bilgi) -> Cizelge:
    """Yeni tur. Önceki tur bitmemişse (ör. hata) o da yazılır."""
    global _aktif
    with _kilit:
        onceki, _aktif = _aktif, Cizelge(baslangic, **bilgi)
        yeni = _aktif
    if onceki is not None:
        onceki.bilgi.setdefault("not", "yarim")
        log.info(onceki.satir())
    return yeni


def aktif() -> Cizelge | None:
    return _aktif


def isaret(ad: str, t: float | None = None, ilk: bool = True) -> None:
    with _kilit:
        if _aktif is not None:
            _aktif.isaret(ad, t, ilk)


def bilgi(**kv) -> None:
    with _kilit:
        if _aktif is not None:
            _aktif.bilgi.update(kv)


def arac(ad: str, ms: int) -> None:
    with _kilit:
        if _aktif is not None:
            _aktif.araclar.append((ad, ms))


def iptal() -> None:
    """Tur sayılmayan konuşma (uyandırma kelimesi yok): yazma."""
    global _aktif
    with _kilit:
        _aktif = None


def bitir(**kv) -> str | None:
    """Turu loga yazar (tek satır) ve kapatır. Yazılan satırı döndürür."""
    global _aktif
    with _kilit:
        c, _aktif = _aktif, None
    if c is None:
        return None
    c.bilgi.update(kv)
    satir = c.satir()
    log.info(satir)
    return satir


def sureli(f):
    """Aracın süresini aktif tura ekler (araç davranışı değişmez)."""
    @functools.wraps(f)
    def sarili(*args, **kwargs):
        bas = time.perf_counter()
        try:
            return f(*args, **kwargs)
        finally:
            arac(f.__name__, round((time.perf_counter() - bas) * 1000))
    return sarili


def dosyaya_bagla(yol) -> None:
    """main.py: zaman satırları sadece log dosyasına yazılsın (konsolda görünmesin)."""
    if any(getattr(h, "_lotus_zaman", False) for h in log.handlers):
        return
    from . import log_dosyasi  # stdout ile aynı dönen akış: dosyayı tek tutamak tutar, döndürme güvenli
    h = log_dosyasi.isleyici(yol, logging.Formatter("%(asctime)s INFO %(message)s"))
    h._lotus_zaman = True
    log.addHandler(h)
