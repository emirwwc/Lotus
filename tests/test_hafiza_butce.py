"""1.4.0 adım 4: modele giden hafıza bütçesi (Gemini ~3000 karakter, Groq 3000 sınırı), hafizada_ara aracı, risk
tablosu ve deneme modu uyumu. Yalnız geçici klasör; ağ ve gerçek model yok."""
import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from lotus import beyin, dis_icerik, durum
from lotus import hafiza as hm
from lotus import kalici
from lotus.hafiza import Hafiza


@pytest.fixture(autouse=True)
def dosya(tmp_path, monkeypatch):
    monkeypatch.setattr(hm, "DOSYA", tmp_path / "hafiza.json")
    monkeypatch.setattr(kalici, "_bildirici", None)
    monkeypatch.setattr(kalici, "_bekleyen", [])
    monkeypatch.setattr(kalici, "_bildirilen", set())
    monkeypatch.setattr(durum, "ek_talimatlar", [])
    return hm.DOSYA


def _kayit(i, bilgi, tur="bilgi", gun=None):
    gun = gun or (date(2025, 1, 1) + timedelta(days=i)).isoformat()  # i büyüdükçe daha yeni
    return {"id": f"id{i:05d}", "bilgi": bilgi, "tur": tur, "tarih": gun, "guncelleme": gun + "T10:00",
            "kaynak": "kullanici"}


def _hafiza(n, tercihler=()):
    """n bilgi (gerçekçi uzunlukta) + verilen tercihler (en eski tarihli: yine de hep görünmeli)."""
    h = Hafiza()
    h.kayitlar = [_kayit(100000 + j, t, "tercih", "2025-01-01") for j, t in enumerate(tercihler)]
    h.kayitlar += [_kayit(i, f"Kullanıcının {i}. notu: hafta sonları bisikletle uzun turlara çıkmayı sever")
                   for i in range(n)]
    return h


def _bolum(h, gecmis=()):
    return beyin.hafiza_bolumu(h, list(gecmis))


# ---------------------------------------------------------------- Gemini bütçesi


@pytest.mark.parametrize("n", [0, 10, 80, 200, 500])
def test_gemini_hafiza_bolumu_butceyi_asmaz(n):
    bolum = _bolum(_hafiza(n, ["Kısa cevap ver", "Bana Emir de"]))
    assert len(bolum) <= hm.BUTCE, len(bolum)
    assert "Kısa cevap ver" in bolum and "Bana Emir de" in bolum


def test_tercihlerin_tamami_her_zaman_gider():
    tercihler = [f"Tercih {i}: sabah konuşurken önce hava durumunu söyle" for i in range(25)]
    bolum = _bolum(_hafiza(500, tercihler))
    assert all(t in bolum for t in tercihler)
    assert bolum.index("Tercihleri (bunlara her zaman uy):") < bolum.index("Bilgiler:")


def test_butce_disinda_kalan_sayisi_ve_hafizada_ara_notu():
    h = _hafiza(500)
    bolum = _bolum(h)
    gosterilen = bolum.count("\n- ") + bolum.startswith("- ")
    disarida = 500 - gosterilen
    assert 0 < gosterilen < 500
    assert f"Burada gösterilmeyen {disarida} bilgi daha var" in bolum and "hafizada_ara" in bolum


def test_hepsi_sigarsa_not_yok():
    bolum = _bolum(_hafiza(5))
    assert "gösterilmeyen" not in bolum and bolum.count("bisikletle") == 5


def test_en_yeni_bilgiler_secilir():
    bolum = _bolum(_hafiza(500))
    assert "Kullanıcının 499. notu" in bolum and "Kullanıcının 0. notu" not in bolum
    h = _hafiza(0)
    h.kayitlar = [_kayit(i, f"Bilgi numarası {i} " + "x" * 120, gun=f"2026-01-01") for i in range(100)]
    for i, k in enumerate(h.kayitlar):
        k["guncelleme"] = f"2026-01-01T{i // 60:02d}:{i % 60:02d}"
    bolum = _bolum(h)
    assert "Bilgi numarası 99 " in bolum and "Bilgi numarası 0 " not in bolum


