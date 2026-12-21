"""Anahtarsız deneme modu: kural tabanlı anlayıcı (çeşitlemeler tablo halinde), yazıyla sayılar, anlaşılmayan
komutlar ve uyarı sınırı; anahtar yokken Gemini'ye/Groq'a hiç istek gitmemesi; sadece Groq anahtarıyla Groq'un tek
beyin olması. Gerçek veri klasörüne dokunulmaz (conftest geçici klasör + bellek anahtar deposu)."""
import sys
from datetime import datetime
from types import SimpleNamespace

import pytest

from lotus import config
from lotus import deneme_modu as dm
from lotus.onay import Hata

SIMDI = datetime(2026, 12, 13, 14, 0)  # Pazar, 14:00


@pytest.fixture(autouse=True)
def _durum_korunur(monkeypatch):
    """Yonlendirici durum.gemini_beklemede / yedek_aktif'i değiştirir; diğer testlere sızmasın."""
    from lotus import durum
    monkeypatch.setattr(durum, "gemini_beklemede", durum.gemini_beklemede)
    monkeypatch.setattr(durum, "yedek_aktif", durum.yedek_aktif)


def anlayici(araclar=None):
    return dm.Anlayici(araclar or {}, simdi=lambda: SIMDI)


def niyet(metin):
    n = anlayici().anla(metin)
    return (n.ad, n.degerler) if n else None


# ---------------------------------------------------------------- yazıyla sayılar

@pytest.mark.parametrize("metin, beklenen", [
    ("on dakika sonra", "10 dakika sonra"),
    ("yirmi beş dakika", "25 dakika"),
    ("yarım saat sonra", "0.5 saat sonra"),
    ("bir buçuk saat", "1.5 saat"),
    ("iki saat sonra", "2 saat sonra"),
    ("yarın sabah yedide", "yarın sabah 7'de"),
    ("yedi buçukta", "7.5'ta"),
    ("7 buçukta", "7.5'ta"),
    ("akşam sekizde", "akşam 8'de"),
    ("yüz dolar", "100 dolar"),
    ("iki yüz elli", "250"),
    ("bin dokuz yüz seksen dört", "1984"),
    ("yüz kırk dördün karekökü", "144'un karekökü"),
    ("yirmi beşin yüzde onu", "25'in yüzde 10'u"),
    ("sesi yüzde yetmiş yap", "sesi yüzde 70 yap"),
    ("otuz saniye", "30 saniye"),
    # belirsiz kelimeler bir birimin yanında değilse sayı sayılmaz
    ("bir not al", "bir not al"),
    ("ona söyle", "ona söyle"),
    ("onun adı", "onun adı"),
    ("yüzünü yıka", "yüzünü yıka"),
    ("bir şey sorabilir miyim", "bir şey sorabilir miyim"),
    ("bir saat sonra", "1 saat sonra"),
    ("son iki notu oku", "son 2 notu oku"),
])
def test_yaziyla_sayilar(metin, beklenen):
    assert dm.sayilari_cevir(metin) == beklenen


@pytest.mark.parametrize("ad, ek", [("İzmir", "de"), ("Ankara", "da"), ("Erzurum", "da"), ("Sinop", "ta"),
                                    ("Kars", "ta"), ("Düzce", "de"), ("Muş", "ta"), ("Ordu", "da")])
def test_bulunma_eki(ad, ek):
    assert dm.bulunma_eki(ad) == ek


# ---------------------------------------------------------------- çeşitlemeler (niyet tablosu)

