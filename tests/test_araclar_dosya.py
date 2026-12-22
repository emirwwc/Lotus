"""lotus/araclar.py: dosya, klasör ve uygulama araçlarının davranışı (arama sınırları, atlanan klasörler, sıralama,
bulunamayan/korunan yollar, uygulama açma/kapatma kuralları). Gerçek uygulama açılmaz, işlem kapatılmaz, kullanıcının
klasörleri gezilmez: hepsi geçici klasörde ya da sahte."""
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from lotus import araclar as am, dis_icerik
from lotus.onay import Hata


class EvetOnay:
    bekliyor = False

    def __init__(self):
        self.basliklar = []

    def iste(self, baslik, ayrinti, resim=None, zaman_asimi=90):
        self.basliklar.append(baslik)
        return True


@pytest.fixture
def a(monkeypatch):
    acilan = []
    monkeypatch.setattr(am.os, "startfile", lambda yol: acilan.append(yol), raising=False)
    araclar = {f.__name__: f for f in am.araclari_olustur(SimpleNamespace(ekle=None, sil=None), EvetOnay())}
    araclar["_acilan"] = acilan
    return araclar


def _dosya(yol: Path, icerik="x", yas=0.0) -> Path:
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(icerik, encoding="utf-8")
    if yas:
        t = time.time() - yas
        os.utime(yol, (t, t))
    return yol


# ---------------------------------------------------------------- gezme ve arama


def test_gez_gizli_ve_atlanacak_klasorlere_girmez(notr_klasor):
    k = notr_klasor
    for g in ["a.txt", ".gizli/b.txt", "$Recycle/c.txt", "node_modules/d.txt", ".git/e.txt", "AppData/f.txt",
              "alt/g.txt", ".h.txt"]:
        _dosya(k / g)
    bulunan = {p.name for p in am._gez(k, 3, 100)}
    assert bulunan == {"a.txt", "g.txt"}


def test_gez_derinlik_ve_adet_siniri(notr_klasor):
    _dosya(notr_klasor / "1" / "2" / "3" / "derin.txt")
    _dosya(notr_klasor / "1" / "sig.txt")
    assert {p.name for p in am._gez(notr_klasor, 1, 100)} == {"sig.txt"}
    assert "derin.txt" in {p.name for p in am._gez(notr_klasor, 3, 100)}
    for i in range(10):
        _dosya(notr_klasor / "cok" / f"{i}.txt")
    assert len(list(am._gez(notr_klasor / "cok", 0, 4))) == 4


def test_gez_okunamayan_klasorde_durmaz(notr_klasor, monkeypatch):
    _dosya(notr_klasor / "iyi" / "a.txt")
    _dosya(notr_klasor / "kotu" / "b.txt")
    gercek = Path.iterdir

    def iterdir(self):
        if self.name == "kotu":
            raise PermissionError("erişim yok")
        return gercek(self)
    monkeypatch.setattr(Path, "iterdir", iterdir)
    assert {p.name for p in am._gez(notr_klasor, 2, 100)} == {"a.txt"}


def test_dosya_ara_kisisel_klasorlerde_bulur_ve_30da_keser(a, notr_klasor, monkeypatch):
    monkeypatch.setattr(am, "_arama_kokleri", lambda: [notr_klasor])
    _dosya(notr_klasor / "Belgeler" / "Toplanti_Notlari.txt")
    _dosya(notr_klasor / "node_modules" / "toplanti.js")  # atlanan klasör
    sonuc = dis_icerik.ham(a["dosya_ara"]("TOPLANTI"))
    assert sonuc.splitlines() == [str(notr_klasor / "Belgeler" / "Toplanti_Notlari.txt")]
    for i in range(40):
        _dosya(notr_klasor / "cok" / f"rapor_{i}.txt")
    assert len(dis_icerik.ham(a["dosya_ara"]("rapor")).splitlines()) == 30
    assert dis_icerik.ham(a["dosya_ara"]("hiçyokbu")) == "Eşleşen dosya bulunamadı."


def test_arama_kokleri_yalniz_var_olanlar(monkeypatch, tmp_path):
    """1.4.0 adım 9: arama kökleri ortak yol kurallarındaki izinli kökler (D:\\ gibi sürücü kökü artık yok);
    olmayanlar atlanır, iç içe olanların yalnız dıştaki gezilir."""
    from lotus import yollar
    (tmp_path / "Desktop").mkdir()
    (tmp_path / "OneDrive" / "Belgeler").mkdir(parents=True)
    monkeypatch.setattr(yollar, "_bilinen_klasorler", lambda: {"Masaüstü": tmp_path / "Desktop",
                                                               "Belgeler": tmp_path / "OneDrive" / "Belgeler",
                                                               "Videolar": tmp_path / "Videos"})
    monkeypatch.setattr(yollar, "_onedrive_kokleri", lambda: [tmp_path / "OneDrive"])
    monkeypatch.setattr(yollar, "ek_klasorler", lambda: [])
    kokler = am._arama_kokleri()
    assert kokler == [tmp_path / "Desktop", tmp_path / "OneDrive"]


