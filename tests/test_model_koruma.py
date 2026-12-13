"""Model emekliliği koruması (lotus/model_koruma.py). İnternetsiz: sahte model listeleri, sahte hatalar.
Kayıt dosyası tmp_path'te; gerçek veri klasörüne dokunulmaz."""
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from google.genai import errors

from lotus import config, model_koruma as mk
from lotus.yedek import Bekleme, GroqBeyin, YedekHatasi, Yonlendirici, kota_hatasi_mi

KOK = Path(__file__).resolve().parent.parent


def gemini_hata(kod, mesaj, durum=None):
    return errors.ClientError(kod, {"error": {"code": kod, "message": mesaj, "status": durum}}, None)


def live_kapanis(kod, sebep):
    """google-genai Live, WebSocket kapanışını APIError(kod, sebep) olarak fırlatır (live.py _receive)."""
    try:
        errors.APIError.raise_error(kod, sebep, None)
    except errors.APIError as e:
        return e


# ---------------------------------------------------------------- 1) hata ayrımı


@pytest.mark.parametrize("hata", [
    gemini_hata(404, "models/gemini-3.5-flash-lite is not found for API version v1beta, or is not supported for "
                     "generateContent.", "NOT_FOUND"),
    gemini_hata(404, "The specified model was not found.", "model_not_found"),
    gemini_hata(400, "Model gemini-1.0-pro has been deprecated and is no longer available."),
    live_kapanis(1008, "models/gemini-3.8-live is not found for API version v1beta, or is not supported for "
                       "bidiGenerateContent"),
    live_kapanis(1008, "Unsupported model: models/gemini-old-live"),
    YedekHatasi("model", "404 The model `x` does not exist or you do not have access to it."),
])
def test_model_yok_hatalari(hata):
    assert mk.model_yok_hatasi_mi(hata) is True


@pytest.mark.parametrize("hata", [
    gemini_hata(429, "Resource has been exhausted (e.g. check quota).", "RESOURCE_EXHAUSTED"),
    gemini_hata(401, "API key not valid. Please pass a valid API key.", "UNAUTHENTICATED"),
    gemini_hata(403, "Permission denied: the model is not available to this project.", "PERMISSION_DENIED"),
    gemini_hata(400, "API key expired. Please renew the API key.", "INVALID_ARGUMENT"),
    live_kapanis(1011, "Quota exceeded for model gemini-3.8-live"),
    live_kapanis(1008, "Session closed due to client inactivity."),
    live_kapanis(1008, "API key not valid. Please pass a valid API key."),
    live_kapanis(1007, "Unsupported voice ID: Zephyr"),
    httpx.ConnectError("getaddrinfo failed"),
    TimeoutError("timed out"),
    ConnectionError("bağlantı koptu"),
    FileNotFoundError("dosya not found"),        # bir aracın hatası: model hatası değil
    RuntimeError("Live cevap vermedi"),
    YedekHatasi("kota", "429 Rate limit reached for model `openai/gpt-oss-120b`"),
    YedekHatasi("anahtar", "401 Invalid API Key"),
    YedekHatasi("ag", "ConnectError"),
])
def test_model_yok_olmayan_hatalar(hata):
    assert mk.model_yok_hatasi_mi(hata) is False


def test_kota_hatasi_model_hatasiyla_karismaz():
    h = gemini_hata(404, "models/x is not found", "NOT_FOUND")
    assert kota_hatasi_mi(h) is False and mk.model_yok_hatasi_mi(h) is True


def test_websockets_kapanisi_sarilmadan_gelirse():
    """Live hatası google-genai tarafından sarılmadan websockets.ConnectionClosedError olarak da gelebilir."""
    from websockets.exceptions import ConnectionClosedError
    from websockets.frames import Close
    e = ConnectionClosedError(Close(1008, "models/gemini-x-live is not found for API version v1beta"), None)
    assert mk.model_yok_hatasi_mi(e) is True
    e2 = ConnectionClosedError(Close(1008, "Session closed due to client inactivity."), None)
    assert mk.model_yok_hatasi_mi(e2) is False


def test_ses_hatasi_ayri():
    assert mk.ses_hatasi_mi(live_kapanis(1007, "Unsupported voice ID: Zephyr")) is True
    assert mk.ses_hatasi_mi(live_kapanis(1008, "models/x is not found")) is False


