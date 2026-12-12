"""API anahtarlarının saklanması: Windows Kimlik Bilgileri Yöneticisi (Credential Manager).

Anahtarlar düz metin .env dosyasında değil, Windows'un kullanıcı hesabına bağlı olarak şifrelediği kimlik bilgisi
deposunda "Lotus/GEMINI_API_KEY" gibi adlarla durur (genel kimlik bilgisi, Windows'un CredReadW / CredWriteW /
CredDeleteW fonksiyonları; yeni bağımlılık yok, ctypes).

Sınır: başka bir Windows hesabından ya da başka bir bilgisayardan okunamaz; ama AYNI hesapta çalışan programlar
okuyabilir (Windows bunu engellemez).

Okuma sırası: ortam değişkeni (geliştirme ve testler) > Credential Manager > .env (sadece taşıma için;
taşıma başarısız olduysa Lotus eskisi gibi .env'den çalışır).

İlk açılışta (config içe aktarılırken) .env'de anahtar varsa depoya yazılır, geri okunup birebir aynı olduğu
doğrulanır, ancak ondan sonra .env'deki satır bir yorumla değiştirilir. Anahtarın kendisi hiçbir yere (log,
konsol, HUD, hata mesajı) yazılmaz; `maskele` bilinen anahtarları ve anahtara benzeyen metinleri gizler.
"""
import ctypes
import logging
import os
import re
import sys
import tempfile
import threading
from ctypes import wintypes
from pathlib import Path

ADLAR = ("GEMINI_API_KEY", "GROQ_API_KEY", "TAVILY_API_KEY")
ONEK = "Lotus/"
GIZLI = "[anahtar gizlendi]"

_log = logging.getLogger("lotus.anahtarlar")
_log.setLevel(logging.INFO)


class AnahtarHatasi(Exception):
    """Depo işlemi başarısız. Mesajda anahtarın kendisi ASLA bulunmaz."""


def hedef(ad: str) -> str:
    return ONEK + ad


# ---------------------------------------------------------------- depolar


class WindowsDeposu:
    """advapi32 CredReadW / CredWriteW / CredDeleteW (genel kimlik bilgisi, bu bilgisayarda kalıcı)."""

    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2  # bu kullanıcı + bu bilgisayar (oturum kapanınca da kalır, dolaşmaz)
    ERROR_NOT_FOUND = 1168
    AZAMI_BOYUT = 5 * 512  # CRED_MAX_CREDENTIAL_BLOB_SIZE

    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class _CREDENTIALW(ctypes.Structure):
        pass

    _CREDENTIALW._fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR), ("LastWritten", _FILETIME), ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
        ("UserName", wintypes.LPWSTR)]

    def __init__(self):
        a = ctypes.WinDLL("advapi32", use_last_error=True)
        p = ctypes.POINTER(self._CREDENTIALW)
        self._oku = a.CredReadW
        self._oku.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(p)]
        self._oku.restype = wintypes.BOOL
        self._yaz = a.CredWriteW
        self._yaz.argtypes = [p, wintypes.DWORD]
        self._yaz.restype = wintypes.BOOL
        self._sil = a.CredDeleteW
        self._sil.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self._sil.restype = wintypes.BOOL
        self._serbest = a.CredFree
        self._serbest.argtypes = [ctypes.c_void_p]
        self._serbest.restype = None

    def oku(self, hedef_adi: str) -> str | None:
        p = ctypes.POINTER(self._CREDENTIALW)()
        if not self._oku(hedef_adi, self.CRED_TYPE_GENERIC, 0, ctypes.byref(p)):
            kod = ctypes.get_last_error()
            if kod == self.ERROR_NOT_FOUND:
                return None
            raise AnahtarHatasi(f"CredReadW başarısız (Windows hata kodu {kod})")
        try:
            c = p.contents
            ham = ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize) if c.CredentialBlobSize else b""
        finally:
            self._serbest(p)
        try:
            return ham.decode("utf-16-le")
        except UnicodeDecodeError:
            raise AnahtarHatasi("kayıtlı değer çözülemedi") from None

    def yaz(self, hedef_adi: str, deger: str) -> None:
        ham = deger.encode("utf-16-le")  # cmdkey / keyring ile aynı biçim
        if len(ham) > self.AZAMI_BOYUT:
            raise AnahtarHatasi("değer Credential Manager için çok uzun")
        tampon = (ctypes.c_ubyte * len(ham)).from_buffer_copy(ham) if ham else None
        c = self._CREDENTIALW()
        c.Type = self.CRED_TYPE_GENERIC
        c.TargetName = hedef_adi
        c.Comment = "Lotus API anahtarı"
        c.CredentialBlobSize = len(ham)
        c.CredentialBlob = ctypes.cast(tampon, ctypes.POINTER(ctypes.c_ubyte)) if tampon is not None else None
        c.Persist = self.CRED_PERSIST_LOCAL_MACHINE
        c.UserName = "Lotus"
        if not self._yaz(ctypes.byref(c), 0):
            raise AnahtarHatasi(f"CredWriteW başarısız (Windows hata kodu {ctypes.get_last_error()})")

    def sil(self, hedef_adi: str) -> bool:
        if self._sil(hedef_adi, self.CRED_TYPE_GENERIC, 0):
            return True
        kod = ctypes.get_last_error()
        if kod == self.ERROR_NOT_FOUND:
            return False
        raise AnahtarHatasi(f"CredDeleteW başarısız (Windows hata kodu {kod})")


