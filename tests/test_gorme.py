"""Görme: canlı kamera, ekrana bakma ve "açıkça istediğimde sormadan bak" ayarı (lotus/yetenekler/gorme.py, ekran.py).
Kamera ve Gemini taklit edilir: gerçek kamera açılmaz, Google'a istek gitmez; ayar dosyası tmp_path'te.
Canlı mod (Gemini Live'a kare akışı) tests/test_kamera_live.py'de."""
import gc
import io
import json
import logging
import re
import threading
import time
import types
import weakref
from pathlib import Path

import pytest
from PIL import Image

from lotus import config, durum
from lotus.onay import RED_MESAJI, Hata
from lotus.yetenekler import ekran, gorme

KOK = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- sahteler

class SahteOnay:
    def __init__(self, cevap=True, sorulunca=None):
        self.cevap, self.istekler, self.sorulunca = cevap, [], sorulunca

    def iste(self, baslik, ayrinti, resim=None, zaman_asimi=90):
        self.istekler.append((baslik, ayrinti, resim))
        if self.sorulunca:
            self.sorulunca()
        return self.cevap


class SahteArayuz:
    def __init__(self):
        self.gosterge, self.kutu, self.bilgiler = [], [], []

    def bakiyor(self, acik, kaynak="kamera"):
        self.gosterge.append((acik, kaynak))

    def onizleme(self, tur, resim=None, metin=None, kaynak="kamera"):
        self.kutu.append({"tur": tur, "resim": resim, "metin": metin, "kaynak": kaynak})

    def bilgi(self, metin):
        self.bilgiler.append(metin)

    def turler(self):
        return [k["tur"] for k in self.kutu]