@pytest.mark.parametrize("kod, mesaj, tur", [
    (404, "The model `llama-old` does not exist or you do not have access to it.", "model"),
    (400, "The model `mixtral-8x7b-32768` has been decommissioned and is no longer supported.", "model"),
    (400, "tool call validation failed: parameters for tool x did not match schema", "diger"),
    (400, "`tools` is not supported with this model", "diger"),  # araç yok: model kapanmadı (aday elenir)
    (429, "Rate limit reached for model", "kota"),
    (498, "Flex tier capacity exceeded", "kota"),
    (401, "Invalid API Key", "anahtar"),
    (413, "Request too large", "boyut"),
    (500, "Internal server error", "diger"),
])
def test_groq_hata_turu(kod, mesaj, tur):
    assert mk.groq_hata_turu(kod, mesaj) == tur


class SahteCevap:
    def __init__(self, kod, govde):
        self.status_code, self._govde, self.headers = kod, govde, {}

    def json(self):
        return self._govde


def test_groq_beyin_model_hatasini_ayri_turle_firlatir():
    post = lambda *a, **k: SahteCevap(404, {"error": {"message": "The model `x` does not exist or you do not "  # noqa
                                                                 "have access to it.", "type": "invalid_request_error"}})
    g = GroqBeyin([], None, [], anahtar="test", model="x", post=post)
    with pytest.raises(YedekHatasi) as h:
        g._istek([{"role": "user", "content": "merhaba"}])
    assert h.value.tur == "model" and mk.model_yok_hatasi_mi(h.value)


def test_groq_modeli_ayarla_birlikte_degisir(monkeypatch):
    monkeypatch.setattr(config, "GROQ_MODEL", "eski-model")
    g = GroqBeyin([], None, [], anahtar="test")
    assert g.model == "eski-model"
    monkeypatch.setattr(config, "GROQ_MODEL", "yeni-model")  # koruma geçti
    assert g.model == "yeni-model"
    assert GroqBeyin([], None, [], anahtar="test", model="sabit").model == "sabit"


# ---------------------------------------------------------------- 2) seçim kuralı


GEMINI_LISTE = [
    {"ad": "gemini-3.5-flash-lite", "yontemler": ["generateContent", "countTokens"]},
    {"ad": "gemini-3.7-flash-lite", "yontemler": ["generateContent", "countTokens"]},
    {"ad": "gemini-3.6-flash-lite", "yontemler": ["generateContent"]},
    {"ad": "gemini-3.9-flash-lite-preview-11-2026", "yontemler": ["generateContent"]},
    {"ad": "gemini-3.8-flash", "yontemler": ["generateContent"]},
    {"ad": "gemini-3.9-pro", "yontemler": ["generateContent"]},
    {"ad": "gemini-3.9-flash-exp", "yontemler": ["generateContent"]},
    {"ad": "gemini-3.8-flash-tts", "yontemler": ["generateContent"]},
    {"ad": "gemini-embedding-002", "yontemler": ["embedContent"]},
    {"ad": "gemma-4-27b-it", "yontemler": ["generateContent"]},
    {"ad": "gemini-3.8-live", "yontemler": ["bidiGenerateContent"]},
    {"ad": "gemini-3.9-live", "yontemler": ["bidiGenerateContent"]},
    {"ad": "gemini-4.0-live-preview", "yontemler": ["bidiGenerateContent"]},
    {"ad": "gemini-3.9-flash-native-audio", "yontemler": ["bidiGenerateContent"]},
    {"ad": "gemini-3.9-transcribe-live", "yontemler": ["bidiGenerateContent"]},
    {"ad": "gemini-4-live-translate", "yontemler": ["bidiGenerateContent"]},
    {"ad": "gemini-3.5-transcribe", "yontemler": ["generateContent"]},
]


def test_ayni_aileden_en_yeni_surum_once():
    sira = mk.adaylari_sirala("klasik", "gemini-3.5-flash-lite", GEMINI_LISTE)
    assert sira[:2] == ["gemini-3.7-flash-lite", "gemini-3.6-flash-lite"]


