"""Yeni sürüm bildirimi (lotus/guncelleme.py). Ağ hiç kullanılmaz: getir() taklit edilir; kayıt dosyası tmp_path'te."""
import logging
import re
import threading
from pathlib import Path

import pytest

from lotus import durum, guncelleme
from lotus.guncelleme import ARALIK, ERTELEME, GOSTERIM_ARASI, Guncelleme, Sonuc

KOK = Path(__file__).resolve().parent.parent

NOTLAR_111 = """### Yeni
- **Anlık duygular ve gözler:** Nilüferin ortasında artık küçük gözler var.
- **Her seferinde farklı:** Lotus duygulu cevaplarında hazır cümleleri tekrarlamaz.

### Düzeltmeler
- **Olumsuz sözler doğru anlaşılır:** "Seni sevmiyorum" artık sevgi sözü sanılmaz.
- **YouTube videosunu kapatma:** Lotus açtığı videoyu bulup kapatır.

### Kurulum
1. Aşağıdaki **Lotus-1.1.1.zip** dosyasını indir.

### Dosyanın resmî olduğunu doğrula
```
6CFE7472
```
"""


def yayin(etiket="v1.2.1", **ek):
    return {"tag_name": etiket, "draft": False, "prerelease": False, "body": NOTLAR_111,
            "html_url": "https://kotu.example/tuzak", **ek}


class Saat:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class SahteAg:
    def __init__(self, *cevaplar):
        self.cevaplar = list(cevaplar) or [(200, yayin())]
        self.istekler = []

    def __call__(self, adres):
        self.istekler.append(adres)
        c = self.cevaplar[min(len(self.istekler), len(self.cevaplar)) - 1]
        if isinstance(c, BaseException):
            raise c
        return c


@pytest.fixture
def kur(tmp_path):
    def _kur(*cevaplar, ayar=True, mevcut="1.1.1", sesli=True, saat=None):
        ag = SahteAg(*cevaplar)
        bildirimler, acilan = [], []
        ayar_kutusu = {"acik": ayar}
        g = Guncelleme(bildir=lambda s, sesli_: bildirimler.append((s, sesli_)), getir=ag, simdi=saat or Saat(),
                       ayar=lambda: ayar_kutusu["acik"], dosya=tmp_path / "guncelleme.json", mevcut=mevcut,
                       sesli_olabilir=lambda: sesli, ac=acilan.append)
        g.ag, g.bildirimler, g.acilan, g.ayar_kutusu = ag, bildirimler, acilan, ayar_kutusu
        return g
    return _kur


# ---------------------------------------------------------------- sürüm karşılaştırma

@pytest.mark.parametrize("etiket, mevcut, yeni", [
    ("v1.10.0", "1.9.0", True),
    ("v1.2.0", "1.1.1", True),
    ("v2.0.0", "1.99.99", True),
    ("v1.1.2", "1.1.1", True),
    ("v1.1.1", "1.1.1", False),   # eşit
    ("v1.1.0", "1.1.1", False),   # eski
    ("v1.9.0", "1.10.0", False),  # metin karşılaştırması değil, sayısal
    ("v1.2", "1.1.1", False),     # bozuk etiketler
    ("1.2.0x", "1.1.1", False),
    ("v1.2.0-beta", "1.1.1", False),
    ("", "1.1.1", False),
    (None, "1.1.1", False),
    ("v1.2.0", "bozuk", False),
])
def test_surum_karsilastirma(etiket, mevcut, yeni):
    assert guncelleme.daha_yeni_mi(etiket, mevcut) is yeni


def test_surum_sayilari():
    assert guncelleme.surum_sayilari("v1.10.3") == (1, 10, 3)
    assert guncelleme.surum_sayilari("1.2.0") == (1, 2, 0)
    assert guncelleme.surum_sayilari("v1.2.3\n") is None or guncelleme.surum_sayilari("v1.2.3\n") == (1, 2, 3)
    assert guncelleme.surum_sayilari("v1.2.3/../x") is None


# ---------------------------------------------------------------- kontrol

