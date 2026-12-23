"""lotus/onay.py: onay kapısı. Onay verilmezse araç ÇALIŞMAMALI / sonucu gönderilmemeli."""
import inspect
import types
import threading
import time

import pytest

from lotus import config
from lotus.onay import RED_MESAJI, Hata, Onay, onayli


class SahteArayuz:
    def __init__(self):
        self.mevcut = "bekliyor"
        self.durumlar, self.kartlar, self.gizlendi = [], [], 0

    def durum(self, d):
        self.durumlar.append(d)
        self.mevcut = d

    def onay_goster(self, no, baslik, ayrinti, resim):
        self.kartlar.append((baslik, ayrinti))

    def onay_gizle(self):
        self.gizlendi += 1


class SahteOnay:
    def __init__(self, cevap):
        self.cevap, self.sorulan = cevap, []

    def iste(self, baslik, ayrinti, resim=None, zaman_asimi=90):
        self.sorulan.append((baslik, ayrinti))
        return self.cevap


@pytest.fixture
def listeler(monkeypatch):
    monkeypatch.setattr(config, "ONAY_ONCE", {"tehlikeli_is"})
    monkeypatch.setattr(config, "ONAY_GEREKEN", {"bilgi_gonder"})


def _araclar():
    calisti = []

    def tehlikeli_is(hedef: str, zorla: bool = False) -> str:
        """Riskli bir iş yapar."""
        calisti.append(hedef)
        return f"{hedef} yapıldı"

    def bilgi_gonder(yol: str) -> str:
        """Yerel bilgi hazırlar."""
        calisti.append(yol)
        return "GIZLI ICERIK" if yol != "yok" else Hata("Böyle bir dosya yok.")

    def zararsiz() -> str:
        """Onay gerekmez."""
        calisti.append("zararsiz")
        return "tamam"
    return calisti, tehlikeli_is, bilgi_gonder, zararsiz


# ---------------------------------------------------------------- onayli: "önce" onay


def test_once_onay_reddedilirse_arac_hic_calismaz(listeler):
    calisti, tehlikeli_is, *_ = _araclar()
    onay = SahteOnay(False)
    sarili = onayli(tehlikeli_is, onay, lambda hedef, zorla=False: f"{hedef} yapılsın mı?")
    assert sarili("dosyayı sil") == RED_MESAJI
    assert calisti == []                                   # en önemli kontrol: iş yapılmadı
    assert onay.sorulan == [("dosyayı sil yapılsın mı?", "dosyayı sil")]


def test_once_onay_verilirse_arac_calisir(listeler):
    calisti, tehlikeli_is, *_ = _araclar()
    sarili = onayli(tehlikeli_is, SahteOnay(True), lambda *a, **k: "?")
    assert sarili("x", zorla=True) == "x yapıldı" and calisti == ["x"]


def test_once_onayda_parametreler_gosterilir(listeler):
    _, tehlikeli_is, *_ = _araclar()
    onay = SahteOnay(False)
    onayli(tehlikeli_is, onay, lambda *a, **k: "?")("hedef", zorla=True)
    assert onay.sorulan[0][1] == "hedef\nzorla: True"


# ---------------------------------------------------------------- onayli: "sonra" onay


def test_sonra_onay_reddedilirse_sonuc_gonderilmez(listeler):
    calisti, _, bilgi_gonder, _ = _araclar()
    onay = SahteOnay(False)
    cevap = onayli(bilgi_gonder, onay, lambda yol: "gönderilsin mi?")("a.txt")
    assert cevap == RED_MESAJI and "GIZLI ICERIK" not in cevap
    assert onay.sorulan == [("gönderilsin mi?", "GIZLI ICERIK")]  # kullanıcı neyin gideceğini aynen gördü


def test_sonra_onay_verilirse_sonuc_doner(listeler):
    _, _, bilgi_gonder, _ = _araclar()
    assert onayli(bilgi_gonder, SahteOnay(True), lambda yol: "?")("a.txt") == "GIZLI ICERIK"


