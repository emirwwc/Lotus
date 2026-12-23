"""1.4.2: dosya işlemlerinde yarış koruması (denetim ile işlem arasında değişen yol) ve sürücüler arası taşımada
boyut + SHA-256 doğrulaması, yarım kalan kopyaların açılışta temizlenmesi. Yalnız geçici klasör; Geri Dönüşüm
Kutusu sahte (test_dosya_islemleri.SahteKutu)."""
import _winapi
import os
import shutil
from pathlib import Path

import pytest

from lotus import dis_icerik, dosya_islemleri as di
from lotus.onay import Hata
from test_dosya_islemleri import SahteKutu, _araclar, _yaz, ortam  # noqa: F401  (ortam fikstürü)


class EylemliOnay:
    """Kart açıkken (kullanıcı düşünürken) diskte bir şey değiştirir, sonra onaylar."""

    def __init__(self, eylem):
        self.eylem, self.kartlar = eylem, []

    def iste(self, baslik, ayrinti, **_):
        self.kartlar.append(baslik)
        self.eylem()
        return True


def _junction(baglanti: Path, hedef: Path):
    _winapi.CreateJunction(str(hedef), str(baglanti))


# ---------------------------------------------------------------- yarış: onaydan sonra değişen yol


def test_kaynak_onaydan_sonra_baska_dosyayla_degistirilirse_tasinmaz(ortam):
    kok, _, _ = ortam
    a = _yaz(kok / "rapor.txt", "asıl")

    def degistir():
        os.rename(a, kok / "eski.txt")
        _yaz(kok / "rapor.txt", "sahte")  # aynı ad, başka dosya
    sonuc = _araclar(EylemliOnay(degistir))["dosya_tasi"]([str(a)], str(kok / "Arsiv"))
    assert isinstance(sonuc, Hata) and di.DEGISTI in sonuc
    assert (kok / "rapor.txt").read_text(encoding="utf-8") == "sahte" and not (kok / "Arsiv" / "rapor.txt").exists()


def test_hedef_klasor_onaydan_sonra_disariya_baglantiya_cevrilirse_tasinmaz(ortam):
    kok, disari, _ = ortam
    a = _yaz(kok / "rapor.txt")
    hedef = kok / "Arsiv"

    def baglantiya_cevir():
        os.rmdir(hedef)
        _junction(hedef, disari)  # Arsiv artık izinli alanın dışını gösteriyor
    sonuc = _araclar(EylemliOnay(baglantiya_cevir))["dosya_tasi"]([str(a)], str(hedef))
    assert isinstance(sonuc, Hata)
    assert a.exists() and list(disari.iterdir()) == []


def test_kopyada_hedef_klasor_baglantiya_cevrilirse_kopyalanmaz(ortam, monkeypatch):
    kok, disari, _ = ortam
    monkeypatch.setattr(di, "BUYUK", 0)  # kopya kartı açılsın (temiz oturumda küçük kopya sormaz)
    a = _yaz(kok / "rapor.txt")
    hedef = kok / "Arsiv"

    def baglantiya_cevir():
        os.rmdir(hedef)
        _junction(hedef, disari)
    _araclar(EylemliOnay(baglantiya_cevir))["dosya_kopyala"]([str(a)], str(hedef))
    assert list(disari.iterdir()) == []


def test_kopyalanan_klasorun_ici_onaydan_sonra_baglantiya_cevrilirse_disarisi_kopyalanmaz(ortam, monkeypatch):
    kok, disari, kutu = ortam
    _yaz(disari / "gizli.txt", "dışarıdaki")
    klasor = kok / "Proje"
    _yaz(klasor / "a.txt")
    (klasor / "alt").mkdir()
    _yaz(klasor / "alt" / "b.txt")
    monkeypatch.setattr(di, "BUYUK", 0)  # kopya kartı her zaman açılsın

    def alt_klasoru_baglantiya_cevir():
        shutil.rmtree(klasor / "alt")
        _junction(klasor / "alt", disari)
    sonuc = _araclar(EylemliOnay(alt_klasoru_baglantiya_cevir))["dosya_kopyala"]([str(klasor)], str(kok / "Arsiv"))
    assert isinstance(sonuc, Hata)
    assert not any(p.name == "gizli.txt" for p in (kok / "Arsiv").rglob("*"))  # dışarısı kopyalanmadı
    assert not (kok / "Arsiv" / "Proje").exists()  # yarım kopya kutuya gitti
    assert any(Path(p).name == "Proje" for p in kutu.atilan)


