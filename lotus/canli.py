"""Canlı: Gemini Live ile gerçek zamanlı sesli sohbet.

Bir "sohbet penceresi" şöyle işler: uyandırma kelimesinden sonra Live bağlantısı açılır, mikrofon sesi
doğrudan Gemini'ye akar, cevap sesi anında hoparlörden çalar. Kimse TAKIP_SURESI kadar konuşmazsa
bağlantı kapanır ve Lotus yeniden "Lotus" kelimesini beklemeye döner.
"""
import asyncio
import contextlib
import logging
import queue
import re
import threading
import time
from collections import deque

import numpy as np
import sounddevice as sd
from google import genai
from google.genai import types

from . import config, dis_icerik, durum, zaman
from .arayuz import bilgi_gizli
from .beyin import sistem_metni
from .uzun_hafiza import Satir
from .yardimci import kapanis_mi, sistem_mesaji, tr_sade
from .yetenekler import duygu, gorme, link_kontrol

CIKIS_HIZI = 24000  # Live 24 kHz 16-bit mono PCM döndürür
SUS_KELIMELERI = {"sus", "dur", "yeter", "kes", "sessiz", "durdur", "tamam"}
SESSIZ_ARACLAR = {"duygu_goster"}  # HUD ipucunda "Araç: …" yazmasın (yalnız ifade değişir)


class Hoparlor:
    """Live'dan gelen ses parçalarını kesintisiz çalar; söz kesilince anında susar."""

    def __init__(self, arayuz, sessiz: bool = False):
        self.arayuz = arayuz
        self.sessiz = sessiz
        self._tampon = bytearray()
        self._kilit = threading.Lock()
        self.son_ses = 0.0
        self.kayit = bytearray()  # sessiz modda (testlerde) sesi biriktirir
        if not sessiz:
            self.akis = sd.OutputStream(samplerate=CIKIS_HIZI, channels=1, dtype="int16",
                                        blocksize=1200, callback=self._geri_cagir)
            self.akis.start()

    def _geri_cagir(self, outdata, frames, zaman, durum):
        n = frames * 2
        with self._kilit:
            parca = bytes(self._tampon[:n])
            del self._tampon[:n]
        if len(parca) < n:
            parca += b"\0" * (n - len(parca))
        dizi = np.frombuffer(parca, dtype=np.int16)
        outdata[:, 0] = dizi
        if dizi.any():
            self.son_ses = time.time()
            self.arayuz.seviye(min(1.0, float(np.sqrt(np.mean((dizi / 32768.0) ** 2))) * 4))
        elif time.time() - self.son_ses < 0.2:
            self.arayuz.seviye(0.0)

    def ekle(self, veri: bytes) -> None:
        if self.sessiz:  # gerçekten çalmadan, çalıyormuş gibi süre say
            self.kayit += veri
            self.son_ses = max(self.son_ses, time.time()) + len(veri) / (CIKIS_HIZI * 2)
            return
        with self._kilit:
            self._tampon += veri

    def temizle(self) -> None:
        with self._kilit:
            self._tampon.clear()
        if self.sessiz:
            self.son_ses = time.time()
        self.arayuz.seviye(0.0)

    @property
    def caliyor(self) -> bool:
        with self._kilit:
            dolu = len(self._tampon) > 0
        return dolu or time.time() - self.son_ses < 0.35


# Kamera yalnız açtırıldığında (gorme.BeklemeCevabi) modelin söyleyebileceği kısa söz: en fazla 4 kelime ve hepsi bu
# listeden. Başka bir şey söylerse (gördüğünü anlatırsa, "ne göstermek istersin" derse) sesi hiç çalınmaz.
ACILIS_SOZLERI = {"actim", "acildi", "acik", "acildim", "kamera", "kamerayi", "tamam", "tamamdir", "peki", "oldu", "hazir",
                  "bakiyorum", "dinliyorum", "seni", "simdi", "buyur", "evet"}
ACILIS_BEKLEME = 8.0  # sn: model bu sürede hiç konuşmazsa koruma kalkar (sonraki cevap etkilenmesin)


def sure_sn(metin) -> float:
    """Sunucunun süresi ("50s", "9.5s") -> saniye; okunamazsa 0."""
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*s?\s*$", str(metin or ""))
    return float(m.group(1)) if m else 0.0


def acilis_sozu_mu(metin: str) -> bool:
    kelimeler = re.findall(r"\w+", tr_sade(metin))
    return 0 < len(kelimeler) <= 4 and all(k in ACILIS_SOZLERI for k in kelimeler)


YENIDEN_BAGLANMA_SINIRI = 10.0  # sn: kamera açıkken kopan oturumun yerine yenisi bu sürede açılamazsa deneme başarısız
SOZ_BLOKLARI = 350              # bağlantı koparsa yeniden gönderilecek cevapsız sözün üst sınırı (~10 sn ses)

ON_BAGLANTI_SURESI = 20.0  # sn: önceden açılan oturuma bu sürede komut gelmezse sessizce kapanır


