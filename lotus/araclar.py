"""Araçlar: Gemini'nin çağırabildiği fonksiyonlar.

Gemini fonksiyonun adını, parametre tiplerini ve docstring'ini okuyarak ne zaman çağıracağına karar verir.
Not: parametrelerde varsayılan değer kullanma; Gemini SDK'sı desteklemiyor.
"""
import ctypes
import difflib
import os
import subprocess
import threading
import time
import urllib.parse
import webbrowser
from datetime import date, datetime
from pathlib import Path

import httpx
import psutil

from . import config, durum
from .onay import RED_MESAJI, Hata, onayli, secenekli_iste
from .yardimci import tr_sade

GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
         "Eylül", "Ekim", "Kasım", "Aralık"]

HAVA_KODLARI = {
    0: "açık", 1: "çoğunlukla açık", 2: "parçalı bulutlu", 3: "kapalı", 45: "sisli", 48: "kırağılı sis",
    51: "hafif çisenti", 53: "çisenti", 55: "yoğun çisenti", 61: "hafif yağmurlu", 63: "yağmurlu",
    65: "şiddetli yağmurlu", 66: "dondurucu yağmur", 67: "şiddetli dondurucu yağmur",
    71: "hafif karlı", 73: "karlı", 75: "yoğun karlı", 77: "kar taneli", 80: "hafif sağanak",
    81: "sağanak", 82: "şiddetli sağanak", 85: "kar sağanağı", 86: "yoğun kar sağanağı",
    95: "gök gürültülü fırtına", 96: "dolulu fırtına", 99: "şiddetli dolulu fırtına",
}

# Söylenen ad -> çalıştırılacak komut (os.startfile ile)
UYGULAMALAR = {
    "not defteri": "notepad", "notepad": "notepad", "hesap makinesi": "calc",
    "paint": "mspaint", "dosya gezgini": "explorer", "gezgin": "explorer",
    "görev yöneticisi": "taskmgr", "ayarlar": "ms-settings:", "chrome": "chrome", "edge": "msedge", "spotify": "spotify:",
    "vs code": "code", "visual studio code": "code",
}

# Söylenen ad -> işlem (exe) adı
ISLEMLER = {
    "not defteri": "notepad.exe", "hesap makinesi": "CalculatorApp.exe", "chrome": "chrome.exe",
    "edge": "msedge.exe", "spotify": "Spotify.exe", "discord": "Discord.exe", "steam": "steam.exe",
    "vs code": "Code.exe", "visual studio code": "Code.exe", "paint": "mspaint.exe",
}
KAPATILAMAZ = {"explorer.exe", "svchost.exe", "csrss.exe", "winlogon.exe", "lsass.exe",
               "python.exe", "pythonw.exe", "system", "dwm.exe", "msedgewebview2.exe"}

EV = Path.home()
KLASORLER = {
    ("indirilenler", "indirmeler", "downloads"): [EV / "Downloads"],
    ("masaüstü", "masa üstü", "desktop"): [EV / "OneDrive" / "Masaüstü", EV / "OneDrive" / "Desktop", EV / "Desktop"],
    ("belgeler", "belgelerim", "documents"): [EV / "OneDrive" / "Belgeler", EV / "OneDrive" / "Documents", EV / "Documents"],
    ("resimler", "fotoğraflar", "pictures"): [EV / "OneDrive" / "Resimler", EV / "OneDrive" / "Pictures", EV / "Pictures"],
    ("müzik", "müzikler"): [EV / "Music"],
    ("videolar", "videos"): [EV / "Videos"],
    ("projeler",): [Path("D:/Projeler")],
}

# ---- Bilgisayarı tanıma / dosya okuma (salt okunur)
ATLANACAK_KLASORLER = {"appdata", "node_modules", ".venv", "venv", "__pycache__", ".git", "$recycle.bin",
                       "system volume information", "windows", "program files", "program files (x86)",
                       "programdata", ".cache", ".claude"}
from .yollar import HASSAS  # noqa: E402  (hassas dosya kuralı ortak yol kurallarında: lotus/yollar.py)
METIN_UZANTILARI = {".txt", ".md", ".py", ".js", ".ts", ".json", ".csv", ".log", ".html", ".css", ".ini",
                    ".yaml", ".yml", ".xml", ".bat", ".ps1", ".cs", ".java", ".cpp", ".c", ".h", ".srt", ".toml"}


def _arama_kokleri() -> list:
    """Arama ve tarama kökleri: ortak yol kurallarındaki izinli kökler (iç içe olanların yalnız dıştaki)."""
    from .yollar import _altinda, _anahtar, izinli_kokler
    kokler = [k for k in izinli_kokler() if k.exists()]
    return [k for k in kokler if not any(_anahtar(d) != _anahtar(k) and _altinda(k, d) for d in kokler)]


def _atlanir(p: Path) -> bool:
    return any(parca.lower() in ATLANACAK_KLASORLER for parca in p.parts)


