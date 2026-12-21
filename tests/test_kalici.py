"""Güvenli yazım (lotus/kalici.py): atomik yazım, tek yedek, bozuk dosyada yedekten açma, ikisi de bozuksa kenara
alma ve HUD bildirimi. Yalnız geçici klasör kullanılır; gerçek veri klasörüne dokunulmaz."""
import json

import pytest

from lotus import kalici


@pytest.fixture(autouse=True)
def temiz(monkeypatch):
    monkeypatch.setattr(kalici, "_bildirici", None)
    monkeypatch.setattr(kalici, "_bekleyen", [])
    monkeypatch.setattr(kalici, "_bildirilen", set())


@pytest.fixture
def bildirimler():
    gelen = []
    kalici.bildirici_ayarla(gelen.append)
    return gelen


def _bozuklar(klasor):
    return sorted(p.name for p in klasor.iterdir() if ".bozuk-" in p.name)


def _artik(klasor):
    return [p.name for p in klasor.iterdir() if p.name.endswith(".tmp")]


# ---------------------------------------------------------------- yazım


def test_atomik_yazim_ve_tek_yedek(tmp_path):
    d = tmp_path / "hafiza.json"
    kalici.yaz(d, [1])
    assert json.loads(d.read_text(encoding="utf-8")) == [1] and not kalici.yedek_yolu(d).exists()
    kalici.yaz(d, [1, 2])
    kalici.yaz(d, [1, 2, 3])
    assert json.loads(d.read_text(encoding="utf-8")) == [1, 2, 3]
    assert json.loads(kalici.yedek_yolu(d).read_text(encoding="utf-8")) == [1, 2]  # bir önceki hal
    assert sorted(p.name for p in tmp_path.iterdir()) == ["hafiza.json", "hafiza.json.bak"] and not _artik(tmp_path)


def test_yazim_sirasinda_hata_asil_dosyayi_bozmaz(tmp_path, monkeypatch):
    d = tmp_path / "notlar.json"
    kalici.yaz(d, {"notlar": ["eski"]})
    gercek = kalici.os.replace

    def bozuk_replace(kaynak, hedef):
        if str(kaynak).endswith(".tmp") and str(hedef) == str(d):
            raise OSError(28, "No space left on device")
        return gercek(kaynak, hedef)
    monkeypatch.setattr(kalici.os, "replace", bozuk_replace)
    with pytest.raises(OSError):
        kalici.yaz(d, {"notlar": ["yeni"]})
    assert json.loads(d.read_text(encoding="utf-8")) == {"notlar": ["eski"]} and not _artik(tmp_path)


def test_yazim_yarida_kesilirse_gecici_dosya_kalmaz(tmp_path, monkeypatch):
    d = tmp_path / "hafiza.json"
    kalici.yaz(d, ["eski"])
    monkeypatch.setattr(kalici.os, "fsync", lambda fd: (_ for _ in ()).throw(OSError("disk çıkarıldı")))
    with pytest.raises(OSError):
        kalici.yaz(d, ["yeni"])
    assert json.loads(d.read_text(encoding="utf-8")) == ["eski"] and not _artik(tmp_path)


def test_bozuk_asil_dosya_yazarken_sessizce_ezilmez(tmp_path):
    d = tmp_path / "hafiza.json"
    d.write_text('[{"bilgi": "yarım', encoding="utf-8")
    kalici.yaz(d, ["yeni"])
    assert json.loads(d.read_text(encoding="utf-8")) == ["yeni"]
    [kenar] = _bozuklar(tmp_path)
    assert (tmp_path / kenar).read_text(encoding="utf-8") == '[{"bilgi": "yarım'
    assert not kalici.yedek_yolu(d).exists()  # bozuk içerik yedeğe kopyalanmaz


def test_silmede_yedek_de_yenilenir(tmp_path):
    """'Unut' ya da 'not sil' sonrası silinen bilgi .bak'ta kalmasın."""
    d = tmp_path / "hafiza.json"
    kalici.yaz(d, [{"bilgi": "kedinin adı Pamuk"}])
    kalici.yaz(d, [{"bilgi": "kedinin adı Pamuk"}, {"bilgi": "kahve sever"}])
    kalici.yaz(d, [{"bilgi": "kahve sever"}], silme=True)
    for yol in (d, kalici.yedek_yolu(d)):
        assert "Pamuk" not in yol.read_text(encoding="utf-8")


# ---------------------------------------------------------------- okuma


def test_dosya_yoksa_varsayilan_ve_yedekten_diriltilmez(tmp_path):
    d = tmp_path / "hafiza.json"
    assert kalici.oku(d, []) == []
    kalici.yaz(d, ["a"])
    kalici.yaz(d, ["a", "b"])
    d.unlink()  # kullanıcı sildi
    assert kalici.oku(d, []) == [] and not d.exists()