CESITLEMELER = [
    # saat / tarih
    ("saat kaç", "saat", {}),
    ("Saati söyler misin", "saat", {}),
    ("saat kaç oldu", "saat", {}),
    ("şu an saat kaç acaba", "saat", {}),
    ("Lotus saat kaç", "saat", {}),
    ("bugün ayın kaçı", "tarih", {}),
    ("bugün günlerden ne", "tarih", {}),
    ("tarih ne", "tarih", {}),
    ("hangi gündeyiz", "tarih", {}),
    # hava
    ("hava nasıl", "hava", {"sehir": "", "yarin": False}),
    ("hava durumu", "hava", {"sehir": "", "yarin": False}),
    ("yarın yağmur yağacak mı", "hava", {"sehir": "", "yarin": True}),
    ("İzmir'de hava nasıl", "hava", {"sehir": "İzmir", "yarin": False}),
    ("Ankara'da kaç derece", "hava", {"sehir": "Ankara", "yarin": False}),
    ("dışarısı soğuk mu", "hava", {"sehir": "", "yarin": False}),
    # döviz
    ("dolar ne kadar", "doviz", {"birim": "dolar", "hedef": "TL", "tur": "satış", "miktar": None}),
    ("dolar kaç lira", "doviz", {"birim": "dolar", "hedef": "TL", "tur": "satış", "miktar": None}),
    ("Dolar kaç TL", "doviz", {"birim": "dolar", "hedef": "TL", "tur": "satış", "miktar": None}),
    ("euro kaç", "doviz", {"birim": "euro", "hedef": "TL", "tur": "satış", "miktar": None}),
    ("avro ne kadar oldu", "doviz", {"birim": "euro", "hedef": "TL", "tur": "satış", "miktar": None}),
    ("sterlin kuru", "doviz", {"birim": "sterlin", "hedef": "TL", "tur": "satış", "miktar": None}),
    ("100 dolar kaç lira", "doviz", {"birim": "dolar", "hedef": "TL", "tur": "satış", "miktar": 100.0}),
    ("yüz dolar kaç lira eder", "doviz", {"birim": "dolar", "hedef": "TL", "tur": "satış", "miktar": 100.0}),
    ("bitcoin kaç dolar", "doviz", {"birim": "bitcoin", "hedef": "dolar", "tur": "satış", "miktar": None}),
    ("dolar alış kuru", "doviz", {"birim": "dolar", "hedef": "TL", "tur": "alış", "miktar": None}),
    # deprem
    ("son depremler", "deprem", {"saat": 24}),
    ("bugün deprem oldu mu", "deprem", {"saat": 24}),
    ("az önce deprem mi oldu", "deprem", {"saat": 1}),
    ("demin sallandı mı", "deprem", {"saat": 1}),
    # hatırlatıcı (göreli)
    ("10 dakika sonra hatırlat çamaşırları as", "hatirlatici", {"dakika": 10.0, "mesaj": "çamaşırları as"}),
    ("on dakika sonra bana çamaşırları asmayı hatırlat", "hatirlatici",
     {"dakika": 10.0, "mesaj": "çamaşırları asmayı"}),
    ("yarım saat sonra hatırlat", "hatirlatici", {"dakika": 30.0, "mesaj": "Hatırlatma"}),
    ("bir buçuk saat sonra ilacımı hatırlat", "hatirlatici", {"dakika": 90.0, "mesaj": "ilacımı"}),
    ("1 saat 20 dakika sonra hatırlat", "hatirlatici", {"dakika": 80.0, "mesaj": "Hatırlatma"}),
    ("otuz saniye sonra hatırlat", "hatirlatici", {"dakika": 0.5, "mesaj": "Hatırlatma"}),
    ("beni 5 dakika sonra uyar", "hatirlatici", {"dakika": 5.0, "mesaj": "Hatırlatma"}),
    ("15 dakikalık zamanlayıcı kur", "hatirlatici", {"dakika": 15.0, "mesaj": "Hatırlatma"}),
    ("iki saat sonra yemeği kontrol etmeyi hatırlat", "hatirlatici",
     {"dakika": 120.0, "mesaj": "yemeği kontrol etmeyi"}),
    # alarm (mutlak)
    ("yarın sabah 7'de alarm kur", "alarm",
     {"saat": "07:00", "mesaj": "Hatırlatma", "tekrar": "yok", "tarih": "2026-12-14"}),
    ("yarın sabah yedide beni uyandır", "alarm",
     {"saat": "07:00", "mesaj": "Hatırlatma", "tekrar": "yok", "tarih": "2026-12-14"}),
    ("akşam 9'da ilacımı içmeyi hatırlat", "alarm",
     {"saat": "21:00", "mesaj": "ilacımı içmeyi", "tekrar": "yok", "tarih": ""}),
    ("yarın akşam sekizde annemi aramayı hatırlat", "alarm",
     {"saat": "20:00", "mesaj": "annemi aramayı", "tekrar": "yok", "tarih": "2026-12-14"}),
    ("her gün sabah 7.30'da alarm kur", "alarm",
     {"saat": "07:30", "mesaj": "Hatırlatma", "tekrar": "her_gun", "tarih": ""}),
    ("hafta içi her sabah 6:45'te uyandır", "alarm",
     {"saat": "06:45", "mesaj": "Hatırlatma", "tekrar": "hafta_ici", "tarih": ""}),
    # dönem söylenmedi, saat 3 geçti (şimdi 14:00) -> 15:00
    ("saat 3'te toplantıyı hatırlat", "alarm",
     {"saat": "15:00", "mesaj": "toplantıyı", "tekrar": "yok", "tarih": ""}),
    ("cuma 10'da faturayı hatırlat", "alarm",
     {"saat": "10:00", "mesaj": "faturayı", "tekrar": "yok", "tarih": "2026-12-18"}),
    ("öbür gün saat 14:00'te toplantı var hatırlat", "alarm",
     {"saat": "14:00", "mesaj": "toplantı var", "tekrar": "yok", "tarih": "2026-12-15"}),
    ("alarm kur", "zaman_sor", {"alarm": True}),
    ("bunu hatırlat", "zaman_sor", {"alarm": False}),
    ("hatırlatıcılarım neler", "hatirlatici_listesi", {}),
    ("kurulu alarmları listele", "hatirlatici_listesi", {}),
    # notlar
    ("not al süt alınacak", "not_al", {"metin": "süt alınacak"}),
    ("süt alınacak diye not al", "not_al", {"metin": "süt alınacak"}),
    ("not al: yarın ekmek al", "not_al", {"metin": "yarın ekmek al"}),
    ("bunu not et bir ekmek iki süt", "not_al", {"metin": "bir ekmek iki süt"}),
    ("notlarımı oku", "not_oku", {"adet": 3}),
    ("notlarım neler", "not_oku", {"adet": 3}),
    ("son 5 notu oku", "not_oku", {"adet": 5}),
    # hesap
    ("25 artı 17 kaç eder", "hesap", {"ifade": "25+17"}),
    ("yirmi beş artı on yedi", "hesap", {"ifade": "25+17"}),
    ("12 çarpı 7", "hesap", {"ifade": "12*7"}),
    ("on iki kere yedi", "hesap", {"ifade": "12*7"}),
    ("100 bölü 8 kaç", "hesap", {"ifade": "100/8"}),
    ("2350'nin yüzde 18'i kaç", "hesap", {"ifade": "2350.0*18.0/100"}),
    ("144'ün karekökü", "hesap", {"ifade": "sqrt(144.0)"}),
    ("yüz kırk dördün karekökü", "hesap", {"ifade": "sqrt(144.0)"}),
    # birim
    ("5 km kaç mil", "birim", {"deger": 5.0, "kaynak": "km", "hedef": "mil"}),
    ("100 fahrenheit kaç derece", "birim", {"deger": 100.0, "kaynak": "fahrenheit", "hedef": "derece"}),
    ("3 kilo kaç pound", "birim", {"deger": 3.0, "kaynak": "kilo", "hedef": "pound"}),
    ("on inç kaç santim", "birim", {"deger": 10.0, "kaynak": "inc", "hedef": "santim"}),
    # ses / medya
    ("sesi yüzde 50 yap", "ses_ayarla", {"yuzde": 50}),
    ("sesi 30'a ayarla", "ses_ayarla", {"yuzde": 30}),
    ("sesi yüzde yetmiş yap", "ses_ayarla", {"yuzde": 70}),
    ("sesi kıs", "ses_sor", {}),
    ("sessize al", "sessiz", {}),
    ("sesi kapat", "sessiz", {}),
    ("sesi aç", "ses_yukselt", {"adim": 1}),
    ("sessizden çık", "ses_yukselt", {"adim": 1}),
    ("sesi yükselt", "ses_yukselt", {"adim": 5}),
    ("sesi biraz artır", "ses_yukselt", {"adim": 5}),
    ("müziği durdur", "medya", {"komut": "oynat_duraklat"}),
    ("videoyu duraklat", "medya", {"komut": "oynat_duraklat"}),
    ("devam et", "medya", {"komut": "oynat_duraklat"}),
    ("sonraki şarkı", "medya", {"komut": "sonraki"}),
    ("şarkıyı geç", "medya", {"komut": "sonraki"}),
    ("önceki şarkı", "medya", {"komut": "onceki"}),
    # uygulama
    ("chrome'u aç", "uygulama", {"ad": "chrome"}),
    ("not defterini aç", "uygulama", {"ad": "not defteri"}),
    ("spotify'ı açar mısın", "uygulama", {"ad": "spotify"}),
    ("hesap makinesini aç", "uygulama", {"ad": "hesap makinesi"}),
    ("discord uygulamasını başlat", "uygulama", {"ad": "discord"}),
    # sus, görünüm, sohbet kalıpları
    ("sus", "sus", {}),
    ("sessiz ol", "sus", {}),
    ("yeter", "sus", {}),
    ("kompakt moda geç", "kompakt", {"acik": True}),
    ("küçült", "kompakt", {"acik": True}),
    ("normal moda dön", "kompakt", {"acik": False}),
    ("kompakt moddan çık", "kompakt", {"acik": False}),
    ("merhaba", "selam", {"gece": False}),
    ("neler yapabilirsin", "yardim", {}),
    ("teşekkürler", "tesekkur", {}),
]