def _hassas_mi(p: Path) -> bool:
    """Yol hassas mı? (lotus/yollar.py hassas_mi; eski ad testler ve bakım için kalır)"""
    from .yollar import hassas_mi
    return hassas_mi(p)


def _izin(yol, islem: str) -> str | None:
    """Ortak yol kuralı (lotus/yollar.py): engel varsa kullanıcıya söylenecek neden."""
    from .yollar import yol_izinli_mi
    izinli, neden = yol_izinli_mi(yol, islem)
    return None if izinli else neden


def konum_bul(sehir: str) -> dict | None:
    """Şehrin konumu (Open-Meteo geocoding): {'name', 'latitude', 'longitude', ...} ya da bulunamazsa None.
    Ağ hatasında httpx.HTTPError fırlatır. Hava durumu ve deprem uzaklığı bunu kullanır."""
    konum = httpx.get("https://geocoding-api.open-meteo.com/v1/search",
                      params={"name": sehir, "count": 1, "language": "tr"}, timeout=10).json()
    return (konum.get("results") or [None])[0]


def _gez(kok: Path, derinlik: int, sinir: int):
    """kok altındaki dosyaları en fazla `derinlik` seviye, en fazla `sinir` adet gezer."""
    say = 0
    yigin = [(kok, 0)]
    while yigin and say < sinir:
        d, seviye = yigin.pop()
        try:
            for p in d.iterdir():
                if p.name.startswith((".", "$")) or _atlanir(p):
                    continue
                if _gizli_ya_da_baglanti(p):  # gizli/sistem öğe ya da kökün dışına çıkabilecek bağlantı
                    continue
                if p.is_dir():
                    if seviye < derinlik:
                        yigin.append((p, seviye + 1))
                else:
                    say += 1
                    yield p
                    if say >= sinir:
                        return
        except (PermissionError, OSError):
            continue


def _surucu_ozetleri() -> list:
    """Sürücüler: yalnız ad, boyut ve doluluk ('C:\\ 120/476 GB dolu'); kökün içeriğine bakılmaz."""
    ozet = []
    for d in psutil.disk_partitions():
        try:
            k = psutil.disk_usage(d.mountpoint)
        except OSError:
            continue
        ozet.append(f"{d.mountpoint} {round(k.used / 2**30)}/{round(k.total / 2**30)} GB dolu")
    return ozet


def _ek_kokler() -> list:
    from .yollar import ek_klasorler
    return [k for k in ek_klasorler() if k.is_dir() and _izin(k, "listele") is None]


def _son_klasoru() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Recent"


def lnk_hedefi(lnk: Path) -> str | None:
    """Kısayolun (.lnk, Shell Link biçimi) yerel hedef yolu; ağ hedefinde ya da okunamazsa None."""
    try:
        v = lnk.read_bytes()[:65536]
        if len(v) < 0x4C or int.from_bytes(v[0:4], "little") != 0x4C:
            return None
        bayrak = int.from_bytes(v[0x14:0x18], "little")
        i = 0x4C
        if bayrak & 0x1:  # HasLinkTargetIDList
            i += 2 + int.from_bytes(v[i:i + 2], "little")
        if not bayrak & 0x2:  # HasLinkInfo yok: yerel yol bilinmiyor
            return None
        bilgi = v[i:i + int.from_bytes(v[i:i + 4], "little")]
        baslik, bilgi_bayrak = int.from_bytes(bilgi[4:8], "little"), int.from_bytes(bilgi[8:12], "little")
        if not bilgi_bayrak & 0x1:  # VolumeIDAndLocalBasePath yok (ağ yolu)
            return None

        def oku(bas, genis):
            if genis:
                son = bas
                while son + 1 < len(bilgi) and bilgi[son:son + 2] != b"\0\0":
                    son += 2
                return bilgi[bas:son].decode("utf-16-le")
            return bilgi[bas:bilgi.index(b"\0", bas)].decode("mbcs", errors="replace")
        if baslik >= 0x24:
            taban = oku(int.from_bytes(bilgi[0x1C:0x20], "little"), True)
            ek = oku(int.from_bytes(bilgi[0x20:0x24], "little"), True)
        else:
            taban = oku(int.from_bytes(bilgi[0x10:0x14], "little"), False)
            ek = oku(int.from_bytes(bilgi[0x18:0x1C], "little"), False)
        return (taban + ek) or None
    except (OSError, ValueError, IndexError):
        return None


