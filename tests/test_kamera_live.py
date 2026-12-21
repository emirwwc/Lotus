"""Canlı kamera + Gemini Live: kare akışı, onay, takip soruları ve kapanma (lotus/canli.py + gorme.py).
Live bağlantısı, kamera, mikrofon ve hoparlör sahtedir; internete çıkılmaz."""
import asyncio
import contextlib
import logging
import queue
import threading
import time
import types as t

import numpy as np
import pytest
from google.genai import types

from lotus import canli as canli_mod
from lotus import config, durum, zaman
from lotus.onay import RED_MESAJI
from lotus.yetenekler import gorme
from test_gorme import SahteArayuz, SahteKap, SahteOnay, bekle, ortam  # noqa: F401  (ortam: fikstür)
from test_hizlanma import _internet_yok  # noqa: F401  (asyncio'nun yerel soketine izin, dış ağ kapalı)


class Arayuz(SahteArayuz):
    mevcut = "bekliyor"

    def durum(self, d):
        self.mevcut = d

    def __getattr__(self, ad):  # mesaj, altyazi, seviye...
        return lambda *a, **k: None


class Onay(SahteOnay):
    bekliyor = False

    def cevapla(self, evet):
        pass


class SahteLive:
    """Sunucu: gelenleri zamanıyla kaydeder; test `soyle`/`arac`/`tur` ile sunucu mesajı gönderir."""

    def __init__(self):
        self.gelen = []          # (zaman, tür, veri)
        self.kuyruk = queue.Queue()
        self.baglandi = threading.Event()
        self.ayar = None
        self.kopma = None
        self.baglanma_hatasi, self.hemen_kopar = None, False
        self.denenen = self.acik = 0

    # ---- istemciden gelenler
    async def send_client_content(self, turns=None, turn_complete=None):
        self.gelen.append((time.monotonic(), "metin", turns))

    async def send_realtime_input(self, audio=None, video=None, audio_stream_end=None):
        if self.kopma is not None:
            raise self.kopma
        tur, veri = ("video", video) if video is not None else ("ses", audio) if audio is not None else ("ses_bitti", None)
        self.gelen.append((time.monotonic(), tur, veri))

    async def send_tool_response(self, function_responses=None):
        self.gelen.append((time.monotonic(), "arac", function_responses))

    async def receive(self):
        while True:
            try:
                m = self.kuyruk.get_nowait()
            except queue.Empty:
                await asyncio.sleep(0.005)
                continue
            if isinstance(m, Exception):
                raise m
            yield m
            if m.server_content and m.server_content.turn_complete:
                return

    def connect(self, model=None, config=None):
        self.ayar = config

        @contextlib.asynccontextmanager
        async def baglan():
            self.denenen += 1
            if self.baglanma_hatasi is not None:
                raise self.baglanma_hatasi
            if self.hemen_kopar:
                self.kuyruk.put(ConnectionError("hemen koptu"))
            self.gelen.append((time.monotonic(), "baglandi", None))
            self.acik += 1
            self.baglandi.set()
            try:
                yield self
            finally:
                self.acik -= 1
        return baglan()

    # ---- testten sunucu mesajı
    def _mesaj(self, sc=None, tc=None, go_away=None, data=None):
        self.kuyruk.put(t.SimpleNamespace(data=data, server_content=sc, tool_call=tc, go_away=go_away))

    def soyle(self, metin):
        self._mesaj(t.SimpleNamespace(interrupted=False, input_transcription=t.SimpleNamespace(text=metin),
                                      output_transcription=None, turn_complete=False))

    def cevap(self, metin):
        self._mesaj(t.SimpleNamespace(interrupted=False, input_transcription=None, turn_complete=True,
                                      output_transcription=t.SimpleNamespace(text=metin)), data=b"\1\0" * 240)

    def parca(self, metin="", sn=0.0, bitti=False, uretim=False, kesildi=False):
        """Modelin cevabından bir parça: yazı + ses; gerçek sunucudaki gibi üretim bitti / tur bitti ayrı gelir."""
        self._mesaj(t.SimpleNamespace(interrupted=kesildi, input_transcription=None, turn_complete=bitti,
                                      generation_complete=uretim,
                                      output_transcription=t.SimpleNamespace(text=metin) if metin else None),
                    data=b"\1\0" * int(24000 * sn) if sn else None)

    def arac(self, ad, **args):
        self._mesaj(tc=t.SimpleNamespace(function_calls=[t.SimpleNamespace(id="1", name=ad, args=args)]))

    def oturum(self, n):
        """n. bağlantıdan (1'den başlar) sonra gelenler: [(tür, veri)]"""
        gelen = list(self.gelen)
        bas = [i for i, g in enumerate(gelen) if g[1] == "baglandi"][n - 1]
        return [(tur, v) for _, tur, v in gelen[bas + 1:] if tur != "baglandi"]

    def say(self, tur):
        return sum(1 for _, x, _ in self.gelen if x == tur)

    def veriler(self, tur):
        return [v for _, x, v in self.gelen if x == tur]


