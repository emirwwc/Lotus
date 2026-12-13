"""'Videoyu kapat': Lotus'un açtığı sekmeyi (başlığı değişse de) tanıma, tam ekrandan çıkma, dürüst sonuç.
Gerçek tarayıcıya dokunulmaz: sekmeler, tuşlar ve pencereler sahte."""
import sys
import time
from types import SimpleNamespace

import pytest

from lotus.onay import Hata
from lotus.yetenekler import spotify


class Sekme:
    def __init__(self, ad, kimlik, kilitli=False, dar=False):
        """kilitli: kapat düğmesi hiç etkinleşmez. dar: daralmış sekme, düğme yalnız sekme etkinken etkin."""
        self.ad, self.kimlik, self.kilitli, self.dar = ad, kimlik, kilitli, dar


class Dugme:
    def __init__(self, sekme, etkin):
        self.sekme, self.etkin, self.basildi = sekme, etkin, False


PENCERE, BASKA_PENCERE = 11, 22


class Tarayici:
    """Sahte Chromium: sekmeler, etkin sekme, tam ekran (sekme şeridi gizli), kapat düğmeleri, Ctrl+W.
    Sekme seçilince tarayıcı düğmeyi YENİDEN oluşturur: eski düğme öğesi devre dışı kalır."""

    def __init__(self, *sekmeler, tam_ekran=False):
        self.sekmeler = list(sekmeler)
        self.tam_ekran = tam_ekran
        self.etkin = None
        self.olaylar = []
        self.sonraki = 100
        self.dugmeler = []
        self.on = BASKA_PENCERE      # öndeki pencere (kullanıcı başka bir programda)
        self.one_gelir = True        # tarayıcı penceresi öne getirilebilir mi
        self.tuslar = []

    def listele(self):
        self.olaylar.append("listele")
        return [] if self.tam_ekran else [(s.ad, s) for s in self.sekmeler]

    def dugme_bul(self, s):
        if s not in self.sekmeler:
            return None
        d = Dugme(s, etkin=not s.kilitli and (not s.dar or self.etkin is s))
        self.dugmeler.append(d)
        return d

    def bas(self, d):
        if not d.etkin:
            raise RuntimeError("ElementNotEnabledException")
        d.basildi = True
        self.olaylar.append(("kapat", d.sekme.ad))
        self.sekmeler.remove(d.sekme)

    def sec(self, s):
        self.etkin = s
        self.olaylar.append(("seç", s.ad))

    def one_getir(self, h):
        if self.one_gelir:
            self.on = h
        return self.on == h

    def gonder(self, tus):
        self.tuslar.append((tus, self.on))
        if tus == "ctrl+w" and self.on == PENCERE and self.etkin in self.sekmeler:
            self.sekmeler.remove(self.etkin)
            self.olaylar.append(("ctrl+w", self.etkin.ad))
            self.etkin = self.sekmeler[0] if self.sekmeler else None

    def cikar(self):
        self.olaylar.append("tam ekrandan çık")
        if self.tam_ekran:
            self.tam_ekran = False
            return 1
        return 0

    def ac(self, url):
        self.sonraki += 1
        self.sekmeler.append(Sekme(url.replace("https://www.", ""), self.sonraki))  # başlık henüz URL
        self.olaylar.append(("aç", url))