def test_yeniden_adlandirmada_dosya_onaydan_sonra_degisirse_adlandirilmaz(ortam):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt", "asıl")

    def degistir():
        os.remove(a)
        _yaz(a, "yeni dosya")
    sonuc = _araclar(EylemliOnay(degistir))["yeniden_adlandir"](str(a), "b.txt")
    assert isinstance(sonuc, Hata) and di.DEGISTI in sonuc and a.exists() and not (kok / "b.txt").exists()


def test_klasor_olustururken_ust_klasor_baglantiya_cevrilirse_olusturulmaz(ortam, monkeypatch):
    kok, disari, _ = ortam
    ust = kok / "Arsiv"
    monkeypatch.setattr(dis_icerik, "kirli", lambda: True)  # kart açılsın (kirli tur)

    def baglantiya_cevir():
        os.rmdir(ust)
        _junction(ust, disari)
    sonuc = _araclar(EylemliOnay(baglantiya_cevir))["klasor_olustur"](str(ust / "Yeni"))
    assert isinstance(sonuc, Hata) and list(disari.iterdir()) == []


def test_kutuya_atarken_bir_oge_degisirse_hicbiri_atilmaz(ortam):
    kok, _, kutu = ortam
    a, b = _yaz(kok / "a.txt"), _yaz(kok / "b.txt")

    def degistir():
        os.remove(b)
        _yaz(b, "başka")
    sonuc = _araclar(EylemliOnay(degistir))["geri_donusum_kutusuna_at"]([str(a), str(b)])
    assert isinstance(sonuc, Hata) and kutu.atilan == [] and a.exists() and b.exists()


def test_degismeyen_ogelerde_davranis_ayni(ortam):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt")
    assert "taşındı" in _araclar(EylemliOnay(lambda: None))["dosya_tasi"]([str(a)], str(kok / "Arsiv"))
    assert (kok / "Arsiv" / "a.txt").exists()


# ---------------------------------------------------------------- sürücüler arası taşıma: SHA-256 doğrulaması


@pytest.fixture
def suruculer_arasi(monkeypatch):
    monkeypatch.setattr(di, "_surucu", lambda p: "e:" if "Arsiv" in str(p) else "c:")


def test_suruculer_arasi_tasima_dogrulanir_ve_kaynak_kalkar(ortam, suruculer_arasi):
    kok, _, _ = ortam
    klasor = kok / "Proje"
    _yaz(klasor / "a.txt", "a" * 5000)
    _yaz(klasor / "alt" / "b.bin", "b")
    sonuc = _araclar(EylemliOnay(lambda: None))["dosya_tasi"]([str(klasor)], str(kok / "Arsiv"))
    assert "taşındı" in sonuc and not klasor.exists()
    assert (kok / "Arsiv" / "Proje" / "a.txt").read_text(encoding="utf-8") == "a" * 5000
    assert di._yarim_oku() == []  # günlük temiz


def test_ayni_boyutta_bozuk_kopya_sha256_ile_yakalanir_kaynak_kalir_yarim_hedef_kutuya(ortam, suruculer_arasi,
                                                                                      monkeypatch):
    kok, _, kutu = ortam
    a = _yaz(kok / "a.txt", "asıl içerik")
    gercek = di._kopyala

    def bozan(kaynak, hedef, ozetler=None, olustu=None):
        gercek(kaynak, hedef, ozetler, olustu)
        veri = bytearray(Path(hedef).read_bytes())
        veri[0] ^= 1  # aynı boyut, farklı içerik: yalnız boyuta bakan eski doğrulama bunu kaçırırdı
        Path(hedef).write_bytes(bytes(veri))
    monkeypatch.setattr(di, "_kopyala", bozan)
    sonuc = _araclar(EylemliOnay(lambda: None))["dosya_tasi"]([str(a)], str(kok / "Arsiv"))
    assert isinstance(sonuc, Hata) and di.DOGRULANAMADI in sonuc
    assert a.read_text(encoding="utf-8") == "asıl içerik"  # kaynağa dokunulmadı
    assert not (kok / "Arsiv" / "a.txt").exists() and [p.name for p in kutu.atilan] == ["a.txt"]
    assert di._yarim_oku() == []


