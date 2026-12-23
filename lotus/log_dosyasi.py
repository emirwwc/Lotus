"""lotus.log için boyut sınırlı, dönen dosya akışı.

Bütün yazanlar (pythonw'da print/traceback giden sys.stdout/sys.stderr, logging ve zaman çizelgesi) AYNI akışı
kullanır: Windows'ta açık bir dosya yeniden adlandırılamaz, dosyayı tek bir tutamak tutarsa döndürme güvenlidir.

Dosya SINIR baytı aşınca: lotus.log -> lotus.log.1 -> lotus.log.2 -> lotus.log.3 (en eskisi silinir).
Anahtar maskeleme (anahtarlar.MaskeliAkis / MaskeliBicim) bu akışın ÜSTÜNDE çalışır. Dosyaya yazmadan önce burada
ayrıca gunluk_metni() uygulanır (yalnız log dosyasında; konsolda görünen metin değişmez):
- kullanıcı klasörü yolu "~" olur (C:\\Users\\<ad>\\Desktop\\x.txt -> ~\\Desktop\\x.txt),
- web adreslerinin sorgu kısmı (arama sorgusu, şehir, konum) "?…" olur,
- e-posta adresleri ve hassas parçalar (11+ haneli sayı: TC kimlik, kart, telefon; IBAN; şifre/PIN değeri) gizlenir,
- Groq hata mesajındaki modelin ürettiği araç çağrısı (failed_generation: not/hafıza metni gibi argümanlar) gizlenir.
"""
import logging
import os
import re
import threading
from pathlib import Path

SINIR = 2 * 1024 * 1024  # bayt
YEDEK = 3                # en fazla bu kadar eski dosya

_akislar: dict = {}
_kilit = threading.Lock()

_URL_SORGU = re.compile(r"(https?://[^\s?#'\"<>]+)\?[^\s'\"<>)]*")
_EPOSTA = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# Groq "araç çağrısı başarısız" hatası: modelin ürettiği çağrı (araç argümanları: not, hafıza metni...) yazılmaz
_GROQ_URETIM = re.compile(r"(['\"]?failed_generation['\"]?\s*[:=]\s*).*")


def _ev_deseni(ev: str | None):
    """Kullanıcı klasörünün yolu: büyük/küçük harf ve ayraç (\\ / \\\\ /) farkı gözetmeden."""
    if not ev or len(ev.strip("\\/")) < 4:
        return None
    parcalar = [re.escape(p) for p in re.split(r"[\\/]+", ev.rstrip("\\/")) if p]
    return re.compile(r"[\\/]+".join(parcalar) + r"(?![^\\/\s'\"<>|:])", re.IGNORECASE)


def _kisa_yol(yol: str) -> str:
    """Windows'un 8.3 kısa yolu (C:\\Users\\AYSEKA~1); alınamazsa boş."""
    try:
        import ctypes
        tampon = ctypes.create_unicode_buffer(520)
        n = ctypes.windll.kernel32.GetShortPathNameW(str(yol), tampon, 520)
        return tampon.value if 0 < n < 520 else ""
    except (AttributeError, OSError, ValueError):
        return ""


def _ev_desenleri(ev: str) -> list:
    yollar = {ev, _kisa_yol(ev)} if ev else set()
    return [d for d in (_ev_deseni(y) for y in sorted(yollar, key=len, reverse=True) if y) if d is not None]


_EV = _ev_desenleri(os.environ.get("USERPROFILE") or os.path.expanduser("~"))


def gunluk_metni(s: str, ev=None) -> str:
    """Log dosyasına yazılacak hal (bkz. modül açıklaması). ev: kullanıcı klasörü (testler için)."""
    from .yardimci import hassas_maskele
    for desen in (_ev_desenleri(ev) if ev is not None else _EV):
        s = desen.sub("~", s)
    if "://" in s:
        s = _URL_SORGU.sub(r"\1?…", s)
    if "@" in s:
        s = _EPOSTA.sub("[e-posta]", s)
    if "failed_generation" in s:
        s = _GROQ_URETIM.sub(r"\1[gizlendi]", s)
    return hassas_maskele(s)


