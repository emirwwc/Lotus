"""1.4.0 adım 15: çok adımlı görev (lotus/gorev.py). Gerçek dosya işlemleri yalnız geçici klasörde (tmp_path izinli:
conftest), diğer adımlar sahte araçlar. Gerçek Gemini, gerçek tuş, gerçek pencere yok."""
import json
import logging
import threading
import time
from pathlib import Path

import pytest

from lotus import dis_icerik, dosya_islemleri, gorev
from lotus import deneme_modu as dm
from lotus.onay import RED_MESAJI, Hata


class SahteOnay:
    def __init__(self, cevap=True):
        self.cevap, self.kartlar = cevap, []

    def iste(self, baslik, ayrinti, *a, **k):
        self.kartlar.append((baslik, ayrinti, k.get("etiketler")))
        return self.cevap


class Kayit:
    """Sahte eylem araçları: çağrıları kaydeder."""

    def __init__(self):
        self.cagrilar, self.engel, self.basarisiz = [], None, set()
        self.adimda = threading.Event()

    def araclar(self):
        k = self

        def not_al(metin: str) -> str:
            k.cagrilar.append(("not_al", metin))
            if "hata" in metin:
                return Hata("Not kaydedilemedi.")
            return "Not alındı."

        def medya_kontrol(komut: str) -> str:
            k.cagrilar.append(("medya_kontrol", komut))
            k.adimda.set()
            if k.engel is not None:
                k.engel.wait(5)
            return "Medya komutu uygulandı."

        def uygulama_ac(ad: str) -> str:
            k.cagrilar.append(("uygulama_ac", ad))
            return f"{ad} açıldı."
        return [not_al, medya_kontrol, uygulama_ac]


@pytest.fixture
def ortam(tmp_path):
    kayit = Kayit()
    bildirilen = []

    def kur(plan_onayi):
        from lotus.yetenekler import tarayici
        taze = dosya_islemleri.araclar(plan_onayi, None) + tarayici.araclar(plan_onayi, None) + kayit.araclar()
        return {f.__name__: dis_icerik.sar(f, plan_onayi) for f in taze if f.__name__ in gorev.IZINLI}

    def yap(onay):
        return dis_icerik.sar(gorev.araclar(onay, None, kur, bildirilen.append)[0], onay)
    kok = tmp_path / "ev"
    kok.mkdir()
    yield type("O", (), {"kok": kok, "kayit": kayit, "bildirilen": bildirilen, "yap": staticmethod(yap)})
    y = gorev._aktif
    if y is not None:
        y.dur.set()
        if kayit.engel is not None:
            kayit.engel.set()
        y.is_.join(5)


def _adim(arac, aciklama="", **argumanlar):
    return json.dumps({"arac": arac, "argumanlar": argumanlar, "aciklama": aciklama or arac}, ensure_ascii=False)


def _bekle():
    y = gorev._aktif
    if y is not None:
        y.is_.join(10)
        assert not y.is_.is_alive()
    return y


# ---------------------------------------------------------------- izin listesi ve adım sınırı


@pytest.mark.parametrize("arac", ["yazi_yaz", "tus_bas", "dosya_oku", "pano_oku", "ekrana_bak", "kamerayla_bak",
                                  "internette_ara", "klasor_listele", "her_seyi_unut", "hafizadan_sil",
                                  "gorev_calistir", "powershell", "cmd", "geri_al", "tarayici_kisayolu", ""])
def test_izin_listesinde_olmayan_aracla_plan_baştan_reddedilir(ortam, arac):
    onay = SahteOnay()
    sonuc = ortam.yap(onay)("Deneme", [_adim("not_al", metin="a"), _adim(arac, x="y")])
    assert isinstance(sonuc, Hata) and "Plan reddedildi" in sonuc and "adım 2" in sonuc
    assert onay.kartlar == [] and ortam.kayit.cagrilar == []


def test_dokuz_adim_reddedilir_sekiz_kabul(ortam):
    onay = SahteOnay(False)
    dokuz = [_adim("not_al", metin=str(i)) for i in range(9)]
    sonuc = ortam.yap(onay)("Uzun", dokuz)
    assert isinstance(sonuc, Hata) and "en fazla 8" in sonuc and onay.kartlar == []
    assert ortam.yap(onay)("Sekiz", dokuz[:8]) == RED_MESAJI and len(onay.kartlar) == 1


