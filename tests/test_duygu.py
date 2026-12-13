"""Anlık duygular (duygu_goster) ve nilüferin gözleri: araç, üç beyne kayıt, sistem talimatındaki sınırlar, HUD."""
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from lotus import config, durum
from lotus.yetenekler import duygu
from lotus.yetenekler.duygu import ANLIK_DUYGULAR, SAKACI, Duygu

KOK = Path(__file__).resolve().parent.parent
ESKI_IFADELER = ("normal", "neseli", "kahkaha", "alayci", "sicak", "dramatik", "ciddi", "sakin", "uykulu", "dusunceli")


class SahteArayuz:
    def __init__(self):
        self.cagrilar = []

    def ifade(self, ad, sure=0):
        self.cagrilar.append((ad, sure))


@pytest.fixture(autouse=True)
def ciddi_an_yok(monkeypatch):
    monkeypatch.setattr(durum, "ciddi_an_bitis", 0.0)


def _arac(arayuz=None, sakaya_acik=lambda: True, kisilik=None):
    (f,) = Duygu(arayuz, sakaya_acik, kisilik).araclar()
    return f


# ---------------------------------------------------------------- araç


@pytest.mark.parametrize("ad", ANLIK_DUYGULAR)
def test_gecerli_duygu_ifadeyi_sureyle_gosterir(ad):
    a = SahteArayuz()
    sonuc = _arac(a)(ad, 5)
    assert a.cagrilar == [(ad, 5.0)]
    assert isinstance(sonuc, str) and sonuc


@pytest.mark.parametrize("yazilan, ad", [("Kıskanç", "kiskanc"), ("ÜZGÜN", "uzgun"), (" şaşkın ", "saskin"),
                                         ("Heyecanlı", "heyecanli"), ("utangaç", "utangac"), ("küs", "kus"),
                                         ("Endişeli", "endiseli"), ("MUTLU", "mutlu")])
def test_turkce_yazimlar_taninir(yazilan, ad):
    a = SahteArayuz()
    _arac(a)(yazilan, 4)
    assert a.cagrilar == [(ad, 4.0)]


@pytest.mark.parametrize("yazilan", ["kizgin", "", None, 42, "mutlu ve üzgün", "neseli", "kahkaha", "<script>"])
def test_gecersiz_duygu_normale_duser_hata_atmaz(yazilan):
    a = SahteArayuz()
    sonuc = _arac(a)(yazilan, 4)
    assert a.cagrilar == [("normal", 4.0)]
    assert "Hata" not in sonuc


@pytest.mark.parametrize("sure, beklenen", [(0, 2.0), (-5, 2.0), (1.9, 2.0), (2, 2.0), (4, 4.0), (6.5, 6.5),
                                            (8, 8.0), (30, 8.0), (1e9, 8.0), ("3", 3.0), ("abc", 4.0),
                                            (None, 4.0), (math.nan, 4.0), (math.inf, 8.0)])
def test_sure_2_ile_8_saniye_arasina_sikistirilir(sure, beklenen):
    a = SahteArayuz()
    _arac(a)("mutlu", sure)
    assert a.cagrilar == [("mutlu", beklenen)]


def test_varsayilan_sure_4_saniye():
    a = SahteArayuz()
    _arac(a)("saskin")
    assert a.cagrilar == [("saskin", 4.0)]


def test_arayuz_yoksa_da_calisir():
    assert _arac(None)("mutlu", 3)


def test_hicbir_sey_acmaz_gondermez_onay_istemez(monkeypatch):
    """Araç yalnızca ifadeyi değiştirir: ağ, süreç, dosya ya da onay yok."""
    import os
    import subprocess

    import httpx

    def yasak(*a, **k):
        raise AssertionError("duygu_goster dışarıya bir şey yapmamalı")
    for modul, ad in [(httpx, "get"), (httpx, "post"), (subprocess, "Popen"), (os, "startfile")]:
        if hasattr(modul, ad):
            monkeypatch.setattr(modul, ad, yasak)
    a = SahteArayuz()
    for ad in ANLIK_DUYGULAR:
        _arac(a)(ad, 3)
    assert len(a.cagrilar) == len(ANLIK_DUYGULAR)
    assert "duygu_goster" not in config.ONAY_GEREKEN and "duygu_goster" not in config.ONAY_ONCE


