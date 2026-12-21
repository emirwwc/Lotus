"""lotus/hafiza.py ve lotus/uzun_hafiza.py: kalıcı bilgiler, konuşma kaydı, günlük özetler, geçmişte arama.
Bütün dosya yolları geçici klasöre yönlendirilir; Gemini yerine sahte istemci kullanılır (internet yok)."""
import json
import sys
import types
from datetime import date, timedelta

import pytest

from lotus import durum, hafiza as hm, uzun_hafiza as uh
from lotus.hafiza import Hafiza
from lotus.onay import RED_MESAJI, Hata
from lotus.yardimci import kapanis_mi


@pytest.fixture(autouse=True)
def gecici_yollar(monkeypatch, tmp_path):
    monkeypatch.setattr(hm, "DOSYA", tmp_path / "hafiza.json")
    monkeypatch.setattr(uh, "KLASOR", tmp_path / "konusmalar")
    monkeypatch.setattr(uh, "OZETLER", tmp_path / "ozetler.json")
    monkeypatch.setattr(durum, "ek_talimatlar", [])
    return tmp_path


# ---------------------------------------------------------------- Hafiza


def test_ekle_kaydet_yukle():
    h = Hafiza()
    h.ekle("  Kedileri sever  ")
    h.ekle("Doğum günü 5 Mayıs")
    yeni = Hafiza()
    assert [k["bilgi"] for k in yeni.kayitlar] == ["Kedileri sever", "Doğum günü 5 Mayıs"]
    assert yeni.kayitlar[0]["tarih"] == date.today().isoformat()
    assert json.loads(hm.DOSYA.read_text(encoding="utf-8"))[1]["bilgi"] == "Doğum günü 5 Mayıs"


def test_sil_buyuk_kucuk_harf_duyarsiz_ve_sayi_doner():
    h = Hafiza()
    for b in ("Warframe oynar", "warframe kanalını izler", "Kahveyi şekersiz içer"):
        h.ekle(b)
    assert h.sil("WARFRAME") == 2
    assert [k["bilgi"] for k in Hafiza().kayitlar] == ["Kahveyi şekersiz içer"]
    assert h.sil("olmayan") == 0


def test_ozet():
    h = Hafiza()
    assert "henüz" in h.ozet()
    h.ekle("Adı Emir")
    assert h.ozet() == f"- Adı Emir ({date.today().isoformat()})"


def test_bozuk_dosya_bos_hafizayla_baslar(capsys):
    hm.DOSYA.write_text("{bozuk json", encoding="utf-8")
    assert Hafiza().kayitlar == []


@pytest.mark.parametrize("kayit, anahtar", [
    ("İstanbul'da yaşıyor", "istanbul"),        # eski HATA-7
    ("İstanbul'da yaşıyor", "İSTANBUL"),
    ("ISPARTA'lı", "ısparta"),
    ("Iğdır'a gitti", "ığdır"),
    ("izmir'i sever", "İZMİR"),
])
def test_sil_turkce_buyuk_kucuk_harf(kayit, anahtar):
    h = Hafiza()
    h.ekle(kayit)
    assert h.sil(anahtar) == 1 and h.kayitlar == []


def test_sil_aksan_farkini_esit_saymaz():
    """Silme bilerek tr_kucuk ile (aksanı koruyarak) yapılır: 'sik' ile 'şık' içeren kayıt silinmez."""
    h = Hafiza()
    h.ekle("Şık giyinmeyi sever")
    assert h.sil("sik") == 0


# ---------------------------------------------------------------- _tarih_coz


BUGUN = date.today()


@pytest.mark.parametrize("metin, gun_once", [
    ("", 0), ("bugün", 0), ("Bugün", 0), ("bugun", 0), (" today ", 0),
    ("dün", 1), ("Dün", 1), ("DÜN", 1), ("dun", 1), ("yesterday", 1),
    ("önceki gün", 2), ("evvelsi gün", 2), ("onceki gun", 2),
    ("3 gün önce", 3), ("10 gün önce", 10), ("1 gün önce", 1),
])
def test_tarih_coz_goreli(metin, gun_once):
    assert uh._tarih_coz(metin) == BUGUN - timedelta(days=gun_once)


def test_tarih_coz_iso():
    assert uh._tarih_coz("2026-01-05") == date(2026, 1, 5)


