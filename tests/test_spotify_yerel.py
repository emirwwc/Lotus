"""1.4.0 adım 12: Spotify, yerel (Web API YOK). Sahte SMTC, sahte pencereler; gerçek medya oturumuna bakılmaz,
gerçek tuşa basılmaz, hiçbir adres gerçekten açılmaz (conftest: _medya_ve_tuslar_sahte)."""
import threading

import pytest

from lotus import dis_icerik
from lotus import deneme_modu as dm
from lotus.onay import Hata
from lotus.yetenekler import medya, odak
from lotus.yetenekler import spotify as sp

GERCEK_URI_AC = sp._uri_ac  # conftest her testte sahtesini koyar; gerçeğinin ikinci kat denetimi ayrıca denenir
KIMLIK = "37i9dQZF1DXcBWIGoYBM5M"


def _arac(ad):
    return dis_icerik.sar(next(f for f in sp.araclar() if f.__name__ == ad), None)


class SahteSmtc:
    def __init__(self, durum=None, komut_sonucu=True):
        self.d, self.sonuc, self.komutlar = durum, komut_sonucu, []

    def durum(self, eslesir=medya.spotify_mu):
        assert eslesir is medya.spotify_mu  # hep Spotify'ın oturumu istenir
        if isinstance(self.d, Exception):
            raise self.d
        return self.d

    def komut(self, ad, eslesir=medya.spotify_mu):
        assert eslesir is medya.spotify_mu
        self.komutlar.append(ad)
        if isinstance(self.sonuc, Exception):
            raise self.sonuc
        return self.sonuc


# ---------------------------------------------------------------- URI


@pytest.mark.parametrize("adres, beklenen", [
    (f"spotify:playlist:{KIMLIK}", f"spotify:playlist:{KIMLIK}"),
    (f"spotify:artist:{KIMLIK}", f"spotify:artist:{KIMLIK}"),
    (f"spotify:album:{KIMLIK}", f"spotify:album:{KIMLIK}"),
    (f"spotify:track:{KIMLIK}", f"spotify:track:{KIMLIK}"),
    (f"https://open.spotify.com/playlist/{KIMLIK}", f"spotify:playlist:{KIMLIK}"),
    (f"https://open.spotify.com/intl-tr/album/{KIMLIK}?si=a1b2c3", f"spotify:album:{KIMLIK}"),
    (f"https://open.spotify.com/artist/{KIMLIK}/", f"spotify:artist:{KIMLIK}"),
    (f"HTTPS://OPEN.SPOTIFY.COM/show/{KIMLIK}", f"spotify:show:{KIMLIK}"),
])
def test_gecerli_spotify_adresleri(adres, beklenen):
    assert sp.spotify_uri(adres) == (beklenen, None)


@pytest.mark.parametrize("adres", [
    f"spotify:playlist:{KIMLIK[:-1]}", f"spotify:playlist:{KIMLIK}x", f"spotify:user:emir:playlist:{KIMLIK}",
    "spotify:search:duman", f"spotify:local:{KIMLIK}", f"spotify:playlist:{KIMLIK};calc", f"spotify:playlist:{KIMLIK}\nx",
    f"spotify:playlist:{KIMLIK[:-1]}-", f" spotify:Playlist:{KIMLIK}", f"http://open.spotify.com/playlist/{KIMLIK}",
    f"https://open.spotify.com.kotu.com/playlist/{KIMLIK}", f"https://kotu.com/open.spotify.com/playlist/{KIMLIK}",
    f"https://open.spotify.com/user/emir/playlist/{KIMLIK}", f"https://open.spotify.com/playlist/{KIMLIK}/x",
    "https://spotify.link/AbCdEf", "javascript:alert(1)", "file:///C:/Windows/notepad.exe", "", "Duman",
])
def test_gecersiz_adresler_reddedilir(adres):
    uri, neden = sp.spotify_uri(adres)
    assert uri is None and neden


def test_uri_ac_ikinci_kat(monkeypatch):
    acilan = []
    monkeypatch.setattr(sp.os, "startfile", lambda u: acilan.append(u))
    GERCEK_URI_AC(f"spotify:playlist:{KIMLIK}")
    for kotu in ("spotify:search:x", "calc.exe", f"spotify:playlist:{KIMLIK} x", "spotify:user:a"):
        with pytest.raises(ValueError):
            GERCEK_URI_AC(kotu)
    assert acilan == [f"spotify:playlist:{KIMLIK}"]


