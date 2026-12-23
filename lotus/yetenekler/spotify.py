"""Müzik: şarkı çalma (YouTube'da ilk sonucu doğrudan oynatır), Spotify'da çalan şarkı ve arama.
(Oynat/duraklat/sonraki için medya_kontrol aracı kullanılır.)

Not: Spotify'da bir şarkıyı doğrudan başlatmak Spotify Web API (OAuth + Premium) ister; bu yüzden şarkı
çalma YouTube üzerinden yapılır.
"""
import ctypes
import json
import logging
import os
import re
import threading
import urllib.parse
import webbrowser
from ctypes import wintypes

import httpx
import psutil

from .. import kartlar
from ..onay import RED_MESAJI, Hata
from . import odak

u = ctypes.windll.user32
sekme_log = logging.getLogger("lotus.sekme")
sekme_log.setLevel(logging.INFO)  # kapatma tanısı lotus.log'a yazılsın (sekme başlıkları yazılmaz)


def _spotify_basliklari() -> list:
    pidler = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "spotify.exe"}
    if not pidler:
        return []
    basliklar = []
    geri = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pidler:
            n = u.GetWindowTextLengthW(h)
            if n:
                t = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(h, t, n + 1)
                basliklar.append(t.value)
        return True

    u.EnumWindows(geri(cb), 0)
    return basliklar


def youtube_ilk_video(sorgu: str):
    """YouTube aramasındaki ilk videonun (kimlik, başlık) bilgisini döndürür; bulamazsa None."""
    yanit = httpx.get("https://www.youtube.com/results", params={"search_query": sorgu, "hl": "tr"},
                      headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "tr"},
                      timeout=10, follow_redirects=True)
    # İlk "videoRenderer" bloğu reklam/kanal değil, gerçek video sonucudur
    eslesme = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})".*?"title":\{"runs":\[\{"text":"(.*?)"\}',
                        yanit.text)
    if not eslesme:
        return None
    baslik = eslesme.group(2).encode().decode("unicode_escape").encode("latin-1").decode("utf-8", "replace")
    return eslesme.group(1), baslik


def _saniye(sure: str) -> int:
    """'10:44' / '1:02:03' -> saniye."""
    try:
        s = 0
        for parca in sure.split(":"):
            s = s * 60 + int(parca)
        return s
    except ValueError:
        return 0


def youtube_videolari(sorgu: str, adet: int = 10) -> list:
    """YouTube aramasındaki normal videolar (canlı yayın ve 1 dakikadan kısa Shorts hariç):
    [(kimlik, başlık, süre_saniye)]. Sayfadaki ytInitialData verisi okunur, "Tür: Video" filtresiyle aranır."""
    yanit = httpx.get("https://www.youtube.com/results",
                      params={"search_query": sorgu, "hl": "tr", "sp": "EgIQAQ=="},  # sp: Tür = Video
                      headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "tr"},
                      timeout=10, follow_redirects=True)
    m = re.search(r"var ytInitialData\s*=\s*(\{.*?\});</script>", yanit.text, re.S)
    if not m:
        return []
    sonuc, gorulen = [], set()

    def gez(o):
        if len(sonuc) >= adet:
            return
        if isinstance(o, dict):
            v = o.get("videoRenderer")
            if isinstance(v, dict) and v.get("videoId") not in gorulen:
                kimlik = v["videoId"]
                gorulen.add(kimlik)
                baslik = "".join(r.get("text", "") for r in v.get("title", {}).get("runs", []))
                sure = _saniye((v.get("lengthText") or {}).get("simpleText", ""))
                if baslik and sure >= 60:  # süresi yoksa canlı yayın; 60 sn altı Shorts
                    sonuc.append((kimlik, baslik, sure))
            for x in o.values():
                gez(x)
        elif isinstance(o, list):
            for x in o:
                gez(x)
    try:
        gez(json.loads(m.group(1)))
    except ValueError:
        return []
    return sonuc


def _on_pencere_basligi() -> str:
    from .. import kapilar
    return kapilar.pencere_basligi(u.GetForegroundWindow())  # Discord'un başlığı okunmaz


# ---- Lotus'un açtığı son videoyu kontrol etme (aynı sekmede başka video, duraklat, kapat).
# Güvenlik: tuşlar SADECE öndeki pencerenin başlığında "YouTube" ve o videonun adı varken gönderilir;
# başka bir programa ya da sekmeye yanlışlıkla tuş gitmez.
_son_video = {"baslik": None, "kimlik": None}  # kimlik: Lotus'un açtığı sekmenin UIA RuntimeId'si


def _normal(metin: str) -> str:
    return re.sub(r"\W+", " ", metin).strip().lower()


def _video_basligi_mi(pencere_basligi: str, video: str) -> bool:
    b, ipucu = _normal(pencere_basligi), _normal(video)[:14]
    return "youtube" in b and (not ipucu or ipucu in b)


def _video_onde(video: str) -> bool:
    return _video_basligi_mi(_on_pencere_basligi(), video)


def _video_penceresi(video: str) -> int:
    """Başlığında bu video olan görünür tarayıcı penceresi (videonun sekmesi o pencerede etkinse)."""
    from .. import kapilar
    bulunan = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if u.IsWindowVisible(h) and _video_basligi_mi(kapilar.pencere_basligi(h), video):
            bulunan.append(h)
            return False
        return True
    u.EnumWindows(cb, 0)
    return bulunan[0] if bulunan else 0


def _one_getir(h) -> bool:
    import time
    if u.IsIconic(h):
        u.ShowWindow(h, 9)  # SW_RESTORE
    # Windows, son girdiyi alan işlem değilse öne getirmeyi engeller; zararsız bir Shift basışı bunu aşar
    # (Alt kullanılmaz: tarayıcıda menüyü odaklayıp sonraki tuşları yutabilir).
    u.keybd_event(0x10, 0, 0, 0); u.keybd_event(0x10, 0, 2, 0)
    u.SetForegroundWindow(h)
    time.sleep(0.35)
    return u.GetForegroundWindow() == h


def _son_videoya_git() -> bool:
    """Son açılan videonun penceresini öne getirir; başarılıysa (ve öndeki pencere o videoysa) True."""
    video = _son_video["baslik"]
    if not video:
        return False
    h = _video_penceresi(video)
    return bool(h) and _one_getir(h) and _video_onde(video)


def _tam_ekran_yap(baslik: str) -> None:
    """Video sayfası öne gelince YouTube'un tam ekran kısayolu 'f'ye basar."""
    import time
    import keyboard
    bitis = time.time() + 15
    while time.time() < bitis and not _video_onde(baslik):
        time.sleep(0.4)
    if not _video_onde(baslik):
        return
    time.sleep(3)  # oynatıcı yüklensin
    if _video_onde(baslik):
        keyboard.send("f")