# ---------------------------------------------------------------- klasör listeleme


def test_klasor_listele_en_yeniden_eskiye_gizlileri_gostermez(a, notr_klasor):
    _dosya(notr_klasor / "eski.txt", yas=300)
    _dosya(notr_klasor / "yeni.txt", yas=10)
    (notr_klasor / "Klasor").mkdir()
    os.utime(notr_klasor / "Klasor", (time.time() - 100, time.time() - 100))
    _dosya(notr_klasor / ".gizli")
    _dosya(notr_klasor / "desktop.ini")
    assert dis_icerik.ham(a["klasor_listele"](str(notr_klasor))) == "yeni.txt, Klasor/, eski.txt"


def test_ust_duzey_fazlasini_sayi_ile_gosterir(notr_klasor):
    for i in range(5):
        _dosya(notr_klasor / f"{i}.txt", yas=i)
    assert am._ust_duzey(notr_klasor, 2) == "0.txt, 1.txt … (+3)"
    assert am._ust_duzey(notr_klasor / "yok") == "(okunamadı)"


def test_klasor_listele_olmayan_ve_korunan(a, notr_klasor):
    assert a["klasor_listele"](str(notr_klasor / "yok")) == "Böyle bir klasör yok."
    (notr_klasor / "AppData").mkdir()
    assert isinstance(a["klasor_listele"](str(notr_klasor / "AppData")), Hata)


def test_dosya_okunamazsa_hata_doner(a, notr_klasor, monkeypatch):
    yol = _dosya(notr_klasor / "kilitli.txt")
    monkeypatch.setattr(Path, "read_text", lambda self, **k: (_ for _ in ()).throw(PermissionError("kilitli")))
    sonuc = a["dosya_oku"](str(yol))
    assert isinstance(sonuc, Hata) and sonuc.startswith("Okunamadı")
    assert not dis_icerik.kirli()  # hata dış içerik sayılmaz


# ---------------------------------------------------------------- uygulama açma


def test_bilinen_uygulama_komutuyla_acilir(a):
    assert a["uygulama_ac"]("Not Defteri ") == "Not Defteri  açıldı."
    assert a["_acilan"] == ["notepad"]


def test_baslat_menusu_kisayolu_ve_yakin_eslesme(a, monkeypatch, tmp_path):
    kisayol = {"discord": tmp_path / "Discord.lnk", "obs studio": tmp_path / "OBS Studio.lnk"}
    monkeypatch.setattr(am, "_kisayollar", lambda: kisayol)
    assert a["uygulama_ac"]("obs") == "OBS Studio açıldı."
    assert a["uygulama_ac"]("dicsord") == "Discord açıldı."  # yanlış yazım: en yakın
    assert a["uygulama_ac"]("photoshop") == "'photoshop' adlı bir uygulama bulamadım."
    assert a["_acilan"] == [kisayol["obs studio"], kisayol["discord"]]


def test_uygulama_acilamazsa_soyler(a, monkeypatch):
    monkeypatch.setattr(am.os, "startfile", lambda yol: (_ for _ in ()).throw(OSError("bulunamadı")),
                        raising=False)
    assert a["uygulama_ac"]("paint").startswith("paint açılamadı")


def test_kisayollar_kaldirma_kisayollarini_almaz(monkeypatch, tmp_path):
    for ad in ["Programs/Discord.lnk", "Programs/Uninstall Discord.lnk", "Programs/Oyun/Oyunu Kaldır.lnk",
               "Programs/Oyun/Oyun.lnk", "Programs/benioku.txt"]:
        _dosya(tmp_path / "pd" / "Microsoft/Windows/Start Menu" / ad)
    monkeypatch.setenv("ProgramData", str(tmp_path / "pd"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "yok"))
    assert set(am._kisayollar()) == {"discord", "oyun"}


# ---------------------------------------------------------------- uygulama kapatma


@pytest.fixture
def taskkill(monkeypatch):
    cagrilar = []

    def calistir(komut, **k):
        cagrilar.append(komut)
        return SimpleNamespace(returncode=calistir.kod)
    calistir.kod = 0
    monkeypatch.setattr(am.subprocess, "run", calistir)
    return calistir, cagrilar


def _islemler(monkeypatch, adlar):
    monkeypatch.setattr(am.psutil, "process_iter", lambda alanlar: [SimpleNamespace(info={"name": n}) for n in adlar])


def test_bilinen_uygulama_kapatilir(a, taskkill, monkeypatch):
    _, cagrilar = taskkill
    _islemler(monkeypatch, [])
    assert a["uygulama_kapat"]("Chrome") == "Chrome kapatıldı."
    assert cagrilar == [["taskkill", "/IM", "chrome.exe"]]  # /F yok: kaydedilmemiş iş varsa uygulama sorar


def test_acik_islemlerden_bulunur(a, taskkill, monkeypatch):
    _, cagrilar = taskkill
    _islemler(monkeypatch, [None, "Obs64.exe"])
    assert a["uygulama_kapat"]("obs") == "obs kapatıldı." and cagrilar[-1][-1] == "Obs64.exe"


