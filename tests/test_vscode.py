"""1.4.0 adım 14: VS Code'da açma (lotus/yetenekler/vscode.py). Hiçbir şey gerçekten açılmaz; kayıt defteri sahte;
yalnız geçici klasör."""
from pathlib import Path

import pytest

from lotus import dis_icerik, yollar
from lotus.onay import Hata
from lotus.yetenekler import vscode as vs


@pytest.fixture
def ortam(tmp_path, monkeypatch):
    projeler = tmp_path / "d" / "Projeler"
    (projeler / "Lotus").mkdir(parents=True)
    belgeler = tmp_path / "d" / "Belgeler"
    belgeler.mkdir()
    monkeypatch.setattr(yollar, "ek_klasorler", lambda: [projeler, belgeler])
    acilan, kayitli = [], {"vscode"}
    monkeypatch.setattr(vs, "_ac", lambda uri: acilan.append(uri))
    monkeypatch.setattr(vs, "protokol_kayitli", lambda p: p in kayitli)
    return projeler, belgeler, acilan, kayitli


def _ac(*args):
    return dis_icerik.sar(vs.araclar()[0], None)(*args)


@pytest.mark.parametrize("yol, beklenen", [
    ("D:\\Projeler\\Lotus", "vscode://file/D:/Projeler/Lotus"),
    ("C:\\Users\\a\\Belgeler\\Benim Proje", "vscode://file/C:/Users/a/Belgeler/Benim%20Proje"),
    ("C:\\Belgeler\\çalışma şöğü.md", "vscode://file/C:/Belgeler/%C3%A7al%C4%B1%C5%9Fma%20%C5%9F%C3%B6%C4%9F%C3%BC.md"),
    ("C:\\Belgeler\\C# notları #1", "vscode://file/C:/Belgeler/C%23%20notlar%C4%B1%20%231"),
    ("C:\\Belgeler\\%100 ?x&y", "vscode://file/C:/Belgeler/%25100%20%3Fx%26y"),
])
def test_uri_kodlamasi(yol, beklenen):
    assert vs.adres("vscode", Path(yol)) == beklenen


def test_izinli_klasordeki_proje_acilir_ve_goreli_ad_cozulur(ortam):
    projeler, _, acilan, _ = ortam
    for istek in ("Projeler\\Lotus", "Lotus", "projeler/lotus", str(projeler / "Lotus")):
        acilan.clear()
        assert _ac(istek) == "'Lotus' VS Code'da açılıyor.", istek
        assert acilan == [vs.adres("vscode", projeler / "Lotus")]


def test_turkce_ve_bosluklu_dosya(ortam):
    _, belgeler, acilan, _ = ortam
    dosya = belgeler / "Ödev #3 notları.md"
    dosya.write_text("x", encoding="utf-8")
    _ac(str(dosya))
    assert acilan == ["vscode://file/" + str(dosya).replace("\\", "/").replace(" ", "%20").replace("#", "%23")
                      .replace("Ö", "%C3%96").replace("ı", "%C4%B1")]


def test_izinsiz_yol_reddedilir(ortam, tmp_path):
    _, _, acilan, _ = ortam
    disari = tmp_path / "disari"
    disari.mkdir()
    sonuc = _ac(str(disari))
    assert isinstance(sonuc, Hata) and sonuc == yollar.DISARIDA
    for yol in ("C:\\Windows", "\\\\sunucu\\pay", "..\\disari", "Projeler\\..\\..\\disari"):
        assert isinstance(_ac(yol), Hata), yol
    assert acilan == []


def test_bulunamayan_ve_belirsiz_ad(ortam):
    projeler, belgeler, acilan, _ = ortam
    assert "bulamadım" in _ac("YokBoyleProje")
    (belgeler / "Lotus").mkdir()
    sonuc = _ac("Lotus")
    assert isinstance(sonuc, Hata) and "birden çok yerde" in sonuc and acilan == []


