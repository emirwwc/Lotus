"""Kamera kullanıcı kapatana kadar açık kalır: duraklama, yerel konuşma algılama, yeniden bağlanma, boş görüntü.
main.asistan() döngüsü, Kulak.konusma_bekle, Canli ve KameraOturumu gerçektir; mikrofon, Whisper, kamera, hoparlör ve
Gemini sahtedir. İnternete çıkılmaz."""
import gc
import queue
import threading
import time
import tracemalloc
import types as t

import numpy as np
import pytest
from PIL import Image

import main
from lotus import canli as canli_mod
from lotus import config, durum, kilit_uyku, zaman
from lotus import kulak as km
from lotus.yetenekler import gorme
from test_gorme import SahteKap, _renk, ac_, bekle, desenli, ortam  # noqa: F401
from test_hizlanma import _internet_yok  # noqa: F401  (asyncio'nun yerel soketine izin)
from test_kamera_live import Arayuz, SahteLive

KIRMIZI, MAVI = (200, 30, 30), (30, 30, 200)


class Mikrofon(km.Kulak):
    """Gerçek dinleyici (konusma_bekle), sahte mikrofon: 30 ms'lik sessiz bloklar; konus() ile söz araya girer."""

    def __init__(self, agiz, arayuz):
        self.agiz, self.arayuz, self.susturuldu = agiz, arayuz, False
        self.diger_konusuyor = lambda: False
        self.kuyruk, self.gurultu, self.akis = queue.Queue(), 0.001, None
        self.ara_metin, self._ara_tur, self._ara_calisiyor, self._genis_tur = None, 0, False, -1
        self.altyazi_genis, self.uyandirma_duyuldu, self.altyazi_lotus = (lambda: False), None, False
        self.cihazlar, self.cihaz_nedenleri, self.hizli = {}, {}, None
        self.soylenecek, self.dokulen, self.sozler = queue.Queue(), [], {}
        self._dur = threading.Event()

    def basla(self):
        threading.Thread(target=self._uret, daemon=True).start()

    def _uret(self):
        while not self._dur.wait(0.03):
            try:
                blok = self.soylenecek.get_nowait()
            except queue.Empty:
                blok = np.zeros(km.BLOK, dtype=np.float32)
            self.kuyruk.put(blok)

    def konus(self, metin, sn=0.6, konusma=True):
        """Her sözün genliği farklıdır (hangi söz olduğu sesten anlaşılır); ilk blok başını işaretler."""
        g = 0.1 + 0.02 * len(self.sozler)
        self.sozler[round(g, 2)] = (metin, konusma)
        for i in range(int(sn / km.BLOK_SN)):
            self.soylenecek.put(np.full(km.BLOK, 0.9 if i == 0 else g, dtype=np.float32))

    def _soz(self, ses):
        return self.sozler.get(round(float(np.median(ses[ses > 0.05])), 2), ("", False)) if (ses > 0.05).any() else ("", False)

    def konusma_var_mi(self, ses):
        return self._soz(ses)[1]

    def yaziya_dok(self, ses):
        self.dokulen.append((self._soz(ses)[0], bool((ses > 0.85).any())))  # (metin, sözün başı duyuldu mu)
        return self._soz(ses)[0]

    def hizli_metin(self, ses):
        return self._soz(ses)[0]

    def uyandirma_var_mi(self, ses):
        return "lotus" in self._soz(ses)[0].lower()