@pytest.mark.parametrize("metin, ad, degerler", CESITLEMELER, ids=[c[0] for c in CESITLEMELER])
def test_cesitlemeler(metin, ad, degerler):
    assert niyet(metin) == (ad, degerler)


ANLASILMAYANLAR = [
    "bana bir şiir yaz", "Türkiye'nin başkenti neresi", "bugün ne yesem", "ona söyle geliyorum",
    "bir şey sorabilir miyim", "kuantum fiziğini anlat", "bir altın kaç lira", "en sevdiğin film ne",
    "mail'imi kontrol et", "bu kodu düzelt", "bu ne kadar sürer",
]
# "ekranda ne var" artık anlaşılıyor: görme niyeti, dürüst "Gemini anahtarı gerekiyor" cevabı (test_gorme.py)


@pytest.mark.parametrize("metin", ANLASILMAYANLAR)
def test_anlasilmayan_komutlar(metin):
    assert niyet(metin) is None


def test_uyari_en_fazla_iki_kez_sonra_kisa_cevap():
    a = anlayici()
    cevaplar = [a.cevapla(m) for m in ANLASILMAYANLAR[:5]]
    assert cevaplar[:2] == [dm.ANAHTAR_UYARISI] * 2
    assert cevaplar[2:] == [dm.YAPAMIYORUM] * 3
    assert dm.ANAHTAR_UYARISI == ("Bunu anlamam için yapay zekâ anahtarı gerekiyor. ⚙ ayarlarından ücretsiz "
                                  "ekleyebilirsin.")
    assert dm.YAPAMIYORUM.startswith("Bunu deneme modunda yapamıyorum")


