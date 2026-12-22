"""1.4.0 adım 13: Discord (mesaj okuma/gönderme YOK). Sahte pencereler ve sahte ayar; gerçek tuş, gerçek Discord,
gerçek hud.json yok (conftest: _medya_ve_tuslar_sahte)."""
import re
from pathlib import Path

import pytest

from lotus import arayuz, dis_icerik, kapilar
from lotus import deneme_modu as dm
from lotus.onay import Hata
from lotus.yetenekler import discord as dc
from lotus.yetenekler import odak

GERCEK_AC = dc._ac
GERCEK_EKRANDA_MI = dc.ekranda_mi
LOTUS = Path(dc.__file__).resolve().parents[1]
G, K = "123456789012345678", "876543210987654321"


def _arac(ad):
    return dis_icerik.sar(next(f for f in dc.araclar() if f.__name__ == ad), None)


@pytest.fixture
def ayar(monkeypatch):
    d = {}
    monkeypatch.setattr(arayuz, "hud_ayarlari", lambda: dict(d))
    monkeypatch.setattr(arayuz, "hud_ayari_yaz", lambda ad, deger: d.__setitem__(ad, deger))
    return d


@pytest.fixture
def acilan(monkeypatch):
    liste = []
    monkeypatch.setattr(dc, "_ac", lambda u: liste.append(u))
    monkeypatch.setattr(dc, "_protokol_var", lambda: True)
    return liste


# ---------------------------------------------------------------- kanal linki


@pytest.mark.parametrize("link", [
    f"https://discord.com/channels/{G}/{K}", f"https://ptb.discord.com/channels/{G}/{K}",
    f"https://canary.discord.com/channels/{G}/{K}/", f"https://discordapp.com/channels/{G}/{K}",
    f"  https://discord.com/channels/{G}/{K}  ", f"discord://-/channels/{G}/{K}",
])
def test_gecerli_kanal_linki(link):
    assert dc.kanal_adresi(link) == (f"discord://-/channels/{G}/{K}", None)


@pytest.mark.parametrize("link", [
    f"https://discord.com/channels/@me/{K}", f"https://discord.com/channels/{G}/{K}/111111111111111111",
    f"https://discord.com/channels/{G}", f"https://discord.com/channels/{G}/abc{K}",
    f"https://discord.com/channels/{G}/{K}%2F..", f"http://discord.com/channels/{G}/{K}",
    f"https://discord.com.kotu.com/channels/{G}/{K}", f"https://kotu.com/discord.com/channels/{G}/{K}",
    f"https://kullanici@discord.com/channels/{G}/{K}", f"https://discord.com:8443/channels/{G}/{K}",
    f"https://discord.gg/davet", f"discord://-/channels/{G}/{K}/x", f"discord://-/channels/@me",
    "javascript:alert(1)", f"https://discord.com/channels/{G}/１２３４５６７８９０１２３４５６７８", "", "oyun",
    f"https://discord.com/channels/{G[:10]}/{K}",
])
def test_gecersiz_kanal_linki(link):
    adres, neden = dc.kanal_adresi(link)
    assert adres is None and neden


def test_ac_ikinci_kat(monkeypatch):
    acilan = []
    monkeypatch.setattr(dc.os, "startfile", lambda u: acilan.append(u))
    GERCEK_AC(f"discord://-/channels/{G}/{K}")
    GERCEK_AC("discord://-/channels/@me")
    for kotu in ("discord://-/channels/1/2", "calc.exe", f"https://discord.com/channels/{G}/{K}", "discord://x"):
        with pytest.raises(ValueError):
            GERCEK_AC(kotu)
    assert acilan == [f"discord://-/channels/{G}/{K}", "discord://-/channels/@me"]


# ---------------------------------------------------------------- ⚙ kayıtları


