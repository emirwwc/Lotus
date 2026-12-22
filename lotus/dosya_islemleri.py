"""Dosya işlemleri ve geri al (1.4.0 adım 10): taşı, kopyala, yeniden adlandır, klasör oluştur, Geri Dönüşüm Kutusu'na
at, geri al.

Kurallar:
- Her yol ortak yol kuralından geçer (lotus/yollar.py yol_izinli_mi).
- Üzerine yazma YOK: hedefte aynı ad varsa "ad (2).uzantı" olur.
- Yeniden adlandırma, adı program ya da betik uzantısına (kapilar.CALISTIRILABILIR) çeviremez; uzantı değişiyorsa kartta
  açıkça yazar.
- Silme yalnız Geri Dönüşüm Kutusu'na (SHFileOperation + FOF_ALLOWUNDO). Kalıcı silen bir yol yok. Kutu kapalıysa ya da
  sürücüde yoksa (USB bellek, ağ) hiç silinmez ve nedeni söylenir.
- Onay: taşı / yeniden adlandır / sil her zaman. Kopyala ve klasör oluştur oturum temizken onaysız; okunan bir dış
  içerikten sonra (kirli tur) hepsi ⚠ ile sorulur. Kopyada 2 GB üstü ya da yalnız bulutta duran OneDrive dosyası varsa
  uyarı için kart yine açılır.
- Toplu işlem: kartta sayı + ilk 10 ad + toplam boyut, tek onay; en fazla 200 dosya (klasörlerin içindekiler dahil).
- Geri al günlüğü: veri/geri_al.json (kalici.py), son 50 işlem, 7 günden eskisi silinir. Grup kimliği alanı çok adımlı
  görevler için şimdiden var (aynı gruptakiler birlikte geri alınır).
- Log: dosya adı ve yol yazılmaz; yalnız işlem türü ve sayı.
"""
import ctypes
import logging
import os
import shutil
import threading
import time
import uuid
from ctypes import wintypes
from datetime import datetime, timedelta
from pathlib import Path

from . import kapilar, yollar
from .onay import RED_MESAJI, Hata

SINIR = 200  # toplu işlemde en fazla dosya
BUYUK = 2 * 1024 ** 3  # bu boyutun üstünde kartta uyarı
KAYIT_SINIRI, KAYIT_GUN = 50, 7
GUNLUK: Path | None = None  # testler geçici dosyaya yönlendirir; yoksa config.VERI / "geri_al.json"
_kilit = threading.RLock()

FILE_ATTRIBUTE_OFFLINE, FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x1000, 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
_BULUTTA = FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS
_AYRILMIS = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}

TURLER = {"tasi": "taşındı", "kopyala": "kopyalandı", "adlandir": "yeniden adlandırıldı", "klasor": "oluşturuldu",
          "sil": "Geri Dönüşüm Kutusu'na atıldı"}


# ---------------------------------------------------------------- küçük yardımcılar


def _boyut_metni(n: int) -> str:
    for birim, bolen in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if n >= bolen:
            return f"{n / bolen:.1f} {birim}".replace(".", ",")
    return f"{n} bayt"


def _liste(yollar_) -> list:
    if isinstance(yollar_, (str, Path)):
        yollar_ = [yollar_]
    sonuc, gorulen = [], set()
    for y in yollar_ or []:
        metin = str(y).strip()
        if metin and os.path.normcase(metin) not in gorulen:
            gorulen.add(os.path.normcase(metin))
            sonuc.append(metin)
    return sonuc


def ad_engeli(ad: str) -> str | None:
    """Windows'ta geçerli, tek parça bir ad mı? (engel nedeni ya da None)"""
    if not ad or ad in (".", ".."):
        return "Yeni ad boş olamaz."
    if any(c in ad for c in '\\/:*?"<>|') or any(ord(c) < 32 for c in ad):
        return "Adda \\ / : * ? \" < > | gibi karakterler olamaz."
    if ad != ad.rstrip(" ."):
        return "Ad nokta ya da boşlukla bitemez."
    if ad.split(".")[0].strip().lower() in _AYRILMIS:
        return "Bu ad Windows'ta ayrılmış (CON, NUL, COM1…); başka bir ad seç."
    if len(ad) > 200:
        return "Ad çok uzun."
    return None


def _tur_adi(ogeler: list) -> str:
    klasor = sum(1 for p in ogeler if Path(p).is_dir())
    if klasor == 0:
        return "dosya"
    return "klasör" if klasor == len(ogeler) else "öğe"


def benzersiz(hedef: Path, ayrilan: set | None = None) -> Path:
    """Hedef boşsa kendisi; doluysa 'ad (2).uzantı', 'ad (3).uzantı'… (klasörde 'ad (2)')."""
    ayrilan = ayrilan if ayrilan is not None else set()

    def dolu(p):
        return p.exists() or os.path.lexists(p) or os.path.normcase(str(p)) in ayrilan
    if not dolu(hedef):
        return hedef
    kok, uzanti = (hedef.stem, hedef.suffix) if not hedef.is_dir() and hedef.suffix else (hedef.name, "")
    n = 2
    while dolu(hedef.with_name(f"{kok} ({n}){uzanti}")):
        n += 1
    return hedef.with_name(f"{kok} ({n}){uzanti}")