# ---- Tarayıcı sekmeleri (Windows UI Automation ile, sekmeyi öne getirmeden ve tuş göndermeden).
# Sadece Chromium tabanlı tarayıcıların (Chrome, Edge, Brave, Opera, Vivaldi) "... - YouTube" başlıklı sekmeleri.
_TARAYICILAR = {"chrome.exe", "msedge.exe", "brave.exe", "opera.exe", "vivaldi.exe"}
_UIA = {}
_pid_filtresi = None  # testler için: sadece belirli tarayıcı işlemlerine bakmak (None = hepsi)


def _uia():
    if not _UIA:
        import clr
        for ad in ("UIAutomationClient", "UIAutomationTypes"):
            clr.AddReference(f"{ad}, Version=4.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35")
        from System.Windows.Automation import (AutomationElement, ControlType, InvokePattern, PropertyCondition,
                                               SelectionItemPattern, TreeScope, TreeWalker)
        _UIA.update(A=AutomationElement, C=ControlType, I=InvokePattern, P=PropertyCondition, T=TreeScope,
                    SI=SelectionItemPattern, W=TreeWalker)
    return _UIA


# Tarayıcının sekme adının SONUNA eklediği durum ekleri (Chrome ses çalarken "... - YouTube - Ses çalıyor" der).
_DURUM_EKI = re.compile(
    r"(\s+-\s+(((Yüksek\s+)?bellek kullanımı|(High\s+)?memory usage)(\s+-\s+[\d.,]+\s*[KMG]B)?|"
    r"(Ses çalıyor|Sesi kapatıldı|Ses kapatıldı|Sekmenin sesi kapatıldı|Audio playing|Audio muted|Tab muted|"
    r"Kamera|Mikrofon|Camera|Microphone|Yükleniyor|Loading|Kilitlendi|Crashed|Ağ hatası|Network error)[^-]*))+$",
    re.I)


def _sekme_adi(ad: str) -> str:
    """Tarayıcının sekme adına eklediği durum eklerini atar (ses çalıyor, bellek kullanımı vb.)."""
    return _DURUM_EKI.sub("", ad or "").strip()


def _ad_sonu(ad: str) -> str:
    """Tanı kaydı için sekme adının yalnızca tarayıcı eki kısmı (" - YouTube" sonrası); başlık yazılmaz."""
    i = ad.rfind(" - YouTube")
    return ad[i + 3:][:60] if i >= 0 else f"(YouTube ile bitmeyen ad, {len(ad)} karakter)"


def _youtube_mu(ad: str) -> bool:
    """'Başlık - YouTube', ana sayfa 'YouTube' / '(3) YouTube', ya da sonunda bilinmeyen durum ekleri olsa bile
    '... - YouTube - <ek> - <ek>' (ör. tarayıcının yeni bir dilde eklediği 'Yüksek bellek kullanımı - 1,0 GB')."""
    ad = re.sub(r"^\(\d+\+?\)\s*", "", _sekme_adi(ad or ""))  # bildirim sayısı: "(3) ..."
    return bool(re.search(r"(^|\s-\s)YouTube(\s+-\s+.{1,60})?$", ad))


SEKME_OKUMA_DENEMESI = 3  # okurken bir sekme/pencere kapanırsa (ElementNotAvailable) kısa aralıkla yeniden
SEKME_OKUMA_ARASI = 0.15
OKUNAMADI = ("Açık tarayıcı sekmelerini şu an okuyamadım (okurken bir sekme ya da pencere değişti). Biraz sonra "
             "yeniden dene; 'sekme yok' deme.")
# Bu iş parçacığının son tarayici_sekmeleri çağrısı okuma hatasıyla mı bitti ("sekme yok" değil). İş parçacığına
# özel: arka plandaki yeni sekme izleyicisi (_yeni_sekmeyi_kaydet) aracın sonucunu bozamasın.
_okuma = threading.local()


def _gecici_uia_hatasi(e: BaseException) -> bool:
    """Öğe okunurken kaybolduysa (sekme/pencere kapandı): yeniden denemeye değer."""
    return "ElementNotAvailable" in type(e).__name__


def _sekmeleri_oku() -> tuple:
    """(sekmeler, eksik mi): eksik = okunurken kaybolduğu için atlanan pencere/sekme oldu (liste tam olmayabilir)."""
    x = _uia()
    A, C, P, T = x["A"], x["C"], x["P"], x["T"]
    sonuc, eksik = [], False
    for pencere in A.RootElement.FindAll(T.Children, P(A.ClassNameProperty, "Chrome_WidgetWin_1")):
        try:
            pid = pencere.Current.ProcessId
            if psutil.Process(pid).name().lower() not in _TARAYICILAR:
                continue
            if _pid_filtresi is not None and not _pid_filtresi(pid):
                continue
            sekmeler = pencere.FindAll(T.Descendants, P(A.ControlTypeProperty, C.TabItem))
        except psutil.Error:
            continue
        except Exception as e:
            if _gecici_uia_hatasi(e):  # pencere okunurken kapandı (ya da geçici hata): o pencere atlanır
                eksik = True
                continue
            raise
        for sekme in sekmeler:
            try:
                ad = sekme.Current.Name
            except Exception as e:
                if _gecici_uia_hatasi(e):  # sekme okunurken kapandı: listede yok
                    eksik = True
                    continue
                raise
            sonuc.append((_sekme_adi(ad), sekme))
    return sonuc, eksik


def tarayici_sekmeleri() -> list:
    """Açık Chromium tarayıcılarındaki TÜM sekmeler: [(başlık, UIA sekme öğesi)]. Okunamazsa boş liste
    (okuma_hatasi() True olur; çağıran "sekme yok" yerine OKUNAMADI der)."""
    import time
    for deneme in range(SEKME_OKUMA_DENEMESI):
        try:
            sonuc, eksik = _sekmeleri_oku()
            if eksik and deneme < SEKME_OKUMA_DENEMESI - 1:  # bir öğe okunurken kayboldu: tam listeyi yeniden dene
                time.sleep(SEKME_OKUMA_ARASI)
                continue
            _okuma.hata = eksik  # son denemede de eksikse: bulunamayan sekme için "yok" denmesin
            return sonuc
        except Exception as e:
            if _gecici_uia_hatasi(e) and deneme < SEKME_OKUMA_DENEMESI - 1:
                time.sleep(SEKME_OKUMA_ARASI)
                continue
            if _gecici_uia_hatasi(e):
                logging.warning("Tarayıcı sekmeleri okunamadı (yeniden denemelerde de öğe kayboldu)")
            else:
                logging.exception("Tarayıcı sekmeleri okunamadı")
            _okuma.hata = True
            return []
    return []


def okuma_hatasi() -> bool:
    """Bu iş parçacığındaki son tarayici_sekmeleri okuması eksik ya da hatalı mıydı."""
    return bool(getattr(_okuma, "hata", False))