def test_hata_sonucu_icin_onay_sorulmaz(listeler):
    _, _, bilgi_gonder, _ = _araclar()
    onay = SahteOnay(True)
    cevap = onayli(bilgi_gonder, onay, lambda yol: "?")("yok")
    assert isinstance(cevap, Hata) and onay.sorulan == []


# ---------------------------------------------------------------- onayli: sarmalanmayanlar


def test_listede_olmayan_arac_sarmalanmaz(listeler):
    *_, zararsiz = _araclar()
    assert onayli(zararsiz, SahteOnay(False), lambda: "?") is zararsiz


def test_onay_nesnesi_yoksa_sarmalanmaz(listeler):
    _, tehlikeli_is, *_ = _araclar()
    assert onayli(tehlikeli_is, None, lambda *a: "?") is tehlikeli_is


def test_kendi_onayini_soran_arac_iki_kez_sorulmaz(listeler):
    _, tehlikeli_is, *_ = _araclar()
    tehlikeli_is.kendi_onayi = True
    assert onayli(tehlikeli_is, SahteOnay(False), lambda *a: "?") is tehlikeli_is


def test_sarmalayici_ad_belge_ve_imzayi_korur(listeler):
    """Gemini aracı adı, docstring'i ve imzasıyla tanır: sarmalanınca değişmemeli."""
    _, tehlikeli_is, bilgi_gonder, _ = _araclar()
    for f in (tehlikeli_is, bilgi_gonder):
        s = onayli(f, SahteOnay(True), lambda *a, **k: "?")
        assert s is not f
        assert s.__name__ == f.__name__ and s.__doc__ == f.__doc__
        assert inspect.signature(s) == inspect.signature(f)


def test_varsayilan_listeler_readme_ile_uyumlu():
    assert {"bilgisayari_tani", "dosya_oku", "pano_oku"} <= config.ONAY_GEREKEN
    assert {"ekrana_bak", "yazi_yaz", "tus_bas", "pencere_kapat", "uygulama_kapat"} <= config.ONAY_ONCE


# ---------------------------------------------------------------- Onay.iste: zaman aşımı, ilk cevap


def test_zaman_asiminda_reddedilir():
    arayuz = SahteArayuz()
    onay = Onay(arayuz)
    bas = time.perf_counter()
    assert onay.iste("Silinsin mi?", "ayrıntı", zaman_asimi=0.05) is False
    assert time.perf_counter() - bas < 1
    assert onay.bekliyor is False and arayuz.gizlendi == 1
    assert arayuz.mevcut == "bekliyor"  # önceki duruma döndü


def _cevapla_sonra(onay, *cevaplar):
    def is_():
        while not onay.bekliyor:
            time.sleep(0.005)
        for c in cevaplar:
            onay.cevapla(c)
    t = threading.Thread(target=is_, daemon=True)
    t.start()
    return t


@pytest.mark.parametrize("cevap", [True, False])
def test_dugme_cevabi(cevap):
    onay = Onay(SahteArayuz())
    _cevapla_sonra(onay, cevap)
    assert onay.iste("?", "", zaman_asimi=5) is cevap


def test_ilk_cevap_gecerli_sonraki_bozamaz():
    onay = Onay(SahteArayuz())
    _cevapla_sonra(onay, False, True)
    assert onay.iste("?", "", zaman_asimi=5) is False


def test_onay_beklenmezken_gelen_cevap_sonraki_onayi_etkilemez():
    onay = Onay(SahteArayuz())
    onay.cevapla(True)  # bekleyen onay yokken
    assert onay.iste("?", "", zaman_asimi=0.05) is False


# ---------------------------------------------------------------- sesli_cevap