class BellekDeposu:
    """Gerçek Credential Manager yerine (testler: LOTUS_ANAHTAR_DEPOSU=bellek)."""

    def __init__(self):
        self.veri = {}

    def oku(self, hedef_adi):
        return self.veri.get(hedef_adi)

    def yaz(self, hedef_adi, deger):
        self.veri[hedef_adi] = deger

    def sil(self, hedef_adi):
        return self.veri.pop(hedef_adi, None) is not None


_depo = None
_depo_kuruldu = False
_kilit = threading.RLock()
AYAR_DOSYASI: Path | None = None   # config.baslat ile ayarlanır
basarisiz: set = set()              # taşınamayan (yazma/doğrulama başarısız) anahtarlar: .env'den okunur
bekleyen_uyarilar: list = []        # logging kurulmadan önceki uyarılar (main.py sonra loga yazar)
_bilinen: set = set()               # maskelenecek anahtar değerleri


def depo():
    """Kullanılacak depo: testlerde bellek, Windows'ta Credential Manager, başka sistemlerde yok (None)."""
    global _depo, _depo_kuruldu
    with _kilit:
        if not _depo_kuruldu:
            _depo_kuruldu = True
            if os.getenv("LOTUS_ANAHTAR_DEPOSU") == "bellek":
                _depo = BellekDeposu()
            elif sys.platform == "win32":
                try:
                    _depo = WindowsDeposu()
                except (OSError, AttributeError) as e:
                    _uyar(f"Credential Manager açılamadı ({type(e).__name__}); anahtarlar .env'den okunacak")
                    _depo = None
        return _depo


def depo_ayarla(yeni) -> None:
    """Testler için: sahte depo koy (None: depo yok)."""
    global _depo, _depo_kuruldu
    with _kilit:
        _depo, _depo_kuruldu = yeni, True


def _uyar(mesaj: str, seviye=logging.WARNING) -> None:
    mesaj = maskele(mesaj)
    if logging.getLogger().handlers:
        _log.log(seviye, mesaj)
    else:
        bekleyen_uyarilar.append((seviye, mesaj))


def bekleyenleri_yaz() -> None:
    """main.py: logging kurulduktan sonra çağırır."""
    while bekleyen_uyarilar:
        seviye, mesaj = bekleyen_uyarilar.pop(0)
        _log.log(seviye, mesaj)


# ---------------------------------------------------------------- maskeleme

_BENZER = re.compile(r"gsk_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_\-]{30,}|tvly-[A-Za-z0-9_\-]{16,}")


def _tani(deger: str | None) -> None:
    if deger and len(deger) >= 8:
        _bilinen.add(deger)


