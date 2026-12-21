"""1.4.0 hafıza veri modeli (lotus/hafiza.py): id/tur/tarih/guncelleme/kaynak, 1.3.0 kayıtlarının dönüşümü ve
hafiza.json.1.3.bak, tekrar engeli, çelişen tercih, eski sürüm uyumluluğu. Yalnız geçici klasör kullanılır."""
import importlib.util
import json
from pathlib import Path

import pytest

from lotus import hafiza as hm
from lotus import kalici
from lotus.hafiza import Hafiza

KOK = Path(__file__).resolve().parent


@pytest.fixture(autouse=True)
def dosya(tmp_path, monkeypatch):
    monkeypatch.setattr(hm, "DOSYA", tmp_path / "hafiza.json")
    monkeypatch.setattr(kalici, "_bildirici", None)
    monkeypatch.setattr(kalici, "_bekleyen", [])
    monkeypatch.setattr(kalici, "_bildirilen", set())
    return hm.DOSYA


def _disk(yol=None):
    return json.loads((yol or hm.DOSYA).read_text(encoding="utf-8"))


def _eski_yedek():
    return hm.DOSYA.with_name("hafiza.json.1.3.bak")


ESKI = [{"bilgi": "Kedisinin adı Pamuk", "tarih": "2026-11-02", "kaynak": "kullanici"},
        {"bilgi": "Kahveyi sütlü sever", "tarih": "2026-11-05"},
        {"bilgi": "Okunan sayfadan: X", "tarih": "2026-12-01", "kaynak": "onayli_dis"}]


# ---------------------------------------------------------------- dönüşüm ve .1.3.bak


def test_eski_kayitlar_donusturulur_ve_id_kalici(dosya):
    dosya.write_text(json.dumps(ESKI, ensure_ascii=False), encoding="utf-8")
    h = Hafiza()
    assert [k["bilgi"] for k in h.kayitlar] == [k["bilgi"] for k in ESKI]
    assert all(k["tur"] == "bilgi" for k in h.kayitlar)
    assert [k["kaynak"] for k in h.kayitlar] == ["kullanici", "kullanici", "onayli_dis"]
    assert [k["tarih"] for k in h.kayitlar] == ["2026-11-02", "2026-11-05", "2026-12-01"]
    assert [k["guncelleme"] for k in h.kayitlar] == [k["tarih"] for k in h.kayitlar]
    idler = [k["id"] for k in h.kayitlar]
    assert len(set(idler)) == 3 and all(len(i) == 12 for i in idler)
    assert [k["id"] for k in Hafiza().kayitlar] == idler  # yeniden açınca aynı id'ler (dönüşüm diske yazıldı)


def test_1_3_yedegi_bir_kez_ve_eski_icerikle(dosya):
    dosya.write_text(json.dumps(ESKI, ensure_ascii=False), encoding="utf-8")
    h = Hafiza()
    assert _disk(_eski_yedek()) == ESKI  # dönüşümden önceki hal aynen
    h.ekle("Çay sever")
    Hafiza().ekle("Erken kalkar")
    assert _disk(_eski_yedek()) == ESKI  # sonraki yazımlar dokunmaz
    _eski_yedek().write_text(json.dumps([{"bilgi": "elle konmuş yedek", "tarih": "x"}]), encoding="utf-8")
    eklenmis = _disk() + [{"bilgi": "Eski sürümden eklendi", "tarih": "2026-12-20"}]  # 1.3.0'a dönülüp eklenmiş
    dosya.write_text(json.dumps(eklenmis, ensure_ascii=False), encoding="utf-8")
    Hafiza()
    assert _disk(_eski_yedek()) == [{"bilgi": "elle konmuş yedek", "tarih": "x"}]  # yalnız yoksa bırakılır


def test_yeni_kurulumda_1_3_yedegi_olusmaz(dosya):
    h = Hafiza()
    h.ekle("Kedileri sever")
    Hafiza().ekle("Çay sever")
    assert not _eski_yedek().exists()


def test_bozuk_kayit_atlanir_digerleri_kalir(dosya):
    dosya.write_text(json.dumps([{"bilgi": "iyi", "tarih": "2026-01-01"}, "metin", {"tarih": "x"}, {"bilgi": ""}]),
                     encoding="utf-8")
    assert [k["bilgi"] for k in Hafiza().kayitlar] == ["iyi"]


def test_silinen_bilgi_1_3_yedeginden_de_silinir(dosya):
    dosya.write_text(json.dumps(ESKI, ensure_ascii=False), encoding="utf-8")
    h = Hafiza()
    assert h.sil("Pamuk") == 1
    assert "Pamuk" not in _eski_yedek().read_text(encoding="utf-8")
    assert len(_disk(_eski_yedek())) == 2 and "Pamuk" not in dosya.read_text(encoding="utf-8")


# ---------------------------------------------------------------- tekrar engeli


@pytest.mark.parametrize("tekrar", ["Kedisinin adı Pamuk", "kedisinin adı pamuk.", "  KEDİSİNİN ADI PAMUK!  ",
                                    "Kedisinin  adı, Pamuk"])
def test_ayni_bilgi_tekrar_kaydedilmez_guncelleme_yenilenir(dosya, tekrar):
    h = Hafiza()
    h.ekle("Kedisinin adı Pamuk")
    h.kayitlar[0]["guncelleme"] = "2026-01-01T09:00"
    assert h.ekle(tekrar) is True and h.son_islem == "guncellendi"
    assert len(h.kayitlar) == 1 and h.kayitlar[0]["guncelleme"] > "2026-01-01T09:00"
    assert h.kayitlar[0]["bilgi"] == "Kedisinin adı Pamuk" and len(_disk()) == 1


