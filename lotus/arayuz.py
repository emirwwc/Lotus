"""Arayüz köprüsü: asistanın durumunu konsola ya da HUD penceresine iletir."""
import ctypes
import json
import logging
import os
import queue
from ctypes import wintypes
import threading
import time



def kayit_metni(metin, kim=None):
    from .yetenekler.link_kontrol import kayit_metni as k
    return k(metin, kim)


def bilgi_gizli(arayuz, metin: str, kayit: str) -> None:
    """HUD'da metin görünür, log'a (konsola) yalnız kayit yazılır (ör. duyulan söz yerine karakter sayısı)."""
    f = getattr(arayuz, "bilgi_kayitli", None)
    if f is not None:
        f(metin, kayit)
    else:
        arayuz.bilgi(metin)


def tek_satir(metin) -> str:
    """Konuşma satırları log'a (pythonw'da stdout = lotus.log) TEK satır yazılsın: sorun raporu bir konuşma
    satırını bütünüyle tanıyıp gizleyebilsin (çok satırlı bir cevabın devamı ayrı satırlara taşmasın)."""
    return " ⏎ ".join(str(metin).splitlines()) if "\n" in str(metin) or "\r" in str(metin) else str(metin)


class Arayuz:
    """Konsol arayüzü (yazı modu)."""

    def __init__(self):
        self.mevcut = "baslatiliyor"

    def durum(self, d: str) -> None:
        self.mevcut = d

    def seviye(self, x: float) -> None:
        pass

    def mesaj(self, kim: str, metin: str) -> None:
        print(f"{kim}: {tek_satir(kayit_metni(metin, kim))}")  # log'a: link/SMS kontrolünün içeriği yazılmaz

    def bilgi(self, metin: str) -> None:
        print(f"  [{metin}]")

    def bilgi_kayitli(self, metin: str, kayit: str) -> None:
        print(f"  [{kayit}]")

    def mikrofon(self, metin: str | None, tur: str = "") -> None:
        """Mikrofon uyarısı (None: kaldır)."""
        if metin:
            print(f"  [{metin}]")

    def onay_goster(self, kimlik: int, baslik: str, ayrinti: str, resim: str | None = None,
                    secenekler: list | None = None, etiketler: list | None = None,
                    yalniz_tikla: bool = False) -> None:
        pass

    def onay_gizle(self) -> None:
        pass

    def sistem(self, olcum: dict) -> None:
        pass

    def oyun(self, acik: bool) -> None:
        print(f"  [oyun modu {'açık' if acik else 'kapalı'}]")

    def yedek(self, acik: bool, tek: bool = False) -> None:
        print(f"  [{rozet_metni(acik, tek).lower() if acik else 'ana beyin: Gemini'}]")

    def deneme(self, acik: bool) -> None:
        if acik:
            print("  [deneme modu: anahtar yok, sadece yerel komutlar]")

    def ifade(self, ad: str, sure: float = 0) -> None:
        """Nilüfer animasyonunun ifadesi. sure > 0 ise o kadar saniye sonra kalıcı ifadeye döner."""

    def altyazi(self, kim: str, metin: str) -> None:
        """Canlı altyazı: kim 'sen' (duyulan) ya da 'lotus' (söylenen); kim boşsa altyazı silinir."""

    def kart(self, tur: str, veri: dict) -> None:
        """Bilgi kartı (hava, kur, arama, şarkı, sayaç, deprem)."""

    def dosya_bildirimi(self, metin: str, kimlik: str) -> None:
        """Dosya işlemi bitti: "3 dosya taşındı · Geri al" (lotus/dosya_islemleri.py)."""
        print(f"  [{metin} · geri almak için: geri al]")

    def gorev_ilerleme(self, metin) -> None:
        """Çok adımlı görev (lotus/gorev.py): "Adım 3/6: …" ya da None (bitti)."""
        if metin:
            print(f"  [{metin}]")

    def kompakt_yap(self, acik: bool) -> str:
        return "Bu modda HUD penceresi yok."

    def hafiza_paneli_ac(self) -> str:
        return "Bu modda HUD penceresi yok; hafıza paneli yalnız Lotus penceresinde açılır."

    def bakiyor(self, acik: bool, kaynak: str = "kamera") -> None:
        """Kamera/ekran görüntüsü alınırken ve işlenirken görünen "bakıyorum" göstergesi."""
        if acik:
            print("  [kameraya bakıyorum]" if kaynak == "kamera" else "  [ekrana bakıyorum]")

    def onizleme(self, tur: str, resim: str | None = None, metin: str | None = None, kaynak: str = "kamera") -> None:
        """Kamera/ekran önizleme kutusu (yalnız HUD'da): "ac" | "donmus" | "kapat"."""