class DonenAkis:
    """Yazılabilir metin akışı (write/flush). Her yazmadan sonra boyutu denetler, gerekirse döndürür."""

    encoding = "utf-8"
    errors = "replace"

    def __init__(self, yol, sinir: int = SINIR, yedek: int = YEDEK):
        self.yol = Path(yol)
        self.sinir, self.yedek = int(sinir), int(yedek)
        self._kilit = threading.RLock()
        self._dosya = None

    def _ac(self):
        if self._dosya is None:
            self.yol.parent.mkdir(parents=True, exist_ok=True)
            self._dosya = open(self.yol, "a", encoding="utf-8", errors="replace", buffering=1)
        return self._dosya

    def write(self, s) -> int:
        if not isinstance(s, str):
            s = str(s)
        n_gelen = len(s)
        s = gunluk_metni(s)
        with self._kilit:
            d = self._ac()
            d.write(s)
            n = n_gelen  # yazanın beklediği uzunluk (gizleme metni kısaltabilir/uzatabilir)
            if "\n" in s:  # satır ortasında döndürme: kayıt bölünmesin
                d.flush()
                try:
                    if d.tell() >= self.sinir:
                        self._dondur()
                except (OSError, ValueError):
                    pass
            return n

    def flush(self) -> None:
        with self._kilit:
            if self._dosya is not None:
                try:
                    self._dosya.flush()
                except (OSError, ValueError):
                    pass

    def _dondur(self) -> None:
        self._dosya.close()
        self._dosya = None
        try:
            for i in range(self.yedek - 1, 0, -1):
                eski = self.yol.with_name(f"{self.yol.name}.{i}")
                if eski.exists():
                    os.replace(eski, self.yol.with_name(f"{self.yol.name}.{i + 1}"))
            if self.yedek > 0:
                os.replace(self.yol, self.yol.with_name(f"{self.yol.name}.1"))
            else:
                self.yol.unlink(missing_ok=True)
        except OSError:
            # başka bir program dosyayı tutuyor: döndürülemedi, yazmaya devam (sonraki satırda yine denenir)
            pass

    def isatty(self) -> bool:
        return False

    def fileno(self):
        raise OSError("DonenAkis bir işletim sistemi dosya tanıtıcısı değil")

    def close(self) -> None:
        with self._kilit:
            if self._dosya is not None:
                self._dosya.close()
                self._dosya = None

    @property
    def closed(self) -> bool:
        return False


def ac(yol, sinir: int = SINIR, yedek: int = YEDEK) -> DonenAkis:
    """Aynı yol için tek bir akış (bütün yazanlar paylaşır)."""
    anahtar = str(Path(yol).resolve())
    with _kilit:
        if anahtar not in _akislar:
            _akislar[anahtar] = DonenAkis(yol, sinir, yedek)
        return _akislar[anahtar]


# Bilinen, eylem gerektirmeyen kütüphane uyarıları: her açılışta log'u kirletmesin.
# google-genai, araçlar Python işlevi olarak verilince süreç başına bir kez "use_json_schema is not True" der.
# use_json_schema=True'ya geçmek Gemini'ye giden araç şemasını değiştirir (gerçek Gemini ile doğrulanmadan yapılmaz);
# şimdilik yalnız bu uyarı süzülür, kütüphanenin diğer uyarıları aynen yazılır.
GURULTU = {"google_genai.types": ("use_json_schema is not True",)}


class _GurultuSuzgeci(logging.Filter):
    def __init__(self, baslangiclar: tuple):
        super().__init__()
        self.baslangiclar = baslangiclar

    def filter(self, kayit: logging.LogRecord) -> bool:
        try:
            mesaj = kayit.getMessage()
        except Exception:  # noqa: BLE001  biçimlenemeyen kayıt: süzme, yazılsın
            return True
        return not mesaj.startswith(self.baslangiclar)


def gurultuyu_suz() -> None:
    """GURULTU'daki uyarıları ilgili kütüphane günlüğünden süzer (bir kez çağrılır; tekrar çağrı eklemez)."""
    for ad, baslangiclar in GURULTU.items():
        gunluk = logging.getLogger(ad)
        if not any(isinstance(f, _GurultuSuzgeci) for f in gunluk.filters):
            gunluk.addFilter(_GurultuSuzgeci(baslangiclar))


def isleyici(yol, bicim: logging.Formatter | None = None) -> logging.Handler:
    """lotus.log'a (dönen akış üzerinden) yazan logging işleyicisi."""
    h = logging.StreamHandler(ac(yol))
    if bicim is not None:
        h.setFormatter(bicim)
    return h


def dosyalar(yol) -> list:
    """Mevcut log dosyaları, en eskiden en yeniye (lotus.log.3 ... lotus.log)."""
    yol = Path(yol)
    eski = [yol.with_name(f"{yol.name}.{i}") for i in range(YEDEK + 5, 0, -1)]
    return [p for p in eski + [yol] if p.exists()]
