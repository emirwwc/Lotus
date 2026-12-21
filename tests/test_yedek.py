"""lotus/yedek.py: yedek beyin (Groq) ve Live → Gemini klasik → Groq yönlendirmesi.
İnternet yok: Gemini ve Groq sahte cevaplarla taklit edilir, saat sahtedir."""
import json
import socket
import time
import types

import httpx
import pytest
from google.genai import errors

from lotus import config, durum
from lotus.onay import RED_MESAJI, onayli
from lotus.yedek import (AG_MESAJI, GEMINI_GEREKEN, KOTA_MESAJI, Bekleme, GroqBeyin, Sonuc, YedekHatasi, Yonlendirici,
                         arac_semasi, ag_hatasi_mi, kota_hatasi_mi)


def gemini_429():
    return errors.ClientError(429, {"error": {"code": 429, "message": "You exceeded your current quota",
                                              "status": "RESOURCE_EXHAUSTED"}})


@pytest.fixture(autouse=True)
def _durum_temiz(monkeypatch):
    monkeypatch.setattr(durum, "yedek_aktif", False)
    monkeypatch.setattr(durum, "gemini_beklemede", lambda: False)
    monkeypatch.setattr(durum, "ek_talimatlar", [])


# ---------------------------------------------------------------- bütün araçların şeması


def _tum_araclar():
    """main.tum_araclar'ın ürettiği bütün (onay kapısıyla sarılmış) araçlar. Toplama sırasında çalışır: gerçek veri
    klasörüne dokunmaz (conftest yönlendirdi), internete çıkamaz, Gemini istemcisi için sahte anahtar kullanılır."""
    import main
    from lotus.arayuz import Arayuz
    from lotus.hafiza import Hafiza
    from lotus.onay import Onay
    from lotus.yetenekler.sistem import Sistem

    eski = (config.GEMINI_API_KEY, list(durum.ek_talimatlar), socket.socket.connect)

    def engelle(*a, **k):
        raise RuntimeError("testte internet yok")
    socket.socket.connect = engelle
    config.GEMINI_API_KEY = "sahte-test-anahtari"  # genai.Client nesnesi kurulabilsin (istek yapılmaz)
    try:
        a = Arayuz()
        araclar, _ = main.tum_araclar(a, Hafiza(), Onay(a), lambda m: None, Sistem(a))
        return araclar
    finally:
        config.GEMINI_API_KEY, durum.ek_talimatlar[:], socket.socket.connect = eski[0], eski[1], eski[2]


ARACLAR = _tum_araclar()


def test_arac_listesi_dolu_ve_adlar_benzersiz():
    adlar = [f.__name__ for f in ARACLAR]
    assert len(adlar) > 50 and len(adlar) == len(set(adlar))


@pytest.mark.parametrize("arac", ARACLAR, ids=lambda f: f.__name__)
def test_her_arac_groq_semasina_cevrilir(arac):
    s = arac_semasi(arac)
    json.dumps(s, ensure_ascii=False)  # gönderilebilir olmalı
    f = s["function"]
    assert s["type"] == "function" and f["name"] == arac.__name__
    assert f["description"].strip()
    p = f["parameters"]
    assert p["type"] == "object" and set(p["required"]) <= set(p["properties"])
    for ad, alt in p["properties"].items():
        assert alt["type"] in ("string", "integer", "number", "boolean", "array", "object"), (ad, alt)


def test_sarilmis_aracta_asil_imza_kullanilir():
    def dosya_oku(yol: str) -> str:
        """Dosyayı okur. yol: dosya yolu."""
        return "içerik"
    sarili = onayli(dosya_oku, types.SimpleNamespace(iste=lambda *a, **k: True), lambda yol: "?")
    s = arac_semasi(sarili)["function"]
    assert s["parameters"] == {"type": "object", "properties": {"yol": {"type": "string"}}, "required": ["yol"]}
    assert s["description"].startswith("Dosyayı okur")


def test_tip_donusumleri():
    def f(a: int, b: float, c: bool, d: list[str], e: str | None, g: dict, h: int = 3):
        """x"""
    p = arac_semasi(f)["function"]["parameters"]
    assert [p["properties"][k]["type"] for k in "abcdeg"] == ["integer", "number", "boolean", "array", "string",
                                                                "object"]
    assert p["properties"]["d"]["items"] == {"type": "string"}
    assert "h" not in p["required"] and "a" in p["required"]


def test_desteklenmeyen_tip_hata_verir():
    def f(x: set):
        """x"""
    with pytest.raises(TypeError):
        arac_semasi(f)


# ---------------------------------------------------------------- sahte Groq


class Cevap:
    def __init__(self, kod=200, govde=None):
        self.status_code, self._govde = kod, govde if govde is not None else {}

    def json(self):
        return self._govde


def mesaj(icerik="", cagrilar=None):
    m = {"role": "assistant", "content": icerik}
    if cagrilar:
        m["tool_calls"] = [{"id": f"c{i}", "type": "function", "function": {"name": ad, "arguments": arg}}
                           for i, (ad, arg) in enumerate(cagrilar)]
    return Cevap(200, {"choices": [{"message": m}]})


class SahteGroq:
    """Sırayla verilen cevapları döndürür; gönderilen gövdeleri kaydeder."""

    def __init__(self, *cevaplar):
        self.cevaplar, self.istekler = list(cevaplar), []

    def __call__(self, url, content=None, headers=None, timeout=None, **k):
        assert url == "https://api.groq.com/openai/v1/chat/completions"
        assert headers["Authorization"] == "Bearer gsk_test"
        self.istekler.append(json.loads(content))
        c = self.cevaplar.pop(0)
        if isinstance(c, Exception):
            raise c
        return c


def _beyin(araclar, *cevaplar):
    post = SahteGroq(*cevaplar)
    hafiza = types.SimpleNamespace(ozet=lambda: "(hafıza)")
    return GroqBeyin(araclar, hafiza, [("Sen", "önceki"), ("Lotus", "cevap")], anahtar="gsk_test",
                     model="openai/gpt-oss-120b", post=post), post


def _saat_araci(kayit):
    def saat_ve_tarih() -> str:
        """Şu anki saati döndürür."""
        kayit.append("saat")
        return "saat 10:00"
    return saat_ve_tarih


def _hava_araci(kayit):
    def hava_durumu(sehir: str) -> str:
        """Hava durumu. sehir: şehir adı."""
        kayit.append(("hava", sehir))
        return f"{sehir} 20 derece"
    return hava_durumu


