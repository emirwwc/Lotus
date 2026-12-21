"""API anahtarlarının Credential Manager'a taşınması ve saklanması.

Gerçek Windows Credential Manager'a DOKUNULMAZ: depo bellekte sahte bir depodur (conftest: LOTUS_ANAHTAR_DEPOSU=bellek;
burada ayrıca her teste yeni bir sahte depo konur). Gerçek depo denemesi: paket/anahtar_deposu_dene.py (elle).
"""
import io
import json
import logging
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest

from lotus import anahtarlar, config, kurulum

GEMINI = "AIzaSy" + "G" * 33          # sahte, gerçek biçimde
GROQ = "gsk_" + "Q" * 48
TAVILY = "tvly-" + "T" * 28
KOK = Path(__file__).resolve().parent.parent


@pytest.fixture
def depo(monkeypatch, notr_klasor):
    """Yeni bir sahte depo + geçici .env; ortamda anahtar yok."""
    sahte = anahtarlar.BellekDeposu()
    monkeypatch.setattr(anahtarlar, "_depo", sahte)
    monkeypatch.setattr(anahtarlar, "_depo_kuruldu", True)
    monkeypatch.setattr(anahtarlar, "basarisiz", set())
    monkeypatch.setattr(anahtarlar, "bekleyen_uyarilar", [])
    ayar = notr_klasor / ".env"
    monkeypatch.setattr(anahtarlar, "AYAR_DOSYASI", ayar)
    monkeypatch.setattr(config, "AYAR_DOSYASI", ayar)
    for ad in anahtarlar.ADLAR:
        monkeypatch.delenv(ad, raising=False)
        monkeypatch.setattr(config, ad, "")
    sahte.ayar = ayar
    return sahte


ENV_ICERIK = (
    "# Lotus ayarları\n"
    "LOTUS_SES=tr-TR-EmelNeural\n"
    f"GEMINI_API_KEY={GEMINI}\n"
    "\n"
    "# hava durumu\n"
    "VARSAYILAN_SEHIR=İzmir\n"
    f"GROQ_API_KEY=\"{GROQ}\"\n"
    "TAVILY_API_KEY=\n"
    "KULAKLIK=1\n"
)


def _tum_cikti(*metinler) -> str:
    return "\n".join(str(m) for m in metinler)


def _sizmadi(metin):
    for k in (GEMINI, GROQ, TAVILY):
        assert k not in metin
        assert k[4:20] not in metin  # parçası da yok


# ---------------------------------------------------------------- taşıma


@pytest.mark.parametrize("satir_sonu, bom", [("\n", b""), ("\r\n", b""), ("\r\n", b"\xef\xbb\xbf")])
def test_tasima_basarili_env_de_anahtar_yok_yorum_var_digerleri_aynen(depo, satir_sonu, bom):
    depo.ayar.write_bytes(bom + ENV_ICERIK.replace("\n", satir_sonu).encode("utf-8"))
    sonuc = anahtarlar.tasi()
    assert sonuc == {"GEMINI_API_KEY": "tasindi", "GROQ_API_KEY": "tasindi"}  # boş Tavily satırına dokunulmaz
    assert depo.veri == {"Lotus/GEMINI_API_KEY": GEMINI, "Lotus/GROQ_API_KEY": GROQ}
    ham = depo.ayar.read_bytes()
    assert ham.startswith(bom) and (bom or not ham.startswith(b"\xef\xbb\xbf"))
    yeni = ham[len(bom):].decode("utf-8")
    _sizmadi(yeni)
    beklenen = (ENV_ICERIK
                .replace(f"GEMINI_API_KEY={GEMINI}", "# Anahtar Windows Credential Manager'da saklanıyor (Lotus/GEMINI_API_KEY)")
                .replace(f"GROQ_API_KEY=\"{GROQ}\"", "# Anahtar Windows Credential Manager'da saklanıyor (Lotus/GROQ_API_KEY)")
                .replace("\n", satir_sonu))
    assert yeni == beklenen  # diğer satırlar, yorumlar, sıra ve satır sonları aynen
    assert anahtarlar.kaynakli_oku("GEMINI_API_KEY") == (GEMINI, "depo")
    assert not list(depo.ayar.parent.glob(".env.*.tmp"))  # geçici dosya kalmadı
    assert anahtarlar.tasi() == {}  # ikinci açılışta taşınacak bir şey yok