def youtube_sekmeleri() -> list:
    """Açık tarayıcılardaki YouTube sekmeleri (kimin açtığına bakılmaz): [(başlık, UIA sekme öğesi)]."""
    return [(ad, s) for ad, s in tarayici_sekmeleri() if _youtube_mu(ad)]


def _kapat_dugmesi(sekme):
    """Sekmenin kapat düğmesi; her çağrıda sekme öğesinden YENİDEN aranır (tarayıcı sekme seçilince düğmeyi yeniden
    oluşturabilir). Ses çalan sekmedeki "Sekmenin sesini kapat" düğmesi seçilmez."""
    x = _uia()
    A, C, P, T = x["A"], x["C"], x["P"], x["T"]
    adaylar = [d for d in sekme.FindAll(T.Descendants, P(A.ControlTypeProperty, C.Button))
               if d.GetCurrentPropertyValue(A.IsInvokePatternAvailableProperty)]
    sesli = re.compile(r"ses|sound|audio|mute", re.I)
    for d in adaylar:
        ad = d.Current.Name or ""
        if re.search(r"kapat|close", ad, re.I) and not sesli.search(ad):
            return d
    adaylar = [d for d in adaylar if not sesli.search(d.Current.Name or "")]
    return adaylar[-1] if adaylar else None  # adı okunamazsa: kapat düğmesi sekmenin son düğmesidir


def _etkin_mi(dugme) -> bool:
    return bool(dugme.GetCurrentPropertyValue(_uia()["A"].IsEnabledProperty))


def _bas(dugme) -> None:
    dugme.GetCurrentPattern(_uia()["I"].Pattern).Invoke()


def _sec(sekme) -> None:
    """Sekmeyi etkin sekme yapar (tuş göndermez, pencereyi öne getirmez)."""
    sekme.GetCurrentPattern(_uia()["SI"].Pattern).Select()


def _sekme_penceresi(sekme) -> int:
    """Sekmenin bulunduğu tarayıcı üst penceresi (hwnd); bulunamazsa ya da tarayıcı penceresi değilse 0."""
    try:
        w, e = _uia()["W"].RawViewWalker, sekme
        for _ in range(60):
            e = w.GetParent(e)
            if e is None:
                return 0
            h = int(e.Current.NativeWindowHandle)
            if h:
                kok = u.GetAncestor(h, 2)  # GA_ROOT
                return kok if kok in _tarayici_pencereleri() else 0
    except Exception as e:
        sekme_log.warning("[sekme] sekmenin penceresi bulunamadı: %s", type(e).__name__)
    return 0


_TARAYICI_ADLARI = {"chrome.exe": "Chrome", "msedge.exe": "Edge", "brave.exe": "Brave", "opera.exe": "Opera",
                    "vivaldi.exe": "Vivaldi"}


def _tarayici_adi(sekme) -> str:
    try:
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(_sekme_penceresi(sekme), ctypes.byref(pid))
        return _TARAYICI_ADLARI.get(psutil.Process(pid.value).name().lower(), "Tarayıcı")
    except Exception:
        return "Tarayıcı"


def _secili_mi(sekme) -> bool:
    try:
        return bool(sekme.GetCurrentPropertyValue(_uia()["SI"].IsSelectedProperty))
    except Exception:
        return False


def _kimlik(sekme):
    """Sekmenin UIA RuntimeId'si: sekme açık kaldıkça (başlık, video, otomatik oynatma değişse de) aynı kalır."""
    try:
        return tuple(sekme.GetRuntimeId())
    except Exception:
        return None


class Kapatma:
    """Bir sekmeyi kapatma denemesinin sonucu. yol: dugme / secip_yeniden / ctrl_w. neden (başarısızsa):
    devre_disi, dugme_yok, secilemedi, one_gelmedi, hata."""

    def __init__(self, tamam: bool, yol: str = "", neden: str = ""):
        self.tamam, self.yol, self.neden = tamam, yol, neden

    def __bool__(self) -> bool:
        return self.tamam

    def __repr__(self) -> str:
        return f"Kapatma({self.tamam}, {self.yol!r}, {self.neden!r})"


YENIDEN_BUL = 4  # seçtikten sonra kapat düğmesini kaç kez yeniden arasın (~150 ms aralıkla)


def _dugmeye_bas(sekme) -> str:
    """Kapat düğmesini (yeniden) bulup etkinse basar. Döner: "" (basıldı), "devre_disi", "dugme_yok", "hata"."""
    try:
        d = _kapat_dugmesi(sekme)
        if d is None:
            return "dugme_yok"
        if not _etkin_mi(d):
            return "devre_disi"
        _bas(d)
        return ""
    except Exception as e:
        sekme_log.warning("[sekme] kapat düğmesi: %s", type(e).__name__)
        return "devre_disi" if "NotEnabled" in type(e).__name__ else "hata"


def _sekme_kapat(sekme, son_care: bool = False) -> Kapatma:
    """Sekmeyi kapatır; tuş göndermeden ve pencereyi öne getirmeden denenir:
    a) kapat düğmesi etkinse bas; b) değilse (çok sekme açıkken tarayıcı daralan sekmelerde yalnız etkin sekmenin
    düğmesini etkin tutar) sekmeyi seç, kısa aralıklarla düğmeyi YENİDEN bulup etkinse bas.
    c) son_care (yalnız kullanıcı açıkça kapatmak istediğinde): sekme etkin ve tarayıcı penceresi gerçekten öndeyken
    Ctrl+W; pencere öne gelmezse tuş gönderilmez. Sonra kullanıcının önceki penceresi öne alınır."""
    import time
    neden = _dugmeye_bas(sekme)
    if not neden:
        return Kapatma(True, "dugme")
    try:
        _sec(sekme)
    except Exception as e:
        sekme_log.warning("[sekme] sekme seçilemedi: %s", type(e).__name__)
    for _ in range(YENIDEN_BUL):
        time.sleep(0.15)
        neden = _dugmeye_bas(sekme)
        if not neden:
            return Kapatma(True, "secip_yeniden")
    sekme_log.warning("[sekme] seçtikten sonra da düğmeye basılamadı: %s (sekme etkin=%s)", neden, _secili_mi(sekme))
    if not son_care:
        return Kapatma(False, neden=neden)
    return _ctrl_w_ile_kapat(sekme, neden)


def _ctrl_w_ile_kapat(sekme, neden: str) -> Kapatma:
    """Son çare: tarayıcı penceresi öndeyken ve hedef sekme etkin sekmeyken Ctrl+W (yalnız o sekme kapanır)."""
    import time
    import keyboard
    h = _sekme_penceresi(sekme)
    if not h:
        return Kapatma(False, neden=neden)
    if not _secili_mi(sekme):
        try:
            _sec(sekme)
            time.sleep(0.2)
        except Exception:
            pass
        if not _secili_mi(sekme):
            return Kapatma(False, neden="secilemedi")
    onceki = u.GetForegroundWindow()
    if not _one_getir(h) or u.GetForegroundWindow() != h:
        return Kapatma(False, neden="one_gelmedi")
    if not _secili_mi(sekme) or u.GetForegroundWindow() != h:  # tuştan hemen önce bir kez daha
        return Kapatma(False, neden="secilemedi")
    keyboard.send("ctrl+w")
    time.sleep(0.3)
    if onceki and onceki != h:
        _one_getir(onceki)  # kullanıcının çalıştığı pencereye geri dön
    return Kapatma(True, "ctrl_w")