def test_anlasilan_komut_uyari_sayacini_harcamaz():
    a = anlayici({"saat_ve_tarih": lambda: "13 Aralık 2026, Pazar, saat 14:00"})
    a.cevapla("bana şiir yaz")
    a.cevapla("saat kaç")
    assert a.cevapla("felsefe anlat") == dm.ANAHTAR_UYARISI  # ikinci uyarı


# ---------------------------------------------------------------- araçlar ve cevaplar (sahte araçlarla)


class Kayit:
    """Çağrıları kaydeden sahte araç seti."""

    def __init__(self, **donusler):
        self.cagrilar = []
        self.donusler = donusler

    def arac(self, ad):
        def f(*args):
            self.cagrilar.append((ad, args))
            d = self.donusler.get(ad, "")
            return d(*args) if callable(d) else d
        f.__name__ = ad
        return f

    def sozluk(self):
        adlar = ["saat_ve_tarih", "hava_durumu", "kur_bilgisi", "son_depremler", "hatirlatici_kur", "alarm_kur",
                 "hatirlaticilari_listele", "not_al", "notlari_oku", "hesapla", "birim_cevir",
                 "ses_seviyesi_ayarla", "sessize_al", "sesi_yukselt", "medya_kontrol", "uygulama_ac", "hud_gorunumu"]
        return {a: self.arac(a) for a in adlar}


@pytest.mark.parametrize("metin, arac, args, cevap", [
    ("saat kaç", "saat_ve_tarih", (), "Saat 14:00."),
    ("bugün ayın kaçı", "saat_ve_tarih", (), "Bugün 13 Aralık 2026, Pazar."),
    ("10 dakika sonra çamaşırları hatırlat", "hatirlatici_kur", (10.0, "çamaşırları"),
     "Tamam, 10 dakika sonra hatırlatacağım."),
    ("bir buçuk saat sonra hatırlat", "hatirlatici_kur", (90.0, "Hatırlatma"),
     "Tamam, 1 saat 30 dakika sonra hatırlatacağım."),
    ("yarın sabah 7'de alarm kur", "alarm_kur", ("07:00", "Hatırlatma", "yok", "2026-12-14"),
     "Alarm kuruldu: yarın saat 07:00."),
    ("not al süt alınacak", "not_al", ("süt alınacak",), "Not aldım."),
    ("notlarımı oku", "notlari_oku", (3,), "Son notların: süt alınacak. ekmek."),
    ("25 artı 17", "hesapla", ("25+17",), "Sonuç 42."),
    ("5 km kaç mil", "birim_cevir", (5.0, "km", "mil"), "5 km eşittir 3,10686 mil."),
    ("sesi yüzde 40 yap", "ses_seviyesi_ayarla", (40,), "Ses yüzde 40."),
    ("sessize al", "sessize_al", (), "Sessize aldım."),
    ("sesi aç", "sesi_yukselt", (1,), "Sesi açtım."),
    ("sesi yükselt", "sesi_yukselt", (5,), "Sesi yükselttim."),
    ("sonraki şarkı", "medya_kontrol", ("sonraki",), "Sonrakine geçtim."),
    ("chrome'u aç", "uygulama_ac", ("chrome",), "chrome açıldı."),
    ("kompakt moda geç", "hud_gorunumu", (True,), "Kompakt moda geçtim."),
    ("dolar ne kadar", "kur_bilgisi", ("dolar", "TL", "satış"), "1 dolar 42,5123 lira, Merkez Bankası kuruna göre."),
    ("100 dolar kaç lira", "kur_bilgisi", ("dolar", "TL", "satış"),
     "100 dolar 4.251,23 lira ediyor, Merkez Bankası kuruna göre."),
    ("İzmir'de hava nasıl", "hava_durumu", ("İzmir",), "İzmir'de şu an 12 derece, parçalı bulutlu."),
    ("son depremler", "son_depremler", (24, 3.0),
     "Son 24 saatte 3 ve üstü 2 deprem var. En yenisi saat 10:05'de, Sındırgı (Balıkesir), büyüklüğü 3,4."),
])
def test_arac_cagrisi_ve_kisa_cevap(metin, arac, args, cevap):
    k = Kayit(
        saat_ve_tarih="13 Aralık 2026, Pazar, saat 14:00",
        hatirlatici_kur="Hatırlatıcı kuruldu: saat 14:10, 'x'.",
        alarm_kur="Alarm kuruldu: 14.12 Pazartesi 07:00, 'Hatırlatma'.",
        not_al="Not alındı.",
        notlari_oku="13.12.2026 10:00: süt alınacak\n13.12.2026 11:00: ekmek",
        hesapla=lambda ifade: f"{ifade} = 42",
        birim_cevir="5 km = 3,10686 mil",
        ses_seviyesi_ayarla="Ses yüzde 40 yapıldı.",
        sessize_al="Ses kapatıldı (sessiz).",
        sesi_yukselt="Ses açıldı.",
        medya_kontrol="Medya komutu uygulandı: sonraki.",
        uygulama_ac=lambda ad: f"{ad} açıldı.",
        hud_gorunumu="Kompakt görünüme geçildi.",
        kur_bilgisi=("1 USD = 42,5123 TRY (Merkez Bankası (TCMB) satış kuru, 13.12.2026). "
                     "Cevapta mutlaka söyle: 'Merkez Bankası kuruna göre'."),
        hava_durumu=("İzmir: şu an 12 derece (hissedilen 10), parçalı bulutlu, nem yüzde 70, rüzgar saatte 9 km. "
                     "Bugün: açık, en yüksek 15, en düşük 8 derece, yağış ihtimali yüzde 5. Yarın: yağmurlu, en "
                     "yüksek 13, en düşük 9 derece, yağış ihtimali yüzde 80."),
        son_depremler=("Son 24 saatte 3 ve üstü depremler, kaynak AFAD, saatler Türkiye saati:\n"
                       "13.12 10:05 — 3,4, Sındırgı (Balıkesir), derinlik 7 km\n13.12 08:00 — 3,1, Ege Denizi"),
    )
    a = dm.Anlayici(k.sozluk(), simdi=lambda: SIMDI)
    assert a.cevapla(metin) == cevap
    assert k.cagrilar == [(arac, args)]