def tara(p: Path) -> dict:
    """{'dosya': sayı, 'boyut': bayt, 'baglanti': içinde junction/sembolik bağlantı var mı, 'bulutta': yalnız
    bulutta duran dosya sayısı, 'fazla': SINIR aşıldı mı}. Bağlantıların içine girilmez."""
    s = {"dosya": 0, "boyut": 0, "baglanti": False, "bulutta": 0, "fazla": False}

    def dosya(st):
        s["dosya"] += 1
        s["boyut"] += st.st_size
        if getattr(st, "st_file_attributes", 0) & _BULUTTA:
            s["bulutta"] += 1
    try:
        st = os.stat(p, follow_symlinks=False)
    except OSError:
        return s
    if not Path(p).is_dir() or yollar.baglanti_mi(p):
        if yollar.baglanti_mi(p):
            s["baglanti"] = True
        dosya(st)
        return s
    yigin = [Path(p)]
    while yigin:
        d = yigin.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    if yollar.baglanti_mi(e.path):
                        s["baglanti"] = True
                        continue
                    if e.is_dir(follow_symlinks=False):
                        yigin.append(Path(e.path))
                    else:
                        dosya(e.stat(follow_symlinks=False))
                        if s["dosya"] > SINIR:
                            s["fazla"] = True
                            return s
        except OSError:
            continue
    return s


def imza(p: Path) -> list | None:
    """İşlemden sonraki durum: dosyada [boyut, değişme zamanı], klasörde [dosya sayısı, toplam boyut, en yeni zaman].
    Geri almadan önce karşılaştırılır (arada değişmişse sorulur)."""
    try:
        st = os.stat(p, follow_symlinks=False)
    except OSError:
        return None
    if not Path(p).is_dir():
        return ["d", st.st_size, st.st_mtime_ns]
    sayi, toplam, en_yeni = 0, 0, st.st_mtime_ns
    for kok, klasorler, dosyalar in os.walk(p):
        for ad in klasorler + dosyalar:
            try:
                st = os.stat(os.path.join(kok, ad), follow_symlinks=False)
            except OSError:
                continue
            sayi += 1
            toplam += 0 if ad in klasorler else st.st_size
            en_yeni = max(en_yeni, st.st_mtime_ns)
        if sayi > 5000:
            break
    return ["k", sayi, toplam, en_yeni]


def _surucu(p) -> str:
    return os.path.splitdrive(os.path.realpath(p))[0].lower()


def _neden(e: OSError) -> str:
    """Kullanıcıya söylenecek kısa neden (yol içermez)."""
    if isinstance(e, PermissionError):
        return "erişim engellendi ya da dosya başka bir programda açık"
    if isinstance(e, FileNotFoundError):
        return "öğe bulunamadı"
    if isinstance(e, FileExistsError):
        return "hedefte aynı adda bir öğe belirdi"
    if getattr(e, "winerror", None) == 112 or getattr(e, "errno", None) == 28:
        return "diskte yer yok"
    return "Windows işlemi tamamlayamadı"


def _log(tur: str, sayi: int, ek: str = "") -> None:
    logging.info("Dosya işlemi: %s, %d öğe%s", tur, sayi, ek)


# ---------------------------------------------------------------- Geri Dönüşüm Kutusu


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _pack_ = 1 if ctypes.sizeof(ctypes.c_void_p) == 4 else 8
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_wchar_p),
                ("pTo", ctypes.c_wchar_p), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", ctypes.c_wchar_p)]


class _SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]


FO_DELETE = 3
FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 0x4, 0x10, 0x40, 0x400
FOF_WANTNUKEWARNING = 0x4000  # kalıcı silinecekse (kutuya sığmıyorsa) sormadan silmez, Windows uyarır
DRIVE_FIXED = 3


