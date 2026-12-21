"""Sorun raporu: lotus.log'un kişisel içerikten temizlenmiş hali + sürüm ve ayar özeti, masaüstüne .txt.

Rapora GİRMEYENLER:
- Konuşmalar ve kişisel içerik taşıyan satırlar. Aşağıdaki KONUSMA_SATIRLARI kodu taranarak çıkarıldı; yeni bir
  print/log eklenirse tests/test_sorun_raporu.py kaynak kodu tarayıp burada karşılığı olmayan, içerik taşıyan
  bir biçim kalırsa başarısız olur.
- API anahtarları (anahtar adları var/yok olarak yazılır; değer, son haneler bile yazılmaz).
- Kullanıcı adı, bilgisayar adı, C:\\Users\\<ad>\\ yolları, şehir adları, hafızadaki bilgiler, e-posta adresleri,
  web adreslerinin sorgu kısımları (arama sorguları).
"""
import json
import logging
import os
import platform
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SATIR_SAYISI = 500
HATA_SAYISI = 20
GIZLI_KONUSMA = "[konuşma gizlendi]"

# ---- kişisel içerik taşıyan satır türleri (kaynak koddan; satırın tamamı gizlenir)
KONUSMA_SATIRLARI = [
    # (açıklama, desen) — desen satırın başına (log zaman damgası ve seviyesi çıkarılmış haline) uygulanır
    ("konuşma: arayuz.mesaj -> 'Sen: …', 'Lotus: …'", r"(Sen|Lotus|Hatırlatma)\s*:"),
    ("main: uyandırma yokken duyulan cümle", r"\(duyuldu\b"),
    ("kulak: ön kontrolün elediği cümle", r"\(ön kontrol eledi\b"),
    ("uzun_hafiza: hafızaya eklenen bilgi", r"\[hafızaya (eklendi|alınmadı)"),
    ("canli: Live'ın duyduğu / susturan söz", r"\[(Duyuldu|Susturuldu)\s*:"),
    ("arayuz: onay kartının başlığı", r"\[onay istendi\]"),
    ("onay: konsol onayı (başlık + ayrıntı satırları)", r"\[ONAY\]"),
    ("spotify: tarayıcı sekme adı", r"\[sekme\]\s*eşleşmeyen"),
    ("agiz: hatırlatma metni", r"Hatırlatma:"),
]
_KONUSMA = re.compile(r"^\s*(?:" + "|".join(d for _, d in KONUSMA_SATIRLARI) + r")")
# Bilinmeyen "Ad: metin" biçimli zaman damgasız satırlar da konuşma sayılır (Python hata satırları hariç)
_AD_IKI_NOKTA = re.compile(r"^[A-ZÇĞİÖŞÜ][\wçğıöşüÇĞİÖŞÜ]{1,20}: ")
_PY_HATASI = re.compile(r"^[A-Za-z_][\w.]*(Error|Exception|Exit|Interrupt|Warning|Expired|Closed\w*|Failure|"
                        r"Timeout|Hatasi|Hata)\b:?")
_ZAMAN = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}[,.]\d+)\s+([A-Z]+)\s+(.*)$")
# Gizlenen bir satırdan sonra şu biçimde başlamayan satırlar onun devamıdır (çok satırlı ayrıntı) ve gizlenir
_YENI_KAYIT = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:|Traceback \(|  File \"|\s{0,2}[\[(]|Mikrofon hazır)")

ILLER = (
    "Adana Adıyaman Afyonkarahisar Afyon Ağrı Amasya Ankara Antalya Artvin Aydın Balıkesir Bilecik Bingöl Bitlis "
    "Bolu Burdur Bursa Çanakkale Çankırı Çorum Denizli Diyarbakır Edirne Elazığ Erzincan Erzurum Eskişehir "
    "Gaziantep Antep Giresun Gümüşhane Hakkari Hatay Isparta Mersin İstanbul İzmir Kars Kastamonu Kayseri "
    "Kırklareli Kırşehir Kocaeli İzmit Konya Kütahya Malatya Manisa Kahramanmaraş Maraş Mardin Muğla Muş Nevşehir "
    "Niğde Ordu Rize Sakarya Adapazarı Samsun Siirt Sinop Sivas Tekirdağ Tokat Trabzon Tunceli Şanlıurfa Urfa Uşak "
    "Van Yozgat Zonguldak Aksaray Bayburt Karaman Kırıkkale Batman Şırnak Bartın Ardahan Iğdır Yalova Karabük Kilis "
    "Osmaniye Düzce").split()

