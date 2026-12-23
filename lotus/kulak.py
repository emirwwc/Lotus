"""Kulak: mikrofonu dinler, konuşmayı yakalar, Whisper ile yazıya döker."""
import logging
import queue
import re
import threading
import time
from collections import deque

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

from . import config, durum, gpu, mikrofon
from .yardimci import tr_sade

ORNEK_HIZI = 16000
BLOK = 480  # 30 ms
KUYRUK_SINIRI = 1000  # ~30 sn ses; dolarsa en eski blok atılır (bellek sınırsız büyümesin)
BLOK_SN = BLOK / ORNEK_HIZI

# Whisper'a bağlam: tek kelime yerine doğal komut cümleleri vermek tanımayı belirgin şekilde iyileştiriyor
IPUCU = "Lotus, saat kaç? Lotus, not defterini aç. Lotus, yarın hava nasıl? Lotus, sesi yüzde elli yap."
IPUCU_EN = "Lotus, how are you today? I went to the market yesterday. What does this word mean?"


def _dil_ayari() -> tuple:
    """(dil, ipucu): İngilizce pratik modunda dil otomatik algılanır (kullanıcı Türkçe de araya girebilir)."""
    return (None, IPUCU_EN) if durum.dil == "en" else ("tr", IPUCU)

ARA_ARALIK = 0.9  # canlı altyazı: konuşma sürerken kaç saniyede bir ara metin çıkarılsın
# Canlı altyazı penceresi: Lotus dinlemiyorken sadece "Lotus" geçiyor mu diye son birkaç saniyeye bakılır (az iş);
# "Lotus" duyulunca ya da takip süresindeyken (altyazı ekranda) son 8 sn yazıya dökülür.
ARA_DAR_SN = 3.0
ARA_GENIS_SN = 8.0

# Whisper'ın sessizlik/gürültüde uydurduğu bilinen Türkçe cümleler
HALUSINASYONLAR = ("altyazı", "abone ol", "izlediğiniz için", "teşekkürler.", "m.k.")


def _normalize(metin: str) -> str:
    metin = metin.lower()
    for a, b in zip("çğıöşüâî", "cgiosuai"):
        metin = metin.replace(a, b)
    return re.sub(r"[^a-z0-9 ]", " ", metin)


# "Lotus", "Lotüs", "Lotos", "Lötus", "Lotus'a"... gibi duyulma biçimleri
UYANDIRMA = re.compile(r"\blot[ou]s\w*")


def _mesafe(a: str, b: str) -> int:
    """Levenshtein (düzenleme) mesafesi."""
    onceki = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        simdiki = [i]
        for j, cb in enumerate(b, 1):
            simdiki.append(min(onceki[j] + 1, simdiki[j - 1] + 1, onceki[j - 1] + (ca != cb)))
        onceki = simdiki
    return onceki[-1]


def _uyandirma_kelimesi_mi(kelime: str, tolerans: int) -> bool:
    k = _normalize(kelime).strip()
    if not k:
        return False
    if UYANDIRMA.search(k):
        return True
    k = k.split()[0]
    if tolerans <= 1 and not k.startswith("l"):
        return False  # kesin kontrolde "kötüsü" (kotus) gibi gerçek kelimeler uyandırmasın
    # "lotis", "lodus", "lots"... (eklerle birlikte: "lodusa")
    return 3 <= len(k) <= 9 and min(_mesafe(k[:n], "lotus") for n in range(3, min(len(k), 7) + 1)) <= tolerans


def uyandirma_ayikla(metin: str, tolerans: int = 1):
    """Metinde uyandırma kelimesi varsa ondan sonraki komutu döndürür ('' olabilir), yoksa None.
    tolerans: "Lotus"tan kaç harf farkı kabul edilir (yanlış duyulmalar için)."""
    kelimeler = metin.split()
    for i, k in enumerate(kelimeler):
        if _uyandirma_kelimesi_mi(k, tolerans):
            return " ".join(kelimeler[i + 1:]).strip(" ,.!?;:-")
    return None


_HALUSINASYONLAR_SADE = tuple(tr_sade(h) for h in HALUSINASYONLAR)


def halusinasyon_mu(metin: str) -> bool:
    m = tr_sade(metin).strip()
    return len(m) < 2 or any(h in m for h in _HALUSINASYONLAR_SADE)


