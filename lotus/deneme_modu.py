"""Anahtarsız deneme modu: yapay zekâ yokken kural tabanlı, yerel komut anlayıcı.

Hiç API anahtarı yoksa (ne Gemini ne Groq) Lotus yine dinler (ses tanıma ve uyandırma yereldir) ve sık kullanılan
komutları Lotus'un var olan, yapay zekâ gerektirmeyen araçlarıyla yapar: saat/tarih, hava, döviz kuru (TCMB),
son depremler, hatırlatıcı/alarm, not, hesap ve birim çevirme, ses ve medya, uygulama açma, "sus", kompakt mod.

Hiçbir istek Gemini'ye ya da Groq'a gitmez. Cevaplar kısa, sabit cümlelerdir. Anlaşılmayan bir şey için oturum
başına en fazla UYARI_SAYISI kez anahtar eklenebileceği söylenir, sonra kısaca "yapamıyorum" denir.

Türkçe çeşitlemeler: "saat kaç" / "saati söyler misin", "dolar ne kadar" / "dolar kaç lira", "10 dakika sonra
hatırlat" / "on dakika sonra hatırlat" (yazıyla sayılar), "yarın sabah 7'de alarm kur"...
"""
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .onay import Hata
from .yardimci import tr_kucuk
from .yedek import Sonuc

UYARI_SAYISI = 2
ANAHTAR_UYARISI = "Bunu anlamam için yapay zekâ anahtarı gerekiyor. ⚙ ayarlarından ücretsiz ekleyebilirsin."
YAPAMIYORUM = "Bunu deneme modunda yapamıyorum."
GORME_DENEME = ("Deneme modunda kameraya ya da ekrana bakamıyorum: görüntüye bakmak için Gemini anahtarı gerekiyor. "
                "⚙ ayarlarından ekleyebilirsin.")
GORME_AYARI = "Sormadan bakma ayarını sesle değiştiremem; ⚙ Ayarlar › Görme bölümünden açıp kapatabilirsin."
YETENEKLER = ("Deneme modundayım. Saati, tarihi, hava durumunu, döviz kurunu ve son depremleri söyleyebilirim; "
              "hatırlatıcı ve alarm kurabilir, not alabilir, hesap yapabilir, birim çevirebilir, sesi ve müziği "
              "kontrol edebilir, uygulama açabilirim.")

_SADE = str.maketrans("çğıöşü", "cgiosu")


# "youtube.com'u aç", "https://github.com/x sayfasını aç", "eksisozluk.com'a git" (sade yazımda; uzunluk aynı)
_ADRES = re.compile(r"^(?:lotus,? )?((?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:/\S*?)?)(?:['’]\w{0,4})?\s+"
                    r"(?:sitesini |adresini |sayfasini |sayfasina |sitesine )?(?:ac|git|gir)\w*(?: misin)?\??$")


_SPOTIFY_URI = re.compile(r"^(?:lotus,? )?(spotify:(?:track|album|artist|playlist|show|episode):[0-9a-z]{22})"
                          r"(?:['’]\w{0,4})?\s+(?:spotify'?\w* )?(?:ac|cal)\w*(?: misin)?\??$")


def sade(metin: str) -> str:
    """Türkçe küçük harf + aksansız; uzunluk değişmez (eşleşme konumları orijinal metinle aynı kalır)."""
    return tr_kucuk(metin).translate(_SADE)


# ---------------------------------------------------------------- yazıyla sayılar

_BIRLER = {"sifir": 0, "bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8,
           "dokuz": 9}
_ONLAR = {"on": 10, "yirmi": 20, "otuz": 30, "kirk": 40, "elli": 50, "altmis": 60, "yetmis": 70, "seksen": 80,
          "doksan": 90}
_SAYILAR = {**_BIRLER, **_ONLAR, "yuz": 100, "bin": 1000, "dord": 4}  # dörd-ün, dörd-e
# sayının sonuna gelebilen ekler ("yedide", "dokuza", "onbeşte" değil "on beşte")
_EKLER = ("", "de", "da", "te", "ta", "e", "a", "ye", "ya", "den", "dan", "ten", "tan", "i", "u", "yi", "yu",
          "in", "un", "nin", "nun", "ni", "nu")
# tek başına ve ekli/eksiz başka anlamı da olan kelimeler: yalnızca bir birim/zaman sözcüğünün yanında sayı sayılır
_BELIRSIZ = {"bir", "yuz", "alti", "ona", "onu", "onda", "ondan", "onun", "biri", "birin", "bine",
             "yuzde", "binin", "altin", "altini"}
_BIRIM_SOZCUKLERI = {
    "saniye", "sn", "dakika", "dk", "saat", "gun", "hafta", "ay", "yil", "sene", "derece", "kere", "kez", "tane",
    "lira", "tl", "dolar", "euro", "avro", "sterlin", "kilo", "kg", "gram", "km", "kilometre", "metre", "mil",
    "litre", "arti", "eksi", "carpi", "bolu", "kat", "numara", "numarali", "adet", "yuzde", "santim", "cm",
    "inc", "pound", "galon", "fahrenheit", "celsius", "kelvin", "buçuk", "bucuk", "ons", "mb", "gb", "tb", "kb",
}
_KELIME = re.compile(r"\d+(?:[.,:]\d+)*(?:['’][a-zçğıöşü]+)?|[a-zçğıöşü]+(?:['’][a-zçğıöşü]+)?|[^\s0-9a-zçğıöşü]")


def _sayi_coz(kelime_sade: str):
    """'yedide' -> (7, 'de'); sayı değilse None."""
    for kok, deger in sorted(_SAYILAR.items(), key=lambda x: -len(x[0])):
        if kelime_sade.startswith(kok) and kelime_sade[len(kok):] in _EKLER:
            return deger, kelime_sade[len(kok):]
    return None


def _deger(degerler: list) -> float:
    toplam, simdiki = 0, 0
    for v in degerler:
        if v == 1000:
            toplam += (simdiki or 1) * 1000
            simdiki = 0
        elif v == 100:
            simdiki = (simdiki or 1) * 100
        else:
            simdiki += v
    return toplam + simdiki