@pytest.fixture
def lotus(ortam, monkeypatch):  # noqa: F811
    """Çalışan Lotus (main.asistan). x.ac(): kullanıcı "Lotus kameraya bak" der, kamera Live'da açılır."""
    x = t.SimpleNamespace(sunucu=SahteLive(), arayuz=Arayuz(), renk=KIRMIZI, siyah=False, soylenen=[], klasik=[],
                          klasik_hata=None, kapandi=threading.Event(), kayma=0.0)
    x.kap = SahteKap(lambda no: Image.new("RGB", (64, 48)) if x.siyah else desenli((64, 48), x.renk), fps=60)
    x.arayuz.hazir = threading.Event()
    x.arayuz.hazir.set()
    x.arayuz.kayitli_kompakt = lambda: False
    monkeypatch.setattr(gorme, "GONDERIM_ARALIGI", 0.1)
    monkeypatch.setattr(gorme, "BOS_SINIRI", 0.3)
    monkeypatch.setattr(gorme, "BAGLANMA_ARALARI", (0.0, 0.1, 0.2))
    for ad, deger in (("SADECE_ISIMLE", True), ("MOD", "live"), ("GROQ_API_KEY", ""), ("SESSIZLIK_SN", 0.3)):
        monkeypatch.setattr(config, ad, deger)
    monkeypatch.setattr(canli_mod, "sistem_metni", lambda h, g: "")
    monkeypatch.setattr(zaman, "_aktif", None)
    asil = canli_mod.Hoparlor
    monkeypatch.setattr(canli_mod, "Hoparlor", lambda arayuz, sessiz=False: x.__dict__.setdefault(
        "hoparlor", asil(arayuz, True)))
    monkeypatch.setattr(canli_mod.genai, "Client", lambda **k: t.SimpleNamespace(
        vertexai=False, _api_client=t.SimpleNamespace(vertexai=False), aio=t.SimpleNamespace(live=x.sunucu)))

    class Agiz:
        def __init__(self, arayuz, sessiz=False):
            self.konusuyor, self.son_bitis = threading.Event(), 0.0

        def soyle(self, m):
            x.soylenen.append(m)

        bip = sustur = lambda self: None

    class Beyin:
        def __init__(self, *a):
            pass

        def sor_ham(self, metin):
            x.klasik.append((metin, gorme.soru_karesi()))
            if x.klasik_hata:
                raise x.klasik_hata
            return "Klasik cevap."

    def kulak_yap(agiz, arayuz):
        x.agiz, x.kulak = agiz, Mikrofon(agiz, arayuz)
        return x.kulak

    def araclar(arayuz, hafiza, onay, *a, **k):
        bos = t.SimpleNamespace(basla=lambda: None)
        return (gorme.araclar(onay, arayuz, ac=x.kap.ac, listele=lambda: ["Integrated Camera"], engel=lambda: False),
                t.SimpleNamespace(zamanlayici=bos, takilma=bos, uzun=bos, deprem=bos, guncelleme=bos,
                                  gpu=t.SimpleNamespace()))
    asil_yon = main.Yonlendirici

    def yon_kur(araclar, hafiza, gecmis, beyin, live=None, arayuz=None, komut_kaydi=None, koruma=None):
        return asil_yon(live=live, klasik=beyin.sor_ham, groq=None, bekleme=main.Bekleme(),
                        gemini_mesaji=lambda e: "Ulaşamadım.", komut_kaydi=komut_kaydi)

    class Sistem:
        def __init__(self, arayuz, oyun_degisti=None):
            x.oyun_degisti = oyun_degisti

        def basla(self):
            pass
    for ad, deger in (("Agiz", Agiz), ("Hafiza", lambda: None), ("Beyin", Beyin), ("tum_araclar", araclar),
                      ("yonlendirici_kur", yon_kur), ("Sistem", Sistem), ("KayitliGecmis", list)):
        monkeypatch.setattr(main, ad, deger)
    monkeypatch.setattr(main.internet, "TCMB", None)
    monkeypatch.setattr(km, "Kulak", kulak_yap)
    import sys
    monkeypatch.setitem(sys.modules, "keyboard", t.SimpleNamespace(add_hotkey=lambda *a: None))
    gorme.ayar_yaz(True)
    from lotus import arayuz as am
    x.api = am.Api()
    pencere = t.SimpleNamespace(destroy=x.kapandi.set, minimize=lambda: None)
    x.api._pencere = pencere
    iplik = threading.Thread(target=main.asistan, args=(x.arayuz, x.api, pencere, True), daemon=True)
    iplik.start()
    assert bekle(lambda: getattr(x, "kulak", None) is not None and x.arayuz.mevcut == "bekliyor", 5)

    def ac():
        x.kulak.konus("Lotus kameraya bak")
        assert bekle(lambda: x.sunucu.say("metin") == 1, 5), "komut Live'a gitmedi"
        x.sunucu.arac("kamerayla_bak", soru="")
        assert bekle(lambda: x.sunucu.say("arac") == 1)
        x.sunucu.parca("Açtım.", 0.1, uretim=True)
        x.sunucu.parca(bitti=True)
        o = gorme.etkin()
        assert bekle(lambda: x.sunucu.say("video") >= 1 and x.sunucu.say("ses") >= 1)
        o._saat = lambda: time.monotonic() + x.kayma  # sahte saat
        return o

    def ileri(sn):
        x.kayma += sn

    def duraklat(o):
        bekle(lambda: not durum.live_oturumu is None)
        time.sleep(0.5)  # "Açtım." sözü bitsin
        x.hoparlor.son_ses -= 31  # Lotus'un son sözü de 31 sn önceydi
        ileri(31)
        assert bekle(lambda: o.duraklatildi and durum.live_oturumu is None and x.sunucu.acik == 0), "duraklamadı"

    def sayim():
        return x.sunucu.say("video"), x.sunucu.say("ses"), x.sunucu.say("metin")
    x.ac, x.ileri, x.duraklat, x.sayim = ac, ileri, duraklat, sayim
    yield x
    gorme.kapat("lotus", bekle=2)
    bitis = time.monotonic() + 8
    while iplik.is_alive() and time.monotonic() < bitis:  # ana döngü bitsin
        if x.api._kuyruk.empty():
            x.api._kuyruk.put("kapan lotus")
        iplik.join(0.5)
        if iplik.is_alive():
            x.api._sus()
            iplik.join(1.0)
    x.kulak._dur.set()
    assert not iplik.is_alive(), "ana döngü kapanmadı"