def _tarayici_pencereleri() -> list:
    """Görünür tarayıcı üst pencereleri (hwnd)."""
    bulunan = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if u.IsWindowVisible(h):
            sinif = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(h, sinif, 64)
            if sinif.value == "Chrome_WidgetWin_1":
                pid = wintypes.DWORD()
                u.GetWindowThreadProcessId(h, ctypes.byref(pid))
                try:
                    if (psutil.Process(pid.value).name().lower() in _TARAYICILAR
                            and (_pid_filtresi is None or _pid_filtresi(pid.value))):
                        bulunan.append(h)
                except psutil.Error:
                    pass
        return True
    u.EnumWindows(cb, 0)
    return bulunan


def _tam_ekran_mi(h) -> bool:
    from ..arayuz import _MONITORINFO
    r = wintypes.RECT()
    u.GetWindowRect(h, ctypes.byref(r))
    u.MonitorFromWindow.restype = wintypes.HMONITOR
    bilgi = _MONITORINFO(cbSize=ctypes.sizeof(_MONITORINFO))
    u.GetMonitorInfoW(u.MonitorFromWindow(h, 2), ctypes.byref(bilgi))
    m = bilgi.rcMonitor
    return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom


def _tam_ekrandan_cikar() -> int:
    """Tam ekrandaki tarayıcı pencerelerini normal görünüme döndürür (tam ekranda sekme şeridi gizlenir ve sekmeler
    kapatılamaz). Önce Esc (video tam ekranı), olmazsa F11 (tarayıcı tam ekranı). Tuş SADECE o tarayıcı penceresi
    öndeyken gönderilir."""
    import time
    import keyboard
    say = 0
    for h in _tarayici_pencereleri():
        # Büyütülmüş (maksimize) pencere tam ekran değildir; ona F11 basmak onu tam ekran yapardı
        if u.IsZoomed(h) or not _tam_ekran_mi(h) or not _one_getir(h):
            continue
        for tus in ("esc", "f11"):
            if u.GetForegroundWindow() != h or u.IsZoomed(h):
                break
            keyboard.send(tus)
            time.sleep(0.8)
            if not _tam_ekran_mi(h):
                say += 1
                break
    return say


def _sekmeleri_hazirla() -> list:
    """Kapatmadan önce: tam ekrandaki tarayıcıyı normal görünüme döndürür, sonra sekmeleri listeler."""
    import time
    if _tam_ekrandan_cikar():
        time.sleep(0.4)
    return tarayici_sekmeleri()


_son_kapatmalar = []  # son _sekmeleri_kapat çağrısındaki Kapatma sonuçları (araç cevabında nedeni söylemek için)


def _sekmeleri_kapat(hedef: list, tum_sekmeler: list, son_care: bool = False) -> int:
    """hedef sekmeleri kapatır; kullanıcının baktığı sekme kapanmadıysa sonunda ona geri döner.
    son_care: kullanıcı bu sekmeleri açıkça kapatmak istedi (gerekirse Ctrl+W, bkz. _sekme_kapat)."""
    import time
    hedef_id = {id(s) for _, s in hedef}
    etkinler = [s for _, s in tum_sekmeler if id(s) not in hedef_id and _secili_mi(s)]
    say = 0
    _son_kapatmalar.clear()
    for _, s in hedef:
        hedef_etkindi = _secili_mi(s)
        sonuc = _sekme_kapat(s, son_care=son_care)
        if not isinstance(sonuc, Kapatma):
            sonuc = Kapatma(bool(sonuc), "dugme" if sonuc else "", "" if sonuc else "hata")
        _son_kapatmalar.append(sonuc)
        sekme_log.info("[sekme] kapatma: yol=%s | neden=%s | hedef etkin sekmeydi=%s | önceki etkin sekme=%d",
                       sonuc.yol or "-", sonuc.neden or "-", hedef_etkindi, len(etkinler))
        if sonuc:
            say += 1
            time.sleep(0.15)
    for s in etkinler:  # yedek yol başka sekmeyi etkin yaptıysa eski sekmeye dön
        try:
            if not _secili_mi(s):
                _sec(s)
        except Exception:
            pass
    return say


def youtube_sekmelerini_kapat(sadece: str | None = None) -> int:
    """YouTube sekmelerini kapatır (sadece verilirse yalnızca o videonun sekmesini). Kapatılan sayıyı döndürür."""
    tum = _sekmeleri_hazirla()
    hedef = [(ad, s) for ad, s in tum if _youtube_mu(ad) and (not sadece or _video_basligi_mi(ad, sadece))]
    kapanan = _sekmeleri_kapat(hedef, tum, son_care=True) if hedef else 0
    # Tanı kaydı (sekme adları yazılmaz, sadece sayılar)
    import time
    time.sleep(0.5)
    pencereler = _tarayici_pencereleri()
    sekme_log.info("[sekme] pencere=%d (tam ekran=%s, büyük=%s) | sekme=%d | 'YouTube' geçen=%d | hedef=%d | "
                    "kapanan=%d | sonra kalan YouTube=%d | iş parçacığı=%s", len(pencereler),
                    [_tam_ekran_mi(h) for h in pencereler], [bool(u.IsZoomed(h)) for h in pencereler], len(tum),
                    sum("youtube" in ad.lower() for ad, _ in tum), len(hedef), kapanan, len(youtube_sekmeleri()),
                    __import__("threading").current_thread().name)
    for ad, _ in tum:
        if "youtube" in ad.lower() and not _youtube_mu(ad):
            sekme_log.warning("[sekme] eşleşmeyen YouTube adı sonu: %r", _ad_sonu(ad))
    return kapanan


def _yeni_sekmeyi_kaydet(once: set, baslik: str, sure: float = 12.0, aralik: float = 0.5) -> None:
    """Lotus'un az önce açtığı sekmeyi bulur ve kimliğini kaydeder (sonra başlığı değişse de tanınsın).
    once: açmadan önceki sekme kimlikleri. Birden çok yeni sekme varsa YouTube / video başlığı olanı seçilir."""
    import time
    bitis = time.monotonic() + sure
    while time.monotonic() < bitis:
        if _son_video["baslik"] != baslik:  # bu arada başka video açıldı
            return
        yeni = [(ad, s) for ad, s in tarayici_sekmeleri() if _kimlik(s) is not None and _kimlik(s) not in once]
        if len(yeni) > 1:
            yeni = [(ad, s) for ad, s in yeni if _youtube_mu(ad)] or yeni
            yeni = [(ad, s) for ad, s in yeni if _video_basligi_mi(ad, baslik)] or yeni
        if len(yeni) == 1:
            _son_video["kimlik"] = _kimlik(yeni[0][1])
            sekme_log.info("[sekme] Lotus'un açtığı video sekmesi kaydedildi")
            return
        time.sleep(aralik)
    sekme_log.warning("[sekme] açılan video sekmesi bulunamadı (yeni sekme yok ya da tarayıcı Chromium değil); "
                      "kapatırken başlığa bakılacak")