class _YazamayanDepo(anahtarlar.BellekDeposu):
    def yaz(self, hedef_adi, deger):
        raise OSError("erişim engellendi")


class _BozukDepo(anahtarlar.BellekDeposu):
    """Yazar ama geri okunan değer farklı (doğrulama başarısız)."""

    def yaz(self, hedef_adi, deger):
        self.veri[hedef_adi] = deger[:-1]


class _HataMesajindaAnahtarDepo(anahtarlar.BellekDeposu):
    def yaz(self, hedef_adi, deger):
        raise anahtarlar.AnahtarHatasi(f"yazılamadı: {deger}")  # kötü niyetli/hatalı katman bile sızdıramasın


@pytest.mark.parametrize("depo_sinifi", [_YazamayanDepo, _BozukDepo, _HataMesajindaAnahtarDepo])
def test_yazma_ya_da_dogrulama_basarisiz_env_hic_degismez(depo, monkeypatch, caplog, depo_sinifi):
    bozuk = depo_sinifi()
    monkeypatch.setattr(anahtarlar, "_depo", bozuk)
    depo.ayar.write_bytes(ENV_ICERIK.encode("utf-8"))
    once = depo.ayar.read_bytes()
    with caplog.at_level(logging.INFO, logger="lotus.anahtarlar"):
        sonuc = anahtarlar.tasi()
    assert set(sonuc.values()) == {"basarisiz"}
    assert depo.ayar.read_bytes() == once  # .env'ye dokunulmadı
    # Lotus eskisi gibi .env'den çalışır (depodaki bozuk değeri kullanmaz)
    assert anahtarlar.kaynakli_oku("GEMINI_API_KEY") == (GEMINI, "dosya")
    assert anahtarlar.oku("GROQ_API_KEY") == GROQ
    uyarilar = _tum_cikti(*(r.getMessage() for r in caplog.records), *(m for _, m in anahtarlar.bekleyen_uyarilar))
    assert "taşınamadı" in uyarilar and "GEMINI_API_KEY" in uyarilar  # uyarı var...
    _sizmadi(uyarilar)  # ...ama anahtarın kendisi yok


def test_bir_anahtar_tasinip_digeri_tasinamazsa_sadece_tasinan_satir_degisir(depo, monkeypatch):
    class Secici(anahtarlar.BellekDeposu):
        def yaz(self, hedef_adi, deger):
            if "GROQ" in hedef_adi:
                raise OSError("x")
            super().yaz(hedef_adi, deger)
    monkeypatch.setattr(anahtarlar, "_depo", Secici())
    depo.ayar.write_text(ENV_ICERIK, encoding="utf-8")
    assert anahtarlar.tasi() == {"GEMINI_API_KEY": "tasindi", "GROQ_API_KEY": "basarisiz"}
    metin = depo.ayar.read_text(encoding="utf-8")
    assert GEMINI not in metin and f"GROQ_API_KEY=\"{GROQ}\"" in metin
    assert anahtarlar.kaynakli_oku("GROQ_API_KEY") == (GROQ, "dosya")


def test_env_yeniden_yazilirken_yarida_kesilirse_dosya_bozulmaz(depo, monkeypatch):
    depo.ayar.write_text(ENV_ICERIK, encoding="utf-8")
    once = depo.ayar.read_bytes()

    def kesik(*a, **k):
        raise OSError("disk dolu / yarıda kesildi")
    monkeypatch.setattr(anahtarlar.os, "replace", kesik)
    anahtarlar.tasi()  # hata Lotus'u durdurmaz
    assert depo.ayar.read_bytes() == once
    assert not list(depo.ayar.parent.glob(".env.*.tmp"))
    assert anahtarlar.oku("GEMINI_API_KEY") == GEMINI  # depoda doğrulanmış, okunabiliyor


