"""Küçük ortak yardımcılar."""
import re
import unicodedata

KAPANIS = ("kendini kapat", "kapan lotus", "sistemi kapat", "çıkış yap")

_SADE = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def tr_kucuk(metin: str) -> str:
    """Türkçe küçük harf. Python'un lower()'ı 'İ'yi 'i̇' (i + birleşik nokta), 'I'yı 'i' yapar; burada 'İ'→'i',
    'I'→'ı' olur. Önce NFC: ayrık yazılmış 'İ' (I + birleşik nokta) da tek harfe dönsün."""
    return unicodedata.normalize("NFC", metin).replace("İ", "i").replace("I", "ı").lower()


def tr_sade(metin: str) -> str:
    """Türkçe küçük harf + aksansız (ş→s, ı→i, ğ→g, ü→u, ö→o, ç→c): yazım farklarına dayanıklı karşılaştırma için.
    'ŞİFRE', 'ŞIFRE', 'SIFRE', 'şifre' hepsi 'sifre' olur."""
    return tr_kucuk(metin).translate(_SADE).replace("̇", "")


def kapanis_mi(metin: str) -> bool:
    m = tr_kucuk(metin)
    return any(k in m for k in KAPANIS)


# ---- Hafızaya hiç yazılmaması gereken bilgiler (kod düzeyinde süzgeç; modelin talimata uymasına güvenilmez).
# Bilerek geniş tutuldu: gereksiz yere bir bilgiyi elemek, bir şifreyi hafızaya yazmaktan iyidir.
_HASSAS_KELIME = re.compile(
    r"sifre|parola|password|passw|passcode|\bpin\w{0,4}\b|\biban|\bcvv|\bcvc|guvenlik kodu"
    r"|kimlik\s*n|\btckn\b|\btc\s*no|kart\s*numara|hesap\s*numara")
_RAKAM_DIZISI = re.compile(r"\d(?:[\s.\-/]?\d)+")  # "4111 1111-1111.1111" gibi ayraçlı yazılmışları da birleştirir
_IBAN = re.compile(r"\btr\s*\d{2}")


def hassas_bilgi_mi(metin: str) -> bool:
    """Şifre/parola/PIN geçen, 11+ haneli sayı (TC kimlik no, kart no, telefon...) ya da TR IBAN içeren metin."""
    m = tr_sade(metin)
    if _HASSAS_KELIME.search(m) or _IBAN.search(m):
        return True
    return any(len(re.sub(r"\D", "", d)) >= 11 for d in _RAKAM_DIZISI.findall(m))


MASKE = "[gizlendi]"
_IBAN_TAM = re.compile(r"\btr\s*\d{2}(?:[\s.\-]?\d)*")
_EPOSTA = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]*\w")
# Cep telefonu (10 hane, 5 ile başlar; başında 0, +90 ya da 90 olabilir): "532 111 22 33", "0 (532) 111-22-33"
_CEP = re.compile(r"(?<![\d+])(?:\+?90[\s.\-]?)?(?:0[\s.\-]?)?\(?5\d{2}\)?[\s.\-]?\d{3}[\s.\-]?\d{2}[\s.\-]?\d{2}(?!\d)")
HASSAS_KAYIT_RED = ("Bu {ne} hassas bilgi içerdiği için (şifre/PIN, kimlik ya da kart numarası, IBAN) güvenlik "
                    "nedeniyle kaydedilmedi. Böyle bilgileri bir şifre yöneticisinde saklamanı öneririm.")
# Cümlecik sınırı. "4111.1111" içindeki nokta sınır değil; ":" de değil ("şifrem: kedi" -> değer gizlensin).
_SINIR = re.compile(r"[,;!?\n]|\.(?=\s|$)")


# ---- Not / yapılacak / hatırlatıcı / alarm için DAR süzgeç (hassas_bilgi_mi'den bilerek dar).
# Notta telefon, e-posta, kargo/fatura numarası, "şifremi değiştir" gibi sırsız cümleler kalabilmeli; yalnız
# gerçek bir sır (şifre DEĞERİ, geçerli TC kimlik no, Luhn'dan geçen kart no, TR IBAN) reddedilir.
_SIFRE_KELIME = re.compile(r"^(?:sifre(?!l|siz)|parola|password|passwd|passcode|pin(?=$|['’]|\w{0,4}$))[\w'’]*$")
_SIFRE_ARA = {"kodu", "kodum", "kod", "kodun", "kodunu", "kodumu", "no", "numarasi", "numaram", "numarami", "de", "da",
              "ise", "olarak", "su", "sudur", "is", "benim"}
