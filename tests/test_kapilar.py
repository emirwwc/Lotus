"""Terminal kapısı ve çalıştırılabilir dosya kapısı (lotus/kapilar.py): Lotus hiçbir yoldan kabuk açmaz, konsola/
Çalıştır kutusuna yazmaz, Win+R/Win+X basmaz ve program/betik dosyası açmaz. Gerçek pencereye, klavyeye ya da
Başlat menüsüne dokunulmaz: hepsi sahte."""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from lotus import araclar as am
from lotus import kapilar
from lotus.onay import Hata
from lotus.yetenekler import kontrol

KOK = Path(__file__).resolve().parent.parent


class EvetOnay:
    def iste(self, *a, **k):
        return True


@pytest.fixture
def a(monkeypatch):
    acilan = []
    monkeypatch.setattr(am.os, "startfile", lambda yol: acilan.append(str(yol)), raising=False)
    monkeypatch.setattr(am, "_kisayollar", lambda: {})
    araclar = {f.__name__: f for f in am.araclari_olustur(SimpleNamespace(ekle=None, sil=None), EvetOnay())}
    araclar["_acilan"] = acilan
    return araclar


def test_yasak_uzanti_listesi_tek_yerde_ve_tam():
    assert kapilar.CALISTIRILABILIR == {".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf",
                                        ".wsh", ".hta", ".msi", ".exe", ".com", ".scr", ".lnk", ".reg", ".cpl"}


# ---------------------------------------------------------------- uygulama_ac: kabuk açılmaz