def _hedef_video_sekmesi(tum: list) -> tuple:
    """'Videoyu kapat' için kapatılacak sekme: (liste, yol). Sırayla: Lotus'un açtığı sekmenin kimliği, açtığı
    videonun başlığı (tek eşleşme), tek açık YouTube sekmesi. Birden çok aday varsa hiçbiri ('belirsiz'):
    kullanıcının kendi YouTube sekmeleri tahminle kapatılmaz."""
    kimlik = _son_video.get("kimlik")
    if kimlik:
        bulunan = [(ad, s) for ad, s in tum if _kimlik(s) == kimlik]
        if bulunan:
            return bulunan[:1], "kimlik"
    youtube = [(ad, s) for ad, s in tum if _youtube_mu(ad)]
    if _son_video.get("baslik"):
        eslesen = [(ad, s) for ad, s in youtube if _video_basligi_mi(ad, _son_video["baslik"])]
        if len(eslesen) == 1:
            return eslesen, "baslik"
    if len(youtube) == 1:
        return youtube, "tek"
    return [], ("belirsiz" if youtube else "yok")


def _hala_acik(hedef: list) -> list:
    """Kapatılan sekmelerden hâlâ açık olanlar (kimliğe göre; kimlik okunamazsa adına göre)."""
    import time
    time.sleep(0.4)
    simdi = tarayici_sekmeleri()
    kimlikler = {_kimlik(s) for _, s in simdi} - {None}
    adlar = [ad for ad, _ in simdi]
    return [(ad, s) for ad, s in hedef if (_kimlik(s) in kimlikler if _kimlik(s) else ad in adlar)]


def lotus_videosunu_kapat() -> tuple:
    """Lotus'un açtığı video sekmesini kapatır (tam ekrandaysa önce çıkar). (başarılı mı, modele açıklama)."""
    tum = _sekmeleri_hazirla()
    hedef, yol = _hedef_video_sekmesi(tum)
    youtube_gecen = sum("youtube" in ad.lower() for ad, _ in tum)
    sekme_log.info("[sekme] video kapat: sekme=%d | 'YouTube' geçen=%d | tanınan YouTube=%d | yol=%s | "
                   "kayıtlı kimlik=%s", len(tum), youtube_gecen, sum(_youtube_mu(ad) for ad, _ in tum), yol,
                   bool(_son_video.get("kimlik")))
    if not hedef:
        if yol == "belirsiz":
            n = sum(_youtube_mu(ad) for ad, _ in tum)
            return False, (f"{n} YouTube sekmesi açık ve hangisinin benim açtığım video olduğunu bilemedim; HİÇBİRİNİ "
                           "kapatmadım. Kullanıcıya hangisini kapatayım ya da hepsini mi diye sor; 'kapattım' deme.")
        if youtube_gecen:
            for ad, _ in tum:
                if "youtube" in ad.lower():
                    sekme_log.warning("[sekme] eşleşmeyen YouTube adı sonu: %r", _ad_sonu(ad))
            return False, ("Başlığında YouTube geçen bir sekme var ama video sekmesi olarak tanıyamadım; kapatmadım. "
                           "Kullanıcıya dürüstçe söyle, 'kapattım' deme.")
        if not tum:
            if okuma_hatasi():
                return False, OKUNAMADI + " Videoyu kapatamadım; 'kapattım' deme."
            return False, ("Açık tarayıcı sekmelerini okuyamadım (tarayıcı kapalı ya da Chrome/Edge gibi Chromium "
                           "tabanlı değil); videoyu kapatamadım. 'Kapattım' deme.")
        if okuma_hatasi():
            return False, OKUNAMADI + " Videoyu kapatamadım; 'kapattım' deme."
        return False, "Açık bir YouTube sekmesi yok; video zaten kapalı görünüyor."
    kapanan = _sekmeleri_kapat(hedef, tum, son_care=True)
    kalan = _hala_acik(hedef)
    sekme_log.info("[sekme] video kapat: kapat düğmesi=%d | sonra hâlâ açık=%d", kapanan, len(kalan))
    if kalan:
        return False, ("Video sekmesini buldum ama " + kapatamama_nedeni(hedef[0][1]) + "; kapatamadım. "
                       "Kullanıcıya bu nedeni olduğu gibi söyle, başka neden uydurma, 'kapattım' deme.")
    _son_video.update(baslik=None, kimlik=None)
    return True, "Video sekmesi kapatıldı (doğrulandı: sekme artık açık değil)."


def kapatamama_nedeni(sekme) -> str:
    """Son kapatma denemesinin nedeni, kullanıcıya söylenecek gibi (ör. "Chrome kapat düğmesini devre dışı bıraktı")."""
    son = _son_kapatmalar[-1] if _son_kapatmalar else Kapatma(False, neden="hata")
    t = _tarayici_adi(sekme)
    if son.tamam:  # düğmeye basıldı / Ctrl+W gönderildi ama sekme kapanmadı
        return f"{'Ctrl+W gönderdim' if son.yol == 'ctrl_w' else 'kapat düğmesine bastım'} ve sekme hâlâ açık"
    return {
        "devre_disi": f"{t} kapat düğmesini devre dışı bıraktı (çok sekme açık, sekme daralmış)",
        "dugme_yok": f"{t} sekmesinde kapat düğmesini bulamadım",
        "secilemedi": f"{t} kapat düğmesini devre dışı bıraktı ve sekmeyi etkin sekme yapamadım",
        "one_gelmedi": f"{t} kapat düğmesini devre dışı bıraktı (çok sekme açık) ve {t} penceresini öne "
                       "getiremediğim için Ctrl+W ile de kapatamadım",
    }.get(son.neden, f"{t} sekmeyi kapatırken bir hata oluştu")