def test_yeni_surum_bulunur_ve_kart_gosterilir(kur):
    g = kur()
    s = g.kontrol_et()
    assert (s.durum, s.etiket, s.surum) == ("yeni", "v1.2.1", "1.2.1")
    assert g.ag.istekler == [guncelleme.API_ADRESI]
    assert g.bildir_gerekirse() is True
    (sonuc, sesli), = g.bildirimler
    assert sonuc.etiket == "v1.2.1" and sesli is True
    assert "Anlık duygular ve gözler" in sonuc.ozet


@pytest.mark.parametrize("ek", [{"draft": True}, {"prerelease": True}])
def test_taslak_ve_on_surum_yok_sayilir(kur, ek):
    g = kur((200, yayin("v9.0.0", **ek)))
    assert g.kontrol_et().durum == "guncel"
    assert g.bildir_gerekirse() is False and g.bildirimler == []


@pytest.mark.parametrize("etiket", ["v1.1.1", "v1.0.0"])
def test_esit_ya_da_eski_surumde_bildirim_yok(kur, etiket):
    g = kur((200, yayin(etiket)))
    assert g.kontrol_et().durum == "guncel"
    assert g.bildir_gerekirse() is False


def test_gunde_en_fazla_bir_istek(kur):
    saat = Saat()
    g = kur(saat=saat)
    assert g.kontrol_et().durum == "yeni"
    saat.t += 3600
    assert g.kontrol_et().durum == "bekle"
    saat.t += ARALIK - 3600 - 1
    assert g.kontrol_et().durum == "bekle"
    assert len(g.ag.istekler) == 1
    saat.t += 2
    assert g.kontrol_et().durum == "yeni"
    assert len(g.ag.istekler) == 2


def test_son_kontrol_zamani_dosyada_kalici(kur, tmp_path):
    saat = Saat()
    kur(saat=saat).kontrol_et()
    g2 = kur(saat=saat)  # Lotus yeniden açıldı
    assert g2.kontrol_et().durum == "bekle" and g2.ag.istekler == []


def test_sozlu_soru_gunluk_siniri_beklemez(kur):
    g = kur()
    g.kontrol_et()
    assert g.kontrol_et(zorla=True).durum == "yeni"
    assert len(g.ag.istekler) == 2


def test_ayar_kapaliyken_hic_istek_yok(kur):
    g = kur(ayar=False)
    assert g.kontrol_et().durum == "kapali"
    assert g.kontrol_et(zorla=True).durum == "kapali"
    assert g.bildir_gerekirse() is False
    (arac,) = g.araclar()
    assert "ayarlarda kapalı" in arac()
    assert g.ag.istekler == []


def test_ayar_sonradan_kapatilinca_kayitli_surum_de_bildirilmez(kur):
    g = kur()
    g.kontrol_et()
    g.ayar_kutusu["acik"] = False
    assert g.bildir_gerekirse() is False and g.bildirimler == []


@pytest.mark.parametrize("cevap", [
    OSError("ağ yok"),
    TimeoutError(),
    (403, None), (429, None), (500, None), (502, None), (404, None),
    (200, None),                        # bozuk JSON
    (200, ["liste"]),                   # beklenmeyen biçim
    (200, {"draft": False}),            # etiket yok
    (200, {"tag_name": "v1.2.0<script>"}),
    (200, {"tag_name": 120}),
])
def test_ag_ve_sunucu_hatalarinda_sessiz(kur, cevap, caplog):
    saat = Saat()
    g = kur(cevap, saat=saat)
    with caplog.at_level(logging.DEBUG):
        s = g.kontrol_et()
    assert s.durum == "hata" and g.bildir_gerekirse() is False and g.bildirimler == []
    kayitlar = [r for r in caplog.records if "Güncelleme" in r.getMessage()]
    assert len(kayitlar) == 1 and kayitlar[0].levelno <= logging.INFO  # tek satır, uyarı/hata değil
    assert "script" not in caplog.text and "liste" not in caplog.text
    assert g.kontrol_et().durum == "bekle"  # bir sonraki günü bekler
    saat.t += ARALIK + 1
    g.kontrol_et()
    assert len(g.ag.istekler) == 2


def test_hata_logu_durum_kodunu_yazar_icerigi_yazmaz(kur, caplog):
    g = kur((429, {"message": "gizli içerik"}))
    with caplog.at_level(logging.DEBUG):
        g.kontrol_et()
    assert "HTTP 429" in caplog.text and "gizli" not in caplog.text


# ---------------------------------------------------------------- bildirim, "daha sonra", "atla"