# ---------------------------------------------------------------- duraklama ve sürdürme

def test_susunca_kamera_acik_kalir_ne_kare_ne_ses_gider(lotus):
    o = lotus.ac()
    lotus.duraklat(o)
    time.sleep(0.1)
    once, okunan = lotus.sayim(), lotus.kap.okunan
    for _ in range(10):  # 10 dakika (sahte saat)
        lotus.ileri(60)
        time.sleep(0.12)
    assert o.acik and gorme.etkin() is o and lotus.kap.okunan > okunan + 20  # kamera ve önizleme sürüyor
    r = gorme.hud_karesi(0)
    assert r["resim"] and r["durum"] == "duraklatildi"
    assert lotus.sayim() == once and lotus.sunucu.acik == 0 and lotus.sunucu.say("baglandi") == 1  # boş oturum da yok
    assert lotus.kulak.kuyruk.qsize() < 10  # mikrofon kuyruğu birikmiyor
    assert lotus.arayuz.turler() == ["ac"]


def test_konusunca_lotus_demeden_guncel_kareyle_surer(lotus):
    o = lotus.ac()
    lotus.duraklat(o)
    lotus.renk = MAVI  # duraklamada başka bir şey gösterildi
    time.sleep(0.1)
    video = lotus.sunucu.say("video")
    lotus.kulak.konus("bu ne renk")
    assert bekle(lambda: lotus.sunucu.say("metin") == 2, 4)
    assert ("bu ne renk", True) in lotus.kulak.dokulen  # sözün başı da yazıya döküldü
    p = lotus.sunucu.veriler("metin")[1].parts
    assert _renk(p[0].inline_data.data) == (25, 25, 200) and p[1].text == "bu ne renk"  # önce O ANKİ kare
    assert lotus.sunucu.oturum(2)[0][0] == "metin"  # kareyle soru her şeyden önce
    assert bekle(lambda: lotus.sunucu.say("video") > video + 1 and not o.duraklatildi)  # canlı akış sürüyor
    assert all(_renk(v.data) == (25, 25, 200) for v in lotus.sunucu.veriler("video")[video:])
    assert len(lotus.kap.acilanlar) == 1 and bekle(lambda: o.durum_kodu() == "canli")