@pytest.fixture
def tarayici(monkeypatch):
    t = Tarayici()
    monkeypatch.setattr(spotify, "tarayici_sekmeleri", t.listele)
    monkeypatch.setattr(spotify, "_kimlik", lambda s: s.kimlik)
    monkeypatch.setattr(spotify, "_kapat_dugmesi", t.dugme_bul)
    monkeypatch.setattr(spotify, "_etkin_mi", lambda d: d.etkin)
    monkeypatch.setattr(spotify, "_bas", t.bas)
    monkeypatch.setattr(spotify, "_sec", t.sec)
    monkeypatch.setattr(spotify, "_secili_mi", lambda s: t.etkin is s)
    monkeypatch.setattr(spotify, "_sekme_penceresi", lambda s: PENCERE if s in t.sekmeler else 0)
    monkeypatch.setattr(spotify, "_tarayici_adi", lambda s: "Chrome")
    monkeypatch.setattr(spotify, "_one_getir", t.one_getir)
    monkeypatch.setattr(spotify, "u", SimpleNamespace(GetForegroundWindow=lambda: t.on))
    monkeypatch.setitem(sys.modules, "keyboard", SimpleNamespace(send=t.gonder))
    monkeypatch.setattr(spotify, "_tam_ekrandan_cikar", t.cikar)
    monkeypatch.setattr(spotify, "_tarayici_pencereleri", lambda: [])
    monkeypatch.setattr(spotify.webbrowser, "open", t.ac)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    monkeypatch.setattr(spotify, "_son_video", {"baslik": None, "kimlik": None})
    return t


def _video_kapat():
    return {f.__name__: f for f in spotify.araclar()}["video_kapat"]


def _acik_adlar(t):
    return [s.ad for s in t.sekmeler]


# ---------------------------------------------------------------- başlığı değişmiş sekmeyi tanıma


def test_basligi_degismis_lotus_sekmesi_kapanir_kullanicinin_sekmesi_kalir(tarayici):
    lotus = Sekme("Başka bir video (otomatik oynatma) - YouTube - Ses çalıyor - Yüksek bellek kullanımı - 1,0 GB", 7)
    tarayici.sekmeler = [Sekme("Benim izlediğim - YouTube", 3), lotus, Sekme("Gmail", 4)]
    spotify._son_video.update(baslik="lofi hip hop radio - beats to relax", kimlik=7)
    sonuc = _video_kapat()(False)
    assert not isinstance(sonuc, Hata) and "kapatıldı" in sonuc
    assert _acik_adlar(tarayici) == ["Benim izlediğim - YouTube", "Gmail"]
    assert spotify._son_video == {"baslik": None, "kimlik": None}


def test_kimlik_yoksa_baslikla_tanir(tarayici):
    tarayici.sekmeler = [Sekme("Kendi videom - YouTube", 3), Sekme("lofi hip hop radio - beats to relax - YouTube", 8)]
    spotify._son_video.update(baslik="lofi hip hop radio - beats to relax", kimlik=None)
    assert "kapatıldı" in _video_kapat()(False)
    assert _acik_adlar(tarayici) == ["Kendi videom - YouTube"]


def test_lotus_kaydi_yoksa_tek_acik_youtube_sekmesi_kapanir(tarayici):
    tarayici.sekmeler = [Sekme("Bir video - YouTube - Yüksek bellek kullanımı - 886 MB", 3), Sekme("Haberler", 4)]
    assert "kapatıldı" in _video_kapat()(False)
    assert _acik_adlar(tarayici) == ["Haberler"]


def test_birden_cok_aday_varsa_hicbiri_kapanmaz_ve_sorar(tarayici):
    tarayici.sekmeler = [Sekme("Video A - YouTube", 3), Sekme("Video B - YouTube", 4)]
    spotify._son_video.update(baslik="tamamen başka bir şey", kimlik=99)  # Lotus'un sekmesi kullanıcı kapatmış
    sonuc = _video_kapat()(False)
    assert isinstance(sonuc, Hata) and "HİÇBİRİNİ" in sonuc and "kapattım' deme" in sonuc
    assert len(tarayici.sekmeler) == 2


def test_hepsi_denince_tum_youtube_sekmeleri_kapanir_digerleri_kalir(tarayici):
    tarayici.sekmeler = [Sekme("Video A - YouTube", 3), Sekme("Video B - YouTube - Ses çalıyor", 4),
                         Sekme("Instagram", 5), Sekme("(2) YouTube", 6)]
    sonuc = _video_kapat()(True)
    assert "3 YouTube sekmesi kapatıldı" in sonuc
    assert _acik_adlar(tarayici) == ["Instagram"]


# ---------------------------------------------------------------- tam ekran


