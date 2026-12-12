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
# Cümlecik sınırı. "4111.1111" içindeki nokta sınır değil; ":" de değil ("şifrem: kedi" -> değer gizlensin).
_SINIR = re.compile(r"[,;!?\n]|\.(?=\s|$)")


def hassas_maskele(metin: str) -> str:
    """Metindeki hassas PARÇALARI '[gizlendi]' ile değiştirir, cümlenin geri kalanını korur (konuşma kayıtları için).
    - 11+ haneli sayı (TC kimlik, kart, telefon) ve TR IBAN: sadece sayının kendisi.
    - Şifre/parola/PIN/IBAN gibi bir kelime geçiyorsa, o cümlecikte kelimeden sonrası: rakam içeren sözcük varsa
      sonuncusuna kadar ("şifrem 4821 olsun" -> "olsun" kalır), yoksa cümleciğin sonuna kadar ("parolam kedi").
      Kelimeden ÖNCEKİ rakamlı sözcükler de gizlenir ("4821 benim şifrem"). Kelimenin kendisi kalır."""
    metin = unicodedata.normalize("NFC", metin)
    sade = "".join((tr_sade(c) or " ")[0] for c in metin)  # metinle aynı uzunlukta: konumlar birebir eşleşir
    araliklar = [e.span() for e in _RAKAM_DIZISI.finditer(sade) if len(re.sub(r"\D", "", e.group())) >= 11]
    araliklar += [e.span() for e in _IBAN_TAM.finditer(sade)]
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
    if tur == "takilma":
        return ("[Sistem] Kullanıcı bir şey sormadı; sen kendiliğinden konuşuyorsun. Durum: " + ayrinti
                + " Kişiliğine uygun, en fazla iki cümle söyle; ısrarcı olma.")
    return None