def test_gurultu_ve_lotusun_kendi_sesi_gonderimi_baslatmaz(lotus):
    o = lotus.ac()
    lotus.duraklat(o)
    once = lotus.sayim()
    lotus.kulak.konus("", konusma=False)  # klavye, kapı: ses var, konuşma yok
    time.sleep(1.2)
    assert o.duraklatildi and lotus.sayim() == once
    lotus.agiz.konusuyor.set()  # Lotus konuşuyor (ör. deprem bildirimi)
    lotus.kulak.konus("lotusun kendi sesi")
    time.sleep(1.0)
    lotus.agiz.son_bitis = time.time()
    lotus.agiz.konusuyor.clear()
    time.sleep(0.6)
    assert o.duraklatildi and lotus.sayim() == once and not any("kendi" in m for m, _ in lotus.kulak.dokulen)


def test_duraklamada_hatirlatma_gonderimi_baslatmaz(lotus):
    """Lotus'un kendi başlattığı tur söylenir ama ne kare ne mikrofon sesi gider, duraklama kalkmaz."""
    o = lotus.ac()
    lotus.duraklat(o)
    video, ses, metin = lotus.sayim()
    lotus.api._kuyruk.put(("hatirlatma", "su iç"))
    assert bekle(lambda: lotus.sunucu.say("metin") == metin + 1)
    assert len(lotus.sunucu.veriler("metin")[-1].parts) == 1
    lotus.sunucu.parca("Su iç.", 0.1, uretim=True)
    lotus.sunucu.parca(bitti=True)
    assert bekle(lambda: lotus.sunucu.acik == 0, 4)
    assert lotus.sayim()[:2] == (video, ses) and o.duraklatildi and o.acik


def test_tam_duraklarken_baslayan_soz_kaybolmaz(lotus):
    o = lotus.ac()
    time.sleep(0.5)
    lotus.hoparlor.son_ses -= 31
    lotus.kulak.konus("peki bu ne", sn=1.2)
    time.sleep(0.3)  # söz sürüyor ama sunucudan henüz yazısı gelmedi
    lotus.ileri(31)
    assert bekle(lambda: ("peki bu ne", True) in lotus.kulak.dokulen, 5)  # yerel dinleyici baştan duydu
    assert bekle(lambda: lotus.sunucu.say("metin") == 2) and o.acik


def test_duraklamada_kamerayi_kapat(lotus):
    o = lotus.ac()
    lotus.duraklat(o)
    once = lotus.sayim()
    lotus.kulak.konus("kamerayı kapat")
    assert bekle(lambda: not o.acik, 4) and o.neden == "kullanici" and bekle(lambda: lotus.kap.kapandi)
    assert bekle(lambda: main.KAMERA_KAPANDI in lotus.soylenen) and lotus.sayim() == once


def test_sus_kamerayi_kapatmaz(lotus):
    o = lotus.ac()
    lotus.api._sus()
    assert bekle(lambda: lotus.sunucu.acik == 0) and o.acik and o.duraklatildi
    once = lotus.sayim()
    time.sleep(0.4)
    assert lotus.sayim() == once


# ---------------------------------------------------------------- bağlantı koparsa

