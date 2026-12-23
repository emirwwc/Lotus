"""1.4.0 adım 10: dosya işlemleri + geri al (lotus/dosya_islemleri.py). GÜVENLİK TESTİ.
Yalnız geçici klasör; Geri Dönüşüm Kutusu sahte (gerçek kutuya hiçbir şey gitmez), kayıt defteri yalnız sahteyle."""
import json
import logging
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from lotus import dis_icerik, dosya_islemleri as di, onay as onay_mod, yollar
from lotus.onay import RED_MESAJI, Hata

ADLAR = ("dosya_tasi", "dosya_kopyala", "yeniden_adlandir", "klasor_olustur", "geri_donusum_kutusuna_at", "geri_al")


class SahteOnay:
    def __init__(self, cevap=True):
        self.cevap, self.kartlar = cevap, []

    def iste(self, baslik, ayrinti, **_):
        self.kartlar.append((baslik, onay_mod._uyarili(ayrinti)))  # gerçek Onay gibi: kirliyken ⚠ eklenir
        return self.cevap


class SahteArayuz:
    def __init__(self):
        self.bildirimler = []

    def dosya_bildirimi(self, metin, kimlik):
        self.bildirimler.append((metin, kimlik))


class SahteKutu:
    """Öğeleri geçici bir 'kutu' klasörüne taşır; geri getirir. Gerçek Geri Dönüşüm Kutusu'na dokunmaz."""

    def __init__(self, klasor: Path):
        self.klasor, self.icerik, self.engel_metni, self.atilan = klasor, {}, None, []
        klasor.mkdir(parents=True, exist_ok=True)

    def engel(self, yol, boyut):
        return self.engel_metni

    def at(self, yollar_):
        for p in yollar_:
            hedef = self.klasor / f"$R{len(self.icerik)}"
            os.rename(p, hedef)
            self.icerik[os.path.normcase(str(p))] = hedef
            self.atilan.append(Path(p))
        return None

    def geri_getir(self, orijinal, zaman):
        yer = self.icerik.pop(os.path.normcase(str(orijinal)), None)
        if yer is None:
            return None
        hedef = di.benzersiz(Path(orijinal))
        os.rename(yer, hedef)
        return hedef


@pytest.fixture
def ortam(tmp_path, monkeypatch):
    kok, disari = tmp_path / "d" / "izinli", tmp_path / "d" / "disari"
    (kok / "Belgeler").mkdir(parents=True)
    (kok / "Arsiv").mkdir()
    disari.mkdir()
    monkeypatch.setattr(yollar, "ek_klasorler", lambda: [kok])
    kutu = SahteKutu(tmp_path / "kutu")
    monkeypatch.setattr(di, "KUTU", kutu)
    return kok, disari, kutu


def _araclar(onay=None, arayuz=None):
    return {f.__name__: dis_icerik.sar(f, onay) for f in di.araclar(onay, arayuz)}


def _yaz(yol: Path, metin="içerik") -> Path:
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    return yol


def _gunluk() -> list:
    return json.loads(Path(di.GUNLUK).read_text(encoding="utf-8")) if Path(di.GUNLUK).exists() else []


# ---------------------------------------------------------------- kayıt ve sınıflar


def test_araclar_risk_tablosunda_ic_sistem_ve_kendi_kartini_acar():
    assert {f.__name__ for f in di.araclar()} == set(ADLAR)
    for f in di.araclar():
        assert dis_icerik.RISK[f.__name__] == ("ic", "sistem") and f.kendi_onayi is True


def test_kalici_silen_bir_yol_yok():
    """Kaynakta kullanıcı dosyasını kalıcı silen tek yer sürücüler arası taşımada doğrulanmış kopyadan sonra kaynağın
    kaldırılması; kutuya atma SHFileOperation + FOF_ALLOWUNDO."""
    kaynak = Path(di.__file__).read_text(encoding="utf-8")
    assert "FOF_ALLOWUNDO | FOF_NOCONFIRMATION" in kaynak and "FOF_WANTNUKEWARNING" in kaynak
    assert "send2trash" not in kaynak and "os.unlink" not in kaynak
    silme = [s for s in kaynak.splitlines() if re.search(r"shutil\.rmtree\(|os\.remove\(", s)]
    # _geri_temizle (bu işlemde yarattığımız yarım kopya, yalnız kutu yoksa: 2), _kaynagi_kaldir (_tasi_bir'de boyut +
    # SHA-256 ile doğrulanmış kaynak: klasör, dosya, salt okunur dosyada öznitelik kaldırılınca bir kez daha: 3), $I
    assert len(silme) == 6, silme


