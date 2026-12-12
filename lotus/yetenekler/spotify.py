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
import urllib.parse
import webbrowser
from ctypes import wintypes

import httpx
import psutil

from .. import kartlar
from ..onay import RED_MESAJI, Hata

u = ctypes.windll.user32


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
    h = u.GetForegroundWindow()
    n = u.GetWindowTextLengthW(h)
    t = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(h, t, n + 1)
    return t.value


# ---- Lotus'un açtığı son videoyu kontrol etme (aynı sekmede başka video, duraklat, kapat).
# Güvenlik: tuşlar SADECE öndeki pencerenin başlığında "YouTube" ve o videonun adı varken gönderilir;
# başka bir programa ya da sekmeye yanlışlıkla tuş gitmez.
_son_video = {"baslik": None}


def _normal(metin: str) -> str:
    return re.sub(r"\W+", " ", metin).strip().lower()


def _video_basligi_mi(pencere_basligi: str, video: str) -> bool:
    b, ipucu = _normal(pencere_basligi), _normal(video)[:14]
    return "youtube" in b and (not ipucu or ipucu in b)


def _video_onde(video: str) -> bool:
    return _video_basligi_mi(_on_pencere_basligi(), video)


def _video_penceresi(video: str) -> int:
    """Başlığında bu video olan görünür tarayıcı penceresi (videonun sekmesi o pencerede etkinse)."""
    bulunan = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if u.IsWindowVisible(h):
            n = u.GetWindowTextLengthW(h)
            if n:
                t = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(h, t, n + 1)
                if _video_basligi_mi(t.value, video):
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
                                               SelectionItemPattern, TreeScope)
        _UIA.update(A=AutomationElement, C=ControlType, I=InvokePattern, P=PropertyCondition, T=TreeScope,
                    SI=SelectionItemPattern)
    return _UIA


# Tarayıcının sekme adının SONUNA eklediği durum ekleri (Chrome ses çalarken "... - YouTube - Ses çalıyor" der).
_DURUM_EKI = re.compile(
    r"(\s+-\s+((Bellek kullanımı|Memory usage)(\s+-\s+[\d.,]+\s*[KMG]B)?|"
    r"(Ses çalıyor|Sesi kapatıldı|Ses kapatıldı|Sekmenin sesi kapatıldı|Audio playing|Audio muted|Tab muted|"
    r"Kamera|Mikrofon|Camera|Microphone|Yükleniyor|Loading|Kilitlendi|Crashed|Ağ hatası|Network error)[^-]*))+$",
    re.I)


def _sekme_adi(ad: str) -> str:
    """Tarayıcının sekme adına eklediği durum eklerini atar (ses çalıyor, bellek kullanımı vb.)."""
    return _DURUM_EKI.sub("", ad or "").strip()


def _youtube_mu(ad: str) -> bool:
    """'Başlık - YouTube' ya da sonunda bilinmeyen bir durum eki olsa bile '... - YouTube - <ek>'."""
    return bool(re.search(r"\s-\sYouTube(\s+-\s+[^-]{1,40})?$", ad))


def tarayici_sekmeleri() -> list:
    """Açık Chromium tarayıcılarındaki TÜM sekmeler: [(başlık, UIA sekme öğesi)]. Okunamazsa boş liste."""
    try:
        x = _uia()
        A, C, P, T = x["A"], x["C"], x["P"], x["T"]
        sonuc = []
        for pencere in A.RootElement.FindAll(T.Children, P(A.ClassNameProperty, "Chrome_WidgetWin_1")):
            try:
                pid = pencere.Current.ProcessId
                if psutil.Process(pid).name().lower() not in _TARAYICILAR:
                    continue
                if _pid_filtresi is not None and not _pid_filtresi(pid):
                    continue
            except psutil.Error:
                continue
            for sekme in pencere.FindAll(T.Descendants, P(A.ControlTypeProperty, C.TabItem)):
                sonuc.append((_sekme_adi(sekme.Current.Name), sekme))
        return sonuc
    except Exception:
        logging.exception("Tarayıcı sekmeleri okunamadı")
        return []


def youtube_sekmeleri() -> list:
    """Açık tarayıcılardaki YouTube sekmeleri (kimin açtığına bakılmaz): [(başlık, UIA sekme öğesi)]."""
    return [(ad, s) for ad, s in tarayici_sekmeleri() if _youtube_mu(ad)]


def _kapat_dugmesi(sekme):
    x = _uia()
    A, C, P, T = x["A"], x["C"], x["P"], x["T"]
    for dugme in sekme.FindAll(T.Descendants, P(A.ControlTypeProperty, C.Button)):
        if dugme.GetCurrentPropertyValue(A.IsInvokePatternAvailableProperty):
            return dugme
    return None