def test_ayni_surum_icin_tekrar_tekrar_durtmez_ve_bir_kez_soyler(kur):
    saat = Saat()
    g = kur(saat=saat)
    g.kontrol_et()
    assert g.bildir_gerekirse() is True
    assert g.bildir_gerekirse() is False  # aynı gün yeniden yok
    saat.t += GOSTERIM_ARASI + 1          # seçim yapılmadı: ertesi gün kart yeniden, ama sesli değil
    assert g.bildir_gerekirse() is True
    assert [sesli for _, sesli in g.bildirimler] == [True, False]


def test_daha_sonra_uc_gun_erteler(kur):
    saat = Saat()
    g = kur(saat=saat)
    g.kontrol_et()
    g.bildir_gerekirse()
    assert g.secim("v1.2.1", "sonra") is True
    saat.t += ERTELEME - 60
    assert g.bildir_gerekirse() is False
    saat.t += 120
    assert g.bildir_gerekirse() is True


def test_bu_surumu_atla_o_surum_icin_bir_daha_yok(kur):
    saat = Saat()
    g = kur(*[(200, yayin("v1.2.1"))] * 3, (200, yayin("v1.3.0")), saat=saat)
    g.kontrol_et()
    g.bildir_gerekirse()
    assert g.secim("v1.2.1", "atla") is True
    for _ in range(2):
        saat.t += 30 * 24 * 3600
        g.kontrol_et()
        assert g.bildir_gerekirse() is False
    saat.t += ARALIK + 1
    assert g.kontrol_et().etiket == "v1.3.0"  # daha yeni bir sürüm yine bildirilir
    assert g.bildir_gerekirse() is True


def test_gecersiz_secim_ve_etiket_reddedilir(kur):
    g = kur()
    assert g.secim("v1.2.1", "sil") is False
    assert g.secim("../../x", "atla") is False
    assert g.secim("v1.2.1); alert(1", "ac") is False
    assert g.acilan == []


def test_guncellendikten_sonra_eski_bulunan_bildirilmez(kur, tmp_path):
    g = kur()
    g.kontrol_et()
    g2 = kur(mevcut="1.2.1")  # kullanıcı 1.2.1'e geçti, dosyada hâlâ "bulunan: v1.2.1" var
    assert g2.bildir_gerekirse() is False


@pytest.mark.parametrize("oyun, ciddi", [(True, False), (False, True)])
def test_oyun_modunda_ve_deprem_kartinda_sesli_soylemez(monkeypatch, tmp_path, oyun, ciddi):
    from lotus.yetenekler import duygu
    monkeypatch.setattr(durum, "oyun_modu", oyun)
    monkeypatch.setattr(duygu, "ciddi_an_mi", lambda: ciddi)
    assert guncelleme.varsayilan_sesli_olabilir() is False
    kayit = []
    g = Guncelleme(bildir=lambda s, sesli: kayit.append(sesli), getir=SahteAg(), simdi=Saat(), ayar=lambda: True,
                   dosya=tmp_path / "g.json", mevcut="1.1.1")  # gerçek sesli_olabilir (oyun modu + ciddi an)
    g.kontrol_et()
    assert g.bildir_gerekirse() is True and kayit == [False]  # yalnız kart
    monkeypatch.setattr(durum, "oyun_modu", False)
    monkeypatch.setattr(duygu, "ciddi_an_mi", lambda: False)
    assert guncelleme.varsayilan_sesli_olabilir() is True


def test_sesli_soylenemeyince_sonraki_gosterimde_bir_kez_soyler(kur):
    saat = Saat()
    g = kur(saat=saat, sesli=False)
    g.kontrol_et()
    g.bildir_gerekirse()
    g._sesli_olabilir = lambda: True
    saat.t += GOSTERIM_ARASI + 1
    g.bildir_gerekirse()
    saat.t += GOSTERIM_ARASI + 1
    g.bildir_gerekirse()
    assert [s for _, s in g.bildirimler] == [False, True, False]


# ---------------------------------------------------------------- sayfa adresi

def test_sayfayi_ac_sabit_onek_ve_dogrulanmis_etiket(kur):
    g = kur()
    g.kontrol_et()
    assert g.secim("v1.2.1", "ac") is True
    assert g.acilan == ["https://github.com/emirwwc/Lotus/releases/tag/v1.2.1"]
    assert all("kotu.example" not in a for a in g.acilan)  # API'nin html_url'si kullanılmaz


