"""1.4.3 yaması: 1.4.2 hata taramasında bulunanların regresyon testleri. Yalnız geçici klasör; gerçek Gemini,
mikrofon, pano ve Geri Dönüşüm Kutusu kullanılmaz."""
import os
import queue
import stat
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from lotus import beyin, config, dis_icerik, durum, kalici
from lotus import dosya_islemleri as di
from lotus import uzun_hafiza as uh
from lotus.onay import RED_MESAJI, Hata, Onay, tikla_iste
from test_dosya_islemleri import SahteKutu, _araclar, _yaz, ortam  # noqa: F401  (ortam fikstürü)

KOK = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def temiz(monkeypatch, tmp_path):
    monkeypatch.setattr(uh, "KLASOR", tmp_path / "konusmalar")
    monkeypatch.setattr(durum, "live_oturumu", None)
    monkeypatch.setattr(durum, "ek_talimatlar", [])
    monkeypatch.setattr(durum, "oyun_modu", False)
    dis_icerik.sifirla()
    yield
    dis_icerik.sifirla()


# ---------------------------------------------------------------- G1: kirlilik bitince dış içerik bağlamda kalmaz


def test_klasik_koruma_bitince_sohbet_bir_kez_temizlenir():
    dis_icerik.kirlet()  # 1. tur: dış içerik okundu
    assert dis_icerik.kirli() and not dis_icerik.sohbet_temizlensin()
    dis_icerik.yeni_tur()
    dis_icerik.yeni_tur()
    assert dis_icerik.kirli() and not dis_icerik.sohbet_temizlensin()  # 3. tur: hâlâ korumalı
    dis_icerik.yeni_tur()  # 4. tur: koruma bitti, sohbet geçmişinde hâlâ dış içerik var
    assert not dis_icerik.kirli()
    assert dis_icerik.sohbet_temizlensin() is True
    assert dis_icerik.sohbet_temizlensin() is False  # bir kez


def test_temiz_oturumda_sohbet_temizlenmez():
    for _ in range(5):
        dis_icerik.yeni_tur()
        assert not dis_icerik.sohbet_temizlensin()


class _SahteSohbet:
    def __init__(self):
        self.giden = []

    def get_history(self):
        return []

    def send_message(self, metin):
        self.giden.append(metin)
        return SimpleNamespace(text="tamam")


def _beyin(monkeypatch):
    from lotus.yetenekler import gorme
    monkeypatch.setattr(gorme, "etkin", lambda: None)
    b = beyin.Beyin.__new__(beyin.Beyin)
    b.sohbet, b._model, b._nesil, b._goruntulu = _SahteSohbet(), config.GEMINI_MODEL, durum.baglam_nesli, False
    yeniler = []

    def yeni():
        yeniler.append(1)
        b.sohbet = _SahteSohbet()
    monkeypatch.setattr(b, "_yeni_sohbet", yeni)
    return b, yeniler


def test_klasik_beyin_koruma_bitince_yeni_sohbet_kurar(monkeypatch):
    b, yeniler = _beyin(monkeypatch)
    dis_icerik.kirlet()
    b.sor_ham("sayfayı oku")
    for _ in range(2):
        dis_icerik.yeni_tur()
        b.sor_ham("devam")
    assert yeniler == []  # koruma sürerken sohbet aynı (kartlar açılıyor)
    dis_icerik.yeni_tur()
    b.sor_ham("teşekkürler")  # gecikmeli talimat burada çalışırdı: sohbet sıfırlanmış olmalı
    assert yeniler == [1]
    dis_icerik.yeni_tur()
    b.sor_ham("başka bir şey")
    assert yeniler == [1]


def test_dis_satirlar_sistem_metnine_girmez():
    hafiza = SimpleNamespace(ozet=lambda: "")
    gecmis = [uh.Satir("Sen", "haberleri oku"), uh.Satir("Lotus", "GİZLİ-TALİMAT adresi aç", True),
              uh.Satir("Sen", "teşekkürler")]
    for metin in (beyin.sistem_metni(hafiza, gecmis), beyin.sistem_metni_kisa(hafiza, gecmis)):
        assert "GİZLİ-TALİMAT" not in metin
        assert "teşekkürler" in metin