_TR_KUCUK = str.maketrans("IİÇĞÖŞÜ", "ıiçğöşü")
_TR_BUYUK = str.maketrans("ıiçğöşü", "IİÇĞÖŞÜ")
_SADE = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def _bicimler(kelime: str) -> set:
    """Bir kelimenin büyük/küçük harf ve Türkçe karaktersiz biçimleri."""
    k = kelime.strip()
    kucuk = k.translate(_TR_KUCUK).lower()
    bicimler = {k, kucuk, kucuk.translate(_TR_BUYUK).upper(), kucuk[:1].translate(_TR_BUYUK).upper() + kucuk[1:]}
    return {b for x in bicimler for b in (x, x.translate(_SADE))}


def _alt_dize_deseni(kelimeler):
    """Kullanıcı adı raporda HİÇ geçmesin: kelimenin içinde de ('ayse_yedek', 'ayse2') aranır. Çok kısa adlar
    (3 harf) yalnız ayrı kelime olarak aranır (her kelimenin içinde geçebilir); daha kısası aranmaz (yolu ayrıca
    gizlenir)."""
    uzun = sorted({re.escape(b) for k in kelimeler if len(k.strip()) >= 4 for b in _bicimler(k)}, key=len, reverse=True)
    kisa = _kelime_deseni([k for k in kelimeler if len(k.strip()) == 3], ek_izinli=False)
    parcalar = ([f"(?:{'|'.join(uzun)})"] if uzun else []) + ([kisa.pattern] if kisa is not None else [])
    return re.compile("|".join(parcalar), re.IGNORECASE) if parcalar else None


def _kelime_deseni(kelimeler, ek_izinli: bool = True):
    alternatifler = sorted({re.escape(b) for k in kelimeler if len(k.strip()) >= 3 for b in _bicimler(k)},
                           key=len, reverse=True)
    if not alternatifler:
        return None
    # kelime başında başlasın; sonunda Türkçe ek ('İstanbul'da, Ankaradan) olabilir
    son = r"(?:['’]?\w*)" if ek_izinli else r"\b"
    return re.compile(r"(?<![\wçğıöşüÇĞİÖŞÜ])(?:" + "|".join(alternatifler) + ")" + son)


# Servis hata mesajlarındaki hesap/proje/istek kimlikleri: Groq "organization `org_01h…`", OpenAI tarzı
# "user_…", "proj_…", "req_…"; Google "projects/123456789", "project_number: 123…", "consumer: projects/…"; UUID'ler.
_KIMLIKLER = [
    (re.compile(r"(?i)\b(project[_ ]?(?:number|id)|consumer|organization|org(?:anization)?[_ ]id)"
                r"(['\"`]?\s*[:=]\s*['\"`]?)[\w/-]{4,}"), r"\1\2[gizli]"),
    # kimlik en az bir rakam içerir ("project_number" gibi alan adları kimlik sayılmaz)
    (re.compile(r"\b(org|user|proj|project|req|request|sess|session|acct|account|team|client|key)_"
                r"(?=[A-Za-z]*\d)[A-Za-z0-9]{6,}\b"), r"\1_[gizli]"),
    (re.compile(r"\b(projects|organizations|users|accounts)/[\w-]{4,}"), r"\1/[gizli]"),
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "[kimlik]"),
    # Groq araç çağrısı hatası: modelin ürettiği metin (kullanıcının sözlerini içerebilir)
    (re.compile(r"(['\"]?failed_generation['\"]?\s*[:=]\s*).*"), r"\1[gizlendi]"),
]