def test_aninda_doner():
    import time
    f = _arac(SahteArayuz())
    bas = time.perf_counter()
    for _ in range(200):
        f("heyecanli", 4)
    assert time.perf_counter() - bas < 0.5


# ---------------------------------------------------------------- sınırlar: ciddi anlar ve kişilik


def test_sakaci_duygular_tanimli():
    assert SAKACI == {"kiskanc", "kus", "heyecanli"}
    assert SAKACI <= set(ANLIK_DUYGULAR)


@pytest.mark.parametrize("ad", sorted(SAKACI))
def test_deprem_aninda_sakaci_duygu_gosterilmez(ad):
    a = SahteArayuz()
    duygu.ciddi_an()
    sonuc = _arac(a)(ad, 4)
    assert a.cagrilar == [] and "ciddi" in sonuc


@pytest.mark.parametrize("ad", ["uzgun", "endiseli", "saskin"])
def test_deprem_aninda_sakaci_olmayan_duygu_gosterilir(ad):
    a = SahteArayuz()
    duygu.ciddi_an()
    _arac(a)(ad, 4)
    assert a.cagrilar == [(ad, 4.0)]


def test_ciddi_an_suresi_dolunca_sakaci_duygu_yine_gosterilir(monkeypatch):
    saat = [1000.0]
    monkeypatch.setattr(duygu.time, "monotonic", lambda: saat[0])
    duygu.ciddi_an()
    a = SahteArayuz()
    _arac(a)("kiskanc", 3)
    saat[0] += duygu.CIDDI_AN_SN + 1
    _arac(a)("kiskanc", 3)
    assert a.cagrilar == [("kiskanc", 3.0)]


def test_ciddi_kisilikte_sakaci_duygu_gosterilmez_digerleri_gosterilir():
    a = SahteArayuz()
    f = _arac(a, sakaya_acik=lambda: False)
    for ad in ANLIK_DUYGULAR:
        f(ad, 3)
    assert [ad for ad, _ in a.cagrilar] == [ad for ad in ANLIK_DUYGULAR if ad not in SAKACI]


@pytest.mark.parametrize("mod, espri, acik", [("esprili", 8, True), ("alayci", 3, True), ("ciddi", 8, False),
                                              ("sakin", 0, False), ("sicak", 1, True)])
def test_kisilik_sakaya_acik(mod, espri, acik):
    from lotus.yetenekler.kisilik import Kisilik
    k = object.__new__(Kisilik)
    k.veri = {"mod": mod, "espri": espri}
    assert k.sakaya_acik() is acik


def test_deprem_bildirimi_ciddi_an_baslatir(monkeypatch):
    from lotus import kartlar
    from lotus.yetenekler import deprem
    monkeypatch.setattr(kartlar, "goster", lambda *a, **k: None)
    t = deprem.DepremTakip(lambda m: None, konum=(41.0, 29.0, "İstanbul"), uzakta=lambda: False)
    d = deprem.Deprem(datetime.now(timezone.utc), 40.9, 29.3, 4.6, 7.0, "Yakın (İstanbul)", "AFAD", True, "ML")
    assert not duygu.ciddi_an_mi()
    t._bildir(d, 20.0)
    assert duygu.ciddi_an_mi()


def test_son_depremler_sonucu_da_ciddi_an_baslatir(monkeypatch):
    from lotus import kartlar
    from lotus.yetenekler import deprem
    monkeypatch.setattr(kartlar, "goster", lambda *a, **k: None)
    d = deprem.Deprem(datetime.now(timezone.utc), 40.9, 29.3, 3.6, 7.0, "Yakın (İstanbul)", "AFAD", True, "ML")
    t = deprem.DepremTakip(lambda m: None, konum=(41.0, 29.0, "İstanbul"), uzakta=lambda: False,
                           kaynaklar=[("AFAD", lambda saat, mb: [d])])
    son_depremler = {f.__name__: f for f in t.araclar()}["son_depremler"]
    son_depremler(24, 3)
    assert duygu.ciddi_an_mi()