# Değer sayılmayan sözcük başları: fiiller ve sıradan sözcükler ("şifremi değiştir", "PIN kodunu yenile").
_SIFRE_DEGER_DEGIL = ("degis", "yenile", "unut", "sifirla", "gir", "ogren", "sor", "kontrol", "guncelle", "olustur",
                      "koy", "ayarla", "kaydet", "paylas", "gonder", "hatirla", "bul", "iste", "ver", "yaz", "sakla",
                      "kur", "kaldir", "ac", "kapat", "lazim", "gerek", "ne", "kac", "yok", "var", "sec", "al", "at",
                      "zayif", "guclu", "hatali", "yanlis", "dogru", "icin", "ile", "gibi", "mi", "mu", "bil", "tut",
                      "dene", "sifre", "parola", "pin", "yeni", "eski", "wifi", "banka", "telefon", "e-posta")
_SURE = {"gun", "gunde", "saat", "saatte", "dakika", "hafta", "haftada", "ay", "ayda", "yil", "kere", "defa", "kez"}
_TC_IBAN = re.compile(r"\btr\s*(\d(?:[\s.\-]?\d)*)")


def _tc_gecerli(r: str) -> bool:
    if len(r) != 11 or r[0] == "0":
        return False
    d = [int(c) for c in r]
    return (sum(d[0:9:2]) * 7 - sum(d[1:8:2])) % 10 == d[9] and sum(d[:10]) % 10 == d[10]


def _luhn_gecerli(r: str) -> bool:
    if not 13 <= len(r) <= 19:
        return False
    t = 0
    for i, c in enumerate(reversed(r)):
        x = int(c) * (2 if i % 2 else 1)
        t += x - 9 if x > 9 else x
    return t % 10 == 0


def _sifre_degeri_var(cumle: str) -> bool:
    """Cümlecikte şifre/parola/PIN kelimesinden sonra bir DEĞER geliyor mu ("şifrem 4821", "parolam: kedi123")?"""
    toks = re.findall(r"[:=]|[^\s:=]+", cumle)
    for i, tok in enumerate(toks):
        if not _SIFRE_KELIME.match(tok):
            continue
        belirtme = bool(re.search(r"(?:[^e]i|ni|nu|mi|mu)$", tok)) and tok not in ("sifresi", "parolasi")
        j, ayrac = i + 1, False
        while j < len(toks) and (toks[j] in (":", "=") or toks[j] in _SIFRE_ARA):
            ayrac = ayrac or toks[j] in (":", "=")
            belirtme = belirtme or toks[j] in ("kodunu", "kodumu", "numarami")
            j += 1
        if j >= len(toks):
            continue
        t = toks[j].strip("\"'“”.")
        if not t:
            continue
        if any(c.isdigit() for c in t):
            if re.fullmatch(r"\d+(?:['’](?:d|t)[ae]n?)?", t) and (
                    "'" in t or "’" in t or (j + 1 < len(toks) and toks[j + 1] in _SURE)):
                continue  # "şifremi 3 gün sonra değiştir", "PIN'i 9'da yenile": süre/saat, değer değil
            return True
        if t.startswith(_SIFRE_DEGER_DEGIL):
            continue
        if ayrac:  # "parolam: kedi"
            return True
        if not belirtme and (j + 1 == len(toks) or toks[j + 1] in ("olsun", "oldu", "idi", "imis", "dir")):
            return True  # "parolam kedi", "wifi şifresi elmaarmut olsun"
    return False


def kayit_siri_mi(metin: str) -> bool:
    """Not/yapılacak/hatırlatıcı/alarm metni kaydedilmemesi gereken bir sır içeriyor mu? (dar süzgeç)
    - Şifre/parola/PIN kelimesinin ardından bir değer ("şifrem 4821"; "şifremi değiştir" değil),
    - geçerli TC kimlik no (resmi kontrol haneleri), Luhn'dan geçen 13-19 haneli kart no, TR IBAN (TR + 24 hane).
    Telefon, e-posta ve sıradan uzun numaralar (kargo, fatura) reddedilmez."""
    m = tr_sade(unicodedata.normalize("NFC", metin))
    for e in _TC_IBAN.finditer(m):
        if len(re.sub(r"\D", "", e.group(1))) == 24:
            return True
    for d in _RAKAM_DIZISI.findall(m):
        r = re.sub(r"\D", "", d)
        if _tc_gecerli(r) or _luhn_gecerli(r):
            return True
    return any(_sifre_degeri_var(c) for c in _SINIR.split(m))