def _secili_mi(sekme) -> bool:
    try:
        return bool(sekme.GetCurrentPropertyValue(_uia()["SI"].IsSelectedProperty))
    except Exception:
        return False


def _sekme_kapat(sekme) -> bool:
    """Sekmenin "Kapat" düğmesine basar. Düğme yoksa ya da basılamazsa (çok sekme açıkken daralan sekmelerde
    tarayıcı düğmeyi gizler/devre dışı bırakır) sekme önce seçilir (pencere öne gelmez) ve bir kez daha denenir."""
    import time
    x = _uia()
    for deneme in range(2):
        dugme = None
        try:
            dugme = _kapat_dugmesi(sekme)
            if dugme is not None:
                dugme.GetCurrentPattern(x["I"].Pattern).Invoke()
                return True
        except Exception as e:
            logging.warning("[sekme] Kapat düğmesi denemesi %d başarısız: %s", deneme + 1, type(e).__name__)
        if deneme == 0:
            if dugme is None:
                logging.warning("[sekme] Kapat düğmesi bulunamadı, sekme seçilip yeniden denenecek")
            try:
                sekme.GetCurrentPattern(x["SI"].Pattern).Select()
                time.sleep(0.25)
            except Exception as e:
                logging.warning("[sekme] sekme seçilemedi: %s", type(e).__name__)
                return False
    return False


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


def _sekmeleri_kapat(hedef: list, tum_sekmeler: list) -> int:
    """hedef sekmeleri kapatır; kullanıcının baktığı sekme kapanmadıysa sonunda ona geri döner."""
    import time
    hedef_id = {id(s) for _, s in hedef}
    etkinler = [s for _, s in tum_sekmeler if id(s) not in hedef_id and _secili_mi(s)]
    say = 0
    for _, s in hedef:
        if _sekme_kapat(s):
            say += 1
            time.sleep(0.15)
    for s in etkinler:  # yedek yol başka sekmeyi etkin yaptıysa eski sekmeye dön
        try:
            if not _secili_mi(s):
                s.GetCurrentPattern(_uia()["SI"].Pattern).Select()
        except Exception:
            pass
    return say


def youtube_sekmelerini_kapat(sadece: str | None = None) -> int:
    """YouTube sekmelerini kapatır (sadece verilirse yalnızca o videonun sekmesini). Kapatılan sayıyı döndürür."""
    tum = _sekmeleri_hazirla()
    hedef = [(ad, s) for ad, s in tum if _youtube_mu(ad) and (not sadece or _video_basligi_mi(ad, sadece))]
    kapanan = _sekmeleri_kapat(hedef, tum) if hedef else 0
    # Tanı kaydı (sekme adları yazılmaz, sadece sayılar)
    import time
    time.sleep(0.5)
    pencereler = _tarayici_pencereleri()
    logging.info("[sekme] pencere=%d (tam ekran=%s, büyük=%s) | sekme=%d | 'YouTube' geçen=%d | hedef=%d | "
                    "kapanan=%d | sonra kalan YouTube=%d | iş parçacığı=%s", len(pencereler),
                    [_tam_ekran_mi(h) for h in pencereler], [bool(u.IsZoomed(h)) for h in pencereler], len(tum),
                    sum("youtube" in ad.lower() for ad, _ in tum), len(hedef), kapanan, len(youtube_sekmeleri()),
                    __import__("threading").current_thread().name)
    for ad, _ in tum:
        if "youtube" in ad.lower() and not _youtube_mu(ad):
            logging.warning("[sekme] eşleşmeyen YouTube adı sonu: %r", ad[-25:])
    return kapanan


def _videoyu_ac(url: str, baslik: str) -> str:
    """Açık YouTube sekmelerini (önceki videolar) arka planda kapatır, sonra yeni videoyu açar."""
    kapanan = youtube_sekmelerini_kapat()
    webbrowser.open(url)
    _son_video["baslik"] = baslik
    return f"önceki {kapanan} YouTube sekmesi kapatıldı" if kapanan else "açık başka YouTube sekmesi yoktu"


def _kucuk(metin: str) -> str:
    return metin.replace("I", "ı").replace("İ", "i").lower()