@pytest.mark.parametrize("etiket", ["v1.2", "1.2.3", "v1.2.3/../../evil", "v1.2.3?x=1", "v1.2.3#a", "javascript:alert(1)",
                                    "v1.2.3\n", " v1.2.3", "", None, "https://kotu.example"])
def test_sayfa_adresi_bozuk_etiketi_reddeder(etiket):
    assert guncelleme.sayfa_adresi(etiket) is None


def test_sayfa_adresi_kaynakta_sabit():
    kaynak = (KOK / "lotus" / "guncelleme.py").read_text(encoding="utf-8")
    assert 'SAYFA_ONEKI = "https://github.com/emirwwc/Lotus/releases/tag/"' in kaynak
    assert "html_url" not in kaynak and '"url"' not in kaynak


# ---------------------------------------------------------------- düz metin özet

def test_ozet_madde_basliklarini_alir_kurulum_ve_hashi_almaz():
    o = guncelleme.duz_ozet(NOTLAR_111)
    assert o == ("Anlık duygular ve gözler · Her seferinde farklı · Olumsuz sözler doğru anlaşılır · "
                 "YouTube videosunu kapatma")


def test_ozet_html_ve_markdowni_temizler_ve_kisaltir():
    o = guncelleme.duz_ozet("<script>alert(1)</script><img src=x onerror=alert(2)> **Kalın** [bağ](https://x.y) `kod`\n"
                            + "uzun " * 200)
    assert "<" not in o and ">" not in o and "https://" not in o and "*" not in o and "`" not in o
    assert "Kalın" in o and "bağ" in o
    assert len(o) <= guncelleme.OZET_SINIRI and o.endswith("…")
    assert guncelleme.duz_ozet(None) == "" and guncelleme.duz_ozet(123) == "123"


def test_ozet_kontrol_karakterlerini_atar():
    assert "\x1b" not in guncelleme.duz_ozet("a\x1b[31mb‮")


# ---------------------------------------------------------------- HUD

@pytest.fixture(scope="module")
def html():
    return (KOK / "ui" / "index.html").read_text(encoding="utf-8")


def _kart_kodu(html):
    bas = html.index("  guncelleme(v) {")
    return html[bas:html.index("  sayac(v) {", bas)]


def test_hud_karti_duz_metin_ve_uc_dugme(html):
    k = _kart_kodu(html)
    for parca in ["Lotus ${String(v.surum || '')} çıktı", "Sayfayı aç", "Daha sonra", "Bu sürümü atla",
                  "guncelleme_secim(etiket, secim)", "sec('ac', false)", "sec('sonra', true)", "sec('atla', true)",
                  "String(v.ozet)", "d.remove()"]:
        assert parca in k, parca
    for yasak in ["innerHTML", "outerHTML", "insertAdjacentHTML", "href", "api().ac(", "html_url", "v.url"]:
        assert yasak not in k, yasak
    assert "innerHTML" not in html and "insertAdjacentHTML" not in html and "document.write" not in html


def test_hud_ayar_kutusu(html):
    assert '<input type="checkbox" id="kGuncelleme" checked> Yeni sürümleri kontrol et' in html
    assert "$('kGuncelleme').checked = !(bilgi && bilgi.guncelleme_kontrol === false);" in html
    assert "api().guncelleme_ayari($('kGuncelleme').checked)" in html


def test_api_ayar_ve_secim(tmp_path, monkeypatch):
    from lotus import arayuz
    monkeypatch.setattr(arayuz, "HUD_AYAR", tmp_path / "hud.json")
    assert guncelleme.ayar_acik() is True  # varsayılan açık
    api = arayuz.Api()
    assert api.guncelleme_secim("v1.2.1", "ac") is False  # servis bağlanmadan bir şey yapmaz
    api.guncelleme_ayari(False)
    assert guncelleme.ayar_acik() is False
    api.guncelleme_ayari(True)
    assert guncelleme.ayar_acik() is True

    class Sahte:
        def secim(self, etiket, secim):
            self.son = (etiket, secim)
            return True
    api._guncelleme = s = Sahte()
    assert api.guncelleme_secim("v1.2.1", "atla") is True and s.son == ("v1.2.1", "atla")