def _sesli(metin):
    """sesli_cevap'ın verdiği karar: True (evet), False (hayır) ya da None (anlaşılmadı)."""
    onay = Onay(SahteArayuz())
    onay.bekliyor = True
    anlasildi = onay.sesli_cevap(metin)
    if not anlasildi:
        return None
    return onay._sonuc


@pytest.mark.parametrize("metin", ["evet", "Evet.", "EVET", "evet gönder", "Tamam", "olur", "onaylıyorum",
                                   "izin veriyorum", "Tabii", "elbette", "aynen", "kabul", "devam et",
                                   "gönder bakalım", "yap"])
def test_sesli_evet(metin):
    assert _sesli(metin) is True


@pytest.mark.parametrize("metin", ["hayır", "Hayır.", "HAYIR", "hayir", "Hayır, gönderme", "iptal", "vazgeç",
                                   "istemiyorum", "olmaz", "yapma", "vermiyorum", "dur", "kalsın", "gerek yok",
                                   "reddet", "evet... yok yok, hayır"])
def test_sesli_hayir(metin):
    assert _sesli(metin) is False


@pytest.mark.parametrize("metin", ["bilmiyorum", "bir saniye düşüneyim", "hmm", ""])
def test_sesli_anlasilmayan_cevap_karar_vermez(metin):
    assert _sesli(metin) is None


# ---- eski HATA-6: "yok" içeren açık onay kalıpları (yanlışlıkla RET yönü)


@pytest.mark.parametrize("metin", [
    "sorun yok, gönder", "evet, bir sakıncası yok", "tamam, problem yok", "Sorun yok", "SORUN YOK",
    "hiç sorun yok", "hiçbir sakıncası yok", "mahsuru yok gönderebilirsin", "itirazım yok", "benim için sorun yok",
    "sakıncası yok", "sorun da yok, gönder", "olur", "tamam", "gönder", "Tamamdır", "evet evet",
])
def test_acik_onay_kaliplari(metin):
    assert _sesli(metin) is True


# ---- yanlışlıkla ONAY yönü: karışık, emin olunamayan, soru ya da olumsuz cevaplar asla onay sayılmaz

@pytest.mark.parametrize("metin", [
    "evet ama hayır", "yok yok dur", "evet... hayır", "tamam dur", "dur dur", "gönder... yok gönderme",
    "sorun yok ama gönderme", "evet, yok vazgeçtim", "olur mu bilmem, yapma", "hayır evet", "tamam ama bekle",
    "emin değilim", "evet değil", "gönderme", "yapma", "sakın gönderme", "iptal et", "Hayır sorun yok",
    "sorun yok mu", "evet ama istemiyorum", "kalsın, sorun yok",
])
def test_karisik_ya_da_olumsuz_cevaplar_reddedilir(metin):
    assert _sesli(metin) is False


@pytest.mark.parametrize("metin", [
    "yapamam", "gönderemem ki", "onaylamak mı",  # kökü onay kelimesine benzeyen ama onay olmayanlar
    "tamam mı?", "olur mu", "gönderilsin mi", "evet mi diyorsun",  # soru gibi söylenenler
    "yapsam mı", "devamı nasıl", "peşin mi taksit mi", "sorun var",
])
def test_onay_benzeri_ama_onay_olmayan_cevaplar_onaylanmaz(metin):
    assert _sesli(metin) is not True


# ---- ret kelimeleri tam kelime olarak: çekimler yakalanır, "durum/duruş" gibi başka kelimeler yakalanmaz


@pytest.mark.parametrize("metin", [
    "dur", "durdur", "dursun", "durun", "duralım", "durdurun", "Durdur!", "bekle", "bekleyin", "bekleyelim",
    "vazgeçtim", "vazgeçelim", "istemem", "istemiyoruz", "yapmayın", "yapmasın", "göndermeyin", "gönderilmesin",
    "vermeyin", "etmeyin", "silme", "kapatma", "boş ver", "boşver", "asla", "reddediyorum", "değilim",
    "tamam... durdur", "evet, bekleyin",
])
def test_ret_cekimleri(metin):
    assert _sesli(metin) is False


