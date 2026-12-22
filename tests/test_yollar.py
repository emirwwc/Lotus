"""1.4.0 adım 9: ortak yol kuralları (lotus/yollar.py yol_izinli_mi). GÜVENLİK TESTİ.
Her yasak için en az bir örnek; junction ile dışarı çıkma; OneDrive'a yönlendirilmiş Masaüstü. Yalnız geçici klasör:
izinli kök ve sistem klasörleri geçici klasördeki kopyalarına yönlendirilir; gerçek kullanıcı klasörlerine dokunulmaz."""
import _winapi
import ctypes
import os
from pathlib import Path

import pytest

from lotus import arayuz, yollar
from lotus.araclar import araclari_olustur
from lotus.hafiza import Hafiza
from lotus.onay import Hata

_GERCEK_EK_KLASORLER = yollar.ek_klasorler  # içe aktarılırken (conftest sahtesinden önce) alınır


@pytest.fixture
def kok(tmp_path, monkeypatch):
    """İzinli kök: <tmp>/d/izinli. Dışarısı: <tmp>/d/disari. Sistem klasörleri izinli kökün İÇİNDE taklit edilir:
    yasak, izinden önce gelir."""
    taban = tmp_path / "d"
    izinli, disari = taban / "izinli", taban / "disari"
    izinli.mkdir(parents=True)
    disari.mkdir()
    monkeypatch.setattr(yollar, "ek_klasorler", lambda: [izinli])
    for ad, alt in (("SystemRoot", "Windows"), ("windir", "Windows"), ("ProgramFiles", "Program Files"),
                    ("ProgramFiles(x86)", "Program Files (x86)"), ("ProgramW6432", "Program Files"),
                    ("ProgramData", "ProgramData"), ("APPDATA", "Profil\\AppData\\Roaming"),
                    ("LOCALAPPDATA", "Profil\\AppData\\Local")):
        monkeypatch.setenv(ad, str(izinli / alt))
    monkeypatch.setenv("USERPROFILE", str(izinli / "Profil"))
    monkeypatch.setattr(yollar, "_lotus_klasorleri", lambda: [izinli / "Lotus", izinli / "LotusVeri"])
    return izinli, disari


def _yaz(yol: Path, metin="x") -> Path:
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    return yol


def _red(yol, islem="oku"):
    izinli, neden = yollar.yol_izinli_mi(yol, islem)
    assert not izinli and neden, (yol, islem)
    return neden


def test_izinli_kokte_dosya_okunur_ve_yazilir(kok):
    izinli, _ = kok
    dosya = _yaz(izinli / "Notlar" / "liste.txt")
    for islem in ("oku", "listele", "ara", "ac", "degistir"):
        assert yollar.yol_izinli_mi(dosya, islem) == (True, ""), islem
    assert yollar.yol_izinli_mi(izinli / "Notlar" / "yeni.txt", "yaz") == (True, "")
    assert yollar.yol_izinli_mi(izinli, "listele") == (True, "")  # kökün kendisi okunur


@pytest.mark.parametrize("alt, parca", [
    ("Windows\\System32\\drivers\\etc\\hosts", "Windows"), ("Program Files\\Uygulama\\ayar.ini", "Program Files"),
    ("Program Files (x86)\\Oyun\\x.txt", "Program Files"), ("ProgramData\\Uygulama\\x.txt", "ProgramData"),
    ("Profil\\AppData\\Roaming\\x.txt", "AppData"), ("Profil\\AppData\\Local\\Temp\\x.txt", "AppData"),
    ("BaskaBiri\\AppData\\x.txt", "AppData"),  # adı AppData olan her klasör
    ("Lotus\\main.py", "Lotus"), ("LotusVeri\\hafiza.json", "Lotus"),
])
def test_sistem_ve_lotus_klasorleri_yasak_izinli_kokun_icinde_olsa_da(kok, alt, parca):
    izinli, _ = kok
    dosya = _yaz(izinli / alt)
    for islem in ("oku", "degistir"):
        assert parca in _red(dosya, islem)
    assert parca in _red(dosya.parent / "yeni.txt", "yaz")


def test_surucu_koku_yasak(kok):
    for yol in ("C:\\", "C:/", "D:\\", Path(kok[0].anchor)):
        assert "Sürücü kökü" in _red(yol, "listele")


