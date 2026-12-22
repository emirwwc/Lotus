"""Ortak yol kuralları (1.4.0 adım 9): Lotus'un dosya ve klasörlere dokunan her aracı buradan geçer.

Tek işlev: yol_izinli_mi(yol, islem) -> (izinli mi, neden). kapilar.py'nin yanında durur; kapılar "ne çalıştırılamaz",
bu modül "nereye dokunulabilir" sorusunu cevaplar. Araçlar: dosya_ara, klasor_listele, dosya_oku, klasor_ac, dosya
işlemleri (taşı, kopyala, yeniden adlandır, klasör oluştur, Geri Dönüşüm Kutusu) ve ileride VS Code'da açma.

İzinli kökler: kullanıcı klasörleri (Masaüstü, Belgeler, İndirilenler, Resimler, Müzik, Videolar; Windows'un gerçek
konumlarından, OneDrive'a yönlendirilmiş olsa da), OneDrive kökü ve ⚙ › Genel › İzinli klasörler'den eklenenler.
Ayarlardaki liste sesle değiştirilemez; yalnız ayarlardan değişir.

Yasaklar (izinli kökün içinde olsa da): Windows, Program Files (x86), ProgramData, AppData (tamamı), Lotus'un veri ve
kurulum klasörü, sürücü kökleri, gizli/sistem öznitelikli dosya ve klasörler, hassas dosyalar (şifre, anahtar,
tarayıcı verisi), izinli kökün dışına çıkan bağlantılar/junction'lar (yol çözülür ve yeniden denetlenir), ağ yolları
(\\\\sunucu, eşlenmiş ağ sürücüsü), "..", 8.3 kısa adlar (PROGRA~1), sondaki nokta/boşluk ve ":" (alternatif veri
akışı) hileleri. Yazılan yol ve çözülmüş gerçek yol ikisi de denetlenir.
"""
import ctypes
import os
import re
import uuid
from ctypes import wintypes
from pathlib import Path, PureWindowsPath

from .yardimci import tr_sade

# islem: okuyanlar kökün kendisinde de çalışır; değiştirenler yalnız kökün İÇİNDE (Masaüstü klasörünün kendisi
# taşınamaz, silinemez, yeniden adlandırılamaz)
OKUMA = frozenset({"oku", "listele", "ara", "ac"})
DEGISIM = frozenset({"degistir", "yaz"})  # degistir: var olan öğe (taşı/adlandır/sil); yaz: yeni oluşacak hedef

FILE_ATTRIBUTE_HIDDEN, FILE_ATTRIBUTE_SYSTEM = 0x2, 0x4
FILE_ATTRIBUTE_REPARSE_POINT = 0x400
IO_REPARSE_TAG_MOUNT_POINT, IO_REPARSE_TAG_SYMLINK = 0xA0000003, 0xA000000C
DRIVE_REMOTE = 4

AG_RED = "Ağ yollarına (\\\\sunucu, ağ sürücüsü) dokunmuyorum."
DISARIDA = ("Bu yer izin verdiğin klasörlerin dışında. Kullanıcı klasörlerin (Masaüstü, Belgeler, İndirilenler, "
            "Resimler, Müzik, Videolar), OneDrive ve ⚙ › Genel › İzinli klasörler'e eklediklerinle çalışırım.")

# Windows'un bilinen klasörleri (KNOWNFOLDERID): OneDrive'a yönlendirilmişse gerçek konum döner
_BILINEN = {
    "Masaüstü": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", "Belgeler": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "İndirilenler": "{374DE290-123F-4565-9164-39C4925E467B}", "Resimler": "{33E28130-4E1E-4676-835A-98395C3BC3BB}",
    "Müzik": "{4BD8D571-6D19-48D3-BE97-422220080E43}", "Videolar": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}",
}
_YEDEK_ADLAR = {"Masaüstü": "Desktop", "Belgeler": "Documents", "İndirilenler": "Downloads", "Resimler": "Pictures",
                "Müzik": "Music", "Videolar": "Videos"}


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