KOMPAKT_BOYUT = (260, 316)  # mantıksal piksel (ekran ölçeğiyle çarpılır)
HUD_AYAR = None  # main.py'de config.VERI / "hud.json" olarak ayarlanır
HWND_TOPMOST, HWND_NOTOPMOST = wintypes.HWND(-1), wintypes.HWND(-2)
SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x0010, 0x0040


def rozet_metni(acik: bool, tek: bool = False) -> str:
    """HUD'daki beyin rozeti: otomatik modda Gemini kotası dolunca "Yedek beyin: Groq"; yalnız Groq anahtarı
    varken "Beyin: Groq"."""
    return ("Beyin: Groq" if tek else "Yedek beyin: Groq") if acik else ""


def hud_ayarlari() -> dict:
    """veri/hud.json (kompakt görünüm, anahtarsız deneme seçimi)."""
    if HUD_AYAR is None:
        return {}
    from . import kalici
    return kalici.oku(HUD_AYAR, {})


def hud_ayari_yaz(ad: str, deger) -> bool:
    """Tek ayarı yazar; yazılabildiyse True (ayar dosyası yoksa da True: saklanacak yer yok). Oku-değiştir-yaz
    kalici kilidi altında: aynı anda yazılan başka bir ayar (ör. kompakt) bu değişikliği ezmesin."""
    if HUD_AYAR is None:
        return True
    from . import kalici
    with kalici._kilit:
        ayarlar = hud_ayarlari()
        ayarlar[ad] = deger
        try:
            kalici.yaz(HUD_AYAR, ayarlar, girinti=None)
        except OSError:
            logging.warning("HUD ayarı yazılamadı: %s", ad, exc_info=True)
            return False
    return True


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


def _calisma_alani(hwnd) -> wintypes.RECT:
    """Pencerenin bulunduğu monitörün görev çubuğu hariç alanı (fiziksel piksel)."""
    u = ctypes.windll.user32
    u.MonitorFromWindow.restype = wintypes.HMONITOR
    mon = u.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    bilgi = _MONITORINFO(cbSize=ctypes.sizeof(_MONITORINFO))
    u.GetMonitorInfoW(mon, ctypes.byref(bilgi))
    return bilgi.rcWork


