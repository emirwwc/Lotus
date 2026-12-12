"""Cevap gecikmesi (Bölüm 1): Live'a önceden bağlanma, gereksiz ön kontrolü atlama, ayarlanabilir sessizlik.
Gerçek Gemini'ye bağlanılmaz: Live bağlantısı sahte."""
import asyncio
import contextlib
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from lotus import canli as canli_mod, config, zaman
from lotus import kulak as km
from lotus.yedek import Bekleme, Yonlendirici
from test_kulak import kulak  # noqa: F401  (fikstür)

KOK = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _internet_yok(monkeypatch):
    """conftest'teki engelin yerine: Windows'ta asyncio olay döngüsü kendi içinde 127.0.0.1'e yerel bir soket
    çifti açar; sadece ona izin verilir, dış ağ yine kapalı."""
    import socket
    gercek, gercek_ex = socket.socket.connect, socket.socket.connect_ex

    def yerel(asil):
        def baglan(self, adres, *a, **k):
            if isinstance(adres, tuple) and adres[0] in ("127.0.0.1", "::1"):
                return asil(self, adres, *a, **k)
            raise RuntimeError(f"Testte internete bağlanma girişimi: {adres}")
        return baglan
    monkeypatch.setattr(socket.socket, "connect", yerel(gercek))
    monkeypatch.setattr(socket.socket, "connect_ex", yerel(gercek_ex))


# ---------------------------------------------------------------- sahte Live


class SahteOturum:
    def __init__(self, kayit):
        self.kayit = kayit

    async def send_client_content(self, turns=None, turn_complete=None):
        self.kayit["gonderilen"].append(turns.parts[0].text)


class SahteLive:
    """client.aio.live.connect yerine: bağlanma, kapanma ve gönderilenleri kaydeder."""

    def __init__(self, hata=None, gecikme=0.0):
        self.kayit = {"baglanti": 0, "kapandi": 0, "gonderilen": [], "baglandi_zamani": []}
        self.hata, self.gecikme = hata, gecikme
        self.baglandi = threading.Event()

    def connect(self, model=None, config=None):
        kayit, hata, gecikme, olay = self.kayit, self.hata, self.gecikme, self.baglandi

        @contextlib.asynccontextmanager
        async def baglan():
            if gecikme:
                await asyncio.sleep(gecikme)
            if hata:
                raise hata
            kayit["baglanti"] += 1
            kayit["baglandi_zamani"].append(time.time())
            olay.set()
            try:
                yield SahteOturum(kayit)
            finally:
                kayit["kapandi"] += 1
        return baglan()


@pytest.fixture
def canli(monkeypatch):
    """Ağsız, sessiz, araçsız Canli: sohbet metni gönderip hemen biter."""
    c = object.__new__(canli_mod.Canli)
    live = SahteLive()
    c.client = SimpleNamespace(aio=SimpleNamespace(live=live))
    c._ayar = lambda: None
    c.kulak = SimpleNamespace(_bosalt=lambda: None)
    c.hoparlor = SimpleNamespace(caliyor=False)
    c.onay = None
    c.arayuz = SimpleNamespace(mesaj=lambda *a: None)
    c.gecmis = []
    c._sen, c._lotus = [], []
    c._on, c._on_kilit = None, threading.Lock()
    c._sifirla()

    async def al(s):  # cevap geldi ve tur bitti
        c.cevap_alindi = True

    async def bekle(*a):
        await asyncio.sleep(30)
    c._al = al
    c._mikrofon = c._yazili = lambda *a: bekle()
    c._onay_bekcisi = c._bekci = lambda *a: bekle()
    c.live = live
    return c


def _bekle(kosul, sure=3.0):
    bitis = time.time() + sure
    while time.time() < bitis:
        if kosul():
            return True
        time.sleep(0.01)
    return False


# ---------------------------------------------------------------- önceden bağlanma


def test_onceden_baglanip_metin_hazir_oturuma_gider(canli):
    assert canli.on_baglan(lambda: None) is True
    assert canli.live.baglandi.wait(2)  # yazıya dökme sürerken bağlantı kuruldu
    assert canli.live.kayit["gonderilen"] == []  # metin gelene kadar hiçbir şey gönderilmedi
    canli.sohbet("saat kaç", lambda: None)
    assert canli.live.kayit["baglanti"] == 1  # yeni bağlantı açılmadı
    assert canli.live.kayit["gonderilen"] == ["saat kaç"]


def test_uyandirma_yanlis_cikarsa_oturum_sessizce_kapanir(canli):
    canli.on_baglan(lambda: None)
    assert canli.live.baglandi.wait(2)
    canli.on_iptal()
    assert _bekle(lambda: canli.live.kayit["kapandi"] == 1)
    assert canli.live.kayit["gonderilen"] == []  # Gemini'ye hiçbir kullanıcı içeriği gitmedi