class Kulak:
    _engel = None  # mikrofon izni denetimi (None: Windows kayıt defteri); testler değiştirir
    _yeniden_aralik = mikrofon.YENIDEN_DENEME

    def __init__(self, agiz, arayuz):
        self.agiz = agiz
        self.arayuz = arayuz
        self.susturuldu = False
        self.diger_konusuyor = lambda: False  # ör. canlı modun hoparlörü çalıyorsa True döner
        arayuz.bilgi(f"Ses tanıma modeli yükleniyor ({config.WHISPER_MODEL})…")
        # Ekran kartı mı işlemci mi (WHISPER_DEVICE; otomatikte ekran kartı alt süreçte, zaman sınırlı denenir)
        modeller = [config.WHISPER_MODEL] + ([config.UYANDIRMA_MODELI] if config.UYANDIRMA_MODELI else [])
        secim = gpu.secim_yap(modeller)
        self.cihazlar = {m: s.cihaz for m, s in secim.items()}
        self.cihaz_nedenleri = {m: s.neden for m, s in secim.items()}  # ⚙ ekran kartı durumu için
        logging.warning("Whisper cihazı: %s", ", ".join(f"{m}={s.cihaz} ({s.neden})" for m, s in secim.items()))
        s = secim[config.WHISPER_MODEL]
        # cpu_threads: modelin kullanabileceği çekirdek sayısı (oyun/diğer işler için işlemciye yer kalsın)
        self.model = WhisperModel(config.WHISPER_MODEL, device=s.cihaz, compute_type=s.hesap,
                                  cpu_threads=config.WHISPER_CEKIRDEK)
        # Her konuşmayı büyük modelle yazıya dökmek pahalı: önce küçük modelle "Lotus" var mı diye bak
        self.hizli = None
        if config.UYANDIRMA_MODELI:
            h = secim[config.UYANDIRMA_MODELI]
            self.hizli = WhisperModel(config.UYANDIRMA_MODELI, device=h.cihaz, compute_type=h.hesap,
                                      cpu_threads=config.UYANDIRMA_CEKIRDEK)
        self.kuyruk: queue.Queue = queue.Queue(maxsize=KUYRUK_SINIRI)
        self.gurultu = 0.005
        self.akis = None
        self.mikrofon_durumu = None  # mikrofon.TAMAM / IZIN_YOK / YOK / MESGUL / HATA
        self.yeniden = None
        # Canlı altyazı: konuşma sürerken küçük modelle ara metin çıkarılır ve bu fonksiyona verilir
        self.ara_metin = None  # ara_metin(metin: str) ya da None (kapalı)
        self._ara_tur = 0  # her yeni konuşma parçasında artar; eski parçanın geç gelen sonucu atılır
        self._ara_calisiyor = False
        self._genis_tur = -1  # "Lotus" duyulan konuşma parçası: bu parçada altyazı geniş pencereyle çıkarılır
        # Lotus şu an dinliyor mu (takip süresi)? Dinliyorsa altyazı baştan geniş pencereyle çıkarılır.
        self.altyazi_genis = lambda: False
        # Canlı altyazı bu konuşma parçasında "Lotus"u duyunca çağrılır (ör. Live'a önceden bağlanmak için).
        self.uyandirma_duyuldu = None
        # Son dönen konuşma parçasında canlı altyazı "Lotus"u yakaladı mı (yakaladıysa ön kontrol gereksiz)
        self.altyazi_lotus = False

    @property
    def esik(self) -> float:
        return min(max(self.gurultu * 3.0, 0.006), 0.05)

    def _geri_cagir(self, indata, frames, zaman, durum):
        blok = indata[:, 0].copy()
        while True:  # ses iş parçacığı beklemez: kuyruk doluysa en eski blok atılır
            try:
                self.kuyruk.put_nowait(blok)
                return
            except queue.Full:
                try:
                    self.kuyruk.get_nowait()
                except queue.Empty:
                    pass

    def _akis_ac(self):
        akis = sd.InputStream(samplerate=ORNEK_HIZI, channels=1, dtype="float32",
                              blocksize=BLOK, callback=self._geri_cagir)
        try:
            akis.start()
        except BaseException:
            akis.close()
            raise
        return akis

    def mikrofonu_ac(self) -> bool:
        """Mikrofonu açmayı dener. Açılamazsa HUD'da nedeni (izin kapalı / mikrofon yok / başka uygulamada) kalıcı
        uyarı olarak görünür ve False döner; yazı kutusuyla kullanım sürer."""
        d, akis = mikrofon.dene(self._akis_ac, self._engel)
        onceki, self.mikrofon_durumu = getattr(self, "mikrofon_durumu", None), d
        if d == mikrofon.TAMAM:
            self.akis = akis
            if onceki not in (None, mikrofon.TAMAM):
                self.arayuz.mikrofon(None)
                self.arayuz.bilgi(mikrofon.BAGLANDI)
            return True
        if d != onceki:
            self.arayuz.mikrofon(mikrofon.MESAJLAR[d], d)
        return False

    def basla(self) -> None:
        """Mikrofonu açar ve ortam sesini ölçer. Mikrofon açılamazsa Lotus çökmez: uyarı gösterilir, mikrofon
        YENIDEN_DENEME saniyede bir arka planda yeniden denenir (izin sonradan açılırsa yeniden başlatmak gerekmez)."""
        if not self.mikrofonu_ac():
            self.yeniden = mikrofon.YenidenDeneyici(self.mikrofonu_ac, self._yeniden_aralik)
            self.yeniden.basla()
            return
        self.arayuz.bilgi("Ortam sesi ölçülüyor…")
        olcumler = []
        bas = time.time()
        while time.time() < bas + 1.3:
            try:
                blok = self.kuyruk.get(timeout=0.2)
                if time.time() > bas + 0.3:  # mikrofon ilk anlarda sıfır veriyor, atla
                    olcumler.append(float(np.sqrt(np.mean(blok ** 2))))
            except queue.Empty:
                pass
        if olcumler:
            self.gurultu = float(np.median(olcumler))
        print(f"Mikrofon hazır (gürültü {self.gurultu:.4f}, eşik {self.esik:.4f})")

    def durdur(self) -> None:
        if getattr(self, "yeniden", None) is not None:
            self.yeniden.durdur()
        if self.akis:
            self.akis.stop()
            self.akis.close()

    def _bosalt(self) -> None:
        while not self.kuyruk.empty():
            try:
                self.kuyruk.get_nowait()
            except queue.Empty:
                break

    def konusma_bekle(self, kontrol, azami_sn: float = 15.0):
        """Konuşma ya da yazılı komut gelene kadar bekler.
        kontrol(): her ~100 ms'de çağrılır; yazılı komut varsa metni döndürür.
        Dönüş: ("yazi", metin) veya ("ses", numpy dizisi)."""
        onceki = deque(maxlen=10)  # konuşmanın başı kesilmesin diye 300 ms önü
        kayit = []
        konusuyor = False
        ses_say = sessiz_say = 0
        son_kontrol = son_ara = 0.0
        while True:
            if not konusuyor and time.time() - son_kontrol > 0.1:
                son_kontrol = time.time()
                yazi = kontrol()
                if yazi:
                    return "yazi", yazi
            # Kendi sesini duymasın; mikrofon kapalıysa da dinleme
            if (self.susturuldu or self.agiz.konusuyor.is_set() or self.diger_konusuyor()
                    or time.time() - self.agiz.son_bitis < 1.0):
                self._bosalt()
                onceki.clear()
                kayit, konusuyor, ses_say = [], False, 0
                if self.susturuldu:
                    self.arayuz.seviye(0.0)
                time.sleep(0.05)
                continue
            try:
                blok = self.kuyruk.get(timeout=0.1)
            except queue.Empty:
                continue
            rms = float(np.sqrt(np.mean(blok ** 2)))
            self.arayuz.seviye(min(1.0, (rms / 0.06) ** 0.7))
            if not konusuyor:
                onceki.append(blok)
                if rms > self.esik:
                    ses_say += 1
                else:
                    ses_say = 0
                    self.gurultu = 0.98 * self.gurultu + 0.02 * rms  # ortama uyum sağla
                if ses_say >= 3:
                    konusuyor, kayit, sessiz_say = True, list(onceki), 0
                    self._ara_tur += 1
                    son_ara = time.time()
            else:
                kayit.append(blok)
                sessiz_say = sessiz_say + 1 if rms < self.esik * 0.8 else 0
                if (self.ara_metin and not durum.oyun_modu and not self._ara_calisiyor
                        and time.time() - son_ara >= ARA_ARALIK and len(kayit) * BLOK_SN >= 0.8):
                    son_ara = time.time()
                    self._ara_baslat(np.concatenate(kayit), self._ara_tur)
                if sessiz_say * BLOK_SN >= config.SESSIZLIK_SN or len(kayit) * BLOK_SN >= azami_sn:
                    # zaman çizelgesi (lotus/zaman.py): son sesli blok ve sessizliğin algılandığı an
                    self.sessizlik_zamani = time.time()
                    self.konusma_bitisi = self.sessizlik_zamani - sessiz_say * BLOK_SN
                    self.altyazi_lotus = self._genis_tur == self._ara_tur  # altyazı bu parçada "Lotus" duydu
                    ses = np.concatenate(kayit)
                    self._ara_tur += 1  # bu parçanın gecikmeli ara sonucu artık gösterilmesin
                    self.arayuz.seviye(0.0)
                    if len(ses) >= 0.4 * ORNEK_HIZI:
                        return "ses", ses
                    onceki.clear()
                    kayit, konusuyor, ses_say = [], False, 0

    def _ara_baslat(self, ses: np.ndarray, tur: int) -> None:
        """Konuşma sürerken ara metni arka planda çıkarır; tek seferde bir tane çalışır.
        Lotus dinlemiyorken son ARA_DAR_SN saniyeye bakılır (altyazı zaten sadece "Lotus" geçerse gösterilir).
        "Lotus" duyulunca aynı ses hemen son ARA_GENIS_SN saniyeyle yeniden çıkarılır; böylece ekrana giden
        altyazı eskisiyle aynı kalır ve o konuşma parçası bitene kadar geniş pencere kullanılır."""
        self._ara_calisiyor = True

        def calis():
            try:
                genis = tur == self._genis_tur or self.altyazi_genis()
                metin = self.hizli_metin(ses[-int((ARA_GENIS_SN if genis else ARA_DAR_SN) * ORNEK_HIZI):]).strip()
                if not genis and uyandirma_ayikla(metin, tolerans=2) is not None and tur == self._ara_tur:
                    self._genis_tur = tur
                    duyuldu = getattr(self, "uyandirma_duyuldu", None)
                    if duyuldu is not None:
                        try:
                            duyuldu()
                        except Exception:  # noqa: BLE001
                            logging.exception("uyandirma_duyuldu")
                    if len(ses) > ARA_DAR_SN * ORNEK_HIZI:  # daha uzun ses varsa geniş pencereyle yeniden çıkar
                        metin = self.hizli_metin(ses[-int(ARA_GENIS_SN * ORNEK_HIZI):]).strip()
                if metin and tur == self._ara_tur and self.ara_metin and not halusinasyon_mu(metin):
                    self.ara_metin(metin)
            except Exception:
                pass
            finally:
                self._ara_calisiyor = False
        threading.Thread(target=calis, daemon=True).start()

    def hizli_metin(self, ses: np.ndarray) -> str:
        """Küçük modelle hızlı ve kaba yazıya dökme (~0,4 sn): uyandırma ve 'sus' kontrolü için."""
        model = self.hizli or self.model
        dil, ipucu = _dil_ayari()
        parcalar, _ = model.transcribe(ses, language=dil, beam_size=1, initial_prompt=ipucu,
                                       without_timestamps=True, condition_on_previous_text=False)
        return " ".join(p.text for p in parcalar)

    def konusma_var_mi(self, ses: np.ndarray) -> bool:
        """Seste insan konuşması var mı (bilgisayarda, Silero VAD; klavye/kapı sesi sayılmaz)? Hata olursa True."""
        try:
            from faster_whisper.vad import get_speech_timestamps
            return bool(get_speech_timestamps(ses, min_speech_duration_ms=150))
        except Exception:  # noqa: BLE001
            return True

    def uyandirma_var_mi(self, ses: np.ndarray) -> bool:
        """Hızlı ön kontrol: asıl (yavaş) modeli sadece uyandırma kelimesi varsa çalıştırmak için."""
        if self.hizli is None:
            return True
        metin = self.hizli_metin(ses)
        # ön kontrol bilerek toleranslı (2 harf farkı): yanlış alarmı zaten asıl model eler
        var = uyandirma_ayikla(metin, tolerans=2) is not None
        if not var and metin.strip():
            print(f"  (ön kontrol eledi, {len(ses) / ORNEK_HIZI:.1f} sn, {len(metin.strip())} karakter)")  # söz yazılmaz
        return var

    def yaziya_dok(self, ses: np.ndarray) -> str:
        dil, ipucu = _dil_ayari()
        parcalar, _ = self.model.transcribe(ses, language=dil, beam_size=5, vad_filter=True,
                                            initial_prompt=ipucu)
        metin = " ".join(p.text for p in parcalar).strip()
        return "" if halusinasyon_mu(metin) else metin