def araclar(onay=None) -> list:
    def sekmeleri_listele() -> str:
        """Tarayıcıda (Chrome, Edge, Brave, Opera, Vivaldi) açık olan sekmelerin başlıklarını söyler
        ('hangi sekmeler açık'). Bir sekmeyi kapatmadan önce adını bilmiyorsan bunu kullan."""
        sekmeler = tarayici_sekmeleri()
        if not sekmeler:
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
            return Hata(f"Başlığında '{arama}' geçen açık sekme yok.")
        # Çok sayıda sekme ya da tüm tarayıcı: önce sor (form/yazı kaybolabilir)
        if (not a or len(hedef) > 3) and onay is not None:
            liste = "\n".join(f"• {ad}" for ad, _ in hedef[:15]) + ("\n…" if len(hedef) > 15 else "")
            if not onay.iste(f"{len(hedef)} sekme kapatılsın mı?", liste):
                return RED_MESAJI
        say = _sekmeleri_kapat(hedef, sekmeler)
        if not say:
            return Hata("Sekmeleri bulup kapatamadım (tarayıcı izin vermedi).")
        return f"{say}/{len(hedef)} sekme kapatıldı: " + ", ".join(ad[:50] for ad, _ in hedef)

    def video_oynat(sorgu: str, rastgele: bool, tam_ekran: bool) -> str:
        """Bir videoyu HEMEN oynatır (arama sayfası değil, videonun kendisi): YouTube'da arar ve videoyu tarayıcıda
        açar. Kullanıcı 'şu videoyu aç/oynat/izlet', 'komik kedi videosu aç' dediğinde kullan.
        sorgu: videonun konusu (ör. 'black cat funny moments'). Kullanıcı konu söylemeden 'rastgele güzel bir video
        aç' derse, hafızadaki ilgi alanlarına göre kendin bir konu seç.
        rastgele: kullanıcı 'rastgele' derse ya da konu sen seçtiysen True (en iyi sonuçlardan biri seçilir).
        tam_ekran: kullanıcı 'tam ekran' derse ya da 'elimi kıpırdatmadan / rahatça izlemek istiyorum' gibi bir şey
        söylerse True.
        Açık YouTube sekmeleri (önceki videolar) otomatik kapatılır; 'bundan sıkıldım, başka video aç' denince
        doğrudan bunu çağır, ayrıca durdurmaya/kapatmaya gerek yok. Video için ASLA pencere_kapat kullanma."""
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
            return f"Video duraklatıldı/devam ettirildi: {_son_video['baslik']}"
        from ..araclar import VK_MEDYA, _tus_bas
        _tus_bas(VK_MEDYA["oynat_duraklat"])  # video sekmesi bulunamadı: genel medya tuşu
        return "Videonun sekmesi bulunamadı; genel oynat/duraklat medya tuşu gönderildi."

    def video_kapat(hepsi: bool) -> str:
        """YouTube video sekmelerini kapatır ('videoyu kapat', 'videoları kapat'). Tarayıcının YouTube dışındaki
        sekmelerine dokunmaz. (pencere_kapat tüm tarayıcıyı kapatır, video için onu kullanma.)
        hepsi: True ise açık TÜM YouTube sekmeleri; False ise sadece en son açtığın video (bulunamazsa hepsi)."""
        son = _son_video["baslik"]
        kapanan = 0 if hepsi or not son else youtube_sekmelerini_kapat(sadece=son)
        if not kapanan:
            kapanan = youtube_sekmelerini_kapat()
        _son_video["baslik"] = None
        if not kapanan:
            kalan = youtube_sekmeleri()
            if kalan:
                return Hata(f"{len(kalan)} YouTube sekmesi açık ama KAPATAMADIM; kullanıcıya dürüstçe söyle, "
                            "'kapattım' deme.")
            return Hata("Açık bir YouTube sekmesi yok (zaten kapalı).")
        return f"{kapanan} YouTube sekmesi kapatıldı."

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
        """Spotify'da şu an çalan şarkıyı ve sanatçıyı söyler ('bu şarkı ne', 'kim söylüyor')."""
        basliklar = _spotify_basliklari()
        if not basliklar:
            return Hata("Spotify açık değil.")
        sarki = next((b for b in basliklar if " - " in b), None)
        if sarki:
            sanatci, _, ad = sarki.partition(" - ")
            kartlar.goster("sarki", baslik=ad, sanatci=sanatci, kaynak="Spotify")
        return f"Çalan: {sarki}" if sarki else "Spotify açık ama şu an bir şey çalmıyor (duraklatılmış)."

    def spotify_ara(sorgu: str) -> str:
        """Sadece kullanıcı özellikle 'Spotify'da ara' derse: Spotify'da arama sayfasını açar (çalmaz,
        sonucu kullanıcı seçer). Şarkıyı hemen çalmak için sarki_cal kullan."""
        try:
            os.startfile("spotify:search:" + urllib.parse.quote(sorgu))
        except OSError:
            return Hata("Spotify yüklü değil ya da açılamadı.")
        return f"Spotify'da '{sorgu}' arandı."

    return [video_oynat, video_duraklat, video_kapat, sekmeleri_listele, sekme_kapat, sarki_cal, calan_sarki,
            spotify_ara]