def test_aile_yoksa_en_benzer_en_yeni_kararli_sonra_digerleri_deneme_en_sonda():
    liste = [m for m in GEMINI_LISTE if "flash-lite" not in m["ad"] or "preview" in m["ad"]]
    sira = mk.adaylari_sirala("klasik", "gemini-3.5-flash-lite", liste)
    assert sira[0] == "gemini-3.8-flash"  # "flash" ortak: pro'dan önce (ücretsiz kotası pro'dan geniş)
    assert sira.index("gemini-3.9-pro") < sira.index("gemini-3.9-flash-lite-preview-11-2026")
    assert sira[-2:] == ["gemini-3.9-flash-lite-preview-11-2026", "gemini-3.9-flash-exp"]  # deneme modelleri sonda


def test_klasik_icin_ses_goruntu_gomme_gemma_live_elenir():
    sira = mk.adaylari_sirala("klasik", "gemini-3.5-flash-lite", GEMINI_LISTE)
    assert not any(k in ad for ad in sira for k in ("tts", "embedding", "gemma", "live", "native-audio"))


def test_live_icin_sadece_bidi_destekleyenler():
    sira = mk.adaylari_sirala("live", "gemini-3.8-live", GEMINI_LISTE)
    assert sira == ["gemini-3.9-live", "gemini-3.9-flash-native-audio", "gemini-4.0-live-preview"]


def test_kapanan_model_ve_onceden_kapananlar_aday_olmaz():
    sira = mk.adaylari_sirala("klasik", "gemini-3.5-flash-lite", GEMINI_LISTE, haric=["gemini-3.7-flash-lite"])
    assert "gemini-3.5-flash-lite" not in sira and "gemini-3.7-flash-lite" not in sira


GROQ_LISTE = [
    {"ad": "openai/gpt-oss-120b", "aktif": True},
    {"ad": "openai/gpt-oss-20b", "aktif": True},
    {"ad": "openai/gpt-oss-240b", "aktif": False},  # listede ama aktif değil
    {"ad": "llama-3.3-70b-versatile", "aktif": True},
    {"ad": "llama-3.1-8b-instant", "aktif": True},
    {"ad": "meta-llama/llama-4-scout-17b-16e-instruct", "aktif": True},
    {"ad": "whisper-large-v3", "aktif": True},
    {"ad": "meta-llama/llama-guard-4-12b", "aktif": True},
    {"ad": "groq/compound", "aktif": True},
    {"ad": "qwen/qwen3-32b", "aktif": True},
]


def test_groq_ayni_sahip_ve_aile_once_ses_ve_koruma_modelleri_elenir():
    sira = mk.adaylari_sirala("groq", "openai/gpt-oss-120b", GROQ_LISTE)
    assert sira[0] == "openai/gpt-oss-20b"
    assert not any(k in ad for ad in sira for k in ("whisper", "guard", "compound", "240b"))
    sira2 = mk.adaylari_sirala("groq", "llama-3.1-70b-versatile", GROQ_LISTE)
    assert sira2[0] == "llama-3.3-70b-versatile"


def test_ayristir():
    a = mk.ayristir("gemini-2.5-flash-lite-preview-06-17")
    assert a["aile"] == "gemini-flash-lite" and a["surum"] == (2, 5) and a["ek"] == (6, 17) and a["deneme"]
    b = mk.ayristir("models/gemini-3.8-live")
    assert b["aile"] == "gemini-live" and b["surum"] == (3, 8) and not b["deneme"]
    c = mk.ayristir("qwen/qwen3-32b")
    assert c["sahip"] == "qwen" and c["aile"] == "qwen-32b" and c["surum"] == (3,)


# ---------------------------------------------------------------- koruma: yardımcılar