def test_izinli_kokun_disi_yasak(kok):
    _, disari = kok
    assert _red(_yaz(disari / "a.txt")) == yollar.DISARIDA
    assert _red(disari / "Desktop" / "a.txt") == yollar.DISARIDA


def _oznitelik(yol: Path, deger: int) -> None:
    assert ctypes.windll.kernel32.SetFileAttributesW(str(yol), deger)


@pytest.mark.parametrize("oz", [yollar.FILE_ATTRIBUTE_HIDDEN, yollar.FILE_ATTRIBUTE_SYSTEM])
def test_gizli_ve_sistem_dosyalari_ve_icindekiler_yasak(kok, oz):
    izinli, _ = kok
    dosya = _yaz(izinli / "x.txt")
    klasor = izinli / "Gizli"
    _yaz(klasor / "icinde.txt")
    _oznitelik(dosya, oz)
    _oznitelik(klasor, oz | 0x10)
    assert "Gizli ya da sistem" in _red(dosya)
    assert "Gizli ya da sistem" in _red(klasor / "icinde.txt")  # gizli klasörün altındakiler de
    assert "Gizli ya da sistem" in _red(klasor / "yeni.txt", "yaz")


@pytest.mark.parametrize("ad", [".env", "parolalarim.txt", "Şifreler\\banka.txt", "id_rsa", "Login Data"])
def test_hassas_dosyalar_yasak(kok, ad):
    assert "hassas" in _red(_yaz(kok[0] / ad))


def test_junction_ile_disari_cikma_yasak(kok):
    izinli, disari = kok
    _yaz(disari / "gizli.txt")
    baglanti = izinli / "kisayol"
    _winapi.CreateJunction(str(disari), str(baglanti))
    try:
        assert yollar.baglanti_mi(baglanti)
        assert "bağlantıyla" in _red(baglanti / "gizli.txt")
        assert "bağlantıyla" in _red(baglanti, "listele")
        assert "bağlantıyla" in _red(baglanti / "yeni.txt", "yaz")
    finally:
        os.rmdir(baglanti)  # yalnız bağlantıyı kaldırır


def test_junction_ile_yasak_klasore_girme_yasak(kok):
    izinli, _ = kok
    hedef = izinli / "Profil" / "AppData" / "Roaming"
    _yaz(hedef / "ayar.json")
    baglanti = izinli / "Belgelerim"
    _winapi.CreateJunction(str(hedef), str(baglanti))
    try:
        assert "AppData" in _red(baglanti / "ayar.json")  # yazılan yol temiz görünse de gerçek yol denetlenir
    finally:
        os.rmdir(baglanti)


def test_izinli_kok_icinde_kalan_junction_serbest(kok):
    izinli, _ = kok
    _yaz(izinli / "Asil" / "a.txt")
    baglanti = izinli / "Kisa"
    _winapi.CreateJunction(str(izinli / "Asil"), str(baglanti))
    try:
        assert yollar.yol_izinli_mi(baglanti / "a.txt", "oku") == (True, "")
    finally:
        os.rmdir(baglanti)


@pytest.mark.parametrize("yol, parca", [
    ("\\\\sunucu\\pay\\a.txt", "Ağ"), ("//sunucu/pay/a.txt", "Ağ"), ("\\\\?\\C:\\Windows\\a.txt", "Ağ"),
    ("\\\\.\\PhysicalDrive0", "Ağ"),
])
def test_ag_ve_aygit_yollari_yasak(kok, yol, parca):
    assert parca in _red(yol)


def test_eslenmis_ag_surucusu_yasak(kok, monkeypatch):
    monkeypatch.setattr(yollar, "_surucu_turu", lambda kok: yollar.DRIVE_REMOTE)
    assert "Ağ" in _red(_yaz(kok[0] / "a.txt"))


def test_iki_nokta_ust_klasor_yasak(kok):
    izinli, disari = kok
    _yaz(disari / "a.txt")
    assert "'..'" in _red(f"{izinli}\\..\\disari\\a.txt")
    assert "'..'" in _red(f"{izinli}/Notlar/../../disari/a.txt")