def _bilinen_klasor(guid: str) -> Path | None:
    try:
        u = uuid.UUID(guid)
        g = _GUID.from_buffer_copy(u.bytes_le)
        yol = ctypes.c_wchar_p()
        shell32 = ctypes.windll.shell32
        shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(_GUID), wintypes.DWORD, wintypes.HANDLE,
                                                 ctypes.POINTER(ctypes.c_wchar_p)]
        if shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(yol)) != 0:
            return None
        try:
            return Path(yol.value) if yol.value else None
        finally:
            ctypes.windll.ole32.CoTaskMemFree(yol)
    except (OSError, AttributeError, ValueError):
        return None


def _bilinen_klasorler() -> dict:
    """{'Masaüstü': Path, ...}: Windows'un gerçek konumları (yönlendirme dahil); alınamazsa ev klasöründeki ad."""
    ev = Path.home()
    sonuc = {}
    for ad, guid in _BILINEN.items():
        sonuc[ad] = _bilinen_klasor(guid) or ev / _YEDEK_ADLAR[ad]
    return sonuc


def _onedrive_kokleri() -> list:
    return [Path(v) for v in {os.environ.get(a) for a in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")} if v]


def ek_klasorler() -> list:
    """⚙ › Genel › İzinli klasörler'den eklenenler (veri/hud.json; sesle değiştirilemez)."""
    from .arayuz import hud_ayarlari
    return [Path(str(y)) for y in (hud_ayarlari().get("izinli_klasorler") or []) if str(y).strip()]


def _lotus_klasorleri() -> list:
    """Lotus'un kaynak/kurulum ve veri klasörleri (paketli .exe'de exe'nin klasörü de)."""
    import sys
    from . import config
    klasorler = [config.KOK, config.KAYNAK, config.KULLANICI, config.VERI]
    if getattr(sys, "frozen", False):
        klasorler.append(Path(sys.executable).parent)
    return klasorler


def _ortam(ad: str, yedek: str) -> Path:
    return Path(os.environ.get(ad) or yedek)


def _yasak_kokler() -> list:
    """[(yol, ad)]: içine hiç girilmeyen sistem klasörleri (izinli kökün altında olsalar da)."""
    ev = Path(os.environ.get("USERPROFILE") or Path.home())
    sistem = _ortam("SystemRoot", os.environ.get("windir") or "C:\\Windows")
    liste = [(sistem, "Windows")]
    for ad, yedek in (("ProgramFiles", "C:\\Program Files"), ("ProgramFiles(x86)", "C:\\Program Files (x86)"),
                      ("ProgramW6432", "C:\\Program Files")):
        liste.append((_ortam(ad, yedek), "Program Files"))
    liste.append((_ortam("ProgramData", os.environ.get("ALLUSERSPROFILE") or "C:\\ProgramData"), "ProgramData"))
    for yol in (ev / "AppData", _ortam("APPDATA", str(ev / "AppData" / "Roaming")),
                _ortam("LOCALAPPDATA", str(ev / "AppData" / "Local"))):
        liste.append((yol, "AppData"))
    liste += [(k, "Lotus") for k in _lotus_klasorleri()]
    cozulmus = []
    for yol, ad in liste:
        cozulmus.append((yol, ad))
        try:
            gercek = Path(os.path.realpath(yol))
            if _anahtar(gercek) != _anahtar(yol):
                cozulmus.append((gercek, ad))  # taşınmış/bağlantılı klasörün gerçek yeri de yasak
        except (OSError, ValueError):
            pass
    return cozulmus


# ---------------------------------------------------------------- yardımcılar


def _anahtar(yol) -> str:
    """Karşılaştırma biçimi: normalleştirilmiş, küçük harf, sonda ayraçsız."""
    return os.path.normcase(os.path.normpath(str(yol))).rstrip("\\/")


def _altinda(yol, kok) -> bool:
    y, k = _anahtar(yol), _anahtar(kok)
    return y == k or y.startswith(k + "\\")


def _surucu_koku_mu(yol: Path) -> bool:
    return _anahtar(yol) == _anahtar(Path(yol).anchor)


def _surucu_turu(kok: str) -> int:
    try:
        return int(ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(kok)))
    except (OSError, AttributeError):
        return 0


def oznitelik(yol) -> int | None:
    """Windows dosya öznitelikleri; yol yoksa None."""
    try:
        return os.stat(yol, follow_symlinks=False).st_file_attributes
    except (OSError, ValueError, AttributeError):
        return None


def baglanti_mi(yol) -> bool:
    """Junction ya da sembolik bağlantı mı? (OneDrive'ın bulut dosyaları da yeniden ayrıştırma noktasıdır; onlar
    bağlantı sayılmaz.)"""
    try:
        st = os.stat(yol, follow_symlinks=False)
    except (OSError, ValueError):
        return False
    if not (getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT):
        return False
    return getattr(st, "st_reparse_tag", 0) in (IO_REPARSE_TAG_MOUNT_POINT, IO_REPARSE_TAG_SYMLINK)


def gizli_mi(yol) -> bool:
    o = oznitelik(yol)
    return bool(o is not None and o & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM))