def test_yarim_yazilmis_dosya_yedekten_acilir(tmp_path, bildirimler):
    d = tmp_path / "hafiza.json"
    kalici.yaz(d, [{"bilgi": "a"}])
    kalici.yaz(d, [{"bilgi": "a"}, {"bilgi": "b"}])  # yedek: [a]
    d.write_text('[{"bilgi": "a"}, {"bil', encoding="utf-8")  # yazım yarıda kalmış
    assert kalici.oku(d, []) == [{"bilgi": "a"}]
    assert json.loads(d.read_text(encoding="utf-8")) == [{"bilgi": "a"}]  # asıl dosya yedekten kuruldu
    [kenar] = _bozuklar(tmp_path)
    assert (tmp_path / kenar).read_text(encoding="utf-8").startswith('[{"bilgi": "a"}, {"bil')  # bozuk saklandı
    assert len(bildirimler) == 1 and "Hafıza" in bildirimler[0] and "yedeğinden açıldı" in bildirimler[0]
    assert kenar in bildirimler[0]


@pytest.mark.parametrize("bozuk", [b"{bozuk json", b"\xff\xfe\x00garip baytlar", b"", b"null", b'{"a": 1}'])
def test_bozuk_ve_yedeksiz_dosya_kenara_alinir(tmp_path, bildirimler, bozuk):
    """Bozuk JSON, kod çözülemeyen bayt, boş dosya ya da yanlış tür (liste beklenirken sözlük)."""
    d = tmp_path / "hatirlaticilar.json"
    d.write_bytes(bozuk)
    assert kalici.oku(d, []) == []
    assert not d.exists() and len(_bozuklar(tmp_path)) == 1
    assert (tmp_path / _bozuklar(tmp_path)[0]).read_bytes() == bozuk
    assert "Hatırlatıcılar" in bildirimler[0] and "boş başlanıyor" in bildirimler[0]


def test_bozuk_dosya_ve_bozuk_yedek(tmp_path, bildirimler):
    d = tmp_path / "notlar.json"
    d.write_text("{yarım", encoding="utf-8")
    kalici.yedek_yolu(d).write_text("[de bozuk", encoding="utf-8")
    assert kalici.oku(d, {}) == {}
    assert not d.exists() and len(_bozuklar(tmp_path)) == 1
    assert "ve yedeği bozuk" in bildirimler[0] and "Notlar" in bildirimler[0]
    kalici.yaz(d, {"notlar": ["yeni"]})  # sonra normal yazılır
    assert kalici.oku(d, {}) == {"notlar": ["yeni"]}


def test_bildirim_arayuz_hazir_olmadan_birikir_ve_bir_kez_soylenir(tmp_path):
    d = tmp_path / "hafiza.json"
    for _ in range(3):
        d.write_text("bozuk", encoding="utf-8")
        kalici.oku(d, [])
    gelen = []
    kalici.bildirici_ayarla(gelen.append)
    assert len(gelen) == 1  # aynı dosya için oturumda bir kez


def test_bildirimde_yol_ya_da_icerik_yok(tmp_path, bildirimler):
    d = tmp_path / "hafiza.json"
    d.write_text('[{"bilgi": "kedinin adı Pamuk"', encoding="utf-8")
    kalici.oku(d, [])
    assert str(tmp_path) not in bildirimler[0] and "Pamuk" not in bildirimler[0]


# ---------------------------------------------------------------- modüller ortak yardımcıyı kullanıyor


def test_hafiza_bozuk_dosyada_yedekten_acar_ve_kayit_kaybetmez(tmp_path, monkeypatch, bildirimler):
    from lotus import hafiza as hm
    monkeypatch.setattr(hm, "DOSYA", tmp_path / "hafiza.json")
    h = hm.Hafiza()
    h.ekle("kedinin adı Pamuk")
    h.ekle("kahveyi sütlü sever")
    hm.DOSYA.write_text('[{"bilgi": "kedi', encoding="utf-8")  # elektrik kesildi
    h2 = hm.Hafiza()
    assert [k["bilgi"] for k in h2.kayitlar] == ["kedinin adı Pamuk"]  # yedek: bir önceki hal
    h2.ekle("yeni bilgi")
    assert [k["bilgi"] for k in hm.Hafiza().kayitlar] == ["kedinin adı Pamuk", "yeni bilgi"]
    assert "Hafıza" in bildirimler[0]