@pytest.mark.parametrize("ad", ["cmd", "komut istemi", "Komut İstemi", "powershell", "PowerShell 7", "pwsh",
                                "windows terminal", "terminal", "wt", "powershell ise", "Windows PowerShell ISE",
                                "cmd.exe", r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe", "konsol"])
def test_kabuk_dogrudan_adla_acilmaz(a, ad):
    sonuc = a["uygulama_ac"](ad)
    assert isinstance(sonuc, Hata) and str(sonuc) == kapilar.KABUK_RED
    assert sonuc.startswith("Bunu güvenlik nedeniyle açmıyorum") and a["_acilan"] == []


@pytest.mark.parametrize("ad", ["powershel", "termnal", "komut istem", "power shell", "pwershell"])
def test_kabuk_benzer_adla_da_acilmaz(a, ad):
    assert isinstance(a["uygulama_ac"](ad), Hata) and a["_acilan"] == []


def test_sabit_listede_kabuk_yok():
    for komut in am.UYGULAMALAR.values():
        assert not kapilar.kabuk_adi_mi(komut), komut
    for ad in am.UYGULAMALAR:
        assert not kapilar.kabuk_adi_mi(ad), ad


def _lnk(klasor: Path, ad: str, hedef: str, utf16=True) -> Path:
    p = klasor / f"{ad}.lnk"
    p.write_bytes(b"L\x00\x00\x00" + (hedef.encode("utf-16-le") if utf16 else hedef.encode("latin-1")) + b"\x00" * 8)
    return p


@pytest.fixture
def kisayollar(tmp_path, monkeypatch):
    k = {
        "windows powershell": _lnk(tmp_path, "Windows PowerShell", r"%SystemRoot%\system32\powershell.exe"),
        "gelistirici araclari": _lnk(tmp_path, "Gelistirici Araclari", r"C:\Windows\System32\cmd.exe /k vsdev.bat"),
        "terminal kisayolu": _lnk(tmp_path, "Benim Kisayolum", r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\wt.exe",
                                  utf16=False),
        "yedekle": _lnk(tmp_path, "Yedekle", r"C:\Araclar\yedekle.ps1"),
        "rapor betigi": _lnk(tmp_path, "Rapor Betigi", r"C:\Windows\System32\wscript.exe C:\x\rapor.vbs"),
        "notepad++": _lnk(tmp_path, "Notepad++", r"C:\Program Files\Notepad++\notepad++.exe"),
        "spotify": _lnk(tmp_path, "Spotify", r"C:\Users\x\AppData\Roaming\Spotify\Spotify.exe www.spotify.com"),
    }
    monkeypatch.setattr(am, "_kisayollar", lambda: dict(k))
    return k


@pytest.mark.parametrize("ad", ["gelistirici araclari", "benim kisayolum", "terminal kisayolu", "yedekle",
                                "rapor betigi", "gelistirici arac"])
def test_hedefi_kabuk_ya_da_betik_olan_kisayol_acilmaz(a, kisayollar, ad):
    sonuc = a["uygulama_ac"](ad)
    assert a["_acilan"] == [], (ad, sonuc)


def test_benzer_ad_kabuk_kisayoluna_cozulmez(a, kisayollar):
    """'windows powershel' benzer ad eşleşmesiyle 'Windows PowerShell' kısayoluna gitmesin."""
    assert isinstance(a["uygulama_ac"]("windows powershel"), Hata)
    assert a["uygulama_ac"]("windovs powrshell") and a["_acilan"] == []


def test_siradan_kisayollar_acilir(a, kisayollar):
    assert a["uygulama_ac"]("notepad++") == "Notepad++ açıldı."
    assert a["uygulama_ac"]("spotify") == "spotify açıldı."  # sabit listeden (spotify:)
    assert a["uygulama_ac"]("not defteri") == "not defteri açıldı."
    assert a["_acilan"] == [str(kisayollar["notepad++"]), "spotify:", "notepad"]


# ---------------------------------------------------------------- yazi_yaz / tus_bas: yasak pencereler


@pytest.fixture
def klavye(monkeypatch):
    """Sahte pencere ve klavye: (sinif, islem) pencere 1'in; öne gelince pencere 'on' olur."""
    durum = SimpleNamespace(pencere=("Notepad", "notepad.exe"), on=1, yazilan=[], basilan=[])
    bilgiler = {1: lambda: durum.pencere, 2: lambda: ("ConsoleWindowClass", "conhost.exe")}
    monkeypatch.setattr(kapilar, "_pencere_bilgisi", lambda h: bilgiler[h]())
    monkeypatch.setattr(kontrol, "hedef_pencere", lambda: 1)
    monkeypatch.setattr(kontrol, "_one_getir", lambda h: None)
    monkeypatch.setattr(kontrol, "_baslik", lambda h: "Adsız - Not Defteri")
    monkeypatch.setattr(kontrol, "u", SimpleNamespace(GetForegroundWindow=lambda: durum.on))
    monkeypatch.setattr(kontrol.keyboard, "write", lambda m, delay=0: durum.yazilan.append(m))
    monkeypatch.setattr(kontrol.keyboard, "send", lambda k: durum.basilan.append(k))
    durum.a = {f.__name__: f for f in kontrol.araclar()}
    return durum


YASAK_PENCERELER = [
    (("ConsoleWindowClass", "conhost.exe"), "konsol"),
    (("ConsoleWindowClass", "cmd.exe"), "konsol"),
    (("CASCADIA_HOSTING_WINDOW_CLASS", "windowsterminal.exe"), "konsol"),
    (("PseudoConsoleWindow", "openconsole.exe"), "konsol"),
    (("WindowsForms10.Window.8.app", "powershell_ise.exe"), "konsol"),
    (("#32770", "explorer.exe"), "Çalıştır"),
    (("Windows.UI.Core.CoreWindow", "searchhost.exe"), "Başlat"),
    (("Windows.UI.Core.CoreWindow", "startmenuexperiencehost.exe"), "Başlat"),
    (("CabinetWClass", "explorer.exe"), "Dosya Gezgini"),
    (("TaskManagerWindow", "taskmgr.exe"), "Görev Yöneticisi"),
]


@pytest.mark.parametrize("pencere, ne", YASAK_PENCERELER)
def test_yasak_pencereye_yazilmaz_ve_tus_basilmaz(klavye, pencere, ne):
    klavye.pencere = pencere
    y = klavye.a["yazi_yaz"]("cmd /c del *")
    t = klavye.a["tus_bas"]("enter")
    assert isinstance(y, Hata) and isinstance(t, Hata) and ne in y and "güvenlik" in y.lower()
    assert klavye.yazilan == [] and klavye.basilan == []


def test_one_gelen_pencere_konsolsa_yazilmaz(klavye):
    """Hedef Not Defteri ama öne getirince konsol çıktı (ör. odak başka yere kaçtı): yine yazılmaz."""
    klavye.on = 2
    assert isinstance(klavye.a["yazi_yaz"]("dir"), Hata) and isinstance(klavye.a["tus_bas"]("enter"), Hata)
    assert klavye.yazilan == [] and klavye.basilan == []


def test_siradan_pencereye_yazilir(klavye):
    assert klavye.a["yazi_yaz"]("merhaba") == "'Adsız - Not Defteri' penceresine yazıldı."
    assert klavye.a["tus_bas"]("ctrl+s").startswith("ctrl+s basıldı")
    assert klavye.yazilan == ["merhaba"] and klavye.basilan == ["ctrl+s"]


@pytest.mark.parametrize("kombinasyon", ["win+r", "windows+r", "left windows+r", "right windows+R", "win+x",
                                         "ctrl+a, win+r", "win+e, ctrl+l", "win, c", "ctrl+esc, c, m, d",
                                         "win+s, p, o, w, e, r, s, h, e, l, l, enter"])
def test_win_r_win_x_ve_windows_sonrasi_tus_basilmaz(klavye, kombinasyon):
    sonuc = klavye.a["tus_bas"](kombinasyon)
    assert isinstance(sonuc, Hata) and "Güvenlik nedeniyle bu kısayola basmıyorum" in sonuc
    assert klavye.basilan == []


@pytest.mark.parametrize("kombinasyon", ["win+d", "win", "alt+tab", "ctrl+shift+t", "f5", "ctrl+a, ctrl+c"])
def test_zararsiz_kisayollar_basilir(klavye, kombinasyon):
    assert not isinstance(klavye.a["tus_bas"](kombinasyon), Hata) and klavye.basilan == [kombinasyon]


# ---------------------------------------------------------------- çalıştırılabilir dosya açılmaz


@pytest.mark.parametrize("uzanti", sorted(kapilar.CALISTIRILABILIR))
def test_klasor_ac_calistirilabilir_acmaz(a, tmp_path, uzanti):
    dosya = tmp_path / f"kurulum{uzanti}"
    dosya.write_text("x", encoding="utf-8")
    klasor_gibi = tmp_path / f"klasor{uzanti}"
    klasor_gibi.mkdir()  # uzantılı bir KLASÖR bile açılmaz (ad kandırmacası olmasın)
    for hedef in (dosya, klasor_gibi, f"{dosya}.", f"{dosya} "):
        sonuc = a["klasor_ac"](str(hedef))
        assert isinstance(sonuc, Hata) and "program ya da betik dosyası" in sonuc, hedef
    assert a["_acilan"] == []


@pytest.mark.parametrize("ad, beklenen", [("a.bat", True), ("A.BAT", True), ("a.bat.", True), ("a.bat ", True),
                                          ("rapor.pdf.exe", True), ("C:/x/y.js", True), ('"z.ps1"', True),
                                          ("rapor.pdf", False), ("Belgeler", False), ("not.txt", False),
                                          ("arsiv.zip", False), ("site.html", False), ("komut.cmdx", False)])
def test_calistirilabilir_mi(ad, beklenen):
    assert kapilar.calistirilabilir_mi(ad) is beklenen


def test_ac_calistirilabilir_icin_startfile_cagirmaz(monkeypatch, tmp_path):
    acilan = []
    monkeypatch.setattr(kapilar.os, "startfile", acilan.append, raising=False)
    assert "betik" in kapilar.ac(tmp_path / "x.vbs") and acilan == []
    assert kapilar.ac(tmp_path) is None and acilan == [tmp_path]


@pytest.mark.parametrize("adres, beklenen", [("https://github.com/x", True), ("http://ornek.com", True),
                                             ("HTTPS://A.COM", True), ("file:///C:/x.exe", False),
                                             (r"C:\Windows\System32\cmd.exe", False), ("javascript:alert(1)", False),
                                             ("ms-settings:", False), ("search-ms:query=x", False)])
def test_tarayicida_yalniz_http_adresleri(monkeypatch, adres, beklenen):
    from lotus import guncelleme
    acilan = []
    monkeypatch.setattr("webbrowser.open", acilan.append)
    guncelleme._tarayicida_ac(adres)
    assert kapilar.guvenli_adres_mi(adres) is beklenen and acilan == ([adres] if beklenen else [])


def test_video_adresi_http_degilse_acilmaz(monkeypatch):
    from lotus.yetenekler import spotify
    acilan = []
    monkeypatch.setattr(spotify.webbrowser, "open", acilan.append)
    monkeypatch.setattr(spotify, "tarayici_sekmeleri", lambda: [])
    assert "açılmadı" in spotify._videoyu_ac(r"C:\x\y.exe", "x") and acilan == []


# ---------------------------------------------------------------- kaynak taraması: tek kapı


def _cagrilar(desen: str) -> set:
    sonuc = set()
    for yol in [KOK / "main.py", *(KOK / "lotus").rglob("*.py")]:
        for satir in yol.read_text(encoding="utf-8").splitlines():
            if re.search(desen, satir) and not satir.strip().startswith("#"):
                sonuc.add((yol.name, satir.strip()))
    return sonuc


def test_dosya_acan_her_cagri_bilinen_ve_kapili():
    """os.startfile yalnız kapilar.ac'ta, uygulama_ac'ın sabit listesi/Başlat kısayolunda (kabuk kontrolünden sonra),
    veri klasörünü açmada ve Spotify arama adresinde. Yeni bir os.startfile, kapilar.ac üzerinden gitmeli."""
    assert _cagrilar(r"os\.startfile\(") == {
        ("kapilar.py", "os.startfile(hedef)"),
        ("araclar.py", "os.startfile(UYGULAMALAR[anahtar])"),
        ("araclar.py", "os.startfile(kisayollar[aday])"),
        ("arayuz.py", "os.startfile(str(config.VERI))"),
        ("spotify.py", 'os.startfile("spotify:search:" + urllib.parse.quote(sorgu))'),
        ("vscode.py", "os.startfile(uri)"),  # yalnız vscode://file/… (yol_izinli_mi'den geçmiş, yüzde kodlu)
        ("spotify.py", "os.startfile(uri)"),  # _uri_ac: yalnız spotify:<tür>:<22 karakter> (ikinci kat denetimli)
        ("discord.py", "os.startfile(uri)"),  # _ac: yalnız discord://-/channels/<rakam>/<rakam> ya da sabit @me
    }


def test_tarayici_acan_her_cagri_bilinen():
    """webbrowser.open yerel yolu da (program) açabilir: yalnız sabit https adresleri ya da http(s) denetimli."""
    assert _cagrilar(r"webbrowser\.open\(") == {
        ("araclar.py", 'webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote_plus(sorgu))'),
        ("araclar.py", 'webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(sorgu))'),
        ("spotify.py", 'webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(sorgu))'),
        ("spotify.py", "webbrowser.open(url)"),          # _videoyu_ac: kapilar.guvenli_adres_mi denetimli
        ("arayuz.py", "webbrowser.open(url)"),           # kart bağlantısı: yalnız http(s) (Kopru.ac)
        ("arayuz.py", "webbrowser.open(ANAHTAR_SAYFASI)"),
        ("arayuz.py", "webbrowser.open(GROQ_ANAHTAR_SAYFASI)"),
        ("arayuz.py", "webbrowser.open(surum.SORUN_ADRESI)"),
        ("guncelleme.py", "webbrowser.open(adres)"),     # _tarayicida_ac: kapilar.guvenli_adres_mi denetimli
        ("tarayici.py", "webbrowser.open(adres)"),       # adres_ac: adres_hazirla + _ac içinde guvenli_adres_mi
    }


def test_kaynakta_hic_kabuk_cagrisi_yok():
    """Lotus hiçbir yerde kabuk çalıştırmaz: PowerShell/cmd/betik çalıştırıcısı çağrısı, shell=True, os.system ya da
    COM betiği (-ComObject) yok. (Windows açılış ayarı da artık kayıt defteriyle, kabuksuz.)"""
    for yol in [KOK / "main.py", *(KOK / "lotus").rglob("*.py")]:
        kaynak = yol.read_text(encoding="utf-8")
        assert not re.search(r"(subprocess\.\w+|os\.system|os\.popen|Popen)\s*\([^)]*"
                             r"(powershell|pwsh|['\"]cmd(\.exe)?['\"]|cmd\.exe|wscript|cscript|mshta)",
                             kaynak, re.I | re.S), yol.name
        for yasak in ("shell=True", "os.system(", "os.popen(", "-ComObject"):
            assert yasak not in kaynak, (yol.name, yasak)


# ---------------------------------------------------------------- VS Code: kirli turda yazılmaz


@pytest.mark.parametrize("islem", ["code.exe", "code - insiders.exe", "codium.exe", "cursor.exe"])
def test_kirli_turda_vs_code_a_yazilmaz(klavye, monkeypatch, islem):
    from lotus import dis_icerik
    klavye.pencere = ("Chrome_WidgetWin_1", islem)
    monkeypatch.setattr(dis_icerik, "kirli", lambda: True)
    y, t = klavye.a["yazi_yaz"]("rm -rf ~"), klavye.a["tus_bas"]("ctrl+shift+`")
    assert isinstance(y, Hata) and isinstance(t, Hata) and "VS Code" in y and "okunan bir içerikten sonra" in y
    assert klavye.yazilan == [] and klavye.basilan == []


def test_temiz_turda_vs_code_a_yazilir(klavye, monkeypatch):
    from lotus import dis_icerik
    klavye.pencere = ("Chrome_WidgetWin_1", "code.exe")
    monkeypatch.setattr(dis_icerik, "kirli", lambda: False)
    assert not isinstance(klavye.a["yazi_yaz"]("print(1)"), Hata) and klavye.yazilan == ["print(1)"]
    assert not isinstance(klavye.a["tus_bas"]("ctrl+s"), Hata) and klavye.basilan == ["ctrl+s"]


def test_kirli_turda_siradan_pencereye_yazilir(klavye, monkeypatch):
    """Kirli turda yalnız VS Code türevleri reddedilir; Not Defteri'ne yazma onay kapısıyla sürer."""
    from lotus import dis_icerik
    monkeypatch.setattr(dis_icerik, "kirli", lambda: True)
    assert not isinstance(klavye.a["yazi_yaz"]("merhaba"), Hata)


# ---------------------------------------------------------------- Windows ile açılma: Run değeri (sahte kayıt defteri)


class SahteKayit:
    HKEY_CURRENT_USER, KEY_READ, KEY_SET_VALUE, REG_SZ = "HKCU", 1, 2, 1

    def __init__(self, yazilamaz=False):
        self.degerler, self.yazilamaz = {}, yazilamaz

    class _Anahtar:
        def __init__(self, yol):
            self.yol = yol

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def OpenKey(self, kok, yol, ayrilmis=0, erisim=1):
        assert kok == "HKCU" and yol == r"Software\Microsoft\Windows\CurrentVersion\Run"
        return self._Anahtar(yol)

    def CreateKeyEx(self, kok, yol, ayrilmis=0, erisim=2):
        if self.yazilamaz:
            raise PermissionError("erişim engellendi")
        return self.OpenKey(kok, yol)

    def QueryValueEx(self, k, ad):
        if ad not in self.degerler:
            raise FileNotFoundError(ad)
        return self.degerler[ad], self.REG_SZ

    def SetValueEx(self, k, ad, ayrilmis, tur, deger):
        assert tur == self.REG_SZ
        self.degerler[ad] = deger

    def DeleteValue(self, k, ad):
        if ad not in self.degerler:
            raise FileNotFoundError(ad)
        del self.degerler[ad]


@pytest.fixture
def baslangic(monkeypatch, tmp_path):
    from lotus import config
    from lotus.yetenekler import sistem
    kayit = SahteKayit()
    monkeypatch.setattr(sistem, "_kayit_defteri", kayit)
    monkeypatch.setattr(sistem, "BASLANGIC", tmp_path / "Startup" / "Lotus.lnk")
    (tmp_path / "Startup").mkdir()
    monkeypatch.setattr(config, "PAKET", True)
    monkeypatch.setattr(sistem.sys, "executable", r"C:\Program Files\Lotus Asistan\Lotus.exe")
    arac = next(f for f in sistem.Sistem.araclar(SimpleNamespace(oyun_modu=lambda *a, **k: None))
                if f.__name__ == "windows_ile_acilsin")
    return SimpleNamespace(s=sistem, kayit=kayit, arac=arac, lnk=sistem.BASLANGIC)


def _eski_lnk(yol: Path, hedef: str, arguman: str = "--arka-plan"):
    yol.write_bytes(b"L\x00\x00\x00" + hedef.encode("latin-1") + b"\x00" + arguman.encode("utf-16-le") + b"\x00" * 4)


def test_ac_kapat_run_degeriyle(baslangic):
    assert baslangic.arac(True) == "Lotus artık Windows açılınca kendiliğinden başlayacak."
    assert baslangic.kayit.degerler == {"Lotus": '"C:\\Program Files\\Lotus Asistan\\Lotus.exe" --arka-plan'}
    assert baslangic.s.baslangicta_acik_mi() is True
    assert baslangic.arac(True) == "Lotus zaten Windows açılınca başlıyordu."
    assert baslangic.arac(False) == "Lotus artık Windows açılınca başlamayacak."
    assert baslangic.kayit.degerler == {} and baslangic.s.baslangicta_acik_mi() is False
    assert baslangic.arac(False) == "Lotus zaten Windows açılınca başlamıyordu."


def test_kaynak_koddan_komut_pythonw_ve_main_tam_yolu(baslangic, monkeypatch):
    from lotus import config
    monkeypatch.setattr(config, "PAKET", False)
    monkeypatch.setattr(baslangic.s.sys, "executable", r"D:\Proje Klasoru\.venv\Scripts\python.exe")
    komut = baslangic.s.baslangic_komutu()
    assert komut.startswith('"D:\\Proje Klasoru\\.venv\\Scripts\\pythonw.exe" "')
    assert komut.endswith('main.py" --arka-plan') and str(config.KOK / "main.py") in komut


@pytest.mark.parametrize("acik", [True, False])
def test_eski_lotus_kisayolu_kaldirilir_iki_kez_acilmaz(baslangic, acik):
    _eski_lnk(baslangic.lnk, r"C:\Eski\Lotus\Lotus.exe")
    baslangic.arac(acik)
    assert not baslangic.lnk.exists() and baslangic.s.baslangicta_acik_mi() is acik


@pytest.mark.parametrize("hedef, arguman", [(r"C:\Baska\Lotus Notes\notes.exe", ""),
                                            (r"C:\Baska\Lotus.exe", "--sessiz"),
                                            (r"C:\x\baska.exe", "--arka-plan")])
def test_baskasinin_lotus_lnk_sine_dokunulmaz(baslangic, hedef, arguman):
    _eski_lnk(baslangic.lnk, hedef, arguman)
    baslangic.arac(True)
    baslangic.arac(False)
    assert baslangic.lnk.exists()


def test_acilista_eski_secim_run_degerine_tasinir(baslangic):
    _eski_lnk(baslangic.lnk, r"C:\Eski\Lotus\Lotus.exe")
    baslangic.s.eski_kisayolu_tasi()
    assert not baslangic.lnk.exists() and baslangic.s.baslangicta_acik_mi()


def test_baska_kopyanin_kisayolu_tasinmaz(baslangic):
    """Kaynak koddan çalışırken exe'nin (ya da tersi) kısayoluna dokunulmaz."""
    _eski_lnk(baslangic.lnk, r"C:\Users\x\.venv\Scripts\pythonw.exe main.py")
    baslangic.s.eski_kisayolu_tasi()  # PAKET=True: kaynak kısayolu bu kopyanın değil
    assert baslangic.lnk.exists() and not baslangic.s.baslangicta_acik_mi()


def test_kayit_defterine_yazilamazsa_kisayol_kalir_ve_durust_mesaj(baslangic, monkeypatch):
    monkeypatch.setattr(baslangic.kayit, "yazilamaz", True)
    _eski_lnk(baslangic.lnk, r"C:\Eski\Lotus\Lotus.exe")
    baslangic.s.eski_kisayolu_tasi()
    assert baslangic.lnk.exists()  # seçim kaybolmadı
    assert baslangic.arac(True) == "Windows açılış ayarını değiştiremedim (kayıt defterine yazılamadı)."


def test_testlerde_gercek_kayit_defterine_yazilamaz():
    import winreg
    with pytest.raises(RuntimeError):
        winreg.SetValueEx(None, "Lotus", 0, winreg.REG_SZ, "x")
