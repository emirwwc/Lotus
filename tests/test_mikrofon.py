"""Mikrofon izni ve erişim hataları (lotus/mikrofon.py, Kulak.basla). Gerçek mikrofon, ses sürücüsü ya da kayıt
defteri kullanılmaz: hepsi sahte."""
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import sounddevice as sd

from lotus import mikrofon
from lotus.kulak import Kulak

KOK = Path(__file__).resolve().parent.parent


class SahteArayuz:
    def __init__(self):
        self.uyarilar, self.bilgiler, self.mevcut = [], [], "bekliyor"

    def mikrofon(self, metin, tur=""):
        self.uyarilar.append(metin)

    def bilgi(self, metin):
        self.bilgiler.append(metin)

    def seviye(self, x):
        pass


class SahteAkis:
    def __init__(self):
        self.kapandi = False

    def stop(self):
        pass

    def close(self):
        self.kapandi = True


def _kulak(engel, ac, aralik=0.01):
    """Whisper modeli yüklenmeden Kulak (yalnız mikrofon kısmı)."""
    k = Kulak.__new__(Kulak)
    k.arayuz = SahteArayuz()
    k.akis, k.mikrofon_durumu, k.yeniden = None, None, None
    k.susturuldu = False
    k.agiz = SimpleNamespace(konusuyor=threading.Event(), son_bitis=0.0)
    k.diger_konusuyor = lambda: False
    import queue
    k.kuyruk, k.gurultu = queue.Queue(), 0.005
    k._engel = engel
    k._yeniden_aralik = aralik
    k._akis_ac = ac
    return k


def _bekle(kosul, sure=3.0):
    son = time.time() + sure
    while time.time() < son:
        if kosul():
            return True
        time.sleep(0.01)
    return False


YOK_HATASI = sd.PortAudioError("Error querying device -1")
MESGUL_HATASI = sd.PortAudioError("Unanticipated host error", -9999, (0, 4, "Specified resource is already allocated"))
WASAPI_MESGUL = sd.PortAudioError("Unanticipated host error", -9999, (2, 0x8889000A - 2 ** 32, ""))
WASAPI_RED = sd.PortAudioError("Unanticipated host error", -9999, (2, 0x80070005 - 2 ** 32, ""))


# ---------------------------------------------------------------- kayıt defteri (gizlilik izni)


class SahteWinreg:
    HKEY_LOCAL_MACHINE, HKEY_CURRENT_USER = "HKLM", "HKCU"

    def __init__(self, degerler):
        self.degerler, self.okunan = degerler, []

    def OpenKey(self, kok, alt):
        self.okunan.append((kok, alt))
        if (kok, alt) not in self.degerler:
            raise OSError("anahtar yok")
        deger = self.degerler[(kok, alt)]

        class Anahtar:
            def __enter__(s):
                return deger

            def __exit__(s, *a):
                return False
        return Anahtar()

    def QueryValueEx(self, k, ad):
        return (k, 1)


YOL = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"


@pytest.mark.parametrize("anahtar", [("HKLM", YOL), ("HKCU", YOL), ("HKCU", YOL + r"\NonPackaged")])
def test_gizlilik_ayari_kapaliysa_engel_var(anahtar):
    assert mikrofon.gizlilik_engeli(SahteWinreg({anahtar: "Deny"})) is True


def test_gizlilik_ayari_acik_ya_da_okunamazsa_engel_yok():
    w = SahteWinreg({("HKCU", YOL): "Allow", ("HKCU", YOL + r"\NonPackaged"): "Allow"})
    assert mikrofon.gizlilik_engeli(w) is False
    assert mikrofon.gizlilik_engeli(SahteWinreg({})) is False  # anahtar yok: engel sayılmaz
    assert all("microphone" in alt for _, alt in w.okunan)  # kameranın değil mikrofonun anahtarı


# ---------------------------------------------------------------- hata türleri


@pytest.mark.parametrize("hata, tur", [
    (YOK_HATASI, mikrofon.YOK),
    (sd.PortAudioError("Invalid device", -9996), mikrofon.YOK),
    (sd.PortAudioError("Unanticipated host error", -9999, (0, 2, "bad device id")), mikrofon.YOK),
    (sd.PortAudioError("Device unavailable", -9985), mikrofon.MESGUL),
    (MESGUL_HATASI, mikrofon.MESGUL),
    (WASAPI_MESGUL, mikrofon.MESGUL),
    (WASAPI_RED, mikrofon.IZIN_YOK),
    (OSError("PortAudio library not found"), mikrofon.HATA),
    (RuntimeError("beklenmedik"), mikrofon.HATA),
])
def test_hata_turu(hata, tur):
    assert mikrofon.hata_turu(hata) == tur


def test_mesajlar_ayri_ve_durust():
    m = mikrofon.MESAJLAR
    assert m[mikrofon.IZIN_YOK].startswith(
        "Mikrofona erişemiyorum. Windows Ayarlar › Gizlilik ve güvenlik › Mikrofon › Masaüstü uygulamalarının "
        "erişmesine izin ver")
    assert "başka bir uygulama" in m[mikrofon.MESGUL] and "izin" not in m[mikrofon.MESGUL].lower()
    assert "bulunamadı" in m[mikrofon.YOK]
    assert len(set(m.values())) == len(m)
    assert all("yazı kutusu" in v for v in m.values())


def test_izin_kapaliyken_mikrofon_acilmaya_calisilmaz():
    """İzin kapalıyken yalnız kayıt defterine bakılır: akış açılmaz (Windows'un mikrofon simgesi yanmaz)."""
    acildi = []
    assert mikrofon.dene(lambda: acildi.append(1), engel=lambda: True) == (mikrofon.IZIN_YOK, None)
    assert acildi == []