def test_hafiza_ikisi_de_bozuksa_bos_baslar_ama_bozugu_saklar(tmp_path, monkeypatch, bildirimler):
    from lotus import hafiza as hm
    monkeypatch.setattr(hm, "DOSYA", tmp_path / "hafiza.json")
    hm.DOSYA.write_text('[{"bilgi": "eski hafıza"', encoding="utf-8")
    kalici.yedek_yolu(hm.DOSYA).write_text("bozuk", encoding="utf-8")
    h = hm.Hafiza()
    assert h.kayitlar == []
    h.ekle("yeni")
    [kenar] = _bozuklar(tmp_path)
    assert "eski hafıza" in (tmp_path / kenar).read_text(encoding="utf-8")  # elle kurtarılabilir


def test_hafizadan_silinen_yedekte_kalmaz(tmp_path, monkeypatch):
    from lotus import hafiza as hm
    monkeypatch.setattr(hm, "DOSYA", tmp_path / "hafiza.json")
    h = hm.Hafiza()
    h.ekle("kedinin adı Pamuk")
    h.ekle("kahveyi sütlü sever")
    assert h.sil("Pamuk") == 1
    assert "Pamuk" not in kalici.yedek_yolu(hm.DOSYA).read_text(encoding="utf-8")


def test_notlar_ozetler_hatirlaticilar_kisilik_bozuk_dosyada_yedekten(tmp_path, monkeypatch):
    from lotus import durum, uzun_hafiza as uh
    from lotus.hafiza import Hafiza
    from lotus.yetenekler import ingilizce, kisilik, notlar, takilma, zamanlayici
    monkeypatch.setattr(durum, "ek_talimatlar", [])
    dosyalar = {notlar: {"notlar": [{"metin": "süt al", "tarih": "x"}], "yapilacaklar": []},
                zamanlayici: [{"zaman": "2099-01-01T09:00:00", "mesaj": "toplantı", "tekrar": "yok"}],
                kisilik: {"mod": "ciddi", "espri": 2}, ingilizce: {"seviye": "B1", "kelimeler": []},
                takilma: {"siklik": 0}}
    for modul, veri in dosyalar.items():
        monkeypatch.setattr(modul, "DOSYA", tmp_path / f"{modul.__name__.rsplit('.', 1)[1]}.json")
        kalici.yaz(modul.DOSYA, veri)
        kalici.yaz(modul.DOSYA, veri)  # yedek oluşsun
        modul.DOSYA.write_text("{yarım", encoding="utf-8")
    monkeypatch.setattr(uh, "OZETLER", tmp_path / "ozetler.json")
    monkeypatch.setattr(uh, "KLASOR", tmp_path / "konusmalar")
    kalici.yaz(uh.OZETLER, {"2026-12-20": {"ozet": "Kitap konuşuldu.", "satir": 9}})
    kalici.yaz(uh.OZETLER, {"2026-12-20": {"ozet": "Kitap konuşuldu.", "satir": 9}})
    uh.OZETLER.write_text("{yarım", encoding="utf-8")

    assert notlar.Notlar().veri["notlar"][0]["metin"] == "süt al"
    assert zamanlayici.Zamanlayici(lambda m: None).kayitlar[0]["mesaj"] == "toplantı"
    assert kisilik.Kisilik().veri["mod"] == "ciddi"
    assert ingilizce.Ingilizce().veri["seviye"] == "B1"
    assert takilma.Takilma(lambda m: None, lambda: True).siklik == 0
    assert uh.UzunHafiza(Hafiza.__new__(Hafiza)).ozetler["2026-12-20"]["ozet"] == "Kitap konuşuldu."


def test_hud_ayarlari_bozuksa_yedekten(tmp_path, monkeypatch):
    from lotus import arayuz
    monkeypatch.setattr(arayuz, "HUD_AYAR", tmp_path / "hud.json")
    arayuz.hud_ayari_yaz("kompakt", True)
    arayuz.hud_ayari_yaz("deneme", True)
    arayuz.HUD_AYAR.write_text("{yar", encoding="utf-8")
    assert arayuz.hud_ayarlari() == {"kompakt": True}


def test_kalici_veri_dosyalari_dogrudan_yazilmiyor():
    """Kullanıcı verisi tutan modüller write_text(json.dumps(...)) yerine kalici.yaz kullanıyor."""
    from pathlib import Path
    kok = Path(__file__).resolve().parent.parent / "lotus"
    for ad in ("hafiza.py", "uzun_hafiza.py", "arayuz.py", "yetenekler/notlar.py", "yetenekler/zamanlayici.py",
               "yetenekler/kisilik.py", "yetenekler/ingilizce.py", "yetenekler/takilma.py"):
        kaynak = (kok / ad).read_text(encoding="utf-8")
        assert "write_text(json.dumps" not in kaynak and "kalici." in kaynak, ad
