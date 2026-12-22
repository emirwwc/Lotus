"""Tarayıcı (1.4.0 adım 11): adres açma, sekmeye geçme, güvenli tarayıcı kısayolları.

- adres_ac: yalnız http/https. Açmadan önce link_kontrol'ün YEREL kuralları (punycode, kurum taklidi, IP, kısaltıcı,
  USOM önbelleği; ağ yok) çalışır. Şüpheliyse kartta nedenleriyle uyarılır ve onay istenir; "güvenli" denmez.
  Okunan bir dış içerikten sonra (kirli tur) her adres ⚠ ile sorulur ve kartta TAM adres (sorgu dizesi dahil) görünür:
  bir sayfadaki talimat, bilgiyi adresin içine koyup dışarı sızdırmaya çalışabilir.
- sekmeye_gec: Windows UI Automation ile (Chrome, Edge, Brave, Opera, Vivaldi). Firefox sekmeleri desteklenmiyor;
  Lotus bunu açıkça söyler. Uzaktan hata ayıklama portu KULLANILMAZ.
- tarayici_kisayolu: yalnız güvenli liste. Önce tarayıcı penceresi öne getirilir; tuştan hemen önce öndeki pencerenin
  hâlâ tarayıcı olduğu yeniden denetlenir, değilse basılmaz.
"""
import ctypes
import re
import time
import webbrowser
from ctypes import wintypes
from urllib.parse import urlsplit

import psutil

from .. import kapilar
from ..onay import RED_MESAJI, Hata

u = ctypes.windll.user32

SEMA_RED = "Güvenlik nedeniyle yalnız http ve https adreslerini açarım{ek}."
# Kısayol açılan tarayıcılar (Firefox da: kısayollar aynı). Sekmeye geçme yalnız Chromium (UI Automation).
KISAYOL_TARAYICILARI = frozenset({"chrome.exe", "msedge.exe", "brave.exe", "opera.exe", "vivaldi.exe", "firefox.exe"})

VK_CTRL, VK_SHIFT, VK_ALT = 0x11, 0x10, 0x12
# işlem -> (sanal tuşlar, kullanıcıya söylenen ad). Artı/eksi için sayısal tuş takımı: klavye düzeninden bağımsız.
KISAYOLLAR = {
    "yeni_sekme": ((VK_CTRL, 0x54), "Yeni sekme açıldı."),  # Ctrl+T
    "kapatilani_ac": ((VK_CTRL, VK_SHIFT, 0x54), "Kapatılan sekme geri açıldı."),  # Ctrl+Shift+T
    "yenile": ((0x74,), "Sayfa yenilendi."),  # F5
    "geri": ((VK_ALT, 0x25), "Geri gidildi."),  # Alt+Sol
    "ileri": ((VK_ALT, 0x27), "İleri gidildi."),  # Alt+Sağ
    "yakinlastir": ((VK_CTRL, 0x6B), "Yakınlaştırıldı."),  # Ctrl+Num+
    "uzaklastir": ((VK_CTRL, 0x6D), "Uzaklaştırıldı."),  # Ctrl+Num-
    "sifirla": ((VK_CTRL, 0x30), "Yakınlaştırma sıfırlandı."),  # Ctrl+0
}


# ---------------------------------------------------------------- adres


def adres_hazirla(adres: str) -> tuple[str | None, str | None]:
    """(açılacak adres, None) ya da (None, ret nedeni). Şemasız alan adına https:// eklenir ('youtube.com')."""
    metin = str(adres or "").strip()
    if not metin:
        return None, "Hangi adres? Örneğin youtube.com."
    if any(c.isspace() or ord(c) < 32 for c in metin):
        return None, "Adreste boşluk ya da görünmez karakter var; açmıyorum."
    m = re.match(r"^([A-Za-z][A-Za-z0-9+.\-]*):", metin)
    if m and not metin.lower().startswith(("http://", "https://")):
        sema = m.group(1).lower()
        if not re.match(r"^[a-z0-9.-]+:\d+(/|$)", metin.lower()):  # "site.com:8080" şema değil, port
            return None, SEMA_RED.format(ek=f"; '{sema}:' adreslerini açmam")
    if metin.startswith(("//", "\\\\", "/", "\\")):
        return None, SEMA_RED.format(ek="")
    if not re.match(r"(?i)^https?://", metin):
        metin = "https://" + metin
    try:
        parca = urlsplit(metin)
    except ValueError:
        return None, "Bu adresi çözemedim."
    host = parca.hostname or ""
    if not host or "\\" in parca.netloc or not re.fullmatch(r"[^\s/@]+", parca.netloc.rsplit("@", 1)[-1]):
        return None, "Bu adresi çözemedim."
    if "." not in host and host != "localhost" and not host.startswith("["):
        return None, "Bu bir internet adresine benzemiyor."
    if not kapilar.guvenli_adres_mi(metin):
        return None, SEMA_RED.format(ek="")
    return metin, None