def test_depo_yoksa_env_den_calisir(depo, monkeypatch):
    monkeypatch.setattr(anahtarlar, "_depo", None)
    depo.ayar.write_text(ENV_ICERIK, encoding="utf-8")
    once = depo.ayar.read_bytes()
    anahtarlar.tasi()
    assert depo.ayar.read_bytes() == once and anahtarlar.oku("GEMINI_API_KEY") == GEMINI


# ---------------------------------------------------------------- okuma sırası


def test_okuma_sirasi_ortam_sonra_depo_sonra_env(depo, monkeypatch):
    depo.ayar.write_text("GEMINI_API_KEY=dosyadaki-anahtar-1234\n", encoding="utf-8")
    assert anahtarlar.kaynakli_oku("GEMINI_API_KEY") == ("dosyadaki-anahtar-1234", "dosya")
    depo.yaz("Lotus/GEMINI_API_KEY", "depodaki-anahtar-5678")
    assert anahtarlar.kaynakli_oku("GEMINI_API_KEY") == ("depodaki-anahtar-5678", "depo")
    monkeypatch.setenv("GEMINI_API_KEY", " ortamdaki-anahtar-9012 ")
    assert anahtarlar.kaynakli_oku("GEMINI_API_KEY") == ("ortamdaki-anahtar-9012", "ortam")
    assert anahtarlar.kaynakli_oku("TAVILY_API_KEY") == ("", "")


def test_hedef_adi():
    assert anahtarlar.hedef("GEMINI_API_KEY") == "Lotus/GEMINI_API_KEY"