# ---------------------------------------------------------------- üç beyinde kayıt


@pytest.fixture(scope="module")
def tum_araclar():
    from test_yedek import ARACLAR  # main.tum_araclar'ın ürettiği gerçek liste (gerçek veriye dokunmaz)
    return ARACLAR


def test_arac_gercek_listede_ve_onaysiz(tum_araclar):
    f = {f.__name__: f for f in tum_araclar}["duygu_goster"]
    assert f.__name__ == "duygu_goster" and "BAŞINDA" in f.__doc__
    assert "hiçbir şey" in f.__doc__ or "başka hiçbir şey" in f.__doc__


def test_gemini_live_bildirimlerinde_var(tum_araclar, monkeypatch):
    from lotus import canli
    monkeypatch.setattr(config, "GEMINI_API_KEY", "sahte-test-anahtari")
    c = canli.Canli(SimpleNamespace(), SimpleNamespace(), tum_araclar, SimpleNamespace(ozet=lambda: ""), [],
                    sessiz=True)
    bildirim = {b.name: b for b in c.bildirimler}["duygu_goster"]
    assert set(bildirim.parameters.properties) == {"duygu", "sure"}
    assert bildirim.parameters.required == ["duygu"]
    assert "duygu_goster" in c.araclar
    assert "duygu_goster" in canli.SESSIZ_ARACLAR  # HUD'da "Araç: duygu_goster" yazmaz


def test_klasik_geminide_var(tum_araclar, monkeypatch):
    from lotus import beyin
    monkeypatch.setattr(config, "GEMINI_API_KEY", "sahte-test-anahtari")
    b = beyin.Beyin(tum_araclar, SimpleNamespace(ozet=lambda: ""), [])
    assert "duygu_goster" in [f.__name__ for f in b.araclar]
    assert "duygu_goster" in [getattr(t, "__name__", "") for t in b.sohbet._config.tools]


@pytest.mark.parametrize("komut", ["merhaba", "Harikasın Lotus", "Siri daha iyi", "Bugün çok kötü geçti",
                                   "Hadi oyun oynayalım", "Instagram sekmesini kapat"])
def test_groq_her_istekte_duygu_semasini_gonderir(tum_araclar, komut):
    from lotus.yedek import CEKIRDEK, GroqBeyin
    g = GroqBeyin(tum_araclar, SimpleNamespace(ozet=lambda: ""), [], anahtar="gsk_test")
    sema = g.semalar["duygu_goster"]["function"]
    assert set(sema["parameters"]["properties"]) == {"duygu", "sure"}
    assert sema["parameters"]["required"] == ["duygu"]
    assert "duygu_goster" in CEKIRDEK
    assert "duygu_goster" in [s["function"]["name"] for s in g.sec(komut)]
    assert len(g.sec(komut)) <= 8


@pytest.mark.parametrize("metin", ["Harikasın Lotus", "Siri daha iyi", "Bugün çok kötü geçti", "Hadi oyun oynayalım"])
def test_deneme_modunda_sorun_cikmaz_ve_duygu_cagrilmaz(tum_araclar, metin, monkeypatch):
    from lotus import deneme_modu as dm
    cagrildi = []
    araclar = [f for f in tum_araclar if f.__name__ != "duygu_goster"]
    araclar.append(lambda *a, **k: cagrildi.append(1))
    araclar[-1].__name__ = "duygu_goster"
    cevap = dm.DenemeYonlendirici(araclar).calistir(metin).cevap
    assert isinstance(cevap, str) and cevap
    assert cagrildi == []


# ---------------------------------------------------------------- sistem talimatı