def test_kanal_ekle_sil_ve_git(ayar, acilan):
    assert dc.kanal_ekle("Oyun", f"https://discord.com/channels/{G}/{K}") == (True, "Kanal kaydedildi.")
    assert ayar[dc.AYAR] == [{"ad": "Oyun", "adres": f"discord://-/channels/{G}/{K}"}]
    assert _arac("discord_kanala_git")("oyun kanalı") == "Discord'da 'Oyun' kanalı açılıyor."
    assert acilan == [f"discord://-/channels/{G}/{K}"]
    assert dc.kanal_ekle("oyun", f"https://discord.com/channels/{K}/{G}")[0]  # aynı ad: üzerine yazar
    assert len(ayar[dc.AYAR]) == 1
    assert dc.kanal_sil("oyun") == (True, "Kanal listeden çıkarıldı.") and ayar[dc.AYAR] == []


def test_kayitsiz_kanal_ve_belirsizlik(ayar, acilan):
    sonuc = _arac("discord_kanala_git")("ders")
    assert isinstance(sonuc, Hata) and "⚙ › Genel › Discord kanalları" in sonuc
    dc.kanal_ekle("ders matematik", f"discord://-/channels/{G}/{K}")
    dc.kanal_ekle("ders fizik", f"discord://-/channels/{K}/{G}")
    assert "Birden çok" in _arac("discord_kanala_git")("ders") and acilan == []


def test_gecersiz_kayit_ve_bozuk_ayar(ayar, acilan):
    assert dc.kanal_ekle("", f"discord://-/channels/{G}/{K}")[0] is False
    assert dc.kanal_ekle("a" * 41, f"discord://-/channels/{G}/{K}")[0] is False
    assert dc.kanal_ekle("oyun", "https://discord.com/channels/@me/1")[0] is False
    ayar[dc.AYAR] = [{"ad": "kotu", "adres": "calc.exe"}, {"ad": "kotu2", "adres": "discord://-/channels/@me"}, "x"]
    assert dc.kanallar() == []  # elle bozulmuş hud.json'dan hiçbir adres açılmaz
    assert isinstance(_arac("discord_kanala_git")("kotu"), Hata) and acilan == []


def test_sesle_kanal_eklenemez():
    adlar = {f.__name__ for f in dc.araclar()}
    assert adlar == {"discord_ac", "discord_ses", "discord_kanala_git"}


def test_api_yalniz_adlari_dondurur(ayar):
    api = arayuz.Api.__new__(arayuz.Api)
    r = api.discord_kanal_ekle("Oyun", f"https://discord.com/channels/{G}/{K}")
    assert r == {"ok": True, "mesaj": "Kanal kaydedildi.", "kanallar": [{"ad": "Oyun"}]}
    assert G not in str(api.discord_kanallari())
    assert api.discord_kanal_ekle("x", "kotu")["ok"] is False
    assert api.discord_kanal_sil("Oyun")["kanallar"] == []


# ---------------------------------------------------------------- sustur / sağırlaştır


@pytest.fixture
def pencere(monkeypatch):
    """1 = Discord, 2 = not defteri, 3 = terminal."""
    d = {"on": 2, "basilan": [], "getir": [], "getirince": None,
         "islem": {1: "discord.exe", 2: "notepad.exe", 3: "windowsterminal.exe", 0: ""}}
    monkeypatch.setattr(odak, "on_pencere", lambda: d["on"])
    monkeypatch.setattr(odak, "islem_adi", lambda h: d["islem"].get(h, ""))
    monkeypatch.setattr(odak, "uygulama_pencereleri", lambda islemler, gorunur=True:
                        [h for h, i in d["islem"].items() if h and i in islemler])

    def getir(h):
        d["getir"].append(h)
        d["on"] = d["getirince"] if d["getirince"] is not None and h == 1 else h
        return d["on"] == h
    monkeypatch.setattr(odak, "one_getir", getir)
    monkeypatch.setattr(odak, "bas", lambda t: d["basilan"].append(t))
    monkeypatch.setattr(odak.time, "sleep", lambda s: None)
    return d