@pytest.mark.parametrize("kopar", [
    lambda s: s.kuyruk.put(ConnectionError("koptu")),                       # 10 dk'lık bağlantı ömrü, 1008...
    lambda s: s._mesaj(go_away=t.SimpleNamespace(time_left="50s")),         # sunucu önceden haber verdi
])
def test_kopunca_kamera_acik_kalir_yeniden_baglanir(lotus, kopar):
    o = lotus.ac()
    time.sleep(0.5)
    lotus.renk = MAVI
    time.sleep(0.1)
    kopar(lotus.sunucu)
    assert bekle(lambda: lotus.sunucu.say("baglandi") == 2 and lotus.sunucu.acik == 1, 4)
    assert bekle(lambda: sum(1 for tur, _ in lotus.sunucu.oturum(2) if tur == "ses") > 3)
    gelen = lotus.sunucu.oturum(2)
    assert gelen[0][0] == "video" and _renk(gelen[0][1].data) == (25, 25, 200)  # yeni oturum önce o anki kareyi görür
    assert o.acik and len(lotus.kap.acilanlar) == 1 and lotus.arayuz.turler() == ["ac"]
    assert bekle(lambda: o.durum_kodu() == "canli")


def test_kopunca_cevapsiz_soz_bastan_gonderilir(lotus):
    lotus.ac()
    time.sleep(0.5)
    lotus.kulak.konus("bu ne", sn=0.6)
    time.sleep(0.5)
    lotus.sunucu.kuyruk.put(ConnectionError("koptu"))
    assert bekle(lambda: lotus.sunucu.say("baglandi") == 2, 4)

    def basi_gitti():
        return any(np.frombuffer(v.data, dtype=np.int16).max() > 0.85 * 32767
                   for tur, v in lotus.sunucu.oturum(2) if tur == "ses")
    assert bekle(basi_gitti), "sözün başı yeni oturuma gitmedi"


def test_cevaplanan_soz_ve_calisan_arac_yeniden_gonderilmez(lotus):
    """Araç çalıştıktan sonra kopma: aynı komut ikinci kez gönderilip aynı iş iki kez yapılmasın."""
    lotus.ac()
    time.sleep(0.5)
    lotus.kulak.konus("sesi aç", sn=0.5)
    time.sleep(0.8)
    lotus.sunucu.arac("sormadan_bakma_ayari", acik=True)
    assert bekle(lambda: lotus.sunucu.say("arac") == 2)
    lotus.sunucu.kuyruk.put(ConnectionError("koptu"))
    assert bekle(lambda: lotus.sunucu.say("baglandi") == 2, 4)
    time.sleep(0.4)
    assert all(np.frombuffer(v.data, dtype=np.int16).max() == 0
               for tur, v in lotus.sunucu.oturum(2) if tur == "ses")


def test_baglanamazsa_kamera_acik_ulasilamiyor_yazar_konusunca_surer(lotus):
    o = lotus.ac()
    time.sleep(0.5)
    lotus.sunucu.baglanma_hatasi = ConnectionError("ağ yok")
    lotus.klasik_hata = ConnectionError("ağ yok")
    lotus.sunucu.kuyruk.put(ConnectionError("koptu"))
    assert bekle(lambda: o.durum_kodu() == "ulasilamiyor", 5)
    deneme = lotus.sunucu.denenen
    assert deneme == 1 + len(gorme.BAGLANMA_ARALARI)
    time.sleep(0.8)
    assert lotus.sunucu.denenen == deneme and o.acik and gorme.hud_karesi(0)["resim"]  # sonsuz deneme yok
    lotus.kulak.konus("orada mısın")  # hâlâ yok: kamera yine kapanmaz
    assert bekle(lambda: "Ulaşamadım." in lotus.soylenen, 5) and o.acik and o.durum_kodu() == "ulasilamiyor"
    lotus.sunucu.baglanma_hatasi = None
    time.sleep(0.2)
    lotus.kulak.konus("bu ne")
    assert bekle(lambda: lotus.sunucu.say("metin") == 2, 5) and bekle(lambda: o.durum_kodu() == "canli")


def test_baglanip_hemen_kopan_sunucuda_sonsuz_dongu_yok(lotus):
    o = lotus.ac()
    time.sleep(0.5)
    lotus.sunucu.hemen_kopar = True
    lotus.sunucu.kuyruk.put(ConnectionError("koptu"))
    assert bekle(lambda: o.durum_kodu() == "ulasilamiyor", 6) and o.acik
    assert lotus.sunucu.denenen <= 1 + len(gorme.BAGLANMA_ARALARI)