class _OnBaglanti:
    """Uyandırma kelimesi duyulunca, yazıya dökmeyle paralel açılan Live oturumu. Komut metni gelene kadar
    oturuma hiçbir kullanıcı içeriği (metin/ses) gönderilmez; iptal edilirse sessizce kapanır."""

    def __init__(self):
        self.kuyruk: queue.Queue = queue.Queue()  # komut metni ya da None (iptal)
        self.bitti = threading.Event()
        self.hata = None
        self.gonderildi = False  # komut oturuma gönderildi mi


class Canli:
    def __init__(self, arayuz, kulak, araclar: list, hafiza, gecmis: list, sessiz: bool = False, onay=None,
                 yeni_komut=None):
        """yeni_komut(): oturum içinde kullanıcı yeni bir şey söyleyince/yazınca çağrılır (iki kez çalışma
        korumasının kaydı her komutta sıfırlansın; aynı oturumdaki farklı komutlarda aynı çağrı engellenmez)."""
        self.onay = onay
        self._yeni_komut = yeni_komut or (lambda: None)
        self.arayuz = arayuz
        self.kulak = kulak
        self.hafiza = hafiza
        self.gecmis = gecmis
        self.client = genai.Client(api_key=config.GEMINI_API_KEY,
                                   http_options=types.HttpOptions(api_version="v1beta"))
        self.araclar = {f.__name__: f for f in araclar}
        self.bildirimler = [types.FunctionDeclaration.from_callable(client=self.client, callable=f)
                            for f in araclar]
        self.hoparlor = Hoparlor(arayuz, sessiz)
        self.kapat_istendi = False
        self.cevap_alindi = False
        # surekli=False (SADECE_ISIMLE): her oturum tek bir soru-cevaptır; mikrofon Gemini'ye sadece
        # onay kartı açıkken (evet/hayır için) akar. True: oturum boyunca mikrofon sürekli akar.
        self.surekli = not config.SADECE_ISIMLE
        kulak.diger_konusuyor = lambda: self.hoparlor.caliyor
        self.sus_istendi = False
        self._sus_kayit = None
        self._sus_sessiz = 0
        self._sus_isleniyor = False
        self._on = None  # _OnBaglanti
        self._on_kilit = threading.Lock()

    def _ayar(self) -> types.LiveConnectConfig:
        return types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            system_instruction=sistem_metni(self.hafiza, self.gecmis),
            # LIVE_SES boşsa modelin varsayılan sesi (model koruması: seçilen ses yeni modelde yoksa)
            speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=config.LIVE_SES))) if config.LIVE_SES
            else None,
            tools=[types.Tool(function_declarations=self.bildirimler)],
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            # Görüntülü oturum sıkıştırmasız toplam 2 dk ile sınırlı (ai.google.dev live-api/session-management);
            # kayan pencere bu sınırı kaldırır. Bağlantı ömrü yine sınırlıdır (~10 dk): kamera açıkken koparsa ya da
            # sunucu "go_away" derse main.py kamera_surdur ile yeni oturum açar.
            context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
        )

    # ---- dışarıdan çağrılan
    def _sifirla(self) -> None:
        self.kapat_istendi = False
        self.cevap_alindi = False
        self.sus_istendi = False
        self._sus_kayit = None

    def on_baglan(self, yazili_al) -> bool:
        """Uyandırma duyuldu: oturumu şimdiden aç (yazıya dökme sürerken). Zaten açılıyorsa bir şey yapmaz."""
        with self._on_kilit:
            if self._on is not None and not self._on.bitti.is_set():
                return False
            on = _OnBaglanti()
            self._on = on

        def calis():
            try:
                asyncio.run(self._sohbet(None, yazili_al, on))
            except BaseException as e:  # noqa: BLE001  bağlantı hatası: sohbet() fırlatır, yönlendirici klasiğe geçer
                on.hata = e
            finally:
                on.bitti.set()
        threading.Thread(target=calis, daemon=True, name="live-on-baglanti").start()
        return True

    def on_iptal(self) -> None:
        """Uyandırma yanlış çıktı (ya da komut Live'a gitmeyecek): önceden açılan oturum sessizce kapansın."""
        with self._on_kilit:
            on, self._on = self._on, None
        if on is not None and not on.gonderildi:
            on.kuyruk.put(None)

    def sohbet(self, ilk: str, yazili_al) -> None:
        """Bir sohbet penceresi açar; sessizlik olunca döner. Bağlantı hiç kurulamazsa hata fırlatır.
        Önceden açılmış bir oturum varsa komut ona gider (bağlantı süresi beklenmez)."""
        with self._on_kilit:
            on, self._on = self._on, None
        if on is not None and not on.bitti.is_set():
            self._sifirla()
            on.kuyruk.put(ilk)
            on.bitti.wait()
            if on.gonderildi:
                if on.hata is not None and not self.cevap_alindi:
                    raise on.hata
                return
            if on.hata is not None:
                raise on.hata  # bağlantı kurulamadı: yönlendirici klasik moda geçer
            # oturum komut gelmeden kapanmış (süre doldu): aşağıda yeniden bağlan
        self._sifirla()
        asyncio.run(self._sohbet(ilk, yazili_al))

    def kamera_surdur(self, yazili_al) -> bool:
        """Kamera açıkken kopan sohbetin yerine yenisini açar: önce o anki kare, sonra bu arada biriken ses gider.
        Bağlanamazsa False (kamera açık kalır; gorme.surdurulecek() birkaç kez daha denetir)."""
        kamera = gorme.etkin()
        if kamera is None:
            return False
        kamera.deneme_basladi()
        self._sifirla()
        try:
            asyncio.run(self._sohbet(None, yazili_al))
            return True
        except Exception as e:  # noqa: BLE001
            logging.warning("Canlı oturum yenilenemedi: %s", type(e).__name__)
            return False

    # ---- iç işleyiş
    def _ilk_bekle(self, on: _OnBaglanti):
        try:
            return on.kuyruk.get(timeout=ON_BAGLANTI_SURESI)
        except queue.Empty:
            return None

    async def _sohbet(self, ilk: str | None, yazili_al, on: _OnBaglanti | None = None) -> None:
        self._sen, self._lotus = [], []
        self._arac_gorevleri = set()
        self.arac_calisiyor = False
        self.tur_tamam = False
        self._arac_sonrasi = 0.0  # araç sonucu gönderildi ama model henüz konuşmadıysa gönderim zamanı
        self._acilis = None            # kamera açılış turu: (zaman, söz); ses karar verilene kadar tutulur
        self._acilis_ses = bytearray()
        self._gec_ses = 0.0            # susturulan açılış turunun sesi "bitti"den sonra gelirse bu ana dek atılır
        self._metin_kapali = False     # susturulan açılış turunun kalan yazısı da gösterilmesin
        self._kamera_acildi = False    # bu sohbette kamera açıldı mı
        self._kare_zamani = 0.0        # son kamera karesinin gönderim zamanı
        self._sen_zamani = 0.0         # kullanıcının son sesli sözünün (yazıya dökümünün) zamanı
        self._mikrofon_akti = False    # kamera açıkken mikrofon Gemini'ye aktı mı
        self._soz = deque(maxlen=SOZ_BLOKLARI)  # gönderilen ama cevabı gelmemiş söz (kopunca yeniden gönderilir)
        self._soz_suruyor = False
        self._soz_sonu = 0.0
        self._git = None               # sunucu "go_away" dedi: en geç bu anda oturum yenilenir
        surdurme = ilk is None and on is None
        self.baslangic = time.time()
        self.son_etkinlik = time.time()
        baglaniyor = time.time()
        async with self._baglan(YENIDEN_BAGLANMA_SINIRI if surdurme else None) as s:
            baglandi = time.time()
            if on is not None:  # önceden bağlanıldı: komut metnini bekle (bu sırada hiçbir şey gönderilmez)
                ilk = await asyncio.to_thread(self._ilk_bekle, on)
                if ilk is None:
                    logging.info("Önceden açılan Live oturumu kullanılmadan kapatıldı")
                    return
                on.gonderildi = True
                zaman.bilgi(on_baglanti="evet")
            # zaman çizelgesi: paralel bağlantıda bu anlar yazıya dökmeden önce olabilir (satırda sıralı görünür)
            zaman.isaret("baglaniyor", baglaniyor)
            zaman.isaret("baglandi", baglandi)
            self.baslangic = time.time()
            self.son_etkinlik = time.time()
            if gorme.etkin() is None:
                self.kulak._bosalt()  # kamera açıkken bağlanırken söylenenler atılmaz, oturuma gider
            sohbet = durum.live_oturumu = object()
            if gorme.etkin() is not None:  # klasik yoldan açılmış kamera bu sohbetle sürüyor
                gorme.etkin().canli = True
            hepsi = []
            try:
                if surdurme:
                    self.tur_tamam = True
                    await self._kare_gonder(s)  # yeni oturumun ilk gördüğü şey o anki kare olsun
                else:
                    await self._metin_gonder(s, ilk)
                zaman.isaret("gonderildi")
                al = asyncio.create_task(self._al(s))
                bekci = asyncio.create_task(self._bekci())
                mikrofon = asyncio.create_task(self._mikrofon(s))
                kamera = asyncio.create_task(self._kamera_gonder(s))
                hepsi = [al, bekci, mikrofon, kamera, asyncio.create_task(self._yazili(s, yazili_al)),
                         asyncio.create_task(self._onay_bekcisi())]
                await asyncio.wait([al, bekci, mikrofon, kamera], return_when=asyncio.FIRST_COMPLETED)
            finally:
                if durum.live_oturumu is sohbet:
                    durum.live_oturumu = None  # bundan sonra bu sohbetin isteğiyle kamera açılamaz
                acik = gorme.etkin()
                if acik is not None and not acik.hazir:
                    acik.kapat("oturum")  # kamera daha açılırken sohbet koptu
                elif acik is not None and self.sus_istendi:
                    gorme.duraklat()  # "Lotus sus": kamera açık kalır, yeniden konuşulana kadar gönderim yok
                if self.onay is not None:
                    self.onay.cevapla(False)  # bağlantı kapanırken bekleyen onay kalmasın
                hepsi += self._arac_gorevleri
                for g in hepsi:
                    g.cancel()
                sonuclar = await asyncio.gather(*hepsi, return_exceptions=True)
        while self.hoparlor.caliyor:
            self.kulak._bosalt()  # Lotus'un kendi sesi sonraki oturuma söz diye gitmesin
            await asyncio.sleep(0.05)
        self._sozu_geri_koy()
        if zaman.aktif() is not None:
            zaman.isaret("cevap_bitti")
            zaman.bitir(yol="live")
        self._tur_bitti()
        hata = next((x for x in sonuclar if isinstance(x, Exception) and not isinstance(x, asyncio.CancelledError)), None)
        if hata:
            if not self.cevap_alindi:
                raise hata
            logging.warning("Canlı oturum koptu: %s", hata)

    @contextlib.asynccontextmanager
    async def _baglan(self, sinir: float | None):
        """Live bağlantısı; sinir: bağlanma en fazla bu kadar sn sürsün."""
        self._nesil = durum.baglam_nesli  # talimat bu bağlamla kuruldu (unutma sonrası yenilenir)
        yonetici = self.client.aio.live.connect(model=config.LIVE_MODEL, config=self._ayar())
        async with asyncio.timeout(sinir):
            s = await yonetici.__aenter__()
        try:
            yield s
        finally:
            await yonetici.__aexit__(None, None, None)

    def _surekli_mi(self) -> bool:
        """Mikrofon Gemini'ye sürekli aksın mı. Kamera açıkken evet (takip soruları "Lotus" demeden sorulur), ama
        duraklatıldıysa ya da görüntü yoksa hayır. Kamera kapanınca bu sohbet son cevapla biter (model eski görüntüye
        göre konuşmayı sürdürmesin)."""
        kamera = gorme.etkin()
        if kamera is not None and kamera.hazir:
            self._kamera_acildi = True
            return kamera.gonderilebilir
        return self.surekli and not self._kamera_acildi

    # ---- cevabı gelmemiş söz: bağlantı koparsa kaybolmasın
    def _soz_izle(self, bloklar: list) -> None:
        for b in bloklar:
            if float(np.sqrt(np.mean(b ** 2))) > self.kulak.esik:
                self._soz_suruyor, self._soz_sonu = True, time.time()
            elif self._soz_suruyor and time.time() - self._soz_sonu > 8:
                self._soz_unut()  # cevap gelmedi: söz değil gürültüymüş
            self._soz.append(b)
            if not self._soz_suruyor:
                while len(self._soz) > 15:  # söz başlamadıysa yalnız ~0,45 sn'lik ön pay
                    self._soz.popleft()

    def _soz_unut(self) -> None:
        self._soz.clear()
        self._soz_suruyor = False

    def _sozu_geri_koy(self) -> None:
        """Cevapsız sözü mikrofon kuyruğunun başına koyar; yeni oturum (kopma) ya da yerel dinleyici (söz tam
        duraklarken başladıysa) baştan duyar."""
        kamera = gorme.etkin()
        if (self._soz_suruyor and kamera is not None and kamera.hazir and not kamera.goruntu_yok
                and not self.sus_istendi):
            k = self.kulak.kuyruk
            with k.mutex:
                k.queue.extendleft(reversed(self._soz))
                k.not_empty.notify()
        self._soz_unut()

    # ---- kamera açılış turu: "Açtım." dışında bir şey söylenmesin
    def _acilis_basla(self, soz: str) -> None:
        self._acilis, self._acilis_ses = (time.time(), soz), bytearray()
        self._lotus = []

    def _acilis_birak(self) -> None:
        """Koruma kalkar; tutulan ses çalınır."""
        ses, self._acilis, self._acilis_ses = bytes(self._acilis_ses), None, bytearray()
        if ses:
            self.hoparlor.ekle(ses)

    def _acilis_karar(self) -> None:
        """Açılış turu tamamlandı: kısa sözse çalınır, değilse ses ve yazı atılır."""
        soz, metin = self._acilis[1], "".join(self._lotus)
        if acilis_sozu_mu(metin):
            self._acilis_birak()
        else:
            if not self._acilis_ses:
                self._gec_ses = time.time() + 2.0
            self._acilis, self._acilis_ses = None, bytearray()
            self._lotus, self._metin_kapali = [soz], True
            logging.info("Kamera açılışında fazla konuşma çalınmadı")
        self.arayuz.altyazi("lotus", "".join(self._lotus).strip())
        gorme.etkinlik()  # 30 sn'lik sessizlik sayacı bu sözden sonra işler

    async def _kamera_gonder(self, s) -> None:
        """Kamera açıkken son kareyi saniyede en fazla bir kez Gemini'ye gönderir (kamera ancak onaydan sonra açılır)."""
        while True:
            await asyncio.sleep(0.1)
            kamera = gorme.etkin()
            if kamera is None or not kamera.gonderilebilir:
                continue
            if self._sen and time.time() - self._sen_zamani > 0.3 and gorme.kapat_istegi_mi("".join(self._sen)):
                gorme.kapat("kullanici")  # modelin aracı çağırmasını bekleme
                continue
            if time.time() - self._kare_zamani < gorme.GONDERIM_ARALIGI:
                continue
            await self._kare_gonder(s)

    async def _kare_gonder(self, s) -> None:
        kamera = gorme.etkin()
        if kamera is None or not kamera.gonderilebilir:
            return
        kare = await asyncio.to_thread(kamera.gemini_karesi)
        if kare is None or not kamera.gonderilebilir:  # bu arada kapandı ya da duraklatıldı
            return
        self._kare_zamani = time.time()
        await s.send_realtime_input(video=types.Blob(data=kare, mime_type="image/jpeg"))
        kamera.gonderildi()

    async def _metin_gonder(self, s, metin: str) -> None:
        parcalar = [types.Part(text=metin)]
        kare = await asyncio.to_thread(gorme.soru_karesi)  # kamera açıksa yazılı soru o anki kareyle gider
        kamera = gorme.etkin()
        if kare is not None and kamera is not None:
            parcalar.insert(0, types.Part.from_bytes(data=kare, mime_type="image/jpeg"))
            self._kare_zamani = time.time()
            kamera.gonderildi()
        elif kamera is not None and kamera.hazir and not gorme.kendiliginden_mi():
            parcalar.append(types.Part(text=gorme.GORUNTU_YOK_NOTU))
        await s.send_client_content(turns=types.Content(role="user", parts=parcalar),
                                    turn_complete=True)
        self.son_etkinlik = time.time()
        self.tur_tamam = False
        self._gec_ses = 0.0

    async def _al(self, s) -> None:
        while True:
            async for m in s.receive():
                if m.data:
                    zaman.isaret("ilk_ses")
                    self.cevap_alindi = True
                    self._soz_unut()
                    self._saglam()
                    self._arac_sonrasi = 0.0
                    self._sen_yaz()  # kullanıcının sözü cevap başlarken HUD'a düşsün
                    if (self._acilis is not None and not self._acilis_ses
                            and time.time() - self._acilis[0] > ACILIS_BEKLEME):
                        self._acilis_birak()
                    if self._acilis is not None:
                        self._acilis_ses += m.data  # karar tur bitince (model sesi gerçek zamandan hızlı üretir)
                    elif not self._metin_kapali and time.time() >= self._gec_ses:
                        self.hoparlor.ekle(m.data)
                sc = m.server_content
                if sc:
                    if sc.interrupted:
                        self.hoparlor.temizle()
                        if self._acilis is not None:  # kullanıcı araya girdi: açılış sözü bitti, sıradaki cevap serbest
                            self._acilis, self._acilis_ses, self._lotus = None, bytearray(), []
                        self._metin_kapali, self._gec_ses = False, 0.0
                    if sc.input_transcription and sc.input_transcription.text:
                        self._gec_ses = 0.0  # yeni soru: bundan sonraki ses onun cevabı
                        if zaman.aktif() is None:  # oturum içinde mikrofonla gelen yeni tur
                            zaman.basla(kaynak="live-devam")
                            zaman.isaret("soz_geldi")
                        self._sen.append(sc.input_transcription.text)
                        durum.kullanici_sozu = "".join(self._sen).strip()  # oturumda konuşan kullanıcı (görme araçları)
                        self.son_etkinlik = self._sen_zamani = time.time()
                        if gorme.etkin() is not None:
                            gorme.surdur()
                            self._saglam()
                            # Kullanıcı açılıştan sonra sordu, model hiç "Açtım" demedi: gelen ses sorunun cevabıdır.
                            # (Açma cümlesinin geç gelen yazıya dökümü korumayı kaldırmasın diye kısa pay bırakılır.)
                            if self._acilis is not None and time.time() - self._acilis[0] > 1.5:
                                self._acilis_birak()
                            self.tur_tamam = False  # takip sorusu: kamera kapansa da cevabı beklensin
                        self.arayuz.altyazi("sen", "".join(self._sen).strip())
                    if sc.output_transcription and sc.output_transcription.text and not self._metin_kapali:
                        self._lotus.append(sc.output_transcription.text)
                    if (sc.output_transcription and sc.output_transcription.text and self._acilis is None
                            and not self._metin_kapali):
                        self.arayuz.altyazi("lotus", re.sub(r"</?\w+>", "", "".join(self._lotus)).strip())
                    # "Üretim bitti" sesten önce gelebilir; ses gelmeden karar yalnız tur bitince verilir
                    bitti = sc.turn_complete or (getattr(sc, "generation_complete", None) and self._lotus
                                                 and self._acilis_ses)
                    if self._acilis is not None and bitti and (self._acilis_ses or self._lotus):
                        self._acilis_karar()
                    if sc.turn_complete:
                        self._metin_kapali = False
                        self._tur_bitti()
                        # Hızlı biten araçta, araç çağrısı turunun "bitti" mesajı sonuç gönderildikten sonra
                        # gelebilir; o an model henüz cevaba başlamadı, oturumu kapatma.
                        if not self.arac_calisiyor and not self._arac_gorevleri and not self._arac_sonrasi:
                            self.tur_tamam = True
                if m.tool_call:
                    self._gec_ses = 0.0
                    self._soz_unut()  # araç çalıştı: kopma olursa aynı komut ikinci kez gönderilmesin
                    if self._acilis is not None:  # başka bir iş de istenmiş: onun cevabı susturulmasın
                        self._acilis_birak()
                    self.tur_tamam = False  # araç sonucundan sonra model konuşmaya devam edecek
                    # ayrı görevde çalıştır: araç onay beklerken de mesaj (ör. sesli "evet") alabilelim
                    g = asyncio.create_task(self._araclari_calistir(s, m.tool_call))
                    self._arac_gorevleri.add(g)
                    g.add_done_callback(self._arac_gorevleri.discard)
                if m.go_away:
                    logging.info("Live oturumu sunucu tarafından kapatılacak")
                    self._git = time.time() + max(0.0, sure_sn(m.go_away.time_left) - 2)

    @staticmethod
    def _saglam() -> None:
        kamera = gorme.etkin()
        if kamera is not None:
            kamera.baglanti_saglam()

    async def _araclari_calistir(self, s, tool_call) -> None:
        self.arac_calisiyor = True
        self.cevap_alindi = True
        if any(fc.name in link_kontrol.ARAC_ADLARI for fc in tool_call.function_calls):
            self._gizli_tur = True  # bu turun sözü (okunan link/SMS) log'a ve geçmişe yazılmaz
        self._sen_yaz()
        yanitlar = []
        bekleme = []  # yalnız kamera açtırıldı (soru yok): söylenecek kısa söz
        try:
            for fc in tool_call.function_calls:
                f = self.araclar.get(fc.name)
                if fc.name not in SESSIZ_ARACLAR:
                    self.arayuz.bilgi(f"Araç: {fc.name}")
                try:
                    sonuc = await asyncio.to_thread(f, **(fc.args or {})) if f else f"Bilinmeyen araç: {fc.name}"
                except Exception as e:
                    logging.exception("Araç hatası: %s", fc.name)
                    sonuc = f"Hata: {e}"
                # Kamera karesi araç yanıtının içinde gider: akıştaki (realtime) kare ilk cevaba yetişmiyor, model
                # görmeden uyduruyordu. Bu arada kamera kapandıysa kare gönderilmez.
                parcalar = None
                if isinstance(sonuc, gorme.BeklemeCevabi):
                    bekleme.append(sonuc.soz)
                kare, kamera = getattr(sonuc, "kare", None), gorme.etkin()
                if isinstance(sonuc, gorme.KareliCevap):
                    sonuc.kare = None  # araç kaydında görüntü kalmasın
                    if kare is not None and kamera is not None:
                        parcalar = [types.FunctionResponsePart(inline_data=types.FunctionResponseBlob(
                            data=kare, mime_type="image/jpeg"))]
                        self._kare_zamani = time.time()
                        kamera.gonderildi()
                        self._kamera_acildi = True
                    elif kamera is None:
                        sonuc = gorme.IPTAL_MESAJI
                yanitlar.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": str(sonuc)
                                                       if isinstance(sonuc, str) else sonuc}, parts=parcalar))
            if bekleme and len(bekleme) == len(yanitlar) and gorme.etkin() is not None:
                self._acilis_basla(bekleme[0])
            await s.send_tool_response(function_responses=yanitlar)
            self._arac_sonrasi = time.time()
        finally:
            self.arac_calisiyor = False
            self.son_etkinlik = time.time()

    async def _onay_bekcisi(self) -> None:
        """Onay kartı açıkken evet/hayır cevabını yerelde (Whisper) dinler; Gemini'ye gönderilmez."""
        while True:
            if self.onay is not None and self.onay.bekliyor and hasattr(self.kulak, "yaziya_dok"):
                await asyncio.to_thread(self._onay_dinle)
            await asyncio.sleep(0.1)

    def _onay_dinle(self) -> None:
        bitti = lambda: "bitti" if not self.onay.bekliyor else None
        while self.onay.bekliyor:
            kart = getattr(self.onay, "_sayac", None)  # söz bu kart açıkken duyuldu
            tur, veri = self.kulak.konusma_bekle(bitti, azami_sn=5)
            if tur != "ses":
                return
            metin = self.kulak.yaziya_dok(veri)
            if metin:
                bilgi_gizli(self.arayuz, f"Duyuldu: {metin}", f"Duyuldu: {len(metin)} karakter")
                self.onay.sesli_cevap(metin, kimlik=kart)

    def sus(self) -> None:
        """Lotus'u hemen susturur ve oturumu bitirir (HUD düğmesi, kısayol tuşu ya da 'Lotus sus')."""
        self.sus_istendi = True
        self.hoparlor.temizle()

    def _sus_dinle(self, bloklar: list) -> None:
        """Lotus konuşurken yüksek sesli bir konuşma yakalarsa yerelde yazıya döküp 'sus/dur/yeter' arar.
        Eşik yüksek tutulur ki hoparlörden gelen Lotus'un kendi sesi tetiklemesin."""
        for blok in bloklar:
            rms = float(np.sqrt(np.mean(blok ** 2)))
            if self._sus_kayit is None:
                if rms > config.SOZ_KESME_ESIGI:
                    self._sus_kayit, self._sus_sessiz = [blok], 0
                continue
            self._sus_kayit.append(blok)
            self._sus_sessiz = self._sus_sessiz + 1 if rms < config.SOZ_KESME_ESIGI * 0.5 else 0
            if self._sus_sessiz >= 15 or len(self._sus_kayit) >= 100:  # 0,45 sn sessizlik ya da 3 sn
                ses, self._sus_kayit = np.concatenate(self._sus_kayit), None
                if len(ses) > 0.3 * 16000 and not self._sus_isleniyor:
                    self._sus_isleniyor = True
                    threading.Thread(target=self._sus_kontrol, args=(ses,), daemon=True).start()

    def _sus_kontrol(self, ses) -> None:
        try:
            hizli = getattr(self.kulak, "hizli_metin", None)
            metin = hizli(ses) if hizli else self.kulak.yaziya_dok(ses)
            kelimeler = re.findall(r"\w+", metin.lower())
            if any(k in SUS_KELIMELERI for k in kelimeler) and ("lotus" in kelimeler or len(kelimeler) <= 3):
                bilgi_gizli(self.arayuz, f"Susturuldu: “{metin}”", f"Susturuldu: {len(metin)} karakter")
                self.sus()
        finally:
            self._sus_isleniyor = False

    async def _mikrofon(self, s) -> None:
        while True:
            if self.onay is not None and self.onay.bekliyor:
                await asyncio.sleep(0.05)  # mikrofonu yerel onay dinleyicisine bırak
                continue
            bloklar = []
            try:
                while True:
                    bloklar.append(self.kulak.kuyruk.get_nowait())
            except queue.Empty:
                pass
            if not bloklar:
                await asyncio.sleep(0.02)
                continue
            if not self._surekli_mi():
                if self._mikrofon_akti:  # kamera kapandı: ses akışının bittiğini bildir, son söz cevapsız kalmasın
                    self._mikrofon_akti = False
                    await s.send_realtime_input(audio_stream_end=True)
                # sadece-isimle modunda mikrofon dışarı gitmez; Lotus konuşurken yerelde "sus" dinlenir
                if self.hoparlor.caliyor and not self.kulak.susturuldu and hasattr(self.kulak, "hizli_metin"):
                    self._sus_dinle(bloklar)
                elif gorme.etkin() is not None and not self.kulak.susturuldu:
                    self._soz_izle(bloklar)  # tam duraklarken başlayan söz yerel dinleyiciye kalsın
                await asyncio.sleep(0.02)
                continue
            if not self.hoparlor.caliyor and not self.kulak.susturuldu:
                self._soz_izle(bloklar)
            ses = np.concatenate(bloklar)
            rms = float(np.sqrt(np.mean(ses ** 2)))
            caliyor = self.hoparlor.caliyor
            if self.kulak.susturuldu:
                ses = np.zeros_like(ses)
            elif caliyor and not config.KULAKLIK and rms < config.SOZ_KESME_ESIGI:
                ses = np.zeros_like(ses)  # hoparlörden gelen kendi sesini Gemini'ye gönderme
            else:
                if not caliyor:
                    self.arayuz.seviye(min(1.0, (rms / 0.06) ** 0.7))
                if rms > self.kulak.esik:
                    self.son_etkinlik = time.time()
            veri = (np.clip(ses, -1, 1) * 32767).astype(np.int16).tobytes()
            await s.send_realtime_input(audio=types.Blob(data=veri, mime_type="audio/pcm;rate=16000"))
            self._mikrofon_akti = self._kamera_acildi

    async def _yazili(self, s, yazili_al) -> None:
        while True:
            x = yazili_al()
            if x:
                if isinstance(x, tuple):  # ("hatirlatma", mesaj), ("takilma", durum)...
                    metin = sistem_mesaji(x)
                    if not metin or (x[0] == "takilma" and gorme.etkin() is not None):  # kamera açıkken takılma yok
                        await asyncio.sleep(0.1)
                        continue
                    durum.kullanici_sozu = None  # Lotus'un kendi mesajı: kamera/ekran araçları bakmaz
                else:
                    durum.kullanici_sozu = x
                    gorme.surdur()
                    if gorme.kapat_istegi_mi(x):
                        gorme.kapat("kullanici")
                    self._yeni_komut()
                    self.arayuz.mesaj("Sen", x)
                    self.gecmis.append(("Sen", x))
                    if kapanis_mi(x):
                        self.kapat_istendi = True
                    metin = x
                    if link_kontrol.istek_mi(x):  # yazılı link/SMS kontrolü: içerik Live'a gönderilmez
                        metin = link_kontrol.yerel_metin_birak(x)
                        self._gizli_tur = True
                await self._metin_gonder(s, metin)
            await asyncio.sleep(0.1)

    async def _bekci(self) -> None:
        """HUD durumunu günceller; uzun sessizlikte ya da kapanış isteğinde sohbeti bitirir."""
        while True:
            await asyncio.sleep(0.1)
            caliyor = self.hoparlor.caliyor
            c = zaman.aktif()
            if (c is not None and self.tur_tamam and not caliyor and not self.arac_calisiyor
                    and any(a == "ilk_ses" for a, _ in c.olaylar)):
                zaman.isaret("cevap_bitti")  # turun cevabı çalındı
                zaman.bitir(yol="live")
            if caliyor:
                d = "konusuyor"
                self.son_etkinlik = time.time()
                gorme.etkinlik()  # kameranın sessizlik sayacı Lotus'un sözü bittikten sonra işler
            elif self.onay is not None and self.onay.bekliyor:
                d = "onay"
                self.son_etkinlik = time.time()
            elif self.arac_calisiyor:
                d = "dusunuyor"
                self.son_etkinlik = time.time()
            elif not self._surekli_mi():
                d = "dusunuyor"  # cevap bekleniyor
            else:
                d = "sessiz" if self.kulak.susturuldu else "dinliyor"
            if d != self.arayuz.mevcut:
                self.arayuz.durum(d)
            if self.sus_istendi:
                self.hoparlor.temizle()
                return
            if self.kapat_istendi and not caliyor and self.cevap_alindi:
                return
            if (getattr(self, "_nesil", durum.baglam_nesli) != durum.baglam_nesli and not caliyor
                    and self.cevap_alindi and not self.arac_calisiyor and not self._arac_gorevleri):
                return  # unutma: oturumun bağlamından silinemez; cevaptan sonra kapanır, sonraki temiz açılır
            kamera = gorme.etkin()
            if self._git is not None and kamera is not None:
                bosta = (not caliyor and not self.arac_calisiyor and not self._arac_gorevleri and self.tur_tamam
                         and not self._soz_suruyor)
                if bosta or time.time() >= self._git:
                    return  # bağlantı kopmadan oturumu yenile (main.py kamera_surdur ile sürdürür)
            if kamera is not None and (kamera.gonderilebilir or not kamera.hazir):
                continue  # kamera açıkken sohbet sürer; duraklayınca ya da görüntü gidince aşağıda biter
            if not self._surekli_mi():
                bos = not caliyor and not self.arac_calisiyor and not self._arac_gorevleri
                if self._arac_sonrasi and time.time() - self._arac_sonrasi > 8:
                    self._arac_sonrasi, self.tur_tamam = 0.0, True  # araçtan sonra model hiç konuşmadı
                if bos and self.tur_tamam and time.time() - self.hoparlor.son_ses > 0.4:
                    return  # tek soru-cevap bitti
                if bos and time.time() - self.son_etkinlik > 25:
                    return  # cevap gelmedi, vazgeç
                continue
            if not caliyor and not self.arac_calisiyor and time.time() - self.son_etkinlik > config.TAKIP_SURESI:
                return

    def _sen_yaz(self) -> None:
        sen = "".join(self._sen).strip()
        self._sen = []
        if sen and getattr(self, "_gizli_tur", False):
            self._yeni_komut()
            self.arayuz.mesaj("Sen", link_kontrol.GIZLI_SEN)
            self.gecmis.append(("Sen", link_kontrol.GIZLI_SEN))
            if kapanis_mi(sen):
                self.kapat_istendi = True
            return
        if sen:
            from . import gorev
            if gorev.calisiyor() and gorev.dur_istegi_mi(sen):
                gorev.durdur()  # çok adımlı görev: çalışan adım bitince durulur (özet [Sistem] mesajıyla gelir)
            self._yeni_komut()  # oturumdaki yeni sesli komut (bu turun araçları bundan sonra çalışır)
            self.arayuz.mesaj("Sen", sen)
            self.gecmis.append(("Sen", sen))
            if kapanis_mi(sen):
                self.kapat_istendi = True

    def _tur_bitti(self) -> None:
        # dış içerik işareti _sen_yaz'dan ÖNCE alınır: oturum kesilince (Lotus sus) _sen_yaz yeni tur sayar ve
        # kirli turun Lotus satırı "temiz" kaydedilirdi
        dis = dis_icerik.kayit_kirli()
        self._sen_yaz()
        lotus = re.sub(r"</?\w+>", "", "".join(self._lotus)).strip()  # transkriptte arada çıkan <i> vb. etiketler
        self._lotus = []
        if lotus and getattr(self, "_gizli_tur", False):
            lotus = link_kontrol.sonuc_kaydi(link_kontrol.son_seviye)  # model linki tekrar söylemiş olabilir
        self._gizli_tur = False
        if lotus:
            self.arayuz.mesaj("Lotus", lotus)
            self.gecmis.append(Satir("Lotus", lotus, dis))
            duygu.cevap_verildi(lotus)  # duygu_goster'dan sonraki ilk cümle (tekrar etmesin diye)