# ---------------------------------------------------------------- taşı


def test_tasi_her_zaman_onay_ister_uzerine_yazmaz_ve_geri_alinir(ortam):
    kok, _, _ = ortam
    a1, a2 = _yaz(kok / "rapor.txt", "yeni"), _yaz(kok / "not.md")
    eski = _yaz(kok / "Belgeler" / "rapor.txt", "eski")
    onay, ar = SahteOnay(), SahteArayuz()
    sonuc = _araclar(onay, ar)["dosya_tasi"]([str(a1), str(a2)], str(kok / "Belgeler"))
    assert sonuc == "2 dosya Belgeler klasörüne taşındı."
    assert eski.read_text(encoding="utf-8") == "eski"  # üzerine yazılmadı
    assert (kok / "Belgeler" / "rapor (2).txt").read_text(encoding="utf-8") == "yeni"
    baslik, kart = onay.kartlar[0]
    assert baslik == "Lotus bunları taşısın mı?" and "2 öğe" in kart and "• rapor.txt" in kart
    assert "yeni adla gelecek (ör. rapor (2).txt)" in kart and "Hedef:" in kart
    assert ar.bildirimler[0][0] == "2 dosya taşındı"
    assert _araclar(onay)["geri_al"](ar.bildirimler[0][1]) == "Geri alındı (2 öğe)."
    assert a1.read_text(encoding="utf-8") == "yeni" and a2.exists() and eski.read_text(encoding="utf-8") == "eski"
    assert not (kok / "Belgeler" / "rapor (2).txt").exists()


def test_tasi_reddedilirse_hicbir_sey_olmaz(ortam):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt")
    assert _araclar(SahteOnay(False))["dosya_tasi"]([str(a)], str(kok / "Belgeler")) == RED_MESAJI
    assert a.exists() and _gunluk() == []


def test_tasi_onay_ekrani_yoksa_yapmaz(ortam):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt")
    assert isinstance(_araclar(None)["dosya_tasi"]([str(a)], str(kok / "Belgeler")), Hata) and a.exists()


def test_kirli_turda_kartta_uyari_ve_ikinci_kart_yok(ortam):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt")
    dis_icerik.kirlet()
    onay = SahteOnay()
    _araclar(onay)["dosya_tasi"]([str(a)], str(kok / "Belgeler"))
    assert len(onay.kartlar) == 1 and onay.kartlar[0][1].startswith(dis_icerik.UYARI)
    dis_icerik.kirlet()
    onay2 = SahteOnay(False)
    assert _araclar(onay2)["klasor_olustur"](str(kok / "Yeni")) == dis_icerik.KIRLI_RED
    assert not (kok / "Yeni").exists() and onay2.kartlar[0][1].startswith(dis_icerik.UYARI)


def test_klasor_kendi_icine_tasinamaz(ortam):
    kok, _, _ = ortam
    (kok / "Arsiv" / "Alt").mkdir()
    sonuc = _araclar(SahteOnay())["dosya_tasi"]([str(kok / "Arsiv")], str(kok / "Arsiv" / "Alt"))
    assert isinstance(sonuc, Hata) and "kendi içine" in sonuc


def test_suruculer_arasi_tasima_kopyalar_dogrular_sonra_kaynagi_kaldirir(ortam, monkeypatch):
    kok, _, _ = ortam
    klasor = kok / "Proje"
    _yaz(klasor / "a.txt", "1")
    _yaz(klasor / "alt" / "b.txt", "22")
    monkeypatch.setattr(di, "_surucu", lambda p: "e:" if "Arsiv" in str(p) else "c:")
    onay = SahteOnay()
    sonuc = _araclar(onay)["dosya_tasi"]([str(klasor)], str(kok / "Arsiv"))
    assert sonuc.startswith("1 klasör") and not klasor.exists()
    assert (kok / "Arsiv" / "Proje" / "alt" / "b.txt").read_text(encoding="utf-8") == "22"
    assert "Başka bir sürücüye taşınıyor" in onay.kartlar[0][1]


def test_suruculer_arasi_dogrulama_bozulursa_kaynak_kalir(ortam, monkeypatch):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt")
    monkeypatch.setattr(di, "_surucu", lambda p: "e:" if "Arsiv" in str(p) else "c:")
    monkeypatch.setattr(di, "_dogrula", lambda k, h, ozetler=None: False)
    sonuc = _araclar(SahteOnay())["dosya_tasi"]([str(a)], str(kok / "Arsiv"))
    assert isinstance(sonuc, Hata) and a.exists() and not (kok / "Arsiv" / "a.txt").exists()