def test_live_acilamazsa_klasikten_surer(lotus):
    """Live'a bağlanılamıyor ama klasik Gemini çalışıyor: soru yerelde yazıya dökülür, o anki kareyle cevaplanır."""
    o = lotus.ac()
    lotus.duraklat(o)
    lotus.renk = MAVI
    time.sleep(0.1)
    lotus.sunucu.baglanma_hatasi = ConnectionError("live yok")
    ses = lotus.sunucu.say("ses")
    lotus.kulak.konus("bu ne")
    assert bekle(lambda: len(lotus.klasik) == 1, 5) and lotus.klasik[0][0] == "bu ne"
    assert _renk(lotus.klasik[0][1]) == (25, 25, 200)
    assert bekle(lambda: "Klasik cevap." in lotus.soylenen) and bekle(lambda: o.durum_kodu() == "klasik")
    assert o.acik and lotus.sunucu.say("ses") == ses


# ---------------------------------------------------------------- görüntü siyah kalırsa

def test_siyah_goruntude_gonderim_durur_gelince_surer(lotus):
    o = lotus.ac()
    time.sleep(0.5)
    lotus.hoparlor.son_ses -= 31  # "Açtım." yankısı sayılıp kuyruk boşaltılmasın
    lotus.siyah = True
    assert bekle(lambda: o.durum_kodu() == "goruntu_yok" and lotus.sunucu.acik == 0, 4)
    once = lotus.sayim()
    # görüntü yokken söz yine "Lotus" demeden gider (21.12 bulgusu) ama kare gitmez; model uydurmasın diye not düşülür
    lotus.kulak.konus("bu ne")
    assert bekle(lambda: lotus.sunucu.say("metin") == once[2] + 1, 4)
    assert [x.text for x in lotus.sunucu.veriler("metin")[-1].parts] == ["bu ne", gorme.GORUNTU_YOK_NOTU]
    lotus.sunucu.parca("Görüntü yok.", 0.1, uretim=True)
    lotus.sunucu.parca(bitti=True)
    assert bekle(lambda: lotus.sunucu.acik == 0, 4)
    assert o.acik and lotus.sunucu.say("video") == once[0] and not lotus.kap.kapandi
    lotus.siyah, lotus.renk = False, MAVI
    assert bekle(lambda: lotus.sunucu.say("video") > once[0] and o.durum_kodu() == "canli", 4)  # kendiliğinden sürdü
    assert _renk(lotus.sunucu.veriler("video")[once[0]].data) == (25, 25, 200) and len(lotus.kap.acilanlar) == 1


def test_siyah_goruntude_kamerayi_kapat_ve_lotus_komutu(lotus):
    o = lotus.ac()
    time.sleep(0.5)
    lotus.hoparlor.son_ses -= 31
    lotus.siyah = True
    assert bekle(lambda: o.goruntu_yok and lotus.sunucu.acik == 0, 4)
    lotus.kulak.konus("Lotus saat kaç")  # adıyla seslenince komut yazı olarak gider, görüntü uydurmasın diye not düşülür
    assert bekle(lambda: lotus.sunucu.say("metin") == 2, 4)
    p = lotus.sunucu.veriler("metin")[1].parts
    assert [x.text for x in p] == ["saat kaç", gorme.GORUNTU_YOK_NOTU]
    lotus.sunucu.parca("Üç.", 0.1, uretim=True)
    lotus.sunucu.parca(bitti=True)
    assert bekle(lambda: lotus.sunucu.acik == 0, 4)
    time.sleep(1.1)
    lotus.kulak.konus("kamerayı kapat")
    assert bekle(lambda: not o.acik, 4) and o.neden == "kullanici"


# ---------------------------------------------------------------- kapanış: duraklamada da, akarken de; yeniden açılmaz