def desenli(boyut, renk):
    """Gerçek görüntüye benzeyen kare: düz zemin + sağ altta beyaz alan (boş kare sayılmaz; merkez rengi = renk)."""
    g = Image.new("RGB", boyut, renk)
    w, h = boyut
    g.paste((255, 255, 255), (w * 3 // 4, h * 3 // 4, w, h))
    return g


class Kare:
    """av.VideoFrame yerine: to_image çağrılana kadar çevrilmez."""

    def __init__(self, kap, no):
        self.kap, self.no = kap, no

    def to_image(self):
        self.kap.cevrilen += 1
        return self.kap.cizim(self.no)


class SahteKap:
    """Gerçek zamanlı sahte kamera (varsayılan 200 fps). Aygıt adıyla "açılır"; kapatılana kadar kare verir."""

    def __init__(self, cizim=None, fps=200, sinir=None, acilis=0.0):
        self.cizim = cizim or (lambda no: desenli((64, 48), (200, 30, 30)))
        self.fps, self.sinir, self.acilis = fps, sinir, acilis
        self.acilanlar, self.okunan, self.cevrilen, self.kapandi = [], 0, 0, False
        self.canli_kareler = weakref.WeakSet()
        self.streams = types.SimpleNamespace(video=["akis0"])

    def ac(self, ad):
        self.acilanlar.append(ad)
        self.kapandi = False
        if self.acilis:
            time.sleep(self.acilis)
        return self

    def decode(self, akis):
        while self.sinir is None or self.okunan < self.sinir:
            assert not self.kapandi, "kapalı kameradan okundu"
            self.okunan += 1
            k = Kare(self, self.okunan)
            self.canli_kareler.add(k)
            yield k
            del k
            time.sleep(1 / self.fps)

    def close(self):
        self.kapandi = True


def bekle(kosul, sn=3.0):
    bitis = time.monotonic() + sn
    while time.monotonic() < bitis:
        if kosul():
            return True
        time.sleep(0.005)
    return bool(kosul())


@pytest.fixture
def ortam(tmp_path, monkeypatch):
    """Ayar dosyası geçici klasörde, sahte Gemini anahtarı ve sahte Gemini cevabı; kullanıcı bir şey istedi."""
    from lotus import arayuz
    monkeypatch.setattr(arayuz, "HUD_AYAR", tmp_path / "hud.json")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "sahte-anahtar")
    monkeypatch.setattr(durum, "oyun_modu", False)
    monkeypatch.setattr(durum, "kullanici_sozu", "Lotus elimdekine bak")
    monkeypatch.setattr(durum, "yedek_aktif", False)
    monkeypatch.setattr(durum, "live_oturumu", None)
    monkeypatch.setattr(gorme, "YENIDEN_DENEME", 0.0)
    monkeypatch.setattr(gorme, "konusuyor_mu", lambda: False)
    monkeypatch.setattr(gorme, "kilitli_mi", lambda: False)
    gonderilen = []

    def sahte_sor(istemci, veri, soru, ne):
        gonderilen.append((veri, soru, ne))
        return "Elinde kırmızı bir kupa var."
    monkeypatch.setattr(gorme, "gemini_sor", sahte_sor)
    monkeypatch.setattr(ekran.genai, "Client", lambda **k: object())
    monkeypatch.setattr("google.genai.Client", lambda **k: object())
    yield types.SimpleNamespace(gonderilen=gonderilen, hud=tmp_path / "hud.json", klasor=tmp_path)
    gorme.kapat("lotus", bekle=2)


def kamera_araclari(onay=None, arayuz=None, kap=None, listele=None, engel=None, ac=None):
    kap = kap or SahteKap()
    return {f.__name__: f for f in gorme.araclar(onay, arayuz, ac=ac or kap.ac,
                                                 listele=listele or (lambda: ["Integrated Camera"]),
                                                 engel=engel or (lambda: False))}


def kamera_araci(onay=None, arayuz=None, kap=None, **k):
    a = kamera_araclari(onay, arayuz, kap, **k)
    return a["kamerayla_bak"], a["sormadan_bakma_ayari"]


def ac_(ortam, arayuz=None, kap=None, **k):
    """Ayar açıkken kamerayı açar (klasik mod); açık oturumu döndürür."""
    gorme.ayar_yaz(True)
    durum.kullanici_sozu = "Lotus elimdekine bak"  # kullanıcı (yeniden) istedi
    sonuc = kamera_araci(SahteOnay(), arayuz, kap, **k)[0]("bu ne")
    o = gorme.etkin()
    assert o is not None, sonuc
    return o


def test_ayar_varsayilan_kapali(ortam):
    assert gorme.ayar_acik() is False
    assert not ortam.hud.exists() or "sormadan_bak" not in ortam.hud.read_text(encoding="utf-8")


def test_onay_nesnesi_yoksa_gondermez(ortam):
    bak, _ = kamera_araci(onay=None)
    assert bak("bu ne") == RED_MESAJI and ortam.gonderilen == []


@pytest.mark.parametrize("soz", ["Lotus elimdekine bak", "kameraya bak", "bu ne", "elimdekini oku",
                                 "nasıl görünüyorum", "şunu okur musun", "ne görüyorsun"])
def test_ayar_acik_ve_acik_istekte_sormadan_bakar(ortam, monkeypatch, soz):
    gorme.ayar_yaz(True)
    monkeypatch.setattr(durum, "kullanici_sozu", soz)
    onay = SahteOnay()
    bak, _ = kamera_araci(onay)
    sonuc = bak("ne var")
    assert onay.istekler == [] and gorme.etkin() is not None
    if soz == "kameraya bak":  # yalnız açma isteği: sormadan açar ama cevap yerine soruyu bekler
        assert isinstance(sonuc, gorme.BeklemeCevabi) and ortam.gonderilen == []
    else:
        assert sonuc == "Elinde kırmızı bir kupa var." and len(ortam.gonderilen) == 1


@pytest.mark.parametrize("soz", ["buna ne dersin", "sence nasıl", "merhaba", ""])
def test_ayar_acik_ama_belirsiz_istekte_yine_sorar(ortam, monkeypatch, soz):
    gorme.ayar_yaz(True)
    monkeypatch.setattr(durum, "kullanici_sozu", soz)
    onay = SahteOnay(False)
    bak, _ = kamera_araci(onay)
    assert bak("ne var") == RED_MESAJI and len(onay.istekler) == 1 and ortam.gonderilen == []


@pytest.mark.parametrize("soz,beklenen", [
    ("elimdekine bak", True), ("Lotus kameraya bakar mısın", True), ("bu ne", True), ("şunlar neler", True),
    ("ekranda ne var", True), ("elimdekini oku", True), ("nasıl görünüyorum", True), ("beni görebiliyor musun", True),
    ("buna ne dersin", False), ("hava nasıl", False), ("müziği aç", False), ("", False), (None, False),
    ("kamerayı aç", True), ("kamerayı bir açar mısın", True), ("kamerayı açma", False), ("kamera açık kalsın", False),
])
def test_acik_istek_tanima(soz, beklenen):
    assert gorme.acik_istek_mi(soz) is beklenen


def test_oyun_modunda_ekran_hep_onayla(ortam, monkeypatch):
    gorme.ayar_yaz(True)
    monkeypatch.setattr(durum, "oyun_modu", True)
    monkeypatch.setattr(durum, "kullanici_sozu", "ekranda ne var")
    monkeypatch.setattr(ekran.ImageGrab, "grab", lambda *a, **k: Image.new("RGB", (800, 600)))
    onay = SahteOnay(False)
    assert ekran.araclar(onay)[0]("bu oyunda ne yapmalıyım") == RED_MESAJI and len(onay.istekler) == 1


def test_ekran_ayar_kapaliyken_onay_acikken_sormadan(ortam, monkeypatch):
    monkeypatch.setattr(ekran.ImageGrab, "grab", lambda *a, **k: Image.new("RGB", (1920, 1080)))
    monkeypatch.setattr(durum, "kullanici_sozu", "ekranda ne var")
    onay = SahteOnay(True)
    ekrana = ekran.araclar(onay)[0]
    ekrana("ne var")
    assert len(onay.istekler) == 1 and "ekran görüntüsü" in onay.istekler[0][0]
    gorme.ayar_yaz(True)
    ekrana("ne var")
    assert len(onay.istekler) == 1 and len(ortam.gonderilen) == 2


def test_discord_ekrandayken_kartta_not_ve_reddetmez(ortam, monkeypatch):
    """1.4.0 adım 13: Discord görünürken ekrana_bak reddetmez; onay kartı mesajların da gideceğini söyler."""
    from lotus.yetenekler import discord
    monkeypatch.setattr(ekran.ImageGrab, "grab", lambda *a, **k: Image.new("RGB", (800, 600)))
    monkeypatch.setattr(durum, "kullanici_sozu", "ekranda ne var")
    monkeypatch.setattr(discord, "ekranda_mi", lambda: True)
    onay = SahteOnay(True)
    ekran.araclar(onay)[0]("ne var")
    assert onay.istekler[0][1] == "Soru: ne var\n\n⚠ Ekranda Discord açık; mesajlar da görüntüye girecek."
    assert len(ortam.gonderilen) == 1  # reddetmedi, onaylanınca gönderildi
    monkeypatch.setattr(discord, "ekranda_mi", lambda: False)
    ekran.araclar(onay)[0]("ne var")
    assert onay.istekler[1][1] == "Soru: ne var"


def test_ekran_onay_once_listesinden_cikarilmissa_eskisi_gibi_sormaz(ortam, monkeypatch):
    monkeypatch.setattr(ekran.ImageGrab, "grab", lambda *a, **k: Image.new("RGB", (100, 100)))
    monkeypatch.setattr(config, "ONAY_ONCE", set())
    onay = SahteOnay()
    ekran.araclar(onay)[0]("ne var")
    assert onay.istekler == [] and len(ortam.gonderilen) == 1


def test_kamera_onay_once_listesinden_bagimsiz(ortam, monkeypatch):
    """ONAY_ONCE'den çıkarmak kamera onayını kapatmaz: yalnız ⚙ ayarı + açık istek kapatır."""
    monkeypatch.setattr(config, "ONAY_ONCE", set())
    onay = SahteOnay(False)
    bak, _ = kamera_araci(onay)
    assert bak("bu ne") == RED_MESAJI and len(onay.istekler) == 1


def test_aygit_listesi_ayiklama():
    satirlar = [(32, "dshow", '"Integrated Camera"'), (32, "dshow", " (video"), (32, "dshow", ")"),
                (32, "dshow", "\n"), (32, "dshow", '  Alternative name "@device_pnp_\\\\?\\usb#vid"\n'),
                (32, "dshow", '"OBS Virtual Camera"'), (32, "dshow", " (none)"), (32, "dshow", "\n"),
                (32, "dshow", '"Mikrofon (USB)"'), (32, "dshow", " (audio"), (32, "dshow", ")\n"),
                (32, "baska", '"Sahte" (video)\n')]
    assert gorme.aygitlari_ayikla(satirlar) == ["Integrated Camera"]


def test_gizlilik_engeli_kayit_defterinden(monkeypatch):
    class Anahtar:
        def __init__(self, deger):
            self.deger = deger

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def sahte_winreg(degerler):
        def open_key(kok, alt):
            if (kok, alt.endswith("NonPackaged")) not in degerler:
                raise OSError
            return Anahtar(degerler[(kok, alt.endswith("NonPackaged"))])
        return types.SimpleNamespace(HKEY_LOCAL_MACHINE=1, HKEY_CURRENT_USER=2, OpenKey=open_key,
                                     QueryValueEx=lambda k, ad: (k.deger, 1))
    import sys
    monkeypatch.setitem(sys.modules, "winreg", sahte_winreg({(2, False): "Allow", (2, True): "Deny"}))
    assert gorme.gizlilik_engeli() is True
    monkeypatch.setitem(sys.modules, "winreg", sahte_winreg({(1, False): "Allow", (2, False): "Allow"}))
    assert gorme.gizlilik_engeli() is False
    monkeypatch.setitem(sys.modules, "winreg", sahte_winreg({}))
    assert gorme.gizlilik_engeli() is False


def test_gemini_talimatinda_kisi_tanima_yasagi(monkeypatch):
    giden = []

    class Modeller:
        def generate_content(self, model, contents):
            giden.append(contents)
            return types.SimpleNamespace(text="Bir kupa.")
    istemci = types.SimpleNamespace(models=Modeller())
    assert gorme.gemini_sor(istemci, b"\xff\xd8", "nasıl görünüyorum", "kamera görüntüsü") == "Bir kupa."
    metin = giden[0][1]
    assert "Kişileri tanımaya çalışma" in metin and "yaş, ırk" in metin and "sağlık" in metin
    assert "Bu kamera görüntüsüne bakarak" in metin


def test_hud_gostergesi_ekranda_da(ortam, monkeypatch):
    monkeypatch.setattr(ekran.ImageGrab, "grab", lambda *a, **k: Image.new("RGB", (100, 100)))
    arayuz = SahteArayuz()
    ekran.araclar(SahteOnay(True), arayuz)[0]("ne var")
    assert arayuz.gosterge == [(True, "ekran"), (False, "ekran")] * 2


def test_hud_arayuz_js_cagrisi():
    from lotus.arayuz import HudArayuz
    a = HudArayuz.__new__(HudArayuz)
    giden = []
    a._js = giden.append
    a.bakiyor(True, "kamera")
    a.bakiyor(False, "<img>")
    assert giden == ['lotus.bakiyor(true, "kamera")', 'lotus.bakiyor(false, "ekran")']


def test_hud_html_gosterge_ve_gorme_ayari():
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    for parca in ['id="bakiyor"', 'id="bakiyorMetin"', "Kameraya bakıyorum", "Ekrana bakıyorum",
                  'id="kSormadan"', "Açıkça istediğimde sormadan bak (kamera ve ekran)", "diske kaydedilmez",
                  "kendiliğinden bakmaz", 'id="kKamera"', "api().gorme_ayari(", "api().kamera_sec(",
                  "api().kamera_listesi()"]:
        assert parca in html, parca
    assert re.search(r'<input type="checkbox" id="kSormadan">', html)  # HTML'de varsayılan işaretsiz
    js = html[html.index("async function kameraDoldur"):html.index("// ---- ⚙ ekran kartı")]
    assert "innerHTML" not in js and "textContent" in js
    # kompakt görünümde gizlenen öğeler arasında değil
    gizli = re.search(r"body\.kompakt #gostergeler[^{]*\{", html).group(0)
    assert "#bakiyor" not in gizli and "#stage" not in gizli


def test_sesle_ayar_acilamaz_kapatilabilir(ortam):
    _, ayar = kamera_araci()
    cevap = ayar(True)
    assert gorme.ayar_acik() is False and "Ayarlar › Görme" in cevap and "sesle açamıyorum" in cevap
    gorme.ayar_yaz(True)
    ayar(True)
    assert gorme.ayar_acik() is True
    assert "Kapattım" in ayar(False) and gorme.ayar_acik() is False


def test_hicbir_arac_ayari_acmaz():
    """Ayarı True yapan tek yer HUD'daki onay kutusu (Api.gorme_ayari)."""
    for dosya in (KOK / "lotus").rglob("*.py"):
        metin = dosya.read_text(encoding="utf-8")
        for satir in (s.strip() for s in metin.splitlines() if re.search(r"\bayar_yaz\(", s)):
            if dosya.name == "arayuz.py":
                assert satir == "gorme.ayar_yaz(bool(acik))", satir  # Api.gorme_ayari (HUD onay kutusu)
            elif dosya.name == "gorme.py":
                assert satir in ("def ayar_yaz(acik: bool) -> bool:",
                                 'if not ayar_yaz(False) or ayar_acik():  # yazılamadıysa ayar açık kalır: "kapattım" denmez'), satir
            else:
                pytest.fail(f"{dosya.name}: {satir}")


def test_api_ayar_ve_kamera_secimi(ortam, monkeypatch):
    from lotus import arayuz
    api = arayuz.Api()
    monkeypatch.setattr("lotus.kurulum.bilgi", lambda: {})
    assert api.ayar_bilgisi()["sormadan_bak"] is False
    assert api.gorme_ayari(True) == {"ok": True, "acik": True}
    assert json.loads(ortam.hud.read_text(encoding="utf-8"))["sormadan_bak"] is True
    assert api.ayar_bilgisi()["sormadan_bak"] is True
    monkeypatch.setattr(gorme, "kameralari_listele", lambda: ["Integrated Camera", "Iriun Webcam"])
    api.kamera_sec("Iriun Webcam")
    assert api.kamera_listesi() == {"kameralar": ["Integrated Camera", "Iriun Webcam"], "secili": "Iriun Webcam"}

    def patla():
        raise OSError("av yok")
    monkeypatch.setattr(gorme, "kameralari_listele", patla)
    assert api.kamera_listesi()["kameralar"] == []


def test_groq_yedekte_durust_mesaj():
    from test_yedek import _beyin, mesaj
    from lotus.yedek import GEMINI_GEREKEN
    calisti = []

    def kamerayla_bak(soru: str) -> str:
        """Kameraya bakar."""
        calisti.append(soru)
        return "kupa"
    b, post = _beyin([kamerayla_bak], mesaj(cagrilar=[("kamerayla_bak", '{"soru": "bu ne"}')]),
                     mesaj("Bakamıyorum."))
    b.sor("elimdekine bak")
    assert calisti == []
    assert post.istekler[1]["messages"][-1]["content"] == GEMINI_GEREKEN["kamerayla_bak"]
    assert "kameraya bakamıyorum" in GEMINI_GEREKEN["kamerayla_bak"]


@pytest.mark.parametrize("soz,niyet", [
    ("elimdekine bak", "gorme"), ("kameraya bak", "gorme"), ("ekranda ne var", "gorme"), ("bu ne", "gorme"),
    ("nasıl görünüyorum", "gorme"), ("sormadan bakmayı aç", "gorme_ayari"),
])
def test_deneme_modunda_durust_mesaj(soz, niyet):
    from lotus import deneme_modu
    a = deneme_modu.Anlayici({})
    assert a.anla(soz).ad == niyet
    cevap = a.cevapla(soz)
    if niyet == "gorme":
        assert cevap == deneme_modu.GORME_DENEME and "Gemini anahtarı" in cevap
    else:
        assert cevap == deneme_modu.GORME_AYARI and "Ayarlar › Görme" in cevap


def test_deneme_modunda_bu_ne_kadar_gorme_degil():
    from lotus import deneme_modu
    n = deneme_modu.Anlayici({}).anla("bu ne kadar sürer")
    assert n is None or n.ad != "gorme"


def test_main_araclari_ve_istek_bayragi():
    import main
    kaynak = (KOK / "main.py").read_text(encoding="utf-8")
    assert "gorme.araclar(onay, arayuz)" in kaynak and "ekran.araclar(onay, arayuz)" in kaynak
    isle = kaynak[kaynak.index("def isle(komut)"):kaynak.index("def kapat()")]
    assert isle.index("durum.kullanici_sozu = None") < isle.index("yon.calistir(metin)")
    assert "durum.kullanici_sozu = komut" in isle
    canli = (KOK / "lotus" / "canli.py").read_text(encoding="utf-8")
    yazili = canli[canli.index("async def _yazili"):canli.index("async def _bekci")]
    assert "durum.kullanici_sozu = None" in yazili and "durum.kullanici_sozu = x" in yazili
    assert "durum.kullanici_sozu = \"\".join(self._sen)" in canli
    assert main is not None


def test_tum_araclarda_kamera_var_ve_kendi_onayi(ortam):
    import main
    from lotus.arayuz import Arayuz
    from lotus.hafiza import Hafiza
    from lotus.yetenekler.sistem import Sistem
    arayuz = Arayuz()
    araclar, _ = main.tum_araclar(arayuz, Hafiza(), SahteOnay(), lambda m: None, Sistem(arayuz))
    adlar = {f.__name__: f for f in araclar}
    assert "kamerayla_bak" in adlar and "sormadan_bakma_ayari" in adlar and "ekrana_bak" in adlar
    assert getattr(adlar["kamerayla_bak"], "kendi_onayi", False)


def test_sistem_talimatinda_gorme_kurallari():
    from lotus.beyin import SISTEM
    for parca in ["YALNIZ kullanıcı o anki cümlesinde açıkça görmeni istediğinde", "buna ne dersin",
                  "oyun modunda ve deprem bildiriminde kameraya bakma", "kişileri tanımaya çalışma",
                  "sesle açamazsın"]:
        assert parca in SISTEM, parca


def test_kamera_icin_yeni_kutuphane_yok():
    """Kamera PyAV (faster-whisper ile gelen) DirectShow girişini kullanır: opencv yok, kamera winrt kullanmaz.
    (1.4.0 adım 12: requirements'taki winrt paketleri yalnız Spotify'ın medya denetimi içindir, bu dördüyle sınırlı.)"""
    gerek = (KOK / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "opencv" not in gerek
    assert {s.strip() for s in gerek.splitlines() if "winrt" in s} == {
        "winrt-runtime", "winrt-windows.media.control", "winrt-windows.foundation",
        "winrt-windows.foundation.collections"}
    kaynak = (KOK / "lotus" / "yetenekler" / "gorme.py").read_text(encoding="utf-8")
    assert 'format="dshow"' in kaynak and "import cv2" not in kaynak and "winrt" not in kaynak


_SAHTE_API = """
<pre id="sinamaSonuc"></pre>
<script>
(() => {
  const AYAR = %s;
  const temel = {
    ayar_bilgisi: async () => ({anahtar_var: true, gemini: {var: true}, groq: {var: false}, sehir: '',
                                guncelleme_kontrol: true, sormadan_bak: AYAR}),
    kamera_listesi: async () => ({kameralar: ['Integrated Camera', '<b>Iriun</b> Webcam'], secili: '<b>Iriun</b> Webcam'}),
    gpu_durumu: async () => ({kod: 'yok', mesaj: 'NVIDIA ekran kartı bulunamadı.', indir: false, iptal: false, kaldir: false}),
  };
  window.pywebview = {api: new Proxy(temel, {get: (t, ad) => ad in t ? t[ad] : (async () => ({}))})};
  const g = id => document.getElementById(id);
  const sonuc = {};
  setTimeout(() => {
    sonuc.once = g('bakiyor').classList.contains('acik');
    lotus.bakiyor(true, 'kamera');
    sonuc.kamera = [getComputedStyle(g('bakiyor')).display, g('bakiyorMetin').textContent];
    lotus.bakiyor(true, 'ekran');
    sonuc.ekran = g('bakiyorMetin').textContent;
    lotus.kompakt(true);
    sonuc.kompakt = getComputedStyle(g('bakiyor')).display;
    lotus.kompakt(false);
    lotus.bakiyor(false, 'ekran');
    sonuc.sonra = getComputedStyle(g('bakiyor')).display;
    g('btnAyar').click();  // gerçek yol: ⚙ → ayar_bilgisi → kurulumAc('ayar', …)
  }, 100);
  setTimeout(() => {
    sonuc.gormeKutu = g('kGormeKutu').style.display !== 'none';
    sonuc.sormadan = g('kSormadan').checked;
    sonuc.secenekler = Array.from(g('kKamera').options).map(o => o.textContent);
    sonuc.secili = g('kKamera').value;
    sonuc.htmlYok = g('kKamera').querySelectorAll('b').length === 0;
    g('sinamaSonuc').textContent = JSON.stringify(sonuc);
  }, 1500);
})();
</script>
"""


@pytest.mark.parametrize("ayar", [False, True])
def test_hud_edge_gosterge_ve_gorme_ayari(tmp_path, ayar):
    import html as _h
    import subprocess

    from test_gpu_indir import _edge
    edge = _edge()
    if not edge:
        pytest.skip("Microsoft Edge yok")
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    ui = tmp_path / "ui"
    ui.mkdir()
    i = html.rindex("</body>")
    (ui / "index.html").write_text(html[:i] + _SAHTE_API % json.dumps(ayar) + html[i:], encoding="utf-8")
    r = subprocess.run([edge, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                        "--disable-extensions", "--disable-sync", f"--user-data-dir={tmp_path / 'profil'}",
                        "--virtual-time-budget=4000", "--dump-dom", (ui / "index.html").as_uri()],
                       capture_output=True, timeout=90, encoding="utf-8", errors="replace")
    m = re.search(r'<pre id="sinamaSonuc">(.*?)</pre>', r.stdout, re.S)
    assert m and m.group(1), r.stdout[-500:] + r.stderr[-500:]
    s = json.loads(_h.unescape(m.group(1)))
    assert s["once"] is False
    assert s["kamera"][0] != "none" and s["kamera"][1] == "Kameraya bakıyorum" and s["ekran"] == "Ekrana bakıyorum"
    assert s["kompakt"] != "none" and s["sonra"] == "none"  # kompakt görünümde de görünür
    assert s["gormeKutu"] and s["sormadan"] is ayar
    assert s["secenekler"] == ["Varsayılan (Integrated Camera)", "Integrated Camera", "<b>Iriun</b> Webcam"]
    assert s["secili"] == "<b>Iriun</b> Webcam" and s["htmlYok"]


def _renk(veri_url_ya_da_bayt):
    """data URL ya da JPEG baytlarındaki görüntünün ortadaki rengi (JPEG kaybı için yuvarlanmış)."""
    import base64 as b64
    veri = veri_url_ya_da_bayt
    if isinstance(veri, str):
        assert veri.startswith("data:image/jpeg;base64,")
        veri = b64.b64decode(veri.split(",", 1)[1])
    g = Image.open(io.BytesIO(veri)).convert("RGB")
    return tuple(round(c / 25) * 25 for c in g.getpixel((g.width // 2, g.height // 2)))


def test_ekran_sormadan_kutu_aciktir_cevapta_kapanir(ortam, monkeypatch):
    monkeypatch.setattr(ekran.ImageGrab, "grab", lambda *a, **k: Image.new("RGB", (1920, 1080), (30, 200, 30)))
    monkeypatch.setattr(durum, "kullanici_sozu", "ekranda ne var")
    gorme.ayar_yaz(True)
    arayuz = SahteArayuz()
    ekran.araclar(SahteOnay(), arayuz)[0]("ne var")
    assert arayuz.turler() == ["donmus", "kapat"]  # geri sayım yok
    k = arayuz.kutu[0]
    assert k["metin"] == "Ekrana bakıyorum…" and k["kaynak"] == "ekran" and _renk(k["resim"])[1] == 200


def test_ekran_onayliyken_kutu_yok_yalniz_onay_karti(ortam, monkeypatch):
    monkeypatch.setattr(ekran.ImageGrab, "grab", lambda *a, **k: Image.new("RGB", (100, 100)))
    arayuz, onay = SahteArayuz(), SahteOnay(False)
    ekran.araclar(onay, arayuz)[0]("ne var")
    assert "donmus" not in arayuz.turler() and len(onay.istekler) == 1


def test_ekran_hatasinda_kutu_kapanir(ortam, monkeypatch):
    monkeypatch.setattr(ekran.ImageGrab, "grab", lambda *a, **k: Image.new("RGB", (100, 100)))
    monkeypatch.setattr(durum, "kullanici_sozu", "ekranda ne var")

    def patla(*a, **k):
        raise ConnectionError("ağ yok")
    monkeypatch.setattr(gorme, "gemini_sor", patla)
    gorme.ayar_yaz(True)
    arayuz = SahteArayuz()
    assert isinstance(ekran.araclar(SahteOnay(), arayuz)[0]("ne var"), Hata)
    assert arayuz.turler()[-1] == "kapat"


def test_veri_url_anahtara_benzeyen_baytlarda_yeniden_kodlar(monkeypatch):
    """HUD'a giden metin anahtar maskelemesinden geçer: base64'te tesadüfen 'AIza…' çıkarsa görüntü bozulmasın."""
    from lotus import anahtarlar
    kaliteler = []

    def sahte_jpeg(g, boyut, kalite):
        kaliteler.append(kalite)
        # base64'ü "AIza" + 40 harf olan bayt dizisi (ilk deneme), sonra temiz
        return __import__("base64").b64decode("AIza" + "A" * 40) if len(kaliteler) == 1 else b"\xff\xd8temiz"
    monkeypatch.setattr(gorme, "jpeg", sahte_jpeg)
    url = gorme.veri_url(Image.new("RGB", (4, 4)))
    assert kaliteler == [70, 69] and anahtarlar.maskele(url) == url


@pytest.mark.parametrize("adlar,beklenen", [
    (["OBS Virtual Camera", "Integrated Camera", "Iriun Webcam"], ["Integrated Camera", "OBS Virtual Camera",
                                                                    "Iriun Webcam"]),
    (["DroidCam Source 3", "ManyCam Virtual Webcam", "Logitech C920", "Snap Camera", "NVIDIA Broadcast",
      "SnapCamera", "HD Webcam"], ["Logitech C920", "HD Webcam", "DroidCam Source 3", "ManyCam Virtual Webcam",
                                   "Snap Camera", "NVIDIA Broadcast", "SnapCamera"]),
    (["Iriun Webcam", "OBS Virtual Camera"], ["Iriun Webcam", "OBS Virtual Camera"]),  # yalnız sanal: sıra korunur
    (["Integrated Camera"], ["Integrated Camera"]), ([], []),
])
def test_sanal_kameralar_sona(adlar, beklenen):
    assert gorme.kamera_sirala(adlar) == beklenen


def test_kamera_listesi_ayarlarda_da_fiziksel_once(monkeypatch):
    import av
    import av.logging as avlog

    class Yakala:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return [(32, "dshow", '"OBS Virtual Camera" (video)\n'), (32, "dshow", '"Integrated Camera" (video)\n')]

        def __exit__(self, *a):
            return False

    def ac(*a, **k):
        raise av.ExitError(1, "dummy") if hasattr(av, "ExitError") else OSError("çıkış")
    monkeypatch.setattr(avlog, "Capture", Yakala)
    monkeypatch.setattr(av, "open", ac)
    assert gorme.kameralari_listele() == ["Integrated Camera", "OBS Virtual Camera"]


def _gurultulu(ort, sapma, boyut=(640, 480)):
    import random
    r = random.Random(7)
    g = Image.new("L", boyut)
    g.putdata([max(0, min(255, int(r.gauss(ort, sapma)))) for _ in range(boyut[0] * boyut[1])])
    return g.convert("RGB")


@pytest.mark.parametrize("ad,goruntu,bos", [
    ("tam siyah", lambda: Image.new("RGB", (640, 480)), True),
    ("kapak kapalı: siyah + sensör gürültüsü", lambda: _gurultulu(6, 3), True),
    ("sanal kamera: düz gri", lambda: Image.new("RGB", (640, 480), (128, 128, 128)), True),
    ("sanal kamera: düz mavi + hafif gürültü", lambda: _gurultulu(90, 1.2), True),
    ("OBS logolu siyah ekran", lambda: desenli((640, 480), (0, 0, 0)), False),
    ("karanlık oda ama görüntü var", lambda: _gurultulu(45, 18), False),
    ("normal kare", lambda: desenli((640, 480), (200, 30, 30)), False),
])
def test_bos_kare_tanima(ad, goruntu, bos):
    assert gorme.bos_kare_mi(goruntu()) is bos, ad


# ---------------------------------------------------------------- açma: yalnız istekle, bir kez onay

def test_onay_kamera_acilmadan_once_bir_kez(ortam):
    """Onay sorulurken kamera kapalıdır ve hiçbir kare gitmemiştir; onaydan sonraki sorularda yeniden sorulmaz."""
    kap, arayuz, anlik = SahteKap(), SahteArayuz(), []
    onay = SahteOnay(True, sorulunca=lambda: anlik.append((list(kap.acilanlar), list(ortam.gonderilen),
                                                           gorme.etkin(), arayuz.turler())))
    bak, _ = kamera_araci(onay, arayuz, kap)
    assert bak("bu ne") == "Elinde kırmızı bir kupa var."
    assert anlik == [([], [], None, [])]
    assert "Kamera açıkken görüntü Google'a gönderilecek" in onay.istekler[0][0]
    assert "mikrofon" in onay.istekler[0][1]  # takip soruları için sesin de gittiği onayda yazar
    assert gorme.etkin() is not None and len(ortam.gonderilen) == 1
    bak("peki rengi ne")
    assert len(onay.istekler) == 1 and len(kap.acilanlar) == 1 and len(ortam.gonderilen) == 2


def test_onaylanmazsa_kamera_acilmaz(ortam):
    kap, arayuz = SahteKap(), SahteArayuz()
    assert kamera_araci(SahteOnay(False), arayuz, kap)[0]("bu ne") == RED_MESAJI
    assert kap.acilanlar == [] and ortam.gonderilen == [] and arayuz.kutu == [] and arayuz.gosterge == []
    assert gorme.etkin() is None


def test_kapanip_yeniden_acilirsa_yeniden_sorulur(ortam):
    onay, kap = SahteOnay(True), SahteKap()
    a = kamera_araclari(onay, None, kap)
    a["kamerayla_bak"]("bu ne")
    assert a["kamerayi_kapat"]() == "Kamerayı kapattım." and a["kamerayi_kapat"]() == "Kamera zaten kapalı."
    a["kamerayla_bak"]("bu ne")
    assert len(onay.istekler) == 2 and len(kap.acilanlar) == 2


def test_kendiliginden_asla_bakmaz(ortam, monkeypatch):
    """Takılma, deprem bildirimi, hatırlatma turları: kullanici_sozu None → kamera açılmaz, ekran alınmaz."""
    gorme.ayar_yaz(True)
    monkeypatch.setattr(durum, "kullanici_sozu", None)
    onay, kap, alindi = SahteOnay(), SahteKap(), []
    assert kamera_araci(onay, kap=kap)[0]("ne var") == gorme.KENDILIGINDEN
    monkeypatch.setattr(ekran.ImageGrab, "grab", lambda *a, **k: alindi.append(1))
    assert ekran.araclar(onay)[0]("ne var") == gorme.KENDILIGINDEN
    assert kap.acilanlar == [] and alindi == [] and onay.istekler == [] and ortam.gonderilen == []


def test_kamera_acikken_lotusun_kendi_turunda_kare_gitmez(ortam, monkeypatch):
    ac_(ortam)
    assert gorme.soru_karesi() is not None
    monkeypatch.setattr(durum, "kullanici_sozu", None)
    assert gorme.soru_karesi() is None


def test_oyun_modunda_kamera_kullanilmaz(ortam, monkeypatch):
    gorme.ayar_yaz(True)
    monkeypatch.setattr(durum, "oyun_modu", True)
    kap = SahteKap()
    sonuc = kamera_araci(SahteOnay(), kap=kap)[0]("bu ne")
    assert isinstance(sonuc, Hata) and "Oyun modunda" in sonuc and kap.acilanlar == [] and ortam.gonderilen == []


def test_onay_beklerken_oyuna_gecilirse_acilmaz(ortam):
    kap = SahteKap()

    def oyun():
        durum.oyun_modu = True
    assert kamera_araci(SahteOnay(True, sorulunca=oyun), kap=kap)[0]("bu ne") == gorme.IPTAL_MESAJI
    assert kap.acilanlar == [] and ortam.gonderilen == []


def test_onay_beklerken_sohbet_biterse_acilmaz(ortam):
    durum.live_oturumu = object()
    kap = SahteKap()

    def bitti():
        durum.live_oturumu = None
    assert kamera_araci(SahteOnay(True, sorulunca=bitti), kap=kap)[0]("bu ne") == gorme.IPTAL_MESAJI
    assert kap.acilanlar == [] and gorme.etkin() is None


def test_anahtarsiz_durust_mesaj(ortam, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    kap = SahteKap()
    sonuc = kamera_araci(SahteOnay(), kap=kap)[0]("bu ne")
    assert isinstance(sonuc, Hata) and "Gemini anahtarı" in sonuc and kap.acilanlar == []


# ---------------------------------------------------------------- akıcılık: ayrı iş parçacığı, yalnız son kare

def test_yavas_hud_kamerayi_bekletmez_ve_son_kareyi_alir(ortam):
    """HUD kare başına 150 ms harcasa da kamera kendi hızında okunur; HUD'un aldığı kare hep en yenisidir."""
    kap = SahteKap()
    o = ac_(ortam, SahteArayuz(), kap)
    son, farklar, bas = 0, [], kap.okunan
    for _ in range(5):
        r = gorme.hud_karesi(son)
        farklar.append(kap.okunan - r["no"])
        assert r["no"] > son and r["resim"].startswith("data:image/jpeg;base64,")
        son = r["no"]
        time.sleep(0.15)  # yavaş HUD
    gecen = kap.okunan - bas
    assert gecen > 50           # 0,75 sn'de kamera okumaya devam etti (HUD'a bağlı olsaydı 5 kare olurdu)
    assert max(farklar) <= 5    # eski kare birikmedi (her istekten önce ~25 yeni kare gelmişti)
    assert kap.cevrilen < gecen / 2  # gösterilmeyen kareler hiç çevrilmedi
    assert o.acik


def test_yalniz_son_kare_tutulur(ortam):
    kap = SahteKap()
    ac_(ortam, None, kap)
    assert bekle(lambda: kap.okunan > 60)
    gc.collect()
    assert len(kap.canli_kareler) <= 3  # tutulan son kare + okuyucunun elindeki


def test_hud_ayni_kareyi_iki_kez_almaz_yenisini_bekler(ortam, monkeypatch):
    monkeypatch.setattr(gorme, "HUD_BEKLEME", 0.1)
    kap = SahteKap(sinir=None, fps=200)
    o = ac_(ortam, None, kap)
    r = o.hud_karesi(10 ** 9)  # henüz gelmemiş kare: süre dolunca resimsiz döner
    assert r["resim"] is None and r["no"] == 10 ** 9
    assert gorme.hud_karesi("bozuk")["no"] > 0
    o.kapat("dugme")
    assert gorme.hud_karesi(0) == {"kapali": True}


def test_hud_durum_yazisi_gercegi_gosterir(ortam):
    o = ac_(ortam)
    assert o.durum_kodu() == "klasik"
    o.canli, o.son_gonderim = True, None
    assert o.durum_kodu() == "bekliyor"  # henüz kare gitmedi: "Gemini görüyor" yazmaz
    o.gonderildi()
    assert o.durum_kodu() == "canli"
    o.son_gonderim -= 6
    assert o.durum_kodu() == "bekliyor"  # gönderim durdu
    o.hazir = False
    assert o.durum_kodu() == "aciliyor"


def test_secili_ve_varsayilan_kamera(ortam):
    kap = SahteKap()
    hepsi = lambda: ["OBS Virtual Camera", "Iriun Webcam", "Integrated Camera"]  # noqa: E731
    ac_(ortam, None, kap, listele=hepsi).kapat("dugme")
    gorme.kamera_sec("Iriun Webcam")
    ac_(ortam, None, kap, listele=hepsi).kapat("dugme")
    gorme.kamera_sec("Çıkarılmış Kamera")
    ac_(ortam, None, kap, listele=hepsi)
    assert kap.acilanlar == ["Integrated Camera", "Iriun Webcam", "Integrated Camera"]


def test_kamera_acikken_ayarlardaki_liste_beklemez(ortam):
    """Kamera açıkken ⚙'deki kamera listesi kilitte beklemez (okuma boyunca kilit tutulmaz)."""
    ac_(ortam)
    assert gorme._av_kilit.acquire(timeout=0.5)
    gorme._av_kilit.release()


# ---------------------------------------------------------------- kapanma yolları: kamera ve gönderim durur

def _deprem_karti():
    from lotus import kartlar
    kartlar.goster("deprem", buyukluk=5.1, yer="Deneme")


def _lotus_kapan():
    from lotus import arayuz
    api = arayuz.Api()
    api._pencere = types.SimpleNamespace(destroy=lambda: None)
    api.kapat()


def _dugme():
    from lotus import arayuz
    assert arayuz.Api().kamera_kapat() is True


def _oyun():
    durum.oyun_modu = True


@pytest.mark.parametrize("neden,yap", [
    ("kullanici", lambda: kamera_araclari()["kamerayi_kapat"]()), ("dugme", _dugme), ("oyun", _oyun),
    ("deprem", _deprem_karti), ("lotus", _lotus_kapan),
    ("kilit", lambda: setattr(gorme, "kilitli_mi", lambda: True)),
    ("uyku", lambda: setattr(gorme.etkin()._uyku, "_fark", gorme.etkin()._uyku._fark - 60)),
])
def test_kapanma_yollari(ortam, caplog, neden, yap):
    kap, arayuz = SahteKap(), SahteArayuz()
    o = ac_(ortam, arayuz, kap)
    assert arayuz.turler() == ["ac"] and arayuz.gosterge == [(True, "kamera")]
    with caplog.at_level(logging.INFO, logger="lotus.gorme"):
        yap()
        assert bekle(lambda: not o.acik, 1.0), "kamera kapanmadı"
        # gönderim ve görüntü o anda durur
        assert o.gemini_karesi() is None and gorme.soru_karesi() is None and gorme.hud_karesi(0) == {"kapali": True}
        assert bekle(lambda: kap.kapandi, 1.0), "aygıt bırakılmadı (ışık yanık kalırdı)"
    assert o.neden == neden and gorme.etkin() is None
    okunan = kap.okunan
    time.sleep(0.05)
    assert kap.okunan == okunan  # okuma da durdu
    assert bekle(lambda: arayuz.turler() == ["ac", "kapat"] and arayuz.gosterge[-1] == (False, "kamera"))
    assert bekle(lambda: len(arayuz.bilgiler) == 1) and arayuz.bilgiler == [gorme.NEDENLER[neden]]
    assert [r.getMessage() for r in caplog.records if r.name == "lotus.gorme"] == [
        "kamera: açıldı", f"kamera: kapandı ({neden})"]


def test_duraklama_siniri(monkeypatch):
    assert gorme.SESSIZLIK_SINIRI == 30 and gorme.GONDERIM_ARALIGI >= 1.0 and not hasattr(gorme, "AZAMI_SURE")
    monkeypatch.setattr(durum, "oyun_modu", False)
    monkeypatch.setattr(gorme, "kilitli_mi", lambda: False)
    saat = types.SimpleNamespace(t=0.0)
    o = gorme.KameraOturumu("k", saat=lambda: saat.t)
    o.hazir = True
    assert o.denetle(29.9) is None and o.gonderilebilir
    saat.t = 25.0
    o.etkinlik()  # konuşma: sayaç sıfırlanır
    assert o.denetle(54.9) is None and o.gonderilebilir
    assert o.denetle(55.0) is None and o.duraklatildi and not o.gonderilebilir and o.acik  # kapanmaz
    o.etkinlik()  # Lotus konuştu (hatırlatma): duraklama kalkmaz
    assert o.denetle(56.0) is None and o.duraklatildi
    o.surdur()  # kullanıcı konuştu
    assert o.gonderilebilir


def test_lotus_konusurken_sessizlik_sayilmaz(monkeypatch):
    o = gorme.KameraOturumu("k", saat=lambda: 0.0)
    o.hazir = True
    monkeypatch.setattr(durum, "oyun_modu", False)
    monkeypatch.setattr(gorme, "kilitli_mi", lambda: False)
    monkeypatch.setattr(gorme, "konusuyor_mu", lambda: True)
    assert o.denetle(40.0) is None and not o.duraklatildi
    monkeypatch.setattr(gorme, "konusuyor_mu", lambda: False)
    o.denetle(69.0)
    assert not o.duraklatildi
    o.denetle(70.0)
    assert o.duraklatildi


def test_kamera_kopunca_kapanir(ortam):
    kap, arayuz = SahteKap(sinir=80), SahteArayuz()
    o = ac_(ortam, arayuz, kap)
    assert bekle(lambda: not o.acik) and o.neden == "hata" and bekle(lambda: kap.kapandi) and arayuz.turler()[-1] == "kapat"


def test_acikken_kapak_kapanirsa_gonderim_durur_acilinca_surer(ortam, monkeypatch):
    monkeypatch.setattr(gorme, "BOS_SINIRI", 0.5)
    siyah = threading.Event()
    kap = SahteKap(lambda no: Image.new("RGB", (64, 48), (3, 3, 3)) if siyah.is_set() else desenli((64, 48), (9, 99, 9)))
    o = ac_(ortam, None, kap)
    assert o.gemini_karesi() is not None
    siyah.set()
    time.sleep(0.05)
    assert o.gemini_karesi() is None  # boş kare hiç gönderilmez
    assert bekle(lambda: o.goruntu_yok, 4) and not o.gonderilebilir and o.durum_kodu() == "goruntu_yok"
    assert o.acik and not kap.kapandi
    siyah.clear()
    assert bekle(lambda: o.gonderilebilir, 2) and o.durum_kodu() == "klasik"


def test_acilirken_kapatma_dugmesi(ortam):
    """✕ kamera daha açılırken: araç iptal mesajı verir, aygıt açılır açılmaz bırakılır, kare gitmez."""
    kap, arayuz = SahteKap(acilis=0.3), SahteArayuz()
    gorme.ayar_yaz(True)
    threading.Timer(0.1, _dugme).start()
    sonuc = kamera_araci(SahteOnay(), arayuz, kap)[0]("bu ne")
    assert sonuc == gorme.IPTAL_MESAJI and "vazgeçti" in sonuc and ortam.gonderilen == []
    assert bekle(lambda: kap.kapandi) and kap.okunan <= 1 and arayuz.turler() == ["ac", "kapat"]


def test_kapanir_kapanmaz_yeniden_acma_aygiti_bekler(ortam):
    """Aygıt bırakılmadan ikinci kez açılmaya çalışılmaz ("başka uygulama kullanıyor" yanılgısı olmasın)."""
    class YavasKapanan(SahteKap):
        def ac(self, ad):
            assert not self.acilanlar or self.kapandi, "aygıt hâlâ açıkken yeniden açıldı"
            return super().ac(ad)

        def close(self):
            time.sleep(0.25)
            super().close()
    kap = YavasKapanan()
    ac_(ortam, None, kap).kapat("dugme")
    ac_(ortam, None, kap)
    assert len(kap.acilanlar) == 2


@pytest.mark.parametrize("soz,beklenen", [
    ("kamerayı kapat", True), ("Lotus, kamerayı kapatır mısın", True), ("kamerayı artık kapatabilirsin", True),
    ("kapat şu kamerayı", True), ("kamerayı kapa", True), ("KAMERAYI KAPAT", True),
    ("kamerayı kapatma", False), ("sakın kamerayı kapatmayalım", False), ("kameraya bak", False),
    ("müziği kapat", False), ("pencereyi kapat", False), ("", False), (None, False),
])
def test_kapat_istegi_tanima(soz, beklenen):
    assert gorme.kapat_istegi_mi(soz) is beklenen


# ---------------------------------------------------------------- kamera hataları: dürüst, kısa, çökmez

@pytest.mark.parametrize("kod,beklenen", [
    ("izin", "Ayarlar › Gizlilik ve güvenlik › Kamera"), ("yok", "kamera bulamadım"), ("mesgul", "Başka bir uygulama"),
    ("okuma", "başka bir uygulama"),
])
def test_kamera_hatalari(ortam, caplog, kod, beklenen):
    def acamaz(ad):
        raise OSError("Could not run graph")

    class Bozuk(SahteKap):
        def decode(self, akis):
            raise OSError("Device busy")
            yield  # noqa
    arayuz, kap = SahteArayuz(), Bozuk()
    gorme.ayar_yaz(True)
    with caplog.at_level(logging.INFO, logger="lotus.gorme"):
        sonuc = kamera_araci(SahteOnay(), arayuz, kap, ac=acamaz if kod == "mesgul" else None,
                             listele=lambda: [] if kod == "yok" else ["Integrated Camera"],
                             engel=lambda: kod == "izin")[0]("bu ne")
    assert isinstance(sonuc, Hata) and beklenen in sonuc and ortam.gonderilen == [] and gorme.etkin() is None
    assert arayuz.turler() in ([], ["ac", "kapat"]) and (not arayuz.gosterge or arayuz.gosterge[-1] == (False, "kamera"))
    if kod == "okuma":
        assert kap.kapandi
    kayit = [r.getMessage() for r in caplog.records if r.name == "lotus.gorme"]
    assert kayit == [f"kamera: başarısız ({'mesgul' if kod == 'okuma' else kod})"]


def test_kare_gelmezse_vazgecer(ortam, monkeypatch):
    monkeypatch.setattr(gorme, "ACILIS_SINIRI", 0.3)
    gorme.ayar_yaz(True)
    kap = SahteKap(fps=2)  # ısınma kareleri süresinde tamamlanamaz
    sonuc = kamera_araci(SahteOnay(), None, kap)[0]("bu ne")
    assert isinstance(sonuc, Hata) and "zamanında" in sonuc and gorme.etkin() is None
    assert bekle(lambda: kap.kapandi)


def test_beklenmeyen_hata_cokertmez(ortam, monkeypatch):
    def patla(*a, **k):
        raise RuntimeError("beklenmeyen")
    monkeypatch.setattr(gorme, "kamera_ac", patla)
    gorme.ayar_yaz(True)
    assert isinstance(kamera_araci(SahteOnay())[0]("bu ne"), Hata)


@pytest.mark.parametrize("sormadan", [True, False])
def test_siyah_kamera_gemini_ye_gitmez(ortam, caplog, monkeypatch, sormadan):
    monkeypatch.setattr(gorme, "BOS_BEKLEME", 0.2)
    gorme.ayar_yaz(sormadan)
    kap, arayuz = SahteKap(lambda no: Image.new("RGB", (64, 48), (3, 3, 3))), SahteArayuz()
    with caplog.at_level(logging.INFO, logger="lotus.gorme"):
        sonuc = kamera_araci(SahteOnay(True), arayuz, kap)[0]("bu ne")
    assert sonuc == gorme.BOS_KARE_MESAJI and isinstance(sonuc, Hata)
    assert "kapağı kapalı ya da sanal kamera olabilir" in sonuc and "⚙ › Görme" in sonuc
    assert ortam.gonderilen == [] and arayuz.turler() == ["ac", "kapat"] and bekle(lambda: kap.kapandi)
    assert [r.getMessage() for r in caplog.records if r.name == "lotus.gorme"] == ["kamera: başarısız (bos)"]


def test_acilista_bir_an_siyah_gelen_kamera_calisir(ortam):
    """Bazı kameralar ilk karelerde siyah verir: 3 sn dolmadan görüntü gelirse bakılır."""
    kap = SahteKap(lambda no: Image.new("RGB", (64, 48)) if no < 30 else desenli((64, 48), (200, 30, 30)))
    ac_(ortam, None, kap)
    assert len(ortam.gonderilen) == 1 and _renk(ortam.gonderilen[0][0]) == (200, 25, 25)


# ---------------------------------------------------------------- klasik mod: her soruda son kare

class SahteSohbet:
    def __init__(self, hatalar=()):
        self.giden, self.hatalar = [], list(hatalar)

    def get_history(self):
        return []

    def send_message(self, m):
        self.giden.append(m)
        if self.hatalar:
            h = self.hatalar.pop(0)
            if h is not None:
                raise h
        return types.SimpleNamespace(text="Mavi.")


def _sunucu_hatasi():
    from google.genai import errors
    return errors.ServerError(503, {"error": {"message": "overloaded", "status": "UNAVAILABLE"}})


def _beyin(hatalar=()):
    from lotus import beyin as bm
    b = object.__new__(bm.Beyin)
    b.hafiza, b.gecmis, b.araclar, sohbetler = None, [], [], []
    b.client = types.SimpleNamespace(chats=types.SimpleNamespace(
        create=lambda model, config: sohbetler.append(SahteSohbet(hatalar if not sohbetler else ())) or sohbetler[-1]))
    return b, sohbetler


@pytest.fixture
def klasik(ortam, monkeypatch):
    from lotus import beyin as bm
    monkeypatch.setattr(bm, "sistem_metni", lambda h, g: "")
    return ortam


def _kare_var(m):
    return isinstance(m, list) and m[0].inline_data.mime_type == "image/jpeg"


def test_klasikte_takip_sorusu_o_anki_kareyle_gider(klasik):
    renk = {"r": (200, 30, 30)}
    o = ac_(klasik, None, SahteKap(lambda no: desenli((64, 48), renk["r"])))
    b, sohbetler = _beyin()
    b._yeni_sohbet()
    for r in ((30, 30, 200), (30, 200, 30)):
        renk["r"] = r
        time.sleep(0.05)
        assert b.sor_ham("peki bu ne") == "Mavi."
        m = sohbetler[0].giden[-1]
        assert _kare_var(m) and _renk(m[0].inline_data.data) == tuple(round(c / 25) * 25 for c in r)
        assert m[1].startswith("peki bu ne") and "Kişileri tanımaya çalışma" in m[1]
    o.kapat("kullanici")
    b.sor_ham("saat kaç")  # kamera kapandı: eski kareler yeni isteklerle gitmesin diye sohbet yenilenir
    assert len(sohbetler) == 2 and sohbetler[1].giden == ["saat kaç"]


def test_klasikte_lotusun_kendi_turunda_kare_gitmez(klasik, monkeypatch):
    ac_(klasik)
    b, sohbetler = _beyin()
    b._yeni_sohbet()
    monkeypatch.setattr(durum, "kullanici_sozu", None)
    b.sor_ham("[Sistem] Hatırlatma")
    assert sohbetler[0].giden == ["[Sistem] Hatırlatma"]


def test_klasikte_sunucu_hatasi_bir_kez_yeniden_denenir(klasik):
    ac_(klasik)
    b, sohbetler = _beyin([_sunucu_hatasi()])
    b._yeni_sohbet()
    assert b.sor_ham("bu ne") == "Mavi." and len(sohbetler[0].giden) == 2
    b, sohbetler = _beyin([_sunucu_hatasi(), _sunucu_hatasi()])
    b._yeni_sohbet()
    assert b.sor_ham("bu ne") == gorme.SUNUCU_MESAJI and len(sohbetler[0].giden) == 2  # üçüncü deneme yok
    assert gorme.etkin() is not None  # geçici sorun: kullanıcı tekrar sorabilir


def test_klasikte_baska_hatada_kamera_acik_kalir(klasik):
    o = ac_(klasik)
    b, sohbetler = _beyin([ConnectionError("ağ yok")])
    b._yeni_sohbet()
    with pytest.raises(ConnectionError):
        b.sor_ham("bu ne")
    assert len(sohbetler[0].giden) == 1 and o.acik
    gorme.ulasilamadi()  # main.isle: hiçbir beyin Gemini'ye ulaşamadı
    assert o.durum_kodu() == "ulasilamiyor"
    b.sor_ham("bu ne")  # sonraki soru gitti: yazı düzelir
    assert o.durum_kodu() == "klasik"


@pytest.mark.parametrize("hatalar,cagri,beklenen", [
    ([True], 2, "Bir kupa."), ([True, True], 2, None), ([False], 1, None),
])
def test_gemini_sor_sunucu_hatasinda_bir_kez_yeniden_dener(monkeypatch, hatalar, cagri, beklenen):
    """Log'daki 'kamera: başarısız (ServerError)': geçici 5xx'te bir kez daha denenir, diğer hatalarda denenmez."""
    monkeypatch.setattr(gorme, "YENIDEN_DENEME", 0.0)
    giden, kalan = [], [(_sunucu_hatasi() if h else ConnectionError("ağ")) for h in hatalar]

    def uret(model, contents):
        giden.append(contents)
        if kalan:
            raise kalan.pop(0)
        return types.SimpleNamespace(text="Bir kupa.")
    istemci = types.SimpleNamespace(models=types.SimpleNamespace(generate_content=uret))
    if beklenen:
        assert gorme.gemini_sor(istemci, b"\xff\xd8", "bu ne", "kamera görüntüsü") == beklenen
    else:
        with pytest.raises(Exception):
            gorme.gemini_sor(istemci, b"\xff\xd8", "bu ne", "kamera görüntüsü")
    assert len(giden) == cagri


def test_ilk_soruda_sunucu_hatasi_durust_mesaj(ortam, monkeypatch, caplog):
    def patla(*a, **k):
        raise _sunucu_hatasi()
    monkeypatch.setattr(gorme, "gemini_sor", patla)
    gorme.ayar_yaz(True)
    with caplog.at_level(logging.INFO, logger="lotus.gorme"):
        sonuc = kamera_araci(SahteOnay())[0]("bu ne")
    assert isinstance(sonuc, Hata) and sonuc == gorme.SUNUCU_MESAJI and "sunucusu şu an cevap vermiyor" in sonuc
    assert "kamera: başarısız (ServerError)" in caplog.text


# ---------------------------------------------------------------- gizlilik: kare diske yazılmaz, log'a içerik girmez

def test_kare_diske_ve_loga_yazilmaz(klasik, monkeypatch, tmp_path, caplog):
    kayitlar, asil = [], Image.Image.save

    def izle(self, fp, *a, **k):
        kayitlar.append(type(fp).__name__)
        return asil(self, fp, *a, **k)
    monkeypatch.setattr(Image.Image, "save", izle)
    monkeypatch.chdir(tmp_path)
    gorme.ayar_yaz(True)
    once = sorted(p.name for p in tmp_path.rglob("*"))
    with caplog.at_level(logging.DEBUG):
        o = ac_(klasik, SahteArayuz())
        gorme.hud_karesi(0)
        b, _ = _beyin()
        b._yeni_sohbet()
        b.sor_ham("gizli soru metni")
        o.kapat("kullanici")
    assert len(kayitlar) >= 3 and set(kayitlar) == {"BytesIO"}  # yalnız bellek tamponu
    yeni = sorted(set(p.name for p in tmp_path.rglob("*")) - set(once))
    # yalnız önceden var olan ayar dosyasının yedeği (lotus/kalici.py) yeni olabilir; içinde kare yok, düz JSON
    assert set(yeni) <= {f"{ad}.bak" for ad in once}, yeni
    for ad in yeni:
        import json as _json
        _json.loads(next(tmp_path.rglob(ad)).read_text(encoding="utf-8"))
    satirlar = [r.getMessage() for r in caplog.records if r.name == "lotus.gorme"]
    assert satirlar == ["kamera: açıldı", "kamera: kapandı (kullanici)"]
    assert "gizli soru" not in caplog.text and "kupa" not in caplog.text and "base64" not in caplog.text


def test_main_kapanis_baglantilari():
    kaynak = (KOK / "main.py").read_text(encoding="utf-8")
    oyun = kaynak[kaynak.index("def oyun_degisti"):kaynak.index("sistem = Sistem(arayuz, oyun_degisti")]
    assert 'gorme.kapat("oyun")' in oyun
    kapat = kaynak[kaynak.index("    def kapat() -> None:"):]
    assert kapat.index('gorme.kapat("lotus"') < kapat.index("pencere.destroy()")
    isle = kaynak[kaynak.index("def isle(komut)"):kaynak.index("def kapat()")]
    assert "gorme.ulasilamadi()" in isle and 'gorme.kapat("gemini")' not in kaynak    # Groq'a düşünce açık kalır
    assert isle.index("gorme.kapat_istegi_mi(komut)") < isle.index("yon.calistir")     # "kamerayı kapat" beklemez
    assert "gorme.etkin() is not None" in isle                                        # açıkken takılma yok
    assert "serbest = takipte()" in kaynak                                            # klasikte "Lotus" gerekmez
    takip = kaynak[kaynak.index("def takipte()"):kaynak.index("def cevap_sonrasi_takip")]
    assert "gorme.etkin() is not None" in takip


# ---------------------------------------------------------------- HUD

def test_hud_arayuz_onizleme_yalniz_jpeg_ve_json():
    from lotus.arayuz import HudArayuz
    a = HudArayuz.__new__(HudArayuz)
    giden = []
    a._js = giden.append
    a.onizleme("donmus", resim="data:image/jpeg;base64,QUJD", kaynak="ekran")
    a.onizleme("donmus", resim="javascript:alert(1)")
    a.onizleme("donmus", resim="data:image/svg+xml;base64,PHN2Zz4=", metin='</script><b>x</b>', kaynak="<ekran>")
    v = [json.loads(g[len("lotus.onizleme("):-1]) for g in giden]
    assert v[0]["resim"] == "data:image/jpeg;base64,QUJD" and v[0]["kaynak"] == "ekran"
    assert v[1]["resim"] is None and v[2]["resim"] is None and v[2]["kaynak"] == "kamera"
    assert v[2]["metin"] == '</script><b>x</b>'  # metin olarak gider; HUD textContent ile yazar


def test_hud_html_kamera_penceresi():
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    for parca in ['id="onizleme"', 'id="ozResim"', 'id="ozMetin"', 'id="ozKapatDugme"', "● Canlı, Gemini görüyor",
                  "api().kamera_kapat()", "api().kamera_karesi(son)", "Açık, gönderilmiyor; konuşunca devam eder", "Görüntü yok",
                  "ulaşılamıyor",
                  "const OZ_JPEG = /^data:image\\/jpeg;base64,"]:
        assert parca in html, parca
    for eski in ["ozSayac", "Kadraja getir", "kamera_iptal", "6500", "125000", "en geç 2 dakika"]:
        assert eski not in html, eski
    js = html[html.index("  onizleme(v) {"):html.index("  bakiyor(acik, kaynak) {")]
    js += html[html.index("const OZ_JPEG"):html.index("async function kameraDoldur")]
    assert "innerHTML" not in js and ".src = r" in js and "OZ_JPEG.test(r)" in js
    gorme_metni = html[html.index('id="kGormeKutu"'):html.index('id="kGpuKutu"')]
    for parca in ["Kamera canlıdır", "saniyede bir kare", "mikrofon", "30 saniye", "gönderilmez", "kendiliğinden sürer", "kilitlenince"]:
        assert parca in gorme_metni, parca


_KUTU_SINAMA = """
<pre id="sinamaSonuc"></pre>
<script>
(() => {
  const JPEG = %s;
  const kapatilan = [], istenen = [];
  let no = 0, mod = 'canli', suren = 0, enCokSuren = 0;
  const kamera_karesi = async son => {
    istenen.push(son); suren++; enCokSuren = Math.max(enCokSuren, suren);
    await new Promise(r => setTimeout(r, 20)); suren--;
    if (mod === 'kapali') return {kapali: true};
    if (mod === 'hata') throw new Error('x');
    if (mod === 'asili') await new Promise(() => {});
    if (mod === 'kotu') return {no: ++no, resim: 'data:image/svg+xml;base64,PHN2Zz4=', durum: '<b>x</b>'};
    return {no: ++no, resim: JPEG, durum: mod};
  };
  window.pywebview = {api: new Proxy({kamera_karesi, kamera_kapat: async () => { kapatilan.push(1); return true; }},
                                     {get: (t, ad) => ad in t ? t[ad] : (async () => ({}))})};
  const g = id => document.getElementById(id);
  const gorunur = () => getComputedStyle(g('onizleme')).display !== 'none';
  const bekle = ms => new Promise(r => setTimeout(r, ms));
  const s = {};
  (async () => {
    await bekle(100);
    s.bastaKapali = !gorunur() && istenen.length === 0;
    lotus.onizleme({tur: 'ac', kaynak: 'kamera'});
    s.acilis = [gorunur(), g('ozMetin').textContent, getComputedStyle(g('ozKapatDugme')).display !== 'none'];
    await bekle(1000);
    s.canli = [g('ozResim').getAttribute('src') === JPEG, g('ozMetin').textContent, istenen.length, enCokSuren];
    s.sirali = istenen.slice(0, 4);
    lotus.kompakt(true); s.kompakt = gorunur(); lotus.kompakt(false);
    mod = 'klasik'; await bekle(200); s.klasik = g('ozMetin').textContent;
    mod = 'bekliyor'; await bekle(200); s.bekliyor = g('ozMetin').textContent;
    s.sigar = {};
    for (const kod of ['duraklatildi', 'ulasilamiyor', 'goruntu_yok']) {
      mod = kod; await bekle(200);
      const tasma = () => g('onizleme').scrollWidth <= g('onizleme').clientWidth && g('ozKapatDugme').getBoundingClientRect().right <= g('onizleme').getBoundingClientRect().right;
      const tam = tasma(); lotus.kompakt(true); const kucuk = tasma(); lotus.kompakt(false);
      s.sigar[kod] = [g('ozMetin').textContent, tam, kucuk];
    }
    mod = 'kotu'; await bekle(200);
    s.kotu = [g('ozResim').getAttribute('src') === JPEG, g('onizleme').querySelectorAll('b').length];
    mod = 'canli'; await bekle(200);
    lotus.onizleme({tur: 'donmus', resim: JPEG, metin: 'Ekrana bakıyorum…', kaynak: 'ekran'});
    lotus.onizleme({tur: 'kapat', kaynak: 'ekran'});   // ekrana bakmak açık kameranın penceresini kapatmaz
    s.ekranAraya = [gorunur(), g('ozMetin').textContent];
    g('ozKapatDugme').click();
    s.dugme = [!gorunur(), kapatilan.length, g('ozResim').hasAttribute('src')];
    let n = istenen.length; await bekle(300); s.durdu = istenen.length - n;
    lotus.onizleme({tur: 'ac'}); await bekle(100); mod = 'kapali'; await bekle(200);
    s.pythonKapatti = !gorunur();
    mod = 'canli'; lotus.onizleme({tur: 'ac'}); await bekle(100); lotus.onizleme({tur: 'kapat', kaynak: 'kamera'});
    s.kapat = !gorunur();
    lotus.onizleme({tur: 'ac'}); lotus.oyun(true); s.oyun = !gorunur(); lotus.oyun(false);
    lotus.onizleme({tur: 'donmus', resim: JPEG, metin: '<b>Ekrana</b>', kaynak: 'ekran'});
    s.ekran = [gorunur(), g('ozMetin').textContent, g('onizleme').querySelectorAll('b').length,
               getComputedStyle(g('ozKapatDugme')).display];
    lotus.onizleme({tur: 'kapat', kaynak: 'ekran'}); s.ekranKapandi = !gorunur();
    lotus.onizleme({tur: 'donmus', resim: 'data:text/html;base64,PGI+'}); s.gecersiz = !gorunur();
    const k1 = kapatilan.length;
    mod = 'hata'; lotus.onizleme({tur: 'ac'}); await bekle(4000);
    s.hata = [gorunur(), g('ozMetin').textContent, kapatilan.length - k1];  // kamera açıkken pencere kaybolmaz
    mod = 'canli'; await bekle(600); s.duzeldi = g('ozMetin').textContent;
    mod = 'asili'; await bekle(200); mod = 'canli'; n = istenen.length; await bekle(5500);
    s.asili = istenen.length > n;                   // hiç gelmeyen cevapta takılmaz
    await bekle(130000); s.ikiDk = [gorunur(), kapatilan.length - k1];  // 2 dk sonra da açık
    g('sinamaSonuc').textContent = JSON.stringify(s);
  })();
})();
</script>
"""


def test_hud_edge_kamera_penceresi(tmp_path):
    import base64 as b64
    import html as _h
    import subprocess

    from test_gpu_indir import _edge
    edge = _edge()
    if not edge:
        pytest.skip("Microsoft Edge yok")
    tampon = io.BytesIO()
    Image.new("RGB", (16, 12), (200, 30, 30)).save(tampon, "JPEG")
    jpeg_url = "data:image/jpeg;base64," + b64.b64encode(tampon.getvalue()).decode()
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    ui = tmp_path / "ui"
    ui.mkdir()
    i = html.rindex("</body>")
    (ui / "index.html").write_text(html[:i] + _KUTU_SINAMA % json.dumps(jpeg_url) + html[i:], encoding="utf-8")
    r = subprocess.run([edge, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                        "--disable-extensions", "--disable-sync", f"--user-data-dir={tmp_path / 'profil'}",
                        "--virtual-time-budget=170000", "--dump-dom", (ui / "index.html").as_uri()],
                       capture_output=True, timeout=120, encoding="utf-8", errors="replace")
    m = re.search(r'<pre id="sinamaSonuc">(.*?)</pre>', r.stdout, re.S)
    assert m and m.group(1), r.stdout[-500:] + r.stderr[-500:]
    s = json.loads(_h.unescape(m.group(1)))
    assert s["bastaKapali"] and s["acilis"] == [True, "Kamera açılıyor…", True]
    assert s["canli"][:2] == [True, "● Canlı, Gemini görüyor"]
    assert s["canli"][2] >= 15 and s["canli"][3] == 1   # en az 15 istek/sn; aynı anda tek istek (birikme yok)
    assert s["sirali"] == [0, 1, 2, 3]                  # her istek eldeki kare numarasını bildirir
    assert s["kompakt"] and s["klasik"] == "● Canlı, sorunca Gemini görüyor"
    assert s["bekliyor"] == "Kamera açık, bağlanıyor…" and s["kotu"] == [True, 0]
    assert s["ekranAraya"] == [True, "● Canlı, Gemini görüyor"]
    assert s["dugme"] == [True, 1, False] and s["durdu"] == 0
    assert s["pythonKapatti"] and s["kapat"] and s["oyun"]
    assert s["ekran"] == [True, "<b>Ekrana</b>", 0, "none"] and s["ekranKapandi"] and s["gecersiz"]
    assert s["hata"] == [True, "Görüntü gösterilemiyor", 0] and s["duzeldi"] == "● Canlı, Gemini görüyor"
    assert s["asili"] and s["ikiDk"] == [True, 0]
    assert s["sigar"] == {"duraklatildi": ["Açık, gönderilmiyor; konuşunca devam eder", True, True],
                          "ulasilamiyor": ["Gemini'ye ulaşılamıyor", True, True], "goruntu_yok": ["Görüntü yok", True, True]}


# ---------------------------------------------------------------- yalnız açma: bekle; soru varsa: cevapla

@pytest.mark.parametrize("soz,gorev", [
    # yalnız açma
    ("kamerayı aç", False), ("Lotus, kameraya bak", False), ("kameradan bak", False), ("kamerayı açar mısın", False),
    ("kameraya bir bakar mısın lütfen", False), ("kamerayı açabilir misin", False), ("kamerayı açsana", False),
    ("Kamerayı aç, olur mu?", False),
    # soru ya da görev
    ("elimdeki ne", True), ("şunu oku", True), ("elimdekine bak", True), ("kamerayı aç, bu ne renk", True),
    ("bu ne", True), ("nasıl görünüyorum", True), ("kameraya bak ne görüyorsun", True), ("elimdekini oku", True),
    ("kamerayı açıp elimde kaç parmak var söyle", True), ("kameraya bak, bu kırmızı mı", True),
    ("KAMERAYI AÇ, ŞU YAZIYI OKU", True), ("beni görebiliyor musun", True), ("elimdekine bakar mısın", True),
    # belirsiz: bekle
    ("kamerayı aç sana bir şey göstereceğim", False), ("kamerayı aç, ne göstereceğimi gör", False),
    ("şuna bir bak", False), ("buraya bak", False), ("bana bak", False), ("kamerayı aç bir şey söyleme", False),
    ("kamerayı aç ama hemen anlatma", False), ("kamerayı aç ve bekle", False), ("kamerayı aç, anlatmadan bekle", False),
    ("", False), (None, False),
])
def test_acma_istegi_mi_soru_mu(soz, gorev):
    assert gorme.gorev_var_mi(soz) is gorev


@pytest.mark.parametrize("soz", ["kameraya bak", "kamerayı aç", "şuna bir bak"])
def test_yalniz_acinca_anlatmaz_bekler(klasik, monkeypatch, soz):
    """Klasik mod: kamera açılır, Gemini'ye kare sorulmaz; model uzatsa bile cevap yalnız "Açtım."."""
    from lotus import beyin as bm
    monkeypatch.setattr(durum, "kullanici_sozu", soz)
    gorme.ayar_yaz(True)
    kap = SahteKap()
    bak = kamera_araci(SahteOnay(), None, kap)[0]
    b, sohbetler = _beyin()

    def model(m):  # AFC: model aracı "soru" uydurarak çağırır ve uzun uzun anlatır
        sonuc = bak("görüntüde ne var?")
        assert isinstance(sonuc, gorme.BeklemeCevabi) and "SADECE 'Açtım.' de" in sonuc and "anlatma" in sonuc
        assert "Kişileri tanımaya çalışma" in sonuc
        return types.SimpleNamespace(text="Açtım! Elinde bir kupa görüyorum, ne göstermek istersin?")
    b._yeni_sohbet()
    sohbetler[0].send_message = model
    assert b.sor_ham(soz) == "Açtım."
    assert kap.acilanlar and ortam_bos(klasik) and gorme.etkin() is not None
    assert bm is not None


def ortam_bos(o):
    return o.gonderilen == []  # hiçbir kare Gemini'ye gitmedi


def test_beklerken_sorulan_soru_guncel_kareyle_cevaplanir(klasik, monkeypatch):
    renk = {"r": (200, 30, 30)}
    monkeypatch.setattr(durum, "kullanici_sozu", "kameraya bak")
    gorme.ayar_yaz(True)
    kap = SahteKap(lambda no: desenli((64, 48), renk["r"]))
    assert isinstance(kamera_araci(SahteOnay(), None, kap)[0](""), gorme.BeklemeCevabi)
    gorme.etkin().acilis_sozu = None  # açılış turu bitti
    renk["r"] = (30, 30, 200)         # kullanıcı başka bir şey gösterdi
    time.sleep(0.05)
    monkeypatch.setattr(durum, "kullanici_sozu", "bu ne")
    b, sohbetler = _beyin()
    b._yeni_sohbet()
    assert b.sor_ham("bu ne") == "Mavi."  # cevap kısaltılmadan gelir
    assert _renk(sohbetler[0].giden[0][0].inline_data.data) == (25, 25, 200)


def test_acma_ve_soru_dogrudan_cevaplanir(ortam, monkeypatch):
    monkeypatch.setattr(durum, "kullanici_sozu", "kamerayı aç, bu ne renk")
    gorme.ayar_yaz(True)
    assert kamera_araci(SahteOnay())[0]("bu ne renk") == "Elinde kırmızı bir kupa var."
    assert len(ortam.gonderilen) == 1 and gorme.etkin().acilis_sozu is None


def test_karari_modelin_yazdigi_soru_degil_cumle_verir(ortam, monkeypatch):
    monkeypatch.setattr(durum, "kullanici_sozu", "kamerayı aç")
    gorme.ayar_yaz(True)
    bak = kamera_araci(SahteOnay())[0]
    assert bak("Görüntüde neler var, anlat").soz == "Açtım." and ortam.gonderilen == []
    assert bak("ne var").soz == "Bakıyorum."  # kamera zaten açıkken yeniden "kameraya bak"
    monkeypatch.setattr(durum, "kullanici_sozu", "elimdeki ne")
    assert bak("") == "Elinde kırmızı bir kupa var."


def test_yalniz_acip_susunca_30_sn_sonra_duraklar(ortam, monkeypatch):
    monkeypatch.setattr(durum, "kullanici_sozu", "kamerayı aç")
    monkeypatch.setattr(gorme, "SESSIZLIK_SINIRI", 0.5)
    gorme.ayar_yaz(True)
    kap = SahteKap()
    kamera_araci(SahteOnay(), None, kap)[0]("")
    o = gorme.etkin()
    time.sleep(0.35)
    o.etkinlik()  # "Açtım." sözü bitti (main.isle): sayaç buradan başlar
    time.sleep(0.3)
    assert not o.duraklatildi
    assert bekle(lambda: o.duraklatildi, 1) and o.acik and not kap.kapandi

# ---------------------------------------------------------------- dış içerik koruması (lotus/dis_icerik.py)


def test_kirli_turda_sormadan_bak_ayari_ekran_onayini_atlatmaz(ortam, monkeypatch):
    """Dış içerik okunduktan sonra 'sormadan bak' açık olsa da ekran görüntüsü önizlemeyle sorulur."""
    from lotus import dis_icerik
    monkeypatch.setattr(ekran.ImageGrab, "grab", lambda *a, **k: Image.new("RGB", (100, 100)))
    monkeypatch.setattr(durum, "kullanici_sozu", "ekranda ne var")
    gorme.ayar_yaz(True)
    dis_icerik.kirlet()
    onay = SahteOnay(False)
    assert ekran.araclar(onay)[0]("ne var") == RED_MESAJI
    assert len(onay.istekler) == 1 and ortam.gonderilen == []


def test_kirli_turda_onay_once_listesi_bos_olsa_da_ekran_sorulur(ortam, monkeypatch):
    from lotus import dis_icerik
    monkeypatch.setattr(ekran.ImageGrab, "grab", lambda *a, **k: Image.new("RGB", (100, 100)))
    monkeypatch.setattr(config, "ONAY_ONCE", set())
    dis_icerik.kirlet()
    onay = SahteOnay(False)
    ekran.araclar(onay)[0]("ne var")
    assert len(onay.istekler) == 1 and ortam.gonderilen == []


def test_kirli_turda_kamera_ayar_acikken_de_acilmadan_sorulur(ortam, monkeypatch):
    from lotus import dis_icerik
    gorme.ayar_yaz(True)
    dis_icerik.kirlet()
    onay = SahteOnay(False)
    bak, _ = kamera_araci(onay)
    assert bak("bu ne") == RED_MESAJI
    assert len(onay.istekler) == 1 and gorme.etkin() is None and ortam.gonderilen == []


def test_kamera_oturumu_kirletmez_sesi_ac_ve_not_al_onaysiz(ortam, monkeypatch, tmp_path):
    """Kamera 'ic' kaynaktır: açıkken (Live oturumu boyunca) sıradan istekler onay istemez; sonuç işaretlenmez."""
    from lotus import araclar as araclar_modulu, dis_icerik
    from lotus.hafiza import Hafiza
    from lotus.yetenekler import notlar as notlar_modulu
    monkeypatch.setattr(notlar_modulu, "DOSYA", tmp_path / "notlar.json")
    monkeypatch.setattr(araclar_modulu, "_tus_bas", lambda vk, kez=1: None)
    monkeypatch.setattr(durum, "live_oturumu", object())
    onay = SahteOnay(True)
    kap = SahteKap()
    kamera = kamera_araclari(onay, kap=kap)
    a = {f.__name__: f for f in araclar_modulu.araclari_olustur(
        Hafiza(), onay, [kamera["kamerayla_bak"], kamera["kamerayi_kapat"]] + notlar_modulu.Notlar().araclar())}
    sonuc = a["kamerayla_bak"]("bu ne")  # Live: kare araç yanıtında gider (KareliCevap)
    assert isinstance(sonuc, gorme.KareliCevap) and dis_icerik.BASLANGIC not in sonuc
    assert len(onay.istekler) == 1  # yalnız kamera açılış onayı (ayar kapalı)
    assert not dis_icerik.kirli()
    takip = a["kamerayla_bak"]("peki şimdi?")  # takip sorusu: yeni onay yok, işaret yok
    assert dis_icerik.BASLANGIC not in takip and not dis_icerik.kirli()
    assert a["sesi_yukselt"](1) == "Ses açıldı."
    assert a["not_al"]("kupa al") and len(onay.istekler) == 1


def test_kamera_listesi_alinamazsa_cokmez_durust_soyler(ortam):
    """Kamera sürücüsü listelenemezse (ffmpeg/dshow hatası) Lotus çökmez: 'kamera bulamadım' der, kamera açılmaz."""
    def listele():
        raise RuntimeError("dshow hatası")
    with pytest.raises(gorme.KameraHatasi) as h:
        gorme.kamera_ac(listele=listele, engel=lambda: False, ac=lambda ad: pytest.fail("açılmamalı"))
    assert h.value.kod == "yok" and gorme.etkin() is None


def test_kamera_izni_kapaliysa_listelenmeden_reddedilir(ortam):
    listelendi = []
    with pytest.raises(gorme.KameraHatasi) as h:
        gorme.kamera_ac(listele=lambda: listelendi.append(1) or ["Kamera"], engel=lambda: True)
    assert h.value.kod == "izin" and "Masaüstü uygulamalarının" in str(h.value.mesaj) and listelendi == []