def _kimlikleri_maskele(s: str) -> str:
    for desen, yerine in _KIMLIKLER:
        s = desen.sub(yerine, s)
    return s


class Temizleyici:
    """Log satırlarını kişisel içerikten arındırır."""

    def __init__(self, sehirler=(), kullanicilar=(), bilgisayarlar=(), hafiza=(), anahtarlar=()):
        self.sehir = _kelime_deseni([*ILLER, *sehirler])
        self.kullanici = _alt_dize_deseni(kullanicilar)
        self.bilgisayar = _kelime_deseni(bilgisayarlar, ek_izinli=False)
        self.hafiza = sorted({h.strip() for h in hafiza if len(h.strip()) >= 4}, key=len, reverse=True)
        self.anahtarlar = sorted({a for a in anahtarlar if a and len(a) >= 8}, key=len, reverse=True)

    def satir(self, s: str) -> str:
        """Tek satırdaki kişisel bilgileri maskeler (satır kalır)."""
        from .anahtarlar import maskele
        s = maskele(s)
        for a in self.anahtarlar:
            s = s.replace(a, "[gizli]")
        for h in self.hafiza:
            if h in s:
                s = s.replace(h, "[hafıza]")
        s = re.sub(r"(?i)([a-z]:[\\/]+(?:users|kullanıcılar|documents and settings)[\\/]+)[^\\/\s'\"<>|:]+",
                   r"\1[kullanıcı]", s)
        s = re.sub(r"(?i)(\\\\)[^\\/\s'\"]+", r"\1[bilgisayar]", s)  # \\BILGISAYAR\paylaşım
        s = re.sub(r"(https?://[^\s?#'\"<>]+)\?[^\s'\"<>)]*", r"\1?[gizlendi]", s)
        s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[e-posta]", s)
        s = _kimlikleri_maskele(s)
        if self.kullanici is not None:
            s = self.kullanici.sub("[kullanıcı]", s)
        if self.bilgisayar is not None:
            s = self.bilgisayar.sub("[bilgisayar]", s)
        if self.sehir is not None:
            s = self.sehir.sub("[şehir]", s)
        return s

    def satirlar(self, satirlar) -> list:
        """Konuşma satırlarını (ve devamlarını) '[konuşma gizlendi]' ile değiştirir, kalanları maskeler.
        Art arda gizlenen satırlar tek bir işaretle gösterilir. Traceback satırları konuşma sayılmaz (kod satırı
        ve hata adı), ama onlar da maskelenir."""
        cikti, gizlide, tb = [], False, False
        for ham in satirlar:
            s = ham.rstrip("\r\n")
            m = _ZAMAN.match(s)
            govde = m.group(3) if m else s
            if s.startswith("Traceback ("):
                tb = True
            elif tb and not _traceback_devami(s):
                tb = False  # son hata satırı ("HataAdi: mesaj"): traceback bu satırla biter
            if tb:
                konusma = False
            elif not m and _PY_HATASI.match(s):
                konusma = False  # "ValueError: ..." gibi hata satırı
            else:
                konusma = bool(_KONUSMA.match(govde)) or (not m and bool(_AD_IKI_NOKTA.match(s)))
            devam = (gizlide and not konusma and not m and bool(s.strip()) and not _YENI_KAYIT.match(s)
                     and not _PY_HATASI.match(s))
            if konusma or devam:
                if not gizlide:
                    cikti.append((m.group(1) + " " + GIZLI_KONUSMA) if m else GIZLI_KONUSMA)
                gizlide = True
                continue
            gizlide = False
            cikti.append(self.satir(s))
        return cikti


def _traceback_devami(s: str) -> bool:
    return (s.startswith((" ", "\t")) or not s.strip() or s.startswith("Traceback (")
            or s.startswith("During handling") or s.startswith("The above"))


