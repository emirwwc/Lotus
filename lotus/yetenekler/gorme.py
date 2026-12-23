"""Görme: kamerayla bakma ("elimdekine bak") ve ekrana/kameraya bakarken ortak kurallar.

Kurallar (kullanıcının seçimi):
- Lotus KENDİLİĞİNDEN asla bakmaz: araç yalnız kullanıcının o anki isteği işlenirken çalışır; takılma, deprem
  bildirimi, hatırlatma gibi Lotus'un kendi başlattığı turlarda reddedilir.
- "Açıkça istediğimde sormadan bak" ayarı (⚙ › Görme, veri/hud.json "sormadan_bak") varsayılan KAPALI. Kapalıyken
  kamera ve ekran görüntüsü önizlemeli onayla gönderilir. Açıkken de yalnız kullanıcının o anki cümlesi açıkça
  bakmayı istiyorsa ("elimdekine bak", "bu ne", "ekranda ne var") sorulmaz; değilse yine onay istenir.
- Ayar sesle AÇILAMAZ (yalnız ⚙'den); sesle yalnız kapatılabilir.
- Oyun modunda kamera kullanılmaz.
- Kamera CANLI bir oturumdur (KameraOturumu). "Sormadan bak" kapalıysa kamera AÇILMADAN bir kez onay istenir; onaydan
  önce kamera açılmaz, hiçbir kare gitmez. Kamera okuma kendi iş parçacığındadır ve yalnız EN SON kare tutulur; HUD ve
  Gemini kendi hızında son kareyi alır (yavaş tüketici kamerayı bekletmez, eski kare birikmez).
- Live'da kamera açıkken saniyede en fazla 1 küçük JPEG Gemini'ye gider (lotus/canli.py). Klasik modda kullanıcının
  her sorusuyla birlikte o anki son kare gider (lotus/beyin.py).
- Kamera kullanıcı kapatana kadar açık kalır; süre sınırı yoktur. Kapatanlar: "kamerayı kapat", HUD'daki ✕, oyun
  modu, deprem kartı, Windows kilidi/uyku, kamera aygıtı hatası, Lotus'un kapanması. Kendiliğinden yeniden açılmaz.
- DURAKLAMA: 30 sn konuşma olmazsa kamera ve önizleme açık kalır ama Google'a ne görüntü ne ses gider; Live oturumu da
  kapatılır. Konuşma bilgisayarda algılanır (lotus/kulak.py) ve gönderim o anki kareyle sürer. Bağlantı koparsa ya da
  görüntü boş kalırsa da kamera kapanmaz; yalnız gönderim durur (HUD'da nedeni yazar).
- Kareler yalnız bellekte tutulur: diske yazılmaz, log'a yalnız "kamera: açıldı / kapandı (neden) / başarısız (neden) /
  görüntü yok / görüntü geldi" yazılır. Bakarken HUD'da göz simgesi yanar. Ekran (ekrana_bak) tek görüntü olarak kalır.

Kamera: PyAV'ın (faster-whisper ile zaten gelen) FFmpeg DirectShow girişi; exe'ye yeni kütüphane eklenmez.
"""
import base64
import contextlib
import io
import logging
import re
import threading
import time

from .. import config, durum, kilit_uyku
from ..onay import RED_MESAJI, Hata
from ..yardimci import tr_sade

log = logging.getLogger("lotus.gorme")
log.setLevel(logging.INFO)  # "kamera: bakıldı/başarısız" satırları lotus.log'a yazılsın (görüntü/soru yazılmaz)

AYAR = "sormadan_bak"     # veri/hud.json: bool, varsayılan False
KAMERA_AYARI = "kamera"   # veri/hud.json: DirectShow cihaz adı; boş = ilk kamera (varsayılan)
ISINMA_KARESI = 5         # bu kadar kare gelmeden görüntü kullanılmaz (pozlama otursun)
BOS_BEKLEME = 3.0         # sn: açılışta siyah/tek renk kare bu kadar sürerse vazgeçilir
BOS_SINIRI = 2.0          # sn: açıkken görüntü bu kadar boş kalırsa (kapak kapandı) gönderim durur: "Görüntü yok"
SESSIZLIK_SINIRI = 30.0   # sn: bu kadar konuşma olmazsa gönderim duraklar (kamera açık kalır)
BAGLANMA_ARALARI = (0.0, 1.0, 3.0)  # sn: kopan Live'a yeniden bağlanma denemelerinden önceki beklemeler
GONDERIM_ARALIGI = 1.0    # sn: Live'a kare gönderme aralığı (belge: en fazla saniyede 1 kare)
GONDERIM_BOYUTU, GONDERIM_KALITESI = 768, 75  # Gemini'ye giden kare
ONIZLEME_BOYUTU, ONIZLEME_KALITESI = 320, 60  # HUD'a giden canlı kare
HUD_BEKLEME = 0.5         # sn: HUD'un isteği yeni kare için en fazla bu kadar bekler
ACILIS_SINIRI = 12.0      # sn: ilk kullanılabilir kare için en uzun bekleme
ACMA_ZAMAN_ASIMI = 4      # sn: aygıtı açma
OKUMA_ZAMAN_ASIMI = 2     # sn: tek kare okuma (takılan kamera kapatılabilsin)
GIZLILIK_YOLU = "Windows Ayarlar › Gizlilik ve güvenlik › Kamera"

# Gemini'ye giden görme talimatı: kişi tanıma ve hassas çıkarım yok.
KURALLAR = ("Kişileri tanımaya çalışma: yüzden kim olduğunu tahmin etme, isim verme; yaş, ırk, etnik köken, sağlık, "
            "engel ya da benzeri kişisel çıkarım yapma. Nesneleri, yazıları, renkleri, kıyafeti ve ortamı "
            "anlatabilirsin. Türkçe, kısa ve net cevap ver (cevap sesli okunacak: markdown, madde işareti, "
            "kod bloğu kullanma). Gerekirse görüntüdeki önemli yazıları aynen aktar.")

