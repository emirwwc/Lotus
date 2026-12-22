"""Güvenlik kapıları: Lotus hiçbir terminal/kabuk komutu çalıştırmaz ve çalıştırılabilir dosya açmaz.

Tek yer: yasak uzantılar, kabuk uygulamaları, yasak pencereler ve tuşlar burada tutulur; araçlar (bugün klasör
açma, uygulama açma, yazı yazma, tuş basma; ileride dosya işlemleri, adres ve VS Code açma) buradaki kontrolleri
kullanır. Kurallar:
- Komut istemi, PowerShell, Windows Terminal, PowerShell ISE gibi kabuk uygulamaları açılmaz (ad, benzer ad ya da
  hedefi bunlar olan Başlat menüsü kısayolu fark etmez).
- Konsol/terminal penceresine, Çalıştır kutusuna, Başlat menüsü aramasına, Dosya Gezgini'ne (adres çubuğu komut
  çalıştırır) ve Görev Yöneticisi'ne (Yeni görev çalıştır) yazı yazılmaz, tuş basılmaz.
- Win+R, Win+X ve Windows tuşlu bir kısayoldan sonra başka tuş basılmaz (Başlat'a yazıp Enter'la program açılmasın).
- Çalıştırılabilir ya da betik dosyası (CALISTIRILABILIR) hiçbir araçla açılmaz; dosya adı bu uzantılara çevrilemez.

Nereye dokunulabileceği (izinli kökler, yasak klasörler, bağlantı ve ad hileleri) ayrı ve tek yerde:
lotus/yollar.py yol_izinli_mi(yol, islem).
"""
import ctypes
import difflib
import os
import re
from pathlib import Path

# Açılması/çalıştırılması yasak uzantılar (tek liste: yeniden adlandırma gibi sonraki araçlar da bunu kullanır)
CALISTIRILABILIR = frozenset({
    ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".msi", ".exe", ".com",
    ".scr", ".lnk", ".reg", ".cpl",
})

KABUK_RED = "Bunu güvenlik nedeniyle açmıyorum: Lotus komut istemi, PowerShell ya da terminal açmaz."
DOSYA_RED = ("Bunu güvenlik nedeniyle açmıyorum: Lotus program ya da betik dosyası ({uzanti}) açmaz ve "
             "çalıştırmaz.")
PENCERE_RED = "Güvenlik nedeniyle {ne} yazı yazmıyorum ve tuş basmıyorum."
TUS_RED = "Güvenlik nedeniyle bu kısayola basmıyorum ({neden})."

# Kabuk/terminal işlem adları (küçük harf, .exe'li)
KABUK_ISLEMLERI = frozenset({
    "cmd.exe", "powershell.exe", "pwsh.exe", "powershell_ise.exe", "wt.exe", "windowsterminal.exe",
    "openconsole.exe", "conhost.exe", "wsl.exe", "wslhost.exe", "bash.exe", "mintty.exe",
})
# Kullanıcının söyleyebileceği adlar (tr_kucuk + sade hali karşılaştırılır)
KABUK_ADLARI = ("komut istemi", "komut satiri", "cmd", "powershell", "power shell", "pwsh", "windows terminal",
                "terminal", "wt", "powershell ise", "windows powershell", "konsol", "wsl", "bash")
_KABUK_PARCA = re.compile(r"\b(cmd|powershell|pwsh|komut istemi|komut satiri|terminal|wsl|bash)\b")

# Yazı/tuş gönderilmeyecek pencereler
KONSOL_SINIFLARI = frozenset({"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "PseudoConsoleWindow",
                              "mintty", "VirtualConsoleClass"})
# İçinde terminal olan düzenleyiciler (VS Code ve türevleri): terminal ayrı pencere olmadığı için ayırt edilemez;
# okunan bir dış içerikten sonra (kirli tur) bunlara yazılmaz, temizken mevcut onayla devam edilir.
EDITOR_ISLEMLERI = frozenset({"code.exe", "code - insiders.exe", "codium.exe", "cursor.exe", "windsurf.exe"})
# Discord (1.4.0 adım 13): penceresine yazı/tuş gönderilmez (mesaj gönderme yok), başlığı okunmaz (mesaj okuma yok).
DISCORD_ISLEMLERI = frozenset({"discord.exe", "discordptb.exe", "discordcanary.exe", "discorddevelopment.exe"})
DISCORD_BASLIGI = "Discord"
_BASLAT_ISLEMLERI = frozenset({"searchhost.exe", "searchapp.exe", "startmenuexperiencehost.exe",
                               "searchui.exe", "shellexperiencehost.exe"})