# ---------------------------------------------------------------- kopyala


def test_kopyala_temiz_oturumda_onaysiz_uzerine_yazmaz_geri_al_kutuya_atar(ortam):
    kok, _, kutu = ortam
    a = _yaz(kok / "a.txt", "asıl")
    _yaz(kok / "Belgeler" / "a.txt", "orada")
    onay, ar = SahteOnay(), SahteArayuz()
    assert _araclar(onay, ar)["dosya_kopyala"]([str(a)], str(kok / "Belgeler")) == "1 dosya Belgeler klasörüne kopyalandı."
    assert onay.kartlar == [] and a.read_text(encoding="utf-8") == "asıl"
    kopya = kok / "Belgeler" / "a (2).txt"
    assert kopya.read_text(encoding="utf-8") == "asıl" and (kok / "Belgeler" / "a.txt").read_text(encoding="utf-8") == "orada"
    assert _araclar(onay)["geri_al"]() == "Geri alındı (1 öğe)."
    assert not kopya.exists() and kutu.atilan == [kopya]  # kopya kalıcı silinmedi, kutuya gitti
    assert a.exists()


def test_kopyada_buyuk_ve_bulut_uyarisi_icin_kart_acilir(ortam, monkeypatch):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt", "x" * 100)
    monkeypatch.setattr(di, "BUYUK", 10)
    onay = SahteOnay()
    _araclar(onay)["dosya_kopyala"]([str(a)], str(kok / "Belgeler"))
    assert "⚠ Toplam 100 bayt" in onay.kartlar[0][1]
    monkeypatch.setattr(di, "BUYUK", 2 * 1024 ** 3)
    monkeypatch.setattr(di, "_BULUTTA", 0x20)  # ARŞİV özniteliği: yeni dosyalarda açık; "bulutta" taklidi
    onay = SahteOnay()
    _araclar(onay)["dosya_kopyala"]([str(a)], str(kok / "Arsiv"))
    assert "yalnız OneDrive bulutunda" in onay.kartlar[0][1] and "indirilecek" in onay.kartlar[0][1]


def test_kopya_bagliti_iceren_klasoru_kopyalamaz(ortam):
    import _winapi
    kok, disari, _ = ortam
    _yaz(disari / "gizli.txt")
    (kok / "K").mkdir()
    _winapi.CreateJunction(str(disari), str(kok / "K" / "bag"))
    try:
        sonuc = _araclar(SahteOnay())["dosya_kopyala"]([str(kok / "K")], str(kok / "Belgeler"))
        assert isinstance(sonuc, Hata) and "bağlantı" in sonuc and not (kok / "Belgeler" / "K").exists()
    finally:
        os.rmdir(kok / "K" / "bag")


# ---------------------------------------------------------------- yeniden adlandır


def test_yeniden_adlandir_uzanti_degisimi_kartta(ortam):
    kok, _, _ = ortam
    a = _yaz(kok / "notlar.txt")
    onay = SahteOnay()
    assert _araclar(onay)["yeniden_adlandir"](str(a), "notlar.md") == "Adı 'notlar.md' oldu."
    assert "⚠ Uzantı değişiyor: .txt → .md" in onay.kartlar[0][1]
    assert (kok / "notlar.md").exists()
    _araclar(onay)["geri_al"]()
    assert a.exists() and not (kok / "notlar.md").exists()


@pytest.mark.parametrize("yeni", ["calistir.bat", "a.txt.exe", "x.PS1", "kisayol.lnk", "betik.vbs", "a.cmd"])
def test_yeniden_adlandirma_calistirilabilir_uzantiya_cevrilemez(ortam, yeni):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt")
    onay = SahteOnay()
    sonuc = _araclar(onay)["yeniden_adlandir"](str(a), yeni)
    assert isinstance(sonuc, Hata) and "uzantısına" in sonuc and onay.kartlar == [] and a.exists()


@pytest.mark.parametrize("yeni, parca", [
    ("a.bat.", "nokta"), ("a.txt ", "nokta"), ("alt\\a.txt", "karakter"), ("a:b.txt", "karakter"),
    ("CON", "ayrılmış"), ("nul.txt", "ayrılmış"), ("", "boş"), ("..", "boş"),
])
def test_yeniden_adlandirmada_gecersiz_adlar(ortam, yeni, parca):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt")
    sonuc = _araclar(SahteOnay())["yeniden_adlandir"](str(a), yeni)
    assert isinstance(sonuc, Hata) and parca in sonuc and a.exists()