@pytest.mark.parametrize("metin", [
    "durum iyi, gönder", "duruş güzel, tamam", "durumu anladım, evet", "Durumlar normal, onaylıyorum",
    "duruşma bitti, sorun yok, gönder", "bekçi geldi, tamam", "değişiklik olsun, evet", "yokuş yukarı, olur",
    "sorun yok, durum iyi, gönder",
])
def test_ret_kelimesine_benzeyen_kelimeler_onayi_bozmaz(metin):
    assert _sesli(metin) is True


@pytest.mark.parametrize("metin", ["durum", "duruş", "durumu bilmiyorum", "yokuş"])
def test_ret_kelimesine_benzeyen_tek_basina_karar_vermez(metin):
    assert _sesli(metin) is None


def test_sesli_karar_karar_vermeyince_onay_beklemeye_devam_eder():
    onay = Onay(SahteArayuz())
    onay.bekliyor = True
    assert onay.sesli_cevap("bir saniye") is False and not onay._olay.is_set()
    assert onay.sesli_cevap("belki") is False and not onay._olay.is_set()
    assert onay.sesli_cevap("peki neden") is False and not onay._olay.is_set()
    assert onay.sesli_cevap("tamam mı") is False and not onay._olay.is_set()
    assert onay.sesli_cevap("sorun yok") is True and onay._sonuc is True


# ---- L-001: soru, tereddüt, şart, "bir dakika" ve "peki" asla onay sayılmaz; ret her zaman önce gelir


@pytest.mark.parametrize("metin", [
    "Peki neden?", "peki neden", "Neden peki?", "Peki?", "peki", "Tamam mı?", "Devam edelim mi?",
    "evet ama önce şunu söyle", "sanırım evet", "belki", "nasıl yani",
    # soru kelimeleri ve ekleri (noktalama gelmese de)
    "tamam ne zaman", "evet kim gönderiyor", "hangi dosya tamam", "kaç tane gönder", "niye yap", "niçin olur",
    "nerede tamam", "nereye gönder", "evet nedir", "acaba gönder", "onaylar mısın", "gönderelim miyiz",
    "tamam?", "evet?", "sorun yok?", "olur?",
    # tereddüt ve şart
    "galiba evet", "herhalde olur", "tamam fakat", "evet ancak", "yalnız tamam", "önce şunu yap", "bilmem tamam",
    "evet ama", "belki gönder",
    # "bir dakika / bir saniye": ret değil, karar yok; şartla birlikte de onay vermez
    "tamam ama bir dakika", "bir dakika", "bir saniye", "bi saniye", "bir saniye düşüneyim", "evet bir dakika",
    "tamam, bir sn", "bi dk gönder",
])
def test_l001_belirsiz_soru_ve_sartli_cevaplar_karar_vermez(metin):
    assert _sesli(metin) is None


@pytest.mark.parametrize("metin", [
    "Hayır yapma", "Evet ama vazgeçtim", "dur", "evet hayır", "bir dakika, dur", "bir saniye, iptal",
    "peki neden hayır", "tamam mı? yok, iptal", "sanırım hayır", "belki ama dur", "neden olmasın",
])
def test_l001_ret_ve_bekleme_onceliklidir(metin):
    assert _sesli(metin) is False


@pytest.mark.parametrize("metin", [
    "Evet onaylıyorum", "evet", "tamam", "olur", "sorun yok", "evet gönder", "tamam devam et",
    "onaylıyorum", "kabul", "gönder", "yap", "devam et", "elbette", "tabii", "peki, tamam", "peki gönder",
    "Evet.", "Tamam, gönder.",
])
def test_l001_acik_onay_kabul_edilir(metin):
    assert _sesli(metin) is True