def test_groq_duz_cevap_ve_istek_bicimi():
    b, post = _beyin([_saat_araci([])], mesaj("Merhaba!"))
    assert b.sor("selam") == "Merhaba!"
    govde = post.istekler[0]
    assert govde["model"] == "openai/gpt-oss-120b"
    assert govde["messages"][0]["role"] == "system" and "(hafıza)" in govde["messages"][0]["content"]
    assert "YEDEK BEYİN" in govde["messages"][0]["content"]
    assert govde["messages"][1] == {"role": "user", "content": "selam"}
    assert govde["tools"][0]["function"]["name"] == "saat_ve_tarih" and govde["tool_choice"] == "auto"
    assert govde["reasoning_effort"] == "low" and govde["include_reasoning"] is False


def test_groq_tek_arac_cagrisi():
    kayit = []
    b, post = _beyin([_saat_araci(kayit)], mesaj(cagrilar=[("saat_ve_tarih", "{}")]), mesaj("Saat on."))
    assert b.sor("saat kaç") == "Saat on."
    assert kayit == ["saat"]
    son = post.istekler[1]["messages"]
    assert son[-2]["tool_calls"][0]["function"]["name"] == "saat_ve_tarih"
    assert son[-1] == {"role": "tool", "tool_call_id": "c0", "content": "saat 10:00"}


def test_groq_birden_cok_arac_cagrisi():
    kayit = []
    b, post = _beyin([_saat_araci(kayit), _hava_araci(kayit)],
                     mesaj(cagrilar=[("saat_ve_tarih", "{}"), ("hava_durumu", '{"sehir": "İzmir"}')]),
                     mesaj(cagrilar=[("hava_durumu", '{"sehir": "Ankara"}')]), mesaj("Tamam."))
    assert b.sor("saat ve hava") == "Tamam."
    assert kayit == ["saat", ("hava", "İzmir"), ("hava", "Ankara")]
    araclar = [m for m in post.istekler[2]["messages"] if m["role"] == "tool"]
    assert [m["content"] for m in araclar] == ["saat 10:00", "İzmir 20 derece", "Ankara 20 derece"]
    assert [m["tool_call_id"] for m in araclar] == ["c0", "c1", "c0"]


@pytest.mark.parametrize("arg", ['{"sehir": ', "değil json", "[1, 2]", ""])
def test_groq_hatali_json_arguman_araci_calistirmaz(arg):
    kayit = []
    b, post = _beyin([_hava_araci(kayit)], mesaj(cagrilar=[("hava_durumu", arg)]), mesaj("Şehri anlayamadım."))
    assert b.sor("hava") == "Şehri anlayamadım."
    assert kayit == []
    sonuc = post.istekler[1]["messages"][-1]["content"]
    assert sonuc.startswith("Hata:") and ("JSON" in sonuc or "argüman" in sonuc)


def test_groq_bilinmeyen_arac_ve_yanlis_arguman():
    kayit = []
    b, post = _beyin([_hava_araci(kayit)], mesaj(cagrilar=[("yok_boyle", "{}"), ("hava_durumu", '{"il": "x"}')]),
                     mesaj("Olmadı."))
    assert b.sor("x") == "Olmadı." and kayit == []
    sonuclar = [m["content"] for m in post.istekler[1]["messages"] if m["role"] == "tool"]
    assert "yok_boyle" in sonuclar[0] and sonuclar[1].startswith("Hata: argümanlar uymadı")


def test_groq_arac_turu_sinirli():
    kayit = []
    sonsuz = [mesaj(cagrilar=[("saat_ve_tarih", "{}")]) for _ in range(6)]
    b, post = _beyin([_saat_araci(kayit)], *sonsuz, mesaj("Bitti."))
    assert b.sor("x") == "Bitti."
    assert len(kayit) == 6 and "tools" not in post.istekler[-1]


def test_groq_gecersiz_arac_uretimi_araçsiz_tekrar_dener():
    b, post = _beyin([_saat_araci([])],
                     Cevap(400, {"error": {"message": "Invalid tool call generated", "type": "invalid_request_error"}}),
                     mesaj("Araçsız cevap."))
    assert b.sor("x") == "Araçsız cevap."
    assert "tools" in post.istekler[0] and "tools" not in post.istekler[1]


@pytest.mark.parametrize("cevap, tur", [
    (Cevap(429, {"error": {"message": "Rate limit reached"}}), "kota"),
    (Cevap(498, {"error": {"message": "Flex Tier Capacity Exceeded"}}), "kota"),
    (Cevap(401, {"error": {"message": "Invalid API Key"}}), "anahtar"),
    (Cevap(413, {"error": {"message": "Request too large"}}), "boyut"),
    (Cevap(500, {}), "diger"),
    (Cevap(200, {"beklenmeyen": True}), "diger"),
    (httpx.ConnectError("bağlanılamadı"), "ag"),
    (httpx.ReadTimeout("zaman aşımı"), "ag"),
])
def test_groq_hatalari_siniflandirilir(cevap, tur):
    b, _ = _beyin([], cevap)
    with pytest.raises(YedekHatasi) as h:
        b.sor("x")
    assert h.value.tur == tur


# ---- onay kapısı Groq modunda da çalışır


class SahteOnay:
    def __init__(self, cevap):
        self.cevap, self.sorulan = cevap, []

    def iste(self, baslik, ayrinti, resim=None, zaman_asimi=90):
        self.sorulan.append(baslik)
        return self.cevap


def _riskli_araclar(onay, kayit):
    """Gerçek araclari_olustur + gerçek onay kuralları/başlıkları, ama araçların kendisi SAHTE (gerçek uygulama
    kapatılmaz, gerçek pano okunmaz): uygulama_kapat 'önce' onaylı, pano_oku 'sonra' onaylı."""
    from lotus import araclar as araclar_modulu

    def uygulama_kapat(ad: str) -> str:
        """Açık bir uygulamayı kapatır."""
        kayit.append(("kapatıldı", ad))
        return f"{ad} kapatıldı."

    def pano_oku() -> str:
        """Panodaki metni okur."""
        kayit.append("pano okundu")
        return "GİZLİ PANO"
    sarili = {}
    for f in araclar_modulu.araclari_olustur(types.SimpleNamespace(), onay, ek=[uygulama_kapat, pano_oku]):
        sarili[f.__name__] = f  # aynı addaki sahte araç sonda: gerçeğinin yerine geçer
    return sarili


