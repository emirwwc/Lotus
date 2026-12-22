"""Discord (1.4.0 adım 13): aç, sustur/sağırlaştır, kayıtlı kanala git. Mesaj OKUMA ve GÖNDERME YOK.

- Discord'un pencere metni, başlığı ve mesajları hiçbir şekilde okunmaz: UI Automation yok, ekran/pano okuması yok.
  Pencere yalnız işlem adıyla bulunur (lotus/yetenekler/odak.py). Bunu tests/test_discord.py kaynak taramasıyla denetler.
- Sustur/sağırlaştır Discord'un kendi kısayollarıdır (Ctrl+Shift+M / Ctrl+Shift+D). Discord öne getirilir, tuştan hemen
  önce öndeki pencere yeniden denetlenir, sonra önceki pencereye dönülür. Lotus durumu görmediği için "değiştirdim" der.
- Kanal kısayolları yalnız ⚙ › Genel › Discord kanalları'ndan kaydedilir (sesle eklenmez). Linkten yalnız rakamdan
  oluşan kimliklerle discord://-/channels/<sunucu>/<kanal> üretilir.
"""
import os
import re
import urllib.parse

from ..onay import Hata
from . import odak

ISLEMLER = frozenset({"discord.exe", "discordptb.exe", "discordcanary.exe"})
TUSLAR = {"sustur": (odak.VK_CTRL, odak.VK_SHIFT, 0x4D), "sagirlastir": (odak.VK_CTRL, odak.VK_SHIFT, 0x44)}
AYAR = "discord_kanallari"
EN_COK = 30
_KIMLIK = r"[0-9]{15,21}"  # yalnız ASCII rakam (\d tam genişlikli rakamları da alır)
_ADRES = re.compile(rf"discord://-/channels/({_KIMLIK})/({_KIMLIK})")
_ACIK = "discord://-/channels/@me"
_HOSTLAR = {"discord.com", "www.discord.com", "ptb.discord.com", "canary.discord.com", "discordapp.com",
            "www.discordapp.com"}


def kanal_adresi(link: str) -> tuple[str | None, str | None]:
    """https://discord.com/channels/<sunucu>/<kanal> -> (discord://-/channels/<sunucu>/<kanal>, None) ya da (None, neden).
    Yalnız rakamdan oluşan kimlikler; özel mesaj (@me), mesaj linki ve başka adresler kabul edilmez."""
    metin = str(link or "").strip()
    if _ADRES.fullmatch(metin):
        return metin, None
    try:
        parca = urllib.parse.urlsplit(metin)
    except ValueError:
        parca = None
    if parca is None or parca.scheme.lower() != "https" or (parca.hostname or "").lower() not in _HOSTLAR \
            or parca.username or parca.port:
        return None, "Bu bir Discord kanal linki değil (https://discord.com/channels/… olmalı)."
    yol = [p for p in parca.path.split("/") if p]
    if len(yol) != 3 or yol[0] != "channels" or not all(re.fullmatch(_KIMLIK, p) for p in yol[1:]):
        return None, ("Linkte sunucu ve kanal kimliği olmalı, yalnız rakamlar (Discord'da kanala sağ tık › "
                      "Bağlantıyı Kopyala). Özel mesaj ve mesaj linkleri kabul edilmez.")
    return f"discord://-/channels/{yol[1]}/{yol[2]}", None


def _ac(uri: str) -> None:
    if uri != _ACIK and not _ADRES.fullmatch(str(uri)):  # ikinci kat: başka hiçbir adres açılmaz
        raise ValueError("Discord kanal adresi değil")
    os.startfile(uri)


def _protokol_var() -> bool:
    from .vscode import protokol_kayitli
    return protokol_kayitli("discord")


EKRAN_NOTU = "Ekranda Discord açık; mesajlar da görüntüye girecek."


def ekranda_mi() -> bool:
    """Ekranda (simge durumunda olmayan) bir Discord penceresi var mı? Yalnız işlem adıyla; başlık okunmaz."""
    try:
        return any(not odak.u.IsIconic(h) for h in odak.uygulama_pencereleri(ISLEMLER))
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- ⚙ kayıtları (veri/hud.json)


def _sade(metin: str) -> str:
    from ..yardimci import tr_sade
    return " ".join(tr_sade(str(metin)).lower().replace("#", " ").split())


def kanallar() -> list:
    from ..arayuz import hud_ayarlari
    sonuc = []
    for k in hud_ayarlari().get(AYAR) or []:
        if isinstance(k, dict) and str(k.get("ad", "")).strip() and _ADRES.fullmatch(str(k.get("adres", ""))):
            sonuc.append({"ad": str(k["ad"]).strip(), "adres": str(k["adres"])})
    return sonuc