@pytest.mark.parametrize("bozuk", ["{bozuk", '{"arac": "not_al", "fazla": 1}', '"metin"',
                                   '{"arac": "not_al", "argumanlar": [1]}'])
def test_bozuk_adim_reddedilir(ortam, bozuk):
    assert isinstance(ortam.yap(SahteOnay())("B", [bozuk]), Hata)


def test_sozluk_adim_da_kabul(ortam):
    onay = SahteOnay(False)
    ortam.yap(onay)("S", [{"arac": "not_al", "argumanlar": {"metin": "süt"}, "aciklama": "Süt notu"}])
    assert "Süt notu" in onay.kartlar[0][1]


# ---------------------------------------------------------------- ön denetim ve kart


def test_on_denetim_hatalari_kartta_ve_hicbir_sey_calismaz(ortam, tmp_path):
    onay = SahteOnay(True)
    plan = [_adim("dosya_tasi", "Yok olanı taşı", yollar=[str(ortam.kok / "yok.txt")], hedef_klasor=str(ortam.kok)),
            _adim("klasor_olustur", "Windows'a klasör", yol="C:\\Windows\\Lotus_deneme"),
            _adim("adres_ac", "Dosya adresi", adres="file:///C:/Windows/notepad.exe"),
            _adim("not_al", "Eksik", yanlis="x"),
            _adim("medya_kontrol", "Geçersiz", komut="patlat"),
            _adim("not_al", "Sağlam", metin="tamam")]
    sonuc = ortam.yap(onay)("Hatalı plan", plan)
    assert isinstance(sonuc, Hata) and "hiçbir adım çalıştırılmadı" in sonuc
    baslik, kart, etiket = onay.kartlar[0]
    assert baslik.startswith("Bu plan çalıştırılamaz") and etiket == ("Tamam", "Kapat")
    satirlar = kart.splitlines()
    assert sum(1 for s in satirlar if s[:3].strip(". ").isdigit() and " ✗ " in s) == 5
    assert "'yok.txt' bulunamadı" in kart and "bilinmeyen argüman: yanlis" in kart and "6. ✓ Sağlam" in kart
    assert "http ve https" in kart
    assert ortam.kayit.cagrilar == [] and gorev._aktif is None
    assert not Path("C:\\Windows\\Lotus_deneme").exists()


def test_kart_tam_arguman_kume_ve_toplam_etki(ortam):
    for ad in ("a.pdf", "b.pdf", "c.pdf", "not.txt"):
        (ortam.kok / ad).write_text(ad, encoding="utf-8")
    hedef = ortam.kok / "PDF"
    onay = SahteOnay(False)
    ortam.yap(onay)("PDF düzeni", [_adim("klasor_olustur", "PDF klasörü", yol=str(hedef)),
                                   _adim("dosya_tasi", "PDF'leri taşı", yollar=[str(ortam.kok / "*.pdf")],
                                         hedef_klasor=str(hedef)),
                                   _adim("uygulama_ac", "Not defteri", ad="not defteri")])
    baslik, kart, etiket = onay.kartlar[0]
    assert baslik == "Lotus bu planı çalıştırsın mı? PDF düzeni" and etiket == ("Çalıştır", "Vazgeç")
    assert f"yol: {hedef}" in kart  # tam argüman
    assert "3 öğe, 3 dosya: a.pdf, b.pdf, c.pdf" in kart and "hedef klasör önceki adımda oluşacak" in kart
    assert str(ortam.kok / "a.pdf") in kart and "not.txt" not in kart
    assert "Toplam: 1 klasör oluşacak, 3 dosya taşınacak, 1 uygulama açılacak." in kart
    assert not hedef.exists()  # ön denetim hiçbir şey değiştirmez


# ---------------------------------------------------------------- tek onay, onaysız çalışmama


def test_tek_onayla_calisir_adimlar_kart_acmaz(ortam):
    (ortam.kok / "a.txt").write_text("a", encoding="utf-8")
    hedef = ortam.kok / "Arşiv"
    onay = SahteOnay(True)
    sonuc = ortam.yap(onay)("Arşivle", [_adim("klasor_olustur", yol=str(hedef)),
                                        _adim("dosya_tasi", yollar=[str(ortam.kok / "a.txt")], hedef_klasor=str(hedef)),
                                        _adim("not_al", metin="arşivlendi")])
    assert sonuc.startswith("Görev başladı (3 adım)")
    y = _bekle()
    assert len(onay.kartlar) == 1  # dosya_tasi her zaman kart açardı: plan onayıyla açılmadı
    assert (hedef / "a.txt").exists() and not (ortam.kok / "a.txt").exists()
    assert ortam.kayit.cagrilar == [("not_al", "arşivlendi")]
    assert len(y.yapilan) == 3 and "3/3 adım yapıldı" in ortam.bildirilen[0]