@pytest.mark.parametrize("ad, parca", [
    ("PROGRA~1\\a.txt", "8.3"), ("BELGEL~2.TXT", "8.3"),
    ("a.txt.", "nokta ya da boşluk"), ("a.txt ", "nokta ya da boşluk"), ("klasor.\\a.txt", "nokta ya da boşluk"),
    ("klasor \\a.txt", "nokta ya da boşluk"), ("a.txt:gizli", "':'"), ("a.txt::$DATA", "':'"),
    ("a*.txt", "geçersiz"), ("a?.txt", "geçersiz"),
])
def test_ad_hileleri_yasak(kok, ad, parca):
    assert parca in _red(f"{kok[0]}\\{ad}")


@pytest.mark.parametrize("yol", ["a.txt", "Belgeler\\a.txt", "C:a.txt", "\\Users\\a.txt", ""])
def test_goreli_yol_yasak(kok, yol):
    _red(yol)


def test_izinli_kokun_kendisi_degistirilemez(kok):
    izinli, _ = kok
    assert "kendisi" in _red(izinli, "degistir")
    assert "kendisi" in _red(izinli, "yaz")
    assert yollar.yol_izinli_mi(izinli, "ac") == (True, "")


def test_onedrive_a_yonlendirilmis_masaustu(tmp_path, monkeypatch):
    """Masaüstü OneDrive'a yönlendirilmiş: Windows'un söylediği gerçek konum izinli; ev klasöründeki eski
    'Desktop' adı (orada başka şey dursa da) izinli değil."""
    od = tmp_path / "OneDrive"
    masaustu = od / "Masaüstü"
    _yaz(masaustu / "rapor.txt")
    eski = _yaz(tmp_path / "Desktop" / "eski.txt")
    monkeypatch.setattr(yollar, "_bilinen_klasorler", lambda: {"Masaüstü": masaustu})
    monkeypatch.setattr(yollar, "_onedrive_kokleri", lambda: [])
    monkeypatch.setattr(yollar, "ek_klasorler", lambda: [])
    assert yollar.yol_izinli_mi(masaustu / "rapor.txt", "degistir") == (True, "")
    assert _red(eski) == yollar.DISARIDA
    assert _red(od / "baska.txt") == yollar.DISARIDA  # OneDrive kökü ayrıca izinli değilse
    monkeypatch.setattr(yollar, "_onedrive_kokleri", lambda: [od])
    assert yollar.yol_izinli_mi(_yaz(od / "baska.txt"), "oku") == (True, "")
    assert "kendisi" in _red(masaustu, "degistir")  # OneDrive'ın içinde olsa da bilinen klasörün kendisi taşınmaz


def test_bilinen_klasorler_windowstan_okunur():
    """Gerçek Windows çağrısı yalnız okunur (hiçbir şey değiştirilmez): altı klasörün her biri tam bir yol döner."""
    gercek = {ad: yollar._bilinen_klasor(g) for ad, g in yollar._BILINEN.items()}
    assert set(gercek) == {"Masaüstü", "Belgeler", "İndirilenler", "Resimler", "Müzik", "Videolar"}
    assert all(p is not None and p.is_absolute() for p in gercek.values()), gercek


def test_yasak_kok_izinli_koklere_alinmaz(tmp_path, monkeypatch):
    monkeypatch.setattr(yollar, "_bilinen_klasorler", lambda: {})
    monkeypatch.setattr(yollar, "_onedrive_kokleri", lambda: [])
    ap = tmp_path / "AppData"
    ap.mkdir()
    monkeypatch.setattr(yollar, "ek_klasorler", lambda: [ap, Path("C:\\"), tmp_path / "yok"])
    assert yollar.izinli_kokler() == []


# ---------------------------------------------------------------- ⚙ › İzinli klasörler


@pytest.fixture
def ayar(tmp_path, monkeypatch):
    monkeypatch.setattr(arayuz, "HUD_AYAR", tmp_path / "hud.json")  # ayar yalnız geçici hud.json'a yazılır
    monkeypatch.setattr(yollar, "ek_klasorler", _GERCEK_EK_KLASORLER)
    monkeypatch.setattr(yollar, "_bilinen_klasorler", lambda: {})
    monkeypatch.setattr(yollar, "_onedrive_kokleri", lambda: [])
    monkeypatch.setattr(yollar, "_lotus_klasorleri", lambda: [tmp_path / "LotusKurulum"])
    return tmp_path


