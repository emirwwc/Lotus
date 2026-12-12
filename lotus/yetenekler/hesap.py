"""Hesap makinesi, birim çevirme ve tarih farkı. Hesaplar Python'da yapılır (model kafadan hesaplamaz)."""
import ast
import math
import operator
from datetime import date, datetime

from ..onay import Hata

_IKILI = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
          ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_TEKLI = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FONK = {
    "sqrt": math.sqrt, "kok": math.sqrt, "cbrt": lambda x: math.copysign(abs(x) ** (1 / 3), x),
    "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil, "factorial": math.factorial,
    "log": math.log, "ln": math.log, "log10": math.log10, "log2": math.log2, "exp": math.exp,
    # açılar DERECE cinsinden (günlük kullanımda beklenen bu)
    "sin": lambda x: math.sin(math.radians(x)), "cos": lambda x: math.cos(math.radians(x)),
    "tan": lambda x: math.tan(math.radians(x)),
    "asin": lambda x: math.degrees(math.asin(x)), "acos": lambda x: math.degrees(math.acos(x)),
    "atan": lambda x: math.degrees(math.atan(x)),
    "min": min, "max": max,
}
_SABIT = {"pi": math.pi, "e": math.e}


def _degerlendir(dugum):
    if isinstance(dugum, ast.Expression):
        return _degerlendir(dugum.body)
    if isinstance(dugum, ast.Constant) and isinstance(dugum.value, (int, float)):
        return dugum.value
    if isinstance(dugum, ast.Name) and dugum.id in _SABIT:
        return _SABIT[dugum.id]
    if isinstance(dugum, ast.UnaryOp) and type(dugum.op) in _TEKLI:
        return _TEKLI[type(dugum.op)](_degerlendir(dugum.operand))
    if isinstance(dugum, ast.BinOp) and type(dugum.op) in _IKILI:
        sol, sag = _degerlendir(dugum.left), _degerlendir(dugum.right)
        if isinstance(dugum.op, ast.Pow) and (abs(sag) > 1000 or abs(sol) > 1e6 and abs(sag) > 10):
            raise ValueError("üs çok büyük")
        return _IKILI[type(dugum.op)](sol, sag)
    if isinstance(dugum, ast.Call) and isinstance(dugum.func, ast.Name) and dugum.func.id in _FONK and not dugum.keywords:
        argumanlar = [_degerlendir(a) for a in dugum.args]
        if dugum.func.id == "factorial" and argumanlar and argumanlar[0] > 500:
            raise ValueError("faktöriyel çok büyük")
        return _FONK[dugum.func.id](*argumanlar)
    raise ValueError("desteklenmeyen ifade")


def sayi_yaz(x) -> str:
    """Türkçe sayı yazımı: ondalık virgül, büyük sayılarda binlik nokta."""
    if isinstance(x, float) and x.is_integer() and abs(x) < 1e15:
        x = int(x)
    if isinstance(x, int):
        return f"{x:,}".replace(",", ".") if abs(x) >= 10000 else str(x)
    if abs(x) >= 1e15 or (x != 0 and abs(x) < 1e-6):
        return f"{x:.6e}".replace(".", ",")
    metin = f"{x:,.6f}".rstrip("0").rstrip(".")
    tam, _, ondalik = metin.partition(".")
    tam = tam.replace(",", ".") if abs(x) >= 10000 else tam.replace(",", "")
    return tam + ("," + ondalik if ondalik else "")


# ---- birimler: her biri (kategori, temel birime çarpan)
_B = {}


def _ekle(kategori: str, carpan: float, *adlar: str) -> None:
    for ad in adlar:
        _B[ad] = (kategori, carpan)


