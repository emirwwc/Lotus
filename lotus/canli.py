"""Canlı: Gemini Live ile gerçek zamanlı sesli sohbet.

Bir "sohbet penceresi" şöyle işler: uyandırma kelimesinden sonra Live bağlantısı açılır, mikrofon sesi
doğrudan Gemini'ye akar, cevap sesi anında hoparlörden çalar. Kimse TAKIP_SURESI kadar konuşmazsa
bağlantı kapanır ve Lotus yeniden "Lotus" kelimesini beklemeye döner.
"""
import asyncio
import logging
import queue
import re
import threading
import time

import numpy as np
import sounddevice as sd
from google import genai
from google.genai import types

from . import config, zaman
from .beyin import sistem_metni
from .yardimci import kapanis_mi, sistem_mesaji
from .yetenekler import duygu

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
        self.baslangic = time.time()
        self.son_etkinlik = time.time()
        baglaniyor = time.time()
        async with self.client.aio.live.connect(model=config.LIVE_MODEL, config=self._ayar()) as s:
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
            self.kulak._bosalt()
            await self._metin_gonder(s, ilk)
            zaman.isaret("gonderildi")
            al = asyncio.create_task(self._al(s))
            digerleri = [asyncio.create_task(self._mikrofon(s)), asyncio.create_task(self._yazili(s, yazili_al)),
                         asyncio.create_task(self._onay_bekcisi())]
            bekci = asyncio.create_task(self._bekci())
            try:
                await asyncio.wait([al, bekci], return_when=asyncio.FIRST_COMPLETED)
            finally:
                if self.onay is not None:
                    self.onay.cevapla(False)  # bağlantı kapanırken bekleyen onay kalmasın
                hepsi = [al, bekci, *digerleri, *self._arac_gorevleri]
                for g in hepsi:
                    g.cancel()
                sonuclar = await asyncio.gather(*hepsi, return_exceptions=True)
        while self.hoparlor.caliyor:
            await asyncio.sleep(0.05)
        if zaman.aktif() is not None:
            zaman.isaret("cevap_bitti")
            zaman.bitir(yol="live")
        self._tur_bitti()
        hata = next((x for x in sonuclar if isinstance(x, Exception) and not isinstance(x, asyncio.CancelledError)), None)
        if hata:
            if not self.cevap_alindi:
                raise hata
            logging.warning("Canlı oturum koptu: %s", hata)

    async def _metin_gonder(self, s, metin: str) -> None:
        await s.send_client_content(turns=types.Content(role="user", parts=[types.Part(text=metin)]),
                                    turn_complete=True)
        self.son_etkinlik = time.time()
        self.tur_tamam = False

    async def _al(self, s) -> None:
        while True:
            async for m in s.receive():
                if m.data:
                    zaman.isaret("ilk_ses")
                    self.cevap_alindi = True
                    self._arac_sonrasi = 0.0
                    self._sen_yaz()  # kullanıcının sözü cevap başlarken HUD'a düşsün
                    self.hoparlor.ekle(m.data)
                sc = m.server_content
                if sc:
                    if sc.interrupted:
                        self.hoparlor.temizle()
                    if sc.input_transcription and sc.input_transcription.text:
                        if zaman.aktif() is None:  # oturum içinde mikrofonla gelen yeni tur
                            zaman.basla(kaynak="live-devam")
                            zaman.isaret("soz_geldi")
                        self._sen.append(sc.input_transcription.text)
                        self.son_etkinlik = time.time()
                        self.arayuz.altyazi("sen", "".join(self._sen).strip())
                    if sc.output_transcription and sc.output_transcription.text:
                        self._lotus.append(sc.output_transcription.text)
                        self.arayuz.altyazi("lotus", re.sub(r"</?\w+>", "", "".join(self._lotus)).strip())
                    if sc.turn_complete:
                        self._tur_bitti()
                        # Hızlı biten araçta, araç çağrısı turunun "bitti" mesajı sonuç gönderildikten sonra
                        # gelebilir; o an model henüz cevaba başlamadı, oturumu kapatma.
                        if not self.arac_calisiyor and not self._arac_gorevleri and not self._arac_sonrasi:
                            self.tur_tamam = True
                if m.tool_call:
                    self.tur_tamam = False  # araç sonucundan sonra model konuşmaya devam edecek
                    # ayrı görevde çalıştır: araç onay beklerken de mesaj (ör. sesli "evet") alabilelim
                    g = asyncio.create_task(self._araclari_calistir(s, m.tool_call))
                    self._arac_gorevleri.add(g)
                    g.add_done_callback(self._arac_gorevleri.discard)
                if m.go_away:
                    logging.info("Live oturumu sunucu tarafından kapatılacak")

    async def _araclari_calistir(self, s, tool_call) -> None:
        self.arac_calisiyor = True
        self.cevap_alindi = True
        self._sen_yaz()
        yanitlar = []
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
                yanitlar.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": sonuc}))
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
            tur, veri = self.kulak.konusma_bekle(bitti, azami_sn=5)
            if tur != "ses":
                return
            metin = self.kulak.yaziya_dok(veri)
            if metin:
                self.arayuz.bilgi(f"Duyuldu: {metin}")
                self.onay.sesli_cevap(metin)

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
                self.arayuz.bilgi(f"Susturuldu: “{metin}”")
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
            if not self.surekli:
                # sadece-isimle modunda mikrofon dışarı gitmez; Lotus konuşurken yerelde "sus" dinlenir
                if self.hoparlor.caliyor and not self.kulak.susturuldu and hasattr(self.kulak, "hizli_metin"):
                    self._sus_dinle(bloklar)
                await asyncio.sleep(0.02)
                continue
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

    async def _yazili(self, s, yazili_al) -> None:
        while True:
            x = yazili_al()
            if x:
                if isinstance(x, tuple):  # ("hatirlatma", mesaj), ("takilma", durum)...
                    metin = sistem_mesaji(x)
                    if not metin:
                        await asyncio.sleep(0.1)
                        continue
                else:
                    self._yeni_komut()
                    self.arayuz.mesaj("Sen", x)
                    self.gecmis.append(("Sen", x))
                    if kapanis_mi(x):
                        self.kapat_istendi = True
                    metin = x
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
            elif self.onay is not None and self.onay.bekliyor:
                d = "onay"
                self.son_etkinlik = time.time()
            elif self.arac_calisiyor:
                d = "dusunuyor"
                self.son_etkinlik = time.time()
            elif not self.surekli:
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
            if not self.surekli:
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
        if sen:
            self._yeni_komut()  # oturumdaki yeni sesli komut (bu turun araçları bundan sonra çalışır)
            self.arayuz.mesaj("Sen", sen)
            self.gecmis.append(("Sen", sen))
            if kapanis_mi(sen):
                self.kapat_istendi = True

    def _tur_bitti(self) -> None:
        self._sen_yaz()
        lotus = re.sub(r"</?\w+>", "", "".join(self._lotus)).strip()  # transkriptte arada çıkan <i> vb. etiketler
        self._lotus = []
        if lotus:
            self.arayuz.mesaj("Lotus", lotus)
            self.gecmis.append(("Lotus", lotus))
            duygu.cevap_verildi(lotus)  # duygu_goster'dan sonraki ilk cümle (tekrar etmesin diye)