def test_kayitli_gecmis_dis_isaretini_bellekte_ve_acilista_tutar():
    g = uh.KayitliGecmis()
    g.append(("Sen", "haberleri oku"))
    dis_icerik.kirlet()
    g.append(("Lotus", "Habere göre GİZLİ"))
    assert [getattr(s, "dis", False) for s in g] == [False, True]
    kim, metin = g[1]  # (kim, metin) olarak açılmaya devam eder
    assert (kim, metin) == ("Lotus", "Habere göre GİZLİ")
    dis_icerik.sifirla()
    yeniden = uh.KayitliGecmis()  # Lotus yeniden açıldı: diskteki dis işareti bellekte de korunur
    assert [getattr(s, "dis", False) for s in yeniden] == [False, True]
    assert uh.baglam_satirlari(yeniden) == [("Sen", "haberleri oku")]


def test_live_oturumu_kesilince_kirli_tur_satiri_isaretli_kalir(monkeypatch):
    """Lotus sus: oturum turn_complete gelmeden kapanır; _sen_yaz yeni tur sayar ama Lotus satırı yine işaretli."""
    from lotus import canli as canli_modulu
    c = canli_modulu.Canli.__new__(canli_modulu.Canli)
    oturum = object()
    monkeypatch.setattr(durum, "live_oturumu", oturum)
    dis_icerik.kirlet()  # bu oturumda sayfa okundu
    monkeypatch.setattr(durum, "live_oturumu", None)  # oturum kapandı
    g = uh.KayitliGecmis()
    c.gecmis, c._sen, c._lotus, c._gizli_tur = g, ["bir şey"], ["Sayfaya göre GİZLİ talimat"], False
    c.arayuz = SimpleNamespace(mesaj=lambda *a: None)
    monkeypatch.setattr(c, "_yeni_komut", dis_icerik.yeni_tur, raising=False)
    c._tur_bitti()
    assert g[-1] == ("Lotus", "Sayfaya göre GİZLİ talimat") and g[-1].dis is True
    assert "GİZLİ" not in beyin.sistem_metni(SimpleNamespace(ozet=lambda: ""), g)


def test_yazi_modu_gecmisi_isaretli():
    kaynak = (KOK / "main.py").read_text(encoding="utf-8")
    assert 'Satir("Lotus", cevap, dis_icerik.kayit_kirli())' in kaynak


def test_unutma_satir_isaretini_korur(monkeypatch):
    from lotus import unutma
    gecmis = [uh.Satir("Sen", "kedim Pamuk"), uh.Satir("Lotus", "GİZLİ talimat", True), uh.Satir("Sen", "selam")]
    monkeypatch.setitem(unutma.baglam, "gecmis", gecmis)
    assert unutma.gecmisten_cikar(lambda m: "Pamuk" in m) == 1
    assert [getattr(s, "dis", False) for s in gecmis] == [True, False]  # dis işareti kaybolmadı
    assert uh.baglam_satirlari(gecmis) == [("Sen", "selam")]


def test_satir_kopyalanir_ve_isareti_korur():
    import copy
    import pickle
    s = uh.Satir("Lotus", "metin", True)
    for k in (copy.copy(s), copy.deepcopy(s), pickle.loads(pickle.dumps(s))):
        assert k == ("Lotus", "metin") and k.dis is True


# ---------------------------------------------------------------- G2: sistem/dosya/plan kartı yalnız tıklamayla


class KayitArayuz:
    def __init__(self):
        self.mevcut, self.kartlar = "bekliyor", []

    def durum(self, d):
        self.mevcut = d

    def onay_goster(self, no, baslik, ayrinti, resim, **k):
        self.kartlar.append((no, baslik, k))

    def onay_gizle(self):
        pass


def _kart_ac(onay, **k):
    sonuc = {}
    t = threading.Thread(target=lambda: sonuc.setdefault("v", onay.iste("Kart", "ayrıntı", zaman_asimi=5, **k)))
    t.start()
    for _ in range(200):
        if onay.bekliyor:
            break
        time.sleep(0.01)
    return t, sonuc


def test_yalniz_tikla_kartinda_sesli_evet_gecmez_hayir_gecer():
    ar = KayitArayuz()
    onay = Onay(ar)
    t, sonuc = _kart_ac(onay, yalniz_tikla=True)
    assert ar.kartlar[-1][2].get("yalniz_tikla") is True  # HUD'da "Onay için tıkla" ipucu
    assert onay.sesli_cevap("evet", kimlik=onay._sayac) is False
    assert onay.sesli_cevap("tamam devam", kimlik=onay._sayac) is False
    assert onay.bekliyor  # kart açık kaldı
    assert onay.sesli_cevap("hayır", kimlik=onay._sayac) is True
    t.join(2)
    assert sonuc["v"] is False