# Kullanıcının o anki cümlesi AÇIKÇA bakmayı istiyor mu? (sade yazım: ı→i, ş→s ...) Bakma/görme/okuma fiilleri ya da
# "bu ne", "ekranda ne var", "nasıl görünüyorum" gibi kalıplar. "Buna ne dersin" gibi belirsiz sözler eşleşmez.
_ACIK_ISTEK = re.compile(
    r"\b(bak\w*|gor(ebil|uyor|un|dugun|mek|sene|ur musun)\w*|oku(r|yabil|yur|sana|maya)?\w*|"
    r"(bu|su|bunlar|sunlar|elimdeki\w*) (ne|nedir|neler)|ne var|nasil (gorunuyor|duruyor)\w*|"
    r"kamera\w*( (bir|bi|hemen|simdi|tekrar|yeniden|lutfen))* ac(?!ma|ik)\w*)\b")

# Kamerayı açtıran cümlede cevaplanacak bir SORU ya da GÖREV var mı ("elimdeki ne", "şunu oku", "elimdekine bak",
# "kamerayı aç, bu ne renk")? Yoksa ("kamerayı aç", "kameraya bak") ya da belirsizse Lotus kamerayı açıp bekler.
_GOREV = re.compile(
    r"\b(elimde\w*|elime|elimi|avucum\w*|"
    r"ne|neler|nedir|neyi|neyin|neye|nerede\w*|nereden|neresi\w*|neden|niye|nasil\w*|hangi\w*|kac|kaci|kacinci|kim|kimin|"
    r"m[iu](yim|sin|yiz|siniz|dir|sun|yum|sunuz|dur)?|"
    r"oku(?!l)\w*|anlat\w*|soyle\w*|tarif|acikla\w*|cevir\w*|tani\w*|say(ar|sana|abilir)?|karsilastir\w*|kontrol|"
    r"incele\w*|yorumla\w*|ozetle\w*|coz\w*|bul|bulur|bulsana|degerlendir\w*|tahmin|hesapla\w*|yardim|"
    r"renk|rengi\w*|yazi\w*|yaziyor\w*)\b")
# Soru gibi görünüp soru olmayan parçalar: kibar açma ("açar mısın"), "bir şey göstereceğim", "bir şey söyleme",
# "anlatmadan", "olur mu".
_GOREV_DEGIL = re.compile(
    r"\b(ac|bak)\w* m[iu]\w*|\b(olur|tamam|mumkun|degil) m[iu]\b|(\bne\w* )?\b\w+(ecegim|acagim|ecegiz|acagiz)\w*|"
    r"\b(soyle|anlat|konus|oku|yorumla|acikla|incele|tarif et|yorum yap|tahmin et)m[ea](yin|sene|den|dan)?\b")


def gorev_var_mi(metin: str | None) -> bool:
    """Kullanıcının cümlesi kamerayı açmaktan başka, cevaplanacak bir soru/görev içeriyor mu? Belirsizse False."""
    s = " ".join(re.findall(r"\w+", tr_sade(metin or "")))
    if re.search(r"\bbekle(?!d)\w*", s):
        return False
    return bool(_GOREV.search(_GOREV_DEGIL.sub(" ", s)))


class KameraIptal(Exception):
    """Kamera açılırken kapatıldı (✕, oyun modu, sohbet kapandı...)."""


IPTAL_MESAJI = ("Kamera açılırken kapatıldı; görüntüye bakılmadı. Yalnız kısaca vazgeçtiğini söyle (ör. 'Tamam, "
                "vazgeçtim.'), başka bir şey yapma.")


class KameraHatasi(Exception):
    """kod: "yok" | "izin" | "mesgul" | "diger"; mesaj: kullanıcıya söylenecek kısa açıklama."""

    def __init__(self, kod: str, mesaj: str):
        super().__init__(mesaj)
        self.kod = kod
        self.mesaj = mesaj


# ---------------------------------------------------------------- ayarlar (veri/hud.json)

def _hud():
    from .. import arayuz
    return arayuz


def ayar_acik() -> bool:
    return _hud().hud_ayarlari().get(AYAR) is True


def ayar_yaz(acik: bool) -> bool:
    """Yazılabildiyse True."""
    return _hud().hud_ayari_yaz(AYAR, bool(acik)) is not False


def secili_kamera() -> str:
    ad = _hud().hud_ayarlari().get(KAMERA_AYARI)
    return ad if isinstance(ad, str) else ""


def kamera_sec(ad: str) -> None:
    _hud().hud_ayari_yaz(KAMERA_AYARI, str(ad or ""))


# ---------------------------------------------------------------- o anki istek

def acik_istek_mi(metin: str | None) -> bool:
    return bool(metin) and bool(_ACIK_ISTEK.search(tr_sade(metin)))


def kullanici_istegi() -> str | None:
    """İşlenen turun kullanıcı sözü; Lotus'un kendi başlattığı turda (takılma, deprem, hatırlatma) None."""
    return durum.kullanici_sozu


def sormadan_bakilabilir(metin: str | None = None) -> bool:
    """Ayar açık + bu tur kullanıcının + cümle açıkça bakmayı istiyor + oyun modu kapalı + dış içerik okunmamış
    (kirli turda ayar onayı atlatmaz: lotus/dis_icerik.py)."""
    from .. import dis_icerik
    metin = kullanici_istegi() if metin is None else metin
    return ayar_acik() and not durum.oyun_modu and acik_istek_mi(metin) and not dis_icerik.kirli()