def test_yeniden_adlandirmada_ayni_ad_varsa_2_eki(ortam):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt", "a")
    _yaz(kok / "b.txt", "b")
    onay = SahteOnay()
    assert _araclar(onay)["yeniden_adlandir"](str(a), "b.txt") == "Adı 'b (2).txt' oldu."
    assert (kok / "b.txt").read_text(encoding="utf-8") == "b" and "yeni ad: b (2).txt" in onay.kartlar[0][1]


def test_yalniz_harf_buyuklugu_degisir(ortam):
    kok, _, _ = ortam
    a = _yaz(kok / "rapor.txt")
    assert _araclar(SahteOnay())["yeniden_adlandir"](str(a), "Rapor.txt") == "Adı 'Rapor.txt' oldu."
    assert [p.name for p in kok.iterdir() if p.is_file()] == ["Rapor.txt"]


# ---------------------------------------------------------------- klasör oluştur


def test_klasor_olustur_onaysiz_ic_ice_ve_geri_al(ortam):
    kok, _, _ = ortam
    onay, ar = SahteOnay(), SahteArayuz()
    hedef = kok / "Belgeler" / "2026" / "Faturalar"
    assert _araclar(onay, ar)["klasor_olustur"](str(hedef)) == "'Faturalar' klasörü 2026 içinde oluşturuldu."
    assert hedef.is_dir() and onay.kartlar == [] and ar.bildirimler[0][0] == "1 klasör oluşturuldu"
    assert _araclar(onay)["klasor_olustur"](str(hedef)) == "'Faturalar (2)' klasörü 2026 içinde oluşturuldu."
    assert _araclar(onay)["geri_al"]() == "Geri alındı (1 öğe)."
    assert not (kok / "Belgeler" / "2026" / "Faturalar (2)").exists()
    assert _araclar(onay)["geri_al"]() == "Geri alındı (2 öğe)."
    assert not (kok / "Belgeler" / "2026").exists()


def test_bos_olmayan_klasoru_geri_alirken_sorar_ve_kutuya_atar(ortam):
    kok, _, kutu = ortam
    onay = SahteOnay(False)
    _araclar(onay)["klasor_olustur"](str(kok / "Yeni"))
    _yaz(kok / "Yeni" / "sonradan.txt")
    assert _araclar(onay)["geri_al"]() == RED_MESAJI
    assert (kok / "Yeni" / "sonradan.txt").exists() and "değişmiş" in onay.kartlar[-1][1]
    onay.cevap = True
    _araclar(onay)["geri_al"]()
    assert not (kok / "Yeni").exists() and kutu.atilan == [kok / "Yeni"]


# ---------------------------------------------------------------- Geri Dönüşüm Kutusu


def test_kutuya_at_her_zaman_sorar_ve_geri_getirir(ortam):
    kok, _, kutu = ortam
    a, b = _yaz(kok / "a.txt", "A"), _yaz(kok / "Arsiv" / "b.txt", "B")
    onay, ar = SahteOnay(), SahteArayuz()
    assert _araclar(onay, ar)["geri_donusum_kutusuna_at"]([str(a), str(b)]) == "2 dosya Geri Dönüşüm Kutusu'na atıldı."
    assert not a.exists() and not b.exists() and len(kutu.icerik) == 2
    assert onay.kartlar[0][0] == "Lotus bunları Geri Dönüşüm Kutusu'na atsın mı?"
    assert ar.bildirimler[0][0] == "2 dosya Geri Dönüşüm Kutusu'na atıldı"
    _yaz(kok / "a.txt", "o arada yeni")  # eski yer doluysa üzerine yazılmaz
    assert _araclar(onay)["geri_al"]() == "Geri alındı (2 öğe)."
    assert (kok / "a (2).txt").read_text(encoding="utf-8") == "A" and b.read_text(encoding="utf-8") == "B"
    assert (kok / "a.txt").read_text(encoding="utf-8") == "o arada yeni"


@pytest.mark.parametrize("engel", ["Bu sürücüde (USB bellek, …) Geri Dönüşüm Kutusu yok; silmiyorum.",
                                   "Geri Dönüşüm Kutusu bu bilgisayarda ilkeyle kapatılmış"])