# ---------------------------------------------------------------- Kulak: çökmez, uyarır, yeniden dener


def test_izin_kapali_uyari_gosterir_cokmez_sonra_acilinca_baglanir():
    izin = {"kapali": True}
    akis = SahteAkis()
    k = _kulak(lambda: izin["kapali"], lambda: akis)
    k.basla()  # çökmez
    assert k.akis is None and k.mikrofon_durumu == mikrofon.IZIN_YOK
    assert k.arayuz.uyarilar == [mikrofon.MESAJLAR[mikrofon.IZIN_YOK]]
    assert k.yeniden is not None and k.yeniden.calisiyor
    time.sleep(0.08)  # birkaç deneme: aynı uyarı tekrar tekrar gönderilmez
    assert k.arayuz.uyarilar == [mikrofon.MESAJLAR[mikrofon.IZIN_YOK]]
    izin["kapali"] = False  # kullanıcı izni açtı: yeniden başlatmadan bağlanır
    assert _bekle(lambda: k.akis is akis)
    assert k.mikrofon_durumu == mikrofon.TAMAM
    assert k.arayuz.uyarilar[-1] is None and k.arayuz.bilgiler[-1] == mikrofon.BAGLANDI
    assert _bekle(lambda: not k.yeniden.calisiyor)  # bağlanınca deneme durur


def test_mikrofon_yoksa_ayri_mesaj_ve_sonra_takilinca_baglanir():
    durum = {"var": False}
    akis = SahteAkis()

    def ac():
        if not durum["var"]:
            raise YOK_HATASI
        return akis
    k = _kulak(lambda: False, ac)
    k.basla()
    assert k.arayuz.uyarilar == [mikrofon.MESAJLAR[mikrofon.YOK]]
    durum["var"] = True
    assert _bekle(lambda: k.akis is akis) and k.arayuz.uyarilar[-1] is None


def test_mesgulse_ayri_mesaj_birakilinca_baglanir():
    durum = {"mesgul": True}
    akis = SahteAkis()

    def ac():
        if durum["mesgul"]:
            raise MESGUL_HATASI
        return akis
    k = _kulak(lambda: False, ac)
    k.basla()
    assert k.mikrofon_durumu == mikrofon.MESGUL
    assert k.arayuz.uyarilar == [mikrofon.MESAJLAR[mikrofon.MESGUL]]
    durum["mesgul"] = False
    assert _bekle(lambda: k.akis is akis)


def test_durum_degisince_yeni_uyari():
    """Önce izin kapalı, izin açılınca mikrofon meşgul çıkarsa uyarı yeni nedeni söyler."""
    izin = {"kapali": True}

    def ac():
        raise MESGUL_HATASI
    k = _kulak(lambda: izin["kapali"], ac)
    k.basla()
    izin["kapali"] = False
    assert _bekle(lambda: k.mikrofon_durumu == mikrofon.MESGUL)
    assert k.arayuz.uyarilar == [mikrofon.MESAJLAR[mikrofon.IZIN_YOK], mikrofon.MESAJLAR[mikrofon.MESGUL]]
    k.durdur()
    assert _bekle(lambda: not k.yeniden.calisiyor)


def test_mikrofonsuz_yazili_komut_calisir():
    k = _kulak(lambda: True, lambda: SahteAkis())
    k.basla()
    yazilar = iter([None, None, "saat kaç"])
    assert k.konusma_bekle(lambda: next(yazilar)) == ("yazi", "saat kaç")
    k.durdur()


def test_akis_baslatilamazsa_kapatilir(monkeypatch):
    """Açılıp başlatılamayan akış açık kalmaz (sürücü tutamağı sızmasın)."""
    olusan = []

    class Akis(SahteAkis):
        def __init__(self, **k):
            super().__init__()
            olusan.append(self)

        def start(self):
            raise MESGUL_HATASI
    import lotus.kulak as km
    monkeypatch.setattr(km.sd, "InputStream", Akis)
    k = Kulak.__new__(Kulak)
    with pytest.raises(sd.PortAudioError):
        k._akis_ac()
    assert olusan and olusan[0].kapandi


def test_hud_uyari_seridi_ve_log_yalniz_tur(capsys):
    from lotus.arayuz import HudArayuz
    h = HudArayuz.__new__(HudArayuz)
    js = []
    h._js = js.append
    h.mikrofon(mikrofon.MESAJLAR[mikrofon.IZIN_YOK], mikrofon.IZIN_YOK)
    h.mikrofon(None)
    import json
    assert json.loads(js[0][len("lotus.mikrofon("):-1]) == mikrofon.MESAJLAR[mikrofon.IZIN_YOK]
    assert js[1] == "lotus.mikrofon(null)"
    cikti = capsys.readouterr().out
    assert "[mikrofon: izin_yok]" in cikti and "Gizlilik" not in cikti
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    assert '<div id="mikUyari" role="alert" hidden></div>' in html and "mikrofon(m) {" in html
    assert "u.textContent = m ? String(m)" in html  # metin textContent ile (HTML olarak değil)


def test_main_basladiginda_mikrofon_hatasi_baslatmayi_durdurmaz():
    """Eskiden InputStream hatası bütün başlatmayı 'Başlatılamadı' ile durduruyordu: artık basla() yakalar."""
    import inspect
    kaynak = inspect.getsource(Kulak.basla)
    assert "mikrofonu_ac" in kaynak and "YenidenDeneyici" in kaynak
    assert mikrofon.YENIDEN_DENEME == 10.0