def test_onaylanmazsa_hicbir_adim_calismaz(ortam):
    (ortam.kok / "a.txt").write_text("a", encoding="utf-8")
    plan = [_adim("dosya_tasi", yollar=[str(ortam.kok / "a.txt")], hedef_klasor=str(ortam.kok.parent)),
            _adim("not_al", metin="x")]
    assert ortam.yap(SahteOnay(False))("P", plan) == RED_MESAJI
    assert dis_icerik.sar(gorev.araclar(None, None, lambda o: {}, None)[0], None)("P", plan) != "Görev başladı"
    assert isinstance(gorev.araclar(None, None, lambda o: {}, None)[0]("P", [_adim("not_al", metin="x")]), Hata)
    assert (ortam.kok / "a.txt").exists() and ortam.kayit.cagrilar == [] and gorev._aktif is None


def test_plan_onayi_yalniz_yurutme_sirasinda_evet():
    p = gorev.PlanOnayi()
    assert p.iste("x", "y") is False
    p.etkin = True
    assert p.iste("x", "y", secenekler=[("a", "A")]) is True and p.secimler == set()


def test_modelin_kendi_araclari_plan_onayindan_etkilenmez(ortam):
    """Plan çalışırken modelin araçları (gerçek onayla kurulmuş) yine kendi kartını açar."""
    ortam.kayit.engel = threading.Event()
    (ortam.kok / "b.txt").write_text("b", encoding="utf-8")
    ortam.yap(SahteOnay(True))("Uzun", [_adim("medya_kontrol", komut="sonraki"), _adim("not_al", metin="x")])
    assert ortam.kayit.adimda.wait(5)
    model_onayi = SahteOnay(False)
    model_tasi = dis_icerik.sar(dosya_islemleri.araclar(model_onayi, None)[0], model_onayi)
    assert model_tasi([str(ortam.kok / "b.txt")], str(ortam.kok.parent)) == RED_MESAJI
    assert len(model_onayi.kartlar) == 1 and (ortam.kok / "b.txt").exists()
    ortam.kayit.engel.set()
    _bekle()


def test_calisirken_ikinci_plan_reddedilir(ortam):
    ortam.kayit.engel = threading.Event()
    ortam.yap(SahteOnay(True))("Bir", [_adim("medya_kontrol", komut="sonraki")])
    assert ortam.kayit.adimda.wait(5)
    sonuc = ortam.yap(SahteOnay(True))("İki", [_adim("not_al", metin="x")])
    assert isinstance(sonuc, Hata) and "zaten çalışıyor" in sonuc
    ortam.kayit.engel.set()
    _bekle()
    assert ("not_al", "x") not in ortam.kayit.cagrilar


# ---------------------------------------------------------------- dur, süre, ilk hata


def test_dur_ile_adimlar_arasinda_kesilir(ortam):
    ortam.kayit.engel = threading.Event()
    sonuc = ortam.yap(SahteOnay(True))("Kes", [_adim("medya_kontrol", "Duraklat", komut="oynat_duraklat"),
                                               _adim("not_al", "Not", metin="x"),
                                               _adim("uygulama_ac", "Aç", ad="hesap makinesi")])
    assert sonuc.startswith("Görev başladı")  # Live: araç hemen döner, yürütme arka planda
    assert ortam.kayit.adimda.wait(5) and gorev.calisiyor()
    assert gorev.durdur() is True
    ortam.kayit.engel.set()
    _bekle()
    assert ortam.kayit.cagrilar == [("medya_kontrol", "oynat_duraklat")]
    ozet = ortam.bildirilen[0]
    assert "1/3 adım yapıldı" in ozet and "kullanıcı durdurdu" in ozet and "Yapılmayan: 2) Not; 3) Aç." in ozet
    assert gorev.durdur() is False and not gorev.calisiyor()


@pytest.mark.parametrize("soz, beklenen", [("dur", True), ("Dur.", True), ("Lotus, durdur", True),
                                           ("görevi durdur", True), ("iptal", True), ("vazgeç", True),
                                           ("durum ne", False), ("müziği durdur", False), ("dur bakalım şunu", False)])