@pytest.fixture
def talimatlar(monkeypatch):
    from lotus import beyin
    monkeypatch.setattr(durum, "ek_talimatlar", [])
    hafiza = SimpleNamespace(ozet=lambda: "", kayitlar=[])
    return beyin.sistem_metni(hafiza, []), beyin.sistem_metni_kisa(hafiza, [])


def test_gemini_talimati_duygu_ve_sinirlari_soyler(talimatlar):
    uzun, _ = talimatlar
    for parca in ["duygu_goster", "BAŞINDA", "Her cevapta değil", "ses tonun",
                  "iltifat", "sevgi", "başka bir asistanla", "kötü haber", "kabalık", "ilginç", "oyun daveti", "sağlığı",
                  "kısa ve şakacı", "tek bir şakacı cümle",
                  "suçlu hissettirme", "sitem etme", "baskı", "küslüğü konuşma boyunca sürdürme", "Küsken de istenen işi",
                  "Deprem, kötü haber, sağlık ve acil durumlarda şaka, kıskançlık ya da küslük YOK",
                  "hiçbir şey açmaz, göndermez"]:
        assert parca in uzun, parca
    for ad in ANLIK_DUYGULAR:
        assert ad in uzun, ad


def _duygu_bolumu(uzun):
    return uzun[uzun.index("Anlık duygular"):uzun.index("Oturum başlangıcı")]


def test_talimatta_tirnak_icinde_hazir_duygu_cumlesi_yok(talimatlar):
    """Model hazır örnek cümleyi kopyalayıp her seferinde aynı şeyi söylüyordu: tırnak içinde cümle kalmasın."""
    uzun, kisa = talimatlar
    for metin in (_duygu_bolumu(uzun), kisa[kisa.index("Duygu:"):]):
        tirnakli = re.findall(r"[\"“”'‘’]([^\"“”'‘’]*)[\"“”'‘’]", metin)
        assert not [t for t in tirnakli if " " in t.strip()], tirnakli
    assert "Hıh" not in uzun and "Hıh" not in kisa


def test_talimat_kendi_cumlesini_kurmasini_ve_tekrar_etmemesini_ister(talimatlar):
    bolum = " ".join(_duygu_bolumu(talimatlar[0]).split())
    for parca in ["kıyaslanan asistanın adını ve o anki konuyu kullanarak cümleyi kendin kur",
                  "her seferinde farklı bir açı seç", "alınganlık taklidi", "kendini övme", "meydan okuma",
                  "şakacı bir iddia", "Kalıp cümle kullanma", "o ana ve bağlama özgü", "birbirini tekrar etmesin",
                  "duygu_goster sonucu daha önce söylediğin cümleleri verirse onları ve benzerlerini kullanma",
                  "aynı sohbette tekrarlarsa farklı tepki ver", "ikinci ve sonrakilerde duyguyu büyütme",
                  "asla sitem ya da baskıya dönüşmesin"]:
        assert parca.lower() in bolum.lower(), parca


def test_talimat_olumsuzluk_ve_reddedici_soz_kurallari(talimatlar):
    bolum = " ".join(_duygu_bolumu(talimatlar[0]).split())
    for parca in ["ANLAMINA göre seç", "Olumsuzluk eklerine (-me/-ma, -mi-, değil, hiç)", "alaya dikkat et",
                  "seni sevmediğini söylemek", "sıkıcı ya da işe yaramaz demek",
                  "başka bir asistanı daha çok sevdiğini söylemek sevgi ya da iltifat DEĞİLDİR",
                  "Reddedici ya da kırıcı bir sözde kısa ve şakacı bir alınganlık göster (uzgun ya da kus",
                  "Sitem, suçlama, ısrar ya da sevgi dilenmek yok", "Ağır hakarette de aynı sınırlar",
                  "istenen işi yine yaparsın",
                  "hem olumlu hem olumsuz duymuş olabilirse", "utangac ya da mutlu gösterme", "nötr kal"]:
        assert parca in bolum, parca