def test_vscode_yokken_durust(ortam):
    _, _, acilan, kayitli = ortam
    kayitli.clear()
    sonuc = _ac("Projeler\\Lotus")
    assert isinstance(sonuc, Hata) and "VS Code kurulu görünmüyor" in sonuc and acilan == []


def test_insiders_vscodium_cursor_kendi_protokolleriyle(ortam):
    projeler, _, acilan, kayitli = ortam
    kayitli.clear()
    kayitli.update({"cursor"})
    assert _ac("Projeler\\Lotus") == "'Lotus' Cursor'da açılıyor."  # VS Code yok: kurulu olan kullanılır
    assert acilan[-1].startswith("cursor://file/")
    assert "VSCodium kurulu görünmüyor" in _ac("Projeler\\Lotus", "vscodium")
    kayitli.update({"vscode-insiders", "vscodium"})
    assert _ac("Projeler\\Lotus", "insiders") == "'Lotus' VS Code Insiders'da açılıyor."
    assert acilan[-1].startswith("vscode-insiders://file/")
    assert _ac("Projeler\\Lotus", "VSCodium").endswith("VSCodium'da açılıyor.")
    assert isinstance(_ac("Projeler\\Lotus", "notepad++"), Hata)


@pytest.mark.parametrize("uri", [
    "vscode://file/D:/Projeler/Lotus", "vscode-insiders://file/C:/a%20b", "vscodium://file/C:/x",
    "cursor://file/C:/x.md",
])
def test_ac_bilinen_onekleri_acar(monkeypatch, uri):
    acilan = []
    monkeypatch.setattr(vs.os, "startfile", lambda u: acilan.append(u))
    assert vs._ac(uri) is None and acilan == [uri]


@pytest.mark.parametrize("uri", [
    "file:///C:/Windows/notepad.exe", "C:\\Windows\\System32\\cmd.exe", "https://ornek.com",
    "vscode://vscode.git/clone?url=x", "vscode://ms-vscode.remote/x", "vscode:file/C:/x", "VSCODE://file/C:/x",
    "vscode://File/C:/x", "codium://file/C:/x", "cursor://settings", "vscode://file/C:/a b",
    "vscode://file/C:/a\nb", " vscode://file/C:/x", "", None,
])
def test_ac_baska_adresi_acmaz(monkeypatch, uri):
    acilan = []
    monkeypatch.setattr(vs.os, "startfile", lambda u: acilan.append(u))
    assert isinstance(vs._ac(uri), Hata) and acilan == []


def test_code_komutu_ve_kabuk_kullanilmaz():
    kaynak = Path(vs.__file__).read_text(encoding="utf-8")
    assert "subprocess" not in kaynak and "code.exe" not in kaynak and "shell=True" not in kaynak
    assert "os.startfile(uri)" in kaynak


def test_protokol_denetimi_yalniz_okur(monkeypatch):
    import winreg
    acilan = []

    class Anahtar:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def ac(kovan, ad):
        acilan.append((kovan, ad))
        if ad != "vscode":
            raise OSError
        return Anahtar()
    monkeypatch.setattr(winreg, "OpenKey", ac)
    monkeypatch.setattr(winreg, "QueryValueEx", lambda k, ad: ("", 1))
    monkeypatch.setattr(winreg, "SetValueEx", lambda *a: (_ for _ in ()).throw(AssertionError("yazma")))
    assert vs.protokol_kayitli("vscode") is True and vs.protokol_kayitli("cursor") is False
    assert acilan == [(winreg.HKEY_CLASSES_ROOT, "vscode"), (winreg.HKEY_CLASSES_ROOT, "cursor")]


def test_risk_sinifi_ve_kirli_turda_sorar(ortam):
    assert dis_icerik.RISK["vscode_ac"] == ("ic", "sistem")
    _, _, acilan, _ = ortam
    dis_icerik.kirlet()
    assert _ac("Projeler\\Lotus") == dis_icerik.KIRLI_ONAYSIZ and acilan == []