def _hata_bloklari(satirlar: list) -> list:
    """(Temizlenmiş) satırlardan ERROR/CRITICAL kayıtları ve traceback blokları, son HATA_SAYISI kadar."""
    bloklar, blok, tb = [], None, False
    for s in satirlar:
        m = _ZAMAN.match(s)
        if m and m.group(2) in ("ERROR", "CRITICAL"):
            blok, tb = [s], False
            bloklar.append(blok)
        elif s.startswith("Traceback ("):
            if blok is None or tb:  # önceki hata kaydına bağlı değilse yeni blok
                blok = [s]
                bloklar.append(blok)
            else:
                blok.append(s)
            tb = True
        elif blok is not None and tb and _traceback_devami(s):
            blok.append(s)
        elif blok is not None and tb and not m:
            blok.append(s)  # son satır: "HataAdi: mesaj"
            blok, tb = None, False
        else:
            blok, tb = None, False
    return ["\n".join(b).rstrip() for b in bloklar][-HATA_SAYISI:]


def _son_satirlar(log_yolu: Path, adet: int) -> tuple:
    """(son 'adet' satır, bütün satırlar) — döndürülmüş eski dosyalar dahil, eskiden yeniye."""
    from . import log_dosyasi
    tum = []
    for p in log_dosyasi.dosyalar(log_yolu):
        try:
            tum += p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            pass
    return tum[-adet:], tum


def _json(yol: Path) -> dict:
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _hafiza_bilgileri(veri: Path) -> list:
    """Hafızadaki bilgi metinleri (rapordan çıkarılsın diye). Biçim: hafiza.json (liste ya da sözlük)."""
    d = _json(veri / "hafiza.json")
    metinler = []

    def topla(x):
        if isinstance(x, str):
            metinler.append(x)
        elif isinstance(x, dict):
            for v in x.values():
                topla(v)
        elif isinstance(x, list):
            for v in x:
                topla(v)
    topla(d)
    return metinler


def windows_surumu() -> str:
    try:
        v = sys.getwindowsversion()
        ad = "11" if v.major == 10 and v.build >= 22000 else platform.release()  # 11 de "10" diye bildirir
        return f"Windows {ad} (sürüm {v.major}.{v.minor}, derleme {v.build})"
    except AttributeError:
        return platform.platform(terse=True)


def ekran_karti_ozeti(veri: Path) -> str:
    k = _json(veri / "gpu_denemesi.json")
    if not k:
        return "deneme yapılmadı"
    s = k.get("sonuc") or {}
    parcalar = [f"tarih {k.get('tarih', '?')}", "başarılı" if s.get("ok") else f"başarısız ({s.get('neden', '')})"]
    for ad, m in (s.get("modeller") or {}).items():
        parcalar.append(f"{ad}: {'ekran kartı' if m.get('ok') else 'işlemci'} "
                        f"(cpu {m.get('cpu_ms')} ms, gpu {m.get('gpu_ms')} ms{', ' + m['neden'] if m.get('neden') else ''})")
    if k.get("yeniden_dene"):
        parcalar.append(f"yeniden deneme: {datetime.fromtimestamp(k['yeniden_dene']):%Y-%m-%d %H:%M}")
    return "; ".join(parcalar)