def _son_acilanlar(adet: int) -> list:
    """Son açılan dosya/klasörlerin adları: yalnız hedefi ortak yol kuralından geçen ve hassas olmayanlar."""
    klasor = _son_klasoru()
    try:
        kisayollar = sorted(klasor.glob("*.lnk"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []
    adlar = []
    for k in kisayollar[:300]:
        hedef = lnk_hedefi(k)
        if hedef and not _hassas_mi(Path(hedef)) and _izin(hedef, "oku") is None:
            adlar.append(Path(hedef).name)
            if len(adlar) >= adet:
                break
    return adlar


def _gizli_ya_da_baglanti(p: Path) -> bool:
    from .yollar import baglanti_mi, gizli_mi
    return gizli_mi(p) or baglanti_mi(p)


def _ust_duzey(klasor: Path, adet: int = 25) -> str:
    try:
        ogeler = sorted(klasor.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return "(okunamadı)"
    adlar = [p.name + ("/" if p.is_dir() else "") for p in ogeler
             if not p.name.startswith((".", "$", "desktop.ini")) and not _gizli_ya_da_baglanti(p)]
    return ", ".join(adlar[:adet]) + (f" … (+{len(adlar) - adet})" if len(adlar) > adet else "")


VK_SES_AZALT, VK_SES_ARTIR, VK_SESSIZ = 0xAE, 0xAF, 0xAD
VK_MEDYA = {"oynat_duraklat": 0xB3, "sonraki": 0xB0, "onceki": 0xB1, "durdur": 0xB2}


def _tus_bas(vk: int, kez: int = 1) -> None:
    for _ in range(kez):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)  # KEYEVENTF_KEYUP


def _ilk_var_olan(yollar):
    return next((y for y in yollar if y.exists()), None)


def _kisayollar() -> dict:
    dizinler = [
        Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
        Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
    ]
    sonuc = {}
    for d in dizinler:
        if d.exists():
            for p in d.rglob("*.lnk"):
                ad = p.stem.lower()
                if "uninstall" not in ad and "kaldır" not in ad:
                    sonuc[ad] = p
    return sonuc


def araclari_olustur(hafiza, onay=None, ek=None) -> list:
    """Temel araçlar + ek (yetenek modüllerinden gelen araçlar). Hepsi onay kapısından geçirilir.
    onay: Onay nesnesi; verilirse config.ONAY_GEREKEN / ONAY_ONCE'deki araçlar için kullanıcıya sorulur."""

    def saat_ve_tarih() -> str:
        """Şu anki saati, tarihi ve haftanın gününü döndürür."""
        s = datetime.now()
        return f"{s.day} {AYLAR[s.month - 1]} {s.year}, {GUNLER[s.weekday()]}, saat {s:%H:%M}"

    def hava_durumu(sehir: str) -> str:
        """Bir şehrin şu anki hava durumunu ve bugün/yarın tahminini döndürür.
        Kullanıcı şehir söylemediyse sehir parametresine boş metin ver."""
        sehir = sehir.strip() or config.VARSAYILAN_SEHIR
        try:
            yer = konum_bul(sehir)
            if not yer:
                return f"'{sehir}' adlı bir yer bulunamadı."
            v = httpx.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": yer["latitude"], "longitude": yer["longitude"], "timezone": "auto",
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
                "forecast_days": 2}, timeout=10).json()
        except httpx.HTTPError as e:
            return f"Hava durumu servisine ulaşılamadı: {e}"
        c, g = v["current"], v["daily"]
        from . import kartlar
        kartlar.goster(
            "hava", sehir=yer["name"], sicaklik=round(c["temperature_2m"]),
            hissedilen=round(c["apparent_temperature"]), kod=c["weather_code"],
            durum=HAVA_KODLARI.get(c["weather_code"], ""), nem=c["relative_humidity_2m"],
            ruzgar=round(c["wind_speed_10m"]),
            gunler=[{"ad": ad, "kod": g["weather_code"][i], "durum": HAVA_KODLARI.get(g["weather_code"][i], ""),
                     "en_yuksek": round(g["temperature_2m_max"][i]), "en_dusuk": round(g["temperature_2m_min"][i]),
                     "yagis": g["precipitation_probability_max"][i]} for i, ad in enumerate(("Bugün", "Yarın"))])
        gun = lambda i: (f"{HAVA_KODLARI.get(g['weather_code'][i], 'bilinmiyor')}, en yüksek "
                         f"{round(g['temperature_2m_max'][i])}, en düşük {round(g['temperature_2m_min'][i])} derece, "
                         f"yağış ihtimali yüzde {g['precipitation_probability_max'][i]}")
        return (f"{yer['name']}: şu an {round(c['temperature_2m'])} derece (hissedilen {round(c['apparent_temperature'])}), "
                f"{HAVA_KODLARI.get(c['weather_code'], 'bilinmiyor')}, nem yüzde {c['relative_humidity_2m']}, "
                f"rüzgar saatte {round(c['wind_speed_10m'])} km. Bugün: {gun(0)}. Yarın: {gun(1)}.")

    def uygulama_ac(ad: str) -> str:
        """Bilgisayarda bir uygulamayı açar (ör. 'chrome', 'not defteri', 'spotify', 'discord').
        Komut istemi, PowerShell ve terminal güvenlik nedeniyle açılmaz."""
        from . import kapilar
        anahtar = ad.lower().strip()
        if kapilar.kabuk_adi_mi(anahtar):
            return Hata(kapilar.KABUK_RED)
        try:
            if anahtar in UYGULAMALAR:
                os.startfile(UYGULAMALAR[anahtar])
                return f"{ad} açıldı."
            kisayollar = {k: p for k, p in _kisayollar().items() if not kapilar.kisayol_kabuga_mi(p)}
            aday = next((k for k in kisayollar if anahtar in k), None)
            if not aday:
                yakin = difflib.get_close_matches(anahtar, kisayollar.keys(), n=1, cutoff=0.6)
                aday = yakin[0] if yakin else None
            if aday:
                os.startfile(kisayollar[aday])
                return f"{kisayollar[aday].stem} açıldı."
        except OSError as e:
            return f"{ad} açılamadı: {e}"
        return f"'{ad}' adlı bir uygulama bulamadım."

    def uygulama_kapat(ad: str) -> str:
        """Açık bir uygulamayı normal şekilde kapatır (kaydedilmemiş iş varsa uygulama sorar)."""
        anahtar = ad.lower().strip()
        exe = ISLEMLER.get(anahtar)
        if not exe:
            arama = anahtar.replace(" ", "")
            for p in psutil.process_iter(["name"]):
                isim = (p.info["name"] or "")
                if arama in isim.lower():
                    exe = isim
                    break
        if not exe:
            return f"'{ad}' adında açık bir uygulama bulamadım."
        if exe.lower() in KAPATILAMAZ:
            return f"{exe} bir sistem işlemi, güvenlik için kapatmıyorum."
        sonuc = subprocess.run(["taskkill", "/IM", exe], capture_output=True, text=True,
                               encoding="cp857", errors="replace",
                               creationflags=subprocess.CREATE_NO_WINDOW)
        if sonuc.returncode == 0:
            return f"{ad} kapatıldı."
        return f"{ad} kapatılamadı. Uygulama açık olmayabilir ya da kapanmayı reddetti."

    def klasor_ac(ad_veya_yol: str) -> str:
        """Bir klasörü dosya gezgininde açar. 'indirilenler', 'masaüstü', 'belgeler', 'resimler',
        'müzik', 'videolar', 'projeler' gibi bilinen adlar ya da tam bir yol (ör. D:\\Projeler) olabilir."""
        from . import kapilar
        metin = ad_veya_yol.lower().strip()
        yol = Path(ad_veya_yol.strip())
        if kapilar.calistirilabilir_mi(yol):  # klasör adı gibi görünse de program/betik/kısayol açılmaz
            return Hata(kapilar.acma_engeli(yol))
        if yol.is_absolute() or yol.drive:  # tam yol verildi: bilinen adlara bakılmaz ('D:\\Projeler\\Lotus')
            if yol.is_dir():
                engel = _izin(yol, "ac")
                if engel:
                    return Hata(engel)
                kapilar.ac(yol)
                return f"{yol} açıldı."
            return f"'{ad_veya_yol}' klasörünü bulamadım."
        for adlar, yollar in KLASORLER.items():
            if any(a in metin for a in adlar):
                yol = _ilk_var_olan(yollar)
                if yol:
                    engel = _izin(yol, "ac")
                    if engel:
                        return Hata(engel)
                    kapilar.ac(yol)
                    return f"{yol} açıldı."
        return f"'{ad_veya_yol}' klasörünü bulamadım."

    def ses_seviyesi_ayarla(yuzde: int) -> str:
        """Bilgisayarın ses seviyesini 0-100 arasında bir yüzdeye ayarlar."""
        yuzde = max(0, min(100, int(yuzde)))
        _tus_bas(VK_SES_AZALT, 50)  # önce sıfıra indir (her basış %2)
        _tus_bas(VK_SES_ARTIR, round(yuzde / 2))
        return f"Ses yüzde {yuzde} yapıldı."

    def sessize_al() -> str:
        """Bilgisayarın sesini kapatır (sessize alır). SADECE 'sessize al / sesi kapat' için; sesi açmak ya da
        yükseltmek için sesi_yukselt kullan."""
        _tus_bas(VK_SESSIZ)
        return "Ses kapatıldı (sessiz)."

    def sesi_yukselt(adim: int) -> str:
        """Sesi açar / yükseltir; ses sessizdeyse sessizi de kaldırır (Windows ses açma tuşu). adim: kaç basış
        (her biri yüzde 2): 'sesi aç' için 1, 'sesi yükselt / artır' için 5."""
        _tus_bas(VK_SES_ARTIR, max(1, min(50, int(adim))))
        return "Ses açıldı." if int(adim) <= 1 else "Ses yükseltildi."

    def medya_kontrol(komut: str) -> str:
        """Çalan müziği/videoyu kontrol eder. komut: 'oynat_duraklat', 'sonraki', 'onceki' veya 'durdur'."""
        vk = VK_MEDYA.get(komut.strip().lower())
        if vk is None:
            return "Geçersiz komut. oynat_duraklat, sonraki, onceki veya durdur olmalı."
        _tus_bas(vk)
        return f"Medya komutu uygulandı: {komut}."

    def web_ara(sorgu: str) -> str:
        """Tarayıcıda Google arama SAYFASINI açar. Sadece kullanıcı açıkça 'tarayıcıda aç/göster' derse kullan;
        bir sorunun cevabını öğrenmek için internette_ara kullan."""
        webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote_plus(sorgu))
        return f"Tarayıcıda '{sorgu}' arandı."

    def youtube_ac(sorgu: str) -> str:
        """SADECE kullanıcı açıkça 'YouTube'da arama sonuçlarını göster/listele' derse: arama SAYFASINI açar,
        video OYNATMAZ. Video izlemek/oynatmak için video_oynat, şarkı için sarki_cal kullan."""
        webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(sorgu))
        return f"YouTube'da '{sorgu}' açıldı."

    def ekran_goruntusu_al() -> str:
        """Tüm ekranın görüntüsünü alıp Resimler\\Lotus klasörüne kaydeder."""
        from PIL import ImageGrab
        resimler = _ilk_var_olan(KLASORLER[("resimler", "fotoğraflar", "pictures")]) or EV
        hedef = resimler / "Lotus"
        hedef.mkdir(exist_ok=True)
        dosya = hedef / f"ekran_{datetime.now():%Y%m%d_%H%M%S}.png"
        ImageGrab.grab(all_screens=True).save(dosya)
        return f"Ekran görüntüsü kaydedildi: {dosya}"

    def bilgisayari_tani() -> str:
        """Kullanıcıyı tanımak için bilgisayarını tarar ve özet çıkarır: donanım, kurulu programlar, oyunlar,
        projeler, masaüstü, son açılan dosyalar, klasörlerdeki dosya türleri. Kullanıcı 'bilgisayarımı incele',
        'beni tanı', 'hakkımda ne düşünüyorsun' gibi şeyler dediğinde kullan; sonra yorumunu samimiyetle söyle."""
        import platform
        from collections import Counter
        b = []
        b.append(f"Kullanıcı adı: {os.environ.get('USERNAME')}, bilgisayar: {platform.node()}, "
                 f"{platform.system()} {platform.release()}, RAM {round(psutil.virtual_memory().total / 2**30)} GB, "
                 f"{psutil.cpu_count()} çekirdek")
        b.append("Diskler: " + "; ".join(_surucu_ozetleri()))  # yalnız ad, boyut, doluluk; kök içeriği yok
        programlar = sorted({p.stem for p in _kisayollar().values()})
        b.append(f"Kurulu programlar ({len(programlar)}): " + ", ".join(programlar[:120]))
        oyunlar = []
        for yol in [Path("C:/Program Files (x86)/Steam/steamapps/common"), Path("D:/SteamLibrary/steamapps/common"),
                    Path("D:/Steam/steamapps/common"), Path("C:/Program Files/Epic Games"), Path("D:/Epic Games"),
                    Path("C:/XboxGames"), Path("D:/XboxGames"), Path("D:/Games"), Path("D:/Oyunlar")]:
            if yol.is_dir():
                oyunlar += [p.name for p in yol.iterdir() if p.is_dir()]
        if oyunlar:
            b.append("Oyunlar: " + ", ".join(sorted(set(oyunlar))[:60]))
        for ad, adaylar in [("Masaüstü", KLASORLER[("masaüstü", "masa üstü", "desktop")]),
                            ("Belgeler", KLASORLER[("belgeler", "belgelerim", "documents")]),
                            ("İndirilenler", KLASORLER[("indirilenler", "indirmeler", "downloads")]),
                            ("Resimler", KLASORLER[("resimler", "fotoğraflar", "pictures")]),
                            ("Videolar", KLASORLER[("videolar", "videos")])]:
            yol = _ilk_var_olan(adaylar)
            if yol and _izin(yol, "listele") is None:
                b.append(f"{ad} (en yeniler): " + _ust_duzey(yol, 20))
        for kok in _ek_kokler():  # ⚙ › İzinli klasörler'den eklenenler (ör. D:\\Projeler)
            b.append(f"{kok} (en yeniler): " + _ust_duzey(kok, 20))
        son = _son_acilanlar(30)
        if son:
            b.append("Son açılan dosya/klasörler: " + ", ".join(son))
        turler = Counter()
        for kok in _arama_kokleri():
            for p in _gez(kok, 3, 4000):
                turler[p.suffix.lower() or "(uzantısız)"] += 1
        b.append("Dosya türleri (izinli klasörler): " + ", ".join(f"{u} {n}" for u, n in turler.most_common(25)))
        return "\n".join(b)

    def dosya_ara(ad_parcasi: str) -> str:
        """Kullanıcının izinli klasörlerinde (Masaüstü, Belgeler, İndirilenler, Resimler, Müzik, Videolar, OneDrive ve
        ayarlardan eklenenler) adı verilen metni içeren dosyaları arar (en fazla 30 sonuç)."""
        aranan = ad_parcasi.lower().strip()
        sonuclar = []
        for kok in _arama_kokleri():
            for p in _gez(kok, 6, 20000):
                if aranan in p.name.lower() and _izin(p, "ara") is None:
                    sonuclar.append(str(p))
                    if len(sonuclar) >= 30:
                        return "\n".join(sonuclar)
        return "\n".join(sonuclar) or "Eşleşen dosya bulunamadı."

    def klasor_listele(yol: str) -> str:
        """Bir klasörün içindekileri listeler (en yeniden eskiye, en fazla 60 öğe)."""
        p = Path(yol.strip())
        if not p.is_dir():
            return Hata("Böyle bir klasör yok.")
        if _hassas_mi(p):
            return Hata("Bu klasör gizlilik nedeniyle kapalı.")
        engel = _izin(p, "listele")
        if engel:
            return Hata(engel)
        return _ust_duzey(p, 60)

    def dosya_oku(yol: str) -> str:
        """Bir metin dosyasının içeriğini okur (ilk 6000 karakter). Şifre/anahtar gibi hassas dosyalar okunmaz."""
        p = Path(yol.strip())
        if not p.is_file():
            return Hata("Böyle bir dosya yok.")
        if _hassas_mi(p):
            return Hata("Bu dosya hassas olabileceği için okunmadı (şifre/anahtar/tarayıcı verisi).")
        engel = _izin(p, "oku")
        if engel:
            return Hata(engel)
        if p.suffix.lower() not in METIN_UZANTILARI:
            return Hata(f"{p.suffix} dosyası metin değil, okunamaz. Boyutu {round(p.stat().st_size / 1024)} KB.")
        try:
            return p.read_text(encoding="utf-8", errors="replace")[:6000]
        except OSError as e:
            return Hata(f"Okunamadı: {e}")

    def hafizaya_kaydet(bilgi: str, tur: str = "bilgi", konu: str = "") -> str:
        """Kullanıcı hakkında kalıcı olarak hatırlanması gereken bir bilgiyi ya da tercihi kaydeder. Kullanıcı 'bunu
        hatırla' dediğinde veya önemli bir bilgi verdiğinde kullan. Şifre, PIN, kimlik/kart numarası, IBAN gibi hassas
        bilgiler kaydedilmez.
        tur: 'tercih' (hitap şekli, sevdiği/sevmediği şeyler, senden beklediği davranış: 'kısa cevap ver',
        'bana Emir de', 'caz sevmez') ya da 'bilgi' (kullanıcı hakkında bir gerçek: kedisinin adı, doğum günü).
        konu: tercihin kısa konusu ('hitap', 'cevap uzunluğu', 'müzik zevki'); aynı konudaki eski tercihin yerine
        geçer. Bilgide ya da emin değilsen boş metin."""
        if not bilgi.strip():
            return Hata("Kaydedilecek bir bilgi yok.")
        from . import dis_icerik
        kaynak = "onayli_dis" if dis_icerik.kirli() else "kullanici"  # kirliyken buraya yalnız onayla gelinir
        tur = (tur or "").strip().lower()
        tur = "tercih" if tur.startswith("tercih") else "bilgi"
        if not hafiza.ekle(bilgi, kaynak, tur, konu or ""):  # hassas bilgiyi (şifre/PIN, kimlik, kart, IBAN) reddeder
            return Hata("Bu bilgi hassas olduğu için (şifre/PIN, kimlik ya da kart numarası, IBAN) güvenlik "
                        "nedeniyle hafızaya alınmadı. Kullanıcıya bunu kısaca söyle; böyle bilgileri bir şifre "
                        "yöneticisinde saklamasını öner.")
        islem = getattr(hafiza, "son_islem", "")
        from . import unutma
        unutma.unutulanlardan_cikar(bilgi)  # kullanıcı unuttuğunu kendisi yeniden söyledi
        if islem in ("eklendi", "degistirildi") and getattr(hafiza, "kayitlar", None) and durum.kullanici_sozu:
            # kaydın geldiği konuşma satırının referansı (metin değil): Lotus yeniden açılsa da "son söylediğimi
            # unut" bu sözden kaydedilen bilgiyi bulabilsin
            from .uzun_hafiza import satir_referansi
            hafiza.kayitlar[-1]["kaynak_satir"] = satir_referansi(durum.kullanici_sozu)
            hafiza._yaz()
        if islem == "guncellendi":
            return "Bu zaten hafızadaydı; tarihini yeniledim."
        if islem == "degistirildi":
            eski = "; ".join(getattr(hafiza, "son_silinen", []))
            return f"Kaydedildi; aynı konudaki önceki tercihin yerine geçti (silinen: {eski})."
        return "Kaydedildi."

    def hafizada_ara(sorgu: str) -> str:
        """Hafızadaki bilgi ve tercihlerde arar: kullanıcı hakkında aklında olmayan bir şey sorulursa (hatırlıyor
        musun, neydi, adı ne) cevaplamadan önce bunu kullan. Talimatta hafızanın yalnız bir kısmı görünür.
        sorgu: aranan konunun birkaç anahtar kelimesi ('kedi adı', 'tuttuğu takım')."""
        from . import hafiza as hafiza_modulu
        kayitlar = getattr(hafiza, "kayitlar", [])
        bulunan = hafiza_modulu.ara(kayitlar, sorgu or "")
        if not bulunan:
            return "Hafızada bununla ilgili bir kayıt yok. Bilmediğini söyle; tahmin etme."
        return "\n".join(f"- [{'tercih' if k.get('tur') == 'tercih' else 'bilgi'}] {k['bilgi']} ({k.get('tarih', '')})"
                         for k in bulunan)

    def hafizadan_sil(anahtar_kelime: str) -> str:
        """Hafızadan bilgi siler (unut, hafızandan sil): kullanıcı bir bilgiyi ya da tercihi unutmanı isterse kullan.
        anahtar_kelime: unutulacak konunun kelimeleri (en az 3 harf; 'Pamuk', 'kahve'). Eşleşen kayıtlar ekranda
        onaya sunulur; kullanıcı onaylamadan hiçbir şey silinmez."""
        from . import unutma
        sorgu = (anahtar_kelime or "").strip()
        harf = sum(ch.isalnum() for ch in sorgu)
        kokler = unutma.sorgu_kokleri(sorgu)
        if harf < unutma.EN_AZ_HARF or not kokler:
            return Hata("Neyi unutacağımı anlamam için en az 3 harflik bir kelime söyle (ör. 'Pamuk'u unut'). "
                        "Tahminle bir şey silmedim.")
        adaylar = [k for k in hafiza.kayitlar if unutma.kayit_eslesir(kokler, k.get("bilgi", ""))]
        if not adaylar:
            return Hata(f"Hafızamda '{sorgu}' ile ilgili bir kayıt bulamadım; hiçbir şey silmedim.")
        if onay is None:
            return Hata("Hafızadan silmek için ekranda onay gerekiyor; şu an onay sorulamıyor. Hiçbir şey silinmedi.")
        metinler = [k["bilgi"] for k in adaylar]
        satir_eslesir = unutma.satir_eslestirici(kokler, metinler)
        konusma = unutma.konusmada_bul(satir_eslesir)
        satir_sayisi = sum(len(v) for v in konusma.values())
        secenekler = [("konusma", f"Konuşma kayıtlarından da sil ({satir_sayisi} satır, {len(konusma)} günün özeti)")] \
            if satir_sayisi else []
        ayrinti = (unutma.kart_listesi(adaylar) + "\n\nBu kayıtlar hafızadan ve yedeklerinden silinecek. "
                   + ("Kutuyu işaretlemezsen konuşma kaydındaki satırlar diskte kalır ama Lotus onları artık "
                      "kullanmaz." if satir_sayisi else ""))
        evet, secilen = secenekli_iste(onay, f"Hafızadan {len(adaylar)} kayıt silinsin mi?", ayrinti, secenekler,
                                       ("Sil", "Silme"), yalniz_tikla=True)  # geri alınamaz
        if not evet:
            return RED_MESAJI
        sil = "konusma" in secilen
        silinen = unutma.kayitlari_unut(hafiza, adaylar, satir_eslesir, konusmayi_sil=sil, konusma=konusma)
        cevap = f"{len(adaylar)} kayıt silindi."
        if sil:
            cevap += f" Konuşma kayıtlarından {silinen} satır ve ilgili özet cümleleri de silindi."
        return cevap + unutma.baglami_yenile()

    def her_seyi_unut() -> str:
        """Hafızadaki her şeyi unutur (her şeyi unut, hafızanı sıfırla, beni tamamen unut). Tüm bilgi ve
        tercihler silinir; ekranda ayrı ve uyarılı bir onay sorulur. Konuşma kayıtlarını silmek kartta ayrı bir
        seçenektir. Yalnız kullanıcı açıkça her şeyi unutmanı isterse kullan."""
        from . import unutma
        if onay is None:
            return Hata("Her şeyi unutmak için ekranda onay gerekiyor; şu an onay sorulamıyor. Hiçbir şey silinmedi.")
        return unutma.her_seyi_unut_akisi(hafiza, onay)

    def son_soyledigimi_unut() -> str:
        """Kullanıcının son söylediği cümleyi unutur (son söylediğimi unut, az önce dediğimi unut, bunu unut):
        cümle bugünkü konuşma kaydından, sohbet bağlamından ve o cümleden kaydedilen hafıza bilgisinden silinir."""
        from . import unutma
        gecmis = unutma.baglam["gecmis"]
        if gecmis is None:
            return Hata("Konuşma geçmişine ulaşamadım; hiçbir şey silmedim.")
        i = unutma.son_sozu_bul(gecmis, durum.kullanici_sozu)
        if i is None:
            return Hata("Unutulacak bir önceki sözün bulamadım; hiçbir şey silmedim.")
        soz = gecmis[i][1]
        cevap_metni = gecmis[i + 1][1] if i + 1 < len(gecmis) and gecmis[i + 1][0] == "Lotus" else None
        del gecmis[i:i + (2 if cevap_metni is not None else 1)]
        diskten = unutma.bugunden_sil(soz, cevap_metni)
        from .uzun_hafiza import satir_kimligi
        bugun_iso, kimlik = date.today().isoformat(), satir_kimligi(date.today().isoformat(), soz)
        idler = {k.get("id") for k in hafiza.kayitlar
                 if isinstance(k.get("kaynak_satir"), dict) and k["kaynak_satir"].get("gun") == bugun_iso
                 and k["kaynak_satir"].get("id") == kimlik}
        silinen = [k for k in hafiza.kayitlar if k.get("id") in idler]
        if silinen:
            hafiza.kayitlar = [k for k in hafiza.kayitlar if k.get("id") not in idler]
            hafiza._yaz(silme=True)
            unutma.unutulanlara_ekle([k["bilgi"] for k in silinen])
        bugun = unutma.simdi()
        unutma.ozetleri_temizle([bugun], lambda m: unutma.satir_eslesir(m, [], [soz]))
        from . import arama
        arama.guncelle([bugun])
        parca = ["Son söylediğini unuttum"]
        parca.append("konuşma kaydından sildim" if diskten else "konuşma kaydında bulamadım")
        if silinen:
            parca.append(f"ondan kaydettiğim {len(silinen)} hafıza bilgisini de sildim")
        return ", ".join(parca) + "." + unutma.baglami_yenile()

    def hafizami_goster() -> str:
        """Hafızadaki bütün bilgi ve tercihleri ekranda bir kartta gösterir (hakkımda ne biliyorsun, hafızanda ne
        var). Listeyi sesli okumaz; kullanıcıya kaç kayıt olduğunu söyle."""
        kayitlar = list(getattr(hafiza, "kayitlar", []))
        if not kayitlar:
            return "Hafızam boş: henüz hakkında bir şey kaydetmedim."
        tercih = sum(1 for k in kayitlar if k.get("tur") == "tercih")
        if onay is not None:
            liste = "\n".join(f"- [{'tercih' if k.get('tur') == 'tercih' else 'bilgi'}] {k['bilgi']}" for k in kayitlar)
            secenekli_iste(onay, f"Hafızamda {len(kayitlar)} kayıt var", liste
                           + "\n\nBir şeyi unutmamı istersen 'şunu unut' demen yeterli.", [], ("Tamam", "Kapat"))
        return f"Hafızamda {len(kayitlar) - tercih} bilgi ve {tercih} tercih var; listeyi ekranda gösterdim."

    hafizadan_sil.kendi_onayi = True
    her_seyi_unut.kendi_onayi = True

    basliklar = {
        "bilgisayari_tani": lambda: f"Bilgisayar özeti {durum.gonderilecek_yer()} gönderilsin mi?",
        "dosya_oku": lambda yol: f"Bu dosyanın içeriği {durum.gonderilecek_yer()} gönderilsin mi?\n{yol}",
        "dosya_ara": lambda ad_parcasi: f"'{ad_parcasi}' arama sonuçları gönderilsin mi?",
        "klasor_listele": lambda yol: f"Bu klasörün içerik listesi gönderilsin mi?\n{yol}",
        "pano_oku": lambda: f"Panodaki metin {durum.gonderilecek_yer()} gönderilsin mi?",
        "yazi_yaz": lambda metin: "Lotus öndeki pencereye şunu yazsın mı?",
        "tus_bas": lambda kombinasyon: f"Lotus şu tuşlara bassın mı? {kombinasyon}",
        "pencere_kapat": lambda baslik_parcasi: "Lotus bu pencereyi kapatsın mı?",
        "uygulama_kapat": lambda ad: f"Lotus '{ad}' uygulamasını kapatsın mı?",
    }
    araclar = [saat_ve_tarih, hava_durumu, uygulama_ac, uygulama_kapat, klasor_ac, ses_seviyesi_ayarla,
               sessize_al, sesi_yukselt, medya_kontrol, web_ara, youtube_ac, ekran_goruntusu_al,
               bilgisayari_tani, dosya_ara, klasor_listele, dosya_oku,
               hafizaya_kaydet, hafizada_ara, hafizadan_sil, her_seyi_unut, son_soyledigimi_unut,
               hafizami_goster, *(ek or [])]
    varsayilan = lambda f: (lambda *a, **k: f"Lotus '{f.__name__}' aracını kullansın mı?")
    from . import dis_icerik
    return [dis_icerik.sar(onayli(f, onay, basliklar.get(f.__name__, varsayilan(f))), onay) for f in araclar]