def hassas_maskele(metin: str) -> str:
    """Metindeki hassas PARÇALARI '[gizlendi]' ile değiştirir, cümlenin geri kalanını korur (konuşma kayıtları için).
    - 11+ haneli sayı (TC kimlik, kart, telefon) ve TR IBAN: sadece sayının kendisi.
    - E-posta adresi ve 10 haneli cep telefonu ("532 111 22 33"): sadece kendisi.
    - Şifre/parola/PIN/IBAN gibi bir kelime geçiyorsa, o cümlecikte kelimeden sonrası: rakam içeren sözcük varsa
      sonuncusuna kadar ("şifrem 4821 olsun" -> "olsun" kalır), yoksa cümleciğin sonuna kadar ("parolam kedi").
      Kelimeden ÖNCEKİ rakamlı sözcükler de gizlenir ("4821 benim şifrem"). Kelimenin kendisi kalır."""
    metin = unicodedata.normalize("NFC", metin)
    sade = "".join((tr_sade(c) or " ")[0] for c in metin)  # metinle aynı uzunlukta: konumlar birebir eşleşir
    araliklar = [e.span() for e in _RAKAM_DIZISI.finditer(sade) if len(re.sub(r"\D", "", e.group())) >= 11]
    araliklar += [e.span() for e in _IBAN_TAM.finditer(sade)]
    araliklar += [e.span() for e in _EPOSTA.finditer(sade)] + [e.span() for e in _CEP.finditer(sade)]
    for e in _HASSAS_KELIME.finditer(sade):
        bas, son = e.start(), e.end()
        while bas > 0 and sade[bas - 1].isalnum():
            bas -= 1
        while son < len(sade) and (sade[son].isalnum() or sade[son] in "'’"):
            son += 1
        onceki = max((s.end() for s in _SINIR.finditer(sade, 0, bas)), default=0)
        sonraki = _SINIR.search(sade, son)
        bitis = sonraki.start() if sonraki else len(sade)
        sozcukler = list(re.finditer(r"[^\s:=]+", sade[son:bitis]))
        if sozcukler:
            rakamli = [s for s in sozcukler if re.search(r"\d", s.group())]
            araliklar.append((son + sozcukler[0].start(), son + (rakamli or sozcukler)[-1].end()))
        araliklar += [(onceki + t.start(), onceki + t.end()) for t in re.finditer(r"\S*\d\S*", sade[onceki:bas])]
    if not araliklar:
        return metin
    birlesik = []
    for a, b in sorted(araliklar):
        if birlesik and a <= birlesik[-1][1]:
            birlesik[-1][1] = max(birlesik[-1][1], b)
        else:
            birlesik.append([a, b])
    for a, b in reversed(birlesik):
        metin = metin[:a] + MASKE + metin[b:]
    return metin


def hassas_cumleleri_cikar(metin: str) -> str:
    """Metinden hassas bilgi içeren cümleleri atar (günlük özetler için)."""
    cumleler = re.split(r"(?<=[.!?])\s+", metin.strip())
    return " ".join(c for c in cumleler if c and not hassas_bilgi_mi(c))


def sistem_mesaji(olay: tuple):
    """Kuyruktaki olayı (tür, ayrıntı) Gemini'ye gidecek [Sistem] metnine çevirir; karşılığı yoksa None."""
    if len(olay) < 2:
        return None
    tur, ayrinti = olay[0], olay[1]
    if tur == "hatirlatma":
        return f"[Sistem] Hatırlatma zamanı geldi. Kullanıcıya kısaca şunu hatırlat: {ayrinti}"
    if tur == "deprem":
        return ("[Sistem] Deprem bilgisi geldi (kullanıcı bir şey sormadı, sen bildiriyorsun): " + ayrinti
                + " Bunu kullanıcıya sakin, kısa (en fazla iki cümle) ve panik yaratmayan bir dille söyle. "
                "Kişilik modun ne olursa olsun şaka ya da espri yapma, abartma; hasar, artçı ya da yeni deprem "
                "tahmini yapma. Bilgide «Kandilli'ye göre» gibi bir kaynak yazıyorsa onu da söyle. "
                "Gerekirse resmî açıklamaları AFAD'dan takip etmesini söyle.")
    if tur == "gorev":
        return "[Sistem] Kullanıcının onayladığı çok adımlı görev bitti (sen başlatmıştın). " + str(ayrinti)
    if tur == "takilma":
        return ("[Sistem] Kullanıcı bir şey sormadı; sen kendiliğinden konuşuyorsun. Durum: " + ayrinti
                + " Kişiliğine uygun, en fazla iki cümle söyle; ısrarcı olma.")
    return None