def _sade(metin: str) -> str:
    from .yardimci import tr_sade
    return " ".join(tr_sade(metin).replace(".exe", " ").split())


# ---------------------------------------------------------------- çalıştırılabilir dosya


def uzanti(ad) -> str:
    """Windows'un göreceği uzantı: sondaki nokta/boşluk atılır ('a.bat.' -> '.bat'), küçük harf."""
    isim = Path(str(ad).strip().strip('"')).name.rstrip(" .")
    return Path(isim).suffix.lower()


def calistirilabilir_mi(ad) -> bool:
    """Dosya adı/yolu çalıştırılabilir ya da betik uzantılı mı (CALISTIRILABILIR)?"""
    return uzanti(ad) in CALISTIRILABILIR


def acma_engeli(hedef) -> str | None:
    """Bir yol açılmadan önce: engel varsa kullanıcıya söylenecek neden, yoksa None."""
    if calistirilabilir_mi(hedef):
        return DOSYA_RED.format(uzanti=uzanti(hedef))
    return None


def ac(hedef) -> str | None:
    """Klasörü/dosyayı varsayılan programla açar (os.startfile). Çalıştırılabilir dosyayı açmaz: engel nedeni döner."""
    engel = acma_engeli(hedef)
    if engel:
        return engel
    os.startfile(hedef)
    return None


def guvenli_adres_mi(adres: str) -> bool:
    """Tarayıcıda açılacak adres yalnız http(s) olabilir (file:, javascript:, ms-* ya da yerel yol değil)."""
    return str(adres).strip().lower().startswith(("https://", "http://"))


# ---------------------------------------------------------------- kabuk uygulamaları


def kabuk_adi_mi(ad: str) -> bool:
    """Söylenen uygulama adı bir kabuk/terminal mi ('cmd', 'komut istemi', 'powershell 7', 'termnal'...)?"""
    s = _sade(Path(str(ad).strip().strip('"')).name if ("\\" in str(ad) or "/" in str(ad)) else str(ad))
    if not s:
        return False
    if s in KABUK_ADLARI or _KABUK_PARCA.search(s) or f"{s}.exe" in KABUK_ISLEMLERI:
        return True
    return bool(difflib.get_close_matches(s, KABUK_ADLARI, n=1, cutoff=0.8))


# Betik çalıştırıcıları: kısayolun hedefi bunlarsa (ör. wscript.exe x.vbs) kısayol açılmaz
BETIK_ISLEMLERI = frozenset({"wscript.exe", "cscript.exe", "mshta.exe"})
# (.com bu aramada yok: kısayol açıklamasındaki "spotify.com" gibi alan adlarıyla karışır; doğrudan açmada yasak)
_BETIK_HEDEF = re.compile(r"\.(" + "|".join(u[1:] for u in sorted(CALISTIRILABILIR - {".exe", ".lnk", ".com"}))
                          + r")(?![a-z0-9])")


def kisayol_kabuga_mi(lnk: Path) -> bool:
    """Başlat menüsü kısayolu (.lnk) bir kabuğa, betik çalıştırıcısına ya da betik dosyasına (.bat, .ps1, .vbs...)
    mı gidiyor? Ad ve kısayolun içindeki hedef yolu bakılır (hedef .lnk'de ANSI ve UTF-16 olarak durur)."""
    if kabuk_adi_mi(lnk.stem):
        return True
    try:
        veri = lnk.read_bytes()[:65536].lower()
    except OSError:
        return False
    for islem in KABUK_ISLEMLERI | BETIK_ISLEMLERI:
        if islem.encode() in veri or islem.encode("utf-16-le") in veri:
            return True
    metin = veri.decode("latin-1") + " " + veri.decode("utf-16-le", errors="ignore")
    return bool(_BETIK_HEDEF.search(metin))