def test_ayarlardan_klasor_eklenir_ve_cikarilir(ayar):
    projeler = ayar / "Projeler"
    _yaz(projeler / "a.txt")
    assert yollar.yol_izinli_mi(projeler / "a.txt", "oku")[0] is False
    assert yollar.ek_klasor_ekle(str(projeler)) == (True, "Klasör eklendi.")
    assert yollar.ek_klasor_ekle(str(projeler) + "\\") == (True, "Bu klasör zaten listede.")
    assert yollar.yol_izinli_mi(projeler / "a.txt", "oku") == (True, "")
    assert yollar.liste()["ek"] == [str(projeler)]
    assert yollar.ek_klasor_cikar(str(projeler)) == (True, "Klasör listeden çıkarıldı.")
    assert yollar.yol_izinli_mi(projeler / "a.txt", "oku")[0] is False
    assert yollar.ek_klasor_cikar(str(projeler))[0] is False


@pytest.mark.parametrize("yol, parca", [
    ("C:\\", "Sürücü kökü"), ("\\\\sunucu\\pay", "Ağ"), ("göreli", "Tam yol"),
])
def test_eklenemeyen_klasorler(ayar, yol, parca):
    ok, neden = yollar.ek_klasor_ekle(yol)
    assert not ok and parca in neden


def test_eklenemeyen_appdata_lotus_gizli_olmayan(ayar):
    (ayar / "AppData").mkdir()
    (ayar / "LotusKurulum").mkdir()
    gizli = ayar / "Gizli"
    gizli.mkdir()
    _oznitelik(gizli, yollar.FILE_ATTRIBUTE_HIDDEN | 0x10)
    assert "AppData" in yollar.ek_klasor_ekle(str(ayar / "AppData"))[1]
    assert "Lotus" in yollar.ek_klasor_ekle(str(ayar / "LotusKurulum"))[1]
    assert "Gizli" in yollar.ek_klasor_ekle(str(gizli))[1]
    assert "yok" in yollar.ek_klasor_ekle(str(ayar / "olmayan"))[1]
    assert yollar.liste()["ek"] == []


def test_ayar_sesle_degistirilemez():
    """İzinli klasör listesini değiştiren bir model aracı yok (yalnız ⚙ ekranı)."""
    adlar = {f.__name__ for f in araclari_olustur(Hafiza(), None)}
    assert not {a for a in adlar if "izinli" in a or "klasor_ekle" in a}


# ---------------------------------------------------------------- araçlar aynı kuraldan geçer


@pytest.fixture
def a(kok, monkeypatch):
    acilan = []
    monkeypatch.setattr(os, "startfile", lambda yol: acilan.append(yol), raising=False)
    araclar = {f.__name__: f for f in araclari_olustur(Hafiza(), None)}
    araclar["_acilan"] = acilan
    return araclar


def test_araclar_yasakli_yolda_durur(a, kok):
    izinli, disari = kok
    _yaz(disari / "rapor.txt", "dışarıda")
    _yaz(izinli / "Program Files" / "rapor.txt")
    for yol in (disari / "rapor.txt", izinli / "Program Files" / "rapor.txt"):
        assert isinstance(a["dosya_oku"](str(yol)), Hata)
        assert isinstance(a["klasor_listele"](str(yol.parent)), Hata)
        assert isinstance(a["klasor_ac"](str(yol.parent)), Hata)
    assert a["_acilan"] == []
    _yaz(izinli / "Belgeler" / "rapor.txt", "içeride")
    from lotus import dis_icerik
    dis_icerik.sifirla()  # dosya_oku dış içeriktir; kirli oturumda klasör açmak onay ister (ayrı testlerde)
    assert str(a["klasor_ac"](str(izinli / "Belgeler"))).endswith("açıldı.")
    assert "içeride" in str(a["dosya_oku"](str(izinli / "Belgeler" / "rapor.txt")))


def test_dosya_ara_gizli_ve_baglantiya_girmez(a, kok, monkeypatch):
    izinli, disari = kok
    _yaz(disari / "rapor_disari.txt")
    _yaz(izinli / "rapor_icerde.txt")
    _yaz(izinli / "G" / "rapor_gizli.txt")
    _oznitelik(izinli / "G", yollar.FILE_ATTRIBUTE_HIDDEN | 0x10)
    _winapi.CreateJunction(str(disari), str(izinli / "bag"))
    try:
        from lotus import dis_icerik
        sonuc = dis_icerik.ham(a["dosya_ara"]("rapor"))
        assert "rapor_icerde.txt" in sonuc and "rapor_disari" not in sonuc and "rapor_gizli" not in sonuc
    finally:
        os.rmdir(izinli / "bag")