def test_kutu_yoksa_kendi_yarim_kopyamiz_kaldirilir(ortam, suruculer_arasi, monkeypatch):
    """USB bellek gibi kutusu olmayan hedef: bu işlemde yarattığımız yarım kopya kalıcı kaldırılır (tam kopya sanılmasın);
    kaynağa dokunulmaz."""
    kok, _, kutu = ortam
    a = _yaz(kok / "a.txt")
    kutu.engel_metni = "Bu sürücüde kutu yok"
    monkeypatch.setattr(di, "_dogrula", lambda k, h, ozetler=None: False)
    sonuc = _araclar(EylemliOnay(lambda: None))["dosya_tasi"]([str(a)], str(kok / "Arsiv"))
    assert isinstance(sonuc, Hata) and a.exists() and not (kok / "Arsiv" / "a.txt").exists()
    assert di._yarim_oku() == []


def test_kaldirilamayan_yarim_kopya_hemen_soylenir(ortam, suruculer_arasi, monkeypatch):
    kok, _, kutu = ortam
    a = _yaz(kok / "foto.zip")
    kutu.engel_metni = "Bu sürücüde kutu yok"
    monkeypatch.setattr(di, "_dogrula", lambda k, h, ozetler=None: False)
    gercek_remove = os.remove
    monkeypatch.setattr(di.os, "remove", lambda p: (_ for _ in ()).throw(PermissionError("kilitli"))
                        if "Arsiv" in str(p) else gercek_remove(p))
    sonuc = _araclar(EylemliOnay(lambda: None))["dosya_tasi"]([str(a)], str(kok / "Arsiv"))
    assert isinstance(sonuc, Hata) and "yarım kopya hedefte kaldı (foto.zip)" in sonuc and a.exists()
    assert [k["asama"] for k in di._yarim_oku()] == ["kopyalaniyor"]  # açılışta yeniden denenecek


# ---------------------------------------------------------------- inceleme bulguları (hedefteki öğe, OneDrive, günlük)


@pytest.mark.parametrize("islem", ["dosya_kopyala", "dosya_tasi"])
def test_kart_acikken_hedefte_belirene_dokunulmaz(ortam, suruculer_arasi, monkeypatch, islem):
    kok, _, kutu = ortam
    a = _yaz(kok / "a.txt", "kaynak")
    monkeypatch.setattr(di, "BUYUK", 0)
    sonuc = _araclar(EylemliOnay(lambda: _yaz(kok / "Arsiv" / "a.txt", "kullanıcının")))[islem](
        [str(a)], str(kok / "Arsiv"))
    assert isinstance(sonuc, Hata)
    assert (kok / "Arsiv" / "a.txt").read_text(encoding="utf-8") == "kullanıcının" and kutu.atilan == []
    assert a.read_text(encoding="utf-8") == "kaynak"


def test_hedef_kopyalama_aninda_belirirse_var_olan_oge_kutuya_atilmaz(ortam):
    kok, _, kutu = ortam
    a = _yaz(kok / "a.txt")
    var_olan = _yaz(kok / "Arsiv" / "a.txt", "kullanıcının")
    with pytest.raises(FileExistsError):
        di._kopyala_kayitli("kopyala", a, var_olan)
    assert var_olan.read_text(encoding="utf-8") == "kullanıcının" and kutu.atilan == [] and di._yarim_oku() == []


def test_onedrive_bulut_dosyasi_baglanti_sayilmaz_kopyalanir(ortam, monkeypatch):
    kok, _, _ = ortam
    bulut = _yaz(kok / "rapor.docx", "bulut")
    gercek_stat = os.stat

    class Bulut:
        def __init__(self, st):
            self._st = st
            self.st_file_attributes = getattr(st, "st_file_attributes", 0) | 0x400  # yeniden ayrıştırma noktası
            self.st_reparse_tag = 0x9000001A  # IO_REPARSE_TAG_CLOUD_6 (OneDrive)

        def __getattr__(self, ad):
            return getattr(self._st, ad)

    def sahte_stat(p, *a, **k):
        st = gercek_stat(p, *a, **k)
        return Bulut(st) if os.path.normcase(str(p)) == os.path.normcase(str(bulut)) else st
    monkeypatch.setattr(di.yollar.os, "stat", sahte_stat)
    sonuc = _araclar(EylemliOnay(lambda: None))["dosya_kopyala"]([str(bulut)], str(kok / "Arsiv"))
    assert "kopyalandı" in sonuc and (kok / "Arsiv" / "rapor.docx").read_text(encoding="utf-8") == "bulut"