class Kulak:
    """Sürekli mikrofon bloğu üreten sahte kulak."""

    def __init__(self):
        self.kuyruk, self.susturuldu, self.esik = queue.Queue(), False, 0.01
        self._dur = threading.Event()
        threading.Thread(target=self._uret, daemon=True).start()

    def _uret(self):
        while not self._dur.wait(0.02):
            self.kuyruk.put(np.full(320, 0.05, dtype=np.float32))

    def _bosalt(self):
        while not self.kuyruk.empty():
            self.kuyruk.get_nowait()


@pytest.fixture
def live(ortam, monkeypatch):  # noqa: F811
    """Çalışan bir Live sohbeti. live.basla(...) sohbeti arka planda başlatır."""
    monkeypatch.setattr(gorme, "GONDERIM_ARALIGI", 0.1)  # hızlı test; gerçek değer test_sinir_degerleri'nde
    monkeypatch.setattr(config, "SADECE_ISIMLE", True)
    monkeypatch.setattr(canli_mod, "sistem_metni", lambda h, g: "")
    monkeypatch.setattr(zaman, "_aktif", None)
    x = t.SimpleNamespace(sunucu=SahteLive(), kap=SahteKap(), arayuz=Arayuz(), kulak=Kulak(), yazilar=queue.Queue(),
                          hata=None, bitti=threading.Event(), ortam=ortam)

    def basla(onay=None, ayar=True, kap=None):
        gorme.ayar_yaz(ayar)
        x.kap = kap or x.kap
        x.onay = onay or Onay()
        monkeypatch.setattr(canli_mod.genai, "Client", lambda **k: t.SimpleNamespace(
            vertexai=False, _api_client=t.SimpleNamespace(vertexai=False),
            aio=t.SimpleNamespace(live=x.sunucu)))
        araclar = gorme.araclar(x.onay, x.arayuz, ac=x.kap.ac, listele=lambda: ["Integrated Camera"],
                                engel=lambda: False)
        x.canli = canli_mod.Canli(x.arayuz, x.kulak, araclar, None, [], sessiz=True, onay=x.onay)

        def yazili():
            try:
                return x.yazilar.get_nowait()
            except queue.Empty:
                return None

        def calis():
            try:
                x.canli.sohbet("elimdekine bak", yazili)
            except Exception as e:  # noqa: BLE001
                x.hata = e
            finally:
                x.bitti.set()
        threading.Thread(target=calis, daemon=True).start()
        assert x.sunucu.baglandi.wait(5) and bekle(lambda: x.sunucu.say("metin") == 1)
        return x

    def yalniz_ac(soz="kameraya bak"):
        """Kullanıcı yalnız kamerayı açtırır; model aracı çağırır. Araç turunun boş "bitti" mesajları da gelir."""
        monkeypatch.setattr(durum, "kullanici_sozu", soz)
        x.sunucu.arac("kamerayla_bak", soru="görüntüde ne var")
        assert bekle(lambda: x.sunucu.say("arac") == 1), x.hata
        x.sunucu.parca(uretim=True)
        x.sunucu.parca(bitti=True)
        return gorme.etkin()

    def calinan():
        return len(x.canli.hoparlor.kayit) / 48000  # sn
    x.yalniz_ac, x.calinan = yalniz_ac, calinan

    def ac():
        """Model aracı çağırır, kamera açılır, ilk cevap söylenir."""
        x.sunucu.arac("kamerayla_bak", soru="bu ne")
        assert bekle(lambda: x.sunucu.say("arac") == 1), x.hata
        x.sunucu.cevap("Bir kupa.")
        assert gorme.etkin() is not None
        return gorme.etkin()
    x.basla, x.ac = basla, ac
    yield x
    x.kulak._dur.set()
    if hasattr(x, "canli"):
        x.canli.sus()
        assert x.bitti.wait(5), "sohbet kapanmadı"