@pytest.mark.parametrize("metin", ["geçen salı", "pazartesi", "geçen hafta", "05.01.2026", "üç gün önce", "yarın"])
def test_tarih_coz_desteklenmeyenler_hata_verir(metin):
    """Haftanın günü ('geçen salı') DESTEKLENMİYOR: araç açıklaması modelden 'dün', '3 gün önce' ya da
    'YYYY-AA-GG' istiyor; tarihi model hesaplıyor. Burada beklenen davranış açık bir hata (sessizce yanlış gün değil)."""
    with pytest.raises(ValueError):
        uh._tarih_coz(metin)


# ---------------------------------------------------------------- KayitliGecmis


def test_konusma_gunluk_dosyaya_yazilir_ve_yeniden_yuklenir():
    g = uh.KayitliGecmis()
    for i in range(15):
        g.append(("Sen", f"mesaj {i}"))
    satirlar = (uh.KLASOR / f"{BUGUN.isoformat()}.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(satirlar) == 15 and json.loads(satirlar[0])["kim"] == "Sen"
    yeni = uh.KayitliGecmis()
    assert len(yeni) == 12 and yeni[-1] == ("Sen", "mesaj 14")  # bugünün son 12 satırı bağlam olarak


def _gun_yaz(gun: date, satirlar):
    uh.KLASOR.mkdir(parents=True, exist_ok=True)
    with open(uh.KLASOR / f"{gun.isoformat()}.jsonl", "w", encoding="utf-8") as f:
        for kim, metin in satirlar:
            f.write(json.dumps({"saat": "10:00", "kim": kim, "metin": metin}, ensure_ascii=False) + "\n")
        f.write("bozuk satır\n")  # bozuk satır atlanmalı


# ---------------------------------------------------------------- araçlar


@pytest.fixture
def araclar():
    def yap(onay=None):
        u = uh.UzunHafiza(Hafiza())
        return u, {f.__name__: f for f in u.araclar(onay)}
    return yap


def test_gecmiste_arama_turkce_karakter_ve_ek_duyarsiz(araclar):
    _gun_yaz(BUGUN - timedelta(days=3), [("Sen", "Bana bir Kitap önerir misin?"),
                                         ("Lotus", "Dune'u okumanı öneririm."), ("Sen", "teşekkürler")])
    _, a = araclar()
    sonuc = a["konusma_gecmisinde_ara"]("kitaplar")  # 'kitap' kökü, farklı ek
    assert "Dune" in sonuc and "→ Lotus" in sonuc
    assert "Dune" in a["konusma_gecmisinde_ara"]("ONERI KITAP")  # Türkçe karaktersiz ve büyük harfle
    assert "bulunamadı" in a["konusma_gecmisinde_ara"]("uzay gemisi")
    assert isinstance(a["konusma_gecmisinde_ara"]("a b"), Hata)


@pytest.mark.parametrize("kayit, sorgu", [
    ("Bana bir KİTAP önerir misin?", "kitap"),   # eski HATA-7
    ("Bana bir kitap önerir misin?", "KİTAP"),
    ("IŞIK ayarını sordum", "ışık"),
    ("İZMİR'e gidiyorum", "izmir"),
])
def test_gecmiste_arama_buyuk_i(araclar, kayit, sorgu):
    _gun_yaz(BUGUN - timedelta(days=3), [("Sen", kayit), ("Lotus", "Dune.")])
    _, a = araclar()
    assert "Dune" in a["konusma_gecmisinde_ara"](sorgu)


def test_gecmis_gunu_hatirla(araclar):
    _gun_yaz(BUGUN - timedelta(days=1), [("Sen", "yarın sınavım var"), ("Lotus", "Başarılar!")])
    u, a = araclar()
    u.ozetler[(BUGUN - timedelta(days=1)).isoformat()] = {"ozet": "Sınavdan bahsetti.", "satir": 2}
    cevap = a["gecmis_gunu_hatirla"]("dün")
    assert "2 satır" in cevap and "Özet: Sınavdan bahsetti." in cevap and "Başarılar!" in cevap
    assert "hiç konuşmamışız" in a["gecmis_gunu_hatirla"]("5 gün önce")
    assert isinstance(a["gecmis_gunu_hatirla"]("geçen salı"), Hata)


def test_gecmis_silme_onay_reddedilirse_silinmez(araclar):
    _gun_yaz(BUGUN - timedelta(days=1), [("Sen", "x")])
    onay = types.SimpleNamespace(iste=lambda *a, **k: False)
    _, a = araclar(onay)
    assert a["konusma_gecmisini_sil"]("dün") == RED_MESAJI
    assert list(uh.KLASOR.glob("*.jsonl"))


def test_gecmis_silme_onaylanirsa_dosya_ve_ozet_silinir(araclar):
    dun = BUGUN - timedelta(days=1)
    _gun_yaz(dun, [("Sen", "x")])
    _gun_yaz(BUGUN - timedelta(days=2), [("Sen", "y")])
    onay = types.SimpleNamespace(iste=lambda *a, **k: True)
    u, a = araclar(onay)
    u.ozetler[dun.isoformat()] = {"ozet": "x", "satir": 1}
    assert a["konusma_gecmisini_sil"]("dün") == "Konuşma geçmişi silindi."
    assert [p.stem for p in uh.KLASOR.glob("*.jsonl")] == [(BUGUN - timedelta(days=2)).isoformat()]
    assert dun.isoformat() not in json.loads(uh.OZETLER.read_text(encoding="utf-8"))
    assert a["konusma_gecmisini_sil"]("hepsi") == "Konuşma geçmişi silindi."
    assert not list(uh.KLASOR.glob("*.jsonl"))
    assert isinstance(a["konusma_gecmisini_sil"]("dün"), Hata)  # silinecek kayıt yok


def test_gecmis_silme_kendi_onayini_sorar(araclar):
    _, a = araclar()
    assert getattr(a["konusma_gecmisini_sil"], "kendi_onayi", False)  # onay kapısı ikinci kez sormaz


# ---------------------------------------------------------------- günlük özet (sahte Gemini)


class _SahteGemini:
    """google.genai yerine: istemi kaydeder, hazır JSON cevap döner."""

    def __init__(self, cevap):
        self.cevap, self.istemler = cevap, []
        gemini = self

        class Client:
            def __init__(self, api_key=None):
                self.models = types.SimpleNamespace(generate_content=self._uret)

            def _uret(self, model, contents, config=None):
                gemini.istemler.append(contents)
                return types.SimpleNamespace(text=json.dumps(gemini.cevap, ensure_ascii=False))
        self.modul = types.SimpleNamespace(Client=Client)
        self.tipler = types.SimpleNamespace(GenerateContentConfig=lambda **k: k)


@pytest.fixture
def sahte_gemini(monkeypatch):
    def kur(cevap):
        g = _SahteGemini(cevap)
        import google
        monkeypatch.setattr(google, "genai", g.modul, raising=False)
        monkeypatch.setitem(sys.modules, "google.genai", g.modul)
        monkeypatch.setitem(sys.modules, "google.genai.types", g.tipler)
        g.modul.types = g.tipler
        from lotus import config
        monkeypatch.setattr(config, "GEMINI_API_KEY", "sahte-test-anahtari")  # anahtarsız özet hiç denenmez
        return g
    return kur


def test_ozet_ve_yeni_bilgiler(sahte_gemini, araclar):
    g = sahte_gemini({"ozet": " Kitap konuştuk. ", "yeni_bilgiler": ["Bilim kurgu sever", "  ", "kedileri sever"]})
    gun = BUGUN - timedelta(days=1)
    _gun_yaz(gun, [("Sen", "a"), ("Lotus", "b"), ("Sen", "c"), ("Lotus", "d")])
    u, _ = araclar()
    u.hafiza.ekle("Kedileri sever")
    assert u.ozetle_gerekenler() == [gun.isoformat()]
    assert u.ozetler[gun.isoformat()] == {"ozet": "Kitap konuştuk.", "satir": 4}
    assert [k["bilgi"] for k in u.hafiza.kayitlar] == ["Kedileri sever", "Bilim kurgu sever"]  # tekrar eklenmez
    assert "Şifre, kimlik no, adres, sağlık gibi hassas bilgileri ASLA ekleme" in g.istemler[0]
    assert u.ozetle_gerekenler() == []  # yeni satır yoksa tekrar özetlenmez
    assert "Kitap konuştuk." in u.talimat()


def test_az_satirli_ya_da_suren_sohbet_ozetlenmez(sahte_gemini, araclar):
    sahte_gemini({"ozet": "x", "yeni_bilgiler": []})
    _gun_yaz(BUGUN - timedelta(days=1), [("Sen", "a"), ("Lotus", "b")])         # 4 satırdan az
    _gun_yaz(BUGUN, [("Sen", "a"), ("Lotus", "b"), ("Sen", "c"), ("Lotus", "d")])  # bugün, az önce yazıldı
    u, _ = araclar()
    assert u.ozetle_gerekenler() == []


def test_otomatik_eklemede_sinirlar(sahte_gemini, araclar, monkeypatch):
    g = sahte_gemini({"ozet": "x", "yeni_bilgiler": [f"bilgi {i}" for i in range(10)]})
    _gun_yaz(BUGUN - timedelta(days=1), [("Sen", str(i)) for i in range(4)])
    u, _ = araclar()
    u.ozetle_gerekenler()
    assert len(u.hafiza.kayitlar) == 5  # tek seferde en fazla 5
    g.cevap = {"ozet": "y", "yeni_bilgiler": [f"başka bilgi {i}" for i in range(10)]}
    monkeypatch.setattr(uh, "AZAMI_HAFIZA", 6)
    _gun_yaz(BUGUN - timedelta(days=2), [("Sen", str(i)) for i in range(4)])
    u.ozetle_gerekenler()
    assert len(u.hafiza.kayitlar) == 6  # toplam sınır


# ---------------------------------------------------------------- hassas bilgi süzgeci (eski BULGU-8)

HASSAS_BILGILER = [
    # şifre / parola / PIN (yakınında rakam olsun olmasın: bilerek geniş)
    "Banka şifresi 4821", "Kartının şifresi 1234", "ŞİFRESİ 0000", "Wi-Fi şifresi kediler2020", "SIFRESI 9988",
    "sifre: 5566", "Wifi şifresi kediseverim", "Parolası Ankara1923", "PAROLA 1111", "e-posta parolası gizli",
    "PIN kodu 4455", "pin'i 9090", "PİN kodu 1212", "pin kodu dört dört beş beş", "Telefon pini 2580",
    "password is hunter2", "Passcode 7777",
    # TC kimlik no (11 hane, ayraçlı ya da ayraçsız)
    "TC kimlik no 12345678901", "Kimlik numarası 123 456 789 01", "12345678901 numaralı", "TC: 123-456-789-01",
    "tckn 10000000146",
    # IBAN
    "IBAN'ı TR33 0006 1005 1978 6457 8413 26", "TR330006100519786457841326 hesabına", "tr33 0006 1005",
    "Maaş hesabı TR12 3456", "iban numarasını söyledi",
    # kart numaraları (13-19 hane)
    "Kart numarası 4111 1111 1111 1111", "4111-1111-1111-1111 kartını kullanıyor", "kart 4111111111111111",
    "Amex 3782 822463 10005", "Kart: 4222222222222", "6011 0009 9013 9424 123", "CVV 123",
]
MASUM_BILGILER = [
    "Kedileri sever", "Doğum günü 5 Mayıs", "2015 yılında İzmir'e taşındı", "Saat 7'de uyanır",
    "Bilim kurgu sever", "İki kızı var, 8 ve 12 yaşında", "Ayda 2000 adım hedefi var",
]


@pytest.mark.parametrize("bilgi", HASSAS_BILGILER)
def test_hassas_bilgi_hafizaya_kaydet_araciyla_yazilmaz(bilgi):
    from lotus.araclar import araclari_olustur
    h = Hafiza()
    kaydet = {f.__name__: f for f in araclari_olustur(h, None)}["hafizaya_kaydet"]
    cevap = kaydet(bilgi)
    assert isinstance(cevap, Hata) and "güvenlik nedeniyle hafızaya alınmadı" in cevap
    assert "Kullanıcıya bunu" in cevap  # Lotus kullanıcıya söylesin
    assert h.kayitlar == [] and not hm.DOSYA.exists()
    assert bilgi not in cevap  # hata mesajı bilgiyi geri söylemez


def test_hafiza_ekle_reddederse_arac_hassas_mesaji_doner(monkeypatch):
    """Karar Hafiza.ekle'de: ekle False döndürdüğünde araç (kendi ayrı kontrolü olmadan) modele bunu bildirir."""
    from lotus.araclar import araclari_olustur
    h = Hafiza()
    monkeypatch.setattr(h, "ekle", lambda bilgi, kaynak="kullanici": False)
    kaydet = {f.__name__: f for f in araclari_olustur(h, None)}["hafizaya_kaydet"]
    cevap = kaydet("tamamen masum görünen bilgi")
    assert isinstance(cevap, Hata) and "güvenlik nedeniyle hafızaya alınmadı" in cevap


def test_bos_bilgi_kaydedilmez():
    from lotus.araclar import araclari_olustur
    h = Hafiza()
    kaydet = {f.__name__: f for f in araclari_olustur(h, None)}["hafizaya_kaydet"]
    cevap = kaydet("   ")
    assert isinstance(cevap, Hata) and "hassas" not in cevap and h.kayitlar == []


@pytest.mark.parametrize("bilgi", HASSAS_BILGILER)
def test_hassas_bilgi_dogrudan_ekle_ile_de_yazilmaz(bilgi):
    h = Hafiza()
    assert h.ekle(bilgi) is False and h.kayitlar == []


@pytest.mark.parametrize("bilgi", MASUM_BILGILER)
def test_masum_bilgiler_kaydedilir(bilgi):
    from lotus.araclar import araclari_olustur
    h = Hafiza()
    kaydet = {f.__name__: f for f in araclari_olustur(h, None)}["hafizaya_kaydet"]
    assert kaydet(bilgi) == "Kaydedildi." and h.kayitlar[0]["bilgi"] == bilgi


def test_model_hassas_bilgi_dondururse_hafizaya_eklenmez(sahte_gemini, araclar, capsys):
    sahte_gemini({"ozet": "x", "yeni_bilgiler": ["Banka şifresi 4821", "TC kimlik no 12345678901",
                                                 "Kart numarası 4111 1111 1111 1111", "Kedileri sever"]})
    _gun_yaz(BUGUN - timedelta(days=1), [("Sen", str(i)) for i in range(4)])
    u, _ = araclar()
    u.ozetle_gerekenler()
    assert [k["bilgi"] for k in u.hafiza.kayitlar] == ["Kedileri sever"]
    cikti = capsys.readouterr().out
    assert "4821" not in cikti and "12345678901" not in cikti and "4111" not in cikti  # konsola da yazılmaz


def test_gunluk_ozetten_hassas_cumleler_cikarilir(sahte_gemini, araclar):
    sahte_gemini({"ozet": "Kullanıcı film önerisi istedi. Banka şifresinin 4821 olduğunu söyledi. "
                          "IBAN'ı TR33 0006 1005 1978 6457 8413 26. Yarın için alarm kurdu.", "yeni_bilgiler": []})
    gun = BUGUN - timedelta(days=1)
    _gun_yaz(gun, [("Sen", str(i)) for i in range(4)])
    u, _ = araclar()
    u.ozetle_gerekenler()
    ozet = u.ozetler[gun.isoformat()]["ozet"]
    assert ozet == "Kullanıcı film önerisi istedi. Yarın için alarm kurdu."
    kayitli = uh.OZETLER.read_text(encoding="utf-8")
    assert "4821" not in kayitli and "TR33" not in kayitli and "4821" not in u.talimat()


def test_ozetin_tamami_hassassa_yer_tutucu_yazilir(sahte_gemini, araclar):
    sahte_gemini({"ozet": "Kullanıcı PIN kodunu 1234 olarak değiştirdi.", "yeni_bilgiler": []})
    gun = BUGUN - timedelta(days=1)
    _gun_yaz(gun, [("Sen", str(i)) for i in range(4)])
    u, _ = araclar()
    u.ozetle_gerekenler()
    assert u.ozetler[gun.isoformat()]["ozet"] == "(Özet gizlilik nedeniyle kaydedilmedi.)"


# ---------------------------------------------------------------- yardimci.kapanis_mi


@pytest.mark.parametrize("metin", ["Lotus kendini kapat", "kapan Lotus", "Kapan lotus.", "sistemi kapat",
                                   "Sistemi kapat lütfen", "çıkış yap", "Çıkış yap"])
def test_kapanis_komutlari(metin):
    assert kapanis_mi(metin)


@pytest.mark.parametrize("metin", ["pencereyi kapat", "Spotify'ı kapat", "bilgisayarı kapat", "kapı kapandı",
                                   "Lotus nasılsın", "çıkış saatim kaç", ""])
def test_kapanis_olmayan_komutlar(metin):
    assert not kapanis_mi(metin)


@pytest.mark.parametrize("metin", ["ÇIKIŞ YAP", "KENDİNİ KAPAT", "SİSTEMİ KAPAT", "KAPAN LOTUS", "Kendİnİ kapat"])
def test_kapanis_buyuk_harf(metin):  # eski HATA-9
    assert kapanis_mi(metin)


# ---------------------------------------------------------------- yardimci.tr_kucuk / tr_sade


@pytest.mark.parametrize("girdi, kucuk, sade", [
    ("İSTANBUL", "istanbul", "istanbul"), ("ISPARTA", "ısparta", "isparta"), ("ŞİFRE", "şifre", "sifre"),
    ("ŞIFRE", "şıfre", "sifre"), ("ÇĞÖÜ", "çğöü", "cgou"), ("İZMİR", "izmir", "izmir"),
    ("Âlâ", "âlâ", "ala"),
])
def test_turkce_harf_yardimcilari(girdi, kucuk, sade):
    from lotus.yardimci import tr_kucuk, tr_sade
    assert tr_kucuk(girdi) == kucuk and tr_sade(girdi) == sade