# uzunluk (metre)
_ekle("uzunluk", 1, "m", "metre", "meter")
_ekle("uzunluk", 1000, "km", "kilometre", "kilometer")
_ekle("uzunluk", 0.01, "cm", "santimetre", "santim", "centimeter")
_ekle("uzunluk", 0.001, "mm", "milimetre", "millimeter")
_ekle("uzunluk", 1609.344, "mil", "mile", "mi")
_ekle("uzunluk", 1852, "deniz mili", "nautical mile", "nmi")
_ekle("uzunluk", 0.9144, "yard", "yd")
_ekle("uzunluk", 0.3048, "ft", "feet", "foot", "fit", "ayak")
_ekle("uzunluk", 0.0254, "inç", "inc", "inch", "in", "parmak")
# kütle (kg)
_ekle("kütle", 1, "kg", "kilogram", "kilo")
_ekle("kütle", 0.001, "g", "gram", "gr")
_ekle("kütle", 1e-6, "mg", "miligram")
_ekle("kütle", 1000, "ton", "t")
_ekle("kütle", 0.45359237, "lb", "lbs", "pound", "libre")
_ekle("kütle", 0.028349523125, "oz", "ons", "ounce")
# hacim (litre)
_ekle("hacim", 1, "l", "litre", "liter", "lt")
_ekle("hacim", 0.001, "ml", "mililitre")
_ekle("hacim", 1000, "m3", "metreküp")
_ekle("hacim", 3.785411784, "galon", "gallon", "gal")
_ekle("hacim", 0.2, "su bardağı")
_ekle("hacim", 0.24, "cup", "fincan")
_ekle("hacim", 0.015, "yemek kaşığı", "tbsp")
_ekle("hacim", 0.005, "çay kaşığı", "tsp")
# alan (m²)
_ekle("alan", 1, "m2", "metrekare")
_ekle("alan", 1e6, "km2", "kilometrekare")
_ekle("alan", 1e-4, "cm2", "santimetrekare")
_ekle("alan", 10000, "hektar", "ha", "hectare")
_ekle("alan", 1000, "dönüm", "donum")
_ekle("alan", 4046.8564224, "acre", "akre")
_ekle("alan", 0.09290304, "ft2", "fitkare", "square foot")
# hız (m/s)
_ekle("hız", 1, "m/s", "metre/saniye")
_ekle("hız", 1 / 3.6, "km/h", "km/sa", "kmh", "kilometre/saat")
_ekle("hız", 0.44704, "mph", "mil/saat")
_ekle("hız", 0.514444, "knot", "knot", "deniz mili/saat", "kn")
# zaman (saniye)
_ekle("zaman", 1, "s", "sn", "saniye", "second")
_ekle("zaman", 0.001, "ms", "milisaniye")
_ekle("zaman", 60, "dk", "dakika", "minute", "min")
_ekle("zaman", 3600, "sa", "saat", "hour", "h")
_ekle("zaman", 86400, "gün", "gun", "day")
_ekle("zaman", 604800, "hafta", "week")
_ekle("zaman", 2629746, "ay", "month")
_ekle("zaman", 31556952, "yıl", "yil", "year")
# veri (bayt; Windows gibi 1024 tabanlı)
_ekle("veri", 1, "b", "bayt", "byte")
_ekle("veri", 1024, "kb", "kilobayt", "kilobyte")
_ekle("veri", 1024 ** 2, "mb", "megabayt", "megabyte")
_ekle("veri", 1024 ** 3, "gb", "gigabayt", "gigabyte")
_ekle("veri", 1024 ** 4, "tb", "terabayt", "terabyte")
_ekle("veri", 1 / 8, "bit")
_ekle("veri", 1e6 / 8, "mbit", "megabit", "mbps")
# enerji (joule)
_ekle("enerji", 1, "j", "joule")
_ekle("enerji", 1000, "kj", "kilojoule")
_ekle("enerji", 4184, "kcal", "kalori", "kilokalori")
_ekle("enerji", 3.6e6, "kwh", "kilovatsaat")

_SICAKLIK = {"c": "c", "°c": "c", "celsius": "c", "santigrat": "c", "derece": "c",
             "f": "f", "°f": "f", "fahrenheit": "f", "k": "k", "kelvin": "k"}


def _birim(ad: str):
    a = ad.strip().lower().replace("²", "2").replace("³", "3").replace(" cinsinden", "")
    if a in _B:
        return _B[a]
    if a.endswith("s") and a[:-1] in _B:  # meters, pounds...
        return _B[a[:-1]]
    return None