def kendiliginden_mi() -> bool:
    """Bu tur kullanıcının bir isteği değil mi (Lotus kendisi konuşuyor)?"""
    return kullanici_istegi() is None


KENDILIGINDEN = ("Kullanıcı şu an görmeni istemedi; Lotus kendiliğinden kameraya ya da ekrana bakmaz. Bakma, "
                 "bunu kullanıcıya söyleme de; konuşmaya normal devam et.")


# ---------------------------------------------------------------- HUD göstergesi

@contextlib.contextmanager
def gosterge(arayuz, kaynak: str):
    """Kamera/ekran yakalanırken ve görüntü işlenirken HUD'da "bakıyorum" göstergesi (her durumda)."""
    goster = getattr(arayuz, "bakiyor", None)
    if goster is not None:
        try:
            goster(True, kaynak)
        except Exception:  # noqa: BLE001  gösterge hatası bakmayı bozmasın
            pass
    try:
        yield
    finally:
        if goster is not None:
            try:
                goster(False, kaynak)
            except Exception:  # noqa: BLE001
                pass


def _goster(arayuz, acik: bool) -> None:
    """Kamera açık olduğu sürece göz simgesi."""
    f = getattr(arayuz, "bakiyor", None)
    if f is not None:
        try:
            f(acik, "kamera")
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- kamera (PyAV + DirectShow)

_av_kilit = threading.Lock()  # aygıt listeleme (PyAV log yakalama) ile aygıt açma aynı anda olmasın


# Sanal kameralar (yayın/telefon/efekt yazılımları): varsayılan seçimde fiziksel kameraların arkasına atılır.
_SANAL_KAMERA = re.compile(r"obs|virtual|iriun|droidcam|manycam|snap ?camera|nvidia broadcast", re.I)

# Boş kare: neredeyse tamamen siyah (kapak kapalı) ya da tek renk (yayın yapmayan sanal kamera).
SIYAH_ESIGI = 24          # 0-255 parlaklık: piksellerin %98'i bunun altındaysa kare siyah sayılır
TEK_RENK_ESIGI = 3.0      # parlaklık standart sapması bunun altındaysa kare tek renk sayılır
BOS_KARE_MESAJI = ("Kameradan görüntü gelmedi (kapağı kapalı ya da sanal kamera olabilir). ⚙ › Görme'den kamerayı "
                   "değiştirebilirsin.")


def sanal_mi(ad: str) -> bool:
    return bool(_SANAL_KAMERA.search(str(ad)))


def kamera_sirala(adlar: list[str]) -> list[str]:
    """Fiziksel kameralar önce, sanal kameralar sona (kendi içlerinde Windows sırası korunur)."""
    return sorted(adlar, key=sanal_mi)


def bos_kare_mi(goruntu) -> bool:
    """Kare neredeyse tamamen siyah ya da tek renk mi? (küçültülmüş gri tonlu kopyada ölçülür)"""
    from PIL import ImageStat
    gri = goruntu.convert("L")
    gri.thumbnail((160, 120))
    hist = gri.histogram()
    toplam = sum(hist) or 1
    birikim, p98 = 0, 255
    for deger, adet in enumerate(hist):
        birikim += adet
        if birikim >= 0.98 * toplam:
            p98 = deger
            break
    return p98 < SIYAH_ESIGI or ImageStat.Stat(gri).stddev[0] < TEK_RENK_ESIGI


def kameralari_listele() -> list[str]:
    """DirectShow görüntü aygıtlarının adları; fiziksel kameralar önce, sanal kameralar sonda (ilki varsayılan).
    Kamerayı açmaz."""
    import av
    import av.logging as avlog
    with _av_kilit:
        onceki = avlog.get_level()
        avlog.set_level(avlog.INFO)
        try:
            with avlog.Capture(local=False) as satirlar:
                try:
                    av.open("dummy", format="dshow", options={"list_devices": "true"})
                except Exception:  # noqa: BLE001  list_devices her zaman "çıkış" hatasıyla biter
                    pass
        finally:
            avlog.set_level(onceki)
    return kamera_sirala(aygitlari_ayikla(satirlar))


def aygitlari_ayikla(satirlar) -> list[str]:
    """FFmpeg dshow list_devices log satırlarından (seviye, kaynak, metin) görüntü aygıtı adları."""
    metin = "".join(str(m) for _, ad, m in satirlar if ad == "dshow")
    return re.findall(r'^"([^"\r\n]+)"\s*\(video\)', metin, re.M)


def gizlilik_engeli() -> bool:
    """Windows gizlilik ayarı masaüstü uygulamalarının kamerasını kapatmış mı? (okunamazsa False)"""
    try:
        import winreg
    except ImportError:
        return False
    yol = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam"
    for kok, alt in ((winreg.HKEY_LOCAL_MACHINE, yol), (winreg.HKEY_CURRENT_USER, yol),
                     (winreg.HKEY_CURRENT_USER, yol + r"\NonPackaged")):
        try:
            with winreg.OpenKey(kok, alt) as k:
                if str(winreg.QueryValueEx(k, "Value")[0]).lower() == "deny":
                    return True
        except OSError:
            continue
    return False


def _ac(ad: str):
    import av
    return av.open(f"video={ad}", format="dshow", timeout=(ACMA_ZAMAN_ASIMI, OKUMA_ZAMAN_ASIMI))


# Kapanma nedenleri: HUD'da kısa bilgi satırı olarak gösterilir (log'a yalnız kod yazılır).
NEDENLER = {
    "kullanici": "Kamera kapatıldı", "dugme": "Kamera kapatıldı",
    "kilit": "Kamera kapandı: bilgisayar kilitlendi", "uyku": "Kamera kapandı: bilgisayar uykuya geçti",
    "oyun": "Kamera kapandı: oyun modu", "deprem": "Kamera kapandı: deprem bildirimi",
    "oturum": "Kamera kapandı: sohbet bitti",  # yalnız kamera daha açılırken sohbet koparsa
    "bos": "Kamera kapandı: görüntü gelmiyor (kapağı kapalı olabilir)",  # yalnız açılışta
    "hata": "Kamera kapandı: görüntü kesildi", "lotus": "Kamera kapandı",
}