def test_sesli_dur_kalibi(soz, beklenen):
    assert gorev.dur_istegi_mi(soz) is beklenen


def test_live_sesli_dur_gorevi_keser(ortam):
    from lotus.canli import Canli as CanliOturum
    ortam.kayit.engel = threading.Event()
    ortam.yap(SahteOnay(True))("Live dur", [_adim("medya_kontrol", komut="sonraki"), _adim("not_al", metin="x")])
    assert ortam.kayit.adimda.wait(5)
    o = CanliOturum.__new__(CanliOturum)
    o._sen, o.gecmis, o.kapat_istendi, o._gizli_tur = ["Dur."], [], False, False
    o._yeni_komut = lambda: None
    o.arayuz = type("A", (), {"mesaj": lambda *a: None})()
    o._sen_yaz()
    ortam.kayit.engel.set()
    _bekle()
    assert "kullanıcı durdurdu" in ortam.bildirilen[0] and ("not_al", "x") not in ortam.kayit.cagrilar


def test_adim_zaman_asimi_durdurur_yeniden_denemez(ortam, monkeypatch):
    monkeypatch.setattr(gorev, "ADIM_SURESI", 0.2)
    ortam.kayit.engel = threading.Event()
    ortam.yap(SahteOnay(True))("Yavaş", [_adim("medya_kontrol", komut="sonraki"), _adim("not_al", metin="x")])
    y = gorev._aktif
    y.is_.join(5)
    ortam.kayit.engel.set()
    assert "zaman aşımına" in ortam.bildirilen[0] and ortam.kayit.cagrilar == [("medya_kontrol", "sonraki")]


def test_zaman_asimindan_sonra_gec_biten_dosya_adimi_ayni_grupta_geri_alinir(ortam, monkeypatch):
    import functools
    (ortam.kok / "a.txt").write_text("a", encoding="utf-8")
    hedef = ortam.kok / "Geç"
    birak, bitti = threading.Event(), threading.Event()
    gercek = dosya_islemleri.araclar

    def yavas_araclar(onay=None, arayuz=None):
        liste = []
        for f in gercek(onay, arayuz):
            if f.__name__ == "dosya_tasi":
                def sar(f=f):
                    @functools.wraps(f)
                    def dosya_tasi(*a, **k):
                        birak.wait(5)  # yürütücü zaman aşımına uğrayıp durduktan sonra biter
                        try:
                            return f(*a, **k)
                        finally:
                            bitti.set()
                    return dosya_tasi
                f = sar()
            liste.append(f)
        return liste
    monkeypatch.setattr(dosya_islemleri, "araclar", yavas_araclar)
    monkeypatch.setattr(gorev, "ADIM_SURESI", 0.3)
    ortam.yap(SahteOnay(True))("Geç", [_adim("klasor_olustur", yol=str(hedef)),
                                       _adim("dosya_tasi", yollar=[str(ortam.kok / "a.txt")], hedef_klasor=str(hedef)),
                                       _adim("not_al", metin="x")])
    y = _bekle()
    ozet = ortam.bildirilen[0]
    assert "zaman aşımına" in ozet and "Adım 2 zaman aşımına uğradı ama arka planda bitebilir" in ozet
    assert f"geri_al('{y.grup}')" in ozet and ortam.kayit.cagrilar == []
    assert [k["tur"] for k in dosya_islemleri._kayitlar() if k.get("grup") == y.grup] == ["klasor"]
    birak.set()  # adım şimdi, görev bittikten SONRA tamamlanır
    assert bitti.wait(5)
    time.sleep(0.1)
    assert (hedef / "a.txt").exists()
    gruptakiler = [k for k in dosya_islemleri._kayitlar() if k.get("grup") == y.grup]
    assert len(gruptakiler) == 2  # geç biten taşıma da aynı grupta
    assert dosya_islemleri.geri_al_islemi(y.grup, SahteOnay(True)).startswith("Geri alındı")
    assert (ortam.kok / "a.txt").exists() and not hedef.exists()


def test_toplam_sure_siniri(ortam, monkeypatch):
    monkeypatch.setattr(gorev, "TOPLAM_SURE", 0.0)
    ortam.yap(SahteOnay(True))("Süre", [_adim("not_al", metin="x")])
    _bekle()
    assert "toplam süre" in ortam.bildirilen[0] and ortam.kayit.cagrilar == []