def test_onaydan_once_hicbir_kare_ve_ses_gitmez(live):
    soruldu, devam = threading.Event(), threading.Event()

    def bekletir():
        soruldu.set()
        devam.wait(5)
    live.basla(onay=Onay(True, sorulunca=bekletir), ayar=False)
    live.sunucu.arac("kamerayla_bak", soru="bu ne")
    assert soruldu.wait(3)
    time.sleep(0.4)  # onay kartı açık beklerken
    assert live.kap.acilanlar == [] and live.sunucu.say("video") == 0 and live.sunucu.say("ses") == 0
    assert live.sunucu.say("arac") == 0
    devam.set()
    assert bekle(lambda: live.sunucu.say("video") >= 2) and len(live.onay.istekler) == 1


def test_onaylanmazsa_hic_kare_gitmez(live):
    live.basla(onay=Onay(False), ayar=False)
    live.sunucu.arac("kamerayla_bak", soru="bu ne")
    assert bekle(lambda: live.sunucu.say("arac") == 1)
    yanit = live.sunucu.veriler("arac")[0][0]
    assert yanit.response == {"result": RED_MESAJI} and yanit.parts is None
    time.sleep(0.3)
    assert live.sunucu.say("video") == 0 and live.sunucu.say("ses") == 0 and live.kap.acilanlar == []


def test_ilk_cevap_kareyi_arac_yanitinda_alir(live):
    """Gerçek Live sınamasında akıştaki kare ilk cevaba yetişmedi (model uydurdu): kare araç yanıtının içinde gider."""
    live.basla()
    live.ac()
    yanit = live.sunucu.veriler("arac")[0][0]
    assert yanit.parts[0].inline_data.mime_type == "image/jpeg" and yanit.parts[0].inline_data.data[:2] == b"\xff\xd8"
    assert "Kişileri tanımaya çalışma" in yanit.response["result"] and "yeniden çağırma" in yanit.response["result"]


def test_kareler_kucuk_jpeg_ve_sinirli_hizda(live, monkeypatch):
    monkeypatch.setattr(gorme, "GONDERIM_ARALIGI", 0.4)
    live.basla()
    live.ac()
    assert bekle(lambda: live.sunucu.say("video") >= 3, 5)
    zamanlar = [z for z, tur, _ in live.sunucu.gelen if tur in ("arac", "video")]
    assert min(b - a for a, b in zip(zamanlar, zamanlar[1:])) >= 0.35  # kamera 200 fps olsa da
    v = live.sunucu.veriler("video")[0]
    assert v.mime_type == "image/jpeg" and v.data[:2] == b"\xff\xd8" and len(v.data) < 200_000
    assert gorme.etkin().durum_kodu() == "canli"


def test_takip_sorusu_arac_cagrilmadan_ve_lotus_demeden(live):
    """Kamera açıkken mikrofon akar, sohbet ilk cevaptan sonra kapanmaz, ikinci soruda araç yeniden çalışmaz."""
    live.basla()
    live.ac()
    time.sleep(0.8)  # kamerasız sohbet tek soru-cevaptan sonra (0,4 sn) kapanırdı
    assert not live.bitti.is_set()
    ses = live.sunucu.say("ses")
    assert bekle(lambda: live.sunucu.say("ses") > ses + 3)
    live.sunucu.soyle("peki bu ne")
    live.sunucu.cevap("Mavi bir kalem.")
    video = live.sunucu.say("video")
    assert bekle(lambda: live.sunucu.say("video") > video + 1)
    assert live.sunucu.say("arac") == 1 and len(live.kap.acilanlar) == 1 and not live.bitti.is_set()
    assert bekle(lambda: live.arayuz.mevcut == "dinliyor")  # cevap bitince yeniden dinler


def test_kamera_yokken_mikrofon_gitmez(live):
    live.basla()
    time.sleep(0.3)
    assert live.sunucu.say("ses") == 0 and live.sunucu.say("video") == 0  # SADECE_ISIMLE gizliliği değişmedi


def test_yazili_soru_o_anki_kareyle_gider(live):
    live.basla()
    live.ac()
    live.yazilar.put("bunu oku")
    assert bekle(lambda: live.sunucu.say("metin") == 2)
    parcalar = live.sunucu.veriler("metin")[1].parts
    assert parcalar[0].inline_data.mime_type == "image/jpeg" and parcalar[1].text == "bunu oku"