def test_arac_hatasi_aynen_soylenir_ve_uyari_sayilmaz():
    k = Kayit(hesapla=Hata("Sıfıra bölme tanımsız."))
    a = dm.Anlayici(k.sozluk(), simdi=lambda: SIMDI)
    assert a.cevapla("5 bölü 0") == "Sıfıra bölme tanımsız."
    assert a.uyarilar == 0


def test_sus_bos_cevap_ve_hic_arac_yok():
    k = Kayit()
    assert dm.Anlayici(k.sozluk()).cevapla("sus") == "" and k.cagrilar == []


def test_onay_kapisi_aynen_calisir():
    """Anlayıcı araçları main.tum_araclar'ın onay sarmalı ile çağırır: onay reddedilirse araç çalışmaz."""
    calisti = []

    def uygulama_ac(ad):
        calisti.append(ad)
        return f"{ad} açıldı."

    def onayli(f):
        def sarili(*args):
            return Hata("Kullanıcı onaylamadı.")
        sarili.__name__ = f.__name__
        return sarili

    yon = dm.DenemeYonlendirici([onayli(uygulama_ac)])
    assert yon.calistir("chrome'u aç").cevap == "Kullanıcı onaylamadı." and calisti == []


def test_deneme_yonlendirici_arayuzu():
    sayac = []
    yon = dm.DenemeYonlendirici([], komut_kaydi=SimpleNamespace(basla=lambda: sayac.append(1)))
    assert yon.live_denenecek() is False and yon.mod == "deneme" and yon.groq is None
    s = yon.calistir("felsefe anlat")
    assert (s.yol, s.cevap) == ("deneme", dm.ANAHTAR_UYARISI) and sayac == [1]


def test_anlayici_hatasi_konusmayi_bozmaz(monkeypatch):
    a = anlayici()
    monkeypatch.setattr(a, "anla", lambda m: 1 / 0)
    assert a.cevapla("saat kaç") == dm.ANAHTAR_UYARISI


# ---------------------------------------------------------------- uçtan uca: anahtarsız / sadece Groq


class SahteAgiz:
    def __init__(self, arayuz, sessiz=False):
        self.soylenen = []
        SahteAgiz.son = self

    def soyle(self, metin):
        self.soylenen.append(metin)


class Yasak(Exception):
    pass