def test_tam_ekrandan_cikip_kapatir(tarayici):
    tarayici.sekmeler = [Sekme("Lofi - YouTube", 7), Sekme("Gmail", 4)]
    tarayici.tam_ekran = True  # sekme şeridi gizli: tam ekrandan çıkmadan sekme görünmez
    spotify._son_video.update(baslik="Lofi", kimlik=7)
    sonuc = _video_kapat()(False)
    assert "kapatıldı" in sonuc and _acik_adlar(tarayici) == ["Gmail"]
    assert tarayici.olaylar.index("tam ekrandan çık") < tarayici.olaylar.index("listele")


def test_tam_ekrandan_cikarken_tus_yalniz_dogru_pencere_ondeyken(monkeypatch):
    gonderilen = []
    monkeypatch.setitem(sys.modules, "keyboard", SimpleNamespace(send=gonderilen.append))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    monkeypatch.setattr(spotify, "_tarayici_pencereleri", lambda: [11])
    monkeypatch.setattr(spotify, "_tam_ekran_mi", lambda h: True)
    on = {"h": 22}  # öne getirme başarısız: başka pencere önde
    monkeypatch.setattr(spotify, "_one_getir", lambda h: on["h"] == h)
    monkeypatch.setattr(spotify, "u", SimpleNamespace(IsZoomed=lambda h: False, GetForegroundWindow=lambda: on["h"]))
    assert spotify._tam_ekrandan_cikar() == 0 and gonderilen == []
    on["h"] = 11  # tarayıcı önde: Esc gönderilir
    tam = iter([False])
    monkeypatch.setattr(spotify, "_tam_ekran_mi", lambda h, _t=tam: True if gonderilen == [] else next(_t, False))
    assert spotify._tam_ekrandan_cikar() == 1 and gonderilen == ["esc"]


def test_buyutulmus_pencereye_f11_basilmaz(monkeypatch):
    gonderilen = []
    monkeypatch.setitem(sys.modules, "keyboard", SimpleNamespace(send=gonderilen.append))
    monkeypatch.setattr(spotify, "_tarayici_pencereleri", lambda: [11])
    monkeypatch.setattr(spotify, "_tam_ekran_mi", lambda h: True)
    monkeypatch.setattr(spotify, "_one_getir", lambda h: True)
    monkeypatch.setattr(spotify, "u", SimpleNamespace(IsZoomed=lambda h: True, GetForegroundWindow=lambda: 11))
    assert spotify._tam_ekrandan_cikar() == 0 and gonderilen == []


# ---------------------------------------------------------------- dürüst sonuç


def test_hic_sekme_okunamazsa_kapattim_demez(tarayici):
    sonuc = _video_kapat()(False)
    assert isinstance(sonuc, Hata) and "okuyamadım" in sonuc and "deme" in sonuc


def test_youtube_sekmesi_yoksa_zaten_kapali_der(tarayici):
    tarayici.sekmeler = [Sekme("Gmail", 4)]
    sonuc = _video_kapat()(False)
    assert isinstance(sonuc, Hata) and "zaten kapalı" in sonuc


def test_youtube_gecen_ama_taninmayan_sekmede_zaten_kapali_demez(tarayici):
    tarayici.sekmeler = [Sekme("YouTube Premium hakkında - Google'da Ara", 4)]
    sonuc = _video_kapat()(False)
    assert isinstance(sonuc, Hata) and "tanıyamadım" in sonuc and "zaten kapalı" not in sonuc
    assert len(tarayici.sekmeler) == 1


def test_kapat_dugmesi_calismazsa_kapattim_demez_nedeni_dogru_soyler(tarayici):
    tarayici.sekmeler = [Sekme("Lofi - YouTube", 7, kilitli=True), Sekme("Gmail", 4)]
    tarayici.one_gelir = False  # Chrome penceresi öne gelmiyor: Ctrl+W de gönderilemez
    spotify._son_video.update(baslik="Lofi", kimlik=7)
    sonuc = _video_kapat()(False)
    assert isinstance(sonuc, Hata) and "kapatamadım" in sonuc and "'kapattım' deme" in sonuc
    assert "Chrome kapat düğmesini devre dışı bıraktı" in sonuc and "öne getiremediğim" in sonuc
    assert tarayici.tuslar == []
    assert spotify._son_video["kimlik"] == 7  # hâlâ açık: kayıt silinmez