@pytest.mark.parametrize("islem, tuslar", [("sustur", (0x11, 0x10, 0x4D)), ("sagirlastir", (0x11, 0x10, 0x44))])
def test_sustur_sagirlastir(pencere, islem, tuslar):
    sonuc = _arac("discord_ses")(islem)
    assert pencere["basilan"] == [tuslar] and pencere["getir"] == [1, 2]  # Discord öne, sonra önceki pencereye
    assert "değiştirdim" in sonuc and "kapattım" not in sonuc.replace("'açtım/kapattım' deme", "")


def test_one_getirince_baska_pencere_ondeyse_basilmaz(pencere):
    pencere["getirince"] = 3
    sonuc = _arac("discord_ses")("sustur")
    assert isinstance(sonuc, Hata) and "tuşa basmadım" in sonuc and pencere["basilan"] == []


def test_tustan_hemen_once_discord_degilse_basilmaz(pencere, monkeypatch):
    sayac = {"n": 0}

    def islem_adi(h):
        sayac["n"] += 1
        return "discord.exe" if h == 1 and sayac["n"] < 2 else "cmd.exe"
    monkeypatch.setattr(odak, "islem_adi", islem_adi)
    pencere["on"] = 1
    assert isinstance(_arac("discord_ses")("sagirlastir"), Hata) and pencere["basilan"] == []


def test_discord_gorunmuyorsa_basilmaz(pencere):
    pencere["islem"][1] = "chrome.exe"
    assert "görünmüyor" in _arac("discord_ses")("sustur") and pencere["basilan"] == []


def test_discord_ac(pencere, acilan, monkeypatch):
    assert _arac("discord_ac")() == "Discord öne getirildi." and pencere["getir"] == [1] and acilan == []
    pencere["islem"][1] = "chrome.exe"
    assert _arac("discord_ac")() == "Discord açılıyor." and acilan == ["discord://-/channels/@me"]
    monkeypatch.setattr(dc, "_protokol_var", lambda: False)
    assert "Discord kurulu görünmüyor" in _arac("discord_ac")()


# ---------------------------------------------------------------- Discord'un metni HİÇBİR şekilde okunmaz


def _kaynaklar():
    return {p.relative_to(LOTUS).as_posix(): p.read_text(encoding="utf-8") for p in LOTUS.rglob("*.py")}


def test_discord_modulu_hicbir_okuma_api_si_kullanmaz():
    kaynak = (LOTUS / "yetenekler" / "discord.py").read_text(encoding="utf-8")
    kod = re.sub(r'"""[\s\S]*?"""', "", kaynak)  # belge metinleri hariç
    for yasak in ("GetWindowText", "WM_GETTEXT", "AutomationElement", "UIAutomation", "_uia", "clr", "pyperclip",
                  "ImageGrab", "clipboard", "keyboard", "tarayici_sekmeleri", "ReadProcessMemory", "SendMessage",
                  "pencere_basligi", "_baslik", "httpx", "requests", "socket", "webbrowser"):
        assert yasak not in kod, yasak
    assert not re.search(r"import[^\n]*\b(ekran|gorme)\b|\b(ekran|gorme)\.", kod)  # ekran/kamera görüntüsü alınmaz


def test_pencere_basligi_okuyan_tek_kapi():
    """Lotus'ta GetWindowTextW yalnız kapilar.pencere_basligi'nda (Discord'u atlar), Spotify'ın kendi pencerelerinde ve
    Lotus'un kendi penceresinde çağrılır. WM_GETTEXT hiç yok."""
    bulunan = {(ad, n) for ad, s in _kaynaklar().items() for n in [s.count("GetWindowTextW(")] if n}
    assert bulunan == {("kapilar.py", 1), ("yetenekler/spotify.py", 1), ("arayuz.py", 1)}
    assert all("WM_GETTEXT" not in s and "0x000D" not in s for s in _kaynaklar().values())
    spotify = _kaynaklar()["yetenekler/spotify.py"]
    assert re.search(r'name"\] or ""\)\.lower\(\) == "spotify\.exe"', spotify)  # yalnız Spotify işlemleri
    arayuz_kaynak = _kaynaklar()["arayuz.py"]
    assert "if p.value == pid:" in arayuz_kaynak  # yalnız Lotus'un kendi işlemi