def _videoyu_ac(url: str, baslik: str) -> str:
    """Lotus'un önceki video sekmesini kapatır (kullanıcının kendi YouTube sekmelerine dokunmaz), sonra yeni videoyu
    açar ve açılan sekmeyi arka planda tanıyıp kaydeder."""
    import threading
    nasil = "önceki video sekmesi yoktu"
    if _son_video.get("kimlik"):
        tum = tarayici_sekmeleri()
        onceki = [(ad, s) for ad, s in tum if _kimlik(s) == _son_video["kimlik"]]
        if onceki and _sekmeleri_kapat(onceki, tum):
            nasil = "önceki video sekmesi kapatıldı"
    once = {_kimlik(s) for _, s in tarayici_sekmeleri()} - {None}
    _son_video.update(baslik=baslik, kimlik=None)
    from .. import kapilar
    if not kapilar.guvenli_adres_mi(url):
        return "açılmadı (adres http(s) değil)"
    webbrowser.open(url)
    threading.Thread(target=_yeni_sekmeyi_kaydet, args=(once, baslik), daemon=True, name="video-sekmesi").start()
    return nasil


def _kucuk(metin: str) -> str:
    return metin.replace("I", "ı").replace("İ", "i").lower()


# ---- Spotify (1.4.0 adım 12): yerel denetim, Web API YOK. Çalan şarkı ve oynat/duraklat/sonraki/önceki Windows medya
# denetimiyle (SMTC) yalnız Spotify'ın oturumuna gider; SMTC yoksa Spotify'ın penceresine hedefli WM_APPCOMMAND.
# Karışık/tekrar/beğen Spotify'ın kendi kısayollarıyla (odak.kisayol: tuştan önce öndeki pencere yeniden denetlenir).
SPOTIFY_ISLEMLERI = frozenset({"spotify.exe"})
WM_APPCOMMAND = 0x0319
APPCOMMAND = {"oynat_duraklat": 14, "sonraki": 11, "onceki": 12, "oynat": 46, "duraklat": 47}
KOMUT_METNI = {"oynat_duraklat": "Spotify'da oynat/duraklat yapıldı.", "oynat": "Spotify'a oynat komutu gönderildi.",
               "duraklat": "Spotify duraklatıldı.", "sonraki": "Spotify'da sonraki şarkıya geçildi.",
               "onceki": "Spotify'da önceki şarkıya dönüldü."}
# Spotify'ın Windows kısayolları (support.spotify.com, Keyboard shortcuts): Ctrl+S, Ctrl+R, Alt+Shift+B
AYAR_TUSLARI = {"karisik": (0x11, 0x53), "tekrar": (0x11, 0x52), "begen": (0x12, 0x10, 0x42)}
URI_TURLERI = {"track": "şarkı", "album": "albüm", "artist": "sanatçı", "playlist": "çalma listesi",
               "show": "podcast", "episode": "bölüm"}
_URI = re.compile(r"spotify:(" + "|".join(URI_TURLERI) + r"):([0-9A-Za-z]{22})")


def spotify_uri(adres: str) -> tuple[str | None, str | None]:
    """spotify:<tür>:<22 karakter> ya da open.spotify.com/<tür>/<kimlik> linki -> (URI, None) ya da (None, neden)."""
    metin = str(adres or "").strip()
    if _URI.fullmatch(metin):
        return metin, None
    if re.match(r"(?i)^https?://", metin):
        parca = urllib.parse.urlsplit(metin)
        host = (parca.hostname or "").lower()
        if host in ("spotify.link", "spoti.fi"):
            return None, "Kısaltılmış Spotify linkini açmıyorum; uygulamadaki 'Paylaş › Linki kopyala' ile tam linki ver."
        if host == "open.spotify.com" and parca.scheme.lower() == "https":
            yol = [p for p in parca.path.split("/") if p]
            if yol and re.fullmatch(r"intl-[a-z]{2}(-[a-z]{2})?|embed", yol[0], re.I):
                yol = yol[1:]
            if len(yol) == 2 and _URI.fullmatch(f"spotify:{yol[0]}:{yol[1]}"):
                return f"spotify:{yol[0]}:{yol[1]}", None
    return None, ("Yalnız Spotify şarkı, albüm, sanatçı, çalma listesi ve podcast adreslerini açarım "
                  "(spotify:playlist:… ya da open.spotify.com/playlist/… biçiminde).")


def _uri_ac(uri: str) -> None:
    if not _URI.fullmatch(str(uri)):  # ikinci kat: başka hiçbir şey açılmaz
        raise ValueError("Spotify adresi değil")
    os.startfile(uri)


def _spotify_calisiyor() -> bool:
    try:
        return any((p.info.get("name") or "").lower() in SPOTIFY_ISLEMLERI for p in psutil.process_iter(["name"]))
    except psutil.Error:
        return False


def _uygulama_komutu(h, kod: int) -> None:
    u.PostMessageW(h, WM_APPCOMMAND, h, kod << 16)


def _bekle(sure: float) -> None:
    import time
    time.sleep(sure)


def _smtc_durumu():
    """Spotify'ın SMTC durumu; SMTC kullanılamıyorsa False, Spotify oturumu yoksa None."""
    from . import medya
    try:
        return medya.SAGLAYICI.durum(medya.spotify_mu)
    except medya.MedyaYok:
        return False