def test_ilk_hatada_durur_ve_dosyalar_grupca_geri_alinir(ortam):
    (ortam.kok / "a.txt").write_text("a", encoding="utf-8")
    (ortam.kok / "b.txt").write_text("b", encoding="utf-8")
    hedef = ortam.kok / "Yeni"
    ortam.yap(SahteOnay(True))("Hata", [
        _adim("klasor_olustur", "Klasör", yol=str(hedef)),
        _adim("dosya_tasi", "Taşı", yollar=[str(ortam.kok / "a.txt"), str(ortam.kok / "b.txt")],
              hedef_klasor=str(hedef)),
        _adim("not_al", "Bozuk not", metin="hata çıksın"),
        _adim("uygulama_ac", "Hiç çalışmamalı", ad="x")])
    y = _bekle()
    assert ortam.kayit.cagrilar == [("not_al", "hata çıksın")]  # yeniden deneme yok, 4. adım yok
    ozet = ortam.bildirilen[0]
    assert "2/4 adım yapıldı" in ozet and "Durma nedeni: adım 3: Not kaydedilemedi." in ozet
    assert "Yapılmayan: 3) Bozuk not; 4) Hiç çalışmamalı." in ozet and f"geri_al('{y.grup}')" in ozet
    kayitlar = [k for k in dosya_islemleri._kayitlar() if k.get("grup") == y.grup]
    assert len(kayitlar) == 2  # klasör + taşıma tek grupta
    geri_onay = SahteOnay(True)
    assert dosya_islemleri.geri_al_islemi(y.grup, geri_onay).startswith("Geri alındı")
    assert len(geri_onay.kartlar) == 1  # hepsi tek kartla
    assert (ortam.kok / "a.txt").exists() and (ortam.kok / "b.txt").exists() and not hedef.exists()


def test_kume_degisirse_o_adimda_durur(ortam):
    (ortam.kok / "a.pdf").write_text("a", encoding="utf-8")
    hedef = ortam.kok / "PDF"
    hedef.mkdir()
    kayit = ortam.kayit
    eski = kayit.araclar

    def araclar():  # 1. adım (not_al) yeni bir PDF oluşturur: 2. adımın kümesi onaydan sonra değişir
        liste = eski()

        def not_al(metin: str) -> str:
            (ortam.kok / "b.pdf").write_text("b", encoding="utf-8")
            kayit.cagrilar.append(("not_al", metin))
            return "Not alındı."
        return [not_al] + liste[1:]
    kayit.araclar = araclar
    ortam.yap(SahteOnay(True))("Küme", [_adim("not_al", metin="x"),
                                        _adim("dosya_tasi", yollar=[str(ortam.kok / "*.pdf")], hedef_klasor=str(hedef))])
    _bekle()
    assert "dosya kümesi onaydan sonra değişti" in ortam.bildirilen[0]
    assert (ortam.kok / "a.pdf").exists() and not (hedef / "a.pdf").exists()


def test_dosya_icerigi_degisirse_de_durur(ortam):
    dosya = ortam.kok / "a.txt"
    dosya.write_text("a", encoding="utf-8")
    kayit, eski = ortam.kayit, ortam.kayit.araclar

    def araclar():
        liste = eski()

        def not_al(metin: str) -> str:
            dosya.write_text("çok daha uzun içerik", encoding="utf-8")
            return "Not alındı."
        return [not_al] + liste[1:]
    kayit.araclar = araclar
    ortam.yap(SahteOnay(True))("İçerik", [_adim("not_al", metin="x"),
                                          _adim("dosya_tasi", yollar=[str(dosya)], hedef_klasor=str(ortam.kok.parent))])
    _bekle()
    assert "dosya kümesi onaydan sonra değişti" in ortam.bildirilen[0] and dosya.exists()


# ---------------------------------------------------------------- kirli tur, Live yolu, log


def test_kirli_turda_kartta_uyari_ve_adimlar_ek_kart_acmaz(ortam):
    dis_icerik.kirlet()
    onay = SahteOnay(True)
    ortam.yap(onay)("Kirli", [_adim("not_al", metin="x"), _adim("uygulama_ac", ad="hesap makinesi")])
    _bekle()
    assert len(onay.kartlar) == 1
    assert onay.kartlar[0][1].startswith("⚠ Bu plan okunan bir içerikten sonra oluşturuldu")
    assert len(ortam.kayit.cagrilar) == 2  # kirliyken her adım ayrıca sorulurdu: plan onayıyla sorulmadı