def test_son_konusmayla_ilgili_eski_bilgi_one_alinir():
    h = _hafiza(500)
    h.kayitlar.insert(0, _kayit(999999, "Kedisinin adı Pamuk, tekir bir kedi", gun="2024-03-03"))
    assert "Pamuk" not in _bolum(h)  # en eski: normalde bütçeye girmez
    assert "Pamuk" in _bolum(h, [("Sen", "kedim bugün çok yaramazdı"), ("Lotus", "Ne yaptı?")])


def test_sistem_metninde_bolum_ve_kural(monkeypatch):
    h = _hafiza(500, ["Kısa cevap ver"])
    metin = beyin.sistem_metni(h, [])
    assert _bolum(h) in metin
    assert "aklında olmayan bir şey sorulursa önce hafizada_ara kullan" in " ".join(metin.split())
    assert len(metin) < 13000  # önce 500 kayıtta 38 bin karakterdi


def test_eski_bicim_nesne_ozet_ile_calisir():
    eski = SimpleNamespace(ozet=lambda: "- Kedileri sever (2026-01-01)", kayitlar=[])
    assert beyin.hafiza_bolumu(eski, []) == "- Kedileri sever (2026-01-01)"
    assert "Kedileri sever" in beyin.sistem_metni(eski, [])


def test_tek_cok_uzun_kayit_butceyi_yutmaz():
    h = _hafiza(20, ["Uzun tercih " + "çok " * 400])
    h.kayitlar.append(_kayit(77777, "Uzun bilgi " + "çok " * 400, gun="2026-12-30"))
    bolum = _bolum(h)
    assert len(bolum) <= hm.BUTCE and bolum.count("bisikletle") >= 10


# ---------------------------------------------------------------- Groq


def _groq_kisa(h, gecmis=()):
    return beyin.sistem_metni_kisa(h, list(gecmis))


@pytest.mark.parametrize("n", [0, 80, 200, 500])
def test_groq_talimati_3000_altinda_ve_tercih_oncelikli(n):
    kisa = _groq_kisa(_hafiza(n, ["Kısa cevap ver", "Bana Emir de"]))
    assert len(kisa) < 3000, len(kisa)
    satir = next(s for s in kisa.splitlines() if s.startswith("Kullanıcı hakkında"))
    assert "Tercihler: " in satir and "Kısa cevap ver" in satir and "Bana Emir de" in satir
    assert "hafizada_ara" in satir
    if n:
        assert satir.index("Tercihler: ") < satir.index("Bilgiler: ")


def test_groq_en_yeni_bilgiler():
    kisa = _groq_kisa(_hafiza(200))
    assert "199. notu" in kisa
    assert "Kullanıcının 0. notu" not in kisa


def test_groq_200_kayitla_tam_istek_sinirlarda():
    from lotus.araclar import araclari_olustur
    from lotus.yedek import ARACSIZ_SINIR, GroqBeyin, tahmini_jeton

    from tests.test_yedek import SahteGroq, mesaj

    h = _hafiza(200, ["Kısa cevap ver"])
    post = SahteGroq(mesaj("Tamam."))
    araclar = araclari_olustur(h, None)
    b = GroqBeyin(araclar, h, [("Sen", "merhaba")] * 6, anahtar="gsk_test", post=post, uyku=lambda s: None)
    b.sor("merhaba")
    govde = post.istekler[0]
    assert tahmini_jeton(govde) <= ARACSIZ_SINIR
    assert len(govde["messages"][0]["content"]) < 3000


def test_groq_hatirliyor_musun_sorusunda_hafizada_ara_secilir():
    from lotus.araclar import araclari_olustur
    from lotus.yedek import GroqBeyin
    h = _hafiza(3)
    b = GroqBeyin(araclari_olustur(h, None), h, [], anahtar="gsk_test", post=lambda *a, **k: None)
    for soru in ["kedimin adını hatırlıyor musun", "en sevdiğim film neydi"]:
        adlar = [s["function"]["name"] for s in b.sec(soru)]
        assert "hafizada_ara" in adlar, (soru, adlar)