def test_kamera_acikken_takilma_yok_hatirlatma_karesiz(live):
    live.basla()
    live.ac()
    live.yazilar.put(("takilma", "boşta"))
    live.yazilar.put(("hatirlatma", "su iç"))
    assert bekle(lambda: live.sunucu.say("metin") == 2)
    parcalar = live.sunucu.veriler("metin")[1].parts
    assert len(parcalar) == 1 and "su iç" in parcalar[0].text


def _sesle(live):
    live.sunucu.soyle("kamerayı ")
    live.sunucu.soyle("kapat")


@pytest.mark.parametrize("neden,yap", [
    ("kullanici", _sesle),
    ("kullanici", lambda live: live.yazilar.put("kamerayı kapat")),
    ("kullanici", lambda live: live.sunucu.arac("kamerayi_kapat")),
    ("dugme", lambda live: gorme.kapat("dugme")),
    ("oyun", lambda live: setattr(durum, "oyun_modu", True)),
    ("kilit", lambda live: setattr(gorme, "kilitli_mi", lambda: True)),
])
def test_kapanma_yollari_gonderimi_durdurur(live, neden, yap):
    live.basla()
    o = live.ac()
    assert bekle(lambda: live.sunucu.say("video") >= 1 and live.sunucu.say("ses") >= 1)
    yap(live)
    assert bekle(lambda: not o.acik, 2) and o.neden == neden
    assert bekle(lambda: live.kap.kapandi, 1)
    time.sleep(0.05)  # o an yolda olan tek gönderim bitsin
    once = (live.sunucu.say("video"), live.sunucu.say("ses"))
    time.sleep(0.4)
    assert (live.sunucu.say("video"), live.sunucu.say("ses")) == once  # ne görüntü ne ses
    assert live.arayuz.turler() == ["ac", "kapat"]


@pytest.mark.parametrize("yap", [
    lambda live: setattr(gorme.etkin(), "son_etkinlik", time.monotonic() - 31),
    lambda live: live.sunucu.kuyruk.put(ConnectionError("bağlantı koptu")),
    lambda live: setattr(live.sunucu, "kopma", ConnectionError("gönderilemedi")),
    lambda live: live.sunucu._mesaj(go_away=t.SimpleNamespace(time_left="5s")),
    lambda live: live.canli.sus(),
])
def test_oturum_biter_gonderim_durur_kamera_acik_kalir(live, yap):
    """Duraklama, kopma, go_away ve "sus": Live oturumu biter, kamera kapanmaz (sürdürme: test_kamera_duraklama.py)."""
    live.basla()
    o = live.ac()
    assert bekle(lambda: live.sunucu.say("video") >= 1 and live.sunucu.say("ses") >= 1)
    time.sleep(0.5)
    yap(live)
    assert live.bitti.wait(6) and live.hata is None and durum.live_oturumu is None and live.sunucu.acik == 0
    once = (live.sunucu.say("video"), live.sunucu.say("ses"))
    time.sleep(0.3)
    assert (live.sunucu.say("video"), live.sunucu.say("ses")) == once
    assert o.acik and not live.kap.kapandi and live.arayuz.turler() == ["ac"]


def test_kamera_kapaninca_sohbet_biter(live):
    """Model eski görüntüye göre konuşmayı sürdürmesin: kamera kapanınca sohbet biter, ses akışı bitti bildirilir."""
    live.basla()
    o = live.ac()
    assert bekle(lambda: live.sunucu.say("ses") >= 1)
    time.sleep(0.2)
    o.kapat("dugme")
    assert live.bitti.wait(3) and live.hata is None
    assert live.sunucu.say("ses_bitti") <= 1 and durum.live_oturumu is None


def test_kapatma_demek_kamerayi_kapatmaz(live):
    live.basla()
    o = live.ac()
    live.sunucu.soyle("kamerayı kapat")
    live.sunucu.soyle("ma")  # parça parça gelen yazıya döküm: "kapatma"
    time.sleep(0.6)
    assert o.acik


def test_kamera_acilirken_sohbet_koparsa_kamera_acik_kalmaz(live):
    live.basla(kap=SahteKap(acilis=0.4))
    live.sunucu.arac("kamerayla_bak", soru="bu ne")
    assert bekle(lambda: live.kap.acilanlar)
    live.sunucu.kuyruk.put(ConnectionError("koptu"))
    assert live.bitti.wait(5) and gorme.etkin() is None
    assert bekle(lambda: live.kap.kapandi) and live.sunucu.say("video") == 0