def test_kirli_turda_reddedilirse_kirli_red(ortam):
    dis_icerik.kirlet()
    assert ortam.yap(SahteOnay(False))("Kirli", [_adim("not_al", metin="x")]) == dis_icerik.KIRLI_RED


def test_live_yolu_arac_hemen_doner_ozet_sistem_mesajiyla_gelir(ortam):
    from lotus.yardimci import sistem_mesaji
    ortam.kayit.engel = threading.Event()
    bas = time.monotonic()
    sonuc = ortam.yap(SahteOnay(True))("Live", [_adim("medya_kontrol", komut="sonraki")])
    assert time.monotonic() - bas < 2 and sonuc.startswith("Görev başladı") and "[Sistem]" in sonuc
    assert ortam.bildirilen == []  # henüz bitmedi
    ortam.kayit.engel.set()
    _bekle()
    metin = sistem_mesaji(("gorev", ortam.bildirilen[0]))
    assert metin.startswith("[Sistem] Kullanıcının onayladığı çok adımlı görev bitti") and "1/1 adım" in metin


def test_beyin_cevap_veremezse_ozet_yalin_soylenir():
    import main
    ozet = ("Çok adımlı görev 'X': 1/2 adım yapıldı. Durma nedeni: adım 2: hata. Dosya adımları tek grupta. "
            "Kullanıcıya hepsini geri almayı teklif et. Bunu kullanıcıya kısaca söyle; uydurma.")
    assert main.gorev_ozeti_sozlu(ozet) == "Çok adımlı görev 'X': 1/2 adım yapıldı. Durma nedeni: adım 2: hata."


def test_logda_arguman_yol_ve_dosya_adi_yok(ortam, caplog):
    gizli = ortam.kok / "gizli-belge-123.txt"
    gizli.write_text("x", encoding="utf-8")
    caplog.set_level(logging.INFO, logger="lotus.gorev")
    ortam.yap(SahteOnay(True))("Gizli başlık", [
        _adim("not_al", "Gizli açıklama", metin="özel not metni"),
        _adim("dosya_tasi", yollar=[str(gizli)], hedef_klasor=str(ortam.kok.parent))])
    _bekle()
    ortam.yap(SahteOnay(False))("Gizli 2", [_adim("not_al", metin="ret metni")])
    ortam.yap(SahteOnay())("Gizli 3", [_adim("dosya_oku", yol=str(gizli))])
    metin = "\n".join(r.getMessage() for r in caplog.records)
    assert "Görev: 2 adım, 2 yapıldı, sonuç: tamam, araçlar: not_al,dosya_tasi" in metin
    for yasak in ("gizli-belge", str(ortam.kok), "özel not", "Gizli", "ret metni", "dosya_oku"):
        assert yasak not in metin, yasak


# ---------------------------------------------------------------- kayıt, deneme modu


def test_main_plan_araclari_izin_listesinin_tamami():
    from test_dis_icerik import _tum_araclar
    araclar = {f.__name__: f for f in _tum_araclar()}
    g = araclar["gorev_calistir"]
    assert dis_icerik.RISK["gorev_calistir"] == ("ic", "sistem") and g.kendi_onayi
    p = gorev.PlanOnayi()
    plan = g.kur(p)
    assert set(plan) == set(gorev.IZINLI)
    assert all(plan[ad] is not araclar.get(ad) for ad in plan)  # modelin araçlarından ayrı örnekler


def test_plan_onayi_yalniz_gorev_modulunde():
    kok = Path(gorev.__file__).resolve().parent
    kullanan = {p.name for p in kok.rglob("*.py") if "PlanOnayi" in p.read_text(encoding="utf-8")}
    assert kullanan == {"gorev.py"}


@pytest.mark.parametrize("metin", ["önce indirilenleri düzenle sonra klasörü aç", "çok adımlı bir görev yap",
                                   "bir plan kur"])
def test_deneme_modu_plan_kuramaz(metin):
    cevap = dm.Anlayici({}).cevapla(metin)
    assert "Çok adımlı görevler için anahtar gerekiyor" in cevap


@pytest.mark.parametrize("metin, niyet", [("5 dakika sonra çayı hatırlat", "hatirlatici"),
                                         ("sonraki şarkı", "medya"), ("önce sesi aç", "ses_yukselt")])
def test_deneme_eski_niyetler_bozulmadi(metin, niyet):
    assert dm.Anlayici({}).anla(metin).ad == niyet
