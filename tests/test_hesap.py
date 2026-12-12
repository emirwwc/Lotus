"""lotus/yetenekler/hesap.py: hesap makinesi (güvenli değerlendirme), birim çevirme, tarih farkı, Türkçe sayı yazımı."""
import time
from datetime import date, timedelta

import pytest

from lotus.onay import Hata
from lotus.yetenekler import hesap
from lotus.yetenekler.hesap import sayi_yaz

A = {f.__name__: f for f in hesap.araclar()}
hesapla, birim_cevir, tarih_farki = A["hesapla"], A["birim_cevir"], A["tarih_farki"]


def sonuc(ifade):
    """'ifade = sonuç' metninden sonucu alır."""
    cevap = hesapla(ifade)
    assert not isinstance(cevap, Hata), cevap
    return cevap.rsplit(" = ", 1)[1]


# ---------------------------------------------------------------- hesapla


@pytest.mark.parametrize("ifade, beklenen", [
    ("2350*18/100", "423"),            # 2350'nin yüzde 18'i
    ("1250*(1+0.35)", "1687,5"),       # yüzde 35 zam
    ("200*(1-0.2)", "160"),            # yüzde 20 indirim
    ("2+3*4", "14"),                   # işlem önceliği
    ("(2+3)*4", "20"),
    ("2**3**2", "512"),                # üs sağdan: 2**(3**2)
    ("-2**2", "-4"),
    ("10/4", "2,5"),
    ("10//4", "2"),
    ("10%4", "2"),
    ("2^10", "1024"),                  # ^ üs olarak
    ("6×7", "42"),
    ("84÷2", "42"),
    ("3,5*2", "7"),                    # virgüllü ondalık
    ("sqrt(144)+2**10", "1036"),
    ("kok(81)", "9"),
    ("sin(30)", "0,5"),                # açılar derece
    ("round(2.567)", "3"),
    ("factorial(5)", "120"),
    ("abs(-7)", "7"),
    ("pi*2", "6,283185"),
    ("12345*10", "123.450"),           # binlik nokta
])
def test_hesapla(ifade, beklenen):
    assert sonuc(ifade) == beklenen


@pytest.mark.parametrize("ifade", ["1/0", "5//0", "5%0", "0**-1"])
def test_sifira_bolme(ifade):
    cevap = hesapla(ifade)
    assert isinstance(cevap, Hata) and "Sıfıra bölme" in cevap


@pytest.mark.parametrize("ifade", [
    "__import__('os').system('calc')",
    "__import__('os')",
    "open('C:/Windows/win.ini').read()",
    "().__class__.__bases__[0].__subclasses__()",
    "(lambda: 1)()",
    "[x for x in range(10)]",
    "'a'*10",
    "eval('1+1')",
    "exec('import os')",
    "sqrt.__globals__",
    "x",
    "abs(-1, key=1)",
    "print(1)",
    "globals()",
])
def test_zararli_ifadeler_calistirilmaz(ifade):
    cevap = hesapla(ifade)
    assert isinstance(cevap, Hata), cevap


@pytest.mark.parametrize("ifade", [
    "9**9**9",               # 9**387420489: dakikalarca sürerdi
    "10**100000",
    "2**10000",
    "(10**7)**20",
    "factorial(100000)",
    "factorial(501)",
])
def test_buyuk_us_ve_faktoriyel_engellenir(ifade):
    bas = time.perf_counter()
    cevap = hesapla(ifade)
    assert isinstance(cevap, Hata), cevap
    assert time.perf_counter() - bas < 1.0


@pytest.mark.parametrize("ifade", ["sqrt(-1)", "log(0)", "factorial(-1)", "exp(100000)", "min()", "2+", ""])
def test_gecersiz_matematik_hata_doner(ifade):
    assert isinstance(hesapla(ifade), Hata)


# ---- virgül: fonksiyon çağrısının içinde ayırıcı, dışında ondalık (eski HATA-10)


@pytest.mark.parametrize("ifade, beklenen", [
    ("max(3, 9, 4)", "9"), ("min(3, 9)", "3"), ("round(2.567, 2)", "2,57"), ("max(3,9)", "9"),
    ("3,5 + 1", "4,5"), ("3,5*2", "7"), ("(1,5+1)*2", "5"),
    ("3,5 + sqrt(4)", "5,5"),            # fonksiyon var ama virgül onun dışında: ondalık
    ("max((1,5)*2, 2)", "3"),            # fonksiyonun içindeki normal parantezde: ondalık
    ("max(1,5*2, 3)", "10"),             # fonksiyonun içinde: ayırıcı -> max(1, 10, 3)
    ("round(sqrt(2), 3)", "1,414"),
])
def test_virgul(ifade, beklenen):
    assert sonuc(ifade) == beklenen


# ---- asla çökmez, Türkçe hata verir (eski HATA-1, HATA-2)

KOTU_IFADELER = [
    "999999**999", "((999999**999)**10)**10", "2**3333", "9**999",
    "factorial(500)*factorial(500)*factorial(500)",
    "-" * 5000 + "1", "-" * 199 + "1", "+" * 199 + "1",
    "(" * 300 + "1" + ")" * 300, "(" * 31 + "1" + ")" * 31, "(" * 100,
    "max(" * 40 + "1" + ")" * 40, "1" * 201, "sqrt(" * 50,
    "(-8)**(1/3)", "10**-1000", "1e308*10", "exp(1000)", "2**1000.5", "sqrt(2,25)", "round()",
    "max(1, x)", "ln(-1)", "1 +", ")(", "1 2", "  ", "\x00", "１+１", "factorial(2.5)", "factorial(-1)",
]