KAPATAN = {
    "dugme": lambda x: x.api.kamera_kapat(),
    "oyun": lambda x: x.oyun_degisti(True),
    "deprem": lambda x: __import__("lotus.kartlar", fromlist=["goster"]).goster("deprem", buyukluk=5.1, yer="Deneme"),
    "kilit": lambda x: setattr(gorme, "kilitli_mi", lambda: True),
    "uyku": lambda x: setattr(gorme.etkin()._uyku, "_fark", gorme.etkin()._uyku._fark - 60),
    "lotus": lambda x: gorme.kapat("lotus"),
}


@pytest.mark.parametrize("duraklamada", [False, True])
@pytest.mark.parametrize("neden", KAPATAN)
def test_kapatan_durumlar_ve_kendiliginden_acilmaz(lotus, monkeypatch, neden, duraklamada):
    monkeypatch.setattr(gorme, "kilitli_mi", lambda: False)
    o = lotus.ac()
    if duraklamada:
        lotus.duraklat(o)
    KAPATAN[neden](lotus)
    assert bekle(lambda: not o.acik, 2) and o.neden == neden and bekle(lambda: lotus.kap.kapandi)
    time.sleep(0.1)
    once = lotus.sayim()
    if neden == "kilit":
        gorme.kilitli_mi = lambda: False
    lotus.ileri(120)
    lotus.kulak.konus("bu ne")
    time.sleep(1.0)
    assert lotus.sayim() == once and gorme.etkin() is None and len(lotus.kap.acilanlar) == 1
    assert durum.kullanici_sozu is None  # eski cümleyle model kamerayı yeniden açtıramaz


def test_aygit_hatasi_kapatir(lotus):
    o = lotus.ac()
    lotus.kap.sinir = lotus.kap.okunan + 3
    assert bekle(lambda: not o.acik) and o.neden == "hata" and bekle(lambda: lotus.sunucu.acik == 0, 4)


# ---------------------------------------------------------------- birimler: sahte saat, uyku, bellek

def test_sahte_saatle_10_dk_acik(monkeypatch):
    monkeypatch.setattr(durum, "oyun_modu", False)
    monkeypatch.setattr(gorme, "kilitli_mi", lambda: False)
    o = gorme.KameraOturumu("k", saat=lambda: 0.0)
    o.hazir = True
    durumlar = [(sn, o.denetle(float(sn)), o.duraklatildi) for sn in range(0, 601)]
    assert all(neden is None for _, neden, _ in durumlar) and o.acik
    assert [d for sn, _, d in durumlar if sn < 30] == [False] * 30 and all(d for sn, _, d in durumlar if sn >= 30)


def test_uyku_algilama():
    sayac = [(100.0, 90.0)]
    u = kilit_uyku.UykuIzle(lambda: None, sayaclar=lambda: sayac[0])
    sayac[0] = (160.0, 150.0)
    assert not u.uyudu_mu()  # yalnız zaman geçti
    sayac[0] = (760.0, 151.0)
    assert u.uyudu_mu()
    u.birak()
    u.birak()


def test_bellek_buyumez(ortam, monkeypatch):  # noqa: F811
    """Uzun süre açık kalan kamera: yalnız son kare tutulur, sesin tamponu sınırlıdır."""
    kap = SahteKap(fps=2000)
    ac_(ortam, None, kap)
    c = object.__new__(canli_mod.Canli)
    from collections import deque
    c.kulak, c._soz, c._soz_suruyor, c._soz_sonu = t.SimpleNamespace(esik=0.01), deque(maxlen=canli_mod.SOZ_BLOKLARI), False, 0.0
    blok = np.full(480, 0.1, dtype=np.float32)

    def tur(n):
        hedef = kap.okunan + n
        son = 0
        while kap.okunan < hedef:
            son = gorme.hud_karesi(son)["no"]
            c._soz_izle([blok.copy() for _ in range(20)])
        gc.collect()
    tracemalloc.start()
    try:
        tur(400)
        once = tracemalloc.get_traced_memory()[0]
        tur(1600)
        sonra = tracemalloc.get_traced_memory()[0]
    finally:
        tracemalloc.stop()
    assert sonra - once < 300_000, f"{(sonra - once) / 1024:.0f} KB büyüdü"
    assert len(kap.canli_kareler) <= 3 and len(c._soz) <= canli_mod.SOZ_BLOKLARI