def test_kutu_yoksa_hic_silmez_ve_nedenini_soyler(ortam, engel):
    kok, _, kutu = ortam
    a = _yaz(kok / "a.txt")
    kutu.engel_metni = engel
    onay = SahteOnay()
    sonuc = _araclar(onay)["geri_donusum_kutusuna_at"]([str(a)])
    assert isinstance(sonuc, Hata) and sonuc == engel and a.exists() and onay.kartlar == [] and kutu.atilan == []


def test_kutudan_geri_gelmezse_durust_soyler(ortam):
    kok, _, kutu = ortam
    a = _yaz(kok / "a.txt")
    _araclar(SahteOnay())["geri_donusum_kutusuna_at"]([str(a)])
    kutu.icerik.clear()  # kullanıcı kutuyu boşaltmış
    sonuc = _araclar(SahteOnay())["geri_al"]()
    assert isinstance(sonuc, Hata) and "elle geri yükleyebilirsin" in sonuc


def _gercek_kutu(monkeypatch, surucu_turu=di.DRIVE_FIXED, kayit=None, kutu_var=True, guid="{ab-12}"):
    monkeypatch.setattr(yollar, "_surucu_turu", lambda kok: surucu_turu)
    monkeypatch.setattr(di, "_kayit_degeri", lambda kovan, anahtar, ad: (kayit or {}).get((kovan, ad)))
    monkeypatch.setattr(di, "_hacim_kimligi", lambda kok: guid)
    monkeypatch.setattr(di, "_kutu_var", lambda kok: kutu_var)
    return di.GeriDonusumKutusu()


@pytest.mark.parametrize("ayar, parca", [
    ({"surucu_turu": 2}, "USB"), ({"surucu_turu": 4}, "USB bellek, hafıza kartı, ağ"),
    ({"kayit": {("HKCU", "NoRecycleFiles"): 1}}, "ilkeyle"), ({"kayit": {("HKLM", "NoRecycleFiles"): 1}}, "ilkeyle"),
    ({"kayit": {("HKCU", "NukeOnDelete"): 1}}, "hemen siliniyor"),
    ({"kayit": {("HKCU", "MaxCapacity"): 1}}, "sığmaz"), ({"kutu_var": False}, "ulaşamadım"),
])
def test_gercek_kutu_engelleri(monkeypatch, tmp_path, ayar, parca):
    kutu = _gercek_kutu(monkeypatch, **ayar)
    assert parca in (kutu.engel(tmp_path / "a.txt", 2 * 1024 * 1024) or "")


def test_gercek_kutu_engelsiz(monkeypatch, tmp_path):
    assert _gercek_kutu(monkeypatch).engel(tmp_path / "a.txt", 10) is None