def kisalt(yol) -> str:
    """Log ve kart için: ev klasörü '~' olur."""
    metin = str(yol)
    ev = str(Path(os.environ.get("USERPROFILE") or Path.home()))
    if _altinda(metin, ev):
        return "~" + metin[len(ev.rstrip("\\/")):]
    return metin


# ---------------------------------------------------------------- hassas dosyalar (araclar.py'den taşındı)
HASSAS = (".env", ".pem", ".key", ".pfx", ".p12", ".kdbx", "id_rsa", "id_ed25519", "password", "parola",
          "şifre", "sifre", "credential", "secret", "token", "wallet", "cüzdan", "cookies", "login data")
_HASSAS_SADE = tuple(tr_sade(h) for h in HASSAS)


def _korunan_klasorler() -> list:
    """AppData'nın gerçek yerleri (taşınmış/yeniden adlandırılmış olsa da), sade yazımla ve sonda ayraçla."""
    klasorler = []
    for ad in ("APPDATA", "LOCALAPPDATA"):
        yol = os.environ.get(ad)
        if yol:
            klasorler.append(tr_sade(os.path.realpath(yol)).rstrip("\\/") + "\\")
    return klasorler


def hassas_mi(p) -> bool:
    """Yol hassas mı? Hem yazılan yola hem de bağlantılar (junction, sembolik bağlantı) çözülmüş GERÇEK yola bakılır.
    Karşılaştırma Türkçe küçük harf + aksansız yapılır ('ŞİFRE', 'SIFRE', 'Şifrelerim' hepsi yakalanır)."""
    try:
        gercek = os.path.realpath(p)
    except (OSError, ValueError):
        return True  # çözülemeyen yol: güvenli tarafta kal
    korunan = _korunan_klasorler()
    for yol in (str(p), gercek):
        ad = tr_sade(yol)
        if "appdata" in ad or any(h in ad for h in _HASSAS_SADE):
            return True
    gercek_ad = tr_sade(gercek).rstrip("\\/") + "\\"
    return any(gercek_ad.startswith(k) for k in korunan)


# ---------------------------------------------------------------- izinli kökler


def _yasak_nedeni(yol: Path) -> str | None:
    if _surucu_koku_mu(yol):
        return "Sürücü köküne (ör. C:\\) dokunmuyorum."
    if any(p.lower() == "appdata" for p in PureWindowsPath(yol).parts):
        return "AppData klasörüne dokunmuyorum (program verileri ve ayarlar)."
    for kok, ad in _yasak_kokler():
        if _altinda(yol, kok):
            if ad == "Lotus":
                return "Lotus'un kendi klasörüne (veri ve kurulum) dokunmuyorum."
            return f"{ad} klasörüne dokunmuyorum (sistem klasörü)."
    return None