@pytest.mark.parametrize("metin", [
    "neşeyle evet", "amaç belli, tamam", "kimse görmeden gönder", "kaçırmadan gönder", "öncelikle evet",
    "anneme gönder",
])
def test_l001_soru_ve_tereddut_kelimeleri_tam_kelime_aranir(metin):
    # "neşeyle", "amaç", "kimse", "kaçırmadan", "öncelikle" içindeki ne/ama/kim/kaç/önce parçaları etkilemez
    assert _sesli(metin) is True


def test_l001_belirsiz_cevap_karti_kapatmaz_ve_hud_dugmesi_calisir():
    onay = Onay(SahteArayuz())
    onay.bekliyor = True
    for metin in ("Peki neden?", "peki", "sanırım evet", "Devam edelim mi?", "bir dakika", "tamam ama bir saniye"):
        assert onay.sesli_cevap(metin) is False and not onay._olay.is_set()
    onay.cevapla(True)  # HUD "Evet" düğmesi: sesli kurallardan etkilenmez
    assert onay._olay.is_set() and onay._sonuc is True


# ---------------------------------------------------------------- konsol onayı (yazı modu)


@pytest.mark.parametrize("girdi, beklenen", [("e", True), ("Evet", True), (" E ", True), ("h", False), ("", False),
                                             ("hayır", False)])
def test_konsol_onayi_cevaplari(monkeypatch, capsys, girdi, beklenen):
    from lotus.onay import KonsolOnay
    monkeypatch.setattr("builtins.input", lambda istem: girdi)
    assert KonsolOnay().iste("Lotus şunu yapsın mı?", "ayrıntı") is beklenen


def test_konsol_onayi_girdi_kapaliysa_reddeder_uzun_ayrintiyi_kisaltir(monkeypatch, capsys):
    from lotus.onay import KonsolOnay

    def kapali(istem):
        raise EOFError
    monkeypatch.setattr("builtins.input", kapali)
    assert KonsolOnay().iste("Başlık", "x" * 900) is False  # stdin kapalı (arka planda): onaylanmış sayılmaz
    cikti = capsys.readouterr().out
    assert "x" * 800 + " …" in cikti and "x" * 801 not in cikti


def test_konsol_onayinda_dis_icerik_uyarisi(monkeypatch, capsys):
    from lotus import dis_icerik
    from lotus.onay import KonsolOnay
    monkeypatch.setattr("builtins.input", lambda istem: "h")
    dis_icerik.kirlet()
    KonsolOnay().iste("Lotus hafızasına şunu kaydetsin mi?", "bilgi")
    assert dis_icerik.UYARI in capsys.readouterr().out


# ---------------------------------------------------------------- onay yolları denetimi (1.4.2)
# Hiçbir yolda belirsiz durumda onay çıkmaz; zaman aşımı, kart hatası, kapanış ve hata "hayır" sayılır.


def _karti_ac(onay, **k):
    """Kartı ayrı iş parçacığında açar; (sonuç kutusu, iş parçacığı) döner. Kart açılana dek bekler."""
    kutu = {}
    t = threading.Thread(target=lambda: kutu.update(sonuc=onay.iste("Başlık", "ayrıntı", **k)), daemon=True)
    t.start()
    bitis = time.time() + 3
    while not onay.bekliyor and time.time() < bitis:
        time.sleep(0.005)
    assert onay.bekliyor
    return kutu, t


def test_zaman_asimi_hayir_sayilir_ve_kart_kapanir():
    arayuz = SahteArayuz()
    onay = Onay(arayuz)
    assert onay.iste("Başlık", "ayrıntı", zaman_asimi=0.05) is False
    assert not onay.bekliyor and arayuz.gizlendi == 1 and arayuz.mevcut == "bekliyor"