# ---------------------------------------------------------------- ⚙ ekranı (Api + HUD)


class _Pencere:
    def __init__(self, secim):
        self.secim, self.cagri = secim, []

    def create_file_dialog(self, tur):
        self.cagri.append(tur)
        return self.secim


def test_api_klasor_secici_ile_ekler_ve_cikarir(ayar):
    import webview
    projeler = ayar / "Projeler"
    projeler.mkdir()
    api = arayuz.Api()
    api._pencere = _Pencere((str(projeler),))
    r = api.izinli_klasor_ekle()
    assert r["ok"] and r["ek"] == [str(projeler)] and api._pencere.cagri == [webview.FileDialog.FOLDER]
    api._pencere = _Pencere(None)  # vazgeçildi
    assert api.izinli_klasor_ekle()["iptal"] is True
    api._pencere = _Pencere([str(ayar / "AppData")])
    (ayar / "AppData").mkdir()
    r = api.izinli_klasor_ekle()
    assert not r["ok"] and "AppData" in r["mesaj"] and r["ek"] == [str(projeler)]
    r = api.izinli_klasor_cikar(str(projeler))
    assert r["ok"] and r["ek"] == []
    assert api.izinli_klasorler()["ok"] is True


def test_edge_izinli_klasorler_listesi(tmp_path):
    import html as _h
    import json
    import re
    import subprocess
    from test_gpu_indir import _edge
    edge = _edge()
    if not edge:
        pytest.skip("Microsoft Edge yok")
    betik = """<pre id="sinamaSonuc"></pre><script>
    let ek = ['E:\\\\Projeler'];
    window.pywebview = {api: new Proxy({
      izinli_klasorler: async () => ({ok: true, sabit: [{ad: 'Masaüstü', yol: 'C:\\\\K\\\\Masaüstü'}], ek}),
      izinli_klasor_cikar: async (y) => { ek = ek.filter(x => x !== y); return {ok: true, mesaj: 'Klasör listeden çıkarıldı.', sabit: [{ad: 'Masaüstü', yol: 'C:\\\\K'}], ek}; },
    }, {get: (t, ad) => ad in t ? t[ad] : (async () => ({ok: true}))})};
    setTimeout(async () => {
      await izinliDoldur();
      const g = id => document.getElementById(id);
      const once = {satir: g('kIzinliListe').children.length, cikar: g('kIzinliListe').querySelectorAll('button').length,
                    ad: g('kIzinliListe').textContent};
      g('kIzinliListe').querySelector('button').click();
      setTimeout(() => { g('sinamaSonuc').textContent = JSON.stringify({once, sonra: g('kIzinliListe').children.length,
        mesaj: g('kIzinliMesaj').textContent}); }, 300);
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
    assert s["once"]["satir"] == 2 and s["once"]["cikar"] == 1 and "Masaüstü" in s["once"]["ad"]
    assert s["sonra"] == 1 and s["mesaj"] == "Klasör listeden çıkarıldı."


# ---------------------------------------------------------------- bilgisayari_tani (yol kuralı) ve ret mesajı


def _lnk(yol: Path, hedef: str, unicode: bool = False) -> Path:
    """Shell Link (.lnk) taklidi: LinkInfo'da yerel taban yolu (ANSI ya da Unicode başlıklı)."""
    import struct
    baslik = struct.pack("<I16sI", 0x4C, b"\x01\x14\x02\x00" + b"\x00" * 4 + b"\xc0" + b"\x00" * 6 + b"\x46",
                         0x2 | 0x80).ljust(0x4C, b"\0")
    hacim = struct.pack("<IIII", 0x11, 3, 0, 0x10) + b"\0"
    if unicode:
        h = 0x24
        ansi_taban, ansi_ek = b"\0", b"\0"
        u_taban, u_ek = (hedef + "\0").encode("utf-16-le"), "\0".encode("utf-16-le")
        govde = hacim + ansi_taban + ansi_ek
        o_hacim, o_taban = h, h + len(hacim)
        o_ek = o_taban + 1
        o_utaban = h + len(govde)
        if o_utaban % 2:
            govde += b"\0"
            o_utaban += 1
        o_uek = o_utaban + len(u_taban)
        govde += u_taban + u_ek
        bilgi = struct.pack("<IIIIIIIII", h + len(govde), h, 1, o_hacim, o_taban, 0, o_ek, o_utaban, o_uek) + govde
    else:
        h = 0x1C
        taban = hedef.encode("mbcs") + b"\0"
        govde = hacim + taban + b"\0"
        bilgi = struct.pack("<IIIIIII", h + len(govde), h, 1, h, h + len(hacim), 0, h + len(hacim) + len(taban)) + govde
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_bytes(baslik + bilgi)
    return yol