@pytest.mark.parametrize("onay_ver", [False, True])
def test_groq_modunda_once_onayi(onay_ver):
    assert "uygulama_kapat" in config.ONAY_ONCE
    kayit = []
    onay = SahteOnay(onay_ver)
    sarili = _riskli_araclar(onay, kayit)
    b, post = _beyin([sarili["uygulama_kapat"]], mesaj(cagrilar=[("uygulama_kapat", '{"ad": "notepad"}')]),
                     mesaj("Tamam."))
    b.sor("not defterini kapat")
    assert onay.sorulan == ["Lotus 'notepad' uygulamasını kapatsın mı?"]
    sonuc = post.istekler[1]["messages"][-1]["content"]
    if onay_ver:
        assert kayit == [("kapatıldı", "notepad")] and sonuc == "notepad kapatıldı."
    else:
        assert kayit == [] and sonuc == RED_MESAJI  # onay verilmedi: araç hiç çalışmadı


@pytest.mark.parametrize("onay_ver", [False, True])
def test_groq_modunda_sonra_onayi_ve_basligi(monkeypatch, onay_ver):
    assert "pano_oku" in config.ONAY_GEREKEN
    kayit = []
    onay = SahteOnay(onay_ver)
    sarili = _riskli_araclar(onay, kayit)
    monkeypatch.setattr(durum, "yedek_aktif", True)
    b, post = _beyin([sarili["pano_oku"]], mesaj(cagrilar=[("pano_oku", "{}")]), mesaj("Tamam."))
    b.sor("panoda ne var")
    assert onay.sorulan == ["Panodaki metin Groq'a gönderilsin mi?"]
    sonuc = post.istekler[1]["messages"][-1]["content"]
    if onay_ver:  # pano dış içeriktir: Groq'a işaretlerin arasında gider
        from lotus import dis_icerik
        assert dis_icerik.ham(sonuc) == "GİZLİ PANO" and dis_icerik.BASLANGIC in sonuc
    else:
        assert sonuc == RED_MESAJI and "GİZLİ" not in json.dumps(post.istekler, ensure_ascii=False)


def test_ekrana_bak_groqta_calismaz():
    calisti = []

    def ekrana_bak(soru: str) -> str:
        """Ekrana bakar."""
        calisti.append(soru)
        return "ekranda kod var"
    b, post = _beyin([ekrana_bak], mesaj(cagrilar=[("ekrana_bak", '{"soru": "ne var"}')]), mesaj("Bakamıyorum."))
    b.sor("ekranda ne var")
    assert calisti == []
    assert post.istekler[1]["messages"][-1]["content"] == GEMINI_GEREKEN["ekrana_bak"]
    assert "ana beynim kotada" in GEMINI_GEREKEN["ekrana_bak"]


def test_komuta_gore_arac_secimi():
    b = GroqBeyin(ARACLAR, types.SimpleNamespace(ozet=lambda: ""), [], anahtar="gsk_test")
    adlar = lambda metin: [s["function"]["name"] for s in b.sec(metin)]
    assert "sekme_kapat" in adlar("Instagram sekmesini kapat")
    assert "son_depremler" in adlar("son depremler")
    assert "notlari_oku" in adlar("notlarımı oku")
    assert "saat_ve_tarih" in adlar("bambaşka bir şey")  # çekirdek araçlar her zaman
    assert len(adlar("Instagram sekmesini kapat")) <= 20
    boyut = len(json.dumps(b.sec("bilgisayarıma bakım yap"), ensure_ascii=False, separators=(",", ":")))
    assert boyut < 12000, boyut  # dakikalık jeton sınırına sığsın


# ---------------------------------------------------------------- yönlendirme ve bekleme


class Saat:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Kayit:
    """Sahte Live / Gemini klasik / Groq: sıradaki davranış (Exception ya da cevap) uygulanır."""

    def __init__(self, ad, *davranis):
        self.ad, self.davranis, self.cagri = ad, list(davranis), 0

    def __call__(self, metin):
        self.cagri += 1
        d = self.davranis.pop(0) if len(self.davranis) > 1 else self.davranis[0]
        if isinstance(d, BaseException):
            raise d
        return d


def _yon(live=None, klasik=None, groq=None, dakika=10):
    saat = Saat()
    hud = []
    y = Yonlendirici(live=live, klasik=klasik, groq=groq, bekleme=Bekleme(dakika, saat), yedek_goster=hud.append,
                     gemini_mesaji=lambda e: f"gemini mesajı: {type(e).__name__}")
    return y, saat, hud


def test_live_calisirsa_digerleri_denenmez():
    live, klasik, groq = Kayit("live", None), Kayit("klasik", "k"), Kayit("groq", "g")
    y, _, _ = _yon(live, klasik, groq)
    assert y.calistir("x").yol == "live"
    assert (live.cagri, klasik.cagri, groq.cagri) == (1, 0, 0)


def test_live_olmazsa_klasik():
    live, klasik, groq = Kayit("live", ConnectionError("x")), Kayit("klasik", "klasik cevap"), Kayit("groq", "g")
    y, _, _ = _yon(live, klasik, groq)
    s = y.calistir("x")
    assert (s.yol, s.cevap) == ("klasik", "klasik cevap") and groq.cagri == 0


def test_her_komutta_once_live_denenir():
    live = Kayit("live", ConnectionError("x"))
    klasik = Kayit("klasik", "k")
    y, _, _ = _yon(live, klasik, Kayit("groq", "g"))
    for _ in range(3):
        y.calistir("x")
    assert live.cagri == 3 and klasik.cagri == 3  # ağ hatası beklemeyi başlatmaz


def test_429_groqa_gecer_10_dakika_gemini_denenmez_sonra_doner():
    live = Kayit("live", gemini_429())
    klasik = Kayit("klasik", gemini_429())
    groq = Kayit("groq", "groq cevabı")
    y, saat, hud = _yon(live, klasik, groq)
    s = y.calistir("x")
    assert (s.yol, s.cevap) == ("groq", "groq cevabı")
    assert (live.cagri, klasik.cagri, groq.cagri) == (1, 1, 1)
    assert hud == [True] and durum.yedek_aktif and durum.gemini_beklemede()

    for dk in (1, 5, 9.9):  # 10 dakika boyunca Gemini hiç denenmez
        saat.t = 1000 + dk * 60
        assert y.calistir("x").yol == "groq"
    assert (live.cagri, klasik.cagri, groq.cagri) == (1, 1, 4)

    # süre doldu, Gemini'nin kotası açıldı: Live'a döner, HUD yazısı kaybolur
    live.davranis, klasik.davranis = [None], ["k"]
    saat.t = 1000 + 10 * 60 + 1
    assert y.calistir("x").yol == "live"
    assert hud == [True, False] and not durum.yedek_aktif and not durum.gemini_beklemede()