class GeriDonusumKutusu:
    """Windows Geri Dönüşüm Kutusu. Testler sahtesini kullanır (gerçek kutuya dokunulmaz)."""

    def engel(self, yol: Path, boyut: int) -> str | None:
        """Bu öğe kutuya gidebilir mi? Gidemezse (kalıcı silinirdi) nedeni."""
        kok = os.path.splitdrive(os.path.realpath(yol))[0] + "\\"
        if yollar._surucu_turu(kok) != DRIVE_FIXED:
            return ("Bu sürücüde (USB bellek, hafıza kartı, ağ ya da CD) Geri Dönüşüm Kutusu yok; dosyalar kalıcı "
                    "silinirdi. Silmiyorum; istersen kendin silebilirsin.")
        for kovan in ("HKCU", "HKLM"):
            if _kayit_degeri(kovan, r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer",
                             "NoRecycleFiles") == 1:
                return "Geri Dönüşüm Kutusu bu bilgisayarda ilkeyle kapatılmış; dosyalar kalıcı silinirdi. Silmiyorum."
        guid = _hacim_kimligi(kok)
        if guid:
            anahtar = rf"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume\{guid}"
            if _kayit_degeri("HKCU", anahtar, "NukeOnDelete") == 1:
                return ("Bu sürücüde Geri Dönüşüm Kutusu kapalı (dosyalar hemen siliniyor). Silmiyorum; kutuyu "
                        "Geri Dönüşüm Kutusu özelliklerinden açabilirsin.")
            kapasite = _kayit_degeri("HKCU", anahtar, "MaxCapacity")
            if isinstance(kapasite, int) and kapasite > 0 and boyut > kapasite * 1024 * 1024:
                return "Bu kadar büyük bir silme Geri Dönüşüm Kutusu'na sığmaz, kalıcı silinirdi. Silmiyorum."
        if not _kutu_var(kok):
            return "Bu sürücüdeki Geri Dönüşüm Kutusu'na ulaşamadım; silmiyorum."
        return None

    def at(self, yollar_: list) -> str | None:
        """Öğeleri kutuya atar; olmazsa kullanıcıya söylenecek neden."""
        kaynak = "\0".join(str(p) for p in yollar_) + "\0\0"
        islem = _SHFILEOPSTRUCTW(hwnd=None, wFunc=FO_DELETE, pFrom=kaynak, pTo=None,
                                 fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
                                 | FOF_WANTNUKEWARNING)
        sonuc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(islem))
        if sonuc != 0 or islem.fAnyOperationsAborted:
            return "Windows öğeleri Geri Dönüşüm Kutusu'na atamadı (dosya açık olabilir)."
        return None

    def klasorler(self, surucu: str) -> list:
        """Bu kullanıcının o sürücüdeki kutu klasörü ($Recycle.Bin\\<SID>; başkalarınınki okunamaz, atlanır)."""
        kok = Path(surucu + "\\") / "$Recycle.Bin"
        try:
            return [Path(e.path) for e in os.scandir(kok) if e.is_dir(follow_symlinks=False)]
        except OSError:
            return []

    def geri_getir(self, orijinal: Path, zaman: float) -> Path | None:
        """Kutudaki kaydı ($I) bulup öğeyi ($R) eski yerine (dolu ise 'ad (2)') taşır. Bulamazsa None."""
        aday = None
        for klasor in self.klasorler(os.path.splitdrive(str(orijinal))[0]):
            try:
                ogeler = list(os.scandir(klasor))
            except OSError:
                continue
            for e in ogeler:
                if not e.name.startswith("$I"):
                    continue
                bilgi = _i_oku(Path(e.path))
                if bilgi and os.path.normcase(bilgi[0]) == os.path.normcase(str(orijinal)) and bilgi[1] >= zaman - 5:
                    if aday is None or bilgi[1] > aday[1]:
                        aday = (Path(e.path), bilgi[1])
        if aday is None:
            return None
        i_dosyasi = aday[0]
        r_dosyasi = i_dosyasi.with_name("$R" + i_dosyasi.name[2:])
        if not os.path.lexists(r_dosyasi):
            return None
        hedef = benzersiz(Path(orijinal))
        try:
            os.rename(r_dosyasi, hedef)
        except OSError:
            return None
        try:
            os.remove(i_dosyasi)  # kutudaki boş kaydı kaldır (öğe artık yerinde)
        except OSError:
            pass
        return hedef