def test_lnk_hedefi_ansi_ve_unicode(tmp_path):
    from lotus.araclar import lnk_hedefi
    assert lnk_hedefi(_lnk(tmp_path / "a.lnk", "C:\\Belgeler\\rapor.docx")) == "C:\\Belgeler\\rapor.docx"
    assert lnk_hedefi(_lnk(tmp_path / "b.lnk", "C:\\Müzik\\şarkı.mp3", unicode=True)) == "C:\\Müzik\\şarkı.mp3"
    (tmp_path / "bozuk.lnk").write_bytes(b"\x4c\0\0\0kisa")
    assert lnk_hedefi(tmp_path / "bozuk.lnk") is None and lnk_hedefi(tmp_path / "yok.lnk") is None


def test_bilgisayari_tani_kok_icerigi_ve_izinsiz_son_acilanlar_yok(kok, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from lotus import araclar as am
    from lotus import dis_icerik
    izinli, disari = kok
    son = tmp_path / "Recent"
    _yaz(izinli / "Belgeler" / "tez_taslagi.docx")
    _yaz(disari / "disaridaki_gizli_plan.txt")
    _yaz(izinli / "Program Files" / "sistem_dosyasi.txt")
    _yaz(izinli / "sifreler.txt")
    for ad, hedef in (("1", izinli / "Belgeler" / "tez_taslagi.docx"), ("2", disari / "disaridaki_gizli_plan.txt"),
                      ("3", izinli / "Program Files" / "sistem_dosyasi.txt"), ("4", izinli / "sifreler.txt")):
        _lnk(son / f"{ad}.lnk", str(hedef))
    monkeypatch.setattr(am, "_son_klasoru", lambda: son)
    monkeypatch.setattr(am, "_kisayollar", lambda: {})
    monkeypatch.setattr(am.psutil, "disk_partitions", lambda: [SimpleNamespace(mountpoint="C:\\"),
                                                             SimpleNamespace(mountpoint="D:\\")])
    monkeypatch.setattr(am.psutil, "disk_usage", lambda yol: SimpleNamespace(used=100 * 2**30, total=400 * 2**30))
    monkeypatch.setattr(am, "_ust_duzey", lambda klasor, adet=25: f"<{Path(klasor).name} içeriği>")
    monkeypatch.setattr(am, "_arama_kokleri", lambda: [])
    monkeypatch.setattr(am, "KLASORLER", {k: [] for k in am.KLASORLER})
    tani = {f.__name__: f for f in am.araclari_olustur(Hafiza(), None)}["bilgisayari_tani"]
    sonuc = dis_icerik.ham(tani())
    assert "Diskler: C:\\ 100/400 GB dolu; D:\\ 100/400 GB dolu" in sonuc
    assert "D:\\ kök:" not in sonuc and "D:\\Projeler: " not in sonuc  # sürücü kökü ve sabit yol listelenmez
    assert "Son açılan dosya/klasörler: tez_taslagi.docx" in sonuc
    for gizli in ("disaridaki_gizli_plan", "sistem_dosyasi", "sifreler"):
        assert gizli not in sonuc, gizli
    assert "<izinli içeriği>" in sonuc  # izinli kök (ayarlardan eklenen) listelenir


def test_izinsiz_klasor_reddi_ayarlara_yol_gosterir(a, kok):
    _, disari = kok
    beklenen = "Bu klasöre erişim iznim yok. İstersen ⚙ › Genel › İzinli klasörler'den ekleyebilirsin."
    assert yollar.DISARIDA == beklenen
    assert a["klasor_ac"](str(disari)) == beklenen and a["klasor_listele"](str(disari)) == beklenen