def test_sure_dolunca_hala_doluysa_10_dakika_daha_groq():
    klasik, groq = Kayit("klasik", gemini_429()), Kayit("groq", "g")
    y, saat, _ = _yon(klasik=klasik, groq=groq)
    y.calistir("x")
    saat.t += 601
    assert y.calistir("x").yol == "groq" and klasik.cagri == 2  # yeniden denendi, yine 429
    saat.t += 300
    y.calistir("x")
    assert klasik.cagri == 2  # yeni bekleme sürüyor
    saat.t += 301
    y.calistir("x")
    assert klasik.cagri == 3


def test_bekleme_suresi_ayarlanabilir():
    klasik, groq = Kayit("klasik", gemini_429()), Kayit("groq", "g")
    y, saat, _ = _yon(klasik=klasik, groq=groq, dakika=2)
    y.calistir("x")
    saat.t += 119
    y.calistir("x")
    assert klasik.cagri == 1
    saat.t += 2
    y.calistir("x")
    assert klasik.cagri == 2


def test_config_yedek_bekleme_varsayilani(monkeypatch):
    monkeypatch.setattr(config, "YEDEK_BEKLEME_DK", 7)
    assert Bekleme().dakika == 7


def test_sadece_live_kotadaysa_klasik_kullanilmaya_devam_eder():
    live, klasik, groq = Kayit("live", gemini_429()), Kayit("klasik", "k"), Kayit("groq", "g")
    y, saat, _ = _yon(live, klasik, groq)
    assert y.calistir("x").yol == "klasik"
    saat.t += 60
    assert y.calistir("x").yol == "klasik"
    assert live.cagri == 1 and klasik.cagri == 2 and groq.cagri == 0  # Live 10 dk atlanır, Groq'a gerek yok
    saat.t += 600
    y.calistir("x")
    assert live.cagri == 2


@pytest.mark.parametrize("hata", [httpx.ConnectError("dns"), ConnectionError("x"), TimeoutError(), OSError("ağ"),
                                  errors.ServerError(503, {"error": {"message": "unavailable"}})])
def test_ag_ve_kota_disi_hatada_bekleme_baslamaz(hata):
    live, klasik, groq = Kayit("live", hata), Kayit("klasik", hata), Kayit("groq", "groq cevabı")
    y, saat, _ = _yon(live, klasik, groq)
    assert y.calistir("x").yol == "groq"
    assert not y.bekleme.beklemede() and not y.bekleme.beklemede("live")
    saat.t += 30
    y.calistir("x")
    assert live.cagri == 2 and klasik.cagri == 2  # bir sonraki komutta Gemini yine denenir


def test_internet_yoksa_ikisi_de_denenir_ve_anlasilir_mesaj():
    live, klasik = Kayit("live", OSError("getaddrinfo failed")), Kayit("klasik", httpx.ConnectError("dns"))
    groq = Kayit("groq", YedekHatasi("ag", "ConnectError"))
    y, _, _ = _yon(live, klasik, groq)
    s = y.calistir("x")
    assert (s.yol, s.cevap) == ("hata", AG_MESAJI)
    assert (live.cagri, klasik.cagri, groq.cagri) == (1, 1, 1)


def test_iki_taraf_da_429_cokmeden_mesaj():
    live, klasik = Kayit("live", gemini_429()), Kayit("klasik", gemini_429())
    groq = Kayit("groq", YedekHatasi("kota", "429 Rate limit reached"))
    y, saat, _ = _yon(live, klasik, groq)
    s = y.calistir("x")
    assert (s.yol, s.cevap) == ("hata", KOTA_MESAJI)
    assert "İki beynimin de kotası doldu" in KOTA_MESAJI
    saat.t += 60  # bekleme sürerken de aynı mesaj, Gemini denenmez
    assert y.calistir("x").cevap == KOTA_MESAJI and klasik.cagri == 1


def test_groq_beklenmeyen_hatada_da_cokmez():
    y, _, _ = _yon(klasik=Kayit("klasik", gemini_429()), groq=Kayit("groq", ValueError("tuhaf")))
    s = y.calistir("x")
    assert s.yol == "hata" and s.cevap


# ---- anahtar yokken


def test_anahtar_yokken_groq_ve_bekleme_devreye_girmez():
    live, klasik = Kayit("live", gemini_429()), Kayit("klasik", gemini_429())
    y, saat, hud = _yon(live, klasik, groq=None)
    s = y.calistir("x")
    assert (s.yol, s.cevap) == ("hata", "gemini mesajı: ClientError")  # bugünkü Gemini mesajı
    saat.t += 60
    y.calistir("x")
    assert live.cagri == 2 and klasik.cagri == 2  # bekleme yok: bugünkü gibi her komutta denenir
    assert not durum.gemini_beklemede() and True not in hud


def test_yonlendirici_kur_anahtar_yoksa_groqsuz(monkeypatch):
    import main
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    beyin = types.SimpleNamespace(sor_ham=lambda m: "k")
    y = main.yonlendirici_kur([], types.SimpleNamespace(ozet=lambda: ""), [], beyin)
    assert y.groq is None
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk_test")
    assert main.yonlendirici_kur([], types.SimpleNamespace(ozet=lambda: ""), [], beyin).groq is not None


def test_anahtar_yokken_bugunku_gemini_mesajlari():
    from lotus.beyin import hata_mesaji
    assert hata_mesaji(gemini_429()) == "Gemini kotam doldu. Biraz bekleyip tekrar dene."
    assert hata_mesaji(httpx.ConnectError("x")) == "Bağlantıda bir sorun oldu."


# ---- hata sınıflandırma


@pytest.mark.parametrize("hata, kota", [
    (gemini_429(), True),
    (Exception("received 1011 (internal error) You exceeded your current quota"), True),
    (Exception("RESOURCE_EXHAUSTED"), True),
    (YedekHatasi("kota"), True),
    (errors.ClientError(400, {"error": {"message": "API key not valid", "status": "INVALID_ARGUMENT"}}), False),
    (httpx.ConnectError("x"), False),
    (ValueError("x"), False),
])
def test_kota_hatasi_mi(hata, kota):
    assert kota_hatasi_mi(hata) is kota


@pytest.mark.parametrize("hata, ag", [(httpx.ConnectError("x"), True), (socket.gaierror(11001, "x"), True),
                                      (TimeoutError(), True), (YedekHatasi("ag"), True), (gemini_429(), False),
                                      (ValueError("x"), False)])