class HudArayuz(Arayuz):
    """pywebview penceresindeki HUD'u günceller (ui/index.html içindeki window.lotus)."""

    def __init__(self):
        super().__init__()
        self.pencere = None
        self.hazir = threading.Event()
        self.kapaniyor = threading.Event()  # pencere kapanıyor: HUD'a artık komut gönderilmez (ObjectDisposed)
        self.kompakt = False
        self._tam = None  # kompakta geçmeden önceki (x, y, genişlik, yükseklik)
        self._kilit = threading.Lock()
        self._seviye = 0.0
        threading.Thread(target=self._seviye_dongusu, daemon=True).start()

    def kapanis_basladi(self) -> None:
        """Pencere kapanırken (events.closing, Api.kapat): bundan sonra evaluate_js çağrılmaz, seviye döngüsü durur;
        yok edilmiş pencereye gönderilen komut log'a "Error occurred in script" yazdırmasın."""
        self.kapaniyor.set()

    def _kapaniyor_mu(self) -> bool:
        k = getattr(self, "kapaniyor", None)
        return k is not None and k.is_set()

    def _js(self, kod: str, maskesiz: bool = False) -> None:
        """maskesiz: yalnız sayı taşıyan çağrılar (ses seviyesi) için; metin taşıyan her çağrı maskelenir."""
        if self.pencere is None or not self.hazir.is_set() or self._kapaniyor_mu():
            return
        from .anahtarlar import maskele
        try:
            self.pencere.evaluate_js(kod if maskesiz else maskele(kod))  # HUD'a giden hiçbir metinde anahtar olmasın
        except Exception:
            pass  # pencere kapanırken vs.

    def durum(self, d: str) -> None:
        self.mevcut = d
        self._js(f"lotus.durum({json.dumps(d)})")

    def seviye(self, x: float) -> None:
        self._seviye = x

    def mesaj(self, kim: str, metin: str) -> None:
        print(f"{kim}: {tek_satir(kayit_metni(metin, kim))}")  # log'a: link/SMS kontrolünün içeriği yazılmaz
        self._js(f"lotus.mesaj({json.dumps(kim)}, {json.dumps(metin)})")

    def bilgi(self, metin: str) -> None:
        print(f"  [{metin}]")
        self._js(f"lotus.bilgi({json.dumps(metin)})")

    def bilgi_kayitli(self, metin: str, kayit: str) -> None:
        """HUD'da metin, log'da yalnız kayit (bkz. bilgi_gizli)."""
        print(f"  [{kayit}]")
        self._js(f"lotus.bilgi({json.dumps(metin)})")

    def mikrofon(self, metin: str | None, tur: str = "") -> None:
        """Mikrofona erişilemiyorsa HUD'da kalıcı uyarı şeridi (None: kaldır). Log'a yalnız tür yazılır."""
        print(f"  [mikrofon: {tur or 'tamam'}]")
        self._js(f"lotus.mikrofon({json.dumps(metin)})")

    def onay_goster(self, kimlik: int, baslik: str, ayrinti: str, resim: str | None = None,
                    secenekler: list | None = None, etiketler: list | None = None,
                    yalniz_tikla: bool = False) -> None:
        """secenekler: [(anahtar, etiket), ...] kartta varsayılan kapalı kutular; etiketler: [evet, hayır] düğmeleri.
        yalniz_tikla: kartta "Onay için tıkla" ipucu (sesli "evet" bu kartta geçmez)."""
        print(f"  [onay istendi] {baslik}")
        if self.kompakt:
            self.kompakt_yap(False)  # onay kartı küçük pencereye sığmaz
        kutular = [[str(a), str(e)] for a, e in (secenekler or [])]
        self._js(f"lotus.onay({kimlik}, {json.dumps(baslik)}, {json.dumps(ayrinti)}, {json.dumps(resim)}, "
                 f"{json.dumps(kutular)}, {json.dumps(list(etiketler) if etiketler else None)}, "
                 f"{json.dumps(bool(yalniz_tikla))})")

    def onay_gizle(self) -> None:
        self._js("lotus.onayGizle()")

    def sistem(self, olcum: dict) -> None:
        self._js(f"lotus.sistem({json.dumps(olcum)})")

    def oyun(self, acik: bool) -> None:
        print(f"  [oyun modu {'açık' if acik else 'kapalı'}]")
        self._js(f"lotus.oyun({json.dumps(acik)})")

    def yedek(self, acik: bool, tek: bool = False) -> None:
        """Groq kullanılırken HUD'da "Yedek beyin: Groq" yazısı; Gemini'ye dönünce kaybolur.
        tek: Gemini anahtarı yok, Groq tek beyin: "Beyin: Groq"."""
        print(f"  [{rozet_metni(acik, tek).lower() if acik else 'ana beyin: Gemini'}]")
        self._js(f"lotus.yedek({json.dumps(bool(acik))}, {json.dumps(bool(tek))})")

    def deneme(self, acik: bool) -> None:
        """Anahtarsız deneme modunda HUD'da "Deneme modu" yazısı (tıklanınca ayarlar açılır)."""
        self._js(f"lotus.deneme({json.dumps(bool(acik))})")

    def ifade(self, ad: str, sure: float = 0) -> None:
        self._js(f"lotus.ifade({json.dumps(ad)}, {float(sure)})")

    def altyazi(self, kim: str, metin: str) -> None:
        self._js(f"lotus.altyazi({json.dumps(kim)}, {json.dumps(metin)})")

    def bakiyor(self, acik: bool, kaynak: str = "kamera") -> None:
        """Kamera/ekran yakalanırken HUD'da göz simgesi + "Kameraya/Ekrana bakıyorum" (kompakt görünümde de)."""
        self._js(f"lotus.bakiyor({json.dumps(bool(acik))}, {json.dumps('kamera' if kaynak == 'kamera' else 'ekran')})")

    def onizleme(self, tur: str, resim: str | None = None, metin: str | None = None, kaynak: str = "kamera") -> None:
        """Önizleme kutusu: "ac" canlı kamera (kareleri HUD, Api.kamera_karesi ile kendi hızında ister), "donmus"
        gönderilen ekran görüntüsü, "kapat". resim yalnız bellekte üretilmiş data:image/jpeg;base64 adresi (diske
        yazılmaz); HUD da yalnız bu biçimi kabul eder."""
        if resim is not None and not str(resim).startswith("data:image/jpeg;base64,"):
            resim = None
        v = {"tur": str(tur), "resim": resim,
             "metin": str(metin) if metin is not None else None, "kaynak": "ekran" if kaynak == "ekran" else "kamera"}
        self._js(f"lotus.onizleme({json.dumps(v)})")

    def kart(self, tur: str, veri: dict) -> None:
        self._js(f"lotus.kart({json.dumps(tur)}, {json.dumps(veri, ensure_ascii=False, default=str)})")

    def dosya_bildirimi(self, metin: str, kimlik: str) -> None:
        """Alttaki bildirim (7. adımdaki Geri al bileşeni). Kompakt görünümde gösterilmez (küçük pencereyi örter)."""
        if not self.kompakt:
            self._js(f"lotus.dosyaBildirimi({json.dumps(str(metin))}, {json.dumps(str(kimlik))})")

    def gorev_ilerleme(self, metin) -> None:
        """Çok adımlı görev şeridi ("Adım 3/6: …" + Durdur); None gizler. Kompakt görünümde de görünür."""
        self._js(f"lotus.gorevIlerleme({json.dumps(str(metin) if metin else None)})")

    # ---- kompakt mod: ekranın köşesinde, her zaman üstte duran küçük pencere
    # NOT: Boyut/konum/"her zaman üstte" doğrudan Win32 SetWindowPos (ctypes) ile yapılır. pywebview'in
    # on_top özelliği .NET üzerinden pencere iş parçacığı dışından ayarlanıyor ve Python kilidini (GIL)
    def hafiza_paneli_ac(self) -> str:
        """⚙ › Hafıza panelini açar (kompakt görünümdeyse önce tam görünüme döner)."""
        if self.pencere is None:
            return "HUD penceresi hazır değil."
        if self.kompakt:
            self.kompakt_yap(False)
        self._js("lotus.hafizaPaneli()")
        return "Hafıza paneli açıldı."

    # tutarak bekliyor; aynı anda HUD'dan bir düğme çağrısı gelirse uygulama kilitleniyordu.
    # ctypes çağrıları beklerken GIL'i bırakır, kilitlenme olmaz.
    def kompakt_yap(self, acik: bool) -> str:
        if self.pencere is None:
            return "HUD penceresi hazır değil."
        with self._kilit:
            if acik == self.kompakt:
                return "Zaten " + ("kompakt" if acik else "tam") + " görünümde."
            hwnd = self._hwnd()
            if not hwnd:
                return "Lotus penceresi bulunamadı."
            u = ctypes.windll.user32
            if acik:
                r = wintypes.RECT()
                u.GetWindowRect(hwnd, ctypes.byref(r))
                self._tam = (r.left, r.top, r.right - r.left, r.bottom - r.top)  # fiziksel piksel
                olcek = (u.GetDpiForWindow(hwnd) or 96) / 96
                w, h = (round(x * olcek) for x in KOMPAKT_BOYUT)
                alan = _calisma_alani(hwnd)  # görev çubuğu hariç, pencerenin bulunduğu monitör
                bosluk = round(16 * olcek)
                self._js("lotus.kompakt(true)")
                u.SetWindowPos(hwnd, HWND_TOPMOST, alan.right - w - bosluk, alan.bottom - h - bosluk, w, h,
                               SWP_NOACTIVATE | SWP_SHOWWINDOW)
            else:
                x, y, w, h = self._tam or (100, 100, 440, 700)
                u.SetWindowPos(hwnd, HWND_NOTOPMOST, x, y, w, h, SWP_NOACTIVATE | SWP_SHOWWINDOW)
                self._js("lotus.kompakt(false)")
            self.kompakt = acik
            self._ayar_kaydet()
        return "Kompakt görünüme geçildi." if acik else "Tam görünüme geçildi."

    def _hwnd(self) -> int:
        """Bu işlemin, başlığı pencere başlığıyla aynı olan üst düzey penceresi (pythonnet kullanmadan)."""
        if self.__dict__.get("_hwnd_onbellek") and ctypes.windll.user32.IsWindow(self._hwnd_onbellek):
            return self._hwnd_onbellek
        u, pid, bulunan = ctypes.windll.user32, os.getpid(), []
        baslik = getattr(self.pencere, "title", "Lotus")

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(h, _):
            p = wintypes.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(p))
            if p.value == pid:
                n = u.GetWindowTextLengthW(h)
                t = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(h, t, n + 1)
                if t.value == baslik:
                    bulunan.append(h)
                    return False
            return True
        u.EnumWindows(cb, 0)
        self._hwnd_onbellek = bulunan[0] if bulunan else 0
        return self._hwnd_onbellek

    def _ayar_kaydet(self) -> None:
        if HUD_AYAR is None:
            return
        try:
            from . import kalici
            with kalici._kilit:  # oku-değiştir-yaz: başka bir ayar yazımıyla çakışmasın
                ayarlar = hud_ayarlari()
                ayarlar["kompakt"] = self.kompakt
                kalici.yaz(HUD_AYAR, ayarlar, girinti=None)
        except OSError:
            pass

    def kayitli_kompakt(self) -> bool:
        return bool(hud_ayarlari().get("kompakt"))

    SEVIYE_ARALIGI = 0.1  # sn (~10 Hz): her evaluate_js pencere iş parçacığında senkron çalışır
    SEVIYE_DURUMLARI = ("dinliyor", "konusuyor")  # nilüfer yalnız bu durumlarda sesle oynar

    def _seviye_dongusu(self) -> None:
        son = -1.0
        while not self._kapaniyor_mu():
            time.sleep(self.SEVIYE_ARALIGI)
            x = self._gonderilecek_seviye()
            if x != son:  # durum değişince bir kez 0 gider, sonra susar
                son = x
                self._js(f"lotus.seviye({x})", maskesiz=True)

    def _gonderilecek_seviye(self) -> float:
        if getattr(self, "mevcut", None) not in self.SEVIYE_DURUMLARI:
            return 0.0
        try:
            x = float(self._seviye)
        except (TypeError, ValueError):
            return 0.0
        return round(round(min(max(x, 0.0), 1.0) / 0.05) * 0.05, 2)  # 0.05 adım: küçük titreşim çağrı üretmez