# Lotus şu an konuşuyor mu (main.py bağlar): uzun bir cevap 30 sn'lik sessizlik sayılmasın.
konusuyor_mu = lambda: False  # noqa: E731
kilitli_mi = kilit_uyku.kilitli_mi


class KameraOturumu:
    """Açık kamera. Okuyucu iş parçacığı kareleri okur ve yalnız en sonuncuyu tutar; bekçi iş parçacığı
    duraklamayı, boş görüntüyü, oyun modunu, kilidi ve uykuyu izler. kapat() her yerden çağrılabilir: anında "acik" False olur
    (HUD'a ve Gemini'ye bir daha kare verilmez), okuyucu da aygıtı bırakır (kamera ışığı söner)."""

    def __init__(self, ad: str, arayuz=None, ac=None, saat=None):
        self._ad, self._arayuz, self._ac = ad, arayuz, ac or _ac
        self._saat = saat or time.monotonic
        self._yeni = threading.Condition()
        self._kare, self._no = None, 0            # yalnız son kare
        self._cevrim_kilit = threading.Lock()     # aynı kareyi iki iş parçacığı aynı anda çevirmesin
        self._cevrilen = (0, None)                # (no, PIL.Image)
        self._kapandi = threading.Event()
        self._birakildi = threading.Event()       # aygıt gerçekten kapatıldı
        self._kapat_kilit = threading.Lock()
        self.neden = None
        self.hata = None
        self.hazir = False                        # ilk kullanılabilir kare geldi
        self.canli = False                        # Live sohbetine mi bağlı (değilse klasik)
        self.baslangic = self.son_etkinlik = self._saat()
        self.son_gonderim = None
        self.acilis_sozu = None                   # klasik mod: bu turun cevabı yalnız bu söz olsun ("Açtım.")
        self._bos_baslangic = None
        self.duraklatildi = False                 # uzun süre konuşulmadı: kullanıcı konuşana kadar gönderim yok
        self.goruntu_yok = False                  # görüntü siyah/tek renk: düzelene kadar gönderim yok
        self.ulasilamiyor = False                 # birkaç denemede Gemini'ye bağlanılamadı
        self._deneme, self._sonraki_deneme = 0, 0.0
        self._uyku = None

    # ---- yaşam döngüsü
    def basla(self) -> None:
        kutu(self._arayuz, "ac")
        _goster(self._arayuz, True)
        threading.Thread(target=self._oku, daemon=True, name="kamera").start()
        threading.Thread(target=self._bekci, daemon=True, name="kamera-bekci").start()

    @property
    def acik(self) -> bool:
        return not self._kapandi.is_set()

    def kapat(self, neden: str) -> bool:
        """Kamerayı kapatır; zaten kapalıysa False."""
        with self._kapat_kilit:
            if self._kapandi.is_set():
                return False
            self.neden = neden
            self._kapandi.set()
        if neden != "kullanici":
            durum.kullanici_sozu = None  # eski cümle ("kameraya bak") kamerayı kendiliğinden yeniden açtırmasın
        with self._yeni:
            self._kare = None
            self._yeni.notify_all()
        with self._cevrim_kilit:
            self._cevrilen = (0, None)
        kutu(self._arayuz, "kapat")
        _goster(self._arayuz, False)
        if self.hazir:
            kod = neden  # NEDENLER'deki sabit kodlardan biri
            log.info("kamera: kapandı (%s)", kod)
            bilgi = getattr(self._arayuz, "bilgi", None)
            if bilgi is not None:
                try:
                    bilgi(NEDENLER.get(neden, "Kamera kapandı"))
                except Exception:  # noqa: BLE001
                    pass
        return True

    def birakildi_bekle(self, sn: float) -> bool:
        return self._birakildi.wait(sn)

    def etkinlik(self) -> None:
        """Konuşma sürüyor (kullanıcı ya da Lotus): sessizlik sayacı sıfırlanır; duraklama kalkmaz."""
        self.son_etkinlik = self._saat()

    def surdur(self) -> None:
        """KULLANICI konuştu/yazdı: duraklama kalkar."""
        self.etkinlik()
        self.duraklatildi = False

    @property
    def gonderilebilir(self) -> bool:
        """Google'a şu an görüntü ve mikrofon sesi gidebilir mi?"""
        return self.acik and self.hazir and not self.duraklatildi and not self.goruntu_yok

    # ---- Live bağlantısı koparsa yeniden bağlanma (bağlanan: main.py -> Canli.kamera_surdur)
    def surdurulecek(self) -> bool:
        """Live sohbeti koptu (ya da görüntü geri geldi); kullanıcıyı beklemeden yeniden bağlanılsın mı?"""
        if not (self.canli and self.gonderilebilir) or self.ulasilamiyor or durum.live_oturumu is not None:
            return False
        if self._deneme >= len(BAGLANMA_ARALARI):
            self.ulasilamiyor = True
            return False
        return self._saat() >= self._sonraki_deneme

    def deneme_basladi(self) -> None:
        self._deneme += 1
        if self._deneme < len(BAGLANMA_ARALARI):
            self._sonraki_deneme = self._saat() + BAGLANMA_ARALARI[self._deneme]

    def baglanti_saglam(self) -> None:
        self._deneme, self._sonraki_deneme, self.ulasilamiyor = 0, 0.0, False

    def _oku(self) -> None:
        kap = None
        try:
            if not self.acik:
                return
            try:
                with _av_kilit:
                    kap = self._ac(self._ad)
            except Exception:  # noqa: BLE001
                self.hata = KameraHatasi("mesgul", "Kamerayı açamadım. Başka bir uygulama (görüntülü görüşme gibi) "
                                                   f"kullanıyor olabilir ya da {GIZLILIK_YOLU} ayarı izin vermiyor "
                                                   "olabilir.")
                return
            for kare in kap.decode(kap.streams.video[0]):
                if not self.acik:
                    return
                with self._yeni:
                    self._kare, self._no = kare, self._no + 1  # önceki kare atılır
                    self._yeni.notify_all()
                del kare
            self.hata = KameraHatasi("diger", "Kameradan görüntü kesildi; kamera kapatıldı.")
        except Exception:  # noqa: BLE001  okuma hatası / zaman aşımı
            self.hata = KameraHatasi("mesgul", "Kameradan görüntü alamadım; başka bir uygulama kullanıyor olabilir.")
        finally:
            if kap is not None:
                try:
                    kap.close()
                except Exception:  # noqa: BLE001
                    pass
            self._birakildi.set()
            self.kapat("hata")  # zaten kapandıysa etkisiz

    def _bekci(self) -> None:
        def uyuyor():
            self.kapat("uyku")
            self._birakildi.wait(1.5)  # ışık bilgisayar uyumadan sönsün
        self._uyku = kilit_uyku.UykuIzle(uyuyor)
        try:
            while not self._kapandi.wait(0.1):
                neden = self.denetle(self._saat())
                if neden is not None:
                    self.kapat(neden)
        finally:
            self._uyku.birak()

    def denetle(self, simdi: float) -> str | None:
        """Duraklama ve boş görüntü durumunu günceller; kamera kapanmalıysa nedenini döndürür."""
        if durum.oyun_modu:
            return "oyun"
        if self._uyku is not None and self._uyku.uyudu_mu():
            return "uyku"
        if kilitli_mi():
            return "kilit"
        if not self.hazir:
            return None
        if konusuyor_mu():
            self.son_etkinlik = simdi
        if simdi - self.son_etkinlik >= SESSIZLIK_SINIRI:
            self.duraklatildi = True
        bos = self.bos_suresi(simdi)
        if bos >= BOS_SINIRI and not self.goruntu_yok:
            self.goruntu_yok = True
            log.info("kamera: görüntü yok")
        elif not bos and self.goruntu_yok:
            self.goruntu_yok = False
            log.info("kamera: görüntü geldi")
        return None

    # ---- kareler
    def goruntu(self):
        """(no, PIL.Image) en son kare; kamera kapalıysa ya da kare yoksa (0, None)."""
        with self._cevrim_kilit:
            with self._yeni:
                no, kare = self._no, self._kare
            if kare is None or not self.acik:
                return 0, None
            if self._cevrilen[0] != no:
                self._cevrilen = (no, kare.to_image())
            return self._cevrilen

    def bos_suresi(self, simdi: float) -> float:
        """Son kare boşsa (siyah/tek renk) ne kadar süredir boş; değilse 0. Kare saniyede en fazla 2 kez çözülür."""
        if simdi >= getattr(self, "_bos_bakis", simdi):
            self._bos_bakis = simdi + 0.5
            _, g = self.goruntu()
            self._bos = g is not None and bos_kare_mi(g)
        if not self._bos:
            self._bos_baslangic = None
            return 0.0
        if self._bos_baslangic is None:
            self._bos_baslangic = simdi
        return simdi - self._bos_baslangic

    def hazir_bekle(self) -> None:
        """İlk kullanılabilir kareyi bekler. Hata: KameraHatasi; bu arada kapatıldıysa KameraIptal."""
        bitis, bos_bitis = time.monotonic() + ACILIS_SINIRI, None
        bakilan = ISINMA_KARESI - 1
        while True:
            with self._yeni:
                self._yeni.wait_for(lambda: not self.acik or self._no > bakilan, max(0.0, bitis - time.monotonic()))
                geldi = self._no > bakilan
                bakilan = max(bakilan, self._no)
            if not self.acik:
                if self.neden == "hata" and self.hata is not None:
                    raise self.hata
                raise KameraIptal()
            simdi = time.monotonic()
            if geldi:
                _, g = self.goruntu()
                if g is not None and not bos_kare_mi(g):
                    self.hazir = True
                    self.etkinlik()
                    return
                bos_bitis = bos_bitis or simdi + BOS_BEKLEME
                if simdi >= bos_bitis:
                    self.kapat("bos")
                    raise KameraHatasi("bos", BOS_KARE_MESAJI)
            if simdi >= bitis:
                self.kapat("hata")
                raise KameraHatasi("diger", "Kameradan zamanında görüntü gelmedi; kamera kapatıldı.")

    def gemini_karesi(self) -> bytes | None:
        """Gemini'ye gidecek son kare (JPEG); kamera kapalıysa, hazır değilse ya da kare boşsa None."""
        if not (self.acik and self.hazir):
            return None
        _, g = self.goruntu()
        if g is None or bos_kare_mi(g):
            return None
        veri = jpeg(g, GONDERIM_BOYUTU, GONDERIM_KALITESI)
        return veri if self.acik else None  # bu arada kapandıysa gönderme

    def gonderildi(self) -> None:
        self.son_gonderim = self._saat()
        self.ulasilamiyor = False

    def durum_kodu(self) -> str:
        """HUD yazısı: "aciliyor" | "goruntu_yok" | "ulasilamiyor" | "duraklatildi" | "klasik" (soruyla gider) |
        "canli" (Gemini şu an kare alıyor) | "bekliyor" (yeniden bağlanıyor)."""
        if not self.hazir:
            return "aciliyor"
        if self.goruntu_yok:
            return "goruntu_yok"
        if self.ulasilamiyor:
            return "ulasilamiyor"
        if not self.canli:
            return "klasik"  # kare yalnız soruyla gider, ses hiç gitmez
        if self.duraklatildi:
            return "duraklatildi"
        taze = self.son_gonderim is not None and self._saat() - self.son_gonderim < 5
        return "canli" if taze else "bekliyor"

    def hud_karesi(self, son: int) -> dict:
        """HUD'un isteği: "son" numaralı kareden yenisi varsa hemen, yoksa en fazla HUD_BEKLEME kadar bekleyip verir."""
        with self._yeni:
            self._yeni.wait_for(lambda: not self.acik or self._no > son, HUD_BEKLEME)
        if not self.acik:
            return {"kapali": True}
        no, g = self.goruntu()
        if g is None or no <= son:
            return {"no": son, "resim": None, "durum": self.durum_kodu()}
        return {"no": no, "resim": veri_url(g, ONIZLEME_BOYUTU, ONIZLEME_KALITESI), "durum": self.durum_kodu()}