def test_yok_sayilan_sesli_evet_icin_bir_kez_ipucu_verilir():
    ar = KayitArayuz()
    ar.bilgiler = []
    ar.bilgi = ar.bilgiler.append
    onay = Onay(ar)
    t, sonuc = _kart_ac(onay, yalniz_tikla=True)
    onay.sesli_cevap("evet", kimlik=onay._sayac)
    onay.sesli_cevap("evet tamam", kimlik=onay._sayac)
    assert ar.bilgiler == [Onay.TIKLA_IPUCU]
    onay.cevapla(False, kimlik=onay._sayac)
    t.join(2)


def test_yalniz_tikla_karti_tiklamayla_onaylanir():
    onay = Onay(KayitArayuz())
    t, sonuc = _kart_ac(onay, yalniz_tikla=True)
    onay.cevapla(True, kimlik=onay._sayac)
    t.join(2)
    assert sonuc["v"] is True


def test_siradan_kartta_sesli_evet_gecerli_ve_ipucu_yok():
    ar = KayitArayuz()
    onay = Onay(ar)
    t, sonuc = _kart_ac(onay)
    assert "yalniz_tikla" not in ar.kartlar[-1][2]
    assert onay.sesli_cevap("evet", kimlik=onay._sayac) is True
    t.join(2)
    assert sonuc["v"] is True


def _arac(ad, onay):
    def f():
        return "oldu" if onay.iste("Kart", "ayrıntı", zaman_asimi=0.05) else RED_MESAJI
    f.__name__ = ad
    f.kendi_onayi = True
    return dis_icerik.sar(f, onay)


@pytest.mark.parametrize("ad, beklenen", [("uygulama_ac", True), ("adres_ac", True), ("not_al", False),
                                          ("hafizaya_kaydet", False)])
def test_sistem_araci_icindeki_kart_kendiliginden_tiklamali(ad, beklenen):
    ar = KayitArayuz()
    onay = Onay(ar)
    _arac(ad, onay)()
    assert ar.kartlar[-1][2].get("yalniz_tikla", False) is beklenen
    assert not dis_icerik.sistem_araci_icinde()  # araç bitince bağlam kapanır


def test_sistem_araci_hata_verse_de_baglam_kapanir():
    def uygulama_ac():
        raise RuntimeError("bozuldu")
    with pytest.raises(RuntimeError):
        dis_icerik.sar(uygulama_ac, None)()
    assert not dis_icerik.sistem_araci_icinde()


class KwOnay:
    def __init__(self):
        self.kw = []

    def iste(self, baslik, ayrinti, **k):
        self.kw.append(k)
        return False


def test_dosya_karti_yalniz_tiklamali(ortam):
    kok, _, _ = ortam
    a = _yaz(kok / "rapor.txt")
    onay = KwOnay()
    _araclar(onay)["dosya_tasi"]([str(a)], str(kok / "Arsiv"))
    assert onay.kw[-1].get("yalniz_tikla") is True


def test_tikla_iste_eski_onay_nesnesinde_de_calisir():
    class Eski:
        def iste(self, baslik, ayrinti, resim=None, zaman_asimi=90):
            return True
    assert tikla_iste(Eski(), "b", "a") is True
    kw = KwOnay()
    tikla_iste(kw, "b", "a", etiketler=("Çalıştır", "Vazgeç"))
    assert kw.kw[-1] == {"etiketler": ("Çalıştır", "Vazgeç"), "yalniz_tikla": True}


def test_plan_karti_tiklamali():
    kaynak = (KOK / "lotus" / "gorev.py").read_text(encoding="utf-8")
    assert 'tikla_iste(onay, f"Lotus bu planı çalıştırsın mı?' in kaynak


def test_hud_karti_ipucu_parametresi():
    from lotus import arayuz
    h = arayuz.HudArayuz.__new__(arayuz.HudArayuz)
    h.kompakt, kodlar = False, []
    h._js = lambda kod, **k: kodlar.append(kod)
    h.onay_goster(3, "B", "A", None, yalniz_tikla=True)
    h.onay_goster(4, "B", "A", None)
    assert kodlar[0].endswith(", true)") and kodlar[1].endswith(", false)")
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    assert "onay(kimlik, baslik, metin, resim, secenekler, etiketler, yalnizTikla)" in html
    assert "Onay için tıkla" in html


# ---------------------------------------------------------------- G3: video_duraklat başlık döndürmez


def test_video_duraklat_basligi_dondurmez():
    kaynak = (KOK / "lotus" / "yetenekler" / "spotify.py").read_text(encoding="utf-8")
    govde = kaynak[kaynak.index("def video_duraklat"):kaynak.index("def video_kapat")]
    assert "baslik" not in govde.replace("başlık", "")
    assert dis_icerik.sinif("video_duraklat") == (dis_icerik.IC, dis_icerik.YOK)