def olustur(log_yolu: Path | None = None, veri: Path | None = None, simdi: datetime | None = None,
            ortam: dict | None = None, ek_bilgi: dict | None = None) -> str:
    """Rapor metni. ortam: os.environ yerine (testlerde)."""
    from . import config, surum
    log_yolu = Path(log_yolu or config.VERI / "lotus.log")
    veri = Path(veri or config.VERI)
    ortam = os.environ if ortam is None else ortam
    simdi = simdi or datetime.now()
    sehirler = [config.VARSAYILAN_SEHIR, ortam.get("VARSAYILAN_SEHIR", "")]
    ev = ortam.get("USERPROFILE", "")
    kullanicilar = [ortam.get("USERNAME", ""), Path(ev).name if ev else ""]
    temiz = Temizleyici(sehirler=[s for s in sehirler if s], kullanicilar=[k for k in kullanicilar if k],
                        bilgisayarlar=[b for b in (ortam.get("COMPUTERNAME", ""), ortam.get("USERDOMAIN", "")) if b],
                        hafiza=_hafiza_bilgileri(veri),
                        anahtarlar=[config.GEMINI_API_KEY, config.GROQ_API_KEY, config.TAVILY_API_KEY])
    son, tum = _son_satirlar(log_yolu, SATIR_SAYISI)
    son_temiz = temiz.satirlar(son)
    hatalar = _hata_bloklari(temiz.satirlar(tum))
    anahtar = lambda d: "var" if d else "yok"  # noqa: E731
    calisma = "exe (hazır sürüm)" if getattr(sys, "frozen", False) else f"Python {platform.python_version()} (kaynak kod)"
    bilgiler = {
        "Lotus sürümü": surum.SURUM,
        "Windows": windows_surumu(),
        "Çalışma biçimi": calisma,
        "Mod (LOTUS_MOD)": config.MOD,
        "Beyin (BEYIN)": config.BEYIN,
        "Modeller": f"Live {config.LIVE_MODEL}, klasik {config.GEMINI_MODEL}, Groq {config.GROQ_MODEL}",
        "Ses tanıma": f"{config.WHISPER_MODEL} / {config.UYANDIRMA_MODELI}, WHISPER_DEVICE={config.WHISPER_DEVICE}",
        "Ekran kartı denemesi": ekran_karti_ozeti(veri),
        "Kayıtlı anahtarlar": f"Gemini {anahtar(config.GEMINI_API_KEY)}, Groq {anahtar(config.GROQ_API_KEY)}, "
                              f"Tavily {anahtar(config.TAVILY_API_KEY)}",
        **(ek_bilgi or {}),
    }
    secim = (_json(veri / "modeller.json").get("secim") or {})
    if secim:
        bilgiler["Model değişiklikleri"] = ", ".join(f"{t}: {k.get('eski')} -> {k.get('model')}"
                                                      for t, k in secim.items())
    cizgi = "=" * 72
    parcalar = [
        f"{surum.AD} sorun raporu · {simdi:%Y-%m-%d %H:%M}",
        f"Sorun bildirme: {surum.SORUN_ADRESI}",
        "",
        "Bu raporda konuşmaların, hafızan, şehrin, kullanıcı ve bilgisayar adın, API anahtarların YOKTUR.",
        "Göndermeden önce içine göz atabilirsin.",
        cizgi,
        *[f"{k}: {temiz.satir(str(v))}" for k, v in bilgiler.items()],
        cizgi,
        f"HATALAR (son {HATA_SAYISI})",
        *(hatalar or ["(hata kaydı yok)"]),
        cizgi,
        f"SON {SATIR_SAYISI} SATIR (temizlenmiş)",
        *(son_temiz or ["(log boş)"]),
    ]
    return "\n".join(parcalar) + "\n"


# ---------------------------------------------------------------- masaüstüne yazma


def masaustu() -> Path:
    """Masaüstü klasörü (OneDrive'a taşınmış olsa da doğru yer)."""
    try:
        import ctypes
        tampon = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, tampon) == 0 and tampon.value:  # DESKTOPDIRECTORY
            return Path(tampon.value)
    except (AttributeError, OSError):
        pass
    return Path.home() / "Desktop"


def kaydet(metin: str, klasor: Path | None = None, simdi: datetime | None = None) -> Path:
    klasor = Path(klasor or masaustu())
    simdi = simdi or datetime.now()
    yol = klasor / f"Lotus_sorun_raporu_{simdi:%Y-%m-%d_%H%M}.txt"
    klasor.mkdir(parents=True, exist_ok=True)
    yol.write_text(metin, encoding="utf-8-sig")  # Not Defteri Türkçe karakterleri doğru göstersin
    return yol


def gezginde_goster(yol: Path, calistir=None) -> None:
    """Dosyayı Gezgin'de seçili olarak gösterir."""
    (calistir or subprocess.Popen)(f'explorer /select,"{Path(yol)}"')


def raporla(calistir=None) -> Path:
    """Ayarlardaki 'Sorun raporu oluştur' düğmesi: raporu masaüstüne yazar, Gezgin'de gösterir."""
    yol = kaydet(olustur())
    try:
        gezginde_goster(yol, calistir)
    except OSError:
        logging.warning("Gezgin açılamadı")
    return yol