def araclar(onay=None) -> list:
    def sekmeleri_listele() -> str:
        """Tarayıcıda (Chrome, Edge, Brave, Opera, Vivaldi) açık olan sekmelerin başlıklarını söyler
        ('hangi sekmeler açık'). Bir sekmeyi kapatmadan önce adını bilmiyorsan bunu kullan."""
        sekmeler = tarayici_sekmeleri()
        if not sekmeler:
            if okuma_hatasi():
                return Hata(OKUNAMADI)
            return "Açık tarayıcı sekmesi bulunamadı (ya da tarayıcı Chromium tabanlı değil)."
        return f"{len(sekmeler)} sekme açık:\n" + "\n".join(f"- {ad}" for ad, _ in sekmeler)

    def sekme_kapat(arama: str, hepsi: bool) -> str:
        """Tarayıcı sekmelerini başlığına göre kapatır; sekmeyi öne getirmez, tarayıcının geri kalanına dokunmaz.
        Kimin açtığına bakılmaz (Lotus'un açmadıkları da kapanır).
        arama: başlıkta geçen kelime (ör. 'YouTube', 'Instagram', 'Hogwarts'). 'Tüm sekmeleri kapat' için boş bırak.
        hepsi: arama boşsa True = tarayıcıdaki TÜM sekmeler (kullanıcıdan onay istenir).
        Kapatılan sekme tarayıcıda Ctrl+Shift+T ile geri açılabilir."""
        a = _kucuk(arama.strip())
        if not a and not hepsi:
            return Hata("Hangi sekmeleri kapatacağımı söyle (başlıkta geçen bir kelime) ya da hepsi=True.")
        sekmeler = _sekmeleri_hazirla()
        hedef = [(ad, s) for ad, s in sekmeler if not a or a in _kucuk(ad)]
        if not hedef:
            if okuma_hatasi():  # liste eksik ya da okunamadı: "yok" demek yanlış olabilir
                return Hata(OKUNAMADI)
            return Hata(f"Başlığında '{arama}' geçen açık sekme yok.")
        # Çok sayıda sekme ya da tüm tarayıcı: önce sor (form/yazı kaybolabilir)
        if (not a or len(hedef) > 3) and onay is not None:
            liste = "\n".join(f"• {ad}" for ad, _ in hedef[:15]) + ("\n…" if len(hedef) > 15 else "")
            if not onay.iste(f"{len(hedef)} sekme kapatılsın mı?", liste):
                return RED_MESAJI
        _sekmeleri_kapat(hedef, sekmeler, son_care=True)
        kalan = _hala_acik(hedef)  # kapandığı doğrulanmadan "kapatıldı" denmez
        kapanan = [(ad, x) for ad, x in hedef if all(x is not k for _, k in kalan)]
        if not kapanan:
            return Hata("Sekmeleri buldum ama " + kapatamama_nedeni(kalan[0][1]) + "; kapatamadım. Bu nedeni "
                        "olduğu gibi söyle, başka neden uydurma.")
        metin = f"{len(kapanan)}/{len(hedef)} sekme kapatıldı: " + ", ".join(ad[:50] for ad, _ in kapanan)
        if kalan:
            metin += (f". {len(kalan)} sekmeyi kapatamadım (" + kapatamama_nedeni(kalan[0][1])
                      + "); bunu da söyle.")
        return metin

    def video_oynat(sorgu: str, rastgele: bool, tam_ekran: bool) -> str:
        """Bir videoyu HEMEN oynatır (arama sayfası değil, videonun kendisi): YouTube'da arar ve videoyu tarayıcıda
        açar. Kullanıcı 'şu videoyu aç/oynat/izlet', 'komik kedi videosu aç' dediğinde kullan.
        sorgu: videonun konusu (ör. 'black cat funny moments'). Kullanıcı konu söylemeden 'rastgele güzel bir video
        aç' derse, hafızadaki ilgi alanlarına göre kendin bir konu seç.
        rastgele: kullanıcı 'rastgele' derse ya da konu sen seçtiysen True (en iyi sonuçlardan biri seçilir).
        tam_ekran: kullanıcı 'tam ekran' derse ya da 'elimi kıpırdatmadan / rahatça izlemek istiyorum' gibi bir şey
        söylerse True.
        Lotus'un önceden açtığı video sekmesi otomatik kapatılır (kullanıcının kendi YouTube sekmeleri kalır);
        'bundan sıkıldım, başka video aç' denince doğrudan bunu çağır, ayrıca durdurmaya/kapatmaya gerek yok.
        Video için ASLA pencere_kapat kullanma."""
        import random
        try:
            videolar = youtube_videolari(sorgu)
        except httpx.HTTPError as e:
            return Hata(f"YouTube'a ulaşılamadı: {e}")
        if not videolar:
            return Hata("Oynatılacak video bulunamadı. Arama sayfası AÇILMADI; başka bir konu dene.")
        kimlik, baslik, _ = random.choice(videolar[:8]) if rastgele else videolar[0]
        url = f"https://www.youtube.com/watch?v={kimlik}"
        nasil = _videoyu_ac(url, baslik)
        kartlar.goster("sarki", baslik=baslik, kaynak="YouTube", url=url,
                       kapak=f"https://i.ytimg.com/vi/{kimlik}/mqdefault.jpg")
        if tam_ekran:
            import threading
            threading.Thread(target=_tam_ekran_yap, args=(baslik,), daemon=True).start()
        return f"Video oynatılıyor ({nasil}): {baslik}" + (" (tam ekran yapılacak)" if tam_ekran else "")

    def video_duraklat() -> str:
        """Lotus'un açtığı YouTube videosunu duraklatır ya da kaldığı yerden devam ettirir ('videoyu durdur',
        'devam ettir'). Başka bir video açmak için bunu çağırmana gerek yok, doğrudan video_oynat kullan."""
        import keyboard
        if _son_videoya_git():
            keyboard.send("k")  # YouTube oynat/duraklat kısayolu
            # başlık dönmez: videoyu yükleyen yazar (dış metin) ve bu araç oturumu kirletmez
            return "Video duraklatıldı/devam ettirildi."
        from ..araclar import VK_MEDYA, _tus_bas
        _tus_bas(VK_MEDYA["oynat_duraklat"])  # video sekmesi bulunamadı: genel medya tuşu
        return "Videonun sekmesi bulunamadı; genel oynat/duraklat medya tuşu gönderildi."

    def video_kapat(hepsi: bool) -> str:
        """YouTube video sekmesini kapatır ('videoyu kapat', 'YouTube'u kapat'); tam ekrandaysa önce çıkar.
        Tarayıcının diğer sekmelerine dokunmaz. (pencere_kapat tüm tarayıcıyı kapatır, video için onu kullanma.)
        hepsi: kullanıcı açıkça 'tüm/bütün YouTube sekmelerini' derse True; yoksa False: senin açtığın video
        (başlığı değişmiş olsa da), o yoksa tek açık YouTube sekmesi. Sonuç 'kapatıldı' demiyorsa kapatmadın."""
        if hepsi:
            kapanan = youtube_sekmelerini_kapat()
            kalan = youtube_sekmeleri()
            _son_video.update(baslik=None, kimlik=None)
            if kalan:
                return Hata(f"{kapanan} YouTube sekmesi kapatıldı ama {len(kalan)} tanesini KAPATAMADIM; "
                            "kullanıcıya dürüstçe söyle.")
            if not kapanan:
                return Hata("Kapatılacak YouTube sekmesi bulamadım (açık değil ya da tanıyamadım); 'kapattım' deme.")
            return f"{kapanan} YouTube sekmesi kapatıldı (doğrulandı)."
        basarili, aciklama = lotus_videosunu_kapat()
        return aciklama if basarili else Hata(aciklama)

    def sarki_cal(sorgu: str) -> str:
        """Bir şarkıyı / müziği HEMEN çalar: YouTube'da arar ve ilk videoyu tarayıcıda doğrudan oynatır.
        Kullanıcı 'şu şarkıyı aç/çal', 'rahatlatıcı bir şey çal', 'Duman'dan bir şarkı aç' dediğinde kullan.
        sorgu: şarkı adı, sanatçı ya da tarz (ör. 'Duman Senden Daha Güzel', 'rahatlatıcı lo-fi müzik')."""
        try:
            videolar = youtube_videolari(sorgu, 1)
            sonuc = videolar[0][:2] if videolar else youtube_ilk_video(sorgu)  # eski yöntem yedek
        except httpx.HTTPError as e:
            return Hata(f"YouTube'a ulaşılamadı: {e}")
        if not sonuc:
            webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(sorgu))
            return "Doğrudan çalınacak video bulunamadı, YouTube'da arama sonuçlarını açtım."
        kimlik, baslik = sonuc
        url = f"https://www.youtube.com/watch?v={kimlik}"
        nasil = _videoyu_ac(url, baslik)  # üst üste iki şey çalmasın
        kartlar.goster("sarki", baslik=baslik, kaynak="YouTube", url=url,
                       kapak=f"https://i.ytimg.com/vi/{kimlik}/mqdefault.jpg")
        return f"Çalıyor ({nasil}): {baslik}"

    def calan_sarki() -> str:
        """Spotify'da şu an çalan (ya da duraklatılmış) şarkıyı ve sanatçıyı söyler ('bu şarkı ne', 'kim söylüyor')."""
        d = _smtc_durumu()
        if d is not False:
            if d is None or not d.baslik:
                if not _spotify_calisiyor():
                    return Hata("Spotify açık değil.")
                return "Spotify açık ama şu an bir şey çalmıyor."
            sarki = f"{d.sanatci} - {d.baslik}" if d.sanatci else d.baslik
            kartlar.goster("sarki", baslik=d.baslik, sanatci=d.sanatci, kaynak="Spotify")
            return (f"{'Duraklatıldı' if d.caliyor is False else 'Çalan'}: {sarki}"
                    + (f" (albüm: {d.album})" if d.album and d.album != d.baslik else ""))
        basliklar = _spotify_basliklari()  # SMTC yok: eski yöntem (yalnız çalarken başlıkta görünür)
        if not basliklar:
            return Hata("Spotify açık değil.")
        sarki = next((b for b in basliklar if " - " in b), None)
        if sarki:
            sanatci, _, ad = sarki.partition(" - ")
            kartlar.goster("sarki", baslik=ad, sanatci=sanatci, kaynak="Spotify")
        return f"Çalan: {sarki}" if sarki else "Spotify açık ama şu an bir şey çalmıyor (duraklatılmış)."

    def spotify_ara(sorgu: str) -> str:
        """Kullanıcı özellikle Spotify'ı söylerse ('Spotify'da ara', 'Spotify'da Duman çal'): Spotify'da arama sayfasını
        açar. Şarkıyı adıyla doğrudan çalamaz (Web API kullanılmıyor); sonucu kullanıcı seçer, bunu dürüstçe söyle.
        Spotify demeden 'şu şarkıyı çal' için sarki_cal kullan."""
        try:
            os.startfile("spotify:search:" + urllib.parse.quote(sorgu))
        except OSError:
            return Hata("Spotify yüklü değil ya da açılamadı.")
        return (f"Spotify'da '{sorgu}' arandı. Şarkıyı adıyla doğrudan çalamıyorum; sonuçlardan seçebilirsin. "
                "'Çaldım' deme.")

    def spotify_kontrol(komut: str) -> str:
        """YALNIZ Spotify'ı kontrol eder (başka uygulamaya gitmez): 'oynat_duraklat', 'oynat', 'duraklat', 'sonraki',
        'onceki'. Kullanıcı Spotify'ı söylerse ('Spotify'ı duraklat', 'Spotify'da sonraki şarkı') bunu kullan."""
        from . import medya
        k = str(komut or "").strip().lower()
        if k not in medya.KOMUTLAR:
            return Hata("Komut 'oynat_duraklat', 'oynat', 'duraklat', 'sonraki' ya da 'onceki' olmalı.")
        try:
            sonuc = medya.SAGLAYICI.komut(k, medya.spotify_mu)
        except medya.MedyaYok:
            sonuc = None
        if sonuc is True:
            return KOMUT_METNI[k]
        if sonuc is False:
            return Hata("Spotify bu komutu kabul etmedi.")
        pencereler = _spotify_calisiyor() and odak.uygulama_pencereleri(SPOTIFY_ISLEMLERI, gorunur=False)
        if not pencereler:
            return Hata("Spotify açık değil.")
        _uygulama_komutu(pencereler[0], APPCOMMAND[k])  # yalnız Spotify'ın penceresine
        return KOMUT_METNI[k] + " (Spotify'ın penceresine doğrudan gönderildi; sonucu göremiyorum.)"

    def spotify_ayar(islem: str) -> str:
        """Spotify'da aç/kapa ayarlar, Spotify'ın kendi kısayoluyla: 'karisik' (karışık çal), 'tekrar' (tekrarla),
        'begen' (çalan şarkıyı beğen / beğeniyi kaldır). Spotify penceresi kısa süre öne gelir, sonra geri dönülür."""
        k = str(islem or "").strip().lower()
        if k not in AYAR_TUSLARI:
            return Hata("İşlem 'karisik', 'tekrar' ya da 'begen' olmalı.")
        sonuc = odak.kisayol(SPOTIFY_ISLEMLERI, AYAR_TUSLARI[k])
        if sonuc == odak.YOK:
            return Hata("Spotify penceresi görünmüyor (kapalı ya da tepside); önce Spotify'ı aç.")
        if sonuc == odak.ONDE_DEGIL:
            return Hata("Spotify penceresi öne gelmedi (başka bir pencere öndeydi); tuşa basmadım.")
        if k == "begen":
            return ("Çalan şarkının beğenisini değiştirdim. Beğeni durumunu göremiyorum: zaten beğenilmişse "
                    "kaldırılmış olabilir. 'Beğendim' deme, 'değiştirdim' de.")
        _bekle(0.5)
        d = _smtc_durumu()
        if k == "karisik" and d and d.karisik is not None:
            return "Karışık çalma açıldı." if d.karisik else "Karışık çalma kapandı."
        if k == "tekrar" and d and d.tekrar is not None:
            return {"kapalı": "Tekrar kapandı.", "şarkı": "Şarkı tekrarı açıldı.", "liste": "Liste tekrarı açıldı."}[
                d.tekrar]
        ad = "karışık çalmayı" if k == "karisik" else "tekrarı"
        return f"Spotify'da {ad} değiştirdim (yeni durumunu göremiyorum; 'açtım/kapattım' deme)."

    def spotify_ac(adres: str) -> str:
        """Spotify'da bir şarkı, albüm, sanatçı, çalma listesi ya da podcast açar. adres: spotify:playlist:<kimlik>
        biçimi ya da open.spotify.com linki. Açar ama çalmaya başladığını göremez."""
        uri, neden = spotify_uri(adres)
        if neden:
            return Hata(neden)
        from .vscode import protokol_kayitli
        if not protokol_kayitli("spotify"):
            return Hata("Spotify kurulu görünmüyor (bu bilgisayarda 'spotify:' bağlantı türü kayıtlı değil).")
        try:
            _uri_ac(uri)
        except OSError:
            return Hata("Spotify açılamadı.")
        tur = uri.split(":")[1]
        return f"Spotify'da {URI_TURLERI[tur]} açıldı. Çalmaya başladığını göremiyorum; 'çalıyor' deme."

    return [video_oynat, video_duraklat, video_kapat, sekmeleri_listele, sekme_kapat, sarki_cal, calan_sarki,
            spotify_ara, spotify_kontrol, spotify_ayar, spotify_ac]