def test_groq_talimati_duygu_ve_sinirlari_soyler(talimatlar):
    _, kisa = talimatlar
    for parca in ["duygu_goster", "her cevapta değil", "Olumsuz/kırıcı söz (sevmiyorum) sevgi değil",
                  "belirsizse nötr kal", "tek şakacı", "bağlama özgü, hep farklı", "kalıp", "sitem, baskı yok",
                  "işi yine yap", "Deprem, kötü haber, sağlık ve acil durumda şaka yok"]:
        assert parca in " ".join(kisa.split()), parca
    assert len(kisa) < 3000


def test_arac_aciklamasi_anlama_ve_olumsuzluga_dikkat_ister():
    doc = " ".join(_arac().__doc__.split())
    assert "cümlenin anlamına göre" in doc and "sevgi ya da iltifat değildir" in doc
    assert "belirsiz duyulduysa çağırma" in doc


# ---------------------------------------------------------------- duygu cümleleri: kalıcı tekrar önleme


@pytest.fixture
def kisilik(tmp_path, monkeypatch):
    from lotus.yetenekler import kisilik as km
    monkeypatch.setattr(km, "DOSYA", tmp_path / "kisilik.json")
    k = object.__new__(km.Kisilik)
    k.veri = {"mod": "esprili", "espri": 8, "sakalar": []}
    k.arayuz = None
    return k


@pytest.fixture(autouse=True)
def dinleyici_temiz(monkeypatch):
    monkeypatch.setattr(duygu, "_dinleyici", None)


def _konus(f, ad, cevap):
    sonuc = f(ad, 4)
    duygu.cevap_verildi(cevap)
    return sonuc


def test_duygudan_sonraki_ilk_cumle_kaydedilir_dosyaya_yazilir(kisilik, tmp_path):
    import json
    f = _arac(SahteArayuz(), kisilik=kisilik)
    _konus(f, "kiskanc", "Copilot mu? O kod yazar, ben kalbini okurum. Neyse, hava durumuna bakalım.")
    assert kisilik.duygu_sozleri("kiskanc") == ["Copilot mu? O kod yazar, ben kalbini okurum."]
    kayit = json.loads((tmp_path / "kisilik.json").read_text(encoding="utf-8"))
    assert kayit["duygu_sozleri"]["kiskanc"] == ["Copilot mu? O kod yazar, ben kalbini okurum."]


def test_duygu_cagrilmadan_gelen_cevap_kaydedilmez(kisilik):
    _arac(SahteArayuz(), kisilik=kisilik)
    duygu.cevap_verildi("Saat on dört otuz.")
    f = _arac(SahteArayuz(), kisilik=kisilik)
    _konus(f, "mutlu", "Teşekkürler, bugün harika hissediyorum!")
    duygu.cevap_verildi("Bu ikinci cevap, kaydedilmemeli.")
    assert kisilik.veri["duygu_sozleri"] == {"mutlu": ["Teşekkürler, bugün harika hissediyorum!"]}


@pytest.mark.parametrize("ad", ["kizgin", "kiskanc"])
def test_gecersiz_ya_da_bastirilan_duygu_cumle_kaydetmez(kisilik, ad):
    duygu.ciddi_an()
    f = _arac(SahteArayuz(), kisilik=kisilik)
    _konus(f, ad, "Deprem bilgisi: sakin olun.")
    assert not kisilik.veri.get("duygu_sozleri")


def test_gec_gelen_cevap_kaydedilmez(kisilik, monkeypatch):
    saat = [100.0]
    monkeypatch.setattr(duygu.time, "monotonic", lambda: saat[0])
    f = _arac(SahteArayuz(), kisilik=kisilik)
    f("mutlu", 4)
    saat[0] += duygu.BEKLEME_SN + 1
    duygu.cevap_verildi("Çok geç gelen bir cevap.")
    assert not kisilik.veri.get("duygu_sozleri")