class Api:
    """HUD'daki JavaScript'in çağırabildiği fonksiyonlar (window.pywebview.api.*).
    Alt çizgili alanlar pywebview tarafından JS'e açılmaz."""

    def __init__(self):
        self._kuyruk: queue.Queue = queue.Queue()
        self._pencere = None
        self._kulak = None
        self._onay = None
        self._sus = None
        self._kurulum_bitti = None  # ilk kurulumda anahtar kaydedilince set edilir
        self._arayuz = None  # HudArayuz (kompakt mod için)
        self._mod = None  # "gemini" | "groq" | "deneme" (main.asistan ayarlar)
        self._guncelleme = None  # guncelleme.Guncelleme (main.asistan bağlar)
        self._gpu = None  # gpu_indir.GpuIndirici (main.asistan bağlar)

    def sus(self):
        """HUD'daki sustur düğmesi."""
        if self._sus is not None:
            self._sus()

    def gorev_durdur(self):
        """HUD'daki görev şeridinin Durdur düğmesi: çalışan adım bitince durulur."""
        from . import gorev
        return {"ok": gorev.durdur()}

    def onay(self, kimlik, evet, secimler=None):
        """HUD'daki Gönder / Gönderme düğmeleri (secimler: kartta işaretlenen seçenek anahtarları)."""
        if self._onay is not None:
            secilen = [str(s) for s in secimler] if isinstance(secimler, (list, tuple)) else []
            try:
                kimlik = int(kimlik)
            except (TypeError, ValueError):
                return  # kimliksiz cevap hiçbir kartı cevaplamaz
            self._onay.cevapla(evet is True, secilen, kimlik=kimlik)

    def yaz(self, metin):
        metin = str(metin).strip()
        if metin:
            self._kuyruk.put(metin)

    def mikrofon(self):
        """Mikrofonu aç/kapat; yeni durumu döndürür (True = açık)."""
        if self._kulak is None:
            return True
        self._kulak.susturuldu = not self._kulak.susturuldu
        return not self._kulak.susturuldu

    def kucult(self):
        self._pencere.minimize()

    def kompakt(self, acik):
        """Kompakt (köşede yüzen) / tam görünüm düğmesi."""
        if self._arayuz is not None:
            self._arayuz.kompakt_yap(bool(acik))

    def ac(self, url):
        """Kartlardaki kaynak bağlantıları: sadece http(s) adresleri tarayıcıda açılır."""
        url = str(url)
        if url.startswith(("https://", "http://")):
            import webbrowser
            webbrowser.open(url)

    def medya(self, komut):
        """Şarkı kartındaki önceki / oynat-duraklat / sonraki düğmeleri."""
        from .araclar import VK_MEDYA, _tus_bas
        vk = VK_MEDYA.get(str(komut))
        if vk is not None:
            _tus_bas(vk)

    def kapat(self):
        if self._onay is not None and getattr(self._onay, "bekliyor", False):
            self._onay.cevapla(False)  # Lotus kapanırken açık kart "hayır" sayılır
        from . import hafiza_paneli
        hafiza_paneli.bekleyenleri_uygula()  # "Geri al" süresi dolmamış işlemler kaybolmasın
        from .yetenekler import gorme
        gorme.kapat("lotus", bekle=1.0)  # açık kamera varsa hemen bırakılsın
        arayuz = getattr(self, "_arayuz", None)
        if arayuz is not None and hasattr(arayuz, "kapanis_basladi"):
            arayuz.kapanis_basladi()
        self._pencere.destroy()

    def kamera_kapat(self):
        """Kamera penceresindeki ✕: kamera hemen kapanır, Gemini'ye kare gönderimi durur."""
        from .yetenekler import gorme
        return gorme.kapat("dugme")

    def kamera_karesi(self, son):
        """HUD'un canlı görüntü isteği: "son" numaralı kareden yenisi (yalnız bellekten). {'no','resim','durum'} ya da
        {'kapali': True}. Her istek kendi iş parçacığında çalışır; yavaş HUD kamerayı bekletmez, ara kareleri atlar."""
        from .yetenekler import gorme
        return gorme.hud_karesi(son)

    # ---- kurulum ve ayarlar ekranı
    def anahtar_sitesi(self):
        """'Anahtar al' düğmesi: Google AI Studio'nun anahtar sayfasını tarayıcıda açar."""
        import webbrowser
        from .kurulum import ANAHTAR_SAYFASI
        webbrowser.open(ANAHTAR_SAYFASI)

    def groq_sitesi(self):
        """'Groq anahtarı al' düğmesi: Groq konsolunun anahtar sayfası."""
        import webbrowser
        from .kurulum import GROQ_ANAHTAR_SAYFASI
        webbrowser.open(GROQ_ANAHTAR_SAYFASI)

    def ayar_bilgisi(self):
        from . import guncelleme, kurulum, surum
        from .yetenekler import gorme
        return {**kurulum.bilgi(), "mod": self._mod, "guncelleme_kontrol": guncelleme.ayar_acik(),
                "sormadan_bak": gorme.ayar_acik(), "surum": surum.SURUM}

    def guncelleme_ayari(self, acik):
        """Ayarlardaki 'Yeni sürümleri kontrol et' kutusu. Kapalıyken hiç istek atılmaz."""
        hud_ayari_yaz("guncelleme_kontrol", bool(acik))
        return {"ok": True}

    # ---- ⚙ Görme: "açıkça istediğimde sormadan bak" (varsayılan kapalı; sesle açılamaz, yalnız buradan)
    def gorme_ayari(self, acik):
        from .yetenekler import gorme
        gorme.ayar_yaz(bool(acik))
        return {"ok": True, "acik": gorme.ayar_acik()}

    def kamera_listesi(self):
        """Ayarlardaki kamera seçimi: aygıt adları (kamera AÇILMAZ) ve seçili olan ("" = varsayılan)."""
        from .yetenekler import gorme
        try:
            adlar = gorme.kameralari_listele()
        except Exception as e:  # noqa: BLE001
            logging.warning("Kamera listesi alınamadı: %s", type(e).__name__)
            adlar = []
        return {"kameralar": adlar, "secili": gorme.secili_kamera()}

    def kamera_sec(self, ad):
        from .yetenekler import gorme
        gorme.kamera_sec(str(ad or ""))
        return {"ok": True}

    # ---- ⚙ Genel: Windows ile açılsın (durum Run değerinden okunur)
    def baslangic_durumu(self):
        from .yetenekler.sistem import baslangicta_acik_mi
        try:
            return {"acik": baslangicta_acik_mi()}
        except OSError:
            return {"acik": False}

    def baslangic_ayari(self, acik):
        from .yetenekler.sistem import baslangic_ayarla, baslangicta_acik_mi
        ok, mesaj = baslangic_ayarla(bool(acik))
        return {"ok": ok, "mesaj": mesaj, "acik": baslangicta_acik_mi()}

    # ---- dosya işlemi bildirimindeki "Geri al" (model aracıyla aynı yol; değişmiş hedefte onay kartı açılır)
    def dosya_geri_al(self, kimlik):
        from . import dosya_islemleri
        from .onay import Hata
        try:
            sonuc = dosya_islemleri.geri_al_islemi(str(kimlik or ""), self._onay)
        except Exception:
            logging.exception("Dosya işlemi geri alınamadı")
            return {"ok": False, "mesaj": "Geri alınamadı."}
        hata = isinstance(sonuc, Hata) or sonuc.startswith("Kullanıcı bunu onaylamadı")
        return {"ok": not hata, "mesaj": "Geri almadım." if sonuc.startswith("Kullanıcı") else str(sonuc)}

    # ---- ⚙ Genel › İzinli klasörler (lotus/yollar.py): yalnız buradan değişir, sesle/modelle değişmez
    def izinli_klasorler(self):
        from . import yollar
        try:
            return {"ok": True, **yollar.liste()}
        except Exception:
            logging.exception("İzinli klasörler okunamadı")
            return {"ok": False, "mesaj": "Liste okunamadı.", "sabit": [], "ek": []}

    def izinli_klasor_ekle(self):
        """Klasör seçiciyi açar; seçilen klasör kurallara uyuyorsa listeye eklenir."""
        from . import yollar
        if self._pencere is None:
            return {"ok": False, "mesaj": "Pencere hazır değil.", **yollar.liste()}
        import webview
        secilen = self._pencere.create_file_dialog(webview.FileDialog.FOLDER)
        if not secilen:
            return {"ok": True, "iptal": True, "mesaj": "", **yollar.liste()}
        ok, mesaj = yollar.ek_klasor_ekle(secilen[0] if isinstance(secilen, (list, tuple)) else secilen)
        return {"ok": ok, "mesaj": mesaj, **yollar.liste()}

    def izinli_klasor_cikar(self, yol):
        from . import yollar
        ok, mesaj = yollar.ek_klasor_cikar(str(yol or ""))
        return {"ok": ok, "mesaj": mesaj, **yollar.liste()}

    # ---- ⚙ Genel › Discord kanalları (lotus/yetenekler/discord.py): yalnız buradan eklenir, sesle eklenmez
    def discord_kanallari(self):
        from .yetenekler import discord
        return {"ok": True, "kanallar": [{"ad": k["ad"]} for k in discord.kanallar()]}

    def discord_kanal_ekle(self, ad, link):
        from .yetenekler import discord
        ok, mesaj = discord.kanal_ekle(str(ad or ""), str(link or ""))
        return {**self.discord_kanallari(), "ok": ok, "mesaj": mesaj}

    def discord_kanal_sil(self, ad):
        from .yetenekler import discord
        ok, mesaj = discord.kanal_sil(str(ad or ""))
        return {**self.discord_kanallari(), "ok": ok, "mesaj": mesaj}

    # ---- ⚙ › Hafıza paneli (lotus/hafiza_paneli.py). Hata olursa panel çökmesin: dürüst bir mesaj döner.
    def _panel(self, islem, *args):
        from . import hafiza_paneli
        if not hafiza_paneli.hazir_mi():
            return {"ok": False, "hazir_degil": True, "mesaj": "Lotus henüz başlatılıyor…"}
        try:
            sonuc = getattr(hafiza_paneli, islem)(*args)
        except Exception as e:  # noqa: BLE001
            logging.exception("Hafıza paneli işlemi başarısız")
            return {"ok": False, "mesaj": f"Bu işlem yapılamadı ({type(e).__name__})."}
        sonuc.setdefault("ok", True)
        return sonuc

    def hafiza_listesi(self, tur="bilgi", bas=0, adet=50):
        return self._panel("kayitlar", str(tur or "bilgi"), bas, adet)

    def hafiza_duzenle(self, kimlik, metin):
        return self._panel("kayit_duzenle", kimlik, metin)

    def hafiza_sil(self, kimlik):
        return self._panel("kayit_sil", kimlik)

    def hafiza_hepsini_sil(self, tur="bilgi"):
        return self._panel("hepsini_sil", self._onay, str(tur or "bilgi"))

    def hafiza_her_seyi_unut(self):
        return self._panel("her_seyi_unut", self._onay)

    def konusma_gunleri(self, bas=0, adet=50):
        return self._panel("gunler", bas, adet)

    def konusma_gunu(self, gun, bas=0, adet=200):
        return self._panel("gun_ac", gun, bas, adet)

    def konusma_satir_sil(self, gun, sira, imza):
        return self._panel("satir_sil", gun, sira, imza)

    def konusma_gun_sil(self, gun):
        return self._panel("gun_sil", self._onay, gun)

    def gecmiste_ara(self, sorgu, tarih=""):
        return self._panel("ara", sorgu, tarih)

    def hafiza_geri_al(self, belirtec):
        from . import hafiza_paneli
        return hafiza_paneli.geri_al(belirtec)

    def hafiza_bekleyenleri_uygula(self):
        """Panel kapanınca: süresi dolmamış silme/düzenlemeler şimdi uygulansın."""
        from . import hafiza_paneli
        return hafiza_paneli.bekleyenleri_uygula()

    # ---- ⚙ Ekran kartı hızlandırması (NVIDIA): indirme yalnız bu düğmelerle başlar, sesli komutla başlamaz
    def gpu_durumu(self):
        if self._gpu is None:
            return {"kod": "hazir_degil", "mesaj": "Lotus henüz başlatılıyor…", "indir": False, "iptal": False,
                    "kaldir": False}
        return self._gpu.durum()

    def gpu_indir(self):
        return self._gpu.indir() if self._gpu is not None else {"ok": False, "mesaj": "Lotus henüz başlatılıyor…"}

    def gpu_iptal(self):
        return self._gpu.iptal() if self._gpu is not None else {"ok": False, "mesaj": ""}

    def gpu_kaldir(self):
        return self._gpu.kaldir() if self._gpu is not None else {"ok": False, "mesaj": "Lotus henüz başlatılıyor…"}

    def guncelleme_secim(self, etiket, secim):
        """Yeni sürüm kartındaki düğmeler: "ac" | "sonra" | "atla". Sayfa adresini Python kurar (sabit önek)."""
        if self._guncelleme is None:
            return False
        return self._guncelleme.secim(str(etiket or ""), str(secim or ""))

    def kurulum_atla(self):
        """İlk kurulumdaki 'Şimdilik anahtarsız dene': anahtar olmadan deneme modunda başla. Seçim hatırlanır
        (sonraki açılışlarda kurulum ekranı yeniden gelmez; anahtar ⚙ ayarlarından her zaman eklenebilir)."""
        hud_ayari_yaz("deneme_secildi", True)
        if self._kurulum_bitti is not None:
            self._kurulum_bitti.set()
        return {"ok": True, "mesaj": "Deneme modunda başlatılıyor…"}

    def ayar_kaydet(self, anahtar, sehir, groq_anahtar=""):
        """Anahtarları (girildiyse) dener, geçerliyse kaydeder. {'ok', 'mesaj', 'yeniden'} döndürür.
        groq_anahtar: isteğe bağlı yedek beyin anahtarı; boşsa kayıtlı olana dokunulmaz."""
        from . import kurulum
        anahtar, sehir = str(anahtar or "").strip(), str(sehir or "").strip()
        groq_anahtar = str(groq_anahtar or "").strip()
        groq_mesaji = ""
        if groq_anahtar:
            gecerli, groq_mesaji = kurulum.groq_anahtar_dene(groq_anahtar)
            if not gecerli:
                return {"ok": False, "mesaj": groq_mesaji, "yeniden": False}
        if anahtar:
            gecerli, mesaj = kurulum.anahtar_dene(anahtar)
            if not gecerli:
                return {"ok": False, "mesaj": mesaj, "yeniden": False}
        else:
            from . import config
            ilk_kurulum = self._kurulum_bitti is not None and not self._kurulum_bitti.is_set()
            if not (config.GEMINI_API_KEY or config.GROQ_API_KEY or groq_anahtar) and ilk_kurulum:
                return {"ok": False, "yeniden": False,
                        "mesaj": "Önce bir anahtar yapıştır ya da “Şimdilik anahtarsız dene”yi seç."}
            mesaj = "Ayarlar kaydedildi."
        from .anahtarlar import AnahtarHatasi, maskele
        try:
            kurulum.kaydet(anahtar or None, sehir or None, groq_anahtar or None)
        except AnahtarHatasi as e:
            logging.warning("Anahtar kaydedilemedi: %s", maskele(e))
            return {"ok": False, "yeniden": False,
                    "mesaj": "Anahtar Windows Credential Manager'a kaydedilemedi. Lotus'u yeniden açıp tekrar dene."}
        if groq_mesaji:
            mesaj = f"{mesaj} {groq_mesaji}" if anahtar else groq_mesaji + " Ayarlar kaydedildi."
        ilk = self._kurulum_bitti is not None and not self._kurulum_bitti.is_set()
        if ilk:
            self._kurulum_bitti.set()  # ilk kurulum: Lotus hemen başlasın
            return {"ok": True, "mesaj": mesaj + " Lotus başlatılıyor…", "yeniden": False}
        if (anahtar or groq_anahtar) and self._mod in ("deneme", "groq") and not (self._mod == "groq" and not anahtar):
            # deneme / sadece Groq modundayken anahtar eklendi: yeniden başlatmadan normal moda geçilir
            self._kuyruk.put(("anahtar_eklendi",))
            return {"ok": True, "mesaj": mesaj + " Normal moda geçiliyor…", "yeniden": False}
        return {"ok": True, "mesaj": mesaj, "yeniden": True}

    def anahtar_sil(self, tur):
        """Ayarlardaki 'Anahtarı sil' düğmesi (tur: "gemini" ya da "groq")."""
        from . import kurulum
        return kurulum.anahtar_sil(tur)

    # ---- sorun bildirme
    def sorun_raporu(self):
        """Ayarlardaki 'Sorun raporu oluştur': konuşmalardan ve kişisel bilgilerden temizlenmiş raporu masaüstüne
        yazar, Gezgin'de seçili gösterir. {'ok', 'mesaj', 'dosya'} döndürür."""
        from . import sorun_raporu
        try:
            yol = sorun_raporu.raporla()
        except Exception as e:  # noqa: BLE001
            logging.exception("Sorun raporu oluşturulamadı")
            return {"ok": False, "mesaj": f"Rapor oluşturulamadı ({type(e).__name__}).", "dosya": ""}
        return {"ok": True, "dosya": yol.name,
                "mesaj": f"Rapor masaüstüne kaydedildi: {yol.name}. Göndermeden önce açıp bakabilirsin."}

    def kayit_klasoru(self):
        """Ayarlardaki 'Kayıt klasörünü aç': veri klasörünü (lotus.log, hafıza, ayarlar) Gezgin'de açar."""
        from . import config
        try:
            os.startfile(str(config.VERI))
            return True
        except OSError:
            return False

    def sorun_sitesi(self):
        """'Sorun bildir' bağlantısı: GitHub Issues (lotus/surum.py)."""
        import webbrowser
        from . import surum
        webbrowser.open(surum.SORUN_ADRESI)

    def yeniden_baslat(self):
        """Ayarlar değişince Lotus'u kapatıp yeniden açar."""
        from . import kurulum
        from .yetenekler import gorme
        gorme.kapat("lotus", bekle=1.0)
        kurulum.yeniden_baslat()
        self._pencere.destroy()