# ---------------------------------------------------------------- istek: yalnız sabit User-Agent

def test_istek_kimlik_icermez(monkeypatch):
    import httpx
    gelen = {}

    class Yanit:
        status_code = 200

        def json(self):
            return yayin()

    def sahte_get(adres, **kw):
        gelen.update(adres=adres, **kw)
        return Yanit()
    monkeypatch.setattr(httpx, "get", sahte_get)
    kod, govde = guncelleme._http_getir(guncelleme.API_ADRESI)
    assert kod == 200 and govde["tag_name"] == "v1.2.1"
    from lotus import surum
    assert gelen["adres"] == "https://api.github.com/repos/emirwwc/Lotus/releases/latest"
    assert gelen["headers"] == {"User-Agent": f"Lotus/{surum.SURUM}", "Accept": "application/vnd.github+json"}
    assert gelen["timeout"] == 5 and gelen["follow_redirects"] is False
    assert set(gelen) == {"adres", "headers", "timeout", "follow_redirects"}  # parametre, çerez, kimlik yok


def test_bozuk_json_yaniti(monkeypatch):
    import httpx

    class Yanit:
        status_code = 200

        def json(self):
            raise ValueError("bozuk")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: Yanit())
    assert guncelleme._http_getir(guncelleme.API_ADRESI) == (200, None)


# ---------------------------------------------------------------- sözlü soru aracı

@pytest.mark.parametrize("cevap, beklenen", [
    ((200, yayin("v1.2.1")), "Yeni sürüm var: Lotus 1.2.1 (kullandığın 1.1.1)"),
    ((200, yayin("v1.1.1")), "Lotus güncel"),
    (OSError(), "Şu an kontrol edemedim"),
    ((503, None), "Şu an kontrol edemedim"),
])
def test_sozlu_arac_durust_cevap(kur, cevap, beklenen):
    g = kur(cevap)
    (arac,) = g.araclar()
    sonuc = arac()
    assert beklenen in sonuc
    assert ("Kendiliğinden indirilmez" in sonuc) == beklenen.startswith("Yeni")
    if beklenen.startswith("Yeni"):
        assert g.bildirimler and g.bildirimler[0][1] is False  # kart var, ayrıca sesli bildirim yok


def test_arac_uc_beyinde_ve_deneme_modunda():
    import main
    from lotus import deneme_modu
    from tests.test_yedek import ARACLAR
    assert "guncelleme_kontrol" in {f.__name__ for f in ARACLAR}
    a = deneme_modu.Anlayici({})
    for soz in ["Lotus, güncelleme var mı?", "yeni sürüm çıktı mı", "Lotus güncel misin", "güncellemeleri kontrol et"]:
        assert a.anla(soz).ad == "guncelleme", soz
    assert a.anla("100 yen kaç lira").ad == "doviz"
    assert "guncelleme.araclar()" in (KOK / "main.py").read_text(encoding="utf-8")
    assert main.Guncelleme is Guncelleme


def test_deneme_modu_araci_cagirir():
    from lotus import deneme_modu
    a = deneme_modu.Anlayici({"guncelleme_kontrol": lambda: "Lotus güncel: kullandığın sürüm 1.1.1."})
    assert a.cevapla("güncelleme var mı") == "Lotus güncel: kullandığın sürüm 1.1.1."


def test_groq_guncelleme_sorusunda_araci_secer():
    from lotus import yedek
    from tests.test_yedek import ARACLAR
    y = yedek.GroqBeyin(ARACLAR, None, [], anahtar="gsk_test")
    adlar = [s["function"]["name"] for s in y.sec("Lotus güncelleme var mı")]
    assert "guncelleme_kontrol" in adlar


# ---------------------------------------------------------------- main bağlantısı

def test_main_sesli_bildirimi_yapay_zekasiz_ve_oyun_modunu_yeniden_kontrol_ederek_soyler():
    m = (KOK / "main.py").read_text(encoding="utf-8")
    isle = m[m.index("    def isle(komut) -> str:"):]
    blok = isle[:isle.index('            return "yok"') + 30]
    assert 'komut[0] == "guncelleme"' in blok and "guncelleme.varsayilan_sesli_olabilir()" in blok
    assert "agiz.soyle(komut[1])" in blok and "yon.calistir" not in blok
    assert 'kartlar.goster("guncelleme", etiket=sonuc.etiket, surum=sonuc.surum, ozet=sonuc.ozet)' in m
    assert "servis.guncelleme.basla()" in m