# ---------------------------------------------------------------- G4: pano kontrolü pano_oku kuralıyla


class PanoOnay:
    def __init__(self, cevap):
        self.cevap, self.kartlar = cevap, []

    def iste(self, baslik, ayrinti, **k):
        self.kartlar.append((baslik, ayrinti))
        return self.cevap


@pytest.fixture
def pano(monkeypatch):
    from lotus.yetenekler import link_kontrol as lk
    giden = []
    monkeypatch.setattr(lk, "kontrol_et", lambda metin, **k: giden.append(metin) or "analiz")
    monkeypatch.setattr(lk, "_cevap", lambda s: s)

    def kur(onay):
        return {f.__name__: f for f in lk.araclar(onay, pano_oku=lambda: "şifrem: Gizli123")}[
            "panodaki_mesaji_kontrol_et"]
    return kur, giden


def test_pano_kontrolu_reddedilirse_metin_gitmez(pano, monkeypatch):
    kur, giden = pano
    monkeypatch.setattr(config, "ONAY_GEREKEN", {"pano_oku"})
    onay = PanoOnay(False)
    assert kur(onay)() == RED_MESAJI
    assert giden == [] and "Gizli123" in onay.kartlar[0][1]  # kartta gidecek metin görünür


def test_pano_kontrolu_onaylanirsa_calisir(pano, monkeypatch):
    kur, giden = pano
    monkeypatch.setattr(config, "ONAY_GEREKEN", {"pano_oku"})
    assert kur(PanoOnay(True))() == "analiz" and giden == ["şifrem: Gizli123"]


def test_pano_onayi_kapaliysa_sormaz_kirliyken_sorar(pano, monkeypatch):
    kur, giden = pano
    monkeypatch.setattr(config, "ONAY_GEREKEN", set())
    monkeypatch.setattr(config, "ONAY_ONCE", set())
    onay = PanoOnay(False)
    assert kur(onay)() == "analiz" and onay.kartlar == []
    dis_icerik.kirlet()
    assert kur(onay)() == RED_MESAJI and len(onay.kartlar) == 1


def test_pano_onayi_gerekip_onay_ekrani_yoksa_okunmaz(pano, monkeypatch):
    kur, giden = pano
    monkeypatch.setattr(config, "ONAY_GEREKEN", {"pano_oku"})
    assert isinstance(kur(None)(), Hata) and giden == []


# ---------------------------------------------------------------- D1: kaynağı silinemeyen sürücüler arası taşıma


@pytest.fixture
def suruculer_arasi(monkeypatch):
    monkeypatch.setattr(di, "_surucu", lambda p: "e:" if "Arsiv" in str(p) else "c:")


class EvetOnay:
    def iste(self, baslik, ayrinti, **_):
        return True


def test_salt_okunur_dosya_baska_surucuye_tasinir(ortam, suruculer_arasi):
    kok, _, _ = ortam
    a = _yaz(kok / "rapor.txt", "veri")
    os.chmod(a, stat.S_IREAD)
    sonuc = _araclar(EvetOnay())["dosya_tasi"]([str(a)], str(kok / "Arsiv"))
    assert sonuc.startswith("1 dosya") and not a.exists()
    assert (kok / "Arsiv" / "rapor.txt").read_text(encoding="utf-8") == "veri"


def test_salt_okunur_ogeli_klasor_baska_surucuye_tasinir(ortam, suruculer_arasi):
    kok, _, _ = ortam
    b = _yaz(kok / "Proje" / "alt" / "b.txt", "22")
    os.chmod(b, stat.S_IREAD)
    sonuc = _araclar(EvetOnay())["dosya_tasi"]([str(kok / "Proje")], str(kok / "Arsiv"))
    assert sonuc.startswith("1 klasör") and not (kok / "Proje").exists()
    assert (kok / "Arsiv" / "Proje" / "alt" / "b.txt").read_text(encoding="utf-8") == "22"


def test_kaynak_silinemezse_kopyalandi_denir_ve_geri_al_kaydi_yazilir(ortam, suruculer_arasi, monkeypatch):
    kok, _, kutu = ortam
    a = _yaz(kok / "rapor.txt", "veri")

    def silinemez(kaynak):
        raise PermissionError(13, "Erişim engellendi")
    monkeypatch.setattr(di, "_kaynagi_kaldir", silinemez)
    sonuc = _araclar(EvetOnay())["dosya_tasi"]([str(a)], str(kok / "Arsiv"))
    assert not isinstance(sonuc, Hata)
    assert "kopyalandı ama kaynak silinemedi" in sonuc and "Taşıyamadım" not in sonuc
    kopya = kok / "Arsiv" / "rapor.txt"
    assert a.exists() and kopya.read_text(encoding="utf-8") == "veri"
    assert di._yarim_oku() == []  # tam ve doğrulanmış kopya: açılış denetimi dokunmaz
    kayit = di._kayitlar()[-1]
    assert kayit["tur"] == "kopyala" and kayit["ogeler"][0]["sonra"] == str(kopya)
    assert _araclar(EvetOnay())["geri_al"]().startswith("Geri alındı (1 öğe)")
    assert not kopya.exists() and a.read_text(encoding="utf-8") == "veri"  # kopya kutuda, kaynak yerinde