def _kayit_degeri(kovan: str, anahtar: str, ad: str):
    """Kayıt defterinden YALNIZ okur (HKCU/HKLM); yoksa None."""
    import winreg
    try:
        with winreg.OpenKey({"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}[kovan], anahtar) as k:
            return winreg.QueryValueEx(k, ad)[0]
    except OSError:
        return None


def _hacim_kimligi(kok: str) -> str | None:
    hacim = ctypes.create_unicode_buffer(64)
    if not ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(ctypes.c_wchar_p(kok), hacim, 64):
        return None
    v = hacim.value
    return v[v.find("{"):v.find("}") + 1] if "{" in v else None


def _kutu_var(kok: str) -> bool:
    bilgi = _SHQUERYRBINFO(cbSize=ctypes.sizeof(_SHQUERYRBINFO))
    return ctypes.windll.shell32.SHQueryRecycleBinW(ctypes.c_wchar_p(kok), ctypes.byref(bilgi)) == 0


def _i_oku(yol: Path) -> tuple[str, float] | None:
    """$I dosyası: (özgün yol, silinme zamanı). Sürüm 2 (Windows 10+) ve 1 (Vista–8)."""
    try:
        b = yol.read_bytes()
        surum = int.from_bytes(b[0:8], "little")
        zaman = int.from_bytes(b[16:24], "little") / 1e7 - 11644473600
        if surum == 2:
            n = int.from_bytes(b[24:28], "little")
            ad = b[28:28 + 2 * n].decode("utf-16-le")
        elif surum == 1:
            ad = b[24:24 + 520].decode("utf-16-le")
        else:
            return None
        return ad.split("\0")[0], zaman
    except (OSError, UnicodeDecodeError, ValueError):
        return None


KUTU = GeriDonusumKutusu()


# ---------------------------------------------------------------- geri al günlüğü


def _gunluk_yolu() -> Path:
    if GUNLUK is not None:
        return GUNLUK
    from . import config
    return config.VERI / "geri_al.json"


def _kayitlar() -> list:
    from . import kalici
    kayitlar = kalici.oku(_gunluk_yolu(), [], list)
    sinir = (datetime.now() - timedelta(days=KAYIT_GUN)).isoformat(timespec="seconds")
    return [k for k in kayitlar if isinstance(k, dict) and str(k.get("zaman", "")) >= sinir]


def _yaz(kayitlar: list) -> None:
    from . import kalici
    kalici.yaz(_gunluk_yolu(), kayitlar[-KAYIT_SINIRI:], silme=True)


_gorev = threading.local()  # çok adımlı görev (lotus/gorev.py): bu iş parçacığındaki işlemler tek grupta


class grup:
    """with dosya_islemleri.grup(kimlik): bu iş parçacığındaki dosya işlemleri aynı grupla günlüğe yazılır;
    geri_al(kimlik) hepsini birlikte geri alır."""

    def __init__(self, kimlik: str):
        self.kimlik = kimlik

    def __enter__(self):
        _gorev.grup = self.kimlik
        return self

    def __exit__(self, *_):
        _gorev.grup = None
        return False


def _kaydet(tur: str, ogeler: list, grup: str | None = None) -> str:
    grup = grup or getattr(_gorev, "grup", None)
    kimlik = uuid.uuid4().hex[:12]
    with _kilit:
        kayitlar = _kayitlar()
        kayitlar.append({"id": kimlik, "grup": grup, "zaman": datetime.now().isoformat(timespec="seconds"),
                         "tur": tur, "ogeler": ogeler, "geri_alindi": False})
        _yaz(kayitlar)
    return kimlik


# ---------------------------------------------------------------- onay


def _onayla(onay, baslik: str, ayrinti: str, her_zaman: bool):
    """None: devam. Aksi hâlde araçtan dönecek ret metni."""
    from . import dis_icerik
    kirli = dis_icerik.kirli()
    if not (her_zaman or kirli):
        return None
    if onay is None:
        return Hata(dis_icerik.KIRLI_ONAYSIZ if kirli else "Bu işlem onay gerektiriyor ama onay ekranı yok.")
    if not onay.iste(baslik, ayrinti):  # kirliyken Onay.iste kartın başına ⚠ ekler
        return dis_icerik.KIRLI_RED if kirli else RED_MESAJI
    return None


def _kart(ogeler: list, boyut: int, hedef: Path | None = None, notlar=()) -> str:
    satirlar = [f"{len(ogeler)} öğe · {_boyut_metni(boyut)}"]
    for p in ogeler[:10]:
        satirlar.append("• " + Path(p).name + ("\\" if Path(p).is_dir() else ""))
    if len(ogeler) > 10:
        satirlar.append(f"… ve {len(ogeler) - 10} öğe daha")
    satirlar.append("Yer: " + yollar.kisalt(Path(ogeler[0]).parent) if hedef is None else "Hedef: " + yollar.kisalt(hedef))
    return "\n".join(satirlar + [n for n in notlar if n])


def _bildir(arayuz, metin: str, kimlik: str) -> None:
    if arayuz is not None and hasattr(arayuz, "dosya_bildirimi"):
        try:
            arayuz.dosya_bildirimi(metin, kimlik)
        except Exception:
            logging.warning("Dosya bildirimi gösterilemedi")


# ---------------------------------------------------------------- ortak hazırlık


def _kaynaklar(yollar_, islem: str, kopya: bool):
    """(yollar, toplam tarama) ya da Hata. islem: yol kuralındaki işlem ('degistir' ya da kopyada 'oku')."""
    liste = _liste(yollar_)
    if not liste:
        return Hata("Hangi dosyalar? Tam yollarını söyle.")
    ogeler, toplam = [], {"dosya": 0, "boyut": 0, "bulutta": 0, "baglanti": False}
    for metin in liste:
        izinli, neden = yollar.yol_izinli_mi(metin, islem)
        if not izinli:
            return Hata(neden)
        p = Path(os.path.normpath(metin))
        if not os.path.lexists(p):
            return Hata(f"'{p.name}' bulunamadı.")
        ogeler.append(p)
    for p in ogeler:
        if any(q is not p and yollar._altinda(p, q) for q in ogeler):
            return Hata("Aynı öğe listede iki kez var (biri diğerinin içinde).")
    for p in ogeler:
        t = tara(p)
        for k in ("dosya", "boyut", "bulutta"):
            toplam[k] += t[k]
        toplam["baglanti"] |= t["baglanti"]
        if t["fazla"] or toplam["dosya"] > SINIR:
            return Hata(f"En fazla {SINIR} dosyayla toplu işlem yapabilirim; bu seçimde daha fazlası var. Daha küçük "
                        "parçalara böl.")
    if kopya and toplam["baglanti"]:
        return Hata("Klasörün içinde bir bağlantı (junction/kısayol bağlantısı) var; güvenlik için kopyalamıyorum.")
    return ogeler, toplam


def _hedef_klasor(hedef_klasor: str):
    izinli, neden = yollar.yol_izinli_mi(hedef_klasor, "listele")
    if not izinli:
        return Hata(neden)
    hedef = Path(os.path.normpath(str(hedef_klasor).strip()))
    if not hedef.is_dir():
        return Hata("Hedef klasör yok. İstersen önce klasörü oluşturayım.")
    return hedef


def _hedefler(ogeler: list, hedef: Path):
    """Her öğe için çakışmasız hedef yolu (ya da Hata)."""
    ayrilan, sonuc = set(), []
    for p in ogeler:
        if yollar._altinda(hedef, p):
            return Hata("Bir klasör kendi içine taşınamaz ya da kopyalanamaz.")
        son = benzersiz(hedef / p.name, ayrilan)
        izinli, neden = yollar.yol_izinli_mi(son, "yaz")
        if not izinli:
            return Hata(neden)
        ayrilan.add(os.path.normcase(str(son)))
        sonuc.append(son)
    return sonuc


def _kopyala(kaynak: Path, hedef: Path) -> None:
    """Üzerine yazmadan kopya (hedef 'x' kipinde açılır; klasörde hedef olmamalı)."""
    def tek(k, h):
        with open(k, "rb") as fk, open(h, "xb") as fh:
            shutil.copyfileobj(fk, fh, 1024 * 1024)
        shutil.copystat(k, h)
    if kaynak.is_dir():
        shutil.copytree(kaynak, hedef, copy_function=tek)
    else:
        tek(kaynak, hedef)


def _dogrula(kaynak: Path, hedef: Path) -> bool:
    """Sürücüler arası taşımada kaynağı silmeden önce: dosya sayısı ve her dosyanın boyutu aynı mı?"""
    def harita(kok: Path) -> dict:
        if not kok.is_dir():
            return {"": kok.stat().st_size}
        h = {}
        for k, _, dosyalar in os.walk(kok):
            for ad in dosyalar:
                yol = os.path.join(k, ad)
                h[os.path.relpath(yol, kok).lower()] = os.stat(yol).st_size
        return h
    try:
        return harita(kaynak) == harita(hedef)
    except OSError:
        return False


def _geri_temizle(hedef: Path) -> None:
    """Yarım kalan kendi kopyamızı kaldırır (yalnız bu işlemde oluşturulan hedef)."""
    try:
        if hedef.is_dir():
            shutil.rmtree(hedef)
        elif hedef.exists():
            os.remove(hedef)
    except OSError:
        logging.warning("Yarım kalan kopya temizlenemedi")


def _tasi_bir(kaynak: Path, hedef: Path) -> None:
    if _surucu(kaynak) == _surucu(hedef.parent):
        os.rename(kaynak, hedef)  # hedef varsa Windows'ta hata verir: üzerine yazılmaz
        return
    _kopyala(kaynak, hedef)  # sürücüler arası: kopyala, doğrula, sonra kaynağı kaldır
    if not _dogrula(kaynak, hedef):
        _geri_temizle(hedef)
        raise OSError("doğrulama başarısız")
    if kaynak.is_dir():
        shutil.rmtree(kaynak)
    else:
        os.remove(kaynak)


def _ozet(sayi: int, tur_adi: str, fiil: str, hatalar: list) -> str:
    metin = f"{sayi} {tur_adi} {fiil}."
    if hatalar:
        metin += f" {len(hatalar)} öğe yapılamadı ({hatalar[0]})."
    return metin


# ---------------------------------------------------------------- araçlar


def araclar(onay=None, arayuz=None) -> list:
    def dosya_tasi(yollar: list[str], hedef_klasor: str) -> str:
        """Dosya ya da klasörleri başka bir klasöre taşır (her zaman onay ister; üzerine yazmaz, aynı ad varsa
        'ad (2)' olur). yollar: taşınacakların tam yolları; hedef_klasor: var olan klasörün tam yolu.
        Yalnız izinli klasörlerde çalışır; en fazla 200 dosya. 'geri al' ile geri alınabilir."""
        hazir = _kaynaklar(yollar, "degistir", kopya=False)
        if isinstance(hazir, Hata):
            return hazir
        ogeler, toplam = hazir
        hedef = _hedef_klasor(hedef_klasor)
        if isinstance(hedef, Hata):
            return hedef
        ogeler = [p for p in ogeler if os.path.normcase(str(p.parent)) != os.path.normcase(str(hedef))]
        if not ogeler:
            return Hata("Bunlar zaten o klasörde.")
        sonlar = _hedefler(ogeler, hedef)
        if isinstance(sonlar, Hata):
            return sonlar
        arasi = any(_surucu(p) != _surucu(hedef) for p in ogeler)
        if arasi and toplam["baglanti"]:
            return Hata("Klasörün içinde bir bağlantı (junction) var; başka sürücüye taşımıyorum.")
        notlar = [_yeniden_ad_notu(ogeler, sonlar),
                  "Başka bir sürücüye taşınıyor: önce kopyalanır, kopya doğrulanınca kaynak kaldırılır." if arasi else "",
                  _boyut_notu(toplam), _bulut_notu(toplam) if arasi else ""]
        ret = _onayla(onay, "Lotus bunları taşısın mı?", _kart(ogeler, toplam["boyut"], hedef, notlar), True)
        if ret is not None:
            return ret
        yapilan, hatalar = [], []
        for p, son in zip(ogeler, sonlar):
            try:
                _tasi_bir(p, son)
                yapilan.append({"once": str(p), "sonra": str(son), "imza": imza(son)})
            except OSError as e:
                hatalar.append(_neden(e))
        if not yapilan:
            return Hata(f"Taşıyamadım: {hatalar[0]}.")
        kimlik = _kaydet("tasi", yapilan)
        _log("taşı", len(yapilan), " (sürücüler arası)" if arasi else "")
        tur_adi = _tur_adi([Path(o["sonra"]) for o in yapilan])
        _bildir(arayuz, f"{len(yapilan)} {tur_adi} taşındı", kimlik)
        return _ozet(len(yapilan), tur_adi, f"{yollar_kisa(hedef)} klasörüne taşındı", hatalar)

    def dosya_kopyala(yollar: list[str], hedef_klasor: str) -> str:
        """Dosya ya da klasörleri başka bir klasöre kopyalar (üzerine yazmaz; aynı ad varsa 'ad (2)').
        yollar: kopyalanacakların tam yolları; hedef_klasor: var olan klasörün tam yolu. En fazla 200 dosya."""
        hazir = _kaynaklar(yollar, "oku", kopya=True)
        if isinstance(hazir, Hata):
            return hazir
        ogeler, toplam = hazir
        hedef = _hedef_klasor(hedef_klasor)
        if isinstance(hedef, Hata):
            return hedef
        sonlar = _hedefler(ogeler, hedef)
        if isinstance(sonlar, Hata):
            return sonlar
        buyuk, bulut = toplam["boyut"] > BUYUK, toplam["bulutta"] > 0
        notlar = [_yeniden_ad_notu(ogeler, sonlar), _boyut_notu(toplam), _bulut_notu(toplam)]
        ret = _onayla(onay, "Lotus bunları kopyalasın mı?", _kart(ogeler, toplam["boyut"], hedef, notlar),
                      buyuk or bulut)
        if ret is not None:
            return ret
        yapilan, hatalar = [], []
        for p, son in zip(ogeler, sonlar):
            try:
                _kopyala(p, son)
                yapilan.append({"once": str(p), "sonra": str(son), "imza": imza(son)})
            except OSError as e:
                _geri_temizle(son)
                hatalar.append(_neden(e))
        if not yapilan:
            return Hata(f"Kopyalayamadım: {hatalar[0]}.")
        kimlik = _kaydet("kopyala", yapilan)
        _log("kopyala", len(yapilan))
        tur_adi = _tur_adi([Path(o["sonra"]) for o in yapilan])
        _bildir(arayuz, f"{len(yapilan)} {tur_adi} kopyalandı", kimlik)
        return _ozet(len(yapilan), tur_adi, f"{yollar_kisa(hedef)} klasörüne kopyalandı", hatalar)

    def yeniden_adlandir(yol: str, yeni_ad: str) -> str:
        """Bir dosyanın ya da klasörün adını değiştirir (her zaman onay ister). yeni_ad yalnız ad (uzantısıyla, ör.
        'rapor-2026.pdf'); klasör yolu değil. Ad program ya da betik uzantısına (.exe, .bat, .ps1…) çevrilemez;
        aynı ad varsa 'ad (2)' olur."""
        izinli, neden = yollar_kural(yol, "degistir")
        if not izinli:
            return Hata(neden)
        p = Path(os.path.normpath(str(yol).strip()))
        if not os.path.lexists(p):
            return Hata(f"'{p.name}' bulunamadı.")
        yeni_ad = str(yeni_ad or "").lstrip().rstrip("\r\n")  # sondaki boşluk/nokta hile denetimine kalır
        engel = ad_engeli(yeni_ad)
        if engel:
            return Hata(engel)
        if kapilar.calistirilabilir_mi(yeni_ad):
            return Hata(f"Güvenlik nedeniyle adı program ya da betik uzantısına ({kapilar.uzanti(yeni_ad)}) "
                        "çeviremem.")
        if yeni_ad == p.name:
            return Hata("Adı zaten bu.")
        sadece_harf = yeni_ad.lower() == p.name.lower()  # yalnız büyük/küçük harf değişiyor: aynı öğe
        son = p.with_name(yeni_ad) if sadece_harf else benzersiz(p.with_name(yeni_ad))
        izinli, neden = yollar_kural(son, "yaz")
        if not izinli:
            return Hata(neden)
        notlar = []
        eski_u, yeni_u = (p.suffix.lower(), son.suffix.lower()) if not p.is_dir() else ("", "")
        if eski_u != yeni_u:
            notlar.append(f"⚠ Uzantı değişiyor: {eski_u or '(uzantısız)'} → {yeni_u or '(uzantısız)'}. Dosya başka "
                          "bir programla açılabilir ya da açılmayabilir.")
        if son.name != yeni_ad:
            notlar.append(f"Aynı adda bir öğe olduğu için yeni ad: {son.name}")
        ayrinti = f"{p.name}\n→ {son.name}\nYer: {yollar.kisalt(p.parent)}" + "".join("\n" + n for n in notlar)
        ret = _onayla(onay, "Lotus bunu yeniden adlandırsın mı?", ayrinti, True)
        if ret is not None:
            return ret
        try:
            os.rename(p, son)
        except OSError as e:
            return Hata(f"Yeniden adlandıramadım: {_neden(e)}.")
        kimlik = _kaydet("adlandir", [{"once": str(p), "sonra": str(son), "imza": imza(son)}])
        _log("yeniden adlandır", 1)
        _bildir(arayuz, "1 " + ("klasör" if son.is_dir() else "dosya") + " yeniden adlandırıldı", kimlik)
        return f"Adı '{son.name}' oldu."

    def klasor_olustur(yol: str) -> str:
        """Yeni bir klasör oluşturur. yol: oluşturulacak klasörün tam yolu (ör. Belgeler içinde 'Faturalar').
        Aynı adda klasör varsa 'ad (2)' olur. Yalnız izinli klasörlerde."""
        izinli, neden = yollar_kural(yol, "yaz")
        if not izinli:
            return Hata(neden)
        p = Path(os.path.normpath(str(yol).strip()))
        engel = ad_engeli(p.name)
        if engel:
            return Hata(engel)
        son = benzersiz(p)
        izinli, neden = yollar_kural(son, "yaz")
        if not izinli:
            return Hata(neden)
        olusacak = [q for q in [son, *son.parents] if not q.exists()][::-1]
        for q in olusacak:
            engel = ad_engeli(q.name)
            if engel:
                return Hata(engel)
        ret = _onayla(onay, "Lotus bu klasörü oluştursun mu?", f"{son.name}\\\nYer: {yollar.kisalt(son.parent)}",
                      False)
        if ret is not None:
            return ret
        try:
            for q in olusacak:
                os.mkdir(q)
        except OSError as e:
            return Hata(f"Klasörü oluşturamadım: {_neden(e)}.")
        kimlik = _kaydet("klasor", [{"sonra": str(q), "imza": imza(q)} for q in olusacak])
        _log("klasör oluştur", len(olusacak))
        _bildir(arayuz, "1 klasör oluşturuldu", kimlik)
        return f"'{son.name}' klasörü {yollar_kisa(son.parent)} içinde oluşturuldu."

    def geri_donusum_kutusuna_at(yollar: list[str]) -> str:
        """Dosya ya da klasörleri Geri Dönüşüm Kutusu'na atar (her zaman onay ister; kalıcı silmez). Kutu kapalıysa ya
        da sürücüde yoksa (USB bellek) hiç silmez. yollar: tam yollar; en fazla 200 dosya. 'geri al' ile geri gelir."""
        hazir = _kaynaklar(yollar, "degistir", kopya=False)
        if isinstance(hazir, Hata):
            return hazir
        ogeler, toplam = hazir
        for p in ogeler:
            engel = KUTU.engel(p, toplam["boyut"])
            if engel:
                return Hata(engel)
        ret = _onayla(onay, "Lotus bunları Geri Dönüşüm Kutusu'na atsın mı?",
                      _kart(ogeler, toplam["boyut"], None, ["Geri Dönüşüm Kutusu'ndan geri getirilebilir."]), True)
        if ret is not None:
            return ret
        tur_adi = _tur_adi(ogeler)  # atılmadan önce (sonra klasör mü dosya mı anlaşılmaz)
        zaman = time.time()
        hata = KUTU.at(ogeler)
        kalan = [p for p in ogeler if os.path.lexists(p)]
        giden = [p for p in ogeler if not os.path.lexists(p)]
        if not giden:
            return Hata(hata or "Geri Dönüşüm Kutusu'na atamadım.")
        kimlik = _kaydet("sil", [{"once": str(p), "zaman": zaman} for p in giden])
        _log("Geri Dönüşüm Kutusu", len(giden))
        _bildir(arayuz, f"{len(giden)} {tur_adi} Geri Dönüşüm Kutusu'na atıldı", kimlik)
        metin = f"{len(giden)} {tur_adi} Geri Dönüşüm Kutusu'na atıldı."
        return metin + (f" {len(kalan)} öğe atılamadı (açık olabilir)." if kalan else "")

    def geri_al(kimlik: str = "") -> str:
        """Son dosya işlemini (taşıma, kopyalama, yeniden adlandırma, klasör oluşturma, Geri Dönüşüm Kutusu'na atma)
        geri alır. kimlik boşsa en son işlem. Hedef arada değiştiyse önce sorar. Hafıza için değil."""
        return geri_al_islemi(kimlik, onay)

    for f in (dosya_tasi, dosya_kopyala, yeniden_adlandir, klasor_olustur, geri_donusum_kutusuna_at, geri_al):
        f.kendi_onayi = True  # kart araç içinde (liste, boyut, uyarılarla) açılır; dış içerik kapısı ikinci kart açmaz
    return [dosya_tasi, dosya_kopyala, yeniden_adlandir, klasor_olustur, geri_donusum_kutusuna_at, geri_al]


def yollar_kural(yol, islem):
    return yollar.yol_izinli_mi(yol, islem)


def yollar_kisa(p: Path) -> str:
    return p.name or str(p)


def _yeniden_ad_notu(ogeler: list, sonlar: list) -> str:
    farkli = [(p, s) for p, s in zip(ogeler, sonlar) if p.name != s.name]
    if not farkli:
        return ""
    return f"Hedefte aynı adda öğe olduğu için {len(farkli)} öğe yeni adla gelecek (ör. {farkli[0][1].name})."


def _boyut_notu(toplam: dict) -> str:
    if toplam["boyut"] > BUYUK:
        return f"⚠ Toplam {_boyut_metni(toplam['boyut'])}: işlem uzun sürebilir ve diskte yer kaplar."
    return ""


def _bulut_notu(toplam: dict) -> str:
    if toplam["bulutta"]:
        return (f"⚠ {toplam['bulutta']} dosya yalnız OneDrive bulutunda duruyor: işlem için önce bu bilgisayara "
                "indirilecek.")
    return ""


# ---------------------------------------------------------------- geri al


def _degisti(oge: dict) -> bool:
    return oge.get("imza") is not None and imza(Path(oge["sonra"])) != oge["imza"]


def geri_al_islemi(kimlik: str = "", onay=None) -> str:
    """Model aracı ve HUD bildirimindeki "Geri al" düğmesi aynı yoldan geçer."""
    with _kilit:
        kayitlar = _kayitlar()
        adaylar = [k for k in kayitlar if not k.get("geri_alindi")]
        if kimlik:
            aranan = str(kimlik).strip()
            secilen = [k for k in adaylar if aranan in (k.get("id"), k.get("grup"))]  # işlem ya da görev grubu
            if not secilen:
                return Hata("Bu işlem bulunamadı ya da zaten geri alındı (geri al günlüğü 7 gün tutulur).")
        else:
            if not adaylar:
                return Hata("Geri alınacak bir dosya işlemi yok (son 7 gün).")
            secilen = [adaylar[-1]]
        grup = secilen[0].get("grup")
        if grup:  # çok adımlı görev: aynı gruptakiler birlikte, sondan başa
            secilen = [k for k in adaylar if k.get("grup") == grup]
        secilen = secilen[::-1]
    yok, degisen = [], []
    for k in secilen:
        for o in k["ogeler"]:
            if k["tur"] == "sil":
                continue
            if not os.path.lexists(o["sonra"]):
                yok.append(o)
            elif _degisti(o):
                degisen.append(o)
    notlar = []
    if degisen:
        notlar.append(f"⚠ {len(degisen)} öğe işlemden sonra değişmiş: " + ", ".join(Path(o['sonra']).name
                                                                                    for o in degisen[:5]))
    if yok:
        notlar.append(f"{len(yok)} öğe artık yerinde yok; onlar atlanacak.")
    ayrinti = "\n".join([_geri_al_tarifi(secilen)] + notlar)
    ret = _onayla(onay, "Lotus bu dosya işlemini geri alsın mı?", ayrinti, bool(degisen))
    if ret is not None:
        return ret
    yapilan, hatalar = 0, []
    for k in secilen:
        n, h = _geri_al_kayit(k, {id(o) for o in yok})
        yapilan += n
        hatalar += h
    with _kilit:
        kayitlar = _kayitlar()
        kimlikler = {k["id"] for k in secilen}
        for k in kayitlar:
            if k.get("id") in kimlikler:
                k["geri_alindi"] = True
        _yaz(kayitlar)
    _log("geri al", yapilan)
    if not yapilan:
        return Hata(hatalar[0] if hatalar else "Geri alınacak öğe kalmamış.")
    metin = f"Geri alındı ({yapilan} öğe)."
    if hatalar:
        metin += " " + hatalar[0]
    return metin


def _geri_al_tarifi(secilen: list) -> str:
    satirlar = []
    for k in secilen:
        n = len(k["ogeler"])
        ne = {"tasi": "taşıma", "kopyala": "kopyalama (kopyalar Geri Dönüşüm Kutusu'na gider)",
              "adlandir": "yeniden adlandırma", "klasor": "klasör oluşturma",
              "sil": "Geri Dönüşüm Kutusu'na atma (geri getirilir)"}.get(k["tur"], k["tur"])
        satirlar.append(f"{k['zaman'][11:16]} · {ne} · {n} öğe")
    return "\n".join(satirlar)


def _geri_al_kayit(k: dict, atla: set) -> tuple[int, list]:
    tur, yapilan, hatalar = k["tur"], 0, []
    ogeler = [o for o in k["ogeler"] if id(o) not in atla]
    if tur in ("tasi", "adlandir"):
        for o in reversed(ogeler):
            once, sonra = Path(o["once"]), Path(o["sonra"])
            hedef = once if os.path.normcase(str(once)) == os.path.normcase(str(sonra)) else benzersiz(once)
            izinli, neden = yollar.yol_izinli_mi(hedef, "yaz")
            if not izinli:
                hatalar.append(neden)
                continue
            try:
                if not hedef.parent.is_dir():
                    raise FileNotFoundError
                _tasi_bir(sonra, hedef)
                yapilan += 1
            except OSError as e:
                hatalar.append(f"Bir öğe geri alınamadı: {_neden(e)}.")
    elif tur in ("kopyala", "klasor"):
        for o in reversed(ogeler):
            sonra = Path(o["sonra"])
            if tur == "klasor" and sonra.is_dir() and not any(sonra.iterdir()):
                try:
                    os.rmdir(sonra)  # boş ve bizim oluşturduğumuz klasör
                    yapilan += 1
                except OSError as e:
                    hatalar.append(f"Klasör kaldırılamadı: {_neden(e)}.")
                continue
            engel = KUTU.engel(sonra, (imza(sonra) or [0, 0])[1] if sonra.is_file() else 0)
            if engel:
                hatalar.append(engel)
                continue
            hata = KUTU.at([sonra])
            if hata or os.path.lexists(sonra):
                hatalar.append(hata or "Geri Dönüşüm Kutusu'na atılamadı.")
            else:
                yapilan += 1
    elif tur == "sil":
        for o in ogeler:
            geri = KUTU.geri_getir(Path(o["once"]), float(o.get("zaman", 0)))
            if geri is None:
                hatalar.append("Bir öğeyi Geri Dönüşüm Kutusu'nda bulamadım; Geri Dönüşüm Kutusu'ndan elle geri "
                               "yükleyebilirsin.")
            else:
                yapilan += 1
    return yapilan, hatalar