# ---------------------------------------------------------------- görüntü yokken "Lotus" demeden konuşma (21.12 bulgusu)

def test_goruntu_yokken_lotus_demeden_soz_gider_gurultu_gitmez(lotus):
    """Gerçek denemede kamera açıkken görüntü boşalınca "Beni görebiliyor musun?" ve "Bana bak." ön kontrolde elendi:
    görüntü yokken takipte() False dönüyor, "Lotus" şartı geri geliyordu."""
    o = lotus.ac()
    time.sleep(0.5)
    lotus.hoparlor.son_ses -= 31
    lotus.siyah = True
    assert bekle(lambda: o.goruntu_yok and lotus.sunucu.acik == 0, 4)
    lotus.kulak.konus("gürültü", konusma=False)  # açık gürültü (konuşma yok): elenir, hiçbir şey gitmez
    time.sleep(1.2)
    assert lotus.sunucu.say("metin") == 1
    lotus.kulak.konus("Beni görebiliyor musun?")  # "Lotus" yok
    assert bekle(lambda: lotus.sunucu.say("metin") == 2, 4), "görüntü yokken söz elendi"
    p = lotus.sunucu.veriler("metin")[1].parts
    assert [x.text for x in p] == ["Beni görebiliyor musun?", gorme.GORUNTU_YOK_NOTU]
    assert not any(m == "gürültü" for m, _ in lotus.kulak.dokulen)  # gürültü yazıya bile dökülmedi
    lotus.sunucu.parca("Görüntü gelmiyor.", 0.1, uretim=True)
    lotus.sunucu.parca(bitti=True)
    assert bekle(lambda: lotus.sunucu.acik == 0, 4)
    time.sleep(1.1)
    lotus.kulak.konus("kamerayı kapat")  # görüntü yokken de "Lotus" demeden kapanır
    assert bekle(lambda: not o.acik, 4) and o.neden == "kullanici"


def test_kamera_acikken_on_kontrol_calismaz_gurultu_ve_uydurma_elenir(lotus, monkeypatch):
    """Kamera canlıyken "Lotus" demeden söylenen söz ön kontrole hiç girmez; açık gürültü (Silero) ve Whisper'ın
    uydurma çıktısı ("Altyazı M.K.") gönderilmez."""
    o = lotus.ac()
    lotus.duraklat(o)
    cagri = []
    monkeypatch.setattr(lotus.kulak, "uyandirma_var_mi", lambda ses: cagri.append(1) or False)
    once = lotus.sayim()
    lotus.kulak.konus("kapı çarptı", konusma=False)
    time.sleep(1.2)
    lotus.kulak.konus("")  # konuşma var ama Whisper bir şey çıkaramadı / uydurma (yaziya_dok "" döner)
    time.sleep(1.5)
    # Whisper'ı beklerken Live önceden bağlanabilir (eski davranış) ama ne söz ne kare ne ses gider
    assert lotus.sayim() == once and o.duraklatildi and lotus.sunucu.acik == 0
    lotus.kulak.konus("Bana bak.")
    assert bekle(lambda: lotus.sunucu.say("metin") >= 2, 4), "söz elendi"
    assert cagri == []  # kamera açıkken ön kontrol hiç çağrılmadı
    assert "Bana bak." in [x.text for x in lotus.sunucu.veriler("metin")[1].parts]


def test_kamera_kapaliyken_on_kontrol_suruyor(lotus, monkeypatch):
    """Kamera kapalıyken eski davranış: "Lotus" geçmeyen söz ön kontrolde elenir, Gemini'ye bir şey gitmez."""
    gorme.kapat("kullanici")
    time.sleep(0.3)
    lotus.kulak.konus("Bana bak.")
    time.sleep(1.5)
    assert lotus.sunucu.say("metin") == 0