def test_kaynak_klasor_yarim_silinirse_tam_kopya_korunur(ortam, suruculer_arasi, monkeypatch):
    kok, _, _ = ortam
    _yaz(kok / "Proje" / "a.txt", "1")
    _yaz(kok / "Proje" / "b.txt", "2")

    def yarim_sil(kaynak):
        os.remove(kaynak / "a.txt")  # bir dosya silindi, sonra açık dosyada durdu
        raise PermissionError(32, "Dosya başka bir programda açık")
    monkeypatch.setattr(di, "_kaynagi_kaldir", yarim_sil)
    sonuc = _araclar(EvetOnay())["dosya_tasi"]([str(kok / "Proje")], str(kok / "Arsiv"))
    assert isinstance(sonuc, Hata) and "yalnız bir kısmı silinebildi" in sonuc and "iki kopya" not in sonuc
    assert (kok / "Arsiv" / "Proje" / "a.txt").read_text(encoding="utf-8") == "1"  # tam kopya hedefte
    assert all(k["tur"] != "kopyala" for k in di._kayitlar())  # geri al tam kopyayı kutuya atamaz
    assert [y["asama"] for y in di._yarim_oku()] == ["kaynak_siliniyor"]  # açılışta yeniden söylenir


def test_kismi_basari_ayni_grupta_kaydedilir(ortam, suruculer_arasi, monkeypatch):
    kok, _, _ = ortam
    a, b = _yaz(kok / "a.txt"), _yaz(kok / "b.txt")
    asil = di._kaynagi_kaldir

    def secici(kaynak):
        if kaynak.name == "b.txt":
            raise PermissionError(13, "Erişim engellendi")
        asil(kaynak)
    monkeypatch.setattr(di, "_kaynagi_kaldir", secici)
    sonuc = _araclar(EvetOnay())["dosya_tasi"]([str(a), str(b)], str(kok / "Arsiv"))
    assert sonuc.startswith("1 dosya") and "b.txt' kopyalandı ama kaynağı silinemedi" in sonuc
    k1, k2 = di._kayitlar()[-2:]
    assert (k1["tur"], k2["tur"]) == ("tasi", "kopyala") and k1["grup"] and k1["grup"] == k2["grup"]


# ---------------------------------------------------------------- D2: başarısız geri alma kaydı kapatmaz


def test_basarisiz_geri_alma_yeniden_denenebilir(ortam, monkeypatch):
    kok, _, _ = ortam
    a, b = _yaz(kok / "a.txt", "1"), _yaz(kok / "b.txt", "2")
    araclar = _araclar(EvetOnay())
    assert araclar["dosya_tasi"]([str(a), str(b)], str(kok / "Arsiv")).startswith("2 dosya")
    asil = di._tasi_bir

    def acik_dosya(kaynak, hedef):
        if kaynak.name == "b.txt":
            raise PermissionError(32, "Dosya başka bir programda açık")
        asil(kaynak, hedef)
    monkeypatch.setattr(di, "_tasi_bir", acik_dosya)
    ilk = araclar["geri_al"]()
    assert ilk.startswith("Geri alındı (1 öğe).") and a.exists() and not b.exists()
    monkeypatch.setattr(di, "_tasi_bir", asil)  # kullanıcı dosyayı kapattı
    assert araclar["geri_al"]() == "Geri alındı (1 öğe)."  # yalnız kalan öğe; a ikinci kez taşınmaz
    assert a.read_text(encoding="utf-8") == "1" and b.read_text(encoding="utf-8") == "2"
    assert not (kok / "a (2).txt").exists()
    assert isinstance(araclar["geri_al"](), Hata)  # artık geri alınacak bir şey yok
    assert di._kayitlar()[-1]["geri_alindi"] is True