def test_iptal_baglanti_kurulmadan_gelse_de_hicbir_sey_gonderilmez(canli):
    canli.live.gecikme = 0.2
    canli.on_baglan(lambda: None)
    canli.on_iptal()  # bağlantı daha kurulmadan iptal
    assert _bekle(lambda: canli.live.kayit["kapandi"] == 1)
    assert canli.live.kayit["gonderilen"] == []


def test_iki_kez_on_baglan_tek_oturum(canli):
    canli.live.gecikme = 0.1
    assert canli.on_baglan(lambda: None) is True
    assert canli.on_baglan(lambda: None) is False  # altyazı + ön kontrol ikisi de tetikledi
    canli.sohbet("merhaba", lambda: None)
    assert canli.live.kayit["baglanti"] == 1 and canli.live.kayit["gonderilen"] == ["merhaba"]


def test_onceden_baglanti_hata_verirse_sohbet_hata_firlatir_klasige_gecilir(canli):
    canli.live.hata = ConnectionError("yok")
    canli.on_baglan(lambda: None)
    with pytest.raises(ConnectionError):
        canli.sohbet("saat kaç", lambda: None)


def test_komut_gelmezse_sure_dolunca_kapanir_sonra_yeniden_baglanilir(canli, monkeypatch):
    monkeypatch.setattr(canli_mod, "ON_BAGLANTI_SURESI", 0.1)
    canli.on_baglan(lambda: None)
    assert _bekle(lambda: canli.live.kayit["kapandi"] == 1)
    assert canli.live.kayit["gonderilen"] == []
    canli.sohbet("saat kaç", lambda: None)  # süre dolmuş oturum yerine yeni bağlantı
    assert canli.live.kayit["baglanti"] == 2 and canli.live.kayit["gonderilen"] == ["saat kaç"]


def test_onceden_baglanma_olmadan_eskisi_gibi(canli):
    canli.sohbet("saat kaç", lambda: None)
    assert canli.live.kayit["baglanti"] == 1 and canli.live.kayit["gonderilen"] == ["saat kaç"]


def test_zaman_cizelgesi_paralel_baglantida_okunakli(canli, monkeypatch):
    import logging
    import re
    satirlar = []

    class Toplayici(logging.Handler):
        def emit(self, r):
            satirlar.append(r.getMessage())
    monkeypatch.setattr(zaman.log, "handlers", [Toplayici()])
    monkeypatch.setattr(zaman, "_aktif", None)
    bas = time.time()
    canli.on_baglan(lambda: None)  # konuşma biter bitmez (ya da altyazıda) bağlanmaya başladı
    assert canli.live.baglandi.wait(2)
    time.sleep(0.05)
    zaman.basla(bas, kaynak="ses")
    zaman.isaret("konusma_bitti", bas)
    zaman.isaret("yazi")  # yazıya dökme bağlantıdan SONRA bitti
    canli.sohbet("saat kaç", lambda: None)  # Live turu canli.py'de bitirilip loga yazılır
    assert len(satirlar) == 1
    satir = satirlar[0]
    assert "\n" not in satir and "on_baglanti=evet" in satir and "yol=live" in satir
    adlar = re.findall(r"(\w+)=-?\d+", satir.split("|")[1])
    assert adlar.index("baglandi") < adlar.index("yazi") < adlar.index("gonderildi")
    assert all(int(x) >= 0 for x in re.findall(r"\(\+(-?\d+)\)", satir))  # zaman sırasında


def test_klasik_ve_groq_modunda_onceden_baglanilmaz():
    groq = lambda m: "x"  # noqa: E731
    y_live = Yonlendirici(live=lambda m: None, klasik=lambda m: "x", groq=groq, bekleme=Bekleme(10))
    assert y_live.live_denenecek() is True
    assert Yonlendirici(live=None, klasik=lambda m: "x", groq=groq, bekleme=Bekleme(10)).live_denenecek() is False
    assert Yonlendirici(live=lambda m: None, groq=groq, bekleme=Bekleme(10), mod="groq").live_denenecek() is False
    b = Bekleme(10)
    b.kota_doldu("live")
    assert Yonlendirici(live=lambda m: None, groq=groq, bekleme=b).live_denenecek() is False
    b2 = Bekleme(10)
    b2.kota_doldu("gemini")
    assert Yonlendirici(live=lambda m: None, groq=groq, bekleme=b2).live_denenecek() is False