_oturum_kilit = threading.Lock()
_oturum: KameraOturumu | None = None


def etkin() -> KameraOturumu | None:
    """Açık kamera oturumu (açılmakta olan dahil); yoksa None."""
    o = _oturum
    return o if o is not None and o.acik else None


def kapat(neden: str = "kullanici", bekle: float = 0.0) -> bool:
    """Açık kamerayı kapatır; kamera açıksa True. bekle: aygıtın bırakılması için en fazla bu kadar beklenir."""
    o = etkin()
    if o is None:
        return False
    sonuc = o.kapat(neden)
    if bekle:
        o.birakildi_bekle(bekle)
    return sonuc


def etkinlik() -> None:
    """Lotus konuşuyor: sessizlik sayacı sıfırlanır (duraklamayı kaldırmaz)."""
    o = etkin()
    if o is not None:
        o.etkinlik()


def surdur() -> None:
    """Kullanıcı konuştu/yazdı: sayaç sıfırlanır, duraklatılmış gönderim sürer."""
    o = etkin()
    if o is not None:
        o.surdur()


def duraklat() -> None:
    """Kullanıcı konuşana kadar gönderim dursun (ör. "Lotus sus")."""
    o = etkin()
    if o is not None:
        o.duraklatildi = True


def ulasilamadi() -> None:
    """Gemini'ye hiçbir yoldan ulaşılamadı: kamera açık kalır, HUD'da yazar; kullanıcı konuşunca yeniden denenir."""
    o = etkin()
    if o is not None:
        o.ulasilamiyor = True