def _i_dosyasi(yol: Path, orijinal: str, zaman: float, surum=2):
    ft = int((zaman + 11644473600) * 1e7)
    ad = (orijinal + "\0").encode("utf-16-le")
    if surum == 2:
        govde = (2).to_bytes(8, "little") + (5).to_bytes(8, "little") + ft.to_bytes(8, "little") \
            + (len(ad) // 2).to_bytes(4, "little") + ad
    else:
        govde = (1).to_bytes(8, "little") + (5).to_bytes(8, "little") + ft.to_bytes(8, "little") + ad.ljust(520, b"\0")
    yol.write_bytes(govde)


@pytest.mark.parametrize("surum", [1, 2])
def test_gercek_kutudan_geri_getirme_i_kaydi_okunur(tmp_path, monkeypatch, surum):
    """$Recycle.Bin taklidi geçici klasörde: $I kaydındaki özgün yol ve zamanla $R öğesi yerine taşınır."""
    kutu_klasoru = tmp_path / "kutu" / "S-1-5-21"
    kutu_klasoru.mkdir(parents=True)
    orijinal = tmp_path / "Belgeler" / "rapor.txt"
    orijinal.parent.mkdir()
    zaman = datetime.now().timestamp()
    _i_dosyasi(kutu_klasoru / "$IAB12CD.txt", str(orijinal), zaman, surum)
    (kutu_klasoru / "$RAB12CD.txt").write_text("rapor", encoding="utf-8")
    _i_dosyasi(kutu_klasoru / "$IESKI00.txt", str(orijinal), zaman - 3600, surum)  # daha önce silinmiş başka sürüm
    (kutu_klasoru / "$RESKI00.txt").write_text("eski", encoding="utf-8")
    kutu = di.GeriDonusumKutusu()
    monkeypatch.setattr(kutu, "klasorler", lambda surucu: [kutu_klasoru])
    assert kutu.geri_getir(orijinal, zaman - 1) == orijinal
    assert orijinal.read_text(encoding="utf-8") == "rapor" and not (kutu_klasoru / "$IAB12CD.txt").exists()
    assert (kutu_klasoru / "$RESKI00.txt").exists()  # eski kayda dokunulmadı
    assert kutu.geri_getir(tmp_path / "baska.txt", zaman - 1) is None


def test_shfileoperation_yapisi_64_bit_hizalamali():
    import ctypes
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(di._SHFILEOPSTRUCTW) == 56 and di._SHFILEOPSTRUCTW.fFlags.offset == 32


# ---------------------------------------------------------------- toplu sınır ve kart


def test_toplu_islemde_kartta_ilk_10_ad_ve_boyut(ortam):
    kok, _, _ = ortam
    dosyalar = [str(_yaz(kok / f"f{i:02}.txt", "x" * 1024)) for i in range(14)]
    onay = SahteOnay()
    _araclar(onay)["dosya_tasi"](dosyalar, str(kok / "Arsiv"))
    kart = onay.kartlar[0][1]
    assert kart.startswith("14 öğe · 14,0 KB") and "• f09.txt" in kart and "f10.txt" not in kart
    assert "… ve 4 öğe daha" in kart and len(onay.kartlar) == 1


def test_200_dosya_siniri(ortam):
    kok, _, _ = ortam
    klasor = kok / "Cok"
    for i in range(di.SINIR + 1):
        _yaz(klasor / f"{i}.txt", "")
    onay = SahteOnay()
    for arac, arg in (("dosya_tasi", ([str(klasor)], str(kok / "Arsiv"))), ("dosya_kopyala", ([str(klasor)], str(kok / "Arsiv"))),
                      ("geri_donusum_kutusuna_at", ([str(klasor)],))):
        sonuc = _araclar(onay)[arac](*arg)
        assert isinstance(sonuc, Hata) and "En fazla 200" in sonuc, arac
    assert onay.kartlar == [] and klasor.exists()
    (klasor / "0.txt").unlink()
    assert _araclar(onay)["dosya_kopyala"]([str(klasor)], str(kok / "Arsiv")).startswith("1 klasör")


# ---------------------------------------------------------------- yasak yollar


def test_yasak_yollarda_hicbir_arac_calismaz(ortam):
    kok, disari, _ = ortam
    d = _yaz(disari / "d.txt")
    i = _yaz(kok / "i.txt")
    pf = _yaz(kok / "Program Files" / "x.txt")
    env = _yaz(kok / ".env")
    onay = SahteOnay()
    a = _araclar(onay)
    from lotus import yollar as y
    y_kokler = y._yasak_kokler
    try:
        y._yasak_kokler = lambda: y_kokler() + [(kok / "Program Files", "Program Files")]
        denemeler = [
            ("dosya_tasi", ([str(d)], str(kok / "Belgeler"))), ("dosya_tasi", ([str(i)], str(disari))),
            ("dosya_tasi", ([str(pf)], str(kok / "Belgeler"))), ("dosya_tasi", ([str(i)], str(kok / "Program Files"))),
            ("dosya_kopyala", ([str(d)], str(kok / "Belgeler"))), ("dosya_kopyala", ([str(i)], str(disari))),
            ("dosya_kopyala", ([str(env)], str(kok / "Belgeler"))),
            ("yeniden_adlandir", (str(d), "x.txt")), ("yeniden_adlandir", (str(env), "env.txt")),
            ("yeniden_adlandir", (str(kok), "Baska")),  # izinli kökün kendisi
            ("klasor_olustur", (str(disari / "Yeni"),)), ("klasor_olustur", (str(kok / "Program Files" / "Yeni"),)),
            ("klasor_olustur", (f"{kok}\\..\\Yeni",)),
            ("geri_donusum_kutusuna_at", ([str(d)],)), ("geri_donusum_kutusuna_at", ([str(kok)],)),
            ("geri_donusum_kutusuna_at", ([str(pf)],)), ("geri_donusum_kutusuna_at", (["\\\\sunucu\\pay\\a.txt"],)),
        ]
        for arac, arg in denemeler:
            assert isinstance(a[arac](*arg), Hata), (arac, arg)
    finally:
        y._yasak_kokler = y_kokler
    assert onay.kartlar == [] and d.exists() and i.exists() and pf.exists() and env.exists()
    assert not (disari / "Yeni").exists() and not (kok / "Program Files" / "Yeni").exists()


# ---------------------------------------------------------------- geri al: değişmiş hedef, grup, günlük


def test_hedef_degistiyse_geri_almadan_once_sorar(ortam):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt", "ilk")
    onay = SahteOnay()
    _araclar(onay)["dosya_tasi"]([str(a)], str(kok / "Belgeler"))
    tasinan = kok / "Belgeler" / "a.txt"
    tasinan.write_text("sonradan değişti", encoding="utf-8")
    os.utime(tasinan, ns=(1, 1))
    onay.cevap = False
    assert _araclar(onay)["geri_al"]() == RED_MESAJI and tasinan.exists()
    assert "⚠ 1 öğe işlemden sonra değişmiş: a.txt" in onay.kartlar[-1][1]
    onay.cevap = True
    assert _araclar(onay)["geri_al"]() == "Geri alındı (1 öğe)."
    assert a.read_text(encoding="utf-8") == "sonradan değişti"


def test_degismemis_hedefte_geri_al_sormaz(ortam):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt")
    onay = SahteOnay()
    _araclar(onay)["dosya_kopyala"]([str(a)], str(kok / "Belgeler"))
    _araclar(onay)["geri_al"]()
    assert onay.kartlar == []


def test_yerinde_olmayan_oge_atlanir_ve_iki_kez_geri_alinmaz(ortam):
    kok, _, _ = ortam
    a, b = _yaz(kok / "a.txt"), _yaz(kok / "b.txt")
    _araclar(SahteOnay())["dosya_tasi"]([str(a), str(b)], str(kok / "Belgeler"))
    (kok / "Belgeler" / "b.txt").unlink()  # kullanıcı silmiş
    onay = SahteOnay()
    assert _araclar(onay)["geri_al"]() == "Geri alındı (1 öğe)."
    assert onay.kartlar == []  # eksik öğe atlanır; değişen yoksa sorulmaz
    assert a.exists()
    assert isinstance(_araclar(onay)["geri_al"](), Hata)


def test_grup_kimligi_birlikte_geri_alinir(ortam):
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt")
    di._kaydet("klasor", [{"sonra": str(kok / "G1"), "imza": None}], grup="gorev-1")
    (kok / "G1").mkdir()
    os.rename(a, kok / "G1" / "a.txt")
    di._kaydet("tasi", [{"once": str(a), "sonra": str(kok / "G1" / "a.txt"), "imza": di.imza(kok / "G1" / "a.txt")}],
               grup="gorev-1")
    assert di.geri_al_islemi("", SahteOnay()) == "Geri alındı (2 öğe)."
    assert a.exists() and not (kok / "G1").exists()
    assert all(k["grup"] == "gorev-1" and k["geri_alindi"] for k in _gunluk())


def test_gunluk_son_50_ve_7_gun(ortam):
    kok, _, _ = ortam
    eski = (datetime.now() - timedelta(days=8)).isoformat(timespec="seconds")
    Path(di.GUNLUK).write_text(json.dumps([{"id": "eski", "grup": None, "zaman": eski, "tur": "klasor", "ogeler": [],
                                            "geri_alindi": False}]), encoding="utf-8")
    for i in range(55):
        di._kaydet("klasor", [{"sonra": str(kok / f"k{i}"), "imza": None}])
    kayitlar = _gunluk()
    assert len(kayitlar) == 50 and "eski" not in {k["id"] for k in kayitlar}
    assert kayitlar[-1]["ogeler"][0]["sonra"].endswith("k54")
    assert set(kayitlar[0]) == {"id", "grup", "zaman", "tur", "ogeler", "geri_alindi"}
    assert isinstance(di.geri_al_islemi("eski", None), Hata)  # 7 günden eski: yok sayılır


def test_geri_alinacak_islem_yoksa(ortam):
    assert _araclar(SahteOnay())["geri_al"]() == "Geri alınacak bir dosya işlemi yok (son 7 gün)."


# ---------------------------------------------------------------- log


def test_logda_dosya_adi_ve_yol_yok(ortam, caplog):
    kok, _, _ = ortam
    a = _yaz(kok / "GizliProjeAdi.txt")
    onay = SahteOnay()
    with caplog.at_level(logging.DEBUG):
        a_ = _araclar(onay)
        a_["dosya_kopyala"]([str(a)], str(kok / "Belgeler"))
        a_["dosya_tasi"]([str(a)], str(kok / "Arsiv"))
        a_["yeniden_adlandir"](str(kok / "Arsiv" / "GizliProjeAdi.txt"), "BaskaGizliAd.txt")
        a_["klasor_olustur"](str(kok / "OzelKlasorAdi"))
        a_["geri_donusum_kutusuna_at"]([str(kok / "Belgeler" / "GizliProjeAdi.txt")])
        a_["geri_al"]()
    metin = "\n".join(r.getMessage() for r in caplog.records)
    assert "Dosya işlemi: kopyala, 1 öğe" in metin and "Dosya işlemi: geri al, 1 öğe" in metin
    for gizli in ("GizliProjeAdi", "BaskaGizliAd", "OzelKlasorAdi", str(kok), "izinli"):
        assert gizli not in metin, gizli


def test_kisalt_ev_klasorunu_tilde_yapar(monkeypatch, tmp_path):
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "Kullanici"))
    assert yollar.kisalt(tmp_path / "Kullanici" / "Belgeler") == "~\\Belgeler"
    assert yollar.kisalt(tmp_path / "Baska") == str(tmp_path / "Baska")