def test_basari_dogrulanmadan_kapatildi_denmez(tarayici, monkeypatch):
    """Kapat düğmesine 'basıldı' ama sekme hâlâ listedeyse başarı sayılmaz."""
    tarayici.sekmeler = [Sekme("Lofi - YouTube", 7)]
    monkeypatch.setattr(spotify, "_bas", lambda d: None)  # basıldı ama kapanmadı
    sonuc = _video_kapat()(False)
    assert isinstance(sonuc, Hata) and "kapatamadım" in sonuc and "hâlâ açık" in sonuc


# ---------------------------------------------------------------- daralan sekme: devre dışı kapat düğmesi


def test_daralan_sekmede_secip_yeniden_bulunan_dugmeye_basar(tarayici, caplog):
    import logging
    gmail, video = Sekme("Gmail", 4), Sekme("Lofi - YouTube - Ses çalıyor", 7, dar=True)
    tarayici.sekmeler = [gmail, video]
    tarayici.etkin = gmail  # kullanıcı başka sekmede
    spotify._son_video.update(baslik="Lofi", kimlik=7)
    with caplog.at_level(logging.INFO, logger="lotus.sekme"):
        sonuc = _video_kapat()(False)
    assert "kapatıldı" in sonuc and _acik_adlar(tarayici) == ["Gmail"]
    ilk, *sonraki = tarayici.dugmeler
    assert not ilk.etkin and not ilk.basildi                    # eski (önbellekteki) öğe kullanılmadı
    assert any(d.basildi and d is not ilk for d in sonraki)     # seçtikten sonra yeniden bulunan düğme
    assert tarayici.tuslar == []                                # tuş gönderilmedi, pencere öne gelmedi
    assert tarayici.on == BASKA_PENCERE
    assert tarayici.etkin is gmail                              # kullanıcının sekmesine geri dönüldü
    log = caplog.text
    assert "yol=secip_yeniden" in log and "hedef etkin sekmeydi=False" in log


def test_dugme_etkinse_dogrudan_basar(tarayici, caplog):
    import logging
    tarayici.sekmeler = [Sekme("Lofi - YouTube", 7)]
    with caplog.at_level(logging.INFO, logger="lotus.sekme"):
        assert "kapatıldı" in _video_kapat()(False)
    assert ("seç", "Lofi - YouTube") not in tarayici.olaylar and "yol=dugme" in caplog.text


def test_son_care_ctrl_w_yalniz_pencere_ondeyken_ve_sekme_etkinken(tarayici, caplog):
    import logging
    gmail, video = Sekme("Gmail", 4), Sekme("Lofi - YouTube", 7, kilitli=True)
    tarayici.sekmeler = [gmail, video]
    tarayici.etkin = gmail
    with caplog.at_level(logging.INFO, logger="lotus.sekme"):
        sonuc = _video_kapat()(False)
    assert "kapatıldı" in sonuc and _acik_adlar(tarayici) == ["Gmail"]
    assert tarayici.tuslar == [("ctrl+w", PENCERE)]   # tuş yalnız tarayıcı öndeyken
    assert tarayici.on == BASKA_PENCERE               # sonra kullanıcının penceresine dönüldü
    assert "yol=ctrl_w" in caplog.text


def test_pencere_one_gelmezse_ctrl_w_gonderilmez(tarayici):
    tarayici.sekmeler = [Sekme("Gmail", 4), Sekme("Lofi - YouTube", 7, kilitli=True)]
    tarayici.one_gelir = False
    assert isinstance(_video_kapat()(False), Hata)
    assert tarayici.tuslar == [] and len(tarayici.sekmeler) == 2