@pytest.mark.parametrize("ad", ["explorer", "python", "svchost"])
def test_sistem_islemleri_kapatilmaz(a, taskkill, monkeypatch, ad):
    _, cagrilar = taskkill
    _islemler(monkeypatch, [f"{ad}.exe"])
    assert "güvenlik için kapatmıyorum" in a["uygulama_kapat"](ad) and cagrilar == []


def test_bulunamayan_ve_kapanmayan_uygulama(a, taskkill, monkeypatch):
    calistir, cagrilar = taskkill
    _islemler(monkeypatch, ["chrome.exe"])
    assert a["uygulama_kapat"]("photoshop") == "'photoshop' adında açık bir uygulama bulamadım." and cagrilar == []
    calistir.kod = 128
    assert "kapatılamadı" in a["uygulama_kapat"]("discord")


# ---------------------------------------------------------------- klasör açma, medya, ekran görüntüsü


def test_klasor_ac_bilinen_ad_ilk_var_olan_yeri_acar(a, monkeypatch, tmp_path):
    (tmp_path / "Desktop").mkdir()
    monkeypatch.setitem(am.KLASORLER, ("masaüstü", "masa üstü", "desktop"),
                        [tmp_path / "OneDrive" / "Masaüstü", tmp_path / "Desktop"])
    assert a["klasor_ac"]("Masaüstünü aç") == f"{tmp_path / 'Desktop'} açıldı."
    assert a["_acilan"] == [tmp_path / "Desktop"]


def test_klasor_ac_yol_ve_bulunamayan(a, tmp_path, monkeypatch):
    assert a["klasor_ac"](f"  {tmp_path}  ") == f"{tmp_path} açıldı."
    assert a["klasor_ac"](str(tmp_path / "yok")) == f"'{tmp_path / 'yok'}' klasörünü bulamadım."
    assert a["_acilan"] == [tmp_path]


def test_medya_gecersiz_komutta_tusa_basmaz(a, monkeypatch):
    basilan = []
    monkeypatch.setattr(am, "_tus_bas", lambda vk, kez=1: basilan.append(vk))
    assert a["medya_kontrol"]("ileri sar").startswith("Geçersiz komut") and basilan == []
    assert a["medya_kontrol"](" Sonraki ") == "Medya komutu uygulandı:  Sonraki ." and len(basilan) == 1


def test_ses_seviyesi_sinirlari(a, monkeypatch):
    basilan = []
    monkeypatch.setattr(am, "_tus_bas", lambda vk, kez=1: basilan.append((vk, kez)))
    assert a["ses_seviyesi_ayarla"](150) == "Ses yüzde 100 yapıldı."
    assert basilan == [(am.VK_SES_AZALT, 50), (am.VK_SES_ARTIR, 50)]  # önce sıfır, sonra hedef
    basilan.clear()
    assert a["ses_seviyesi_ayarla"](-5) == "Ses yüzde 0 yapıldı." and basilan[-1] == (am.VK_SES_ARTIR, 0)


def test_ekran_goruntusu_resimler_lotus_klasorune(a, monkeypatch, tmp_path):
    import PIL.ImageGrab
    from PIL import Image
    monkeypatch.setattr(PIL.ImageGrab, "grab", lambda **k: Image.new("RGB", (8, 8)))
    monkeypatch.setitem(am.KLASORLER, ("resimler", "fotoğraflar", "pictures"), [tmp_path / "Resimler"])
    monkeypatch.setattr(am, "EV", tmp_path)  # Resimler yoksa ev klasörüne
    sonuc = a["ekran_goruntusu_al"]()
    kaydedilen = list((tmp_path / "Lotus").glob("ekran_*.png"))
    assert len(kaydedilen) == 1 and str(kaydedilen[0]) in sonuc


def test_tam_yol_bilinen_klasor_adi_icerse_de_o_yol_acilir(a, tmp_path, monkeypatch):
    hedef = tmp_path / "Projeler" / "Lotus"
    hedef.mkdir(parents=True)
    monkeypatch.setitem(am.KLASORLER, ("projeler",), [tmp_path / "Projeler"])
    assert a["klasor_ac"](str(hedef)) == f"{hedef} açıldı."


def test_olmayan_tam_yol_bilinen_klasore_dusmez(a, tmp_path, monkeypatch):
    """'D:\\Projeler\\Yok' yoksa D:\\Projeler açılmaz: tam yol verildiyse bilinen adlara bakılmaz."""
    (tmp_path / "Projeler").mkdir()
    monkeypatch.setitem(am.KLASORLER, ("projeler",), [tmp_path / "Projeler"])
    yok = tmp_path / "Projeler" / "Yok"
    assert a["klasor_ac"](str(yok)) == f"'{yok}' klasörünü bulamadım." and a["_acilan"] == []
    assert a["klasor_ac"]("projeler klasörünü aç") == f"{tmp_path / 'Projeler'} açıldı."  # ad ile yine çalışır