def test_ag_hatasi_mi(hata, ag):
    assert ag_hatasi_mi(hata) is ag


# ---------------------------------------------------------------- Gemini'siz yollar


def test_internet_aramasi_yedek_modda_gemini_kullanmaz(monkeypatch):
    from lotus import kartlar
    from lotus.yetenekler import internet

    class GeminiYasak:
        def __init__(self, *a, **k):
            self.models = self

        def generate_content(self, *a, **k):
            raise AssertionError("yedek modda Gemini çağrıldı")
    monkeypatch.setattr(internet.genai, "Client", GeminiYasak)
    monkeypatch.setattr(internet, "TAVILY_ANAHTARI", "")
    monkeypatch.setattr(internet, "haber_ara", lambda s: [("Galatasaray 2-1 kazandı", "Spor", "12.12.2026", "https://a")])
    monkeypatch.setattr(internet, "vikipedi", lambda s, dil="tr": None)
    kart = []
    monkeypatch.setattr(kartlar, "_goster", lambda tur, veri: kart.append(veri))
    monkeypatch.setattr(durum, "yedek_aktif", True)
    internette_ara = {f.__name__: f for f in internet.araclar()}["internette_ara"]
    sonuc = internette_ara("Galatasaray maçı kaç kaç bitti?", "Galatasaray maç")
    assert "Galatasaray 2-1 kazandı" in sonuc and "kaynaklara dayanarak" in sonuc
    assert kart and "yedek beyne" in kart[0]["ozet"]


def test_gunluk_ozet_gemini_beklemedeyse_yapilmaz(monkeypatch):
    from lotus import uzun_hafiza
    u = object.__new__(uzun_hafiza.UzunHafiza)
    u.ozetler = {}
    monkeypatch.setattr(u, "_ozetle", lambda *a: (_ for _ in ()).throw(AssertionError("özet denendi")),
                        raising=False)
    monkeypatch.setattr(durum, "gemini_beklemede", lambda: True)
    assert u.ozetle_gerekenler() == []


def test_onay_basligi_hedefi_gosterir(monkeypatch):
    assert durum.gonderilecek_yer() == "Google'a"
    monkeypatch.setattr(durum, "yedek_aktif", True)
    assert durum.gonderilecek_yer() == "Groq'a"


# ---------------------------------------------------------------- ayarlar: Groq anahtarı denemesi


@pytest.mark.parametrize("kod, gecerli", [(200, True), (429, True), (401, False), (500, False)])
def test_groq_anahtar_dene(kod, gecerli):
    from lotus import kurulum
    istenen = []
    ok, mesaj_ = kurulum.groq_anahtar_dene("gsk_" + "a" * 40,
                                          get=lambda url, **k: istenen.append((url, k)) or Cevap(kod))
    assert ok is gecerli and mesaj_
    assert istenen[0][0] == "https://api.groq.com/openai/v1/models"
    assert istenen[0][1]["headers"]["Authorization"] == "Bearer gsk_" + "a" * 40


def test_groq_anahtar_bicimi_ve_ag_hatasi():
    from lotus import kurulum
    ok, m = kurulum.groq_anahtar_dene("AIzaSy-yanlis-anahtar", get=lambda *a, **k: Cevap(200))
    assert not ok and "gsk_" in m

    def kopuk(*a, **k):
        raise httpx.ConnectError("yok")
    ok, m = kurulum.groq_anahtar_dene("gsk_" + "b" * 40, get=kopuk)
    assert not ok and "internet" in m


def test_groq_anahtari_credential_managera_kaydedilir_envye_yazilmaz(monkeypatch, notr_klasor):
    from lotus import anahtarlar, kurulum
    ayar = notr_klasor / ".env"
    sahte = anahtarlar.BellekDeposu()
    monkeypatch.setattr(anahtarlar, "_depo", sahte)
    monkeypatch.setattr(anahtarlar, "AYAR_DOSYASI", ayar)
    monkeypatch.setattr(config, "AYAR_DOSYASI", ayar)
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    kurulum.kaydet(groq_anahtar=" gsk_" + "c" * 40 + " ")
    assert sahte.veri == {"Lotus/GROQ_API_KEY": "gsk_" + "c" * 40}
    assert "gsk_" not in ayar.read_text(encoding="utf-8")
    assert config.GROQ_API_KEY == "gsk_" + "c" * 40
    assert kurulum.bilgi()["groq_var"] is True
    monkeypatch.delenv("GROQ_API_KEY", raising=False)


def test_hud_ayar_ekraninda_groq_alani_ve_baglanti():
    from pathlib import Path
    html = (Path(__file__).resolve().parent.parent / "ui" / "index.html").read_text(encoding="utf-8")
    assert 'id="kGroq"' in html and "api().groq_sitesi()" in html
    assert "ayar_kaydet($('kAnahtar').value, $('kSehir').value, $('kGroq').value)" in html
    assert 'id="rozetYedek"' in html and "Yedek beyin: Groq" in html
    from lotus import kurulum
    assert kurulum.GROQ_ANAHTAR_SAYFASI.startswith("https://console.groq.com/")


# ---------------------------------------------------------------- iki kez çalışma koruması

from lotus.onay import Hata  # noqa: E402
from lotus.yedek import KomutKaydi  # noqa: E402


@pytest.fixture
def zamanlayici(monkeypatch, tmp_path):
    """Gerçek Zamanlayici; kayıt dosyası geçici klasörde."""
    from lotus.yetenekler import zamanlayici as zm
    monkeypatch.setattr(zm, "DOSYA", tmp_path / "hatirlaticilar.json")
    return zm.Zamanlayici(lambda m: None)


def _kurulu_alarm_araci(zamanlayici, kayit: KomutKaydi):
    alarm = {f.__name__: f for f in zamanlayici.araclar()}["alarm_kur"]
    return kayit.sar(alarm)