class Ortam:
    """Sahte sağlayıcılar: liste, doğrulama, uygulama ve HUD kayıtları."""

    def __init__(self, tmp_path, ayarlar=None, liste=None, gecenler=None, ses="Zephyr", saat=None):
        self.dosya = tmp_path / "veri" / "modeller.json"
        self.ayarlar = ayarlar or {"live": "gemini-3.8-live", "klasik": "gemini-3.5-flash-lite",
                                   "groq": "openai/gpt-oss-120b"}
        self.liste = {"gemini": liste if liste is not None else list(GEMINI_LISTE), "groq": list(GROQ_LISTE)}
        self.gecenler = gecenler  # None: hepsi geçer; set: sadece bunlar
        self.dogrulanan, self.uygulanan, self.bildirimler = [], [], []
        self.liste_cagri = 0
        self.ses_yok = set()  # bu modellerde Zephyr yok
        self.saat = saat or [1_000_000.0]
        self.ses = ses

    def _liste(self, ad):
        def f():
            self.liste_cagri += 1
            if isinstance(self.liste[ad], Exception):
                raise self.liste[ad]
            return self.liste[ad]
        return f

    def _dogrula(self, tur):
        def f(model, ses):
            self.dogrulanan.append((tur, model, ses))
            if self.gecenler is not None and model not in self.gecenler:
                raise gemini_hata(404, f"models/{model} is not found", "NOT_FOUND")
            if tur == "live" and ses and model in self.ses_yok:
                return ""
            return ses or ""
        return f

    def koruma(self):
        g = self._liste("gemini")
        return mk.ModelKoruma(self.dosya, self.ayarlar,
                              listele={"live": g, "klasik": g, "groq": self._liste("groq")},
                              dogrula={t: self._dogrula(t) for t in ("live", "klasik", "groq")},
                              uygula=lambda t, m, s: self.uygulanan.append((t, m, s)),
                              bilgi=self.bildirimler.append, ses=self.ses, saat=lambda: self.saat[0])


MODEL_YOK = gemini_hata(404, "models/gemini-3.5-flash-lite is not found for API version v1beta", "NOT_FOUND")


# ---------------------------------------------------------------- 3) doğrulama, kayıt, .env önceliği


def test_dogrulama_basarisizsa_siradaki_aday(tmp_path):
    o = Ortam(tmp_path, gecenler={"gemini-3.6-flash-lite"})
    k = o.koruma()
    assert k.yenile("klasik") == "gemini-3.6-flash-lite"
    assert [m for t, m, _ in o.dogrulanan] == ["gemini-3.7-flash-lite", "gemini-3.6-flash-lite"]
    assert k.etkin("klasik") == "gemini-3.6-flash-lite"
    assert o.uygulanan == [("klasik", "gemini-3.6-flash-lite", None)]


def test_en_fazla_bes_aday_denenir(tmp_path):
    o = Ortam(tmp_path, gecenler=set())
    o.koruma().yenile("klasik")
    assert len(o.dogrulanan) == mk.AZAMI_DENEME


def test_kayit_dosyasi_ve_yeniden_acilista_kullanilir(tmp_path):
    o = Ortam(tmp_path)
    o.koruma().yenile("klasik")
    kayit = json.loads(o.dosya.read_text(encoding="utf-8"))
    assert kayit["secim"]["klasik"]["model"] == "gemini-3.7-flash-lite"
    assert kayit["secim"]["klasik"]["eski"] == "gemini-3.5-flash-lite"
    # yeniden açılış: ağ yok, liste çağrılmaz, kayıt uygulanır
    o2 = Ortam(tmp_path)
    o2.liste["gemini"] = RuntimeError("ağ yok")
    k2 = o2.koruma()
    k2.baslangicta_uygula()
    assert k2.etkin("klasik") == "gemini-3.7-flash-lite"
    assert o2.uygulanan == [("klasik", "gemini-3.7-flash-lite", None)] and o2.liste_cagri == 0


def test_env_ayari_her_zaman_oncelikli(tmp_path):
    o = Ortam(tmp_path)
    o.koruma().yenile("klasik")
    # kullanıcı .env'de modeli kendisi değiştirdi: kayıt yok sayılır
    o2 = Ortam(tmp_path, ayarlar={"klasik": "gemini-3.8-flash"})
    k2 = o2.koruma()
    k2.baslangicta_uygula()
    assert k2.etkin("klasik") == "gemini-3.8-flash" and o2.uygulanan == []