def supheli_nedenler(adres: str) -> list:
    """link_kontrol'ün yerel kuralları + USOM önbelleği (ağa çıkmaz). Şüpheli değilse boş liste."""
    from . import link_kontrol as lk
    link = lk._ayristir(adres)
    if link is None:
        return ["Adres çözülemedi."]
    s = lk.yerel_kontrol(link)
    try:
        s.usom = lk.USOM.ara(link)  # yalnız indirilmiş liste; yoksa None
    except Exception:  # noqa: BLE001
        s.usom = None
    nedenler = [m for _, m in s.nedenler]
    if s.usom:
        nedenler.insert(0, f"Siber Güvenlik Başkanlığı (USOM) zararlı bağlantı listesinde: {s.usom}.")
    punycode = link.host != link.ascii_host or "xn--" in link.ascii_host  # tek başına da sorulur
    if s.usom or s.kisaltici or punycode or s.puan >= lk.ORTA:
        return nedenler
    return []


def _ac(adres: str) -> None:
    if not kapilar.guvenli_adres_mi(adres):  # ikinci kat: yalnız http(s) (webbrowser.open yerel yolu da açabilir)
        raise ValueError("http(s) olmayan adres")
    webbrowser.open(adres)


# ---------------------------------------------------------------- pencereler (testlerde sahtesi verilir)


def _islem_adi(h) -> str:
    try:
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        return psutil.Process(pid.value).name().lower()
    except Exception:  # noqa: BLE001
        return ""


def _on_pencere() -> int:
    return int(u.GetForegroundWindow() or 0)


def _tarayici_pencereleri() -> list:
    """Görünür tarayıcı pencereleri, en öndeki önce (Firefox dahil)."""
    bulunan = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if u.IsWindowVisible(h) and u.GetWindowTextLengthW(h) > 0 and _islem_adi(h) in KISAYOL_TARAYICILARI:
            bulunan.append(int(h))
        return True
    u.EnumWindows(cb, 0)
    return bulunan


def _tarayici_mi(h) -> bool:
    return bool(h) and _islem_adi(h) in KISAYOL_TARAYICILARI and kapilar.yasak_pencere(h) is None


def _one_getir(h) -> bool:
    from .spotify import _one_getir as getir
    return getir(h)


def _bas(tuslar: tuple) -> None:
    for vk in tuslar:
        u.keybd_event(vk, 0, 0, 0)
    for vk in reversed(tuslar):
        u.keybd_event(vk, 0, 2, 0)  # KEYEVENTF_KEYUP


def _firefox_acik() -> bool:
    try:
        return any((p.info.get("name") or "").lower() == "firefox.exe" for p in psutil.process_iter(["name"]))
    except psutil.Error:
        return False


# ---------------------------------------------------------------- araçlar


