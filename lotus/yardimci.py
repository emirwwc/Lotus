"""Küçük ortak yardımcılar."""

KAPANIS = ("kendini kapat", "kapan lotus", "sistemi kapat", "çıkış yap")


def kapanis_mi(metin: str) -> bool:
    m = metin.lower()
    return any(k in m for k in KAPANIS)


def sistem_mesaji(olay: tuple):
    """Kuyruktaki olayı (tür, ayrıntı) Gemini'ye gidecek [Sistem] metnine çevirir; karşılığı yoksa None."""
    if len(olay) < 2:
        return None
    tur, ayrinti = olay[0], olay[1]
    if tur == "hatirlatma":
        return f"[Sistem] Hatırlatma zamanı geldi. Kullanıcıya kısaca şunu hatırlat: {ayrinti}"
    if tur == "takilma":
        return ("[Sistem] Kullanıcı bir şey sormadı; sen kendiliğinden konuşuyorsun. Durum: " + ayrinti
                + " Kişiliğine uygun, en fazla iki cümle söyle; ısrarcı olma.")
    return None