def test_arka_plan_ilk_gecikme_ve_durdurma(kur, monkeypatch):
    assert guncelleme.ILK_GECIKME == 30 and guncelleme.ZAMAN_ASIMI == 5
    monkeypatch.setattr(guncelleme, "ILK_GECIKME", 0)
    monkeypatch.setattr(guncelleme, "UYANMA", 3600)
    g = kur()
    t = threading.Thread(target=g._dongu, daemon=True)
    t.start()
    for _ in range(200):
        if g.bildirimler:
            break
        threading.Event().wait(0.01)
    g.durdur()
    t.join(2)
    assert not t.is_alive() and len(g.ag.istekler) == 1 and len(g.bildirimler) == 1


def test_dongu_istisnada_lotusu_bozmaz(kur, monkeypatch):
    monkeypatch.setattr(guncelleme, "ILK_GECIKME", 0)
    g = kur()
    g.kontrol_et = lambda: (_ for _ in ()).throw(RuntimeError("x"))
    t = threading.Thread(target=g._dongu, daemon=True)
    t.start()
    threading.Event().wait(0.1)
    g.durdur()
    t.join(2)
    assert not t.is_alive()


def test_kayit_dosyasi_kisisel_bilgi_tutmaz(kur, tmp_path):
    import json
    g = kur()
    g.kontrol_et()
    g.bildir_gerekirse()
    g.secim("v1.2.1", "sonra")
    d = json.loads((tmp_path / "guncelleme.json").read_text(encoding="utf-8"))
    assert set(d) <= {"son_kontrol", "bulunan", "atlanan", "ertele", "soylenen"}
    import getpass
    import os
    metin = json.dumps(d, ensure_ascii=False)
    adlar = {getpass.getuser(), Path(os.environ.get("USERPROFILE") or Path.home()).name} - {""}
    for ad in adlar:  # çalışan bilgisayarın kullanıcı adı (koda gömülü değil)
        assert ad.lower() not in metin.lower(), "kayıtta kullanıcı adı var"
    assert not re.search(r"Users|@", metin)


def test_sonuc_surum():
    assert Sonuc("yeni", "v1.2.1").surum == "1.2.1"


def test_200_disi_yanitin_govdesi_kullanilmaz(monkeypatch):
    import httpx

    class Yanit:
        status_code = 403

        def json(self):
            raise AssertionError("403 yanıtının gövdesi okunmamalı")
    monkeypatch.setattr(httpx, "get", lambda adres, **kw: Yanit())
    assert guncelleme._http_getir(guncelleme.API_ADRESI) == (403, None)


def test_arka_plan_dongusu_hatada_surer_ve_durdurulur(monkeypatch, tmp_path):
    """kontrol_et hata verse de döngü Lotus'u bozmaz, sonraki uyanışta yeniden dener; durdur() bitirir."""
    import threading
    monkeypatch.setattr(guncelleme, "ILK_GECIKME", 0)
    monkeypatch.setattr(guncelleme, "UYANMA", 0.01)
    g = Guncelleme(getir=SahteAg(), simdi=Saat(), ayar=lambda: True, dosya=tmp_path / "g.json")
    sayi = []
    iki_kez = threading.Event()

    def kontrol_et(*a, **k):
        sayi.append(1)
        if len(sayi) >= 2:
            iki_kez.set()
        raise RuntimeError("ağ yok")
    monkeypatch.setattr(g, "kontrol_et", kontrol_et)
    g.basla()
    assert iki_kez.wait(3)
    g.durdur()
    adet = len(sayi)
    import time
    time.sleep(0.1)
    assert len(sayi) <= adet + 1  # durdu


def test_durum_dosyasi_yazilamazsa_cokmez(tmp_path):
    g = Guncelleme(getir=SahteAg(), simdi=Saat(), ayar=lambda: True, dosya=tmp_path / "yok" / "alt" / "g.json")
    g._yaz({"son_kontrol": 1})  # klasör yok: sessizce geçer
    assert not (tmp_path / "yok").exists()
