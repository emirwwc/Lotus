"""lotus/yetenekler/zamanlayici.py: tekrar kuralları (_uygun, sonraki), alarm kurma ve kaçırılan hatırlatmalar.
'Şu an' sabit bir tarihe dondurulur; kayıt dosyası geçici klasöre yönlendirilir."""
import json
import threading
from datetime import datetime, timedelta

import pytest

from lotus.onay import Hata
from lotus.yetenekler import zamanlayici as zm
from lotus.yetenekler.zamanlayici import _uygun, sonraki

# 2026-03-09 Pazartesi ... 2026-03-15 Pazar
PZT, SAL, CUMA, CMT, PAZ = (datetime(2026, 3, d, 7, 30) for d in (9, 10, 13, 14, 15))


@pytest.mark.parametrize("gun, tekrar, beklenen", [
    (PZT, "hafta_ici", True), (CUMA, "hafta_ici", True), (CMT, "hafta_ici", False), (PAZ, "hafta_ici", False),
    (PZT, "hafta_sonu", False), (CMT, "hafta_sonu", True), (PAZ, "hafta_sonu", True),
    (CMT, "her_gun", True), (PAZ, "her_hafta", True), (SAL, "yok", True),
])
def test_uygun(gun, tekrar, beklenen):
    assert _uygun(gun, tekrar) is beklenen


@pytest.mark.parametrize("zaman, tekrar, beklenen", [
    (CUMA, "hafta_ici", datetime(2026, 3, 16, 7, 30)),     # Cuma -> Pazartesi
    (PZT, "hafta_ici", datetime(2026, 3, 10, 7, 30)),      # Pazartesi -> Salı
    (CMT, "hafta_ici", datetime(2026, 3, 16, 7, 30)),
    (CUMA, "hafta_sonu", datetime(2026, 3, 14, 7, 30)),    # Cuma -> Cumartesi
    (PAZ, "hafta_sonu", datetime(2026, 3, 21, 7, 30)),     # Pazar -> sonraki Cumartesi
    (SAL, "her_gun", datetime(2026, 3, 11, 7, 30)),
    (SAL, "her_hafta", datetime(2026, 3, 17, 7, 30)),
    (datetime(2026, 1, 31, 22, 0), "her_gun", datetime(2026, 2, 1, 22, 0)),     # ay sonu
    (datetime(2026, 4, 30, 6, 0), "her_gun", datetime(2026, 5, 1, 6, 0)),       # 30 çeken ay
    (datetime(2028, 2, 28, 9, 0), "her_gun", datetime(2028, 2, 29, 9, 0)),      # artık yıl
    (datetime(2026, 2, 28, 9, 0), "her_gun", datetime(2026, 3, 1, 9, 0)),       # artık olmayan yıl
    (datetime(2026, 12, 31, 23, 59), "her_gun", datetime(2027, 1, 1, 23, 59)),  # yıl dönümü
    (datetime(2026, 12, 31, 8, 0), "hafta_ici", datetime(2027, 1, 1, 8, 0)),    # Perşembe -> Cuma (yeni yıl)
    (datetime(2027, 1, 1, 8, 0), "hafta_ici", datetime(2027, 1, 4, 8, 0)),      # Cuma -> Pazartesi
    (datetime(2026, 12, 29, 8, 0), "her_hafta", datetime(2027, 1, 5, 8, 0)),
])
def test_sonraki(zaman, tekrar, beklenen):
    assert sonraki(zaman, tekrar) == beklenen


def test_sonraki_saati_korur():
    z = datetime(2026, 3, 13, 6, 45, 0)
    assert sonraki(z, "hafta_ici").time() == z.time()


# ---------------------------------------------------------------- alarm_kur / hatırlatıcı (sabit 'şu an')


@pytest.fixture
def saat(monkeypatch, tmp_path):
    """zamanlayici modülündeki datetime.now()'ı dondurur; kayıt dosyasını geçici klasöre alır."""
    monkeypatch.setattr(zm, "DOSYA", tmp_path / "hatirlaticilar.json")
    durum = {"simdi": datetime(2026, 3, 10, 9, 0)}  # Salı 09:00

    class SabitDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return durum["simdi"]
    monkeypatch.setattr(zm, "datetime", SabitDatetime)
    return durum