# ---------------------------------------------------------------- yasak pencereler ve tuşlar


def _pencere_bilgisi(h) -> tuple[str, str]:
    """(sınıf adı, işlem adı küçük harf). Okunamayan alan boş döner."""
    sinif, islem = "", ""
    try:
        u = ctypes.windll.user32
        tampon = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(h, tampon, 256)
        sinif = tampon.value
        pid = ctypes.c_ulong(0)
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        import psutil
        islem = psutil.Process(pid.value).name().lower()
    except Exception:  # noqa: BLE001  pencere kapanmış olabilir
        pass
    return sinif, islem


def pencere_basligi(h, bilgi=None) -> str:
    """Pencere başlığı. Lotus'ta başlık okuyan her yer bunu kullanır: Discord pencerelerinin başlığı HİÇ okunmaz
    (kanal/sunucu adı, mesaj önizlemesi olabilir), yerine 'Discord' döner. bilgi: testler için (sınıf, işlem)."""
    if not h:
        return ""
    if (bilgi or _pencere_bilgisi)(h)[1] in DISCORD_ISLEMLERI:
        return DISCORD_BASLIGI
    u = ctypes.windll.user32
    n = u.GetWindowTextLengthW(h)
    if n <= 0:
        return ""
    tampon = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(h, tampon, n + 1)
    return tampon.value


def yasak_pencere(h, bilgi=None, kirli: bool = False) -> str | None:
    """Bu pencereye yazı/tuş gönderilmemeli mi? Nedeni ('konsol ya da terminal penceresine') ya da None.
    kirli: bu turda dış içerik okundu mu (dis_icerik.kirli()). bilgi: testler için (sınıf, işlem) veren işlev."""
    if not h:
        return None
    sinif, islem = (bilgi or _pencere_bilgisi)(h)
    if kirli and islem in EDITOR_ISLEMLERI:
        return "okunan bir içerikten sonra VS Code'a (içindeki terminal komut çalıştırabilir)"
    if sinif in KONSOL_SINIFLARI or islem in KABUK_ISLEMLERI or islem in ("powershell_ise.exe",):
        return "konsol ya da terminal penceresine"
    if islem == "explorer.exe" and sinif == "#32770":
        return "Çalıştır kutusuna"
    if islem in _BASLAT_ISLEMLERI:
        return "Başlat menüsüne ya da Windows aramasına"
    if islem == "explorer.exe" and sinif in ("CabinetWClass", "ExploreWClass", "Progman", "WorkerW"):
        return "Dosya Gezgini'ne (adres çubuğu komut çalıştırabilir)"
    if islem == "taskmgr.exe":
        return "Görev Yöneticisi'ne"
    if islem in DISCORD_ISLEMLERI:
        return "Discord'a (Lotus Discord'da yazı yazmaz, mesaj göndermez)"
    return None


def _kodlar(ad: str) -> set:
    import keyboard
    return set(keyboard.key_to_scan_codes(ad))


def yasak_tus(kombinasyon: str) -> str | None:
    """tus_bas için: Win+R, Win+X yasak; Windows tuşlu (ya da Ctrl+Esc) bir adımdan sonra başka adım yasak.
    Nedeni ya da None. Geçersiz kombinasyon burada değil, tus_bas'ta yakalanır."""
    import keyboard
    try:
        adimlar = keyboard.parse_hotkey(kombinasyon)
    except ValueError:
        return None
    win, r, x, esc, ctrl = _kodlar("windows"), _kodlar("r"), _kodlar("x"), _kodlar("esc"), _kodlar("ctrl")
    for i, adim in enumerate(adimlar):
        tuslar = [set(t) for t in adim]
        winli = any(t & win for t in tuslar)
        baslat = winli or (any(t & ctrl for t in tuslar) and any(t & esc for t in tuslar))
        if winli and any(t & r for t in tuslar):
            return "Win+R Çalıştır kutusunu açar"
        if winli and any(t & x for t in tuslar):
            return "Win+X yönetici menüsünü açar"
        if baslat and i < len(adimlar) - 1:
            return "Windows tuşlu bir kısayoldan sonra başka tuş basmıyorum"
    return None