def surdurulecek() -> bool:
    o = etkin()
    return o is not None and o.surdurulecek()


def goruntu_yok() -> bool:
    o = etkin()
    return o is not None and o.goruntu_yok


GORUNTU_YOK_NOTU = "[Kamera açık ama şu an kullanılabilir görüntü yok; görüntü hakkında tahmin yürütme.]"


def hud_karesi(son) -> dict:
    o = etkin()
    if o is None:
        return {"kapali": True}
    try:
        son = int(son)
    except (TypeError, ValueError):
        son = 0
    return o.hud_karesi(son)


def soru_karesi() -> bytes | None:
    """Kullanıcının o anki sorusuyla gidecek son kare. Lotus'un kendi başlattığı turda her zaman None."""
    o = etkin()
    if o is None or kendiliginden_mi():
        return None
    return o.gemini_karesi()


def kamera_ac(arayuz=None, ac=None, listele=None, engel=None, gecerli=None) -> KameraOturumu:
    """Kamerayı açar, ilk kullanılabilir kareyi bekler. gecerli(): isteği yapan sohbet hâlâ açık mı.
    Hata: KameraHatasi (kod + kullanıcıya söylenecek mesaj); açılırken kapatıldıysa KameraIptal."""
    global _oturum
    listele, engel = listele or kameralari_listele, engel or gizlilik_engeli
    if engel():
        raise KameraHatasi("izin", f"Windows'un gizlilik ayarı kamerayı kapatmış. {GIZLILIK_YOLU} bölümünden "
                                   "'Masaüstü uygulamalarının kameraya erişmesine izin ver'i açabilirsin.")
    try:
        kameralar = kamera_sirala(listele())
    except Exception:  # noqa: BLE001
        kameralar = []
    if not kameralar:
        raise KameraHatasi("yok", "Bu bilgisayarda kullanılabilir bir kamera bulamadım.")
    ad = secili_kamera()
    with _oturum_kilit:
        if etkin() is not None:
            raise KameraHatasi("diger", "Kamera zaten açılıyor.")
        if _oturum is not None:
            _oturum.birakildi_bekle(2.0)  # az önce kapatılan aygıt bırakılsın
        if durum.oyun_modu or (gecerli is not None and not gecerli()):
            raise KameraIptal()
        o = KameraOturumu(ad if ad in kameralar else kameralar[0], arayuz, ac)
        o.canli = durum.live_oturumu is not None
        _oturum = o
        o.basla()
    if gecerli is not None and not gecerli():  # sohbet tam bu sırada kapandı
        o.kapat("oturum")
    o.hazir_bekle()
    return o


# "kamerayı kapat", "kamerayı artık kapatır mısın", "kapat şu kamerayı"; "kamerayı kapatma" eşleşmez.
_KAPAT_ISTEGI = re.compile(r"\bkamera\w*(?:\s+\w+){0,2}\s+kapa(?:t(?!ma)\w*)?\b|\bkapat(?!ma)\w*\s+(?:\w+\s+)?kamera")


def kapat_istegi_mi(metin: str | None) -> bool:
    return bool(metin) and bool(_KAPAT_ISTEGI.search(tr_sade(metin)))


# ---------------------------------------------------------------- görüntü (yalnız bellekte)