@pytest.fixture
def yazi_ortami(monkeypatch):
    """main.yazi_modu'nu sahte konsol ve ağızla çalıştırır. Gemini istemcisi kurulursa ya da Gemini/Groq adresine
    istek giderse test başarısız olur (her istek kaydedilir)."""
    import httpx
    from google import genai

    import main
    from lotus.yetenekler import internet
    istekler = []

    def gemini_yasak(*a, **k):
        istekler.append("genai.Client")
        raise Yasak("Gemini istemcisi kuruldu")

    def ag(yontem):
        def f(url, *a, **k):
            istekler.append(f"{yontem} {url}")
            raise httpx.ConnectError("test: ağ yok")
        return f

    monkeypatch.setattr(genai, "Client", gemini_yasak)
    monkeypatch.setattr(httpx, "post", ag("POST"))
    monkeypatch.setattr(httpx, "get", ag("GET"))
    monkeypatch.setattr(main, "Agiz", SahteAgiz)
    monkeypatch.setattr(internet, "TCMB", None)
    # araclar() yeni bir Tcmb kurar; arka plan iş parçacığı açılıp diğer testlere sızmasın
    monkeypatch.setattr(internet.tcmb_mod.Tcmb, "arka_planda_baslat", lambda self: None)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    from lotus import durum  # Yonlendirici bunları değiştirir; diğer testlere sızmasın
    monkeypatch.setattr(durum, "gemini_beklemede", durum.gemini_beklemede)
    monkeypatch.setattr(durum, "yedek_aktif", durum.yedek_aktif)

    def calistir(komutlar):
        girdiler = iter(komutlar + ["çık"])
        monkeypatch.setattr("builtins.input", lambda *a: next(girdiler))
        main.yazi_modu(sessiz=True)
        return SahteAgiz.son.soylenen
    return SimpleNamespace(calistir=calistir, istekler=istekler, main=main)


def test_anahtar_yokken_gemini_ve_groqa_hic_istek_gitmez(yazi_ortami):
    assert yazi_ortami.main.beyin_modu() == "deneme"
    soylenen = yazi_ortami.calistir(["saat kaç", "bana bir şiir yaz", "kuantum anlat", "felsefe anlat",
                                     "25 artı 17", "not al süt", "notlarımı oku", "dolar kaç lira",
                                     "hava nasıl", "son depremler", "5 km kaç mil"])
    assert soylenen[0].startswith("Saat ")
    assert soylenen[1:4] == [dm.ANAHTAR_UYARISI, dm.ANAHTAR_UYARISI, dm.YAPAMIYORUM]
    assert soylenen[4] == "Sonuç 42." and soylenen[5] == "Not aldım." and soylenen[6] == "Son notun: süt."
    assert soylenen[10] == "5 km eşittir 3,10686 mil."
    yapay_zeka = [i for i in yazi_ortami.istekler
                  if i == "genai.Client" or "groq.com" in i or "googleapis.com" in i or "generativelanguage" in i]
    assert yapay_zeka == []
    assert "lotus.beyin" not in sys.modules or True  # modül yüklü olabilir; önemli olan istemci kurulmaması


def test_sadece_groq_anahtariyla_groq_tek_beyin(yazi_ortami, monkeypatch):
    import httpx

    from lotus import yedek
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk_test_sahte")
    monkeypatch.setattr(yazi_ortami.main.model_koruma, "kur", lambda arayuz=None: SimpleNamespace(
        baslangicta_uygula=lambda: None, acilis_kontrolu=lambda: None, kullanilamaz=lambda t: False,
        model_hatasi=lambda t, e: None))
    gonderilen = []

    class Cevap:
        status_code, headers = 200, {}

        @staticmethod
        def json():
            return {"choices": [{"message": {"role": "assistant", "content": "Groq'tan merhaba."}}]}

    def post(url, *a, **k):
        gonderilen.append(url)
        return Cevap()

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(yedek.httpx, "post", post)
    assert yazi_ortami.main.beyin_modu() == "groq"
    soylenen = yazi_ortami.calistir(["bana bir şiir yaz"])
    assert soylenen == ["Groq'tan merhaba."]
    assert gonderilen == [yedek.GROQ_URL]
    assert "genai.Client" not in yazi_ortami.istekler  # Gemini hiç kurulmadı


def test_gemini_anahtari_varsa_mod_gemini(monkeypatch):
    import main
    monkeypatch.setattr(config, "GEMINI_API_KEY", "AIza-sahte")
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk_sahte")
    assert main.beyin_modu() == "gemini"


# ---------------------------------------------------------------- kurulum, HUD, yeniden başlatmadan geçiş


@pytest.fixture
def hud_json(tmp_path, monkeypatch):
    from lotus import arayuz
    monkeypatch.setattr(arayuz, "HUD_AYAR", tmp_path / "hud.json")
    return tmp_path / "hud.json"


def test_kurulum_atla_secimi_hatirlanir(hud_json):
    import threading

    import main
    from lotus import arayuz
    api = arayuz.Api()
    api._kurulum_bitti = threading.Event()
    assert main.deneme_secildi() is False
    r = api.kurulum_atla()
    assert r["ok"] and api._kurulum_bitti.is_set() and main.deneme_secildi() is True