def test_spotify_ac(monkeypatch):
    acilan = []
    monkeypatch.setattr(sp, "_uri_ac", lambda u: acilan.append(u))
    from lotus.yetenekler import vscode
    monkeypatch.setattr(vscode, "protokol_kayitli", lambda p: p == "spotify")
    sonuc = _arac("spotify_ac")(f"https://open.spotify.com/intl-tr/playlist/{KIMLIK}?si=x")
    assert sonuc.startswith("Spotify'da çalma listesi açıldı") and "'çalıyor' deme" in sonuc
    assert acilan == [f"spotify:playlist:{KIMLIK}"]
    monkeypatch.setattr(vscode, "protokol_kayitli", lambda p: False)
    assert "Spotify kurulu görünmüyor" in _arac("spotify_ac")(f"spotify:album:{KIMLIK}")
    assert isinstance(_arac("spotify_ac")("https://spotify.link/x"), Hata) and len(acilan) == 1


def test_adla_calma_durust_arama(monkeypatch):
    acilan = []
    monkeypatch.setattr(sp.os, "startfile", lambda u: acilan.append(u))
    sonuc = _arac("spotify_ara")("Duman Bu Akşam")
    assert acilan == ["spotify:search:Duman%20Bu%20Ak%C5%9Fam"] and "doğrudan çalamıyorum" in sonuc


# ---------------------------------------------------------------- çalan şarkı


def test_calan_sarki_smtc(monkeypatch):
    monkeypatch.setattr(medya, "SAGLAYICI", SahteSmtc(medya.Durum("Bu Akşam", "Duman", "Darmaduman", caliyor=True)))
    monkeypatch.setattr(sp, "_spotify_basliklari", lambda: pytest.fail("SMTC varken başlık okunmaz"))
    assert dis_icerik.ham(_arac("calan_sarki")()) == "Çalan: Duman - Bu Akşam (albüm: Darmaduman)"
    assert dis_icerik.kirli()  # şarkı adı dış metindir


def test_duraklatilmisken_de_okunur(monkeypatch):
    monkeypatch.setattr(medya, "SAGLAYICI", SahteSmtc(medya.Durum("Bu Akşam", "Duman", caliyor=False)))
    assert dis_icerik.ham(_arac("calan_sarki")()) == "Duraklatıldı: Duman - Bu Akşam"


def test_calan_sarki_oturum_yok(monkeypatch):
    monkeypatch.setattr(medya, "SAGLAYICI", SahteSmtc(None))
    monkeypatch.setattr(sp, "_spotify_calisiyor", lambda: False)
    assert "Spotify açık değil" in _arac("calan_sarki")()
    monkeypatch.setattr(sp, "_spotify_calisiyor", lambda: True)
    assert "bir şey çalmıyor" in dis_icerik.ham(_arac("calan_sarki")())


def test_smtc_yoksa_pencere_basligina_duser(monkeypatch):
    monkeypatch.setattr(sp, "_spotify_basliklari", lambda: ["Duman - Bu Akşam"])  # conftest: SMTC kapalı
    assert dis_icerik.ham(_arac("calan_sarki")()) == "Çalan: Duman - Bu Akşam"


# ---------------------------------------------------------------- hedefli denetim


@pytest.mark.parametrize("komut", ["oynat_duraklat", "oynat", "duraklat", "sonraki", "onceki"])
def test_kontrol_smtc_ile_hedefli(monkeypatch, komut):
    smtc = SahteSmtc()
    monkeypatch.setattr(medya, "SAGLAYICI", smtc)
    from lotus import araclar
    monkeypatch.setattr(araclar, "_tus_bas", lambda vk: pytest.fail("genel medya tuşu kullanılmaz"))
    assert _arac("spotify_kontrol")(komut) == sp.KOMUT_METNI[komut] and smtc.komutlar == [komut]


def test_kontrol_reddedilirse_durust(monkeypatch):
    monkeypatch.setattr(medya, "SAGLAYICI", SahteSmtc(komut_sonucu=False))
    assert isinstance(_arac("spotify_kontrol")("sonraki"), Hata)


def test_smtc_yoksa_yalniz_spotify_penceresine(monkeypatch):
    gonderilen = []
    monkeypatch.setattr(sp, "_spotify_calisiyor", lambda: True)
    monkeypatch.setattr(odak, "uygulama_pencereleri", lambda islemler, gorunur=True:
                        [42] if islemler == sp.SPOTIFY_ISLEMLERI and not gorunur else [])
    monkeypatch.setattr(sp, "_uygulama_komutu", lambda h, kod: gonderilen.append((h, kod)))
    sonuc = _arac("spotify_kontrol")("sonraki")
    assert gonderilen == [(42, 11)] and "doğrudan gönderildi" in sonuc


def test_spotify_kapaliyken_hicbir_seye_gonderilmez(monkeypatch):
    monkeypatch.setattr(medya, "SAGLAYICI", SahteSmtc(komut_sonucu=None))  # Spotify oturumu yok
    monkeypatch.setattr(sp, "_spotify_calisiyor", lambda: False)
    assert _arac("spotify_kontrol")("oynat_duraklat") == "Spotify açık değil."  # conftest: komut gönderilse patlardı