def test_gemini_alarm_kurup_429_verir_groq_ayni_alarmi_tekrar_kuramaz(zamanlayici):
    kayit = KomutKaydi()
    alarm_kur = _kurulu_alarm_araci(zamanlayici, kayit)

    def gemini_klasik(metin):
        alarm_kur(saat="07:30", mesaj="uyan", tekrar="yok", tarih="")  # Gemini aracı çalıştırdı...
        raise gemini_429()                                              # ...sonra kotası doldu

    b, post = _beyin([alarm_kur],
                     mesaj(cagrilar=[("alarm_kur", '{"saat": "07:30", "mesaj": "uyan", "tekrar": "yok", "tarih": ""}')]),
                     mesaj("Alarmı 07:30'a kurdum."))
    y = Yonlendirici(klasik=gemini_klasik, groq=b.sor, bekleme=Bekleme(10, Saat()), komut_kaydi=kayit)
    s = y.calistir("yarın 07:30'a alarm kur")
    assert s.yol == "groq"
    assert len(zamanlayici.kayitlar) == 1  # alarm tek kez kuruldu
    ilk = post.istekler[0]["messages"]
    assert ilk[1]["role"] == "system" and "ZATEN ÇALIŞTI" in ilk[1]["content"] and "alarm_kur" in ilk[1]["content"]
    arac_sonucu = post.istekler[1]["messages"][-1]["content"]
    assert arac_sonucu == kayit.yapilanlar[0][2]  # Groq'a ilk sonuç döndü


def test_farkli_argumanlarla_iki_alarm_ikisi_de_kurulur(zamanlayici):
    kayit = KomutKaydi()
    alarm_kur = _kurulu_alarm_araci(zamanlayici, kayit)
    alarm_kur(saat="07:30", mesaj="uyan", tekrar="yok", tarih="")
    alarm_kur(saat="08:00", mesaj="uyan", tekrar="yok", tarih="")
    alarm_kur("07:30", "uyan", "yok", "")  # konumsal ama aynı çağrı: tekrar kurulmaz
    assert len(zamanlayici.kayitlar) == 2


def test_farkli_komutlarda_ayni_cagri_engellenmez(zamanlayici):
    kayit = KomutKaydi()
    alarm_kur = _kurulu_alarm_araci(zamanlayici, kayit)
    y = Yonlendirici(klasik=lambda m: alarm_kur(saat="07:30", mesaj="uyan", tekrar="yok", tarih="") and "tamam",
                     bekleme=Bekleme(10, Saat()), komut_kaydi=kayit)
    y.calistir("alarm kur")
    y.calistir("bir alarm daha kur")  # yeni komut: kayıt sıfırlandı
    assert len(zamanlayici.kayitlar) == 2


def test_koruma_imzayi_ve_ozellikleri_korur():
    def dosya_oku(yol: str) -> str:
        """Dosyayı okur."""
        return "x"
    dosya_oku.kendi_onayi = True
    k = KomutKaydi().sar(dosya_oku)
    assert k.__name__ == "dosya_oku" and k.__doc__ == "Dosyayı okur." and k.kendi_onayi is True
    assert arac_semasi(k)["function"]["parameters"]["required"] == ["yol"]


def test_hata_sonucu_saklanmaz_yeniden_denenir():
    kayit, cagri = KomutKaydi(), []

    def hava_durumu(sehir: str) -> str:
        """Hava."""
        cagri.append(sehir)
        return Hata("servise ulaşılamadı") if len(cagri) == 1 else "20 derece"
    h = kayit.sar(hava_durumu)
    assert isinstance(h("İzmir"), Hata) and h("İzmir") == "20 derece" and len(cagri) == 2


def test_red_cevabi_saklanir_onay_tekrar_sorulmaz():
    kayit, onay = KomutKaydi(), SahteOnay(False)
    sarili = kayit.sar(_riskli_araclar(onay, [])["uygulama_kapat"])
    assert sarili(ad="notepad") == RED_MESAJI and sarili(ad="notepad") == RED_MESAJI
    assert len(onay.sorulan) == 1


def test_ayni_anda_ayni_cagri_bir_kez_calisir():
    import threading
    kayit, cagri, basladi = KomutKaydi(), [], threading.Event()

    def alarm_kur(saat: str) -> str:
        """Alarm."""
        cagri.append(saat)
        basladi.set()
        time.sleep(0.1)
        return f"{saat} kuruldu"
    a = kayit.sar(alarm_kur)
    sonuclar = []
    t = threading.Thread(target=lambda: sonuclar.append(a("07:00")))
    t.start()
    basladi.wait(2)
    sonuclar.append(a("07:00"))
    t.join(2)
    assert cagri == ["07:00"] and sonuclar == ["07:00 kuruldu", "07:00 kuruldu"]


def test_ozet_bos_ise_groqa_ek_baglam_gitmez():
    b, post = _beyin([], mesaj("Merhaba"))
    y = Yonlendirici(klasik=lambda m: (_ for _ in ()).throw(gemini_429()), groq=b.sor, bekleme=Bekleme(10, Saat()),
                     komut_kaydi=KomutKaydi())
    y.calistir("selam")
    assert [m["role"] for m in post.istekler[0]["messages"]] == ["system", "user"]


def test_canli_oturumda_yeni_komut_kaydi_sifirlar():
    from lotus.canli import Canli
    c = object.__new__(Canli)
    sifirlandi = []
    c._yeni_komut = lambda: sifirlandi.append(1)
    c._sen, c.gecmis = ["alarm kur"], []
    c.arayuz = types.SimpleNamespace(mesaj=lambda *a: None)
    c.kapat_istendi = False
    c._sen_yaz()
    c._sen_yaz()  # boş: yeni komut değil
    assert sifirlandi == [1]


# ---------------------------------------------------------------- BEYIN ayarı


def test_beyin_groq_gemini_hic_denenmez_ve_hud_yazisi_gorunur():
    live, klasik, groq = Kayit("live", None), Kayit("klasik", "k"), Kayit("groq", "groq cevabı")
    hud = []
    y = Yonlendirici(live=live, klasik=klasik, groq=groq, bekleme=Bekleme(10, Saat()), yedek_goster=hud.append,
                     mod="groq")
    assert hud == [True]  # açılışta görünür
    for _ in range(3):
        assert y.calistir("x") == Sonuc("groq", "groq cevabı")
    assert (live.cagri, klasik.cagri, groq.cagri) == (0, 0, 3)
    assert hud == [True] and durum.yedek_aktif and durum.gemini_beklemede()


def test_beyin_groq_ama_anahtar_yoksa_gemini_kullanilir():
    bilgi = []
    live = Kayit("live", None)
    y = Yonlendirici(live=live, groq=None, bekleme=Bekleme(10, Saat()), bilgi=bilgi.append, mod="groq")
    assert y.mod == "otomatik" and y.calistir("x").yol == "live"
    assert any("anahtar" in m for m in bilgi)