def araclar(onay=None, arayuz=None) -> list:
    def adres_ac(adres: str) -> str:
        """Bir internet adresini (http/https) varsayılan tarayıcıda açar: 'youtube.com'u aç', 'eksisozluk.com'a
        git'. file:, javascript:, data: gibi başka şemalar açılmaz. Şüpheli görünen adreste önce sorar."""
        from .. import dis_icerik
        url, neden = adres_hazirla(adres)
        if neden:
            return Hata(neden)
        nedenler = supheli_nedenler(url)
        kirli = dis_icerik.kirli()
        if nedenler or kirli:
            if onay is None:
                return Hata(dis_icerik.KIRLI_ONAYSIZ if kirli else "Bu adres şüpheli görünüyor; onay ekranı "
                            "olmadan açmıyorum.")
            satirlar = [f"Tam adres:\n{url}"]
            from . import link_kontrol as lk
            link = lk._ayristir(url)
            if link is not None and link.ascii_host != link.host:
                satirlar.append(f"Gerçek alan adı: {link.ascii_host}")
            if nedenler:
                satirlar.append("⚠ Bu adres şüpheli görünüyor:\n" + "\n".join(f"• {n}" for n in nedenler))
            if kirli:
                satirlar.append("Bu istek okunan bir içerikten sonra geldi: adresin içine bilgi konup dışarı "
                                "gönderilebilir. Adresin tamamını kontrol et.")
            if not onay.iste("Lotus bu adresi açsın mı?", "\n\n".join(satirlar)):
                return dis_icerik.KIRLI_RED if kirli else RED_MESAJI
        _ac(url)
        return "Adres tarayıcıda açıldı." + (" Kullanıcı şüpheli uyarısına rağmen açmayı onayladı; 'güvenli' deme."
                                              if nedenler else "")

    def sekmeye_gec(ad: str) -> str:
        """Tarayıcıda başlığında verilen metin geçen sekmeye geçer (Chrome, Edge, Brave, Opera, Vivaldi).
        Firefox sekmeleri desteklenmiyor."""
        from . import spotify as sp
        aranan = sp._kucuk(str(ad or "").strip())
        if not aranan:
            return Hata("Hangi sekme? Başlığından bir kelime söyle.")
        adaylar = [(b, s) for b, s in sp.tarayici_sekmeleri() if aranan in sp._kucuk(b)]
        if not adaylar:
            if _firefox_acik():
                return Hata("Firefox sekmelerine geçemiyorum; sekmeye geçme yalnız Chrome, Edge, Brave, Opera ve "
                            "Vivaldi'de çalışıyor. Firefox'ta Ctrl+Tab ile geçebilirsin.")
            return Hata(f"Başlığında '{ad}' geçen açık sekme bulamadım.")
        baslik, sekme = adaylar[0]
        h = sp._sekme_penceresi(sekme)
        if h:
            _one_getir(h)
        try:
            sp._sec(sekme)
        except Exception:  # noqa: BLE001
            return Hata("Sekmeyi buldum ama geçemedim.")
        ek = f" ({len(adaylar)} eşleşme vardı, ilkine geçtim)" if len(adaylar) > 1 else ""
        return f"'{baslik[:60]}' sekmesine geçildi{ek}."

    def tarayici_kisayolu(islem: str) -> str:
        """Tarayıcıda güvenli bir kısayol: 'yeni_sekme', 'kapatilani_ac' (kapatılan sekmeyi geri aç), 'yenile',
        'geri', 'ileri', 'yakinlastir', 'uzaklastir', 'sifirla' (yakınlaştırmayı sıfırla). Başka tuş basmaz."""
        islem = str(islem or "").strip().lower()
        if islem not in KISAYOLLAR:
            return Hata("Bu tarayıcı kısayolunu bilmiyorum. Yapabildiklerim: yeni sekme, kapatılan sekmeyi geri "
                        "açma, yenile, geri, ileri, yakınlaştır, uzaklaştır, yakınlaştırmayı sıfırla.")
        on = _on_pencere()
        h = on if _tarayici_mi(on) else next((p for p in _tarayici_pencereleri() if _tarayici_mi(p)), 0)
        if not h:
            return Hata("Açık bir tarayıcı penceresi bulamadım.")
        if h != on:
            _one_getir(h)
            time.sleep(0.05)
        if _on_pencere() != h or not _tarayici_mi(h):  # tuştan hemen önce yeniden denetim
            return Hata("Tarayıcı penceresi öne gelmedi (başka bir pencere öndeydi); tuşa basmadım.")
        tuslar, metin = KISAYOLLAR[islem]
        _bas(tuslar)
        return metin

    adres_ac.kendi_onayi = True  # kartı kendisi açar (tam adres + nedenler); dış içerik kapısı ikinci kart açmaz
    return [adres_ac, sekmeye_gec, tarayici_kisayolu]