def test_arac_tekrar_ve_degisikligi_soyler(dosya):
    from lotus.araclar import araclari_olustur
    h = Hafiza()
    a = {f.__name__: f for f in araclari_olustur(h, None)}
    kaydet = a["hafizaya_kaydet"]
    assert kaydet("Kahveyi sütlü sever") == "Kaydedildi."
    assert kaydet("kahveyi sütlü sever") == "Bu zaten hafızadaydı; tarihini yeniledim."
    assert kaydet("Kısa cevap ver", "tercih", "") == "Kaydedildi."
    sonuc = kaydet("Bana uzun ve ayrıntılı anlat", "Tercih", "")
    assert sonuc.startswith("Kaydedildi; aynı konudaki önceki tercihin yerine geçti") and "Kısa cevap ver" in sonuc
    assert kaydet("Spor haberlerini sever", "bilmem-ne", "") == "Kaydedildi."
    assert h.kayitlar[-1]["tur"] == "bilgi"  # geçersiz tur -> bilgi


# ---------------------------------------------------------------- çelişen tercih: en yenisi kalır, eskisi silinir


@pytest.mark.parametrize("eski, yeni", [
    ("Kısa cevap ver", "Bana uzun uzun anlat"),
    ("Cevapların kısa olsun", "Detaylı açıkla"),
    ("Bana Emir de", "Bana Emo diye seslen"),
    ("Adım Ayşe, öyle hitap et", "Bana hocam diye hitap et"),
])
def test_celisen_tercihte_en_yenisi_kalir(dosya, eski, yeni):
    h = Hafiza()
    h.ekle(eski, tur="tercih")
    h.ekle("Kedisinin adı Pamuk")  # bilgiler etkilenmez
    assert h.ekle(yeni, tur="tercih") and h.son_islem == "degistirildi" and h.son_silinen == [eski]
    assert [k["bilgi"] for k in h.tercihler()] == [yeni]
    assert [k["bilgi"] for k in h.bilgiler()] == ["Kedisinin adı Pamuk"]
    for yol in (dosya, kalici.yedek_yolu(dosya)):  # vazgeçilen tercih yedekte de yok
        assert eski not in yol.read_text(encoding="utf-8")


def test_modelin_verdigi_konuyla_celiski(dosya):
    h = Hafiza()
    h.ekle("Caz sever", tur="tercih", konu="müzik zevki")
    h.ekle("Erken kalkar", tur="tercih", konu="uyku düzeni")
    h.ekle("Caz sevmez, rock sever", tur="tercih", konu="Müzik  Zevki")
    assert sorted(k["bilgi"] for k in h.tercihler()) == ["Caz sevmez, rock sever", "Erken kalkar"]
    assert next(k for k in h.tercihler() if k["bilgi"].startswith("Caz"))["konu"] == "muzik_zevki"


def test_konusuz_farkli_tercihler_birbirini_silmez(dosya):
    h = Hafiza()
    h.ekle("Caz sever", tur="tercih")
    h.ekle("Kısa cevap ver", tur="tercih")
    h.ekle("Bana Emir de", tur="tercih")
    assert len(h.tercihler()) == 3


def test_hassas_tercih_ve_konu_reddedilir(dosya):
    h = Hafiza()
    assert h.ekle("Banka şifrem 4821", tur="tercih") is False
    assert h.ekle("Bunu hatırla", tur="tercih", konu="şifre 4821") is False
    assert h.kayitlar == []


# ---------------------------------------------------------------- eski sürüm (1.3.0) uyumluluğu


def _eski_hafiza_modulu(monkeypatch):
    yol = KOK / "eski_surum" / "hafiza_1_3_0.py"
    spec = importlib.util.spec_from_file_location("hafiza_1_3_0", yol)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    monkeypatch.setattr(modul, "DOSYA", hm.DOSYA)
    return modul


def test_1_3_0_yeni_dosyayi_acar_ve_bozmaz(dosya, monkeypatch):
    h = Hafiza()
    h.ekle("Kedisinin adı Pamuk")
    h.ekle("Kısa cevap ver", tur="tercih")
    eski = _eski_hafiza_modulu(monkeypatch).Hafiza()  # 1.3.0 kodu
    assert eski.ozet().splitlines()[0].startswith("- Kedisinin adı Pamuk (")
    assert eski.ekle("Çay sever")
    assert eski.sil("Pamuk") == 1
    disk = _disk()
    assert [k["bilgi"] for k in disk] == ["Kısa cevap ver", "Çay sever"]
    assert disk[0]["tur"] == "tercih" and disk[0]["id"]  # 1.3.0 fazladan alanlara dokunmadı
    yeni = Hafiza()  # 1.4.0'a dönünce 1.3.0'ın eklediği id'siz kayıt da dönüştürülür
    assert [k["tur"] for k in yeni.kayitlar] == ["tercih", "bilgi"] and all(k["id"] for k in yeni.kayitlar)


def test_1_3_0_dosyayi_kendi_kodundaki_tum_yollarla_okuyabilir(dosya):
    """1.3.0'da hafızaya dokunan diğer yerler (günlük özet, Groq kısa talimatı, sorun raporu) yalnız 'bilgi' ve
    'tarih' alanlarını okur; ikisi de yeni kayıtlarda aynı adla duruyor."""
    h = Hafiza()
    h.ekle("Kedisinin adı Pamuk")
    h.ekle("Kısa cevap ver", tur="tercih")
    for k in _disk():
        assert isinstance(k["bilgi"], str) and isinstance(k["tarih"], str) and len(k["tarih"]) == 10