def test_beyin_gemini_groq_hic_kullanilmaz():
    klasik, groq = Kayit("klasik", gemini_429()), Kayit("groq", "g")
    y = Yonlendirici(klasik=klasik, groq=groq, bekleme=Bekleme(10, Saat()), mod="gemini",
                     gemini_mesaji=lambda e: "gemini kotası")
    assert y.calistir("x") == Sonuc("hata", "gemini kotası") and groq.cagri == 0
    y.calistir("x")
    assert klasik.cagri == 2  # bekleme de başlamaz (Groq yok sayılır)


@pytest.mark.parametrize("deger, beklenen", [("otomatik", "otomatik"), ("GROQ", "groq"), ("gemini", "gemini"),
                                             ("saçma", "otomatik"), ("", "otomatik")])
def test_beyin_ayari_okunur(monkeypatch, deger, beklenen):
    monkeypatch.setattr(config, "BEYIN", deger)
    y = Yonlendirici(groq=Kayit("groq", "g"), bekleme=Bekleme(10, Saat()))
    assert y.mod == beklenen


# ---------------------------------------------------------------- 429: kısa bekleme ve tekrar deneme

from lotus.yedek import (BEKLEME_SINIRI_SN, YEDEK_ANA_MESAJI, YEDEK_KOTA_MESAJI, bekleme_suresi,  # noqa: E402
                         tahmini_jeton)


class Cevap429(Cevap):
    def __init__(self, mesaj_, basliklar=None):
        super().__init__(429, {"error": {"message": mesaj_, "type": "tokens"}})
        self.headers = basliklar or {}


TPM_429 = ("Rate limit reached for model `openai/gpt-oss-120b` in organization `org_x` service tier `on_demand` "
           "on tokens per minute (TPM): Limit 8000, Used 5270, Requested 3385. Please try again in 4.9125s.")
TPD_429 = ("Rate limit reached for model `openai/gpt-oss-120b` in organization `org_x` on tokens per day (TPD): "
           "Limit 200000, Used 199000, Requested 3000. Please try again in 7m12.5s.")
RPD_429 = "Rate limit reached ... on requests per day (RPD): Limit 1000, Used 1000. Please try again in 2.1s."


def _bekleyen_beyin(*cevaplar):
    uyunan = []
    post = SahteGroq(*cevaplar)
    b = GroqBeyin([_saat_araci([])], types.SimpleNamespace(ozet=lambda: ""), [], anahtar="gsk_test", post=post,
                  uyku=uyunan.append)
    return b, post, uyunan


@pytest.mark.parametrize("metin, beklenen", [
    (TPM_429, 4.9125), ("Please try again in 450ms.", 0.45), ("Please try again in 1m2.5s.", 62.5),
    (TPD_429, None), (RPD_429, None), ("bilinmeyen", None)])
def test_bekleme_suresi_okunur(metin, beklenen):
    assert bekleme_suresi(metin, {}) == (pytest.approx(beklenen) if beklenen is not None else None)


def test_bekleme_suresi_retry_after_basligindan():
    assert bekleme_suresi("Rate limit reached", {"retry-after": "3"}) == 3.0
    assert bekleme_suresi("Rate limit reached", {"retry-after": "abc"}) is None


def test_429_kisa_beklemeden_sonra_tekrar_deneyip_basarir():
    b, post, uyunan = _bekleyen_beyin(Cevap429(TPM_429), mesaj("Saat on."))
    assert b.sor("saat kaç") == "Saat on."
    assert len(uyunan) == 1 and 4.9 < uyunan[0] < 6  # yazılan süre kadar (biraz pay) beklendi
    assert len(post.istekler) == 2 and post.istekler[0] == post.istekler[1]  # aynı istek tekrarlandı


def test_429_retry_after_basligiyla_bekler():
    b, post, uyunan = _bekleyen_beyin(Cevap429("Rate limit reached", {"retry-after": "2"}), mesaj("Tamam."))
    assert b.sor("x") == "Tamam." and len(uyunan) == 1 and uyunan[0] >= 2


def test_429_ikinci_deneme_de_doluysa_mesaja_duser():
    b, post, uyunan = _bekleyen_beyin(Cevap429(TPM_429), Cevap429(TPM_429))
    with pytest.raises(YedekHatasi) as h:
        b.sor("x")
    assert h.value.tur == "kota" and len(uyunan) == 1 and len(post.istekler) == 2  # sadece bir kez beklenir


def test_429_uzun_beklemede_beklemeden_mesaja_duser():
    uzun = f"... tokens per minute (TPM): Limit 8000. Please try again in {BEKLEME_SINIRI_SN + 5}.2s."
    b, post, uyunan = _bekleyen_beyin(Cevap429(uzun))
    with pytest.raises(YedekHatasi) as h:
        b.sor("x")
    assert h.value.tur == "kota" and uyunan == [] and len(post.istekler) == 1


@pytest.mark.parametrize("gunluk", [TPD_429, RPD_429])
def test_gunluk_sinirda_bekleme_yapilmaz(gunluk):
    b, post, uyunan = _bekleyen_beyin(Cevap429(gunluk))
    with pytest.raises(YedekHatasi):
        b.sor("x")
    assert uyunan == [] and len(post.istekler) == 1


def test_beklerken_hud_dusunuyor_durumunda_kalir():
    """Bekleme Groq beyninin içinde olur; yönlendirici HUD durumunu değiştirmez (main 'düşünüyor' yapmıştır)."""
    durumlar = []
    hud = types.SimpleNamespace(durum=durumlar.append)
    hud.durum("dusunuyor")
    b, _, uyunan = _bekleyen_beyin(Cevap429(TPM_429), mesaj("Tamam."))
    y = Yonlendirici(groq=b.sor, bekleme=Bekleme(10, Saat()), mod="groq")
    assert y.calistir("x") == Sonuc("groq", "Tamam.")
    assert durumlar == ["dusunuyor"] and len(uyunan) == 1


# ---------------------------------------------------------------- mesajlar BEYIN moduna göre


def test_beyin_groq_modunda_kota_mesaji_ana_beyinden_bahsetmez():
    y = Yonlendirici(groq=Kayit("groq", YedekHatasi("kota", "429")), bekleme=Bekleme(10, Saat()), mod="groq")
    s = y.calistir("x")
    assert s.cevap == YEDEK_KOTA_MESAJI and "ana beyn" not in s.cevap


def test_otomatik_modda_gemini_ag_hatasi_groq_kota_bugunku_mesaj():
    y = Yonlendirici(klasik=Kayit("klasik", errors.ServerError(503, {"error": {"message": "x"}})),
                     groq=Kayit("groq", YedekHatasi("kota", "429")), bekleme=Bekleme(10, Saat()), mod="otomatik")
    assert y.calistir("x").cevap == YEDEK_ANA_MESAJI