# ---------------------------------------------------------------- HUD bildirimi + Api


def test_api_geri_al_dugmesi(ortam):
    from lotus import arayuz
    kok, _, _ = ortam
    a = _yaz(kok / "a.txt")
    ar = SahteArayuz()
    _araclar(SahteOnay(), ar)["dosya_tasi"]([str(a)], str(kok / "Belgeler"))
    api = arayuz.Api()
    api._onay = SahteOnay()
    assert api.dosya_geri_al(ar.bildirimler[0][1]) == {"ok": True, "mesaj": "Geri alındı (1 öğe)."}
    assert a.exists()
    assert api.dosya_geri_al(ar.bildirimler[0][1])["ok"] is False


def test_hud_bildirimi_kompaktta_gosterilmez(monkeypatch):
    from lotus import arayuz
    hud = arayuz.HudArayuz.__new__(arayuz.HudArayuz)
    js = []
    monkeypatch.setattr(hud, "_js", lambda kod: js.append(kod), raising=False)
    hud.kompakt = False
    hud.dosya_bildirimi("3 dosya taşındı", "abc")
    hud.kompakt = True
    hud.dosya_bildirimi("1 dosya taşındı", "def")
    assert js == ['lotus.dosyaBildirimi("3 dosya ta\\u015f\\u0131nd\\u0131", "abc")']


