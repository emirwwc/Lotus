"""Ağız: metni Edge TTS ile sese çevirip hoparlörden çalar."""
import asyncio
import threading
import time

import edge_tts
import miniaudio
import numpy as np
import sounddevice as sd

from . import config, zaman


class Agiz:
    def __init__(self, arayuz, sessiz: bool = False):
        self.arayuz = arayuz
        self.sessiz = sessiz
        self.konusuyor = threading.Event()
        self.son_bitis = 0.0
        self._kilit = threading.Lock()
        self._sus = False

    def sustur(self) -> None:
        """Çalan konuşmayı hemen keser."""
        if self.konusuyor.is_set():
            self._sus = True
            sd.stop()

    def bip(self) -> None:
        """Dinlemeye başladığını belirten kısa iki tonlu ses."""
        hiz = 24000
        t = np.arange(int(hiz * 0.07)) / hiz
        zarf = np.sin(np.pi * t / t[-1])
        ton = lambda f: (np.sin(2 * np.pi * f * t) * zarf * 0.25)
        ses = np.concatenate([ton(880), np.zeros(int(hiz * 0.03)), ton(1320)]).astype(np.float32)
        sd.play(ses, hiz)

    async def _sentezle(self, metin: str) -> bytes:
        iletisim = edge_tts.Communicate(metin, config.SES, rate=config.SES_HIZI)
        parcalar = []
        async for parca in iletisim.stream():
            if parca["type"] == "audio":
                parcalar.append(parca["data"])
        return b"".join(parcalar)

    def sentezle(self, metin: str):
        """Metni (ornekler[int16], ornek_hizi) olarak döndürür."""
        mp3 = asyncio.run(self._sentezle(metin))
        cozulmus = miniaudio.decode(mp3, output_format=miniaudio.SampleFormat.SIGNED16,
                                    nchannels=1, sample_rate=24000)
        return np.asarray(cozulmus.samples, dtype=np.int16), cozulmus.sample_rate

    def soyle(self, metin: str) -> None:
        metin = (metin or "").strip()
        if not metin:
            return
        self.arayuz.mesaj("Lotus", metin)
        if self.sessiz:
            return
        with self._kilit:
            try:
                ornekler, hiz = self.sentezle(metin)
                zaman.isaret("tts_hazir")
            except Exception as e:  # internet yoksa vs.
                self.arayuz.bilgi(f"Ses üretilemedi: {e}")
                return
            onceki = self.arayuz.mevcut
            self._sus = False
            self.konusuyor.set()
            self.arayuz.durum("konusuyor")
            self.arayuz.altyazi("lotus", metin)
            try:
                sd.play(ornekler, hiz)
                zaman.isaret("ilk_ses")
                # HUD animasyonu için çalan sesin şiddetini gönder
                f = ornekler.astype(np.float32) / 32768
                sure, pencere, bas = len(f) / hiz, int(hiz * 0.05), time.time()
                while (gecen := time.time() - bas) < sure and not self._sus:
                    parca = f[int(gecen * hiz):int(gecen * hiz) + pencere]
                    if len(parca):
                        self.arayuz.seviye(min(1.0, float(np.sqrt(np.mean(parca ** 2))) * 4))
                    time.sleep(0.03)
                if self._sus:
                    sd.stop()
                else:
                    sd.wait()
            finally:
                self.arayuz.seviye(0.0)
                self.son_bitis = time.time()
                zaman.isaret("cevap_bitti", ilk=False)
                self.konusuyor.clear()
                self.arayuz.durum(onceki)