def _alarm(saat_metni, tekrar="yok", tarih=""):
    z = zm.Zamanlayici(lambda m: None)
    araclar = {f.__name__: f for f in z.araclar()}
    cevap = araclar["alarm_kur"](saat_metni, "uyan", tekrar, tarih)
    return cevap, (datetime.fromisoformat(z.kayitlar[0]["zaman"]) if z.kayitlar else None)


def test_alarm_bugun_ileri_saat(saat):
    _, z = _alarm("18:15")
    assert z == datetime(2026, 3, 10, 18, 15)


def test_alarm_gecmis_saat_yarina_kurulur(saat):
    _, z = _alarm("07:30")
    assert z == datetime(2026, 3, 11, 7, 30)


def test_alarm_tam_su_an_yarina_kurulur(saat):
    _, z = _alarm("09:00")
    assert z == datetime(2026, 3, 11, 9, 0)


def test_alarm_hafta_ici_cuma_aksami_pazartesiye(saat):
    saat["simdi"] = datetime(2026, 3, 13, 20, 0)  # Cuma 20:00
    _, z = _alarm("07:30", "hafta_ici")
    assert z == datetime(2026, 3, 16, 7, 30)


def test_alarm_hafta_sonu(saat):
    _, z = _alarm("10:00", "hafta_sonu")
    assert z == datetime(2026, 3, 14, 10, 0)


def test_alarm_ay_sonu(saat):
    saat["simdi"] = datetime(2026, 1, 31, 23, 0)
    _, z = _alarm("22:00", "her_gun")
    assert z == datetime(2026, 2, 1, 22, 0)


def test_alarm_yil_donumu(saat):
    saat["simdi"] = datetime(2026, 12, 31, 23, 30)
    _, z = _alarm("08:00")
    assert z == datetime(2027, 1, 1, 8, 0)


def test_alarm_belirli_tarih(saat):
    _, z = _alarm("14:00", tarih="2026-04-23")
    assert z == datetime(2026, 4, 23, 14, 0)


def test_alarm_bilinmeyen_tekrar_yok_sayilir(saat):
    cevap, _ = _alarm("18:00", "her_ay")
    assert "tekrar" not in cevap


@pytest.mark.parametrize("saat_metni, tarih", [("7.30", ""), ("25:00", ""), ("sabah", ""), ("07:30", "23.04.2026")])
def test_alarm_gecersiz_girdi(saat, saat_metni, tarih):
    cevap, z = _alarm(saat_metni, tarih=tarih)
    assert isinstance(cevap, Hata) and z is None


def test_hatirlatici_kur_ve_dosyaya_yaz(saat):
    z = zm.Zamanlayici(lambda m: None)
    kur = {f.__name__: f for f in z.araclar()}["hatirlatici_kur"]
    assert "09:10" in kur(10, "çayı kapat")
    assert json.loads(zm.DOSYA.read_text(encoding="utf-8"))[0]["zaman"] == "2026-03-10T09:10:00"
    assert isinstance(kur(0, "x"), Hata) and isinstance(kur(-5, "x"), Hata)


def test_kayitlar_yeniden_acilinca_yuklenir_ve_silinir(saat):
    z = zm.Zamanlayici(lambda m: None)
    a = {f.__name__: f for f in z.araclar()}
    a["alarm_kur"]("18:00", "akşam", "yok", "")
    a["alarm_kur"]("12:00", "öğle", "yok", "")
    yeni = zm.Zamanlayici(lambda m: None)
    b = {f.__name__: f for f in yeni.araclar()}
    assert "öğle" in b["hatirlaticilari_listele"]().splitlines()[0]  # zamana göre sıralı
    assert isinstance(b["hatirlatici_sil"](5), Hata)
    assert "öğle" in b["hatirlatici_sil"](1)
    assert len(zm.Zamanlayici(lambda m: None).kayitlar) == 1