def test_env_dosyasina_dokunulmaz(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("GEMINI_MODEL=gemini-3.5-flash-lite\n", encoding="utf-8")
    monkeypatch.setattr(config, "AYAR_DOSYASI", env)
    o = Ortam(tmp_path)
    o.koruma().yenile("klasik")
    assert env.read_text(encoding="utf-8") == "GEMINI_MODEL=gemini-3.5-flash-lite\n"
    assert o.dosya.parent == tmp_path / "veri"


def test_live_ses_yeni_modelde_yoksa_varsayilan(tmp_path):
    o = Ortam(tmp_path)
    o.ses_yok = {"gemini-3.9-live"}
    k = o.koruma()
    assert k.yenile("live") == "gemini-3.9-live"
    assert o.uygulanan == [("live", "gemini-3.9-live", "")]
    assert k.etkin_ses() == "" and "Zephyr sesi yeni modelde yok" in o.bildirimler[0]


def test_live_ses_varsa_korunur(tmp_path):
    o = Ortam(tmp_path)
    k = o.koruma()
    k.yenile("live")
    assert o.uygulanan == [("live", "gemini-3.9-live", "Zephyr")] and k.etkin_ses() == "Zephyr"


def test_ikinci_kapanista_onceki_kapananlar_atlanir(tmp_path):
    o = Ortam(tmp_path)
    k = o.koruma()
    k.yenile("klasik")  # 3.5 -> 3.7
    k.yenile("klasik")  # 3.7 de kapandı -> 3.6 ondan eski: önce en benzer yeni kararlı model (3.5 aday değil)
    assert k.etkin("klasik") == "gemini-3.8-flash"
    assert k.kayit["secim"]["klasik"]["eski"] == "gemini-3.5-flash-lite"  # .env'deki ayar hâlâ eşleşir


# ---------------------------------------------------------------- 4) HUD bildirimi bir kez


def test_hud_bildirimi_bir_kez(tmp_path):
    o = Ortam(tmp_path)
    o.koruma().yenile("klasik")
    assert o.bildirimler == ["Eski Gemini modelim kapanmış, yeni modele geçtim: gemini-3.7-flash-lite"]
    for _ in range(3):  # sonraki açılışlar
        o2 = Ortam(tmp_path)
        k2 = o2.koruma()
        k2.baslangicta_uygula()
        k2.acilis_kontrolu()
        assert o2.bildirimler == []


def test_gecis_loga_yazilir(tmp_path, caplog):
    import logging
    with caplog.at_level(logging.WARNING, logger="lotus.model"):
        Ortam(tmp_path).koruma().yenile("groq")
    assert any("yeni modele geçtim: openai/gpt-oss-20b" in r.getMessage()
               and "openai/gpt-oss-120b" in r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------- 5) model yoksa: çökme yok, günde bir


def test_hic_model_yoksa_cokmez_gunde_bir_yeniden_bakar(tmp_path):
    o = Ortam(tmp_path, gecenler=set())
    k = o.koruma()
    assert k.yenile("live") is None
    assert k.kullanilamaz("live") is True
    assert len(o.bildirimler) == 1 and "yenisini bulamadım" in o.bildirimler[0] and "klasik" in o.bildirimler[0]
    # aynı gün tekrar hata: yeniden aranmaz, yeni bildirim yok
    dogrulama = len(o.dogrulanan)
    assert k.model_hatasi("live", live_kapanis(1008, "models/gemini-3.8-live is not found"), arka_planda=False)
    assert len(o.dogrulanan) == dogrulama and len(o.bildirimler) == 1
    # ertesi gün: yeniden bakılır; artık bir aday geçiyor
    o.saat[0] += mk.YENIDEN_BAKMA + 1
    assert k.kullanilamaz("live") is False
    o.gecenler = {"gemini-3.9-live"}
    k.acilis_kontrolu()
    assert k.etkin("live") == "gemini-3.9-live" and not k.kullanilamaz("live")


def test_liste_alinamazsa_kapanmis_sayilmaz(tmp_path):
    o = Ortam(tmp_path)
    o.liste["gemini"] = httpx.ConnectError("ağ yok")
    k = o.koruma()
    assert k.yenile("klasik") is None
    assert k.kullanilamaz("klasik") is False and o.bildirimler == []


def test_dogrulayici_beklenmedik_hata_cokertmez(tmp_path):
    o = Ortam(tmp_path)
    k = o.koruma()
    k.listele["klasik"] = lambda: [{"ad": None}]  # bozuk liste
    assert k.yenile("klasik") is None  # istisna dışarı sızmaz


def test_model_hatasi_olmayan_hata_aramayi_baslatmaz(tmp_path):
    o = Ortam(tmp_path)
    k = o.koruma()
    assert k.model_hatasi("klasik", gemini_hata(429, "quota", "RESOURCE_EXHAUSTED"), arka_planda=False) is False
    assert o.liste_cagri == 0


def test_model_hatasi_arka_planda_arar(tmp_path):
    o = Ortam(tmp_path)
    k = o.koruma()
    assert k.model_hatasi("klasik", MODEL_YOK) is True
    for t in threading.enumerate():
        if t.name == "model-klasik":
            t.join(5)
    assert k.etkin("klasik") == "gemini-3.7-flash-lite"


class SahteKoruma:
    def __init__(self, olu=()):
        self.olu, self.hatalar = set(olu), []

    def kullanilamaz(self, tur):
        return tur in self.olu

    def model_hatasi(self, tur, e):
        self.hatalar.append(tur)
        return mk.model_yok_hatasi_mi(e)


def _live_kapandi(m):
    raise live_kapanis(1008, "models/gemini-3.8-live is not found for API version v1beta")


def test_yonlendirici_live_kapaninca_klasik_cevaplar_ve_arama_baslar():
    k = SahteKoruma()
    y = Yonlendirici(live=_live_kapandi, klasik=lambda m: "klasik cevap", groq=None, bekleme=Bekleme(10),
                     koruma=k)
    s = y.calistir("saat kaç")
    assert (s.yol, s.cevap) == ("klasik", "klasik cevap") and k.hatalar == ["live"]


def test_yonlendirici_kapanmis_live_hic_denenmez():
    cagri = []
    y = Yonlendirici(live=lambda m: cagri.append(m), klasik=lambda m: "klasik", groq=None, bekleme=Bekleme(10),
                     koruma=SahteKoruma(olu={"live"}))
    assert y.live_denenecek() is False
    assert y.calistir("merhaba").yol == "klasik" and cagri == []


def test_yonlendirici_gemini_kapanmissa_groq():
    y = Yonlendirici(live=None, klasik=lambda m: pytest.fail("denenmemeli"), groq=lambda m: "groq cevap",
                     bekleme=Bekleme(10), koruma=SahteKoruma(olu={"klasik"}))
    s = y.calistir("merhaba")
    assert (s.yol, s.cevap) == ("groq", "groq cevap")


def test_yonlendirici_hepsi_kapanmissa_anlasilir_mesaj():
    y = Yonlendirici(live=None, klasik=lambda m: "x", groq=lambda m: "y", bekleme=Bekleme(10),
                     koruma=SahteKoruma(olu={"klasik", "groq"}))
    s = y.calistir("merhaba")
    assert s.yol == "hata" and "modeli kapanmış" in s.cevap


def test_yonlendirici_groq_model_hatasi_korumaya_iletilir():
    k = SahteKoruma()

    def groq(m):
        raise YedekHatasi("model", "404 The model `x` does not exist")
    y = Yonlendirici(live=None, klasik=None, groq=groq, bekleme=Bekleme(10), koruma=k, mod="groq")
    assert y.calistir("merhaba").yol == "hata" and k.hatalar == ["groq"]


def test_koruma_hatasi_cevap_akisini_bozmaz():
    class Bozuk(SahteKoruma):
        def model_hatasi(self, tur, e):
            raise RuntimeError("koruma bozuk")
    y = Yonlendirici(live=_live_kapandi, klasik=lambda m: "klasik", groq=None, bekleme=Bekleme(10),
                     koruma=Bozuk())
    assert y.calistir("x").yol == "klasik"


# ---------------------------------------------------------------- 6) açılış kontrolü


def test_acilista_listede_olmayan_ve_dogrulanamayan_model_degistirilir(tmp_path):
    liste = [m for m in GEMINI_LISTE if m["ad"] != "gemini-3.5-flash-lite"]
    o = Ortam(tmp_path, liste=liste, gecenler={m["ad"] for m in liste} | {"openai/gpt-oss-120b"})
    k = o.koruma()
    k.acilis_kontrolu()
    assert k.etkin("klasik") == "gemini-3.7-flash-lite"
    assert k.etkin("live") == "gemini-3.8-live" and k.etkin("groq") == "openai/gpt-oss-120b"  # listede: dokunulmaz
    assert o.liste_cagri == 2  # Gemini listesi live ve klasik için bir kez alınır, Groq bir kez


def test_acilista_listede_yok_ama_calisiyorsa_dokunulmaz(tmp_path):
    """Takma ad (alias) gibi listede görünmeyen ama çalışan model: değiştirilmez."""
    liste = [m for m in GEMINI_LISTE if m["ad"] != "gemini-3.5-flash-lite"]
    o = Ortam(tmp_path, liste=liste)  # doğrulama geçer
    k = o.koruma()
    k.acilis_kontrolu()
    assert k.etkin("klasik") == "gemini-3.5-flash-lite" and o.bildirimler == []


def test_acilista_ag_yoksa_sessizce_gecer(tmp_path):
    o = Ortam(tmp_path)
    o.liste["gemini"] = o.liste["groq"] = httpx.ConnectError("ağ yok")
    k = o.koruma()
    k.acilis_kontrolu()
    assert o.bildirimler == [] and not o.dosya.exists()


def test_acilista_dogrulama_kota_hatasi_verirse_dokunulmaz(tmp_path):
    liste = [m for m in GEMINI_LISTE if m["ad"] != "gemini-3.5-flash-lite"]
    o = Ortam(tmp_path, liste=liste)
    k = o.koruma()
    k.dogrula["klasik"] = lambda m, s: (_ for _ in ()).throw(gemini_hata(429, "quota", "RESOURCE_EXHAUSTED"))
    k.acilis_kontrolu()
    assert k.etkin("klasik") == "gemini-3.5-flash-lite"


# ---------------------------------------------------------------- uygulama (config, Beyin, Canli)


def test_config_uygula(monkeypatch):
    for ad, deger in (("GEMINI_MODEL", "a"), ("ARAMA_MODEL", "a"), ("LIVE_MODEL", "l"), ("LIVE_SES", "Zephyr"),
                      ("GROQ_MODEL", "g")):
        monkeypatch.setattr(config, ad, deger)
    mk.config_uygula("klasik", "b")
    assert config.GEMINI_MODEL == "b" and config.ARAMA_MODEL == "b"
    mk.config_uygula("live", "l2", "")
    assert config.LIVE_MODEL == "l2" and config.LIVE_SES == ""
    mk.config_uygula("groq", "g2")
    assert config.GROQ_MODEL == "g2"


def test_arama_modeli_ayri_ayarlandiysa_dokunulmaz(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_MODEL", "a")
    monkeypatch.setattr(config, "ARAMA_MODEL", "ozel")
    mk.config_uygula("klasik", "b")
    assert config.ARAMA_MODEL == "ozel"


def test_beyin_model_degisince_sohbeti_yeni_modelle_kurar(monkeypatch):
    from lotus import beyin as bm
    kurulan = []

    class SahteSohbet:
        def get_history(self):
            return []

        def send_message(self, m):
            return SimpleNamespace(text="tamam")
    b = object.__new__(bm.Beyin)
    b.hafiza, b.gecmis, b.araclar = None, [], []
    b.client = SimpleNamespace(chats=SimpleNamespace(create=lambda model, config: kurulan.append(model) or
                                                     SahteSohbet()))
    monkeypatch.setattr(bm, "sistem_metni", lambda h, g: "")
    monkeypatch.setattr(config, "GEMINI_MODEL", "eski")
    b._yeni_sohbet()
    b.sor_ham("x")
    monkeypatch.setattr(config, "GEMINI_MODEL", "yeni")
    b.sor_ham("y")
    assert kurulan == ["eski", "yeni"]


def test_canli_ses_bossa_varsayilan_ses(monkeypatch):
    from lotus import canli
    c = object.__new__(canli.Canli)
    c.hafiza, c.gecmis, c.bildirimler = None, [], []
    monkeypatch.setattr(canli, "sistem_metni", lambda h, g: "")
    monkeypatch.setattr(config, "LIVE_SES", "")
    assert c._ayar().speech_config is None
    monkeypatch.setattr(config, "LIVE_SES", "Zephyr")
    assert c._ayar().speech_config.voice_config.prebuilt_voice_config.voice_name == "Zephyr"


def test_kur_anahtar_yoksa_kapsam_bos(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "VERI", tmp_path)
    k = mk.kur()
    assert k.ayarlar == {}
    k.acilis_kontrolu()  # hiçbir şey yapmaz, ağ yok
    assert not (tmp_path / "modeller.json").exists()


def test_main_korumayi_kurar():
    kaynak = (KOK / "main.py").read_text(encoding="utf-8")
    assert "koruma = model_koruma.kur(arayuz)" in kaynak and "koruma.baslangicta_uygula()" in kaynak
    assert 'target=koruma.acilis_kontrolu, daemon=True' in kaynak


# ---------------------------------------------------------------- gerçek sağlayıcı sarmalayıcıları (sahte ağ)


def test_groq_listesi_ve_dogrulama_sahte_ag():
    get = lambda *a, **k: SahteCevapR(200, {"data": [{"id": "openai/gpt-oss-120b", "active": True}]})  # noqa
    assert mk.groq_listesi("anahtar", get=get) == [{"ad": "openai/gpt-oss-120b", "aktif": True}]
    gonderilen = []

    def post(url, json=None, **k):
        gonderilen.append(json)
        return SahteCevapR(200, {"choices": [{"message": {"content": "tamam"}}]})
    mk.groq_dogrula("anahtar", "openai/gpt-oss-20b", post=post)
    assert gonderilen[0]["tools"] and gonderilen[0]["model"] == "openai/gpt-oss-20b"
    hatali = lambda *a, **k: SahteCevapR(400, {"error": {"message": "`tools` is not supported with this model"}})  # noqa
    with pytest.raises(YedekHatasi):
        mk.groq_dogrula("anahtar", "x", post=hatali)


class SahteCevapR(SahteCevap):
    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("x", request=None, response=None)


def test_gemini_listesi_sahte_istemci():
    modeller = [SimpleNamespace(name="models/gemini-3.8-live", supported_actions=["bidiGenerateContent"]),
                SimpleNamespace(name="models/gemini-3.5-flash-lite", supported_actions=None)]
    istemci = SimpleNamespace(models=SimpleNamespace(list=lambda: iter(modeller)))
    assert mk.gemini_listesi(istemci) == [{"ad": "gemini-3.8-live", "yontemler": ["bidiGenerateContent"]},
                                          {"ad": "gemini-3.5-flash-lite", "yontemler": []}]


# ---------------------------------------------------------------- belgeler


def test_readme_notu_ve_sss():
    readme = (KOK / "README.md").read_text(encoding="utf-8")
    assert "Lotus 'yeni modele geçtim' dedi, ne oldu?" in readme
    assert "modeller.json" in readme


def test_ayni_aileden_eski_surum_baska_kararli_modelden_sonra_takma_ad_once():
    """Gerçek listeden (2026-12): 3.5-flash-lite kapanırsa 3.1-flash-lite (daha eski) değil, önce ailenin
    -latest takma adı, sonra en benzer yeni kararlı model (3.8-flash) denenir."""
    liste = [{"ad": a, "yontemler": ["generateContent"]} for a in (
        "gemini-3.1-flash-lite", "gemini-2.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.8-flash",
        "gemini-3.6-flash", "gemini-2.5-pro", "gemini-3.1-flash-lite-preview")]
    sira = mk.adaylari_sirala("klasik", "gemini-3.5-flash-lite", liste)
    assert sira[0] == "gemini-flash-lite-latest"
    assert sira[1:3] == ["gemini-3.8-flash", "gemini-3.6-flash"]
    assert sira.index("gemini-2.5-pro") < sira.index("gemini-3.1-flash-lite") < sira.index("gemini-2.5-flash-lite")
    assert sira[-1] == "gemini-3.1-flash-lite-preview"


def test_live_yazi_dokme_ve_ceviri_modelleri_elenir():
    sira = mk.adaylari_sirala("live", "gemini-3.8-live", GEMINI_LISTE)
    assert not any(k in a for a in sira for k in ("transcribe", "translate"))
    assert "gemini-3.5-transcribe" not in mk.adaylari_sirala("klasik", "gemini-3.5-flash-lite", GEMINI_LISTE)