def test_gecersiz_komut():
    assert isinstance(_arac("spotify_kontrol")("ses_ac"), Hata)


# ---------------------------------------------------------------- SMTC sağlayıcısı: oturum seçimi


class _Islem:
    """Sahte IAsyncOperation (wait + get_results)."""

    def __init__(self, deger, bitmez=False):
        self.deger, self.bitmez = deger, bitmez

    def wait(self, sure):
        if self.bitmez:
            threading.Event().wait(sure)
            return 0  # STARTED
        return 1

    def get_results(self):
        return self.deger


class _Ozellik:
    title, artist, album_title = "Bu Akşam", "Duman", "Darmaduman"


class _Bilgi:
    playback_status, is_shuffle_active, auto_repeat_mode = 5, True, 2


class _Oturum:
    def __init__(self, kimlik):
        self.source_app_user_model_id, self.cagrilar = kimlik, []

    def try_get_media_properties_async(self):
        return _Islem(_Ozellik())

    def get_playback_info(self):
        return _Bilgi()

    def __getattr__(self, ad):
        if ad.startswith("try_"):
            def f():
                self.cagrilar.append(ad)
                return _Islem(True)
            return f
        raise AttributeError(ad)


@pytest.fixture
def oturumlar(monkeypatch):
    liste = [_Oturum("Chrome"), _Oturum("MSEdge"), _Oturum("Spotify.exe")]

    class Y:
        @staticmethod
        def get_sessions():
            return liste

    class Yonetici:
        @staticmethod
        def request_async():
            return _Islem(Y())
    monkeypatch.setattr(medya, "_yukle", lambda: Yonetici)
    return liste


def test_saglayici_yalniz_spotify_oturumunu_kullanir(oturumlar):
    s = medya.SmtcSaglayici()
    assert s.komut("sonraki") is True
    assert [o.cagrilar for o in oturumlar] == [[], [], ["try_skip_next_async"]]
    d = s.durum()
    assert (d.baslik, d.sanatci, d.caliyor, d.karisik, d.tekrar) == ("Bu Akşam", "Duman", False, True, "liste")


def test_saglayici_spotify_yoksa_none(oturumlar):
    del oturumlar[2]
    s = medya.SmtcSaglayici()
    assert s.durum() is None and s.komut("oynat") is None
    assert all(o.cagrilar == [] for o in oturumlar)  # tarayıcıdaki oturuma gitmedi


def test_saglayici_takilirsa_medya_yok(monkeypatch):
    class Yonetici:
        @staticmethod
        def request_async():
            return _Islem(None, bitmez=True)
    monkeypatch.setattr(medya, "_yukle", lambda: Yonetici)
    monkeypatch.setattr(medya, "SURE", 0.2)
    with pytest.raises(medya.MedyaYok):
        medya.SmtcSaglayici().durum()


@pytest.mark.parametrize("kimlik, beklenen", [
    ("Spotify.exe", True), ("spotify.exe", True), ("C:\\Users\\a\\AppData\\Roaming\\Spotify\\Spotify.exe", True),
    ("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", True), ("Chrome", False), ("MSEdge", False),
    ("spotify.exe.kotu", False), ("NotSpotify.exe", False), ("", False), (None, False),
])
def test_spotify_mu(kimlik, beklenen):
    assert medya.spotify_mu(kimlik) is beklenen


def test_medya_dene_oturuma_bakmaz(monkeypatch):
    """Derleme kontrolü: winrt yükleniyor mu; request_async çağrılmaz."""
    class Yonetici:
        @staticmethod
        def request_async():
            raise AssertionError("oturuma bakılmamalı")
    monkeypatch.setattr(medya, "_yukle", lambda: Yonetici)
    assert medya.dene() == 0

    def yok():
        raise medya.MedyaYok("tablo yok")
    monkeypatch.setattr(medya, "_yukle", yok)
    assert medya.dene() == 1


def test_winrt_gelistirme_ortaminda_yuklu():
    assert medya.kullanilabilir()  # requirements.txt'te; yoksa Lotus pencere başlığına düşer


# ---------------------------------------------------------------- kısayollar (karışık, tekrar, beğen)


@pytest.fixture
def pencere(monkeypatch):
    """Sahte pencereler: 1 = Spotify, 2 = not defteri, 3 = terminal."""
    d = {"on": 2, "basilan": [], "getir": [], "getirince": None,
         "islem": {1: "spotify.exe", 2: "notepad.exe", 3: "windowsterminal.exe", 0: ""}}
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
    monkeypatch.setattr(sp, "_bekle", lambda s: None)
    return d