def izinli_kokler() -> list:
    """Var olan izinli kökler (yazıldığı ve çözüldüğü hâliyle; tekrarsız). Kendisi yasak olan kök alınmaz."""
    adaylar = list(_bilinen_klasorler().values()) + _onedrive_kokleri() + ek_klasorler()
    sonuc, gorulen = [], set()
    for kok in adaylar:
        try:
            if not kok.is_absolute() or not kok.is_dir() or str(kok).startswith(("\\\\", "//")):
                continue
            gercek = Path(os.path.realpath(kok))
        except (OSError, ValueError):
            continue
        if _yasak_nedeni(kok) or _yasak_nedeni(gercek):
            continue
        for k in (kok, gercek):
            if _anahtar(k) not in gorulen:
                gorulen.add(_anahtar(k))
                sonuc.append(k)
    return sonuc


def _kok_bul(yol: Path, kokler: list) -> Path | None:
    """Yolu içeren en derin izinli kök."""
    uygun = [k for k in kokler if _altinda(yol, k)]
    return max(uygun, key=lambda k: len(_anahtar(k))) if uygun else None


# ---------------------------------------------------------------- tek kapı


def _ham(yol) -> str:
    """Baştaki boşluk/tırnak ve sondaki satır sonu atılır; sondaki boşluk ve nokta KALIR (hile denetimi görsün)."""
    metin = str(yol or "").lstrip().rstrip("\r\n")
    if len(metin) >= 2 and metin[0] == metin[-1] == '"':
        metin = metin[1:-1]
    return metin.lstrip('"')


def _bicim_nedeni(ham: str) -> str | None:
    if not ham:
        return "Yol boş."
    if ham.startswith(("\\\\", "//")):
        return AG_RED
    if re.match(r"^[A-Za-z]:(?![\\/])", ham):
        return "Tam yol gerekli (ör. C:\\Users\\…\\Belgeler\\dosya.txt)."
    p = PureWindowsPath(ham)
    if not p.is_absolute():
        return "Tam yol gerekli (ör. C:\\Users\\…\\Belgeler\\dosya.txt)."
    for parca in p.parts[1:]:
        if parca == "..":
            return "'..' ile üst klasöre çıkan yollara izin vermiyorum."
        if parca != parca.rstrip(" ."):
            return "Adı nokta ya da boşlukla biten yollara izin vermiyorum."
        if re.search(r"~\d", parca):
            return "Kısa adlı (8.3, ör. PROGRA~1) yollara izin vermiyorum; tam adı yaz."
        if ":" in parca:
            return "Bu yol biçimine (':' içeren ad) izin vermiyorum."
        if any(c in parca for c in '<>"|?*') or any(ord(c) < 32 for c in parca):
            return "Yolda geçersiz karakter var."
    return None


def yol_izinli_mi(yol, islem: str = "oku") -> tuple[bool, str]:
    """Bu yola bu işlem yapılabilir mi? (izinli, neden). islem: 'oku' | 'listele' | 'ara' | 'ac' (okuyanlar) ya da
    'degistir' (var olan öğeyi taşı/adlandır/sil) | 'yaz' (oluşacak hedef). Neden kullanıcıya söylenecek metindir."""
    if islem not in OKUMA | DEGISIM:
        raise ValueError(f"bilinmeyen işlem: {islem}")
    ham = _ham(yol)
    neden = _bicim_nedeni(ham)
    if neden:
        return False, neden
    yazilan = Path(os.path.normpath(ham))
    if _surucu_turu(yazilan.anchor) == DRIVE_REMOTE:
        return False, AG_RED
    try:
        gercek = Path(os.path.realpath(yazilan))
    except (OSError, ValueError):
        return False, "Bu yolu çözemedim."
    if str(gercek).startswith(("\\\\", "//")):
        return False, AG_RED  # ağa giden bağlantı ya da çözülemeyen aygıt yolu
    for aday in (yazilan, gercek):
        neden = _yasak_nedeni(aday)
        if neden:
            return False, neden
    kokler = izinli_kokler()
    kok_y, kok_g = _kok_bul(yazilan, kokler), _kok_bul(gercek, kokler)
    if kok_y is None and kok_g is None:
        return False, DISARIDA
    if kok_g is None:
        return False, "Bu yol bir bağlantıyla (junction/kısayol bağlantısı) izinli klasörlerin dışına çıkıyor."
    if kok_y is None:
        return False, DISARIDA
    if islem in DEGISIM and (_anahtar(gercek) == _anahtar(kok_g) or _anahtar(yazilan) == _anahtar(kok_y)):
        return False, "İzinli klasörün kendisi taşınamaz, silinemez ve yeniden adlandırılamaz."
    # gizli/sistem: kökün altındaki her basamak (var olanlar)
    for kok, hedef in ((kok_y, yazilan), (kok_g, gercek)):
        ara = hedef
        while _anahtar(ara) != _anahtar(kok) and _altinda(ara, kok):
            if gizli_mi(ara):
                return False, "Gizli ya da sistem dosyalarına dokunmuyorum."
            ara = ara.parent
    if hassas_mi(yazilan):
        return False, "Bu dosya hassas olabilir (şifre, anahtar, tarayıcı verisi); dokunmuyorum."
    return True, ""