def test_kart_gosterilemezse_hayir_sayilir_ve_beklemede_kalinmaz():
    class BozukArayuz(SahteArayuz):
        def onay_goster(self, *a, **k):
            raise RuntimeError("pencere yok")
    arayuz = BozukArayuz()
    onay = Onay(arayuz)
    bas = time.monotonic()
    assert onay.iste("Başlık", "ayrıntı", zaman_asimi=5) is False
    assert time.monotonic() - bas < 1  # 5 sn beklemeden döner
    assert not onay.bekliyor and arayuz.mevcut == "bekliyor"
    onay.cevapla(True)  # artık açık kart yok: geç gelen tıklama bir şey onaylamaz
    assert onay.iste("Başlık", "ayrıntı", zaman_asimi=0.05) is False


def test_kart_kapatilirken_arayuz_hatasi_sonucu_bozmaz():
    class KapanisBozuk(SahteArayuz):
        def onay_gizle(self):
            raise RuntimeError("pencere kapandı")
    onay = Onay(KapanisBozuk())
    kutu, t = _karti_ac(onay)
    onay.cevapla(False)
    t.join(2)
    assert kutu["sonuc"] is False and not onay.bekliyor


@pytest.mark.parametrize("deger", ["true", "false", 1, "evet", [True], None, 0])
def test_yalniz_gercek_true_onaydir(deger):
    onay = Onay(SahteArayuz())
    kutu, t = _karti_ac(onay)
    onay.cevapla(deger)
    t.join(2)
    assert kutu["sonuc"] is False


def test_eski_karta_gec_gelen_hud_tiklamasi_yeni_karti_onaylamaz():
    onay = Onay(SahteArayuz())
    assert onay.iste("Eski", "a", zaman_asimi=0.02) is False  # kart 1 zaman aşımıyla kapandı
    kutu, t = _karti_ac(onay, zaman_asimi=0.3)  # kart 2
    onay.cevapla(True, kimlik=1)  # kart 1'in Evet düğmesi geç geldi
    t.join(2)
    assert kutu["sonuc"] is False
    kutu, t = _karti_ac(onay)  # kart 3: doğru kimlikle cevap kabul edilir
    onay.cevapla(True, kimlik=3)
    t.join(2)
    assert kutu["sonuc"] is True


def test_hud_api_kimlik_ve_evet_degerini_denetler():
    from lotus.arayuz import Api
    api = object.__new__(Api)
    gelen = []
    api._onay = types.SimpleNamespace(cevapla=lambda evet, secimler=None, kimlik=None: gelen.append((evet, kimlik)))
    api.onay(2, "true")       # metin "true" onay değildir
    api.onay("3", True)       # kimlik sayıya çevrilir
    api.onay(None, True)      # kimliksiz cevap yok sayılır
    api.onay("x", True)
    assert gelen == [(False, 2), (True, 3)]


def test_lotus_kapanirken_acik_kart_hayir_sayilir(monkeypatch):
    from lotus import arayuz as arayuz_mod
    from lotus import hafiza_paneli
    from lotus.yetenekler import gorme
    onay = Onay(SahteArayuz())
    kutu, t = _karti_ac(onay, zaman_asimi=5)
    api = object.__new__(arayuz_mod.Api)
    api._onay = onay
    api._pencere = types.SimpleNamespace(destroy=lambda: None)
    monkeypatch.setattr(hafiza_paneli, "bekleyenleri_uygula", lambda: None)
    monkeypatch.setattr(gorme, "kapat", lambda *a, **k: None)
    api.kapat()
    t.join(2)
    assert kutu["sonuc"] is False and not t.is_alive()


def test_sesli_belirsiz_cevap_sonra_zaman_asimi_hayirdir():
    onay = Onay(SahteArayuz())
    kutu, t = _karti_ac(onay, zaman_asimi=0.2)
    for metin in ("peki", "bir dakika", "sanırım evet", "tamam mı"):
        onay.sesli_cevap(metin)
    t.join(2)
    assert kutu["sonuc"] is False