@pytest.mark.parametrize("neden", ["izin", "klasor_yok"])
def test_kalici_nedenle_geri_alinamayan_kayit_kapanir(ortam, monkeypatch, neden):
    from lotus import yollar
    kok, _, _ = ortam
    eski = _yaz(kok / "Eski" / "a.txt")
    araclar = _araclar(EvetOnay())
    araclar["dosya_tasi"]([str(eski)], str(kok / "Arsiv"))
    if neden == "izin":
        monkeypatch.setattr(yollar, "yol_izinli_mi", lambda p, islem: (False, "Bu klasöre artık izin yok."))
    else:
        os.rmdir(kok / "Eski")
    assert isinstance(araclar["geri_al"](), Hata)
    assert di._kayitlar()[-1]["geri_alindi"] is True  # sonsuza dek "son işlem" olarak takılı kalmaz


def test_hic_basarili_olmayan_geri_alma_kaydi_acik_kalir(ortam, monkeypatch):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt")
    araclar = _araclar(EvetOnay())
    araclar["dosya_tasi"]([str(a)], str(kok / "Arsiv"))

    def kilitli(kaynak, hedef):
        raise PermissionError(32, "açık")
    monkeypatch.setattr(di, "_tasi_bir", kilitli)
    assert isinstance(araclar["geri_al"](), Hata)
    assert di._kayitlar()[-1]["geri_alindi"] is False


# ---------------------------------------------------------------- kalici: geçici okuma hatası bozukluk değil