def kanal_ekle(ad: str, link: str) -> tuple[bool, str]:
    from ..arayuz import hud_ayari_yaz
    ad = " ".join(str(ad or "").split())
    if not ad or len(ad) > 40:
        return False, "Kısayola 1-40 karakterlik bir ad ver (ör. 'oyun', 'ders')."
    adres, neden = kanal_adresi(link)
    if neden:
        return False, neden
    mevcut = [k for k in kanallar() if _sade(k["ad"]) != _sade(ad)]
    if len(mevcut) >= EN_COK:
        return False, f"En çok {EN_COK} kanal kaydedilebilir."
    hud_ayari_yaz(AYAR, mevcut + [{"ad": ad, "adres": adres}])
    return True, "Kanal kaydedildi."


def kanal_sil(ad: str) -> tuple[bool, str]:
    from ..arayuz import hud_ayari_yaz
    mevcut = kanallar()
    kalan = [k for k in mevcut if k["ad"] != str(ad)]
    if len(kalan) == len(mevcut):
        return False, "Bu kanal listede yok."
    hud_ayari_yaz(AYAR, kalan)
    return True, "Kanal listeden çıkarıldı."


def _kanal_bul(ad: str):
    aranan = _sade(re.sub(r"(?i)\s*kanal\w*$", "", str(ad or "")))
    liste = kanallar()
    tam = [k for k in liste if _sade(k["ad"]) == aranan]
    return tam or [k for k in liste if aranan and aranan in _sade(k["ad"])]


# ---------------------------------------------------------------- araçlar


def araclar() -> list:
    def discord_ac() -> str:
        """Discord uygulamasını açar ya da öne getirir. Mesaj okuyamaz ve gönderemez."""
        pencereler = odak.uygulama_pencereleri(ISLEMLER)
        if pencereler:
            odak.one_getir(pencereler[0])
            return "Discord öne getirildi."
        if not _protokol_var():
            return Hata("Discord kurulu görünmüyor (bu bilgisayarda 'discord:' bağlantı türü kayıtlı değil).")
        try:
            _ac(_ACIK)
        except OSError:
            return Hata("Discord açılamadı.")
        return "Discord açılıyor."

    def discord_ses(islem: str) -> str:
        """Discord'da mikrofonu susturmayı ('sustur') ya da sağırlaştırmayı ('sagirlastir') aç/kapa yapar
        (Discord'un Ctrl+Shift+M / Ctrl+Shift+D kısayolları). Lotus durumu göremez: 'değiştirdim' de, 'kapattım' deme."""
        k = str(islem or "").strip().lower()
        if k not in TUSLAR:
            return Hata("İşlem 'sustur' ya da 'sagirlastir' olmalı.")
        sonuc = odak.kisayol(ISLEMLER, TUSLAR[k])
        if sonuc == odak.YOK:
            return Hata("Discord penceresi görünmüyor (kapalı ya da tepside); önce 'Discord'u aç' de.")
        if sonuc == odak.ONDE_DEGIL:
            return Hata("Discord penceresi öne gelmedi (başka bir pencere öndeydi); tuşa basmadım.")
        ad = "Mikrofon susturmasını" if k == "sustur" else "Sağırlaştırmayı"
        return f"{ad} değiştirdim. Durumu göremiyorum; 'açtım/kapattım' deme."

    def discord_kanala_git(ad: str) -> str:
        """⚙'de kaydedilmiş bir Discord kanal kısayoluna gider ('oyun kanalına git'). Kanal sesle kaydedilemez:
        kayıt yoksa kullanıcıya ⚙ › Genel › Discord kanalları'nı söyle. Mesaj okumaz, göndermez."""
        bulunan = _kanal_bul(ad)
        if not bulunan:
            adlar = ", ".join(k["ad"] for k in kanallar()[:10])
            return Hata(f"'{ad}' adında kayıtlı Discord kanalı yok." + (f" Kayıtlılar: {adlar}." if adlar else "")
                        + " Kanalları ⚙ › Genel › Discord kanalları'ndan ekleyebilirsin.")
        if len(bulunan) > 1:
            return Hata("Birden çok kanal eşleşti: " + ", ".join(k["ad"] for k in bulunan[:5]) + ". Hangisi?")
        if not _protokol_var():
            return Hata("Discord kurulu görünmüyor (bu bilgisayarda 'discord:' bağlantı türü kayıtlı değil).")
        try:
            _ac(bulunan[0]["adres"])
        except OSError:
            return Hata("Discord açılamadı.")
        return f"Discord'da '{bulunan[0]['ad']}' kanalı açılıyor."

    return [discord_ac, discord_ses, discord_kanala_git]