def _yaz(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def sayilari_cevir(metin: str) -> str:
    """Yazıyla sayıları rakama çevirir: 'on dakika' -> '10 dakika', 'yarın sabah yedide' -> 'yarın sabah 7'de',
    'bir buçuk saat' -> '1.5 saat', 'yarım saat' -> '0.5 saat', 'yirmi beşin yüzde onu' -> '25'in yüzde 10'u'.
    Belirsiz kelimeler ('bir not al', 'ona söyle') yalnızca bir birim sözcüğünün yanında sayı sayılır."""
    k = tr_kucuk(metin)
    parcalar = _KELIME.findall(k)
    cikti, i = [], 0
    while i < len(parcalar):
        p = parcalar[i]
        s = sade(p).replace("’", "'")
        if s == "yarim" and i + 1 < len(parcalar) and sade(parcalar[i + 1]).split("'")[0] in _BIRIM_SOZCUKLERI:
            cikti.append("0.5")
            i += 1
            continue
        # art arda sayı kelimeleri (ek yalnızca sonuncusunda olabilir)
        j, degerler, ek = i, [], ""
        while j < len(parcalar):
            c = _sayi_coz(sade(parcalar[j]).replace("'", ""))
            if c is None or ek:
                break
            degerler.append(c[0])
            ek = c[1]
            j += 1
        if not degerler:
            # rakamla yazılmış sayı + "buçuk": "7 buçukta" -> "7.5'ta"
            m = re.fullmatch(r"(\d+)", p)
            if m and i + 1 < len(parcalar) and sade(parcalar[i + 1]).startswith("bucuk"):
                ek2 = sade(parcalar[i + 1])[5:].lstrip("'")
                cikti.append(f"{m.group(1)}.5" + (f"'{ek2}" if ek2 else ""))
                i += 2
                continue
            cikti.append(p)
            i += 1
            continue
        sonraki = sade(parcalar[j]).split("'")[0] if j < len(parcalar) else ""
        onceki = sade(parcalar[i - 1]) if i > 0 else ""
        tek = j - i == 1
        belirsiz = tek and sade(parcalar[i]).replace("'", "") in _BELIRSIZ
        if belirsiz and sonraki not in _BIRIM_SOZCUKLERI and onceki not in ("saat", "yuzde", "her") \
                and not sonraki.startswith("bucuk"):
            cikti.append(p)
            i += 1
            continue
        deger = _deger(degerler)
        if sonraki.startswith("bucuk") and not ek:  # "bir buçuk", "yedi buçukta"
            deger += 0.5
            ek = sonraki[5:].lstrip("'")
            j += 1
        cikti.append(_yaz(deger) + (f"'{ek}" if ek else ""))
        i = j
    metin = " ".join(cikti)
    return re.sub(r"\s+([?.!,;:])", r"\1", metin).strip()


# ---------------------------------------------------------------- zaman ifadeleri

_SURE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(saniye|sn|dakika|dk|saat|gun)\w*")
_SURE_CARPAN = {"saniye": 1 / 60, "sn": 1 / 60, "dakika": 1, "dk": 1, "saat": 60, "gun": 1440}
_GUNLER = ["pazartesi", "sali", "carsamba", "persembe", "cuma", "cumartesi", "pazar"]
_TEKRAR = [(r"\bhafta ?ici\b", "hafta_ici"), (r"\bhafta ?sonu\b", "hafta_sonu"),
           (r"\bher gun\b|\bhergun\b|\bher sabah\b|\bher aksam\b|\bher gece\b", "her_gun"),
           (r"\bher hafta\b|\bher (pazartesi|sali|carsamba|persembe|cuma|cumartesi|pazar)\b", "her_hafta")]


def goreli_dakika(s: str):
    """'1 saat 20 dakika sonra' -> 80. 'sonra' / 'içinde' / 'kala' yoksa None."""
    if not re.search(r"\b(sonra|icinde|kala|sure|sayac|zamanlayici|geri sayim)\w*", s):
        return None
    toplam = 0.0
    for m in _SURE.finditer(s):
        toplam += float(m.group(1).replace(",", ".")) * _SURE_CARPAN[m.group(2)]
    return toplam or None


def mutlak_saat(s: str, simdi: datetime):
    """Metindeki saat ifadesini (saat, dakika) olarak bulur; dönemi (sabah/akşam...) uygular. Yoksa None."""
    m = (re.search(r"\b(\d{1,2})[:.](\d{2})\b", s)
         or re.search(r"\bsaat\s*(\d{1,2})(?:\.(5))?\b", s)
         or re.search(r"\b(\d{1,2})(?:\.(5))?'\s*(?:d|t)[ae]\b", s)
         or re.search(r"\b(\d{1,2})(?:\.(5))?\s+(?:da|de|ta|te)\b", s))
    if not m:
        return None
    saat = int(m.group(1))
    dk = m.group(2)
    dakika = 30 if dk == "5" else int(dk or 0)
    if saat > 23 or dakika > 59:
        return None
    if re.search(r"\b(aksam|aksamustu|ogleden sonra)\b", s) and saat < 12:
        saat += 12
    elif re.search(r"\bgece\b", s) and 6 <= saat < 12:
        saat += 12
    elif re.search(r"\boglen?\b", s) and saat < 6:
        saat += 12
    elif not re.search(r"\b(sabah|gece|oglen?|aksam)\b", s) and 1 <= saat < 12 and not _gun_var(s):
        # dönem söylenmedi: saat bugün geçtiyse ve 12 saat sonrası geçmediyse öğleden sonrası kastedilmiştir
        if (saat, dakika) <= (simdi.hour, simdi.minute) < (saat + 12, dakika):
            saat += 12
    return saat, dakika


def _gun_var(s: str) -> bool:
    return bool(re.search(r"\b(yarin|obur gun|ertesi gun|" + "|".join(_GUNLER) + r")\w*", s))


def gun_bul(s: str, simdi: datetime):
    """'yarın', 'öbür gün', 'cuma' -> tarih; yoksa None (bugün)."""
    if re.search(r"\b(obur gun|yarindan sonra)\b", s):
        return (simdi + timedelta(days=2)).date()
    if re.search(r"\byarin\w*", s):
        return (simdi + timedelta(days=1)).date()
    for i, g in enumerate(_GUNLER):
        if re.search(rf"\b{g}(ya|ye|a|e|i|si|ı|u|ü|günü|gunu)?\b", s) and not re.search(rf"\bher {g}\b", s):
            ileri = (i - simdi.weekday()) % 7 or 7
            return (simdi + timedelta(days=ileri)).date()
    return None


def tekrar_bul(s: str) -> str:
    for desen, tekrar in _TEKRAR:
        if re.search(desen, s):
            return tekrar
    return "yok"


# ---------------------------------------------------------------- yardımcılar

_NEZAKET = re.compile(r"\b(lutfen|rica etsem|bana|benim icin|acaba|hadi|bir zahmet|lotus)\b")


_NOT_AL = (r"\b(not (?:al|et|tut|ekle|olarak (?:kaydet|al|yaz|ekle))\w*|not olarak kaydet\w*|"
           r"notlara (?:ekle|yaz|kaydet)\w*|notuma (?:ekle|yaz)\w*)")


def _hizali(k: str, kucuk: bool = True) -> tuple:
    """(k, s): nezaket kelimeleri çıkmış metin ve onun aksansız küçük hali; AYNI uzunlukta, karakter karakter
    hizalı (s üzerinde bulunan konumlar k'den içerik kesmek için kullanılır). kucuk=False: k'nin harfleri korunur."""
    k0 = (tr_kucuk(k) if kucuk else k).replace("’", "'")
    s0 = sade(k0)
    sil = [False] * len(s0)
    for m in _NEZAKET.finditer(s0):
        for i in range(*m.span()):
            sil[i] = True
    kk, ss = [], []
    for i, (a, b) in enumerate(zip(k0, s0)):
        if sil[i] or b.isspace():
            if not ss or ss[-1] == " ":
                continue
            a = b = " "
        kk.append(a)
        ss.append(b)
    k1, s1 = "".join(kk), "".join(ss)
    bas = len(s1) - len(s1.lstrip(" ,.!"))
    son = len(s1.rstrip(" ,.!"))
    return k1[bas:son], s1[bas:son]


def bulunma_eki(ad: str) -> str:
    """'İzmir' -> 'de', 'Ankara' -> 'da', 'Bursa' -> 'da', 'Erzurum' -> 'da', 'Sinop' -> 'ta', 'Kars' -> 'ta'."""
    k = tr_kucuk(ad.strip())
    unlu = next((c for c in reversed(k) if c in "aeıioöuü"), "a")
    sert = k[-1:] in "çfhkpsşt" if k else False
    return ("t" if sert else "d") + ("e" if unlu in "eiöü" else "a")


def _sayi(metin: str) -> float:
    return float(metin.replace(",", "."))


def _tr_sayi(metin: str):
    """'34,1234' / '1.234,56' -> float"""
    try:
        return float(metin.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _virgul(x: float, basamak: int = 2) -> str:
    metin = f"{x:,.{basamak}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return metin.rstrip("0").rstrip(",") if "," in metin else metin


_DOVIZ_AD = {"dolar": "dolar", "usd": "dolar", "euro": "euro", "avro": "euro", "eur": "euro",
             "sterlin": "sterlin", "pound": "sterlin", "yen": "yen", "frank": "frank", "ruble": "ruble",
             "yuan": "yuan", "manat": "manat", "bitcoin": "bitcoin", "btc": "bitcoin", "ethereum": "ethereum",
             "eth": "ethereum", "dogecoin": "dogecoin", "solana": "solana"}
_HEDEF_AD = {"lira": "TL", "tl": "TL", "turk lirasi": "TL", **{k: v for k, v in _DOVIZ_AD.items()}}
_PARA = re.compile(r"\b(" + "|".join(sorted({*_DOVIZ_AD, "lira", "tl"}, key=len, reverse=True)) + r")\w*")
# _PARA ekleri de yakalar (dolara, yenin); "yen"/"eth" ile başlayan sıradan kelimeler para birimi değildir:
# yeni, yeniden, yenilik, yenge, yendi, yenmek, yener, ethernet. "yenin" (yenin kuru) ve "yene" yen sayılır;
# önünde sayı varsa ("100 yeni kaç lira") "yeni" de yen sayılır.
_PARA_DEGIL = re.compile(r"(yeni(?!n\b)\w*|yen(g|d|m|er)\w*|ethernet\w*)$")


def _para_bul(s: str) -> list:
    """Metindeki para birimi eşleşmeleri (_PARA), para birimi olmayan kelimeler ayıklanmış olarak."""
    return [m for m in _PARA.finditer(s)
            if not (_PARA_DEGIL.match(m.group(0)) and not re.search(r"\d\s*$", s[:m.start()]))]

_BIRIM_ESANLAM = {
    "santim": "cm", "santimetre": "cm", "kilo": "kg", "kilogram": "kg", "gram": "g", "metre": "m",
    "milimetre": "mm", "kilometre": "km", "inc": "inç", "inch": "inç", "ayak": "ft", "feet": "ft", "fit": "ft",
    "libre": "lb", "pound": "lb", "mil": "mil", "litre": "litre", "galon": "galon", "ons": "ons",
    "fahrenhayt": "fahrenheit", "fahrenheit": "fahrenheit", "santigrat": "celsius", "celsius": "celsius",
    "selsiyus": "celsius", "kelvin": "kelvin", "derece": "celsius", "ton": "ton", "yarda": "yarda",
    "mph": "mph", "dakika": "dakika", "saniye": "saniye", "saat": "saat", "gun": "gün", "hafta": "hafta",
    "yil": "yıl", "kalori": "kcal", "dönüm": "dönüm", "donum": "dönüm", "hektar": "hektar", "megabayt": "mb",
    "gigabayt": "gb", "terabayt": "tb", "kilobayt": "kb",
}


def _birim_adi(kelime: str):
    """'milin', 'kilometreye', 'inçlik' -> birim adı (hesap modülünün tanıdığı); bilinmiyorsa None."""
    from .yetenekler import hesap
    k = kelime.strip().strip("'’").lower()
    adaylar = [k, sade(k)]
    for kok in sorted(_BIRIM_ESANLAM, key=len, reverse=True):
        if sade(k).startswith(kok) and len(sade(k)) - len(kok) <= 4:
            adaylar.append(_BIRIM_ESANLAM[kok])
    for a in adaylar:
        if a in hesap._SICAKLIK or hesap._birim(a):
            return a
    return None


_OPERATOR = [(r"\barti\b", "+"), (r"\beksi\b", "-"), (r"\b(carpi|kere|x)\b", "*"), (r"\bbolu\b", "/"),
             (r"\b(uzeri|ussu)\b", "**")]


def hesap_ifadesi(s: str):
    """Sözlü hesabı Python ifadesine çevirir; hesap değilse None.
    '25 arti 17' -> '25+17'; '2350'nin yuzde 18'i' -> '2350*18/100'; '144'un karekoku' -> 'sqrt(144)'."""
    s = re.sub(r"\b(kac eder|kac yapar|ne eder|ne yapar|kactir|hesapla\w*|nedir|sonuc\w*|esittir|kac)\b", " ", s)
    s = s.replace("?", " ")
    m = re.search(r"(\d+(?:[.,]\d+)?)'?\s*n?[iıuü]?n?\s+yuzde\s*(\d+(?:[.,]\d+)?)", s)
    if m:
        return f"{_sayi(m.group(1))}*{_sayi(m.group(2))}/100"
    m = re.search(r"(\d+(?:[.,]\d+)?)'?\w*\s+karekok\w*|karekok\w*\s+(\d+(?:[.,]\d+)?)", s)
    if m:
        return f"sqrt({_sayi(m.group(1) or m.group(2))})"
    m = re.search(r"(\d+(?:[.,]\d+)?)'?\w*\s+karesi", s)
    if m:
        return f"{_sayi(m.group(1))}**2"
    m = re.search(r"(\d+(?:[.,]\d+)?)'?\w*\s+kupu", s)
    if m:
        return f"{_sayi(m.group(1))}**3"
    ifade = s
    for desen, op in _OPERATOR:
        ifade = re.sub(desen, f" {op} ", ifade)
    ifade = re.sub(r"(\d),(\d)", r"\1.\2", ifade)
    ifade = re.sub(r"(\d)'\w+", r"\1", ifade)
    ifade = re.sub(r"\s+", "", ifade)
    if re.fullmatch(r"[\d.()+\-*/]+", ifade or "") and re.search(r"\d[+\-*/]+\(?\d", ifade):
        return ifade
    return None


def _uygulama_adi(hedef: str) -> str:
    """'chrome'u' -> 'chrome', 'not defterini' -> 'not defteri', 'hesap makinesi uygulamasını' -> 'hesap makinesi'."""
    h = re.sub(r"\s+(uygulamasi|programi|uygulama|program)\w*$", "", hedef.strip())
    h = re.split(r"['’]", h)[0]
    if re.search(r"(ini|ını|unu|ünü|yi|yı|yu|yü)$", h) and len(h) > 4:
        h = h[:-2]
    return h.strip()


# ---------------------------------------------------------------- anlayıcı


@dataclass
class Niyet:
    ad: str
    degerler: dict


# ---------------------------------------------------------------- tercihleri 2. kişiye çevirme (adım 8)
# Kayıtlar 3. kişi tutulur ("Ona Kaptan diye seslenilmesini istiyor"); kullanıcıya okunurken 2. kişiye çevrilir
# ("Sana Kaptan diye seslenmemi istemiştin."). Küçük bir dönüştürücü: tanımadığı cümlede "Kayıtlı tercih: …".
_ZAMIR = {"ona": "sana", "onun": "senin", "kendisine": "sana", "kendisinin": "senin", "onu": "seni"}
_FIIL = [  # cümle sonu (3. kişi) -> 2. kişi
    (r"istemiyor", "istemiyorsun"), (r"istiyor", "istemiştin"), (r"tercih etmiyor", "tercih etmiyorsun"),
    (r"tercih ediyor", "tercih ediyorsun"), (r"tercih eder", "tercih edersin"), (r"sevmiyor", "sevmiyorsun"),
    (r"seviyor", "seviyorsun"), (r"sevmez", "sevmezsin"), (r"sever", "seversin"),
    (r"hoşlanmıyor", "hoşlanmıyorsun"), (r"hoşlanıyor", "hoşlanıyorsun"), (r"hoşlanmaz", "hoşlanmazsın"),
    (r"hoşlanır", "hoşlanırsın"), (r"istemez", "istemezsin"), (r"ister", "istersin"),
]


def tercih_cumlesi(metin: str) -> str:
    """Kayıtlı tercihi kullanıcıya hitaben tek cümle yapar; çeviremezse 'Kayıtlı tercih: …'."""
    m = " ".join(str(metin or "").split()).rstrip(" .")
    yeni = re.sub(r"^kullanıcı(nın|ya)?\s+", "", m, flags=re.I)
    yeni = re.sub(r"\b(\w+)\b", lambda x: _ZAMIR.get(tr_kucuk(x.group(1)), x.group(1)), yeni)
    # Lotus'un yapacağı iş: "seslenilmesini / vermesini / hitap edilmesini" -> "seslenmemi / vermemi / etmemi"
    yeni = re.sub(r"\bedilmesini\b|\betmesini\b", "etmemi", yeni)
    yeni = re.sub(r"\b(\w{3,}?)(?:il|ıl|ul|ül)?(me|ma)(si|sı)n[iı]\b", lambda x: x.group(1) + x.group(2) + (
        "mi" if x.group(2) == "me" else "mı"), yeni)
    for kalip, yerine in _FIIL:
        if re.search(r"\b" + kalip + r"$", yeni):
            yeni = re.sub(r"\b" + kalip + r"$", yerine, yeni)
            return yeni[:1].upper() + yeni[1:] + "."
    return f"Kayıtlı tercih: {m}."


class Anlayici:
    """Metni bir niyete çevirir ve ilgili aracı çalıştırıp kısa bir cevap üretir.
    araclar: ad -> fonksiyon (main.tum_araclar + koruma ile sarılmış; onay kapısı aynen çalışır).
    simdi: test için saat kaynağı."""

    def __init__(self, araclar: dict, simdi=None, uyari_sayisi: int = UYARI_SAYISI):
        self.araclar = araclar
        self._simdi = simdi or datetime.now
        self.uyari_sayisi = uyari_sayisi
        self.uyarilar = 0

    # ---- anlama
    def anla(self, metin: str) -> Niyet | None:
        ham = str(metin or "").strip()
        uri = _SPOTIFY_URI.search(sade(ham))  # Spotify kimliği büyük/küçük harfe duyarlı: ham metinden kesilir
        if uri:
            return Niyet("spotify_ac", {"adres": ham[uri.start(1):uri.end(1)]})
        adres = _ADRES.search(sade(ham))  # sayı çevirici "youtube.com"u bozmasın: ham metin
        if adres:
            parca = ham[adres.start(1):adres.end(1)]
            if re.match(r"(?i)^(https?://)?open\.spotify\.com/", parca):
                return Niyet("spotify_ac", {"adres": parca if "://" in parca else "https://" + parca})
            return Niyet("adres", {"adres": parca})
        k, s = _hizali(sayilari_cevir(metin))
        simdi = self._simdi()
        if not s:
            return None

        if re.fullmatch(r"(sus|sessiz ol|kes|kes sesini|yeter|tamam yeter|sus artik|sus bakalim|dur|"
                        r"konusma|tamam sus|sessiz)( artik)?\??", s):
            return Niyet("sus", {})
        if re.search(r"\b(merhaba|selam\w*|gunaydin|iyi aksamlar|iyi geceler|naber|nasilsin)\b", s) \
                and len(s.split()) <= 4:
            return Niyet("selam", {"gece": "iyi geceler" in s})
        if re.search(r"\b(tesekkur\w*|sag ?ol\w*|eyvallah|eline saglik)\b", s) and len(s.split()) <= 4:
            return Niyet("tesekkur", {})
        # çok adımlı görev (1.4.0 adım 15): deneme modunda plan kurulmaz
        if re.search(r"\b(cok adimli|adim adim (yap|hallet)|gorev plani|plan (kur|yap|olustur|calistir)\w*)", s) \
                or re.search(r"^(lotus,? )?(once|ilk once|ilk olarak) .+ (sonra|ardindan|daha sonra) .+", s):
            return Niyet("cok_adimli", {})
        # hafıza paneli, geçmiş konuşmalar, tercihler, "bunu hatırla" (1.4.0 adım 8)
        if re.search(r"\bhafiza (panel|ayar|ekran|sayfa)\w*", s) or re.search(r"\bhafiza paneli\w*", s):
            return Niyet("hafiza_paneli", {})
        if re.search(r"\bne(ler)?\b.*\bkonus(tuk|mustuk|tugumuz\w*|tuklarimiz\w*)\b|"
                     r"\bkonus(tuklarimiz\w*|tugumuz\w*)\b", s):
            return Niyet("konusma_ara", {"sorgu": k})
        if re.search(r"\btercih(ler)?(im|imi|lerim|lerimi)\b|\bnasil hitap\w*|\bhitap (ediyor|edecek)\w*", s):
            return Niyet("tercihler", {"hitap": bool(re.search(r"\bhitap\w*", s))})
        if re.search(r"\b(hatirla|hatirlayin|aklinda tut\w*|aklinda kalsin|aklina yaz\w*|unutma|unutmayin|"
                     r"hafizana (kaydet|al|yaz|ekle)\w*)\b", s):
            return Niyet("hatirla", {})
        # unutma (1.4.0): silmeler her zaman ekranda onaylanır (lotus/araclar.py)
        if re.search(r"\b(her ?seyi|hepsini|tum hafizani|butun hafizani|hafizani tamamen)\b.*\bunut\w*|"
                     r"\bhafizani (sifirla|temizle|bosalt)\w*", s):
            return Niyet("unut", {"arac": "her_seyi_unut", "args": ()})
        if re.search(r"\bunut\w*", s):
            if re.fullmatch(r"(lutfen )?(bunu|onu|son soyledigimi|son dedigimi|az once (soyledigimi|dedigimi)|"
                            r"demin (soyledigimi|dedigimi)|soyledigimi)( lutfen)? unut\w*( lutfen)?\??", s):
                return Niyet("unut", {"arac": "son_soyledigimi_unut", "args": ()})
            # aksansız metinden (hafızadan silme zaten aksansız köklerle eşleştirir)
            sorgu = re.sub(r"\b(unut\w*|lutfen|artik|hafizandan|hafizadan|sil\w*|bunu|sunu|tamamen|benim)\b", " ", s)
            return Niyet("unut", {"arac": "hafizadan_sil", "args": (" ".join(sorgu.split()),)})
        if re.search(r"\b(hakkimda|benim hakkimda) (ne|neler) (biliyorsun|hatirliyorsun|var)\b|"
                     r"\bhafizanda (ne|neler) var\b|\bhafizani goster\w*", s):
            return Niyet("unut", {"arac": "hafizami_goster", "args": ()})

        # hafızada arama (1.4.0): "kedimin adını hatırlıyor musun", "hafızanda kahve var mı"; kaydetme yok
        if re.search(r"\b(hatirliyor (mu|musun|musunuz)|hatirliyormusun|hafizanda\w*|hafizanda ne)\b", s):
            return Niyet("hafiza_ara", {"sorgu": k})
        if re.search(r"\b(neler yapabilirsin|ne yapabilirsin|ne(ler)? biliyorsun|yardim|ne ise yarars\w*|"
                     r"hangi komutlar)\b", s):
            return Niyet("yardim", {})

        # ekran kartı (NVIDIA hızlandırması) durumu: sadece söyler, indirme başlatmaz
        if re.search(r"\b(ekran kart\w*|nvidia\w*|gpu\w*|cuda)\b", s):
            return Niyet("ekran_karti", {})

        # görme: anahtarsız bakılamaz (Gemini gerekir); "sormadan bak" ayarı sesle değişmez
        if re.search(r"\bsormadan bak\w*", s):
            return Niyet("gorme_ayari", {})
        if re.search(r"\b(kamera\w*|elimde\w*|ekranda ne|ekrana bak\w*|ekranim\w* bak\w*|ekrani oku\w*|"
                     r"nasil gorunuyor\w*|beni goruyor\w*|ne goruyorsun)\b", s) \
                or re.fullmatch(r"(bu|su) ne( bu| ki)?\??", s):
            return Niyet("gorme", {})

        # yeni sürüm ("güncelleme var mı", "yeni sürüm çıktı mı")
        if re.search(r"\b(guncelleme\w*|yeni (bir )?surum\w*|son surum\w*|guncel misin)\b", s):
            return Niyet("guncelleme", {})

        # kompakt / normal görünüm
        if re.search(r"\b(kompakt|kucuk mod|kucuk pencere|mini mod)\w*", s):
            return Niyet("kompakt", {"acik": not re.search(r"\b(cik|kapat|kapa|iptal|normal)\w*", s)})
        if re.search(r"\b(kucult|kucuk yap|kenara cekil)\w*", s) and not re.search(r"\bses", s):
            return Niyet("kompakt", {"acik": True})
        if re.search(r"\b(normal mod|tam ekran mod|buyut|tam mod|genis mod|buyuk mod)\w*", s) \
                and not re.search(r"\bses", s):
            return Niyet("kompakt", {"acik": False})

        # hatırlatıcı / alarm
        if re.search(r"\b(hatirlatic|hatirlatma|alarm)\w*", s) and re.search(
                r"\b(listele|neler|ne var|hangi|goster|var mi|soyle|oku|kac tane|kurulu|kurdugum|nelerdir)\w*", s):
            return Niyet("hatirlatici_listesi", {})
        if re.search(r"\b(hatirlat|alarm|uyandir|uyar|zamanlayici|sayac|geri sayim)\w*", s):
            return self._hatirlatma(k, s, simdi)

        # notlar
        if re.search(r"\bnot(u|um|umu|lar\w*)?\b", s) and re.search(
                r"\b(oku|neler|listele|goster|soyle|ne var|var mi|neydi|nelerdi)\w*", s) \
                and not re.search(r"\bnot (al|et|tut|ekle)", s):
            m = re.search(r"\b(?:son )?(\d+) not", s)
            return Niyet("not_oku", {"adet": int(m.group(1)) if m else 3})
        if re.search(_NOT_AL, s) or re.match(r"^not\s*:", s):
            # not içeriği kullanıcının kendi cümlesi: sayıya çevrilmemiş, büyük/küçük harfi korunmuş metinden
            ko, so = _hizali(unicodedata.normalize("NFC", metin), kucuk=False)
            return Niyet("not_al", {"metin": self._not_metni(ko, so, re.search(_NOT_AL, so))})

        # birim çevirme (hesaptan ve havadan önce: "100 fahrenheit kaç derece")
        b = self._birim(s)
        if b:
            return b

        # döviz (hesaptan önce: "100 dolar kaç lira")
        if _para_bul(s) and re.search(
                r"\b(kac|ne kadar|kur\w*|fiyat\w*|olmus|oldu|para|ediyor|eder|satis|alis|bugun|simdi|nedir|"
                r"yapar|degeri|kactan)\b", s) or (re.fullmatch(r"(" + _PARA.pattern + r")\s*\??", s) and _para_bul(s)):
            d = self._doviz(s)
            if d:
                return d

        # hesap
        if re.search(r"\b(arti|eksi|carpi|bolu|kere|karekok\w*|karesi|kupu|yuzde|hesapla\w*|uzeri)\b|"
                     r"\d\s*[+*/x-]\s*\d", s):
            ifade = hesap_ifadesi(s)
            if ifade:
                return Niyet("hesap", {"ifade": ifade})

        # saat / tarih
        if re.search(r"\bsaat (kac|ne|nedir|kactir|kac oldu)\b|\bsaati (soyle|soyler|ogren|ver|sorsam)\w*|"
                     r"\bkac saat oldu\b|^saat\??$|\bsaat kac\w*", s):
            return Niyet("saat", {})
        if re.search(r"\b(tarih\w*|ayin kaci|gunlerden ne|hangi gun\w*|bugun gunlerden|bugun ne gunu|"
                     r"hangi aydayiz|hangi ay|yil kac|hangi yil\w*|bugun ayin)\b", s):
            return Niyet("tarih", {})

        # deprem
        if re.search(r"\b(deprem\w*|zelzele\w*|sarsinti\w*|sallandi\w*|yer sars\w*)", s):
            az_once = re.search(r"\b(az once|demin|simdi|biraz once|az evvel|son bir saat)\b", s)
            return Niyet("deprem", {"saat": 1 if az_once else 24})

        # hava
        if re.search(r"\b(hava\w*|yagmur\w*|kar yag\w*|kac derece|derece kac|sicaklik\w*|soguk mu|sicak mi|"
                     r"semsiye\w*|ruzgar\w*|disarisi)\b", s):
            return Niyet("hava", {"sehir": self._sehir(k), "yarin": bool(re.search(r"\byarin", s))})

        # ses
        if re.search(r"\b(ses\w*|volume)\b", s) and not re.search(r"\bsesli\b", s):
            m = re.search(r"(?:yuzde\s*)?(\d{1,3})", s)
            if m and int(m.group(1)) <= 100:
                return Niyet("ses_ayarla", {"yuzde": int(m.group(1))})
            if re.search(r"\b(sessize al|sesi (kapat|kes)|sessiz(e)? mod|sesi kapa)\w*", s):
                return Niyet("sessiz", {})
            # ses açma tuşu: Windows bununla sessizi de kaldırır (sessiz düğmesi gibi tersine çevirmez)
            if re.search(r"\b(yukselt|artir|ac biraz|biraz ac|yukari|daha yuksek|yukselsin)\w*", s):
                return Niyet("ses_yukselt", {"adim": 5})
            if re.search(r"\b(sesi (ac|geri ac)|sessizden cik|sessizi kaldir|sesi geri getir|sesi geri ac)\w*", s):
                return Niyet("ses_yukselt", {"adim": 1})
            if re.search(r"\b(kis|azalt|dusur|alcalt|asagi)\w*", s):
                return Niyet("ses_sor", {})
        if re.search(r"\b(sessize al|mute)\w*", s):
            return Niyet("sessiz", {})

        # Spotify (1.4.0 adım 12) ve Discord (adım 13): hedefli; mesaj okuma/gönderme yok
        spotify = re.search(r"\bspotify", s)
        if re.search(r"\b(ne caliyor|calan (sarki|parca)\w*|bu (sarki|parca)\w* (ne|hangisi|kimin)|"
                     r"kim (soyluyor|okuyor))\b", s):
            return Niyet("calan", {})
        if re.search(r"\bkarisik\w*", s) and re.search(r"\b(cal|ac|kapat|kapa|yap|degistir)\w*", s):
            return Niyet("spotify_ayar", {"islem": "karisik"})
        if re.search(r"\b(tekrar(i|la|layi)\w*|tekrar modu\w*|dongu\w*)\b", s) and \
                (spotify or re.search(r"\b(sarki|parca|liste|ac|kapat)\w*", s)) and not re.search(r"\bsoyle\w*", s):
            return Niyet("spotify_ayar", {"islem": "tekrar"})
        if re.search(r"\b(begen|begeni|kalp at|begenilenlere ekle)\w*", s) and \
                (spotify or re.search(r"\b(sarki|parca)\w*", s)):
            return Niyet("spotify_ayar", {"islem": "begen"})
        if spotify:
            for kalip, komut in ((r"\b(sonraki|siradaki|gec|atla)\w*", "sonraki"), (r"\b(onceki|geri)\w*", "onceki"),
                                 (r"\b(duraklat|durdur|dur)\w*", "duraklat"),
                                 (r"\b(devam|oynat|baslat|cal)\w*", "oynat")):
                if re.search(kalip, s) and not re.search(r"\b(ac|kapat)\w*$", s):
                    return Niyet("spotify_kontrol", {"komut": komut})
        discord = re.search(r"\bdiscord", s)
        if discord and re.search(r"\b(sagir\w*)", s):
            return Niyet("discord_ses", {"islem": "sagirlastir"})
        if discord and re.search(r"\b(sustur\w*|mikrofon\w*|mute)", s):
            return Niyet("discord_ses", {"islem": "sustur"})
        if discord and re.fullmatch(r"(lotus,? )?discord\S*\s+(uygulamasini |programini )?(ac|getir|goster)\w*"
                                    r"( misin)?\??", s):
            return Niyet("discord_ac", {})
        m = re.fullmatch(r"(?:lotus,? )?(?:discord\S* )?(.+?) kanal\w* (?:git|gec|ac|gir)\w*(?: misin)?\??", s)
        if m:
            bas, son = m.span(1)
            return Niyet("discord_kanal", {"ad": k[bas:son]})

        # tarayıcı (1.4.0 adım 11): güvenli kısayollar (adres niyeti anla()'nın başında, ham metinde)
        for kalip, islem in ((r"\byeni (bir )?sekme\w* (ac|olustur)\w*", "yeni_sekme"),
                             (r"\bkapat(tigim|ilan|tigim son) sekme\w* (geri )?(ac|getir)\w*", "kapatilani_ac"),
                             (r"\b(sayfa\w* )?yenile\w*$|\bsayfa\w* yenile\w*", "yenile"),
                             (r"^(sayfada )?geri (git|gel|don)\w*$|\bonceki sayfa\w*", "geri"),
                             (r"^(sayfada )?ileri (git|gel)\w*$|\bsonraki sayfa\w*", "ileri"),
                             (r"\byakinlastirma\w* (sifirla|normal)\w*", "sifirla"),
                             (r"\byakinlastir\w*", "yakinlastir"), (r"\buzaklastir\w*", "uzaklastir")):
            if re.search(kalip, s):
                return Niyet("tarayici", {"islem": islem})

        # medya
        if re.search(r"\b(sonraki|siradaki|bir sonraki|ileri sar|next)\b|\b(sarki\w*|parca\w*|video\w*) "
                     r"(gec|atla|degistir)\w*|^(gec|atla)$", s):
            return Niyet("medya", {"komut": "sonraki"})
        if re.search(r"\b(onceki|bir onceki|geri don|basa sar)\b.*(sarki|parca|video)|\bonceki (sarki|parca)", s):
            return Niyet("medya", {"komut": "onceki"})
        if re.search(r"\b(duraklat|durdur|pause|devam et\w*|oynat|calmaya devam|kaldigi yerden)\w*", s) or \
                re.search(r"\b(muzi\w*|sarki\w*|video\w*|parca\w*)\b.*\b(ac|cal|baslat|dur|kapat)\w*", s):
            if not re.search(r"\b(uygulamasi|programi)\w*", s):
                return Niyet("medya", {"komut": "oynat_duraklat"})

        # uygulama aç
        m = re.match(r"^(.+?)\s+(?:uygulamasini |programini )?(?:ac|baslat|calistir)"
                     r"(?:ar misin|ir misin|abilir misin|sana|alim|iver)?\??$", s)
        if m:
            bas, son = m.span(1)
            ad = _uygulama_adi(k[bas:son])
            if ad and not re.fullmatch(r"(ses\w*|muzi\w*|not\w*|kapi|pencere\w*|bunu|onu|su)", sade(ad)):
                return Niyet("uygulama", {"ad": ad})
        return None

    def _hatirlatma(self, k: str, s: str, simdi: datetime) -> Niyet:
        mesaj = self._hatirlatma_metni(k, s)
        tekrar = tekrar_bul(s)
        dk = goreli_dakika(s)
        mutlak_ipucu = r"\b\d{1,2}[:.]\d{2}\b|\d'\s*(?:d|t)[ae]\b|\bsaat \d"
        if dk and not re.search(mutlak_ipucu, _SURE.sub(" ", s)):
            return Niyet("hatirlatici", {"dakika": dk, "mesaj": mesaj})
        saat = mutlak_saat(s, simdi)
        gun = gun_bul(s, simdi)
        if saat is None and gun is not None and re.search(r"\bsabah\b", s):
            saat = (8, 0)  # "yarın sabah uyandır": saat söylenmedi
        if saat is None:
            return Niyet("zaman_sor", {"alarm": bool(re.search(r"\b(alarm|uyandir)", s))})
        return Niyet("alarm", {"saat": f"{saat[0]:02d}:{saat[1]:02d}", "mesaj": mesaj, "tekrar": tekrar,
                               "tarih": gun.isoformat() if gun else ""})

    @staticmethod
    def _hatirlatma_metni(k: str, s: str) -> str:
        """Komuttan zaman ve tetikleyici kelimeler çıkınca kalan: '10 dakika sonra çamaşırları asmayı hatırlat'
        -> 'çamaşırları asmayı'. Boşsa varsayılan bir ad."""
        desenler = [
            r"\b(hatirlat\w*|alarm\w*|uyandir\w*|uyar\w*|geri sayim\w*|kur\w*|zamanlayici\w*|sayac\w*|ayarla\w*|ver\w*|misin|musun)\b",
            r"\b\d+(?:[.,]\d+)?\s*(saniye|sn|dakika|dk|saat|gun)\w*(\s+(sonra|icinde|kala))?",
            r"\b(sonra|icinde|kala)\b", r"\b\d{1,2}[:.]\d{2}\b(\s*'?\w*)?", r"\bsaat\s*\d{1,2}(\.5)?('\w+)?",
            r"\b\d{1,2}(\.5)?'\w+\b", r"\b(yarin\w*|bugun|obur gun|yarindan sonra|ertesi gun|sabah|aksam\w*|gece|"
            r"ogle\w*|ogleden sonra|her gun|hafta ici|hafta sonu|her hafta|her)\b",
            r"\b(" + "|".join(_GUNLER) + r")\w*", r"\b(bana|beni|lutfen|lotus|bir|icin|diye|ki|bunu|de|da)\b",
        ]
        maske = list(s)
        for d in desenler:
            for m in re.finditer(d, s):
                for i in range(*m.span()):
                    maske[i] = "\0"
        kalan = "".join(c if maske[i] != "\0" else " " for i, c in enumerate(k[:len(s)]))
        kalan = re.sub(r"\s+", " ", kalan).strip(" ,.?!:;'")
        return kalan or "Hatırlatma"

    @staticmethod
    def _not_metni(k: str, s: str, m) -> str:
        if m:
            once, sonra = k[:m.start()].strip(), k[m.end():].strip()
            metin = sonra if len(sonra) >= len(once) else once
        else:
            metin = k.split(":", 1)[1]
        metin = re.sub(r"^(şunu|sunu|bunu|şu|su)\s+", "", metin.strip(" :,"), flags=re.IGNORECASE)
        metin = re.sub(r"\s+(diye|olarak)$", "", metin, flags=re.IGNORECASE)
        return metin.strip(" :,.")

    def _birim(self, s: str) -> Niyet | None:
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*([a-zçğıöşü°²³/]+(?: [a-zçğıöşü]+)?)\s+(?:kac|ne kadar|kac tane|"
                      r"eder|=)\s+([a-zçğıöşü°²³/]+)", s)
        if not m:
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*([a-zçğıöşü°²³/]+)\s+(?:i|ı|u|ü|yi|yı)?\s*([a-zçğıöşü°²³/]+?)"
                          r"(?:'?(?:ye|ya|e|a))\s+(?:cevir|donustur)\w*", s)
        if not m:
            return None
        kaynak, hedef = _birim_adi(m.group(2).split(" ")[0]), _birim_adi(m.group(3))
        if not kaynak or not hedef or kaynak == hedef:
            return None
        from .yetenekler import hesap
        if (hedef in hesap._SICAKLIK) != (kaynak in hesap._SICAKLIK):
            return None
        return Niyet("birim", {"deger": _sayi(m.group(1)), "kaynak": kaynak, "hedef": hedef})

    @staticmethod
    def _doviz(s: str) -> Niyet | None:
        bulunan = [(m.start(), sade(m.group(0))) for m in _para_bul(s)]
        adlar = []
        for _, kelime in bulunan:
            for anahtar in sorted({*_DOVIZ_AD, "lira", "tl"}, key=len, reverse=True):
                if kelime.startswith(anahtar):
                    adlar.append(anahtar)
                    break
        birimler = [a for a in adlar if a in _DOVIZ_AD]
        if not birimler:
            return None
        birim = _DOVIZ_AD[birimler[0]]
        hedef = "TL"
        sonra = [a for a in adlar[adlar.index(birimler[0]) + 1:]]
        if sonra:
            hedef = _HEDEF_AD.get(sonra[0], "TL")
        if hedef == birim:
            hedef = "TL"
        miktar = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:" + "|".join(_DOVIZ_AD) + r")", s)
        tur = "alış" if re.search(r"\balis\b", s) else ("efektif satış" if re.search(r"\befektif|banknot", s)
                                                         else "satış")
        return Niyet("doviz", {"birim": birim, "hedef": hedef, "tur": tur,
                               "miktar": _sayi(miktar.group(1)) if miktar else None})

    @staticmethod
    def _sehir(k: str) -> str:
        from .sorun_raporu import ILLER
        kk = sade(k)
        for il in sorted(ILLER, key=len, reverse=True):
            m = re.search(r"\b" + re.escape(sade(il)) + r"\w*", kk)
            if m:
                return il
        return ""

    # ---- çalıştırma
    def _arac(self, ad: str, *args):
        f = self.araclar.get(ad)
        if f is None:
            return Hata(YAPAMIYORUM)
        from . import dis_icerik
        return dis_icerik.ham(f(*args))  # model yok: işaretler söylenmesin

    def cevapla(self, metin: str) -> str:
        try:
            niyet = self.anla(metin)
        except Exception:  # noqa: BLE001  anlayıcıdaki bir hata konuşmayı bozmasın
            logging.exception("deneme anlayıcı")
            niyet = None
        if niyet is None:
            return self.anlasilmadi()
        try:
            return getattr(self, "_" + niyet.ad + "_cevabi")(**niyet.degerler)
        except Exception as e:  # noqa: BLE001
            logging.warning("deneme modu %s: %s: %s", niyet.ad, type(e).__name__, e)
            return "Bunu şu an yapamadım."

    def anlasilmadi(self) -> str:
        self.uyarilar += 1
        return ANAHTAR_UYARISI if self.uyarilar <= self.uyari_sayisi else YAPAMIYORUM

    # ---- cevaplar (kısa, sabit cümleler)
    def _sus_cevabi(self) -> str:
        return ""

    def _selam_cevabi(self, gece: bool) -> str:
        return "İyi geceler." if gece else "Merhaba! Deneme modundayım, saat, hava, kur, not ve hatırlatıcı gibi işleri yapabilirim."

    def _unut_cevabi(self, arac: str, args: tuple) -> str:
        from .onay import RED_MESAJI
        sonuc = self._arac(arac, *args)
        if sonuc == RED_MESAJI:
            return "Tamam, hiçbir şey silmedim."
        return str(sonuc)

    def _hafiza_ara_cevabi(self, sorgu: str) -> str:
        sonuc = self._arac("hafizada_ara", sorgu)
        satirlar = [s for s in str(sonuc).splitlines() if s.startswith("- [")]
        if isinstance(sonuc, Hata) or not satirlar:
            return "Hafızamda bununla ilgili bir şey bulamadım."
        bulunan = [re.sub(r"^- \[\w+\] | \([0-9-]*\)$", "", s) for s in satirlar[:3]]
        return "Hafızamda şunlar var: " + "; ".join(bulunan) + "."

    def _hafiza_paneli_cevabi(self) -> str:
        sonuc = self._arac("hafiza_panelini_ac")
        return "Hafıza panelini açtım." if str(sonuc) == "Hafıza paneli açıldı." else str(sonuc)

    def _hatirla_cevabi(self) -> str:
        return ("Deneme modunda hafızama bir şey kaydedemiyorum. Gemini ya da Groq anahtarı girersen söylediklerini "
                "hatırlayabilirim. Şimdilik istersen “not al” diyerek not olarak yazabilirim.")

    def _konusma_ara_cevabi(self, sorgu: str) -> str:
        sonuc = self._arac("konusma_gecmisinde_ara", sorgu)
        satirlar = [s for s in str(sonuc).splitlines() if s.startswith("[")]
        if isinstance(sonuc, Hata) or not satirlar:
            return "O zamana ait kayıtlı bir konuşma bulamadım."
        ozetler = [re.sub(r"^\[günlük özet\] (\d{4})-(\d{2})-(\d{2}): ", r"\3.\2: ", s)
                   for s in satirlar if s.startswith("[günlük özet]")]
        if ozetler:
            return "Şunları konuşmuşuz. " + " ".join(o if o.endswith(".") else o + "." for o in ozetler[:3])
        parca = [re.sub(r"^\[[^\]]*\] \S+ \S* ?", "", s) for s in satirlar[:3]]
        return "Şunları konuşmuşuz: " + "; ".join(parca) + "."

    def _tercihler_cevabi(self, hitap: bool) -> str:
        from . import unutma
        uzun = unutma.baglam["uzun"]
        tercihler = [k["bilgi"] for k in (uzun.hafiza.tercihler() if uzun is not None else [])]
        if hitap:
            ilgili = [t for t in tercihler if re.search(r"hitap|seslen|cagir|diye|ad[ıi]", sade(t))]
            if ilgili:
                return " ".join(tercih_cumlesi(t) for t in ilgili[:3])
            return "Bana nasıl hitap etmemi istediğini kaydetmedim; şimdilik adınla değil, düz konuşuyorum."
        if not tercihler:
            return "Henüz bir tercihini bilmiyorum."
        return "Bildiğim tercihlerin: " + " ".join(tercih_cumlesi(t) for t in tercihler[:5]) + (
            " Daha fazlası hafıza panelinde." if len(tercihler) > 5 else "")

    def _tesekkur_cevabi(self) -> str:
        return "Rica ederim."

    def _yardim_cevabi(self) -> str:
        return YETENEKLER

    def _kompakt_cevabi(self, acik: bool) -> str:
        self._arac("hud_gorunumu", acik)
        return "Kompakt moda geçtim." if acik else "Normal görünüme döndüm."

    def _saat_cevabi(self) -> str:
        sonuc = str(self._arac("saat_ve_tarih"))
        m = re.search(r"saat (\d{1,2}:\d{2})", sonuc)
        return f"Saat {m.group(1)}." if m else sonuc

    def _tarih_cevabi(self) -> str:
        sonuc = str(self._arac("saat_ve_tarih"))
        return "Bugün " + re.sub(r", saat \d{1,2}:\d{2}$", "", sonuc) + "."

    def _hava_cevabi(self, sehir: str, yarin: bool) -> str:
        sonuc = self._arac("hava_durumu", sehir)
        if isinstance(sonuc, Hata) or ": şu an" not in sonuc:
            return str(sonuc)
        yer, _, geri = sonuc.partition(": şu an ")
        simdi = geri.split(", nem")[0]  # "3 derece (hissedilen 1), parçalı bulutlu"
        simdi = re.sub(r" \(hissedilen [^)]*\)", "", simdi)
        cevap = f"{yer}'{bulunma_eki(yer)} şu an {simdi}."
        if yarin:
            m = re.search(r"Yarın: ([^,]+), en yüksek (-?\d+), en düşük (-?\d+) derece, yağış ihtimali yüzde (\d+)",
                          sonuc)
            if m:
                cevap += f" Yarın {m.group(1)}, en yüksek {m.group(2)}, en düşük {m.group(3)} derece."
        return cevap

    def _doviz_cevabi(self, birim: str, hedef: str, tur: str, miktar) -> str:
        sonuc = self._arac("kur_bilgisi", birim, hedef, tur)
        if isinstance(sonuc, Hata):
            return str(sonuc)
        m = re.search(r"1 (\S+) = ([\d.,]+) (\S+)", sonuc)
        if not m:
            return "Kur bilgisini alamadım."
        oran = _tr_sayi(m.group(2))
        hedef_ad = "lira" if m.group(3) in ("TRY", "TL") else m.group(3)
        kaynak = ("Merkez Bankası kuruna göre" if "TCMB" in sonuc or "Merkez Bankası (TCMB)" in sonuc
                  else "Avrupa Merkez Bankası kuruna göre" if "Avrupa" in sonuc
                  else "CoinGecko'ya göre" if "CoinGecko" in sonuc else "")
        if miktar and oran is not None:
            return (f"{_virgul(miktar)} {birim} {_virgul(miktar * oran)} {hedef_ad} ediyor"
                    + (f", {kaynak}." if kaynak else "."))
        return f"1 {birim} {m.group(2)} {hedef_ad}" + (f", {kaynak}." if kaynak else ".")

    def _ekran_karti_cevabi(self) -> str:
        return str(self._arac("ekran_karti_durumu"))

    def _gorme_cevabi(self) -> str:
        return GORME_DENEME

    def _gorme_ayari_cevabi(self) -> str:
        return GORME_AYARI

    def _guncelleme_cevabi(self) -> str:
        return str(self._arac("guncelleme_kontrol"))

    def _deprem_cevabi(self, saat: int) -> str:
        sonuc = self._arac("son_depremler", saat, 3.0)
        if isinstance(sonuc, Hata):
            return str(sonuc)
        satirlar = sonuc.splitlines()
        if len(satirlar) < 2:
            return sonuc
        ilk = re.sub(r", derinlik [^,]+", "", satirlar[1])
        m = re.match(r"\d{2}\.\d{2} (\d{2}:\d{2}) — ([\d,]+), (.*)$", ilk)
        zaman = "son bir saatte" if saat == 1 else "son 24 saatte"
        if m:
            return (f"{zaman.capitalize()} 3 ve üstü {len(satirlar) - 1} deprem var. En yenisi saat {m.group(1)}'de, "
                    f"{m.group(3)}, büyüklüğü {m.group(2)}.")
        return f"{zaman.capitalize()} {len(satirlar) - 1} deprem var. En yenisi: {ilk}."

    def _hatirlatici_cevabi(self, dakika: float, mesaj: str) -> str:
        sonuc = self._arac("hatirlatici_kur", dakika, mesaj)
        if isinstance(sonuc, Hata):
            return str(sonuc)
        if dakika < 1:
            sure = f"{round(dakika * 60)} saniye"
        elif dakika < 60 or dakika % 60:
            sure = f"{_virgul(dakika, 1)} dakika" if dakika < 60 else \
                f"{int(dakika // 60)} saat {round(dakika % 60)} dakika"
        else:
            sure = f"{int(dakika // 60)} saat"
        return f"Tamam, {sure} sonra hatırlatacağım."

    def _alarm_cevabi(self, saat: str, mesaj: str, tekrar: str, tarih: str) -> str:
        sonuc = self._arac("alarm_kur", saat, mesaj, tekrar, tarih)
        if isinstance(sonuc, Hata):
            return str(sonuc)
        m = re.search(r"kuruldu: (\d{2})\.(\d{2}) (\S+) (\d{2}:\d{2})", sonuc)
        tekrar_metni = {"her_gun": " Her gün tekrarlanacak.", "hafta_ici": " Hafta içi her gün tekrarlanacak.",
                        "hafta_sonu": " Hafta sonları tekrarlanacak.", "her_hafta": " Her hafta tekrarlanacak."}
        if not m:
            return sonuc
        gun = date(self._simdi().year, int(m.group(2)), int(m.group(1)))
        bugun = self._simdi().date()
        ne_zaman = ("bugün" if gun == bugun else "yarın" if gun == bugun + timedelta(days=1) else m.group(3))
        tur = "Alarm" if mesaj in ("Hatırlatma", "Alarm") or not mesaj else "Hatırlatma"
        return f"{tur} kuruldu: {ne_zaman} saat {m.group(4)}." + tekrar_metni.get(tekrar, "")

    def _zaman_sor_cevabi(self, alarm: bool) -> str:
        return ("Saat kaçta? Örneğin 'yarın sabah 7'de alarm kur' diyebilirsin." if alarm
                else "Ne zaman hatırlatayım? Örneğin '10 dakika sonra hatırlat' diyebilirsin.")

    def _hatirlatici_listesi_cevabi(self) -> str:
        sonuc = str(self._arac("hatirlaticilari_listele"))
        satirlar = [s for s in sonuc.splitlines() if re.match(r"\d+\.", s)]
        if not satirlar:
            return "Kurulu hatırlatıcı yok."
        ozet = "; ".join(re.sub(r"^\d+\. ", "", s) for s in satirlar[:5])
        return f"{len(satirlar)} hatırlatıcı var: {ozet}."

    def _not_al_cevabi(self, metin: str) -> str:
        if not metin:
            return "Neyi not alayım? Örneğin 'not al süt alınacak' diyebilirsin."
        sonuc = self._arac("not_al", metin)
        return str(sonuc) if isinstance(sonuc, Hata) else "Not aldım."

    def _not_oku_cevabi(self, adet: int) -> str:
        sonuc = str(self._arac("notlari_oku", max(1, min(adet, 10))))
        notlar = [re.sub(r"^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}: ", "", s) for s in sonuc.splitlines() if s.strip()]
        if not notlar or notlar == ["Hiç not yok."]:
            return "Hiç not yok."
        return ("Son notun: " if len(notlar) == 1 else "Son notların: ") + ". ".join(notlar) + "."

    def _hesap_cevabi(self, ifade: str) -> str:
        sonuc = self._arac("hesapla", ifade)
        if isinstance(sonuc, Hata):
            return str(sonuc)
        return "Sonuç " + sonuc.rsplit(" = ", 1)[-1] + "."

    def _birim_cevabi(self, deger: float, kaynak: str, hedef: str) -> str:
        sonuc = self._arac("birim_cevir", deger, kaynak, hedef)
        if isinstance(sonuc, Hata):
            return str(sonuc)
        return sonuc.replace(" = ", " eşittir ") + "."

    def _ses_ayarla_cevabi(self, yuzde: int) -> str:
        self._arac("ses_seviyesi_ayarla", yuzde)
        return f"Ses yüzde {yuzde}."

    def _sessiz_cevabi(self) -> str:
        self._arac("sessize_al")
        return "Sessize aldım."

    def _ses_yukselt_cevabi(self, adim: int) -> str:
        self._arac("sesi_yukselt", adim)
        return "Sesi açtım." if adim <= 1 else "Sesi yükselttim."

    def _ses_sor_cevabi(self) -> str:
        return "Kaça ayarlayayım? Örneğin 'sesi yüzde 30 yap' diyebilirsin."

    def _medya_cevabi(self, komut: str) -> str:
        sonuc = self._arac("medya_kontrol", komut)
        if isinstance(sonuc, Hata):
            return str(sonuc)
        return {"sonraki": "Sonrakine geçtim.", "onceki": "Öncekine döndüm."}.get(komut, "Tamam.")

    def _uygulama_cevabi(self, ad: str) -> str:
        return str(self._arac("uygulama_ac", ad))

    def _adres_cevabi(self, adres: str) -> str:
        return str(self._arac("adres_ac", adres))

    def _tarayici_cevabi(self, islem: str) -> str:
        return str(self._arac("tarayici_kisayolu", islem))

    def _cok_adimli_cevabi(self) -> str:
        return ("Çok adımlı görevler için anahtar gerekiyor; deneme modunda plan kuramıyorum. ⚙ ayarlarından Gemini "
                "anahtarı ekleyebilirsin. İstersen adımları tek tek söyle, yapabildiklerimi yaparım.")

    def _calan_cevabi(self) -> str:
        return str(self._arac("calan_sarki"))

    def _spotify_kontrol_cevabi(self, komut: str) -> str:
        return str(self._arac("spotify_kontrol", komut))

    def _spotify_ayar_cevabi(self, islem: str) -> str:
        return str(self._arac("spotify_ayar", islem))

    def _spotify_ac_cevabi(self, adres: str) -> str:
        return str(self._arac("spotify_ac", adres))

    def _discord_ac_cevabi(self) -> str:
        return str(self._arac("discord_ac"))

    def _discord_ses_cevabi(self, islem: str) -> str:
        return str(self._arac("discord_ses", islem))

    def _discord_kanal_cevabi(self, ad: str) -> str:
        return str(self._arac("discord_kanala_git", ad))


class DenemeYonlendirici:
    """Yonlendirici ile aynı arayüz (calistir, live_denenecek); hiçbir yapay zekâ servisine gitmez."""

    mod = "deneme"
    live = klasik = groq = None

    def __init__(self, araclar: list, komut_kaydi=None, simdi=None):
        self.anlayici = Anlayici({f.__name__: f for f in araclar}, simdi=simdi)
        self.komut_kaydi = komut_kaydi

    def live_denenecek(self) -> bool:
        return False

    def calistir(self, metin: str) -> Sonuc:
        if self.komut_kaydi is not None:
            self.komut_kaydi.basla()
        return Sonuc("deneme", self.anlayici.cevapla(metin))