def jpeg(goruntu, boyut: int, kalite: int) -> bytes:
    """Görüntüyü küçültüp JPEG baytlarına çevirir (yalnız bellekte; diske yazılmaz)."""
    kopya = goruntu.copy()
    kopya.thumbnail((boyut, boyut))
    tampon = io.BytesIO()
    kopya.convert("RGB").save(tampon, "JPEG", quality=kalite)
    return tampon.getvalue()


def veri_url(goruntu, boyut: int = 480, kalite: int = 70) -> str:
    """HUD için data:image/jpeg;base64 adresi. HUD'a giden her metin anahtar maskelemesinden geçer; base64 içinde
    rastgele anahtara benzer bir dizi ("AIza…") çıkarsa görüntü bozulmasın diye kalite bir puan değiştirilip yeniden
    kodlanır (görüntü aynı, baytlar farklı)."""
    from ..anahtarlar import _BENZER
    for k in range(kalite, kalite - 6, -1):
        url = "data:image/jpeg;base64," + base64.b64encode(jpeg(goruntu, boyut, k)).decode()
        if not _BENZER.search(url):
            return url
    return url


def onizleme(goruntu) -> str:
    """Ekran görüntüsünün onay kartındaki ve donmuş kutudaki önizlemesi."""
    return veri_url(goruntu, 480, 70)


SUNUCU_MESAJI = "Gemini sunucusu şu an cevap vermiyor; görüntüye bakamadım. Biraz sonra tekrar sorabilirsin."
YENIDEN_DENEME = 1.0  # sn: geçici sunucu hatasından sonra beklenip bir kez yeniden denenir


def sunucu_hatasi_mi(e: BaseException) -> bool:
    from google.genai import errors
    return isinstance(e, errors.ServerError)


def bir_kez_yeniden_dene(f):
    """f()'i çalıştırır; geçici Gemini sunucu hatasında (5xx) bir kez daha dener. İkincisi de olmazsa fırlatır."""
    try:
        return f()
    except Exception as e:  # noqa: BLE001
        if not sunucu_hatasi_mi(e):
            raise
        log.warning("görme: sunucu hatası, bir kez yeniden deneniyor")
    time.sleep(YENIDEN_DENEME)
    return f()


def gemini_sor(istemci, veri: bytes, soru: str, ne: str) -> str:
    """ne: "ekran görüntüsü" | "kamera görüntüsü"."""
    from google.genai import types
    yanit = bir_kez_yeniden_dene(lambda: istemci.models.generate_content(
        model=config.GEMINI_MODEL,
        contents=[types.Part.from_bytes(data=veri, mime_type="image/jpeg"),
                  f"Kullanıcının sorusu: {soru}\nBu {ne}ne bakarak cevap ver. {KURALLAR}"],
    ))
    return yanit.text or Hata("Görüntüden bir şey çıkaramadım.")


ACTIM = "Açtım."
ZATEN_ACIK = "Bakıyorum."


class BeklemeCevabi(str):
    """Araç sonucu: kullanıcı yalnız kamerayı açtırdı, henüz bir şey sormadı. `soz` dışında bir şey söylenmez: klasik
    modda cevap doğrudan budur (lotus/beyin.py); Live'da model uymayıp anlatırsa sesi çalınmaz (lotus/canli.py)."""
    soz: str = ACTIM


class KareliCevap(str):
    """Araç sonucu + o anki kare: Live'da kare araç yanıtının içinde gider (akıştaki kare ilk cevaba yetişmiyor)."""
    kare: bytes | None = None


# ---------------------------------------------------------------- HUD önizleme kutusu

def kutu(arayuz, tur: str, **k) -> None:
    """HUD önizleme kutusu: "ac" (canlı kamera; kareleri HUD kendisi ister) | "donmus" (ekran) | "kapat"."""
    f = getattr(arayuz, "onizleme", None)
    if f is None:
        return
    try:
        f(tur, **k)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- araçlar

ONAY_BASLIGI = "Kamera açıkken görüntü Google'a gönderilecek. Kamerayı açayım mı?"
ONAY_AYRINTI = ("Kamera sen kapatana kadar açık kalır. Canlı modda saniyede bir kare ve “Lotus” demeden soru "
                "sorabilmen için mikrofon sesin de gider. 30 saniye konuşma olmazsa ikisi de durur; odada konuşma "
                "duyulunca kendiliğinden sürer. Hiçbir şey kaydedilmez.")