def test_otomatik_modda_iki_kota_iki_beyin_mesaji():
    y = Yonlendirici(klasik=Kayit("klasik", gemini_429()), groq=Kayit("groq", YedekHatasi("kota", "429")),
                     bekleme=Bekleme(10, Saat()), mod="otomatik")
    assert y.calistir("x").cevap == KOTA_MESAJI


@pytest.mark.parametrize("hata, parca", [(YedekHatasi("ag", "x"), "İnternete"), (YedekHatasi("anahtar", "x"), "anahtar"),
                                         (YedekHatasi("diger", "x"), "Yedek beynime")])
def test_beyin_groq_modunda_diger_mesajlar(hata, parca):
    y = Yonlendirici(groq=Kayit("groq", hata), bekleme=Bekleme(10, Saat()), mod="groq")
    m = y.calistir("x").cevap
    assert parca in m and "iki beyn" not in m.lower()


# ---------------------------------------------------------------- istek boyutu sınırları


@pytest.fixture
def dolu_baglam(monkeypatch):
    """Gerçekçi ve dolu bağlam: uzun hafıza, uzun konuşma geçmişi, şakalı kişilik, 7 günlük özet, deprem talimatı."""
    from lotus.yetenekler import deprem
    from lotus.yetenekler.kisilik import Kisilik
    from lotus import uzun_hafiza
    hafiza = types.SimpleNamespace(
        kayitlar=[{"bilgi": f"Kullanıcı {i}. olarak uzun uzun anlatılan bir ilgi alanına sahip: " + "çok " * 30,
                   "tarih": "2026-12-01"} for i in range(40)],
        ozet=lambda: "uzun hafıza " * 400)
    gecmis = [("Sen" if i % 2 else "Lotus", "Bu çok uzun bir konuşma satırı " * 15) for i in range(40)]
    k = object.__new__(Kisilik)
    k.veri = {"mod": "esprili", "espri": 7, "sakalar": [f"şaka {i} " * 10 for i in range(15)]}
    u = object.__new__(uzun_hafiza.UzunHafiza)
    u.ozetler = {f"2026-12-0{i}": {"ozet": "Kullanıcı çok uzun bir gün geçirdi ve bunu anlattı. " * 8, "satir": 9}
                 for i in range(1, 8)}
    monkeypatch.setattr(durum, "ek_talimatlar", [k.talimat, u.talimat, deprem.talimat])
    return hafiza, gecmis


def _olcen_beyin(hafiza, gecmis, *cevaplar):
    post = SahteGroq(*cevaplar)
    return GroqBeyin(ARACLAR, hafiza, gecmis, anahtar="gsk_test", post=post, uyku=lambda s: None), post


def test_aracsiz_basit_istek_1500_jetonun_altinda(dolu_baglam):
    b, post = _olcen_beyin(*dolu_baglam, mesaj("Merhaba!"))
    b.sor("merhaba")
    govde = post.istekler[0]
    assert tahmini_jeton(govde) <= 1500, tahmini_jeton(govde)
    sistem = govde["messages"][0]["content"]
    assert "KİŞİLİĞİN" in sistem and "DEPREM" in sistem and "hassas" in sistem  # kişilik ve güvenlik kuralları
    assert "şaka 3" not in sistem  # uzun şaka listesi yok
    assert len(sistem) < 3000, len(sistem)


@pytest.mark.parametrize("komut", ["Fenerbahçe'nin son maçı kaç kaç bitti", "bilgisayarıma bakım yap",
                                   "Instagram sekmesini kapat", "yarın sabah 7'de alarm kur ve not al"])
def test_aracli_istekler_2500_jetonu_asmaz(dolu_baglam, komut):
    from lotus import kartlar  # noqa: F401
    uzun_sonuc = "Kaynak: " + "çok uzun bir haber metni " * 400
    sahte = lambda **k: uzun_sonuc  # noqa: E731
    b, post = _olcen_beyin(*dolu_baglam, *[mesaj(cagrilar=[("internette_ara", '{"soru": "x", "anahtar_kelimeler": "x"}')])
                                           for _ in range(5)], mesaj("Bitti."))
    b.araclar["internette_ara"] = sahte
    b.sor(komut)
    for govde in post.istekler:
        jeton = tahmini_jeton(govde)
        assert jeton <= (2500 if "tools" in govde else 1500), (komut, jeton, len(govde.get("tools", [])))
    araclar = [m["content"] for m in post.istekler[1]["messages"] if m["role"] == "tool"]
    assert len(araclar[0]) <= 1200  # araç sonucu kısaltıldı


def test_her_istegin_tahmini_jetonu_loglanir(dolu_baglam, caplog):
    import logging
    b, _ = _olcen_beyin(*dolu_baglam, mesaj("Merhaba!"))
    with caplog.at_level(logging.INFO, logger="lotus.groq"):
        b.sor("merhaba")
    assert any("tahmini" in r.getMessage() and "jeton" in r.getMessage() for r in caplog.records)
    assert b.son_tahminler and b.son_tahminler[0] <= 1500


def test_groqa_giden_arac_aciklamalari_kisa():
    b = GroqBeyin(ARACLAR, types.SimpleNamespace(ozet=lambda: ""), [], anahtar="gsk_test")
    assert max(len(s["function"]["description"]) for s in b.semalar.values()) <= 161
    assert len(b.sec("Instagram sekmesini kapat")) <= 8


def test_internet_sonucu_yedek_modda_kisaltilir(monkeypatch):
    from lotus import kartlar
    from lotus.yetenekler import internet
    monkeypatch.setattr(internet.genai, "Client", lambda *a, **k: None)
    monkeypatch.setattr(internet, "TAVILY_ANAHTARI", "")
    monkeypatch.setattr(internet, "haber_ara", lambda s: [(f"Uzun haber başlığı {i} " * 5, "Kaynak", "12.12", "https://a")
                                                         for i in range(8)])
    monkeypatch.setattr(internet, "vikipedi", lambda s, dil="tr": ("Madde", "Çok uzun Vikipedi özeti. " * 200, "https://v"))
    monkeypatch.setattr(kartlar, "_goster", lambda tur, veri: None)
    monkeypatch.setattr(durum, "yedek_aktif", True)
    ara = {f.__name__: f for f in internet.araclar()}["internette_ara"]
    sonuc = ara("Fenerbahçe'nin son maçı kaç kaç bitti?", "Fenerbahçe maç")
    assert len(sonuc) <= 1200 and "kaynaklara dayanarak" in sonuc