# ---------------------------------------------------------------- ayarlardan eklenen klasörler


def eklenebilir_mi(yol) -> tuple[bool, str]:
    """⚙ › İzinli klasörler'e eklenecek klasör uygun mu? (sistem, AppData, Lotus, sürücü kökü, ağ, gizli: hayır)"""
    ham = _ham(yol)
    neden = _bicim_nedeni(ham)
    if neden:
        return False, neden
    p = Path(os.path.normpath(ham))
    if _surucu_turu(p.anchor) == DRIVE_REMOTE:
        return False, AG_RED
    if not p.is_dir():
        return False, "Böyle bir klasör yok."
    try:
        gercek = Path(os.path.realpath(p))
    except (OSError, ValueError):
        return False, "Bu yolu çözemedim."
    if str(gercek).startswith(("\\\\", "//")):
        return False, AG_RED
    for aday in (p, gercek):
        neden = _yasak_nedeni(aday)
        if neden:
            return False, neden
    if gizli_mi(p) or gizli_mi(gercek):
        return False, "Gizli ya da sistem klasörü eklenemez."
    if hassas_mi(p):
        return False, "Bu klasör hassas görünüyor (şifre, anahtar, tarayıcı verisi); eklenemez."
    return True, ""


def ek_klasor_ekle(yol) -> tuple[bool, str]:
    from .arayuz import hud_ayari_yaz
    ok, neden = eklenebilir_mi(yol)
    if not ok:
        return False, neden
    p = str(Path(os.path.normpath(_ham(yol))))
    mevcut = [str(k) for k in ek_klasorler()]
    if any(_anahtar(k) == _anahtar(p) for k in mevcut):
        return True, "Bu klasör zaten listede."
    hud_ayari_yaz("izinli_klasorler", mevcut + [p])
    return True, "Klasör eklendi."


def ek_klasor_cikar(yol) -> tuple[bool, str]:
    from .arayuz import hud_ayari_yaz
    mevcut = [str(k) for k in ek_klasorler()]
    kalan = [k for k in mevcut if _anahtar(k) != _anahtar(str(yol))]
    if len(kalan) == len(mevcut):
        return False, "Bu klasör listede yok."
    hud_ayari_yaz("izinli_klasorler", kalan)
    return True, "Klasör listeden çıkarıldı."


def liste() -> dict:
    """⚙ › Genel › İzinli klasörler için: {'sabit': [{ad, yol}], 'ek': [yol]} (yalnız var olanlar sabitte)."""
    sabit = [{"ad": ad, "yol": str(p)} for ad, p in _bilinen_klasorler().items() if p.is_dir()]
    sabit += [{"ad": "OneDrive", "yol": str(p)} for p in _onedrive_kokleri() if p.is_dir()]
    return {"sabit": sabit, "ek": [str(p) for p in ek_klasorler()]}