def test_sekme_etkin_yapilamazsa_ctrl_w_gonderilmez(tarayici, monkeypatch):
    gmail, video = Sekme("Gmail", 4), Sekme("Lofi - YouTube", 7, kilitli=True)
    tarayici.sekmeler = [gmail, video]
    tarayici.etkin = gmail
    monkeypatch.setattr(spotify, "_sec", lambda s: None)  # seçim tutmuyor: Ctrl+W yanlış sekmeyi kapatırdı
    sonuc = _video_kapat()(False)
    assert isinstance(sonuc, Hata) and "etkin sekme yapamadım" in sonuc
    assert tarayici.tuslar == [] and len(tarayici.sekmeler) == 2


def test_yeni_video_acarken_onceki_sekme_icin_ctrl_w_kullanilmaz(tarayici, monkeypatch):
    """Ctrl+W yalnız kullanıcı açıkça kapatmak istediğinde: video açarken önceki sekmeyi kapatmak için değil."""
    import threading
    monkeypatch.setattr(threading, "Thread", AnindaThread)
    tarayici.sekmeler = [Sekme("Eski video - YouTube", 7, kilitli=True)]
    spotify._son_video.update(baslik="Eski video", kimlik=7)
    spotify._videoyu_ac("https://www.youtube.com/watch?v=b", "yeni video")
    assert tarayici.tuslar == []


@pytest.mark.parametrize("hazirla", ["kilitli_one_gelmez", "kilitli_secilemez", "dugme_yok", "basildi_kapanmadi"])
def test_donus_metninde_guvenlik_ya_da_izin_gecmez(tarayici, monkeypatch, hazirla):
    tarayici.sekmeler = [Sekme("Gmail", 4), Sekme("Lofi - YouTube", 7, kilitli=True)]
    tarayici.etkin = tarayici.sekmeler[0]
    if hazirla == "kilitli_one_gelmez":
        tarayici.one_gelir = False
    elif hazirla == "kilitli_secilemez":
        monkeypatch.setattr(spotify, "_sec", lambda s: None)
    elif hazirla == "dugme_yok":
        monkeypatch.setattr(spotify, "_kapat_dugmesi", lambda s: None)
        tarayici.one_gelir = False
    else:
        tarayici.sekmeler[1].kilitli = False
        monkeypatch.setattr(spotify, "_bas", lambda d: None)
    for sonuc in (_video_kapat()(False), {f.__name__: f for f in spotify.araclar()}["sekme_kapat"]("Lofi", False)):
        assert isinstance(sonuc, Hata), sonuc
        kucuk = sonuc.lower()
        assert "güvenlik" not in kucuk and "izin" not in kucuk, sonuc
        assert "kapatamadım" in kucuk


# ---------------------------------------------------------------- açarken sekmeyi tanıma


class AnindaThread:
    def __init__(self, target, args=(), **k):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


def test_acilan_sekme_kaydedilir_ve_sonra_basligi_degisse_de_kapanir(tarayici, monkeypatch):
    import threading
    monkeypatch.setattr(threading, "Thread", AnindaThread)
    tarayici.sekmeler = [Sekme("Kendi videom - YouTube", 3), Sekme("Gmail", 4)]
    spotify._videoyu_ac("https://www.youtube.com/watch?v=abc", "lofi hip hop radio")
    assert spotify._son_video["kimlik"] == 101 and spotify._son_video["baslik"] == "lofi hip hop radio"
    tarayici.sekmeler[-1].ad = "Otomatik oynatılan başka video - YouTube - Yüksek bellek kullanımı - 1,1 GB"
    assert "kapatıldı" in _video_kapat()(False)
    assert _acik_adlar(tarayici) == ["Kendi videom - YouTube", "Gmail"]