def test_bozuk_dosya_bos_baslar(saat):
    zm.DOSYA.write_text("{bozuk", encoding="utf-8")
    assert zm.Zamanlayici(lambda m: None).kayitlar == []


# ---------------------------------------------------------------- zamanı gelenler (_kontrol)


def _kontrol(saat, kayitlar, bekleniyor=True):
    gelen, bitti = [], threading.Event()

    def hatirlat(m):
        gelen.append(m)
        bitti.set()
    z = zm.Zamanlayici(hatirlat)
    z.kayitlar = kayitlar
    z._kontrol()
    bitti.wait(1 if bekleniyor else 0.15)  # söylenmemesi gereken durumda tam 1 sn beklemeye gerek yok
    return z, gelen


def test_zamani_gelen_tek_seferlik_soylenir_ve_silinir(saat):
    z, gelen = _kontrol(saat, [{"zaman": "2026-03-10T09:00:00", "mesaj": "ilaç", "tekrar": "yok"}])
    assert gelen == ["ilaç"] and z.kayitlar == []


def test_kacirilan_hatirlatma_saatiyle_soylenir(saat):
    z, gelen = _kontrol(saat, [{"zaman": "2026-03-10T08:30:00", "mesaj": "ilaç", "tekrar": "yok"}])
    assert gelen == ["(Saat 08:30 için kaçırılan hatırlatma) ilaç"]


def test_cok_eski_kacirilan_soylenmez_ama_tekrari_ileri_alinir(saat):
    z, gelen = _kontrol(saat, [{"zaman": "2026-03-06T07:30:00", "mesaj": "uyan", "tekrar": "hafta_ici"}],
                        bekleniyor=False)
    assert gelen == []
    assert z.kayitlar[0]["zaman"] == "2026-03-11T07:30:00"  # bir sonraki hafta içi, şu andan sonra


def test_zamani_gelmemis_dokunulmaz(saat):
    kayit = {"zaman": "2026-03-10T09:05:00", "mesaj": "x", "tekrar": "yok"}
    z, gelen = _kontrol(saat, [dict(kayit)], bekleniyor=False)
    assert gelen == [] and z.kayitlar == [kayit]


# ---------------------------------------------------------------- hassas bilgi (1.3.0)


@pytest.mark.parametrize("mesaj", ["banka şifrem 4821", "TC kimlik no 10000000146",
                                   "IBAN TR33 0006 1005 1978 6457 8413 26", "kart 4111 1111 1111 1111"])
def test_hassas_bilgili_hatirlatma_ve_alarm_kurulmaz(tmp_path, monkeypatch, mesaj):
    from lotus.onay import Hata
    from lotus.yardimci import HASSAS_KAYIT_RED
    monkeypatch.setattr(zm, "DOSYA", tmp_path / "z.json")
    z = zm.Zamanlayici(lambda m: None)
    a = {f.__name__: f for f in z.araclar()}
    sonuc = a["hatirlatici_kur"](10, mesaj)
    assert isinstance(sonuc, Hata) and sonuc == HASSAS_KAYIT_RED.format(ne="hatırlatma")
    assert isinstance(a["alarm_kur"]("07:30", mesaj, "yok", ""), Hata)
    assert z.kayitlar == [] and not (tmp_path / "z.json").exists()


@pytest.mark.parametrize("mesaj", ["annemi ara 0532 111 22 33", "wifi şifresini değiştir", "yarın PIN kodunu yenile",
                                   "kargo takip 12345678901", "fatura no 2026000012345 öde"])
def test_sirsiz_hatirlatma_ve_alarm_kurulur(tmp_path, monkeypatch, mesaj):
    monkeypatch.setattr(zm, "DOSYA", tmp_path / "z.json")
    monkeypatch.setattr(zm.kartlar, "goster", lambda *a, **k: None)
    z = zm.Zamanlayici(lambda m: None)
    a = {f.__name__: f for f in z.araclar()}
    assert not isinstance(a["hatirlatici_kur"](10, mesaj), Hata)
    assert not isinstance(a["alarm_kur"]("07:30", mesaj, "yok", ""), Hata)
    assert [k["mesaj"] for k in z.kayitlar] == [mesaj, mesaj]