def test_edge_dosya_bildirimi_ve_geri_al(tmp_path):
    import html as _h
    import subprocess
    from test_gpu_indir import _edge
    edge = _edge()
    if not edge:
        pytest.skip("Microsoft Edge yok")
    betik = """<pre id="sinamaSonuc"></pre><script>
    const cagri = [];
    window.pywebview = {api: new Proxy({
      dosya_geri_al: async (k) => { cagri.push(k); return {ok: true, mesaj: 'Geri alındı (3 öğe).'}; },
    }, {get: (t, ad) => ad in t ? t[ad] : (async () => ({ok: true}))})};
    setTimeout(() => {
      const g = id => document.getElementById(id);
      lotus.dosyaBildirimi('3 dosya taşındı', 'k1');
      const once = {gorunur: !g('hBildirim').hidden, metin: g('hBildirimMetin').textContent, dugme: !g('hGeriAl').hidden};
      hafizaPaneliKapandi();  // hafıza paneli kapanınca dosya bildirimi kalır
      const kaldi = !g('hBildirim').hidden;
      g('hGeriAl').click();
      setTimeout(() => { g('sinamaSonuc').textContent = JSON.stringify({once, kaldi, cagri,
        sonra: g('hBildirimMetin').textContent, dugmeGizli: g('hGeriAl').hidden}); }, 300);
    }, 200);
    </script>"""
    sayfa = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(encoding="utf-8")
    ui = tmp_path / "ui"
    ui.mkdir()
    i = sayfa.rindex("</body>")
    (ui / "index.html").write_text(sayfa[:i] + betik + sayfa[i:], encoding="utf-8")
    r = subprocess.run([edge, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                        "--disable-extensions", "--disable-sync", f"--user-data-dir={tmp_path / 'profil'}",
                        "--virtual-time-budget=3000", "--dump-dom", (ui / "index.html").as_uri()],
                       capture_output=True, timeout=90, encoding="utf-8", errors="replace")
    m = re.search(r'<pre id="sinamaSonuc">(.*?)</pre>', r.stdout, re.S)
    assert m and m.group(1), r.stdout[-500:] + r.stderr[-500:]
    s = json.loads(_h.unescape(m.group(1)))
    assert s["once"] == {"gorunur": True, "metin": "3 dosya taşındı", "dugme": True} and s["kaldi"] is True
    assert s["cagri"] == ["k1"] and s["sonra"] == "Geri alındı (3 öğe)." and s["dugmeGizli"] is True