def test_gunluk_yazilamasa_da_kopya_basarili_sayilir(ortam, monkeypatch):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt")
    from lotus import kalici
    gercek_yaz = kalici.yaz

    def yaz(yol, *a, **k):
        if str(yol).endswith(".yarim.json"):
            raise OSError("disk dolu")
        return gercek_yaz(yol, *a, **k)
    monkeypatch.setattr(kalici, "yaz", yaz)
    sonuc = _araclar(EylemliOnay(lambda: None))["dosya_kopyala"]([str(a)], str(kok / "Arsiv"))
    assert "kopyalandı" in sonuc and (kok / "Arsiv" / "a.txt").exists()


def _eski_oturum():
    kayitlar = di._yarim_oku()
    for k in kayitlar:
        k["oturum"] = "onceki-oturum"
    di._yarim_yaz(kayitlar)


def test_acilista_ayni_oturumun_kopyasina_dokunulmaz(ortam):
    kok, _, kutu = ortam
    yarim = _yaz(kok / "Arsiv" / "buyuk.bin", "yazılıyor")
    di._yarim_ekle("kopyala", kok / "buyuk.bin", yarim)  # bu oturumda süren kopya
    assert di.yarim_kalanlari_denetle() == [] and yarim.exists() and len(di._yarim_oku()) == 1


def test_acilista_yerine_baska_oge_konmussa_dokunulmaz(ortam):
    kok, _, kutu = ortam
    yarim = _yaz(kok / "Arsiv" / "buyuk.bin", "ya")
    di._yarim_ekle("kopyala", kok / "buyuk.bin", yarim)
    _eski_oturum()
    os.remove(yarim)
    _yaz(yarim, "kullanıcının yeni dosyası")  # aynı yol, başka dosya
    mesajlar = di.yarim_kalanlari_denetle()
    assert len(mesajlar) == 1 and "dokunmadım" in mesajlar[0]
    assert yarim.read_text(encoding="utf-8") == "kullanıcının yeni dosyası" and kutu.atilan == []


@pytest.mark.parametrize("hedef", ["", ".", "goreli\\yol.txt"])
def test_acilista_bos_ya_da_goreli_hedef_atlanir(ortam, hedef):
    _, _, kutu = ortam
    di._yarim_yaz([{"id": "x", "tur": "kopyala", "kaynak": "", "hedef": hedef, "asama": "kopyalaniyor",
                    "oturum": "onceki-oturum"}])
    assert di.yarim_kalanlari_denetle() == [] and kutu.atilan == [] and di._yarim_oku() == []


# ---------------------------------------------------------------- Lotus kopyalarken kapanırsa


def test_acilista_kopyalanirken_kalan_yarim_hedef_kutuya_atilir(ortam):
    kok, _, kutu = ortam
    kaynak, yarim = _yaz(kok / "buyuk.bin", "tam"), _yaz(kok / "Arsiv" / "buyuk.bin", "ya")
    di._yarim_ekle("kopyala", kaynak, yarim)  # Lotus burada kapandı
    _eski_oturum()
    mesajlar = di.yarim_kalanlari_denetle()
    assert len(mesajlar) == 1 and "Geri Dönüşüm Kutusu'na atıldı" in mesajlar[0]
    assert not yarim.exists() and kaynak.read_text(encoding="utf-8") == "tam" and di._yarim_oku() == []


def test_acilista_kaynak_silinirken_kalan_tasimada_hedefe_dokunulmaz(ortam):
    kok, _, kutu = ortam
    kaynak, hedef = kok / "Proje", _yaz(kok / "Arsiv" / "Proje" / "a.txt").parent
    _yaz(kaynak / "kalan.txt")
    kimlik = di._yarim_ekle("tasi", kaynak, hedef)
    di._yarim_asama(kimlik, "kaynak_siliniyor")
    _eski_oturum()
    mesajlar = di.yarim_kalanlari_denetle()
    assert len(mesajlar) == 1 and "hedefte tam" in mesajlar[0]
    assert hedef.exists() and kaynak.exists() and kutu.atilan == []


def test_acilista_gunluk_bossa_mesaj_yok(ortam):
    assert di.yarim_kalanlari_denetle() == []


def test_yarim_gunlugu_geri_al_gunlugunun_yaninda(ortam):
    assert di._yarim_yolu().parent == di._gunluk_yolu().parent
    assert di._yarim_yolu().name.endswith(".yarim.json")


def test_hud_acilisinda_yarim_kopya_denetimi_baglidir():
    kaynak = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
    assert "dosya_islemleri.yarim_kalanlari_denetle()" in kaynak