def _config_alt_surecte(kullanici: Path, ek_ortam=None) -> dict:
    """lotus.config'i ayrı bir süreçte (paket/.exe düzeninde, sahte depoyla) içe aktarır."""
    kod = ("import json, os; from lotus import config, anahtarlar; print(json.dumps({"
           "'gemini': config.GEMINI_API_KEY, 'groq': config.GROQ_API_KEY, 'tavily': config.TAVILY_API_KEY, "
           "'ortamda': [a for a in anahtarlar.ADLAR if a in os.environ], 'tasima': config.ANAHTAR_TASIMA, "
           "'dosya': str(config.AYAR_DOSYASI), 'depo': anahtarlar.depo().veri}))")
    ortam = {k: v for k, v in os.environ.items() if k not in anahtarlar.ADLAR}
    ortam.update(LOTUS_PAKET_TEST="1", LOTUS_KULLANICI_DIZINI=str(kullanici), LOTUS_ANAHTAR_DEPOSU="bellek",
                 PYTHONIOENCODING="utf-8", **(ek_ortam or {}))
    r = subprocess.run([sys.executable, "-c", kod], cwd=KOK, env=ortam, capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_ilk_acilista_kendiliginden_tasinir_exe_duzeninde(notr_klasor):
    """.exe'de ayar dosyası %APPDATA%\\Lotus\\.env: config içe aktarılınca taşıma kendiliğinden yapılır."""
    kullanici = notr_klasor / "Lotus"
    kullanici.mkdir()
    (kullanici / ".env").write_text(ENV_ICERIK, encoding="utf-8")
    s = _config_alt_surecte(kullanici)
    assert Path(s["dosya"]) == kullanici / ".env"
    assert s["gemini"] == GEMINI and s["groq"] == GROQ and s["tavily"] == ""
    assert s["tasima"] == {"GEMINI_API_KEY": "tasindi", "GROQ_API_KEY": "tasindi"}
    assert s["ortamda"] == []  # .env'deki anahtarlar ortam değişkenine (alt süreçlere) geçmedi
    metin = (kullanici / ".env").read_text(encoding="utf-8")
    _sizmadi(metin)
    assert "VARSAYILAN_SEHIR=İzmir" in metin and "Lotus/GEMINI_API_KEY" in metin


def test_yeni_kurulumun_ayar_dosyasinda_anahtar_satiri_yok(notr_klasor):
    kullanici = notr_klasor / "Yeni"
    s = _config_alt_surecte(kullanici)
    assert s["gemini"] == "" and s["tasima"] == {}
    metin = (kullanici / ".env").read_text(encoding="utf-8")
    assert not any(anahtarlar._satir_deseni(ad).match(satir) for ad in anahtarlar.ADLAR
                   for satir in metin.splitlines())
    assert "Credential Manager" in metin


def test_ortam_degiskeni_gelistirme_icin_hala_once_gelir(notr_klasor):
    kullanici = notr_klasor / "Gelistirme"
    s = _config_alt_surecte(kullanici, {"GEMINI_API_KEY": "gelistirme-anahtari-0000"})
    assert s["gemini"] == "gelistirme-anahtari-0000" and s["depo"] == {}


def test_kaynak_koddan_calisirken_proje_env_kullanilir():
    """Kaynak koddan (paket değil) çalışırken ayar dosyası proje klasöründeki .env'dir. (Bu test gerçek .env'yi
    AÇMAZ; sadece yolu hesaplar.)"""
    kaynak = (KOK / "lotus" / "config.py").read_text(encoding="utf-8")
    assert "KULLANICI = KOK" in kaynak and 'AYAR_DOSYASI = KULLANICI / ".env"' in kaynak
    assert "anahtarlar.baslat(AYAR_DOSYASI)" in kaynak


# ---------------------------------------------------------------- ayarlardan kaydetme ve silme


@pytest.fixture
def api(depo, monkeypatch):
    from lotus.arayuz import Api
    monkeypatch.setattr(kurulum, "anahtar_dene", lambda a: (True, "Anahtar çalışıyor."))
    monkeypatch.setattr(kurulum, "groq_anahtar_dene", lambda a: (True, "Yedek beyin anahtarı çalışıyor."))
    depo.ayar.write_text(config.AYAR_SABLONU, encoding="utf-8")
    return Api()


def test_ayarlardan_kaydetme_credential_managera_yazar_envye_yazmaz(api, depo):
    r = api.ayar_kaydet(f" {GEMINI} ", "Ankara", GROQ)
    assert r["ok"] is True
    assert depo.veri == {"Lotus/GEMINI_API_KEY": GEMINI, "Lotus/GROQ_API_KEY": GROQ}
    metin = depo.ayar.read_text(encoding="utf-8")
    _sizmadi(metin)
    assert "VARSAYILAN_SEHIR=Ankara" in metin
    assert config.GEMINI_API_KEY == GEMINI and config.GROQ_API_KEY == GROQ
    _sizmadi(json.dumps(r, ensure_ascii=False))


def test_ayarlar_kayitli_anahtari_gostermez_sadece_son_4_hane(api, depo):
    api.ayar_kaydet(GEMINI, "", GROQ)
    b = api.ayar_bilgisi()
    _sizmadi(json.dumps(b, ensure_ascii=False))
    assert b["gemini"] == {"var": True, "son4": GEMINI[-4:], "kaynak": "depo"}
    assert b["groq"]["son4"] == GROQ[-4:] and b["anahtar_var"] and b["groq_var"]


def test_ayarlardan_kaydedilince_envde_kalmis_eski_anahtar_satiri_kaldirilir(api, depo):
    """Taşıma daha önce başarısız olduysa anahtar .env'de kalmıştır; ayarlardan yeni anahtar girilince silinir."""
    depo.ayar.write_text(f"LOTUS_SES=x\nGEMINI_API_KEY=eski-anahtar-degeri-1234\nKULAKLIK=1\n", encoding="utf-8")
    anahtarlar.basarisiz.add("GEMINI_API_KEY")
    assert api.ayar_kaydet(GEMINI, "", "")["ok"]
    metin = depo.ayar.read_text(encoding="utf-8")
    assert "eski-anahtar" not in metin and metin.startswith("LOTUS_SES=x\n") and metin.endswith("KULAKLIK=1\n")
    assert anahtarlar.kaynakli_oku("GEMINI_API_KEY") == (GEMINI, "depo")


def test_ayarlardan_kaydetme_basarisizsa_hicbir_sey_degismez(api, depo, monkeypatch, caplog):
    monkeypatch.setattr(anahtarlar, "_depo", _HataMesajindaAnahtarDepo())
    once = depo.ayar.read_bytes()
    with caplog.at_level(logging.WARNING):
        r = api.ayar_kaydet(GEMINI, "Ankara", "")
    assert r["ok"] is False and "Credential Manager" in r["mesaj"]
    assert depo.ayar.read_bytes() == once and config.GEMINI_API_KEY == ""
    _sizmadi(_tum_cikti(json.dumps(r, ensure_ascii=False), *(x.getMessage() for x in caplog.records)))


def test_anahtari_sil(api, depo):
    api.ayar_kaydet(GEMINI, "", GROQ)
    r = api.anahtar_sil("groq")
    assert r == {"ok": True, "mesaj": "Anahtar silindi.", "yeniden": True}
    assert "Lotus/GROQ_API_KEY" not in depo.veri and "Lotus/GEMINI_API_KEY" in depo.veri
    assert config.GROQ_API_KEY == "" and api.ayar_bilgisi()["groq"]["var"] is False
    assert api.anahtar_sil("groq")["mesaj"] == "Kayıtlı bir anahtar yoktu."
    assert api.anahtar_sil("bilinmeyen")["ok"] is False


def test_anahtari_sil_envde_kalmis_satiri_da_siler(api, depo):
    depo.ayar.write_text(f"A=1\nGROQ_API_KEY={GROQ}\nB=2\n", encoding="utf-8")
    assert api.anahtar_sil("groq")["ok"]
    assert depo.ayar.read_text(encoding="utf-8") == "A=1\nB=2\n"
    assert anahtarlar.oku("GROQ_API_KEY") == ""


def test_ortam_degiskenindeki_anahtar_silinemez_ve_soylenir(api, depo, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", GROQ)
    r = api.anahtar_sil("groq")
    assert r["ok"] is False and "ortam değişkeni" in r["mesaj"]
    _sizmadi(r["mesaj"])


def test_hud_ayarlarinda_sil_dugmesi_ve_son_4_hane():
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    assert 'data-tur="gemini"' in html and 'data-tur="groq"' in html and "api().anahtar_sil(" in html
    assert "son 4 hanesi" in html and "Credential Manager" in html


# ---------------------------------------------------------------- sızıntı


def test_maskele_bilinen_ve_benzeyen_anahtarlari_gizler(depo):
    depo.yaz("Lotus/TAVILY_API_KEY", "ozel-bicimli-anahtar-99")
    anahtarlar.oku("TAVILY_API_KEY")  # okunan değer maskeleme listesine girer
    m = anahtarlar.maskele(f"hata: key={GEMINI} b={GROQ} c={TAVILY} d=ozel-bicimli-anahtar-99")
    _sizmadi(m)
    assert "ozel-bicimli" not in m and m.count(anahtarlar.GIZLI) == 4


def test_log_ve_traceback_maskelenir():
    anahtarlar._tani(GEMINI)
    akis = io.StringIO()
    isleyici = logging.StreamHandler(anahtarlar.MaskeliAkis(akis))
    isleyici.setFormatter(anahtarlar.MaskeliBicim("%(levelname)s %(message)s"))
    log = logging.getLogger("lotus.test_maske")
    log.addHandler(isleyici)
    log.propagate = False
    try:
        try:
            raise ValueError(f"istek başarısız: api_key={GEMINI}")
        except ValueError:
            log.exception("Gemini hatası %s", GROQ)
    finally:
        log.removeHandler(isleyici)
    cikti = akis.getvalue()
    assert "Gemini hatası" in cikti and "ValueError" in cikti
    _sizmadi(cikti)


def test_print_ve_hata_mesajlari_maskelenir(monkeypatch):
    """main.py stdout/stderr'i MaskeliAkis ile sarar: beyin'in print ettiği ham hata metni de gizlenir."""
    from lotus.beyin import hata_mesaji
    anahtarlar._tani(GEMINI)
    akis = io.StringIO()
    monkeypatch.setattr(sys, "stdout", anahtarlar.MaskeliAkis(akis))
    mesaj = hata_mesaji(RuntimeError(f"bağlantı koptu key={GEMINI}"))
    _sizmadi(mesaj + akis.getvalue())


def test_hud_a_giden_metin_maskelenir():
    from lotus.arayuz import HudArayuz
    anahtarlar._tani(GROQ)
    giden = []
    hud = object.__new__(HudArayuz)
    hud.pencere = types.SimpleNamespace(evaluate_js=giden.append)
    hud.hazir = types.SimpleNamespace(is_set=lambda: True)
    hud._js(f"lotus.bilgi({json.dumps('hata ' + GROQ)})")
    assert giden and anahtarlar.GIZLI in giden[0]
    _sizmadi(giden[0])


def test_main_cikti_ve_log_maskeli_kurulur():
    kaynak = (KOK / "main.py").read_text(encoding="utf-8")
    assert "anahtarlar.MaskeliAkis(sys.stdout)" in kaynak and "anahtarlar.MaskeliBicim(" in kaynak
    assert "anahtarlar.bekleyenleri_yaz()" in kaynak


def test_kodda_anahtar_degiskeni_loga_konsola_yazilmiyor():
    """Kaynak taraması: hiçbir print/log/HUD çağrısı anahtar değişkenini doğrudan kullanmıyor."""
    import re
    desen = re.compile(r"(print|logging\.\w+|_log\.\w+|log\.\w+|bilgi|_js)\(.*(config\.\w+_API_KEY|\{[^}]*API_KEY[^}]*\}|TAVILY_ANAHTARI|"
                       r"self\.anahtar\b|\{anahtar\}|\{deger\}|groq_anahtar\})")
    bulunan = []
    for dosya in [KOK / "main.py", *(KOK / "lotus").rglob("*.py")]:
        for no, satir in enumerate(dosya.read_text(encoding="utf-8").splitlines(), 1):
            if desen.search(satir):
                bulunan.append(f"{dosya.name}:{no}: {satir.strip()}")
    assert bulunan == []


def test_hata_siniflarinda_anahtar_yok(depo, monkeypatch):
    with pytest.raises(anahtarlar.AnahtarHatasi) as h:
        anahtarlar.yaz("GEMINI_API_KEY", "   ")
    with pytest.raises(anahtarlar.AnahtarHatasi) as h2:
        monkeypatch.setattr(anahtarlar, "_depo", _BozukDepo())
        anahtarlar.yaz("GEMINI_API_KEY", GEMINI)
    _sizmadi(str(h.value) + str(h2.value))


def test_derleme_betigi_anahtari_lotusla_ayni_sirayla_okur():
    """Taşımadan sonra .env'de anahtar yok: derle.ps1 pakette arayacağı anahtarı Credential Manager'dan da okumalı,
    config'i içe aktarmamalı (taşıma başlatmasın). gizlilik_kontrolu.ps1 aynen kalır."""
    derle = (KOK / "paket" / "derle.ps1").read_text(encoding="utf-8")
    assert "anahtarlar.oku('GEMINI_API_KEY')" in derle and "lotus import config" not in derle
    assert "gizlilik_kontrolu.ps1\") -Klasor dist\\Lotus -Anahtar $anahtar" in derle


def test_deneme_betigi_sadece_test_adi_kullanir_ve_configi_ice_aktarmaz():
    betik = (KOK / "paket" / "anahtar_deposu_dene.py").read_text(encoding="utf-8")
    assert 'f"{ONEK}TEST_' in betik and "from lotus import config" not in betik and ".sil(hedef)" in betik


# ---------------------------------------------------------------- hata yolları (1.3.0 kapsam çalışması)


class _OkumaHatasiDepo(anahtarlar.BellekDeposu):
    def oku(self, hedef_adi):
        raise anahtarlar.AnahtarHatasi(f"CredReadW başarısız; değer {GEMINI}")


def test_depo_okunamazsa_env_den_okunur_ve_uyari_maskeli(depo, monkeypatch, caplog):
    monkeypatch.setattr(anahtarlar, "_depo", _OkumaHatasiDepo())
    depo.ayar.write_text(f"GEMINI_API_KEY={GEMINI}\n", encoding="utf-8")
    assert anahtarlar.kaynakli_oku("GEMINI_API_KEY") == (GEMINI, "dosya")
    uyarilar = caplog.text + " ".join(m for _, m in anahtarlar.bekleyen_uyarilar)
    assert "Credential Manager'dan okunamadı" in uyarilar
    _sizmadi(uyarilar)


def test_logging_kurulmadan_once_uyarilar_bekler_sonra_sirayla_yazilir(depo, monkeypatch, caplog):
    kok = logging.getLogger()
    monkeypatch.setattr(kok, "handlers", [])
    anahtarlar._uyar(f"birinci {GROQ}")
    anahtarlar._uyar("ikinci", logging.INFO)
    assert [m for _, m in anahtarlar.bekleyen_uyarilar] == [f"birinci {anahtarlar.GIZLI}", "ikinci"]
    monkeypatch.setattr(kok, "handlers", [caplog.handler])
    with caplog.at_level(logging.INFO, logger="lotus.anahtarlar"):
        anahtarlar.bekleyenleri_yaz()
    assert anahtarlar.bekleyen_uyarilar == []
    assert [r.getMessage() for r in caplog.records][-2:] == [f"birinci {anahtarlar.GIZLI}", "ikinci"]


def test_tasima_coker_ise_lotus_acilir_ve_env_kullanilir(depo, monkeypatch):
    depo.ayar.write_text(f"GEMINI_API_KEY={GEMINI}\n", encoding="utf-8")
    monkeypatch.setattr(anahtarlar, "tasi", lambda dosya: (_ for _ in ()).throw(RuntimeError("beklenmedik")))
    assert anahtarlar.baslat(depo.ayar) == {}
    assert anahtarlar.basarisiz == set(anahtarlar.ADLAR)  # depoya gidilmez
    depo.veri["Lotus/GEMINI_API_KEY"] = "depodaki-eski-deger-123"
    assert anahtarlar.kaynakli_oku("GEMINI_API_KEY") == (GEMINI, "dosya")
    assert depo.ayar.read_text(encoding="utf-8") == f"GEMINI_API_KEY={GEMINI}\n"  # dokunulmadı


@pytest.mark.parametrize("ad, deger, depo_var, mesaj", [
    ("BASKA_ANAHTAR", "x" * 20, True, "bilinmeyen anahtar adı"),
    ("GEMINI_API_KEY", "   ", True, "boş anahtar"),
    ("GEMINI_API_KEY", GEMINI, False, "Credential Manager kullanılamıyor"),
])
def test_yaz_gecersiz_durumlar(depo, monkeypatch, ad, deger, depo_var, mesaj):
    if not depo_var:
        monkeypatch.setattr(anahtarlar, "_depo", None)
    with pytest.raises(anahtarlar.AnahtarHatasi, match=mesaj):
        anahtarlar.yaz(ad, deger)
    assert depo.veri == {}


def test_yaz_basarili_ama_env_temizlenemezse_depodaki_kullanilir(depo, monkeypatch, caplog):
    depo.ayar.write_text(f"GEMINI_API_KEY={GEMINI}\n", encoding="utf-8")
    monkeypatch.setattr(anahtarlar, "dosyadan_kaldir", lambda *a, **k: (_ for _ in ()).throw(PermissionError()))
    yeni = "AIzaSy" + "Y" * 33
    anahtarlar.yaz("GEMINI_API_KEY", yeni)
    assert depo.veri["Lotus/GEMINI_API_KEY"] == yeni
    assert anahtarlar.kaynakli_oku("GEMINI_API_KEY") == (yeni, "depo")  # .env'deki eski değer değil
    assert "kaldırılamadı" in caplog.text + str(anahtarlar.bekleyen_uyarilar)


def test_sil_env_silinemezse_depodan_yine_siler(depo, monkeypatch, caplog):
    depo.veri["Lotus/GROQ_API_KEY"] = GROQ
    monkeypatch.setattr(anahtarlar, "dosyadan_kaldir", lambda *a, **k: (_ for _ in ()).throw(PermissionError()))
    assert anahtarlar.sil("GROQ_API_KEY") is True and depo.veri == {}
    assert "silinemedi" in caplog.text + str(anahtarlar.bekleyen_uyarilar)


def test_bozuk_env_cokertmez(depo):
    depo.ayar.write_bytes(b"GEMINI_API_KEY=\xff\xfe bozuk\n")
    assert anahtarlar.dosya_degerleri() == {} or "GEMINI_API_KEY" in anahtarlar.dosya_degerleri()
    assert anahtarlar.tasi(depo.ayar) in ({}, {"GEMINI_API_KEY": "tasindi"})


def test_env_yoksa_bir_sey_yapilmaz(depo):
    assert anahtarlar.dosya_degerleri(depo.ayar) == {} and anahtarlar.tasi(depo.ayar) == {}
    assert anahtarlar.dosyadan_kaldir(["GEMINI_API_KEY"], depo.ayar) is False
    depo.ayar.write_text("LOTUS_SES=x\n", encoding="utf-8")
    assert anahtarlar.dosyadan_kaldir(["GEMINI_API_KEY"], depo.ayar) is False  # satır yok: dosya aynen
    assert depo.ayar.read_text(encoding="utf-8") == "LOTUS_SES=x\n"


def test_windows_deposu_acilamazsa_env_ile_devam(monkeypatch):
    """Credential Manager açılamazsa (advapi32 yok vb.) depo None olur, uyarı verilir; Lotus çökmez."""
    monkeypatch.setattr(anahtarlar, "_depo_kuruldu", False)
    monkeypatch.setattr(anahtarlar, "_depo", None)
    monkeypatch.setattr(anahtarlar, "bekleyen_uyarilar", [])
    monkeypatch.delenv("LOTUS_ANAHTAR_DEPOSU", raising=False)
    monkeypatch.setattr(anahtarlar.sys, "platform", "win32")
    monkeypatch.setattr(anahtarlar, "WindowsDeposu", lambda: (_ for _ in ()).throw(OSError("advapi32 yok")))
    monkeypatch.setattr(logging.getLogger(), "handlers", [])
    assert anahtarlar.depo() is None
    assert any("Credential Manager açılamadı" in m for _, m in anahtarlar.bekleyen_uyarilar)


def test_maskeli_akis_metin_disini_aynen_gecirir():
    class Akis:
        def __init__(self):
            self.yazilan = []
            self.encoding = "utf-8"

        def write(self, s):
            self.yazilan.append(s)
    a = Akis()
    m = anahtarlar.MaskeliAkis(a)
    m.write(f"x {GROQ}")
    m.write(b"bayt")
    assert a.yazilan == [f"x {anahtarlar.GIZLI}", b"bayt"] and m.encoding == "utf-8"