def test_ui_automation_discordu_kapsamaz():
    from lotus.yetenekler import spotify, tarayici
    uia = {ad for ad, s in _kaynaklar().items() if "RootElement" in s or "AutomationElement" in s}
    assert uia == {"yetenekler/spotify.py"}
    assert not (spotify._TARAYICILAR | tarayici.KISAYOL_TARAYICILARI) & kapilar.DISCORD_ISLEMLERI


def test_discord_basligi_okunmaz():
    bilgi = lambda h: ("Chrome_WidgetWin_1", "discord.exe")  # noqa: E731
    assert kapilar.pencere_basligi(0xDEAD, bilgi) == "Discord"  # GetWindowTextW'ye hiç gidilmez


def test_kontrol_pencere_listesi_discord_basligini_okumaz(monkeypatch):
    from lotus.yetenekler import kontrol
    monkeypatch.setattr(kapilar, "_pencere_bilgisi", lambda h: ("Chrome_WidgetWin_1", "discord.exe"))
    assert kontrol._baslik(0xDEAD) == "Discord"


def test_discorda_yazi_ve_tus_gonderilmez():
    for islem in ("discord.exe", "discordptb.exe", "discordcanary.exe"):
        neden = kapilar.yasak_pencere(1, lambda h, i=islem: ("Chrome_WidgetWin_1", i))
        assert neden and "mesaj göndermez" in neden


def test_ekranda_mi_simge_durumunu_saymaz(monkeypatch):
    monkeypatch.setattr(odak, "uygulama_pencereleri", lambda islemler: [5, 6] if islemler == dc.ISLEMLER else [])

    class U:
        def __init__(self, simge):
            self.simge = simge

        def IsIconic(self, h):  # noqa: N802
            return h in self.simge
    monkeypatch.setattr(odak, "u", U({5, 6}))
    assert GERCEK_EKRANDA_MI() is False
    monkeypatch.setattr(odak, "u", U({5}))
    assert GERCEK_EKRANDA_MI() is True


# ---------------------------------------------------------------- sınıflar, deneme modu


def test_risk_siniflari():
    for ad in ("discord_ac", "discord_ses", "discord_kanala_git"):
        assert dis_icerik.RISK[ad] == ("ic", "sistem")


def test_kirli_turda_kanal_sorulur(ayar, acilan):
    dc.kanal_ekle("oyun", f"discord://-/channels/{G}/{K}")
    dis_icerik.kirlet()
    assert _arac("discord_kanala_git")("oyun") == dis_icerik.KIRLI_ONAYSIZ and acilan == []


@pytest.mark.parametrize("metin, arac, args", [
    ("Discord'u aç", "discord_ac", ()), ("Discord'da sustur", "discord_ses", ("sustur",)),
    ("Discord'da mikrofonumu kapat", "discord_ses", ("sustur",)),
    ("Discord'da sağırlaştır", "discord_ses", ("sagirlastir",)),
    ("oyun kanalına git", "discord_kanala_git", ("oyun",)),
    ("Discord'da ders kanalına geç", "discord_kanala_git", ("ders",)),
])
def test_deneme_modu_niyetleri(metin, arac, args):
    cagri = []
    a = dm.Anlayici({arac: lambda *x: cagri.append(x) or "Tamam."})
    assert a.cevapla(metin) == "Tamam." and cagri == [args]