@pytest.mark.parametrize("ifade", KOTU_IFADELER)
def test_hicbir_ifade_cokmez_ve_hizli_doner(ifade):
    bas = time.perf_counter()
    cevap = hesapla(ifade)  # istisna fırlatırsa test zaten başarısız olur
    assert isinstance(cevap, str)
    assert time.perf_counter() - bas < 0.5, ifade
    if isinstance(cevap, Hata):
        for ingilizce in ("invalid", "syntax", "error", "Exceeds", "domain", "argument"):
            assert ingilizce not in cevap, cevap  # kullanıcıya İngilizce Python mesajı gitmez


@pytest.mark.parametrize("ifade, parca", [
    ("999999**999", "Üs çok büyük"),
    ("factorial(500)*factorial(500)*factorial(500)", "Sonuç çok büyük"),
    ("-" * 5000 + "1", "çok uzun"),
    ("(" * 31 + "1" + ")" * 31, "iç içe"),
    ("-" * 199 + "1", "karmaşık"),
    ("(-8)**(1/3)", "gerçek bir sayı değil"),
    ("sqrt(-1)", "tanımsız"),
    ("2+", "anlaşılamadı"),
    ("sqrt(2,25)", "yanlış sayıda"),
    ("__import__('os')", "desteklenmiyor"),
])
def test_anlasilir_turkce_hata_mesaji(ifade, parca):
    cevap = hesapla(ifade)
    assert isinstance(cevap, Hata) and parca in cevap, cevap


@pytest.mark.parametrize("ifade", ["2**999", "factorial(450)", "(" * 30 + "1" + ")" * 30, "-" * 100 + "1",
                                   "+".join(["1"] * 100)])
def test_sinirin_altindaki_buyuk_ama_mesru_hesaplar(ifade):
    assert not isinstance(hesapla(ifade), Hata), hesapla(ifade)


def test_uzun_toplam():
    assert sonuc("+".join(["1"] * 100)) == "100"


# ---------------------------------------------------------------- sayi_yaz


@pytest.mark.parametrize("sayi, beklenen", [
    (0, "0"), (7, "7"), (3.0, "3"), (0.5, "0,5"), (-0.25, "-0,25"),
    (1234.5, "1234,5"), (9999, "9999"), (10000, "10.000"), (-12345, "-12.345"),
    (12345.678, "12.345,678"), (1234567.891, "1.234.567,891"),
    (1 / 3, "0,333333"), (2.0000001, "2"),
    (1e20, "1,000000e+20"), (1e-7, "1,000000e-07"),
])
def test_sayi_yaz_turkce(sayi, beklenen):
    assert sayi_yaz(sayi) == beklenen


# ---------------------------------------------------------------- birim_cevir


@pytest.mark.parametrize("deger, kaynak, hedef, beklenen", [
    (72, "fahrenheit", "celsius", "22,22"),
    (100, "celsius", "fahrenheit", "212"),
    (0, "c", "kelvin", "273,15"),
    (1, "km", "m", "1000"),
    (5, "mil", "km", "8,04672"),
    (1, "inç", "cm", "2,54"),
    (2, "kg", "lb", "4,40925"),
    (1, "gb", "mb", "1024"),
    (100, "mbps", "mb", "11,9209"),
    (3, "dönüm", "m2", "3000"),
    (1, "su bardağı", "ml", "200"),
    (90, "dakika", "saat", "1,5"),
    (10, "meters", "feet", "32,8084"),   # çoğul İngilizce ad
    (1, "KM", "M", "1000"),              # büyük harf
])
def test_birim_cevir(deger, kaynak, hedef, beklenen):
    cevap = birim_cevir(deger, kaynak, hedef)
    assert not isinstance(cevap, Hata), cevap
    assert cevap.split(" = ")[1].rsplit(" ", 1)[0] == beklenen


def test_birim_cevir_uyumsuz_kategori():
    cevap = birim_cevir(1, "kg", "km")
    assert isinstance(cevap, Hata) and "çevrilemez" in cevap


def test_birim_cevir_bilinmeyen_birim():
    cevap = birim_cevir(1, "parsek", "km")
    assert isinstance(cevap, Hata) and "parsek" in cevap


# ---------------------------------------------------------------- tarih_farki


def test_tarih_farki_ileri():
    cevap = tarih_farki("2026-01-01", "2026-12-31")
    assert "364 gün (52 hafta 0 gün)" in cevap and "Perşembe" in cevap and "geçmişte" not in cevap


def test_tarih_farki_artik_yil():
    assert "366 gün" in tarih_farki("2028-01-01", "2029-01-01")


def test_tarih_farki_gecmis():
    cevap = tarih_farki("2026-03-10", "2026-03-01")
    assert "9 gün" in cevap and "(bitiş geçmişte)" in cevap


def test_tarih_farki_bugun():
    yarin = (date.today() + timedelta(days=1)).isoformat()
    assert " 1 gün " in tarih_farki("bugün", yarin)
    assert " 0 gün " in tarih_farki("Bugün", "bugun")


@pytest.mark.parametrize("a, b", [("01.01.2026", "bugün"), ("2026-13-01", "bugün"), ("yarın", "bugün")])
def test_tarih_farki_gecersiz(a, b):
    assert isinstance(tarih_farki(a, b), Hata)