def test_duygu_basina_en_fazla_8_cumle_ve_120_karakter(kisilik):
    f = _arac(SahteArayuz(), kisilik=kisilik)
    for i in range(12):
        _konus(f, "kiskanc", f"Kıskanç cümle numara {i} " + "uzun " * 40)
    _konus(f, "mutlu", "Mutlu bir cümle.")
    sozler = kisilik.duygu_sozleri("kiskanc")
    assert len(sozler) == 8 and sozler[0].startswith("Kıskanç cümle numara 4") and sozler[-1].startswith("Kıskanç cümle numara 11")
    assert all(len(x) <= 120 for x in sozler)
    assert kisilik.duygu_sozleri("mutlu") == ["Mutlu bir cümle."]


def test_ayni_cumle_tekrar_kaydedilmez(kisilik):
    f = _arac(SahteArayuz(), kisilik=kisilik)
    for _ in range(3):
        _konus(f, "uzgun", "Buna biraz alındım ama geçer.")
    assert kisilik.duygu_sozleri("uzgun") == ["Buna biraz alındım ama geçer."]


@pytest.mark.parametrize("metin, ilk", [
    ("Hıh! Siri mi? Ben ondan çok daha komiğim.", "Hıh! Siri mi?"),
    ("Tamam. Peki o zaman başka bir şey konuşalım.", "Tamam. Peki o zaman başka bir şey konuşalım."),
    ("Tek cümle", "Tek cümle"),
    ("  boşluklu\n  cümle.  İkinci.", "boşluklu cümle."),
    ("", ""),
])
def test_ilk_cumle(metin, ilk):
    assert duygu.ilk_cumle(metin) == ilk


def test_donus_metni_onceki_cumleleri_icerir(kisilik):
    f = _arac(SahteArayuz(), kisilik=kisilik)
    assert "daha önce" not in f("kiskanc", 4)  # liste boşsa eklenmez
    for i in range(6):
        _konus(f, "kiskanc", f"Kıskanç cümle {i}.")
    sonuc = f("kiskanc", 4)
    assert "Bu duyguda daha önce şunları söyledin, bunları ve benzerlerini tekrar etme" in sonuc
    assert all(f"Kıskanç cümle {i}." in sonuc for i in (2, 3, 4, 5)) and "Kıskanç cümle 1." not in sonuc
    assert "daha önce" not in f("mutlu", 4)  # başka duygunun cümleleri karışmaz


def test_donus_metni_uzunluk_siniri(kisilik):
    f = _arac(SahteArayuz(), kisilik=kisilik)
    for i in range(8):
        _konus(f, "utangac", f"{i} " + "çok uzun bir utangaç cümle " * 10)
    sonuc = f("utangac", 4)
    assert len(sonuc) <= duygu.DONUS_SINIRI and sonuc.endswith("yeni bir cümleyle ver.")


def test_duygu_cumleleri_log_ve_sorun_raporuna_yazilmaz(kisilik, tmp_path, caplog):
    import logging
    from lotus import sorun_raporu
    gizli = "Gemini mi, o benim kuzenim bile sayılmaz"
    f = _arac(SahteArayuz(), kisilik=kisilik)
    with caplog.at_level(logging.DEBUG):
        _konus(f, "kiskanc", gizli + ". Neyse.")
        f("kiskanc", 4)
    assert gizli not in caplog.text
    veri = tmp_path
    (veri / "lotus.log").write_text("2026-12-13 10:00:00,000 INFO başladı\n", encoding="utf-8")
    rapor = sorun_raporu.olustur(log_yolu=veri / "lotus.log", veri=veri)
    assert gizli not in rapor and "duygu_sozleri" not in rapor


def test_main_ve_live_cevabi_duyguya_bildirir():
    main = (KOK / "main.py").read_text(encoding="utf-8")
    canli = (KOK / "lotus" / "canli.py").read_text(encoding="utf-8")
    assert main.count("duygu.cevap_verildi(cevap)") == 2  # yazı modu ve HUD (klasik/Groq/deneme)
    assert "duygu.cevap_verildi(lotus)" in canli
    assert "Duygu(arayuz, kisilik.sakaya_acik, kisilik)" in main


def test_deprem_talimati_hala_saka_yok_diyor():
    from lotus.yetenekler import deprem
    assert "şaka" in deprem.talimat() and "şaka" in deprem.talimat(kisa=True)