# ---------------------------------------------------------------- hafizada_ara


def _ara_araci(h):
    from lotus.araclar import araclari_olustur
    return {f.__name__: f for f in araclari_olustur(h, None)}["hafizada_ara"]


def test_hafizada_ara_butce_disindaki_kaydi_bulur():
    h = _hafiza(500)
    h.kayitlar.insert(0, _kayit(999999, "En sevdiği kitap Dune", gun="2024-03-03"))
    assert "Dune" not in _bolum(h)
    sonuc = _ara_araci(h)("en sevdiğim kitabı hatırlıyor musun")  # kitap / kitabı ünsüz yumuşaması
    assert "- [bilgi] En sevdiği kitap Dune (2024-03-03)" in sonuc


def test_hafizada_ara_tercihi_isaretler_ve_kok_eslesir():
    h = _hafiza(0)
    h.ekle("Kahveyi sütlü ve şekersiz içer")
    h.ekle("Bana Emir diye hitap et", tur="tercih")
    ara = _ara_araci(h)
    assert "[bilgi] Kahveyi sütlü" in ara("kahvemi nasıl içiyordum")
    assert "[tercih] Bana Emir diye hitap et" in ara("bana nasıl hitap edecektin")


def test_hafizada_ara_bulamazsa_durust():
    h = _hafiza(20)
    assert ara_sonuc_yok(_ara_araci(h)("annemin doğum günü"))
    assert ara_sonuc_yok(_ara_araci(h)(""))
    assert ara_sonuc_yok(_ara_araci(_hafiza(0))("ne biliyorsun"))


def ara_sonuc_yok(sonuc):
    return sonuc.startswith("Hafızada bununla ilgili bir kayıt yok")


def test_hafizada_ara_en_fazla_on_sonuc_en_iyi_once():
    h = _hafiza(50)
    h.kayitlar.append(_kayit(88888, "Bisikletle hafta sonu turu ve uzun yol", gun="2023-01-01"))
    satirlar = _ara_araci(h)("bisiklet uzun yol turu").splitlines()
    assert len(satirlar) == 10 and "uzun yol" in satirlar[0]


def test_hafizada_ara_risk_sinifi_ic_yok_ve_kirliyken_onaysiz():
    assert dis_icerik.sinif("hafizada_ara") == (dis_icerik.IC, dis_icerik.YOK)
    from lotus.araclar import araclari_olustur
    adlar = {f.__name__ for f in araclari_olustur(_hafiza(0), None)}
    assert "hafizada_ara" in adlar
    assert all(dis_icerik.sinif(a) for a in adlar)


def test_hafizada_ara_diske_yazmaz(dosya):
    h = Hafiza()
    h.ekle("Kedileri sever")
    once = dosya.read_bytes()
    _ara_araci(h)("kedi")
    assert dosya.read_bytes() == once


# ---------------------------------------------------------------- deneme modu


def _anlayici(h):
    from lotus.araclar import araclari_olustur
    from lotus.deneme_modu import Anlayici
    return Anlayici({f.__name__: f for f in araclari_olustur(h, None)})


def test_deneme_modu_hafizada_arar():
    h = _hafiza(0)
    h.ekle("Kedisinin adı Pamuk")
    a = _anlayici(h)
    assert a.cevapla("kedimin adını hatırlıyor musun") == "Hafızamda şunlar var: Kedisinin adı Pamuk."
    assert a.cevapla("annemin doğum gününü hatırlıyor musun") == "Hafızamda bununla ilgili bir şey bulamadım."


def test_deneme_modu_hatirlatici_komutlari_etkilenmez():
    a = _anlayici(_hafiza(0))
    assert a.anla("hatırlatıcıları listele").ad == "hatirlatici_listesi"
    assert a.anla("10 dakika sonra hatırlat").ad != "hafiza_ara"


def test_tercih_dosyasi_json_olarak_okunur(dosya):
    h = Hafiza()
    h.ekle("Kısa cevap ver", tur="tercih")
    assert json.loads(dosya.read_text(encoding="utf-8"))[0]["tur"] == "tercih"