@pytest.mark.parametrize("islem, tuslar", [("karisik", (0x11, 0x53)), ("tekrar", (0x11, 0x52)),
                                           ("begen", (0x12, 0x10, 0x42))])
def test_spotify_kisayollari_ve_geri_donus(pencere, islem, tuslar):
    _arac("spotify_ayar")(islem)
    assert pencere["basilan"] == [tuslar] and pencere["getir"] == [1, 2]  # Spotify öne, sonra not defterine dönüş


def test_one_getirince_baska_pencere_ondeyse_basilmaz(pencere):
    pencere["getirince"] = 3  # Spotify yerine terminal öne geçti
    sonuc = _arac("spotify_ayar")("karisik")
    assert isinstance(sonuc, Hata) and "tuşa basmadım" in sonuc and pencere["basilan"] == []


def test_tustan_hemen_once_spotify_degilse_basilmaz(pencere, monkeypatch):
    sayac = {"n": 0}

    def islem_adi(h):  # ilk bakışta Spotify, tuştan hemen önceki denetimde başka bir işlem
        sayac["n"] += 1
        return "spotify.exe" if h == 1 and sayac["n"] < 2 else "cmd.exe"
    monkeypatch.setattr(odak, "islem_adi", islem_adi)
    pencere["on"] = 1
    assert isinstance(_arac("spotify_ayar")("tekrar"), Hata) and pencere["basilan"] == []


def test_spotify_penceresi_yoksa_basilmaz(pencere):
    pencere["islem"][1] = "chrome.exe"
    assert "görünmüyor" in _arac("spotify_ayar")("begen") and pencere["basilan"] == []


def test_durum_okunursa_soyler_okunamazsa_degistirdim_der(pencere, monkeypatch):
    monkeypatch.setattr(medya, "SAGLAYICI", SahteSmtc(medya.Durum("a", karisik=True, tekrar="şarkı")))
    assert _arac("spotify_ayar")("karisik") == "Karışık çalma açıldı."
    assert _arac("spotify_ayar")("tekrar") == "Şarkı tekrarı açıldı."
    monkeypatch.setattr(medya, "SAGLAYICI", SahteSmtc(medya.Durum("a")))
    assert "değiştirdim" in _arac("spotify_ayar")("karisik")
    sonuc = _arac("spotify_ayar")("begen")
    assert "değiştirdim" in sonuc and "'Beğendim' deme" in sonuc


# ---------------------------------------------------------------- sınıflar, deneme modu


def test_risk_siniflari():
    for ad in ("spotify_kontrol", "spotify_ayar", "spotify_ac"):
        assert dis_icerik.RISK[ad] == ("ic", "sistem")
    assert dis_icerik.RISK["calan_sarki"] == ("dis", "yok")


def test_kirli_turda_spotify_adresi_sorar(monkeypatch):
    dis_icerik.kirlet()
    assert _arac("spotify_ac")(f"spotify:playlist:{KIMLIK}") == dis_icerik.KIRLI_ONAYSIZ


@pytest.mark.parametrize("metin, arac, args", [
    ("Spotify'da ne çalıyor", "calan_sarki", ()), ("bu şarkı ne", "calan_sarki", ()),
    ("Spotify'ı duraklat", "spotify_kontrol", ("duraklat",)),
    ("Spotify'da sonraki şarkıya geç", "spotify_kontrol", ("sonraki",)),
    ("Spotify'da önceki şarkı", "spotify_kontrol", ("onceki",)),
    ("Spotify'ı devam ettir", "spotify_kontrol", ("oynat",)),
    ("karışık çalmayı aç", "spotify_ayar", ("karisik",)), ("şarkıyı tekrarla", "spotify_ayar", ("tekrar",)),
    ("bu şarkıyı beğen", "spotify_ayar", ("begen",)),
    (f"https://open.spotify.com/playlist/{KIMLIK} aç", "spotify_ac", (f"https://open.spotify.com/playlist/{KIMLIK}",)),
    (f"spotify:playlist:{KIMLIK} aç", "spotify_ac", (f"spotify:playlist:{KIMLIK}",)),
])
def test_deneme_modu_niyetleri(metin, arac, args):
    cagri = []
    a = dm.Anlayici({arac: lambda *x: cagri.append(x) or "Tamam."})
    assert a.cevapla(metin) == "Tamam." and cagri == [args]


@pytest.mark.parametrize("metin, niyet", [("spotify aç", "uygulama"), ("sonraki şarkı", "medya"),
                                         ("müziği durdur", "medya"), ("youtube.com'u aç", "adres")])
def test_eski_niyetler_bozulmadi(metin, niyet):
    assert dm.Anlayici({}).anla(metin).ad == niyet