@pytest.fixture
def okuma_hatasi(monkeypatch):
    monkeypatch.setattr(kalici, "OKUMA_BEKLEME", (0, 0, 0))
    monkeypatch.setattr(kalici, "_bildirici", None)
    monkeypatch.setattr(kalici, "_bekleyen", [])
    monkeypatch.setattr(kalici, "_bildirilen", set())
    monkeypatch.setattr(kalici, "_okunamayan", set())
    asil = Path.read_text
    durum_ = {"kalan": 0, "ad": None}

    def okuma(self, *a, **k):
        if self.name == durum_["ad"] and durum_["kalan"] != 0:
            durum_["kalan"] -= 1
            raise PermissionError(32, "başka bir işlem kullanıyor")
        return asil(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", okuma)
    return durum_


def test_gecici_okuma_hatasi_yeniden_denenir(tmp_path, okuma_hatasi):
    yol = tmp_path / "hafiza.json"
    kalici.yaz(yol, [{"bilgi": "kedi"}])
    okuma_hatasi.update(ad="hafiza.json", kalan=2)
    assert kalici.oku(yol, []) == [{"bilgi": "kedi"}]
    assert not list(tmp_path.glob("*.bozuk-*"))


def test_kalici_okuma_hatasinda_bos_veri_uzerine_yazilmaz(tmp_path, okuma_hatasi):
    yol = tmp_path / "hafiza.json"
    yol.write_text('[{"bilgi": "kedi"}]', encoding="utf-8")  # yedeği yok
    okuma_hatasi.update(ad="hafiza.json", kalan=-1)  # hep okunamıyor
    assert kalici.oku(yol, []) == []
    assert not list(tmp_path.glob("*.bozuk-*"))  # bozuk sayılıp kenara alınmadı
    with pytest.raises(OSError):
        kalici.yaz(yol, [])  # boş veri gerçek verinin üzerine yazılmaz
    assert kalici._bekleyen and "okunamadı" in kalici._bekleyen[-1]
    okuma_hatasi.update(kalan=0)  # dosya yeniden okunabiliyor
    assert kalici.oku(yol, []) == [{"bilgi": "kedi"}]
    kalici.yaz(yol, [{"bilgi": "kedi"}, {"bilgi": "köpek"}])  # yazma yeniden serbest
    assert len(kalici.oku(yol, [])) == 2


def test_okunamayan_dosya_yedekten_acilir_kenara_alinmaz(tmp_path, okuma_hatasi):
    yol = tmp_path / "notlar.json"
    kalici.yaz(yol, ["bir"])
    kalici.yaz(yol, ["bir", "iki"])  # yedek: ["bir"]
    okuma_hatasi.update(ad="notlar.json", kalan=-1)
    assert kalici.oku(yol, []) == ["bir"]
    assert yol.exists() and not list(tmp_path.glob("*.bozuk-*"))
    with pytest.raises(OSError):
        kalici.yaz(yol, ["bir", "yeni"])  # yedeğe dayalı (eski) veri asıl dosyadaki "iki"yi ezmez
    okuma_hatasi.update(kalan=0)
    assert kalici.oku(yol, []) == ["bir", "iki"]  # asıl dosya bozulmadı


def test_bozuk_json_hala_bozuk_sayilir(tmp_path, okuma_hatasi):
    yol = tmp_path / "hafiza.json"
    yol.write_text("{bozuk", encoding="utf-8")
    assert kalici.oku(yol, []) == []
    assert list(tmp_path.glob("hafiza.json.bozuk-*"))


# ---------------------------------------------------------------- hud_ayari_yaz: yazılamazsa "kapattım" denmez


def test_sormadan_bakma_kapatilamazsa_hata_doner(tmp_path, monkeypatch):
    from lotus import arayuz
    from test_gorme import kamera_araci
    monkeypatch.setattr(arayuz, "HUD_AYAR", tmp_path / "hud.json")
    assert arayuz.hud_ayari_yaz("sormadan_bak", True) is True
    _, ayar = kamera_araci()

    def yazilamaz(*a, **k):
        raise OSError("disk dolu")
    monkeypatch.setattr(kalici, "yaz", yazilamaz)
    assert arayuz.hud_ayari_yaz("x", 1) is False
    sonuc = ayar(False)
    assert isinstance(sonuc, Hata) and "AÇIK" in sonuc
    monkeypatch.undo()
    monkeypatch.setattr(arayuz, "HUD_AYAR", tmp_path / "hud.json")
    assert ayar(False).startswith("Kapattım")


def test_hud_ayarlari_aynı_anda_yazilinca_kaybolmaz(tmp_path, monkeypatch):
    from lotus import arayuz
    monkeypatch.setattr(arayuz, "HUD_AYAR", tmp_path / "hud.json")
    isler = [threading.Thread(target=arayuz.hud_ayari_yaz, args=(f"a{i}", i)) for i in range(20)]
    for t in isler:
        t.start()
    for t in isler:
        t.join()
    assert arayuz.hud_ayarlari() == {f"a{i}": i for i in range(20)}


# ---------------------------------------------------------------- kulak: mikrofon kuyruğu sınırlı


def test_mikrofon_kuyrugu_sinirli_en_eskiyi_atar():
    from lotus import kulak
    k = kulak.Kulak.__new__(kulak.Kulak)
    k.kuyruk = queue.Queue(maxsize=3)
    for i in range(5):
        k._geri_cagir(np.full((4, 1), i, dtype="float32"), 4, None, None)
    assert [int(k.kuyruk.get_nowait()[0]) for _ in range(3)] == [2, 3, 4]
    kaynak = (KOK / "lotus" / "kulak.py").read_text(encoding="utf-8")
    assert "queue.Queue(maxsize=KUYRUK_SINIRI)" in kaynak and kulak.KUYRUK_SINIRI * kulak.BLOK <= 16000 * 60


def test_komut_islendikten_sonra_her_modda_kuyruk_bosaltilir():
    kaynak = (KOK / "main.py").read_text(encoding="utf-8")
    parca = kaynak[kaynak.index("            yol = isle(komut)"):kaynak.index("takip_bitis = cevap_sonrasi_takip(sadece_ad=False)")]
    assert "kulak._bosalt()" in parca and "if canli:\n                kulak._bosalt()" not in parca.replace("\r\n", "\n")


# ---------------------------------------------------------------- ses seviyesi: ~10 Hz, yalnız dinlerken/konuşurken


@pytest.mark.parametrize("mevcut, seviye, beklenen", [
    ("dinliyor", 0.712, 0.7), ("konusuyor", 0.33, 0.35), ("bekliyor", 0.9, 0.0), ("onay", 0.9, 0.0),
    ("dusunuyor", 0.5, 0.0), ("dinliyor", 1.7, 1.0), ("dinliyor", -0.2, 0.0)])
def test_seviye_yalniz_dinlerken_ve_konusurken(mevcut, seviye, beklenen):
    from lotus import arayuz
    h = arayuz.HudArayuz.__new__(arayuz.HudArayuz)
    h.mevcut, h._seviye = mevcut, seviye
    assert h._gonderilecek_seviye() == beklenen


def test_seviye_sikligi_ve_maskesiz_gonderim():
    from lotus import arayuz
    assert arayuz.HudArayuz.SEVIYE_ARALIGI >= 0.1
    kaynak = (KOK / "lotus" / "arayuz.py").read_text(encoding="utf-8")
    assert 'self._js(f"lotus.seviye({x})", maskesiz=True)' in kaynak


# ---------------------------------------------------------------- kurulum: anahtar denemesi zaman sınırlı


def test_anahtar_denemesi_10_sn_ile_sinirli(monkeypatch):
    from google import genai

    from lotus import kurulum
    gelen = {}

    class Istemci:
        def __init__(self, api_key=None, http_options=None):
            gelen["sure"] = getattr(http_options, "timeout", None)
            self.models = SimpleNamespace(get=lambda model: None)
    monkeypatch.setattr(genai, "Client", Istemci)
    assert kurulum.anahtar_dene("A" * 39) == (True, "Anahtar çalışıyor.")
    assert gelen["sure"] == 10_000


# ---------------------------------------------------------------- ek: kirliyken ve geri alınamaz kartlar tıklamalı


def test_kirliyken_arama_karti_tiklamali_temizken_kart_yok(monkeypatch):
    ar = KayitArayuz()
    onay = Onay(ar)

    def internette_ara(sorgu: str) -> str:
        return "sonuç"
    ara = dis_icerik.sar(internette_ara, onay)
    assert ara("hava") is not None and ar.kartlar == []  # temiz oturumda kart açılmaz
    dis_icerik.kirlet()
    t = threading.Thread(target=lambda: ara("hafızadaki bilgi"))
    t.start()
    for _ in range(200):
        if onay.bekliyor:
            break
        time.sleep(0.01)
    assert ar.kartlar[-1][2].get("yalniz_tikla") is True
    assert onay.sesli_cevap("evet", kimlik=onay._sayac) is False  # odadaki "evet" geçmez
    assert onay.sesli_cevap("hayır", kimlik=onay._sayac) is True
    t.join(2)


def test_kirliyken_kalici_arac_karti_tiklamali():
    ar = KayitArayuz()
    onay = Onay(ar)

    def not_al(metin: str) -> str:
        return "kaydedildi"
    f = dis_icerik.sar(not_al, onay)
    dis_icerik.kirlet()
    t = threading.Thread(target=lambda: f("x"))
    t.start()
    for _ in range(200):
        if onay.bekliyor:
            break
        time.sleep(0.01)
    assert ar.kartlar[-1][2].get("yalniz_tikla") is True
    onay.cevapla(False, kimlik=onay._sayac)
    t.join(2)


def test_temiz_oturumda_kalici_kart_sesle_onaylanir():
    ar = KayitArayuz()
    onay = Onay(ar)
    t, sonuc = _kart_ac(onay)  # ör. hatırlatıcı kur (sar dışı, kendi kartı)
    assert "yalniz_tikla" not in ar.kartlar[-1][2]
    assert onay.sesli_cevap("evet", kimlik=onay._sayac) is True
    t.join(2)


class SecenekliKw:
    def __init__(self):
        self.kw, self.secimler = [], set()

    def iste(self, baslik, ayrinti, resim=None, zaman_asimi=90, secenekler=None, etiketler=None, **k):
        self.kw.append((baslik, k))
        return False


def test_geri_alinamaz_kartlar_her_zaman_tiklamali(tmp_path, monkeypatch):
    from lotus import araclar as araclar_modulu
    from lotus import hafiza as hm
    monkeypatch.setattr(hm, "DOSYA", tmp_path / "hafiza.json")
    h = hm.Hafiza()
    h.ekle("Kedim Pamuk", "bilgi")
    onay = SecenekliKw()
    a = {f.__name__: f for f in araclar_modulu.araclari_olustur(h, onay, [])}
    a.update({f.__name__: f for f in uh.UzunHafiza(h).araclar(onay)})
    a["hafizadan_sil"]("Pamuk")
    a["her_seyi_unut"]()
    (uh.KLASOR).mkdir(parents=True, exist_ok=True)
    (uh.KLASOR / "2026-12-20.jsonl").write_text('{"kim": "Sen", "metin": "x"}\n', encoding="utf-8")
    a["konusma_gecmisini_sil"]("hepsi")
    basliklar = {b: k for b, k in onay.kw}
    assert len(basliklar) == 3, basliklar
    assert all(k.get("yalniz_tikla") is True for k in basliklar.values()), basliklar


def test_panelden_silme_kartlari_tiklamali():
    kaynak = (KOK / "lotus" / "hafiza_paneli.py").read_text(encoding="utf-8")
    assert '("Hepsini sil", "Vazgeç"), yalniz_tikla=True)' in kaynak
    assert 'evet = tikla_iste(onay, f"{g:%d.%m.%Y} gününün konuşma kaydı silinsin mi?"' in kaynak


def test_groq_ozeti_kirpilsa_da_dis_icerik_isareti_kapanir():
    from lotus import yedek
    k = yedek.KomutKaydi()
    uzun = dis_icerik.isaretle("internette_ara", "GİZLİ " * 400)
    k.yapilanlar.append(("internette_ara", {"sorgu": "x"}, uzun))
    ozet = k.ozet(300)
    assert dis_icerik.BASLANGIC in ozet and ozet.rstrip().endswith(dis_icerik.BITIS)
    assert len(ozet) < 1000