def test_goruntu_kayitlara_girmez(live, caplog):
    with caplog.at_level(logging.DEBUG):
        live.basla()
        live.ac()
        assert bekle(lambda: live.sunucu.say("video") >= 2)
        gorme.kapat("dugme")
    satirlar = [r.getMessage() for r in caplog.records if r.name == "lotus.gorme"]
    assert satirlar == ["kamera: açıldı", "kamera: kapandı (dugme)"]
    assert list(live.ortam.klasor.rglob("*.jp*g")) == []


def test_oturum_ayarinda_sikistirma_var(monkeypatch):
    """Görüntülü oturum sıkıştırmasız 2 dk ile sınırlı; kayan pencere açık olmalı."""
    c = object.__new__(canli_mod.Canli)
    c.hafiza, c.gecmis, c.bildirimler = None, [], []
    monkeypatch.setattr(canli_mod, "sistem_metni", lambda h, g: "")
    assert isinstance(c._ayar().context_window_compression.sliding_window, types.SlidingWindow)


# ---------------------------------------------------------------- yalnız açma: "Açtım." de ve bekle

def test_yalniz_acinca_kare_yanitta_gitmez_talimat_bekle_der(live):
    live.basla()
    o = live.yalniz_ac()
    yanit = live.sunucu.veriler("arac")[0][0]
    assert yanit.parts is None and "SADECE 'Açtım.' de" in yanit.response["result"]
    assert bekle(lambda: live.sunucu.say("video") >= 2)  # sorusu gelince görsün diye kareler yine akar
    live.sunucu.parca("Açtım.", 0.5, uretim=True)
    live.sunucu.parca(bitti=True)
    assert bekle(lambda: live.canli.gecmis[-1:] == [("Lotus", "Açtım.")])
    assert abs(live.calinan() - 0.5) < 0.01 and o.acik and not live.bitti.is_set()


@pytest.mark.parametrize("parcalar", [
    ["Açtım. ", "Elinde kırmızı bir ", "kupa görüyorum."], ["Yeşil üçgen."], ["Açtım, ne göstermek istersin?"],
    [""],  # yazıya dökümü hiç gelmeyen ses de çalınmaz
])
def test_model_talimata_uymayip_anlatirsa_sesi_calinmaz(live, parcalar):
    live.basla()
    o = live.yalniz_ac()
    for p in parcalar:
        live.sunucu.parca(p, 0.8)
    time.sleep(0.1)
    assert live.calinan() == 0  # karar verilmeden tek hece çalınmaz
    live.sunucu.parca(uretim=True)
    live.sunucu.parca(" Arkada da bir pencere var.", 0.5)  # geç kalan parça
    live.sunucu.parca(bitti=True)
    assert bekle(lambda: live.canli.gecmis[-1:] == [("Lotus", "Açtım.")])
    assert live.calinan() == 0 and o.acik
    # sıradaki soru normal cevaplanır
    live.sunucu.soyle("bu ne")
    live.sunucu.parca("Kırmızı bir kupa.", 0.6, uretim=True)
    live.sunucu.parca(bitti=True)
    assert bekle(lambda: live.canli.gecmis[-1:] == [("Lotus", "Kırmızı bir kupa.")])
    assert abs(live.calinan() - 0.6) < 0.01


def test_acma_ve_soruda_cevap_susturulmaz(live, monkeypatch):
    live.basla()
    monkeypatch.setattr(durum, "kullanici_sozu", "kamerayı aç, bu ne renk")
    live.sunucu.arac("kamerayla_bak", soru="ne renk")
    assert bekle(lambda: live.sunucu.say("arac") == 1)
    assert live.sunucu.veriler("arac")[0][0].parts[0].inline_data.data[:2] == b"\xff\xd8"  # uydurma koruması duruyor
    live.sunucu.parca("Kırmızı, üzerinde beyaz bir desen var.", 1.0, bitti=True)
    assert bekle(lambda: abs(live.calinan() - 1.0) < 0.01)


def test_beklerken_sorulan_soru_guncel_kareyi_gorur(live):
    """Açılıştan sonra görüntü değişir; soru sorulurken Gemini'ye giden son kareler yeni görüntüdür."""
    from test_gorme import _renk, desenli
    renk = {"r": (200, 30, 30)}
    live.basla(kap=SahteKap(lambda no: desenli((64, 48), renk["r"])))
    live.yalniz_ac()
    live.sunucu.parca("Açtım.", 0.3, bitti=True)
    assert bekle(lambda: live.sunucu.say("video") >= 1)
    renk["r"] = (30, 30, 200)
    n = live.sunucu.say("video")
    assert bekle(lambda: live.sunucu.say("video") >= n + 2)
    live.sunucu.soyle("bu ne")
    assert _renk(live.sunucu.veriler("video")[-1].data) == (25, 25, 200)
    live.yazilar.put("bunu oku")  # yazılı soru da o anki kareyle
    assert bekle(lambda: live.sunucu.say("metin") == 2)
    assert _renk(live.sunucu.veriler("metin")[1].parts[0].inline_data.data) == (25, 25, 200)
    assert live.sunucu.say("arac") == 1