@pytest.mark.parametrize("girdi", ["emin değilim", "evet değil", "eh", "e?", "ev", "elbette değil", "evetttt hayır",
                                   "  ", "1", "y", "yes"])
def test_konsol_yalniz_e_ya_da_evet_onaydir(monkeypatch, girdi):
    from lotus.onay import KonsolOnay
    monkeypatch.setattr("builtins.input", lambda istem: girdi)
    assert KonsolOnay().iste("Başlık", "ayrıntı") is False


@pytest.mark.parametrize("girdi", ["e", "E", "evet", "Evet.", " EVET "])
def test_konsol_acik_evet(monkeypatch, girdi):
    from lotus.onay import KonsolOnay
    monkeypatch.setattr("builtins.input", lambda istem: girdi)
    assert KonsolOnay().iste("Başlık", "ayrıntı") is True


def test_konsol_ctrl_c_hayir_sayilir(monkeypatch):
    from lotus.onay import KonsolOnay

    def kes(istem):
        raise KeyboardInterrupt
    monkeypatch.setattr("builtins.input", kes)
    assert KonsolOnay().iste("Başlık", "ayrıntı") is False


def test_konsol_secenekler_belirsizse_isaretlenmez(monkeypatch):
    from lotus.onay import KonsolOnay
    cevaplar = iter(["evet", "emin değilim", "e"])
    monkeypatch.setattr("builtins.input", lambda istem: next(cevaplar))
    o = KonsolOnay()
    assert o.iste("Başlık", "a", secenekler=[("a", "A"), ("b", "B")]) is True and o.secimler == {"b"}


def test_secenekli_kart_reddedilince_ve_zaman_asiminda_secim_yok():
    class SecenekliArayuz(SahteArayuz):
        def onay_goster(self, no, baslik, ayrinti, resim, secenekler=None, etiketler=None):
            self.kartlar.append((baslik, ayrinti))
    onay = Onay(SecenekliArayuz())
    assert onay.iste("B", "a", zaman_asimi=0.05, secenekler=[("x", "X")]) is False and onay.secimler == set()
    kutu, t = _karti_ac(onay, secenekler=[("x", "X")])
    onay.cevapla(False, ["x"])
    t.join(2)
    assert kutu["sonuc"] is False and onay.secimler == set()


def test_plan_onayi_yalniz_adim_calisirken_true():
    from lotus.gorev import PlanOnayi
    p = PlanOnayi()
    assert p.iste("B", "a") is False
    p.etkin = True
    assert p.iste("B", "a", secenekler=[("x", "X")]) is True and p.secimler == set()
    p.etkin = "evet"  # yanlış türde bayrak da onay sayılmaz
    assert p.iste("B", "a") is False


def test_sesli_cevap_yazıya_dokulurken_kart_degistiyse_yeni_karti_cevaplamaz():
    onay = Onay(SahteArayuz())
    assert onay.iste("Eski", "a", zaman_asimi=0.02) is False  # kart 1, söz bu kart açıkken duyuldu
    kutu, t = _karti_ac(onay, zaman_asimi=0.3)  # kart 2 açıldı
    onay.sesli_cevap("evet", kimlik=1)
    t.join(2)
    assert kutu["sonuc"] is False
    kutu, t = _karti_ac(onay)
    onay.sesli_cevap("evet", kimlik=3)
    t.join(2)
    assert kutu["sonuc"] is True


def test_konsolda_arama_karti_kirpilmaz(monkeypatch, capsys):
    from lotus import dis_icerik
    from lotus.onay import KonsolOnay
    monkeypatch.setattr("builtins.input", lambda istem: "h")
    uzun = "x" * 2000 + "SIZDIRILAN"
    KonsolOnay().iste("Lotus internette şunu arasın mı?", f"{dis_icerik.ARAMA_NOTU}\n\nsoru: {uzun}")
    cikti = capsys.readouterr().out
    assert "SIZDIRILAN" in cikti and dis_icerik.ARAMA_NOTU in cikti