def maskele(metin) -> str:
    """Bilinen anahtar değerlerini ve anahtara benzeyen metinleri gizler (log, konsol, HUD, hata mesajı için)."""
    metin = str(metin)
    for deger in sorted(_bilinen, key=len, reverse=True):
        if deger in metin:
            metin = metin.replace(deger, GIZLI)
    return _BENZER.sub(GIZLI, metin)


class MaskeliAkis:
    """sys.stdout / sys.stderr sarmalayıcı: print ve log çıktısındaki anahtarları gizler."""

    def __init__(self, akis):
        self._akis = akis

    def write(self, s):
        return self._akis.write(maskele(s) if isinstance(s, str) else s)

    def __getattr__(self, ad):
        return getattr(self._akis, ad)


class MaskeliBicim(logging.Formatter):
    """Log satırlarını (traceback dahil) yazmadan önce maskeler."""

    def format(self, record):
        return maskele(super().format(record))


# ---------------------------------------------------------------- .env

def _satir_deseni(ad: str):
    return re.compile(rf"^\s*(?:export\s+)?{re.escape(ad)}\s*=")


def dosya_degerleri(dosya: Path | None = None) -> dict:
    """.env'deki anahtar değerleri (boş olmayanlar)."""
    dosya = dosya or AYAR_DOSYASI
    if not dosya or not Path(dosya).exists():
        return {}
    from dotenv import dotenv_values
    try:
        degerler = dotenv_values(dosya, encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        _uyar(f".env okunamadı ({type(e).__name__})")
        return {}
    sonuc = {ad: str(degerler.get(ad) or "").strip() for ad in ADLAR}
    return {ad: d for ad, d in sonuc.items() if d}


def dosyadan_kaldir(adlar, dosya: Path | None = None, yorum: bool = True) -> bool:
    """Verilen anahtarların .env satırlarını yorumla değiştirir (yorum=False: siler). Diğer satırlar, yorumlar,
    sıra, satır sonları ve BOM korunur. Önce geçici dosyaya yazılıp sonra yerine konur. Değişiklik olduysa True."""
    if not (dosya or AYAR_DOSYASI):
        return False
    dosya = Path(dosya or AYAR_DOSYASI)
    if not dosya.exists():
        return False
    ham = dosya.read_bytes()
    bom = b"\xef\xbb\xbf" if ham.startswith(b"\xef\xbb\xbf") else b""
    satirlar = ham[len(bom):].decode("utf-8").splitlines(keepends=True)
    desenler = {ad: _satir_deseni(ad) for ad in adlar}
    yeni, degisti = [], False
    for satir in satirlar:
        govde = satir.rstrip("\r\n")
        son = satir[len(govde):]
        ad = next((a for a, d in desenler.items() if d.match(govde)), None)
        if ad is None:
            yeni.append(satir)
            continue
        degisti = True
        if yorum:
            yeni.append(f"# Anahtar Windows Credential Manager'da saklanıyor ({hedef(ad)}){son or os.linesep}")
    if not degisti:
        return False
    fd, gecici = tempfile.mkstemp(dir=dosya.parent, prefix=".env.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(bom + "".join(yeni).encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(gecici, dosya)
    except BaseException:
        try:
            os.unlink(gecici)
        except OSError:
            pass
        raise
    return True


# ---------------------------------------------------------------- oku / yaz / sil


def kaynakli_oku(ad: str) -> tuple:
    """(değer, kaynak): kaynak "ortam", "depo", "dosya" ya da "" (yok)."""
    deger = os.environ.get(ad, "").strip()
    if deger:
        _tani(deger)
        return deger, "ortam"
    d = depo()
    if d is not None and ad not in basarisiz:
        try:
            deger = (d.oku(hedef(ad)) or "").strip()
        except AnahtarHatasi as e:
            _uyar(f"{ad} Credential Manager'dan okunamadı: {e}")
            deger = ""
        if deger:
            _tani(deger)
            return deger, "depo"
    deger = dosya_degerleri().get(ad, "")
    if deger:
        _tani(deger)
        return deger, "dosya"
    return "", ""


def oku(ad: str) -> str:
    return kaynakli_oku(ad)[0]


def yaz(ad: str, deger: str) -> None:
    """Depoya yazar ve geri okuyup doğrular; olmazsa AnahtarHatasi. Başarılıysa .env'de kalmış satırı kaldırır."""
    deger = deger.strip()
    if ad not in ADLAR:
        raise AnahtarHatasi(f"bilinmeyen anahtar adı: {ad}")
    if not deger:
        raise AnahtarHatasi("boş anahtar kaydedilemez")
    _tani(deger)
    d = depo()
    if d is None:
        raise AnahtarHatasi("Credential Manager kullanılamıyor")
    d.yaz(hedef(ad), deger)
    if d.oku(hedef(ad)) != deger:
        raise AnahtarHatasi("yazılan anahtar geri okunduğunda aynı değil")
    basarisiz.discard(ad)
    try:
        dosyadan_kaldir([ad])
    except (OSError, UnicodeDecodeError) as e:
        _uyar(f"{ad} .env'den kaldırılamadı ({type(e).__name__}); Credential Manager'daki kullanılacak")


def sil(ad: str) -> bool:
    """Depodan ve (kalmışsa) .env'den siler. Bir şey silindiyse True. Ortam değişkenine dokunmaz."""
    silindi = False
    d = depo()
    if d is not None:
        silindi = bool(d.sil(hedef(ad)))
    try:
        silindi = dosyadan_kaldir([ad], yorum=False) or silindi
    except (OSError, UnicodeDecodeError) as e:
        _uyar(f"{ad} .env'den silinemedi ({type(e).__name__})")
    basarisiz.discard(ad)
    return silindi


# ---------------------------------------------------------------- taşıma


def tasi(dosya: Path | None = None) -> dict:
    """.env'deki anahtarları depoya taşır. {ad: "tasindi" | "basarisiz"} döndürür (taşınacak bir şey yoksa {}).
    Yazma ya da doğrulama başarısız olan anahtarın .env satırına DOKUNULMAZ ve o anahtar .env'den okunur."""
    dosya = dosya or AYAR_DOSYASI
    if not dosya:
        return {}
    dosya = Path(dosya)
    degerler = dosya_degerleri(dosya)
    if not degerler:
        return {}
    d = depo()
    sonuc, tasinan = {}, []
    for ad, deger in degerler.items():
        _tani(deger)
        try:
            if d is None:
                raise AnahtarHatasi("Credential Manager kullanılamıyor")
            d.yaz(hedef(ad), deger)
            if d.oku(hedef(ad)) != deger:
                raise AnahtarHatasi("yazılan anahtar geri okunduğunda aynı değil")
        except Exception as e:  # noqa: BLE001  ne olursa olsun .env'ye dokunma
            sonuc[ad] = "basarisiz"
            basarisiz.add(ad)
            _uyar(f"{ad} Credential Manager'a taşınamadı, .env'den kullanılmaya devam ediliyor: "
                  f"{e if isinstance(e, AnahtarHatasi) else type(e).__name__}")
            continue
        sonuc[ad] = "tasindi"
        tasinan.append(ad)
    if tasinan:
        try:
            dosyadan_kaldir(tasinan, dosya)
            _uyar(f"Anahtarlar Credential Manager'a taşındı: {', '.join(tasinan)}", logging.INFO)
        except (OSError, UnicodeDecodeError) as e:
            _uyar(f".env güncellenemedi ({type(e).__name__}); anahtarlar Credential Manager'da, .env'deki satırlar "
                  "duruyor")
    return sonuc


def baslat(dosya: Path) -> dict:
    """config: ayar dosyasını kaydet ve taşımayı yap."""
    global AYAR_DOSYASI
    AYAR_DOSYASI = Path(dosya)
    try:
        return tasi(AYAR_DOSYASI)
    except Exception as e:  # noqa: BLE001  taşıma hiçbir koşulda Lotus'u açılmaz hâle getirmesin
        _uyar(f"Anahtar taşıma yapılamadı ({type(e).__name__}); .env'den devam ediliyor")
        basarisiz.update(ADLAR)
        return {}