def test_model_actim_demezse_ilk_sorunun_cevabi_susturulmaz(live, monkeypatch):
    live.basla()
    live.yalniz_ac()
    monkeypatch.setattr(live.canli, "_acilis", (time.time() - 2, "Açtım."))  # 2 sn sessizlik
    live.sunucu.soyle("bu ne")
    live.sunucu.parca("Kırmızı bir kupa.", 0.6, bitti=True)
    assert bekle(lambda: abs(live.calinan() - 0.6) < 0.01)


def test_araya_girince_acilis_sozu_atilir_cevap_calinir(live):
    live.basla()
    live.yalniz_ac()
    live.sunucu.parca("Elinde bir", 0.8)
    live.sunucu.parca(kesildi=True)
    live.sunucu.parca(bitti=True)
    live.sunucu.parca("Kırmızı bir kupa.", 0.6, bitti=True)
    assert bekle(lambda: abs(live.calinan() - 0.6) < 0.01)


def test_baska_is_de_istenirse_onun_cevabi_susturulmaz(live):
    live.basla()
    live.yalniz_ac("kamerayı aç ve saati ver")
    live.sunucu.arac("baska_arac")
    assert bekle(lambda: live.sunucu.say("arac") == 2)
    live.sunucu.parca("Saat on iki buçuk.", 0.7, bitti=True)
    assert bekle(lambda: abs(live.calinan() - 0.7) < 0.01)


def test_sessizlik_sayaci_actim_dedikten_sonra_baslar(live, monkeypatch):
    live.basla()
    o = live.yalniz_ac()
    o.son_etkinlik -= 20  # açılıştan beri 20 sn geçmiş gibi
    live.sunucu.parca("Açtım.", 0.5, bitti=True)
    assert bekle(lambda: live.calinan() > 0)
    assert bekle(lambda: time.monotonic() - o.son_etkinlik < 1)
    monkeypatch.setattr(gorme, "SESSIZLIK_SINIRI", 1.0)
    assert bekle(lambda: o.duraklatildi, 4) and o.acik  # sonra hiç konuşulmadı: kamera açık, oturum kapalı
    assert live.bitti.wait(3) and not live.kap.kapandi


@pytest.mark.parametrize("soz,kisa", [
    ("Açtım.", True), ("Kamerayı açtım.", True), ("Tamam, açtım.", True), ("Bakıyorum.", True),
    ("Açtım, ne göstermek istersin?", False), ("Yeşil üçgen.", False), ("", False),
    ("Tamam tamam açtım kamerayı şimdi", False),
])
def test_acilis_sozu_listesi(soz, kisa):
    assert canli_mod.acilis_sozu_mu(soz) is kisa


@pytest.mark.parametrize("soz,calinmali", [("Açtım.", 0.5), ("Elinde kırmızı bir kupa var.", 0.0)])
@pytest.mark.parametrize("sira", ["uretim_once", "tur_once"])
def test_ses_yazidan_ve_bitti_mesajindan_sonra_gelirse(live, soz, calinmali, sira):
    """Yazıya döküm ve "bitti" sesten önce gelebilir: koruma ses gelmeden kalkmaz, kısa söz yine de duyulur."""
    live.basla()
    live.yalniz_ac()
    live.sunucu.parca(soz)
    if sira == "uretim_once":
        live.sunucu.parca(uretim=True)
        live.sunucu.parca(sn=0.5)
        live.sunucu.parca(bitti=True)
    else:
        live.sunucu.parca(uretim=True, bitti=True)
        live.sunucu.parca(sn=0.5)
    assert bekle(lambda: live.canli.gecmis[-1:] == [("Lotus", "Açtım.")])
    time.sleep(0.2)
    assert abs(live.calinan() - calinmali) < 0.01
    live.sunucu.soyle("bu ne")  # sıradaki cevap her durumda duyulur
    live.sunucu.parca("Kırmızı bir kupa.", 0.6, uretim=True)
    live.sunucu.parca(bitti=True)
    assert bekle(lambda: abs(live.calinan() - calinmali - 0.6) < 0.01)