def test_main_dogru_yerlerde_baglanir_ve_iptal_eder():
    kaynak = (KOK / "main.py").read_text(encoding="utf-8")
    dongu = kaynak[kaynak.index("while True:"):]
    assert dongu.index("on_baglan()") < dongu.index("kulak.yaziya_dok(veri)")  # yazıya dökmeyle paralel
    assert "kulak.uyandirma_duyuldu = on_baglan" in kaynak  # canlı altyazı "Lotus"u yakalayınca
    assert "if canli is not None and yon.live_denenecek():" in kaynak  # klasik/Groq'ta bağlanılmaz
    # uyandırma yanlış / boş metin / sadece "Lotus" / kapanış / Live'a gitmeyen komut: iptal
    assert dongu.count("on_iptal()") >= 6
    assert dongu.index("yol = isle(komut)") < dongu.index("on_iptal()  # komut Live'a gitmediyse")


# ---------------------------------------------------------------- gereksiz ön kontrolü atlama


def _konus(kulak_, monkeypatch, altyazi_lotus: bool):
    monkeypatch.setattr(km, "ARA_ARALIK", 0.0)
    duyuldu = []
    kulak_.uyandirma_duyuldu = lambda: duyuldu.append(1)
    kulak_.ara_metin = lambda m: None
    kulak_.cevaplar = ["Lotus saat kaç" if altyazi_lotus else "bugün hava güzel"] * 20
    t = np.arange(km.BLOK) / km.ORNEK_HIZI
    yuksek = (0.1 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    for _ in range(int(2 / km.BLOK_SN)):
        kulak_.kuyruk.put(yuksek)
    for _ in range(int(1.0 / km.BLOK_SN)):
        kulak_.kuyruk.put(np.zeros(km.BLOK, dtype=np.float32))
    tur, _ = kulak_.konusma_bekle(lambda: None)
    assert tur == "ses"
    return duyuldu


def test_altyazi_lotusu_yakaladiysa_isaretlenir_ve_baglanti_tetiklenir(kulak, monkeypatch):  # noqa: F811
    duyuldu = _konus(kulak, monkeypatch, altyazi_lotus=True)
    assert kulak.altyazi_lotus is True and duyuldu == [1]  # konuşma sürerken bir kez


def test_altyazi_yakalamadiysa_on_kontrol_yapilir(kulak, monkeypatch):  # noqa: F811
    duyuldu = _konus(kulak, monkeypatch, altyazi_lotus=False)
    assert kulak.altyazi_lotus is False and duyuldu == []


def test_main_altyazi_yakaladiysa_on_kontrolu_atlar():
    kaynak = (KOK / "main.py").read_text(encoding="utf-8")
    dongu = kaynak[kaynak.index("while True:"):]
    i_altyazi = dongu.index('getattr(kulak, "altyazi_lotus", False)')
    i_on = dongu.index("kulak.uyandirma_var_mi(veri)")
    assert i_altyazi < i_on and "elif not kulak.uyandirma_var_mi(veri)" in dongu  # yakaladıysa hiç çağrılmaz
    assert 'zaman.bilgi(on_kontrol="altyazi")' in dongu


# ---------------------------------------------------------------- sessizlik süresi


def test_sessizlik_varsayilani_07_ve_kulak_ayari_kullanir(kulak, monkeypatch):  # noqa: F811
    assert config.SESSIZLIK_SN == 0.7
    assert not hasattr(km, "SESSIZLIK_SN")  # sabit değil, ayar
    t = np.arange(km.BLOK) / km.ORNEK_HIZI
    yuksek = (0.1 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    kulak.ara_metin = None
    for _ in range(int(1.5 / km.BLOK_SN)):
        kulak.kuyruk.put(yuksek)
    for _ in range(int(0.8 / km.BLOK_SN)):  # 0,8 sn sessizlik: 0,7'de biter (eskiden 1,0 gerekirdi)
        kulak.kuyruk.put(np.zeros(km.BLOK, dtype=np.float32))
    tur, _ = kulak.konusma_bekle(lambda: None)
    assert tur == "ses"
    assert kulak.sessizlik_zamani - kulak.konusma_bitisi == pytest.approx(0.7, abs=km.BLOK_SN + 1e-6)


def _config_sessizlik(deger):
    ortam = dict(os.environ, SESSIZLIK_SN=deger, PYTHONIOENCODING="utf-8")
    r = subprocess.run([sys.executable, "-c", "from lotus import config; print(config.SESSIZLIK_SN)"], cwd=KOK,
                       env=ortam, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-500:]
    return float(r.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("deger, beklenen", [("1,2", 1.2), ("0.9", 0.9), ("0.05", 0.3), ("10", 3.0), ("abc", 0.7)])
def test_sessizlik_env_den_ayarlanir(deger, beklenen):
    assert _config_sessizlik(deger) == beklenen


def test_readme_ve_env_ornegi_sessizlik_ayari():
    readme = (KOK / "README.md").read_text(encoding="utf-8")
    assert "| `SESSIZLIK_SN` | `0.7` |" in readme and "Cümlelerin bölünüyorsa artır" in readme
    assert "SESSIZLIK_SN" in (KOK / ".env.example").read_text(encoding="utf-8")