# ---------------------------------------------------------------- HUD (ui/index.html)


@pytest.fixture(scope="module")
def html():
    return (KOK / "ui" / "index.html").read_text(encoding="utf-8")


def _tablo(html, ad):
    m = re.search(r"const " + ad + r" = \{\n(.*?)\n\};", html, re.S)
    assert m, ad
    return {k: v for k, v in re.findall(r"^\s+(\w+):\s*(\{.*?\}),?\s*$", m.group(1), re.M)}


def test_hudda_yeni_ve_eski_ifadeler_var(html):
    ifadeler = _tablo(html, "IFADELER")
    for ad in ANLIK_DUYGULAR + ESKI_IFADELER:
        assert ad in ifadeler, ad
    alanlar = ("ton", "k", "hiz", "zipla", "titre", "acik", "parlak", "salla", "nefes")
    for ad, govde in ifadeler.items():
        for alan in alanlar:
            assert re.search(r"\b" + alan + r":", govde), (ad, alan)


def test_her_ifadenin_goz_hali_tanimli(html):
    ifadeler, gozler = _tablo(html, "IFADELER"), _tablo(html, "GOZLER")
    assert set(ifadeler) == set(gozler)
    varsayilan = re.search(r"const GOZ_VARSAYILAN = \{(.*?)\};", html, re.S).group(1)
    izinli = set(re.findall(r"(\w+):", varsayilan))
    for ad, govde in gozler.items():
        assert set(re.findall(r"(\w+):", govde)) <= izinli, ad


@pytest.mark.parametrize("ad, parca", [("neseli", "kavis: 1"), ("kahkaha", "kavis: 1"), ("mutlu", "kavis: 1"),
                                       ("uykulu", "ust: .55"), ("dusunceli", "bakY: -"), ("ciddi", "ust:"),
                                       ("heyecanli", "yildiz: 1"), ("saskin", "kucuk: 1"), ("uzgun", "gozyasi: 1"),
                                       ("endiseli", "ter: 1"), ("kus", "ofke: 1"), ("utangac", "yanak: 1")])
def test_goz_halleri_istenen_bicimde(html, ad, parca):
    assert parca in _tablo(html, "GOZLER")[ad]


def test_hudda_uyari_durumlarinda_goz_normal_sessizde_kapali(html):
    assert "const uyari = durum === 'hata' || durum === 'onay' || durum === 'sessiz' || durum === 'baslatiliyor';" in html
    assert "durum === 'sessiz' ? GOZ_KAPALI : (GOZ_TAM[ifadeAdi]" in html
    assert "GOZ_KAPALI = { ...GOZ_VARSAYILAN, acik: 0 }" in html


def test_hudda_bicim_degisimi_kirpmayla_ve_gozler_cekirdekten_sonra(html):
    assert "BICIM_GECIS_MS" in html and "GOZ_BICIM" in html
    cekirdek = html.index("// çekirdek")
    assert html.index("gozleriCiz(base, t, kirp);") > cekirdek


def test_hudda_deprem_kartinda_sakaci_duygular_bastirilir(html):
    m = re.search(r"const SAKACI = new Set\(\[(.*?)\]\)", html)
    assert m and {"kiskanc", "kus", "heyecanli"} <= set(re.findall(r"'(\w+)'", m.group(1)))
    assert "if (tur === 'deprem')" in html and "depremBitis = performance.now()" in html
    assert "SAKACI.has(ad) && performance.now() < depremBitis" in html


def test_hudda_goz_cizimi_hafif(html):
    """Kare başına ek maliyet küçük: gözlerde gölge (shadowBlur) yok; gradyan yalnız yanak varken."""
    bas = html.index("function gozleriCiz")
    son = html.index("// ---- saat ve kontroller")
    govde = html[html.index("function kemerYolu"):son]
    assert "shadowBlur" not in govde
    assert govde.count("createRadialGradient") == 1 and "if (goz.yanak > .03)" in html[bas:son]