def araclar() -> list:
    def hesapla(ifade: str) -> str:
        """Matematik hesabı yapar; hesapları ASLA kafadan yapma, bunu kullan. ifade Python sözdiziminde olmalı:
        + - * / // % ** ve parantez; fonksiyonlar: sqrt, cbrt, abs, round, floor, ceil, factorial, log/ln, log10,
        log2, exp, sin/cos/tan (DERECE), asin/acos/atan, min, max; sabitler: pi, e.
        Örnekler: '2350*18/100' (2350'nin yüzde 18'i), '1250*(1+0.35)' (yüzde 35 zam), 'sqrt(144)+2**10'.
        Ondalık için nokta kullan."""
        temiz = ifade.replace("×", "*").replace("÷", "/").replace("^", "**").replace(",", ".")
        try:
            sonuc = _degerlendir(ast.parse(temiz, mode="eval"))
        except ZeroDivisionError:
            return Hata("Sıfıra bölme tanımsız.")
        except (ValueError, SyntaxError, TypeError, OverflowError) as e:
            return Hata(f"Hesaplanamadı ({e}). İfadeyi Python sözdiziminde yeniden dene.")
        return f"{ifade} = {sayi_yaz(sonuc)}"

    def birim_cevir(deger: float, kaynak: str, hedef: str) -> str:
        """Birim çevirir: uzunluk (km, mil, inç, ft...), kütle (kg, lb, ons...), hacim (litre, galon, su bardağı,
        yemek kaşığı...), alan (m2, dönüm, hektar...), hız (km/h, mph, knot), zaman (saniye...yıl),
        veri (kb, mb, gb, tb, mbit), enerji (kcal, kj, kwh), sıcaklık (celsius, fahrenheit, kelvin).
        Örnek: birim_cevir(72, 'fahrenheit', 'celsius')."""
        k, h = kaynak.strip().lower(), hedef.strip().lower()
        if k in _SICAKLIK and h in _SICAKLIK:
            k, h = _SICAKLIK[k], _SICAKLIK[h]
            c = {"c": deger, "f": (deger - 32) * 5 / 9, "k": deger - 273.15}[k]
            sonuc = {"c": c, "f": c * 9 / 5 + 32, "k": c + 273.15}[h]
            return f"{sayi_yaz(deger)} {kaynak} = {sayi_yaz(round(sonuc, 2))} {hedef}"
        bk, bh = _birim(kaynak), _birim(hedef)
        if not bk or not bh:
            return Hata(f"Bilinmeyen birim: {kaynak if not bk else hedef}. Gerekirse hesapla aracıyla çevir.")
        if bk[0] != bh[0]:
            return Hata(f"{kaynak} ({bk[0]}) ile {hedef} ({bh[0]}) birbirine çevrilemez.")
        sonuc = deger * bk[1] / bh[1]
        return f"{sayi_yaz(deger)} {kaynak} = {sayi_yaz(float(f'{sonuc:.6g}'))} {hedef}"

    def tarih_farki(baslangic: str, bitis: str) -> str:
        """İki tarih arasındaki gün farkını ve haftanın gününü verir ('doğum günüme kaç gün var', 'kaç gün
        geçti'). Tarihler 'YYYY-AA-GG' biçiminde ya da 'bugün'."""
        def coz(metin: str) -> date:
            metin = metin.strip().lower()
            if metin in ("bugün", "bugun", "today", ""):
                return date.today()
            return datetime.strptime(metin, "%Y-%m-%d").date()
        try:
            a, b = coz(baslangic), coz(bitis)
        except ValueError:
            return Hata("Tarihler 'YYYY-AA-GG' biçiminde olmalı (ya da 'bugün').")
        fark = (b - a).days
        gunler = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
        hafta, gun = divmod(abs(fark), 7)
        return (f"{a.strftime('%d.%m.%Y')} ile {b.strftime('%d.%m.%Y')} ({gunler[b.weekday()]}) arası "
                f"{abs(fark)} gün ({hafta} hafta {gun} gün){' (bitiş geçmişte)' if fark < 0 else ''}.")

    return [hesapla, birim_cevir, tarih_farki]