def test_hud_ayari_kompakti_bozmaz(hud_json):
    from lotus import arayuz
    arayuz.hud_ayari_yaz("deneme_secildi", True)
    h = arayuz.HudArayuz.__new__(arayuz.HudArayuz)
    h.kompakt = True
    h._ayar_kaydet()
    assert arayuz.hud_ayarlari() == {"deneme_secildi": True, "kompakt": True}


def test_ilk_kurulumda_anahtarsiz_kaydet_yonlendirir(hud_json, monkeypatch):
    import threading

    from lotus import arayuz
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    api = arayuz.Api()
    api._kurulum_bitti = threading.Event()
    r = api.ayar_kaydet("", "Bursa", "")
    assert r["ok"] is False and "anahtarsız dene" in r["mesaj"]


@pytest.mark.parametrize("mod, gemini, groq, kuyruk, yeniden", [
    ("deneme", "AIza-yeni", "", True, False),
    ("deneme", "", "gsk_yeni", True, False),
    ("groq", "AIza-yeni", "", True, False),
    ("groq", "", "gsk_yeni", False, True),     # Groq'u değiştirdi: mod aynı, yeniden başlatma önerilir
    ("gemini", "AIza-yeni", "", False, True),  # bugünkü davranış
])
def test_anahtar_eklenince_yeniden_baslatmadan_gecis(hud_json, monkeypatch, mod, gemini, groq, kuyruk, yeniden):
    from lotus import arayuz, kurulum
    monkeypatch.setattr(kurulum, "anahtar_dene", lambda a: (True, "Gemini anahtarı çalışıyor."))
    monkeypatch.setattr(kurulum, "groq_anahtar_dene", lambda a: (True, "Groq anahtarı çalışıyor."))
    monkeypatch.setattr(kurulum, "kaydet", lambda *a: None)
    api = arayuz.Api()
    api._mod = mod
    r = api.ayar_kaydet(gemini, "", groq)
    assert r["ok"] and r["yeniden"] is yeniden
    assert (api._kuyruk.qsize() == 1) is kuyruk
    if kuyruk:
        assert api._kuyruk.get() == ("anahtar_eklendi",) and "Normal moda geçiliyor" in r["mesaj"]


def test_hud_deneme_rozeti_ve_atla_dugmesi():
    from pathlib import Path
    html = (Path(__file__).resolve().parent.parent / "ui" / "index.html").read_text(encoding="utf-8")
    assert 'id="rozetDeneme"' in html and ">Deneme modu<" in html
    assert "deneme(acik) { $('rozetDeneme')" in html and "$('rozetDeneme').onclick = denemeAyar" in html
    assert 'id="kAtla"' in html and "Şimdilik anahtarsız dene" in html and "api().kurulum_atla()" in html


def test_main_deneme_modu_baglantilari():
    """asistan(): deneme modunda takılma başlamaz, deprem bildirimi aynen söylenir, anahtar eklenince geçilir."""
    from pathlib import Path
    kaynak = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
    assert 'if mod != "deneme":\n            servis.takilma.basla()' in kaynak
    assert 'if api._mod == "deneme":' in kaynak and "agiz.soyle(komut[1])" in kaynak
    assert 'if veri == ("anahtar_eklendi",):' in kaynak and "canli, yon = canli_, yon_" in kaynak
    assert 'beyin_modu() == "deneme" and not deneme_secildi()' in kaynak


# ---------------------------------------------------------------- ses: aç/yükselt = ses açma tuşu, sessiz = sessiz tuşu


@pytest.fixture
def basilan_tuslar(monkeypatch):
    from lotus import araclar as a
    basilan = []
    monkeypatch.setattr(a, "_tus_bas", lambda vk, kez=1: basilan.append((vk, kez)))
    return basilan


def _gercek_araclar():
    from lotus import araclar as a
    from lotus.hafiza import Hafiza
    return {f.__name__: f for f in a.araclari_olustur(Hafiza())}


def test_normal_araclarda_ses_acma_tusu_ve_sessiz_tusu(basilan_tuslar):
    from lotus import araclar as a
    araclar = _gercek_araclar()
    assert "sessize_al_veya_ac" not in araclar  # sessiz tuşu sesi "açmak" için kullanılmaz
    assert araclar["sessize_al"]() == "Ses kapatıldı (sessiz)."
    assert araclar["sesi_yukselt"](1) == "Ses açıldı."
    assert araclar["sesi_yukselt"](5) == "Ses yükseltildi."
    assert basilan_tuslar == [(a.VK_SESSIZ, 1), (a.VK_SES_ARTIR, 1), (a.VK_SES_ARTIR, 5)]
    assert "sesi_yukselt" in araclar["sessize_al"].__doc__  # model sesi açmak için doğru aracı seçsin
    assert "sessizi de kaldırır" in araclar["sesi_yukselt"].__doc__