def araclar(onay, arayuz=None, ac=None, listele=None, engel=None) -> list:
    """ac / listele / engel: gerçek kamera yerine geçen işlevler (testler)."""
    istemci_ = []  # Gemini istemcisi ilk kullanımda kurulur: anahtarsız deneme modunda hiç kurulmaz

    def istemci():
        if not istemci_:
            from google import genai
            istemci_.append(genai.Client(api_key=config.GEMINI_API_KEY))
        return istemci_[0]

    def cevapla(o: KameraOturumu, soru: str, soz: str = ACTIM) -> str:
        """Kullanıcının o anki cümlesinde soru/görev varsa o anki kareyle cevap: Live'da kareyi modele verir,
        klasikte Gemini'ye sorar. Yalnız açma isteğiyse (ya da belirsizse) kare verilmez, soru beklenir. Kararı
        model değil cümle belirler; modelin yazdığı "soru" parametresine bakılmaz."""
        if not gorev_var_mi(kullanici_istegi()):
            o.etkinlik()
            o.acilis_sozu = None if o.canli else soz
            sonuc = BeklemeCevabi(
                "Kamera açık. Kullanıcı yalnız kameranın açılmasını istedi, henüz bir şey SORMADI. Şimdi SADECE "
                f"'{soz}' de ve sus: gördüğünü anlatma, 'ne göstermek istersin' gibi bir soru sorma, başka bir şey "
                "ekleme. Sonra kullanıcı sorunca, bu aracı yeniden çağırmadan, o andaki EN SON görüntüye bakarak "
                f"cevap ver. {KURALLAR}")
            sonuc.soz = soz
            return sonuc
        veri = o.gemini_karesi()
        if veri is None:
            return Hata(BOS_KARE_MESAJI if o.acik else "Kamera kapandı, görüntüye bakamadım.")
        if o.canli:
            sonuc = KareliCevap("Kamera açık; şu anki kare ekte, sonrakiler canlı geliyor. Kullanıcının sorusunu "
                                "görüntüye bakarak kısaca cevapla. Takip sorularında bu aracı yeniden çağırma, en son "
                                f"görüntüye bak. Sorulmadan görüntüyü yorumlama. {KURALLAR}")
            sonuc.kare = veri
            return sonuc
        try:
            cevap = gemini_sor(istemci(), veri, soru, "kamera görüntüsü")
        except Exception as e:  # noqa: BLE001
            kod = type(e).__name__
            log.warning("kamera: başarısız (%s)", kod)
            return Hata(SUNUCU_MESAJI if sunucu_hatasi_mi(e) else
                        "Görüntüyü inceleyemedim, biraz sonra tekrar dene.")
        o.gonderildi()
        o.etkinlik()
        return cevap

    def kamerayla_bak(soru: str) -> str:
        """Kamerayı açar ve CANLI görmeni sağlar. Kullanıcı yalnız açmanı istediyse ('kamerayı aç', 'kameraya bak')
        açıldıktan sonra yalnız 'Açtım.' de ve sorusunu bekle; bir şey sorduysa yalnız onu cevapla. YALNIZ kullanıcı bu cümlede açıkça
        görmeni istediğinde çağır: 'elimdekine bak', 'kameraya bak', 'kamerayı aç', 'bu ne' (bir şey gösterirken),
        'elimdekini oku', 'nasıl görünüyorum'. Belirsizse ('buna ne dersin') önce ne demek istediğini sor, bakma.
        Kendiliğinden, sohbet arasında 'bir bakayım' diyerek ASLA çağırma. Kamera açıldıktan sonra takip sorularında
        YENİDEN ÇAĞIRMA: görüntü canlı gelir, en son görüntüye göre cevapla. Ekrandaki bir şey soruluyorsa ekrana_bak
        kullan. Kişileri tanımlamaya çalışma (kim olduğu, yaş, ırk, sağlık); nesne, yazı, renk ve ortamı anlat.
        soru: kullanıcının görüntüyle ilgili sorusu; bir şey sormadıysa boş bırak, soru uydurma."""
        if kendiliginden_mi():
            return KENDILIGINDEN
        if durum.oyun_modu:
            return Hata("Oyun modundayken kameraya bakmıyorum. Oyundan çıkınca tekrar sorabilirsin.")
        if not config.GEMINI_API_KEY:
            return Hata("Kameraya bakmak için Gemini anahtarı gerekiyor; ⚙ ayarlarından ekleyebilirsin.")
        o = etkin()
        if o is not None and o.hazir:  # zaten açık (onay bu açılış için verildi)
            return cevapla(o, soru, ZATEN_ACIK)
        sohbet = durum.live_oturumu
        if not sormadan_bakilabilir():
            if onay is None or not onay.iste(ONAY_BASLIGI, ONAY_AYRINTI):
                log.info("kamera: onaylanmadı")
                return RED_MESAJI
        try:
            o = kamera_ac(arayuz, ac, listele, engel, gecerli=lambda: durum.live_oturumu is sohbet)
        except KameraIptal:
            log.info("kamera: iptal")
            return IPTAL_MESAJI
        except KameraHatasi as e:
            kod = e.kod
            log.warning("kamera: başarısız (%s)", kod)
            return Hata(e.mesaj)
        except Exception as e:  # noqa: BLE001  asla çökme
            kapat("hata")
            kod = type(e).__name__
            log.warning("kamera: başarısız (%s)", kod)
            return Hata("Kameraya bakamadım, beklenmeyen bir sorun oldu.")
        log.info("kamera: açıldı")
        return cevapla(o, soru)

    def kamerayi_kapat() -> str:
        """Açık kamerayı kapatır. 'Kamerayı kapat', 'artık bakma', 'bakmayı bırak' denince çağır."""
        return "Kamerayı kapattım." if kapat("kullanici") else "Kamera zaten kapalı."

    def sormadan_bakma_ayari(acik: bool) -> str:
        """'Açıkça istediğimde sormadan bak' ayarı (kamera ve ekran). Sesle AÇILAMAZ: yalnız ⚙ Ayarlar › Görme'den
        açılır. Kullanıcı sesle kapatmak isterse acik=False ile kapatır. acik=True isteğinde ayarlardan açabileceğini
        söyle."""
        if acik:
            return ("Bu ayarı sesle açamıyorum; ⚙ Ayarlar › Görme bölümünden açabilirsin. Şu an "
                    + ("açık." if ayar_acik() else "kapalı: kameraya ya da ekrana bakmadan önce soruyorum."))
        if not ayar_yaz(False) or ayar_acik():  # yazılamadıysa ayar açık kalır: "kapattım" denmez
            return Hata("Ayarı kaydedemedim, hâlâ AÇIK: kamerayı ve ekranı sormadan kullanabilirim. Kullanıcıya "
                        "dürüstçe söyle; ⚙ Ayarlar › Görme'den kapatmasını öner.")
        return "Kapattım: artık kamerayı açmadan ve ekrana bakmadan önce soracağım."

    kamerayla_bak.kendi_onayi = True  # onayı kendisi sorar
    return [kamerayla_bak, kamerayi_kapat, sormadan_bakma_ayari]