def test_yeni_video_acarken_kullanicinin_youtube_sekmelerine_dokunulmaz(tarayici, monkeypatch):
    import threading
    monkeypatch.setattr(threading, "Thread", AnindaThread)
    tarayici.sekmeler = [Sekme("Kendi videom - YouTube", 3)]
    spotify._videoyu_ac("https://www.youtube.com/watch?v=a", "ilk video")
    nasil = spotify._videoyu_ac("https://www.youtube.com/watch?v=b", "ikinci video")
    assert nasil == "önceki video sekmesi kapatıldı"
    assert _acik_adlar(tarayici) == ["Kendi videom - YouTube", "youtube.com/watch?v=b"]
    assert spotify._son_video["kimlik"] == 102


def test_yeni_sekme_yoksa_kimlik_kaydedilmez_baslik_kalir(tarayici, monkeypatch):
    saat = [0.0]
    monkeypatch.setattr(time, "monotonic", lambda: saat.__setitem__(0, saat[0] + 1) or saat[0])
    tarayici.sekmeler = [Sekme("Gmail", 4)]
    spotify._son_video.update(baslik="video", kimlik=None)
    spotify._yeni_sekmeyi_kaydet({4}, "video", sure=5)
    assert spotify._son_video == {"baslik": "video", "kimlik": None}


def test_birden_cok_yeni_sekmede_video_basligi_olani_secer(tarayici):
    tarayici.sekmeler = [Sekme("Gmail", 4), Sekme("Yeni Sekme", 50), Sekme("lofi radio - YouTube", 51)]
    spotify._son_video.update(baslik="lofi radio", kimlik=None)
    spotify._yeni_sekmeyi_kaydet({4}, "lofi radio")
    assert spotify._son_video["kimlik"] == 51


# ---------------------------------------------------------------- sekme adı tanıma


@pytest.mark.parametrize("ad, youtube", [
    ("Lofi Girl - YouTube - Yüksek bellek kullanımı - 1,0 GB", True),  # log'daki gerçek sorun (Chrome TR)
    ("Lofi - YouTube - Ses çalıyor - Yüksek bellek kullanımı - 886 MB", True),
    ("Lofi - YouTube - Bellek kullanımı - 1,0 GB", True),
    ("Lofi - YouTube - High memory usage - 1.2 GB", True),
    ("Lofi - YouTube - Bilinmeyen yeni bir ek - 2 GB", True),
    ("(1) YouTube", True), ("YouTube", True), ("(3) Lofi - YouTube", True), ("(99+) Lofi - YouTube", True),
    ("YouTube Music hakkında - Google'da Ara", False), ("Instagram", False), ("Lofi - YouTubers", False),
])
def test_youtube_sekmesi_tanima(ad, youtube):
    assert spotify._youtube_mu(ad) is youtube


def test_durum_ekleri_atilir():
    assert spotify._sekme_adi("Lofi - YouTube - Ses çalıyor - Yüksek bellek kullanımı - 1,0 GB") == "Lofi - YouTube"


# ---------------------------------------------------------------- talimat ve araç açıklamaları


def test_talimatta_basari_demedikce_kapattim_deme_kurali(monkeypatch):
    from lotus import beyin, durum
    monkeypatch.setattr(durum, "ek_talimatlar", [])
    h = SimpleNamespace(ozet=lambda: "", kayitlar=[])
    uzun, kisa = beyin.sistem_metni(h, []), beyin.sistem_metni_kisa(h, [])
    assert 'sonucu başarı demedikçe "kapattım", "açtım", "yaptım" DEME' in uzun
    assert "nedenini kullanıcıya dürüstçe söyle" in uzun
    assert "araç sonucundaki\n  nedeni olduğu gibi söyle, kendin neden uydurma" in uzun
    assert 'Araç başarı demedikçe "kapattım/yaptım" deme, nedeni aynen söyle' in kisa


def test_arac_aciklamalari():
    araclar = {f.__name__: f for f in spotify.araclar()}
    doc = araclar["video_kapat"].__doc__
    assert "başlığı değişmiş olsa da" in doc and "tek açık YouTube sekmesi" in doc and "kapatmadın" in doc
    from lotus.yetenekler import kontrol
    pk = {f.__name__: f for f in kontrol.araclar()}["pencere_kapat"].__doc__
    assert "KULLANMA" in pk and "video_kapat" in pk