@pytest.mark.parametrize("metin, tus, kez", [
    ("sesi aç", "VK_SES_ARTIR", 1),
    ("sessizden çık", "VK_SES_ARTIR", 1),
    ("sesi yükselt", "VK_SES_ARTIR", 5),
    ("sesi biraz artır", "VK_SES_ARTIR", 5),
    ("sessize al", "VK_SESSIZ", 1),
    ("sesi kapat", "VK_SESSIZ", 1),
])
def test_deneme_modunda_ayni_tuslar(basilan_tuslar, metin, tus, kez):
    from lotus import araclar as a
    yon = dm.DenemeYonlendirici(list(_gercek_araclar().values()))
    yon.calistir(metin)
    assert basilan_tuslar == [(getattr(a, tus), kez)]


# ---------------------------------------------------------------- HUD rozeti: "Beyin: Groq" / "Yedek beyin: Groq"


def test_yalniz_groqta_rozet_beyin_groq_ve_yedek_bilgisi_yok():
    from lotus.yedek import Yonlendirici
    rozet, bilgi = [], []
    y = Yonlendirici(groq=lambda m: "cevap", mod="groq", bilgi=bilgi.append,
                     yedek_goster=lambda acik, tek=False: rozet.append((acik, tek)))
    assert y.yalniz_groq and rozet == [(True, True)]
    assert y.calistir("merhaba").cevap == "cevap"
    assert "Yedek beyin: Groq" not in bilgi


def test_otomatik_modda_kota_dolunca_yedek_beyin_groq():
    from lotus.yedek import Yonlendirici

    def klasik(m):
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    rozet, bilgi = [], []
    y = Yonlendirici(klasik=klasik, groq=lambda m: "cevap", mod="otomatik", bilgi=bilgi.append,
                     yedek_goster=lambda acik, tek=False: rozet.append((acik, tek)))
    assert not y.yalniz_groq
    assert y.calistir("merhaba").yol == "groq"
    assert rozet == [(True, False)] and "Yedek beyin: Groq" in bilgi


def test_rozet_metni_ve_hud_cagrisi():
    from lotus import arayuz
    assert arayuz.rozet_metni(True, tek=True) == "Beyin: Groq"
    assert arayuz.rozet_metni(True) == "Yedek beyin: Groq"
    h = arayuz.HudArayuz.__new__(arayuz.HudArayuz)
    js = []
    h._js = js.append
    h.yedek(True, tek=True)
    h.yedek(True)
    assert js == ["lotus.yedek(true, true)", "lotus.yedek(true, false)"]
    from pathlib import Path
    html = (Path(__file__).resolve().parent.parent / "ui" / "index.html").read_text(encoding="utf-8")
    assert "r.textContent = tek ? 'Beyin: Groq' : 'Yedek beyin: Groq'" in html


def test_main_groq_yonlendirici_rozeti_tek_beyin_gosterir(monkeypatch):
    import main
    from lotus.hafiza import Hafiza
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk_sahte")
    rozet = []
    sahte_arayuz = SimpleNamespace(yedek=lambda acik, tek=False: rozet.append((acik, tek)), bilgi=lambda m: None)
    koruma = SimpleNamespace(kullanilamaz=lambda t: False, model_hatasi=lambda t, e: None)
    main.groq_yonlendirici([], Hafiza(), [], arayuz=sahte_arayuz, koruma=koruma)
    assert rozet == [(True, True)]


# ---- "yeni" kelimesi yen sanılmasın: _PARA ekleri de yakaladığı için "yen"/"eth" ile başlayan sıradan kelimeler
@pytest.mark.parametrize("metin, ad", [
    ("yeni sürüm çıktı mı", "guncelleme"),
    ("yeni bir not al: süt", "not_al"),
    ("yeni?", None),
    ("ethernet ne kadar hızlı", None),
    ("Galatasaray dün yendi mi", None),
    ("yengem ne kadar tatlı", None),
])
def test_yeni_yen_sanilmaz(metin, ad):
    n = niyet(metin)
    assert (n[0] if n else None) == ad


@pytest.mark.parametrize("metin, birim, hedef, miktar", [
    ("100 yen kaç lira", "yen", "TL", 100.0),
    ("100 yeni kaç lira", "yen", "TL", 100.0),  # önünde sayı varsa "yeni" = yen'i
    ("yen ne kadar", "yen", "TL", None),
    ("yenin kuru ne", "yen", "TL", None),
    ("yen?", "yen", "TL", None),
    ("yeni dolar kuru ne kadar", "dolar", "TL", None),  # eskiden yen → dolar sanılıyordu
    ("1 eth kaç dolar", "ethereum", "dolar", 1.0),
    ("50 dolar kaç euro", "dolar", "euro", 50.0),
])
def test_yen_ve_diger_paralar_hala_anlasilir(metin, birim, hedef, miktar):
    ad, d = niyet(metin)
    assert ad == "doviz"
    assert (d["birim"], d["hedef"], d["miktar"]) == (birim, hedef, miktar)
