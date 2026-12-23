"""Çok adımlı görev (1.4.0 adım 15): gorev_calistir(baslik, adimlar).

- Yalnız eylem araçları (IZINLI). Okuma araçları, klavye (yazi_yaz/tus_bas), hafıza silme, kabuk ve gorev_calistir'ın
  kendisi yasak; listede olmayan bir araç varsa plan baştan reddedilir. En fazla 8 adım.
- Ön denetim (kuru çalıştırma): onaydan ÖNCE her adım doğrulanır (yol kuralı, kaynak var mı, açma kapısı, adres
  güvenliği). Toplu dosya adımlarında küme bu anda çözülür (joker * ? dahil) ve kartta sayı + ilk adlarla görünür;
  çalıştırırken küme değiştiyse o adımda durulur.
- Tek onay: plan kartı onaylanınca adımların kendi kartları açılmaz. Bunun için ortak Onay değiştirilmez: plan için
  araçların AYRI örnekleri kurulur ve onlara yalnız bu planın yürütücüsü bir adımı çalıştırırken "evet" diyen
  PlanOnayi verilir. Bu örnekler modele verilmez; plan sabittir (yürütme sırasında değiştirilemez).
- Yürütme arka planda: araç onaydan hemen sonra "başladı" döner (Live'ın araç yanıtı uzun süre beklemesin), bitince
  özet [Sistem] mesajıyla gelir. HUD'da "Adım 3/6: …" + Durdur; "dur" ve Ctrl+Alt+L adımlar arasında keser.
  Adım başına ADIM_SURESI, toplam TOPLAM_SURE. Kendiliğinden yeniden deneme yok; ilk hatada durulur.
- Dosya adımları tek grup kimliğiyle geri al günlüğüne yazılır: geri_al(<grup>) hepsini geri alır.
- Log: yalnız araç adları, adım sayısı ve sonuç (argüman, yol, dosya adı yok).
"""
import inspect
import json
import logging
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import dis_icerik, dosya_islemleri, kapilar, yollar
from .onay import RED_MESAJI, Hata, tikla_iste

log = logging.getLogger("lotus.gorev")
log.setLevel(logging.INFO)

EN_COK_ADIM = 8
ADIM_SURESI = 60.0
TOPLAM_SURE = 180.0
KART_ILK = 5  # toplu dosya adımında kartta gösterilen ilk ad sayısı

# araç -> kartta görünen kısa açıklama
IZINLI = {
    "dosya_tasi": "Dosyaları taşı", "dosya_kopyala": "Dosyaları kopyala", "yeniden_adlandir": "Yeniden adlandır",
    "klasor_olustur": "Klasör oluştur", "geri_donusum_kutusuna_at": "Geri Dönüşüm Kutusu'na at",
    "klasor_ac": "Klasörü aç", "uygulama_ac": "Uygulamayı aç", "adres_ac": "Adresi aç", "vscode_ac": "VS Code'da aç",
    "spotify_kontrol": "Spotify'ı kontrol et", "spotify_ayar": "Spotify ayarı", "spotify_ac": "Spotify'da aç",
    "spotify_ara": "Spotify'da ara", "discord_ac": "Discord'u aç", "discord_ses": "Discord ses kısayolu",
    "discord_kanala_git": "Discord kanalına git", "ses_seviyesi_ayarla": "Ses seviyesini ayarla",
    "sessize_al": "Sesi kapat", "sesi_yukselt": "Sesi yükselt", "medya_kontrol": "Medyayı kontrol et",
    "not_al": "Not al", "hatirlatici_kur": "Hatırlatıcı kur", "alarm_kur": "Alarm kur",
}
# plan için yeniden kurulmayan (onay kullanmayan) araçlar: main.py bunların ham hâlini verir
ORTAK_ARACLAR = ("klasor_ac", "uygulama_ac", "ses_seviyesi_ayarla", "sessize_al", "sesi_yukselt", "medya_kontrol",
                 "not_al", "hatirlatici_kur", "alarm_kur")
DOSYA_ADIMLARI = {"dosya_tasi", "dosya_kopyala", "yeniden_adlandir", "klasor_olustur", "geri_donusum_kutusuna_at"}
OKUMA = {"dosya_oku", "pano_oku", "ekrana_bak", "kamerayla_bak", "internette_ara", "klasor_listele", "dosya_ara",
         "bilgisayari_tani", "hafizada_ara", "hafizami_goster", "sekmeleri_listele", "calan_sarki", "notlari_oku",
         "hatirlaticilari_listele", "yapilacaklari_listele", "pencereleri_listele", "konusmalarda_ara",
         "link_kontrol_et", "ekrandaki_mesaji_kontrol_et", "hava_durumu", "saat_ve_tarih"}
KLAVYE = {"yazi_yaz", "tus_bas", "tarayici_kisayolu", "pano_yaz"}
HAFIZA_SILME = {"her_seyi_unut", "hafizadan_sil", "son_soyledigimi_unut", "not_sil", "hatirlatici_sil"}
YASAK_NEDEN = (
    (OKUMA, "okuma aracı: çıktısı planı değiştiremez, içerik sızabilir"),
    (KLAVYE, "klavye/pano aracı planda kullanılamaz"),
    (HAFIZA_SILME, "silme/unutma aracı planda kullanılamaz"),
    ({"gorev_calistir"}, "görev içinde görev olmaz"),
)
JOKER = re.compile(r"[*?]")


class PlanOnayi:
    """Onaylanmış bir planın adımlarına verilen onay nesnesi. Kart açmaz: yalnız yürütücü bir adımı çalıştırırken
    True, başka her an False. Bu nesneyi alan araç örnekleri yalnız bu planın yürütücüsünde bulunur."""

    def __init__(self):
        self.etkin = False
        self.secimler: set = set()

    def iste(self, baslik, ayrinti, *a, **k) -> bool:
        self.secimler = set()  # seçenekli kartlarda hiçbir seçenek işaretlenmemiş sayılır
        return self.etkin is True


@dataclass
class Adim:
    no: int
    arac: str
    argumanlar: dict
    aciklama: str
    durum: str = "✓"            # ✓ / ⚠ / ✗
    notlar: list = field(default_factory=list)
    etki: dict = field(default_factory=dict)
    kume: list | None = None    # toplu dosya adımı: [(yol, imza)]
    jokerler: list = field(default_factory=list)  # [(desen, [yollar])]
    kimlikli: frozenset = frozenset()  # önceki dosya adımlarının değiştireceği yollar: imza yerine kimlik
    atla: bool = False          # klasor_olustur: klasör zaten var, yeniden oluşturulmaz ("X (2)" kalmasın)


# ---------------------------------------------------------------- ayrıştırma


def ayristir(adimlar) -> tuple[list | None, str | None]:
    """[Adim] ya da (None, ret nedeni). Her öğe JSON metni ya da sözlük: {arac, argumanlar, aciklama}."""
    if isinstance(adimlar, str):
        try:
            adimlar = json.loads(adimlar)
        except ValueError:
            return None, "Adımlar okunamadı (JSON dizisi olmalı)."
    if not isinstance(adimlar, (list, tuple)) or not adimlar:
        return None, "Plan boş."
    if len(adimlar) > EN_COK_ADIM:
        return None, f"Bir plan en fazla {EN_COK_ADIM} adım olabilir ({len(adimlar)} adım verildi). Planı böl."
    sonuc = []
    for i, ham in enumerate(adimlar, 1):
        if isinstance(ham, str):
            try:
                ham = json.loads(ham)
            except ValueError:
                return None, f"Adım {i} okunamadı (JSON nesnesi olmalı)."
        if not isinstance(ham, dict) or set(ham) - {"arac", "argumanlar", "aciklama"}:
            return None, f"Adım {i}: yalnız 'arac', 'argumanlar' ve 'aciklama' alanları olabilir."
        arac = str(ham.get("arac") or "").strip()
        argumanlar = ham.get("argumanlar") or {}
        if not isinstance(argumanlar, dict) or not all(isinstance(k, str) for k in argumanlar):
            return None, f"Adım {i}: argumanlar bir nesne olmalı."
        if arac not in IZINLI:
            neden = next((n for kume, n in YASAK_NEDEN if arac in kume), "izin listesinde yok")
            return None, (f"Plan reddedildi: adım {i}'deki '{arac or '?'}' aracı çok adımlı görevde kullanılamaz "
                          f"({neden}). İzinli araçlar: {', '.join(sorted(IZINLI))}.")
        sonuc.append(Adim(i, arac, dict(argumanlar), str(ham.get("aciklama") or IZINLI[arac]).strip()[:120]))
    return sonuc, None


def _imza_uyar(f, a: dict) -> str | None:
    try:
        imza = inspect.signature(f)
    except (TypeError, ValueError):
        return None
    adlar = set(imza.parameters)
    fazla = set(a) - adlar
    if fazla:
        return f"bilinmeyen argüman: {', '.join(sorted(fazla))}"
    eksik = [p.name for p in imza.parameters.values() if p.default is inspect.Parameter.empty and p.name not in a]
    return f"eksik argüman: {', '.join(eksik)}" if eksik else None


# ---------------------------------------------------------------- ön denetim


class _Ortam:
    """Plan boyunca öngörülen durum: önceki adımlarda oluşacak klasörler, yerinden gidecek öğeler."""

    def __init__(self):
        self.olusacak, self.gidecek = set(), set()
        self.dokunulan = set()  # önceki dosya adımlarının içeriğini değiştireceği yollar (kaynak, üst, hedef)

    @staticmethod
    def anahtar(p) -> str:
        return os.path.normcase(os.path.normpath(str(p)))

    def gidiyor_mu(self, p) -> bool:
        a = self.anahtar(p)
        return any(a == g or a.startswith(g + os.sep) for g in self.gidecek)

    def dokun(self, *yollar_) -> None:
        """Bu adım şu yolları (ve üst klasörlerinin içeriğini) değiştirecek."""
        for p in yollar_:
            self.dokunulan |= {self.anahtar(p), self.anahtar(Path(p).parent)}

    def etkilenir_mi(self, p) -> bool:
        """p ya da içindeki bir şey önceki bir dosya adımında değişecek mi (imzası meşru biçimde değişir)."""
        a = self.anahtar(p)
        return any(t == a or t.startswith(a + os.sep) for t in self.dokunulan)

    def kimlikli(self, ogeler) -> frozenset:
        return frozenset(self.anahtar(p) for p in ogeler if self.etkilenir_mi(p))


def _joker_coz(desen: str):
    """C:\\...\\İndirilenler\\*.pdf -> eşleşen öğeler (gizli ve bağlantılar hariç, alfabetik) ya da Hata."""
    p = Path(desen)
    if JOKER.search(str(p.parent)):
        return Hata("Joker (* ?) yalnız son parçada olabilir.")
    izinli, neden = yollar.yol_izinli_mi(p.parent, "listele")
    if not izinli:
        return Hata(neden)
    try:
        eslesen = sorted((q for q in p.parent.glob(p.name) if not yollar.gizli_mi(q) and not yollar.baglanti_mi(q)),
                         key=lambda q: q.name.lower())
    except (OSError, ValueError):
        return Hata("Desen okunamadı.")
    return eslesen


def _kume(ogeler, kimlikli: frozenset = frozenset()) -> list:
    """[(yol, imza)]. Önceki bir plan adımının değiştireceği yollarda (kimlikli) imza yerine öğenin kimliği alınır:
    "PDF'leri X'e taşı, sonra X'i yeniden adlandır" X'in imzası değişti diye yarıda kalmasın; X'in yerine başka bir
    öğe konmuşsa yine durur."""
    def deger(p):
        if _Ortam.anahtar(p) in kimlikli:
            k = dosya_islemleri._kimlik(p)
            return None if k is None else ["kimlik", *k]
        return dosya_islemleri.imza(Path(p))
    return [(str(p), deger(p)) for p in ogeler]


def _dosya_toplu(adim: Adim, ortam: _Ortam):
    a = adim.argumanlar
    liste = a.get("yollar")
    if isinstance(liste, str):
        liste = [liste]
    if not isinstance(liste, list) or not liste or not all(isinstance(y, str) for y in liste):
        return Hata("yollar bir yol listesi olmalı.")
    cozulen = []
    for y in liste:
        if JOKER.search(Path(y).name):
            e = _joker_coz(y)
            if isinstance(e, Hata):
                return e
            if not e:
                return Hata(f"'{Path(y).name}' deseniyle eşleşen öğe yok.")
            adim.jokerler.append((y, [str(q) for q in e]))
            cozulen += e
        else:
            cozulen.append(Path(os.path.normpath(y.strip())))
    for p in cozulen:
        if ortam.gidiyor_mu(p):
            return Hata(f"'{p.name}' önceki bir adımda yerinden gidiyor.")
    kopya = adim.arac == "dosya_kopyala"
    hazir = dosya_islemleri._kaynaklar([str(p) for p in cozulen], "oku" if kopya else "degistir", kopya)
    if isinstance(hazir, Hata):
        return hazir
    ogeler, toplam = hazir
    if adim.arac in ("dosya_tasi", "dosya_kopyala"):
        hedef = str(a.get("hedef_klasor") or "")
        if ortam.anahtar(hedef) in ortam.olusacak:
            izinli, neden = yollar.yol_izinli_mi(hedef, "yaz")
            if not izinli:
                return Hata(neden)
            adim.notlar.append("hedef klasör önceki adımda oluşacak")
        else:
            h = dosya_islemleri._hedef_klasor(hedef)
            if isinstance(h, Hata):
                return h
    else:  # Geri Dönüşüm Kutusu
        for p in ogeler:
            engel = dosya_islemleri.KUTU.engel(p, toplam["boyut"])
            if engel:
                return Hata(engel)
    adim.kimlikli = ortam.kimlikli(ogeler)
    if adim.arac != "dosya_kopyala":
        ortam.gidecek |= {ortam.anahtar(p) for p in ogeler}
        ortam.dokun(*ogeler)
    if adim.arac in ("dosya_tasi", "dosya_kopyala"):
        ortam.dokun(Path(str(a.get("hedef_klasor") or "")) / "_")  # hedef klasörün içeriği değişir
    adim.kume = _kume(ogeler, adim.kimlikli)
    adim.argumanlar = {**a, "yollar": [str(p) for p in ogeler]}  # çalıştırılan küme kartta görünen kümedir
    adlar = ", ".join(p.name for p in ogeler[:KART_ILK]) + (" …" if len(ogeler) > KART_ILK else "")
    adim.notlar.insert(0, f"{len(ogeler)} öğe, {toplam['dosya']} dosya: {adlar}")
    adim.etki = {adim.arac: toplam["dosya"] or len(ogeler)}
    return None


def _yeniden_adlandir(adim: Adim, ortam: _Ortam):
    yol, yeni = str(adim.argumanlar.get("yol") or ""), str(adim.argumanlar.get("yeni_ad") or "")
    izinli, neden = yollar.yol_izinli_mi(yol, "degistir")
    if not izinli:
        return Hata(neden)
    p = Path(os.path.normpath(yol.strip()))
    if ortam.gidiyor_mu(p) or not os.path.lexists(p):
        return Hata(f"'{p.name}' bulunamadı.")
    engel = dosya_islemleri.ad_engeli(yeni)
    if engel:
        return Hata(engel)
    if kapilar.calistirilabilir_mi(yeni.strip()):  # araç çalışırken de reddeder: plan kartta ✓ görünüp yarıda kalmasın
        return Hata(f"Güvenlik nedeniyle adı program ya da betik uzantısına ({kapilar.uzanti(yeni.strip())}) "
                    "çeviremem.")
    if (p.parent / yeni).exists() and yeni.lower() != p.name.lower():
        adim.durum = "⚠"
        adim.notlar.append(f"'{yeni}' adında bir öğe zaten var")
    adim.kimlikli = ortam.kimlikli([p])
    ortam.gidecek.add(ortam.anahtar(p))
    ortam.dokun(p, p.parent / yeni)
    adim.kume = _kume([p], adim.kimlikli)
    adim.etki = {"yeniden_adlandir": 1}
    return None


def _klasor_olustur(adim: Adim, ortam: _Ortam):
    yol = str(adim.argumanlar.get("yol") or "")
    izinli, neden = yollar.yol_izinli_mi(yol, "yaz")
    if not izinli:
        return Hata(neden)
    p = Path(os.path.normpath(yol.strip()))
    if p.is_dir():  # araç "X (2)" oluştururdu, sonraki adımlar asıl X'i kullanır ve boş "X (2)" kalırdı
        adim.atla = True
        adim.notlar.append("klasör zaten var; yeniden oluşturulmayacak, var olan kullanılacak")
    elif os.path.lexists(p):
        return Hata(f"'{p.name}' adında klasör olmayan bir öğe var; bu adla klasör oluşturamam.")
    else:
        adim.etki = {"klasor_olustur": 1}
        ortam.dokun(p)
    ortam.olusacak.add(ortam.anahtar(p))
    return None


def _yol_ac(adim: Adim, ortam: _Ortam, anahtar: str):
    yol = str(adim.argumanlar.get(anahtar) or "").strip()
    if not yol:
        return Hata(f"{anahtar} boş.")
    if not re.search(r"[\\/:]", yol):  # 'indirilenler', 'Lotus' gibi ad: araç çalışırken çözülür
        if adim.arac == "vscode_ac":
            from .yetenekler import vscode
            p = vscode.yolu_coz(yol)
            if isinstance(p, Hata):
                return p
            yol = str(p)
        else:
            adim.notlar.append("ad, çalıştırılırken çözülecek")
            adim.etki = {adim.arac: 1}
            return None
    izinli, neden = yollar.yol_izinli_mi(yol, "ac")
    if not izinli:
        return Hata(neden)
    if not os.path.exists(yol) and ortam.anahtar(yol) not in ortam.olusacak:
        return Hata(f"'{Path(yol).name}' bulunamadı.")
    if adim.arac == "klasor_ac" and os.path.isfile(yol):
        from . import kapilar
        engel = kapilar.acma_engeli(yol)
        if engel:
            return Hata(engel)
    adim.etki = {adim.arac: 1}
    return None


def _adres(adim: Adim, ortam: _Ortam):
    from .yetenekler import tarayici
    url, neden = tarayici.adres_hazirla(str(adim.argumanlar.get("adres") or ""))
    if neden:
        return Hata(neden)
    supheli = tarayici.supheli_nedenler(url)
    if supheli:
        adim.durum = "⚠"
        adim.notlar.append("şüpheli adres: " + " ".join(supheli))
    adim.notlar.append(f"tam adres: {url}")
    adim.etki = {"adres_ac": 1}
    return None


def _secim(adim: Adim, anahtar: str, gecerli) -> Hata | None:
    deger = str(adim.argumanlar.get(anahtar) or "").strip().lower()
    if deger not in gecerli:
        return Hata(f"{anahtar} şunlardan biri olmalı: {', '.join(sorted(gecerli))}.")
    adim.etki = {"medya": 1}
    return None


def _denetle(adim: Adim, ortam: _Ortam):
    a, ad = adim.argumanlar, adim.arac
    if ad in ("dosya_tasi", "dosya_kopyala", "geri_donusum_kutusuna_at"):
        return _dosya_toplu(adim, ortam)
    if ad == "yeniden_adlandir":
        return _yeniden_adlandir(adim, ortam)
    if ad == "klasor_olustur":
        return _klasor_olustur(adim, ortam)
    if ad == "klasor_ac":
        return _yol_ac(adim, ortam, "ad_veya_yol")
    if ad == "vscode_ac":
        return _yol_ac(adim, ortam, "yol")
    if ad == "adres_ac":
        return _adres(adim, ortam)
    if ad == "uygulama_ac":
        if not str(a.get("ad") or "").strip():
            return Hata("Uygulama adı boş.")
        adim.etki = {"uygulama_ac": 1}
        return None
    from .yetenekler import discord, medya, spotify
    if ad == "spotify_kontrol":
        return _secim(adim, "komut", medya.KOMUTLAR)
    if ad == "spotify_ayar":
        return _secim(adim, "islem", spotify.AYAR_TUSLARI)
    if ad == "discord_ses":
        return _secim(adim, "islem", discord.TUSLAR)
    if ad == "medya_kontrol":
        from .araclar import VK_MEDYA
        return _secim(adim, "komut", VK_MEDYA)
    if ad == "spotify_ac":
        _, neden = spotify.spotify_uri(str(a.get("adres") or ""))
        return Hata(neden) if neden else None
    if ad == "discord_kanala_git":
        bulunan = discord._kanal_bul(str(a.get("ad") or ""))
        return None if len(bulunan) == 1 else Hata("Bu adla tek bir kayıtlı Discord kanalı yok.")
    if ad == "ses_seviyesi_ayarla":
        try:
            ok = 0 <= int(a.get("yuzde")) <= 100
        except (TypeError, ValueError):
            ok = False
        return None if ok else Hata("yuzde 0-100 arasında bir sayı olmalı.")
    if ad == "sesi_yukselt":
        try:
            ok = 1 <= int(a.get("adim")) <= 100
        except (TypeError, ValueError):
            ok = False
        return None if ok else Hata("adim 1-100 arasında bir sayı olmalı.")
    if ad in ("not_al", "spotify_ara"):
        anahtar = "metin" if ad == "not_al" else "sorgu"
        if not str(a.get(anahtar) or "").strip():
            return Hata(f"{anahtar} boş.")
        adim.etki = {ad: 1}
        return None
    if ad == "hatirlatici_kur":
        try:
            ok = 0 < float(a.get("dakika")) <= 60 * 24 * 365
        except (TypeError, ValueError):
            ok = False
        if not ok:
            return Hata("dakika sıfırdan büyük bir sayı olmalı.")
        adim.etki = {"hatirlatma": 1}
        return None
    if ad == "alarm_kur":
        if not re.fullmatch(r"\d{1,2}[:.]\d{2}", str(a.get("saat") or "").strip()):
            return Hata("saat SS:DD biçiminde olmalı.")
        adim.etki = {"hatirlatma": 1}
        return None
    return None  # sessize_al, discord_ac: argümansız


def on_denetim(plan: list, araclar_: dict) -> list:
    """Her adımı sırayla doğrular (dosya sisteminde hiçbir şey değiştirmez). Adım nesnelerini günceller."""
    ortam = _Ortam()
    for adim in plan:
        f = araclar_.get(adim.arac)
        if f is None:
            adim.durum, adim.notlar = "✗", ["bu araç şu an kullanılamıyor"]
            continue
        sorun = _imza_uyar(f, adim.argumanlar)
        if sorun is None:
            try:
                sorun = _denetle(adim, ortam)
            except Exception as e:  # noqa: BLE001  denetim hatası planı çalıştırmaz
                sorun = Hata(f"denetlenemedi ({type(e).__name__})")
        if sorun:
            adim.durum = "✗"
            adim.notlar.insert(0, str(sorun))
    return plan


# ---------------------------------------------------------------- kart


ETKI_METNI = {
    "dosya_tasi": "{} dosya taşınacak", "dosya_kopyala": "{} dosya kopyalanacak",
    "geri_donusum_kutusuna_at": "{} dosya Geri Dönüşüm Kutusu'na atılacak",
    "yeniden_adlandir": "{} öğe yeniden adlandırılacak", "klasor_olustur": "{} klasör oluşacak",
    "klasor_ac": "{} klasör açılacak", "uygulama_ac": "{} uygulama açılacak", "adres_ac": "{} adres açılacak",
    "vscode_ac": "{} öğe VS Code'da açılacak", "medya": "{} medya/ses ayarı değişecek", "not_al": "{} not eklenecek",
    "hatirlatma": "{} hatırlatıcı/alarm kurulacak", "spotify_ara": "{} Spotify araması açılacak",
}


def _arguman_metni(a: dict) -> str:
    parcalar = []
    for k, v in a.items():
        if isinstance(v, list):
            gorunen = ", ".join(str(x) for x in v[:10]) + (f" … ve {len(v) - 10} tane daha" if len(v) > 10 else "")
            parcalar.append(f"{k}: [{gorunen}]")
        else:
            parcalar.append(f"{k}: {v}")
    return "; ".join(parcalar) or "(argüman yok)"


def toplam_etki(plan: list) -> str:
    sayac = {}
    for adim in plan:
        for k, n in adim.etki.items():
            sayac[k] = sayac.get(k, 0) + n
    metin = ", ".join(ETKI_METNI.get(k, "{} " + k).format(n) for k, n in sayac.items())
    return metin or "Dosya değişmeyecek."


def kart(baslik: str, plan: list, kirli: bool) -> str:
    satirlar = []
    if kirli:
        satirlar.append("⚠ Bu plan okunan bir içerikten sonra oluşturuldu. Adımları ve adresleri dikkatle kontrol et.")
    for adim in plan:
        satirlar.append(f"{adim.no}. {adim.durum} {adim.aciklama} ({IZINLI[adim.arac]} · {adim.arac})")
        satirlar.append(f"   {_arguman_metni(adim.argumanlar)}")
        satirlar += [f"   {'⚠' if adim.durum != '✓' and i == 0 else '·'} {n}" for i, n in enumerate(adim.notlar)]
    satirlar.append(f"Toplam: {toplam_etki(plan)}.")
    satirlar.append("Onaylarsan adımlar tek tek sormadan sırayla çalışır. \"Dur\" deyince, Ctrl+Alt+L'ye ya da Durdur'a "
                    "basınca adımlar arasında durur. Hata olursa durur; dosya adımları birlikte geri alınabilir.")
    return "\n".join(satirlar)


# ---------------------------------------------------------------- yürütme


def _basarisiz(sonuc) -> bool:
    return (sonuc is None or isinstance(sonuc, Hata) or sonuc in (RED_MESAJI, dis_icerik.KIRLI_RED,
                                                                   dis_icerik.KIRLI_ONAYSIZ)
            or (isinstance(sonuc, str) and dis_icerik._hata_mi(sonuc)))


def _kume_simdi(adim: Adim):
    for desen, onceki in adim.jokerler:
        e = _joker_coz(desen)
        if isinstance(e, Hata) or [str(q) for q in e] != onceki:
            return None
    return _kume([y for y, _ in adim.kume], adim.kimlikli)


class Yurutucu:
    def __init__(self, baslik: str, plan: list, araclar_: dict, plan_onayi: PlanOnayi, arayuz=None, bildir=None):
        self.baslik, self.plan, self.araclar, self.onay = baslik, tuple(plan), dict(araclar_), plan_onayi
        self.arayuz, self.bildir = arayuz, bildir
        self.dur = threading.Event()
        self.grup = "gorev-" + uuid.uuid4().hex[:10]
        self.yapilan, self.neden, self.kalan_ilk = [], "", None
        self.dosya_yapildi = False
        self.gec_dosya = None  # zaman aşımına uğrayan dosya adımı: arka planda biterse yine bu grupla kaydedilir
        self.is_ = threading.Thread(target=self._calis, daemon=True, name="gorev")

    def _ilerleme(self, metin) -> None:
        if self.arayuz is not None and hasattr(self.arayuz, "gorev_ilerleme"):
            try:
                self.arayuz.gorev_ilerleme(metin)
            except Exception:  # noqa: BLE001
                logging.warning("Görev ilerlemesi gösterilemedi")

    def _adim(self, adim: Adim, sure: float):
        kutu = {}

        def calis():
            # Grup kimliği bu adımın KENDİ iş parçacığında kurulur: adım zaman aşımından sonra geç biterse de
            # geri al günlüğüne aynı grupla yazılır, "hepsini geri al" onu da kapsar.
            self.onay.etkin = True
            try:
                with dosya_islemleri.grup(self.grup):
                    kutu["sonuc"] = self.araclar[adim.arac](**adim.argumanlar)
            except Exception as e:  # noqa: BLE001
                kutu["sonuc"] = Hata(f"adım hata verdi ({type(e).__name__})")
            finally:
                self.onay.etkin = False
        t = threading.Thread(target=calis, daemon=True, name=f"gorev-adim-{adim.no}")
        t.start()
        t.join(sure)
        if t.is_alive():
            if adim.arac in DOSYA_ADIMLARI:
                self.gec_dosya = adim.no
            return Hata("adım zaman aşımına uğradı (arka planda bitmiş olabilir)")
        return kutu.get("sonuc")

    def _calis(self) -> None:
        bas = time.monotonic()
        n = len(self.plan)
        try:
            for adim in self.plan:
                if self.dur.is_set():
                    self.neden, self.kalan_ilk = "kullanıcı durdurdu", adim.no
                    break
                kalan = TOPLAM_SURE - (time.monotonic() - bas)
                if kalan <= 0:
                    self.neden, self.kalan_ilk = "toplam süre (3 dakika) doldu", adim.no
                    break
                self._ilerleme(f"Adım {adim.no}/{n}: {adim.aciklama}")
                if adim.kume is not None and _kume_simdi(adim) != adim.kume:
                    self.neden, self.kalan_ilk = f"adım {adim.no}: dosya kümesi onaydan sonra değişti", adim.no
                    break
                if adim.atla and Path(os.path.normpath(str(adim.argumanlar.get("yol") or "").strip())).is_dir():
                    self.yapilan.append((adim, "Klasör zaten vardı; var olan kullanıldı."))
                    continue
                sonuc = self._adim(adim, min(ADIM_SURESI, kalan))
                if _basarisiz(sonuc):
                    self.neden, self.kalan_ilk = f"adım {adim.no}: {dis_icerik.ham(str(sonuc))}", adim.no
                    break
                self.yapilan.append((adim, dis_icerik.ham(str(sonuc))))
                self.dosya_yapildi |= adim.arac in DOSYA_ADIMLARI
        finally:
            self._ilerleme(None)
            sonuc_kodu = "tamam" if len(self.yapilan) == n else ("durduruldu" if self.dur.is_set() else "hata")
            log.info("Görev: %d adım, %d yapıldı, sonuç: %s, araçlar: %s", n, len(self.yapilan), sonuc_kodu,
                     ",".join(a.arac for a in self.plan))
            global _aktif
            _aktif = None
            if self.bildir is not None:
                self.bildir(self.ozet())

    def ozet(self) -> str:
        n = len(self.plan)
        satirlar = [f"Çok adımlı görev '{self.baslik}': {len(self.yapilan)}/{n} adım yapıldı."]
        if self.yapilan:
            satirlar.append("Yapılan: " + " ".join(f"{a.no}) {a.aciklama}: {s}" for a, s in self.yapilan))
        if self.kalan_ilk is not None:
            kalanlar = [a for a in self.plan if a.no >= self.kalan_ilk]
            satirlar.append(f"Durma nedeni: {self.neden}.")
            satirlar.append("Yapılmayan: " + "; ".join(f"{a.no}) {a.aciklama}" for a in kalanlar) + ".")
        if self.gec_dosya is not None:
            satirlar.append(f"Adım {self.gec_dosya} zaman aşımına uğradı ama arka planda bitebilir; biterse o da "
                            "aynı gruba yazılır ve birlikte geri alınır.")
        if (self.dosya_yapildi or self.gec_dosya is not None) and len(self.yapilan) < n:
            satirlar.append(f"Dosya adımları tek grupta. Kullanıcıya hepsini geri almayı teklif et; isterse "
                            f"geri_al('{self.grup}') çağır.")
        elif self.dosya_yapildi:
            satirlar.append(f"Dosya adımlarının hepsi geri_al('{self.grup}') ile birlikte geri alınabilir.")
        satirlar.append("Bunu kullanıcıya kısaca söyle; olmayan bir adımı yapıldı deme, yeniden deneme.")
        return " ".join(satirlar)


_aktif: Yurutucu | None = None
_kilit = threading.Lock()


def calisiyor() -> bool:
    return _aktif is not None


def dur_istegi_mi(metin) -> bool:
    """Görev çalışırken tek başına "dur", "durdur", "görevi durdur", "iptal", "vazgeç" (sesli ya da yazılı)."""
    from .yardimci import tr_sade
    s = " ".join(tr_sade(str(metin or "")).lower().replace(",", " ").replace(".", " ").replace("!", " ").split())
    return bool(re.fullmatch(r"(lotus )?(dur|durdur|gorevi durdur|gorevi iptal et|iptal|iptal et|vazgec|kes|yeter)"
                             r"( artik)?", s))


def durdur() -> bool:
    """'Dur', Ctrl+Alt+L ya da HUD'daki Durdur: çalışan adım bitince durulur. Çalışan görev yoksa False."""
    y = _aktif
    if y is None:
        return False
    y.dur.set()
    return True


# ---------------------------------------------------------------- araç


def araclar(onay, arayuz=None, kur=None, bildir=None) -> list:
    """kur(plan_onayi) -> {araç adı: çağrılabilir}: plan için AYRI araç örnekleri (main.py verir)."""

    def gorev_calistir(baslik: str, adimlar: list[str]) -> str:
        """Kullanıcı tek cümlede birden çok EYLEM isterse ('PDF'leri Belgeler\\PDF'e taşı, sonra klasörü aç ve
        Spotify'ı duraklat') hepsini tek planla, tek onayla sırayla yapar. En fazla 8 adım.
        baslik: planın kısa adı. adimlar: her öğe bir JSON nesnesi metni:
        {"arac": "<araç adı>", "argumanlar": {...aracın argümanları...}, "aciklama": "<kısa açıklama>"}.
        Yalnız eylem araçları: dosya_tasi, dosya_kopyala, yeniden_adlandir, klasor_olustur, geri_donusum_kutusuna_at,
        klasor_ac, uygulama_ac, adres_ac, vscode_ac, spotify_*, discord_*, ses/medya, not_al, hatirlatici_kur,
        alarm_kur. Okuma araçları (dosya_oku, internette_ara, ekrana_bak…), yazi_yaz, tus_bas ve silme/unutma
        araçları KULLANILAMAZ; dosyaları bulmak gerekiyorsa planı kurmadan önce ara. Toplu dosya adımlarında
        yollar'da son parçada joker olabilir (ör. 'C:\\\\Users\\\\...\\\\İndirilenler\\\\*.pdf').
        Onaydan sonra görev arka planda başlar; sonucu sonra [Sistem] mesajıyla gelir, onu bekle, uydurma.
        Plan çalışırken değiştirilemez: değişiklik için yeni plan."""
        if calisiyor():
            return Hata("Bir görev zaten çalışıyor; bitmesini bekle ya da kullanıcı 'dur' desin. Değişiklik için "
                        "yeni plan gerekir.")
        if kur is None:
            return Hata("Çok adımlı görev şu an kullanılamıyor.")
        plan, neden = ayristir(adimlar)
        if neden:
            log.info("Görev reddedildi (izin/biçim): %d adım", len(adimlar) if isinstance(adimlar, list) else 0)
            return Hata(neden)
        plan_onayi = PlanOnayi()
        araclar_ = kur(plan_onayi)
        on_denetim(plan, araclar_)
        baslik_ = " ".join(str(baslik or "Görev").split())[:80] or "Görev"
        kirli = dis_icerik.kirli()
        metin = kart(baslik_, plan, kirli)
        hatali = [a for a in plan if a.durum == "✗"]
        if onay is None:
            return Hata("Çok adımlı görev için onay ekranı gerekiyor.")
        if hatali:
            onay.iste(f"Bu plan çalıştırılamaz: {baslik_}", metin, etiketler=("Tamam", "Kapat"))
            log.info("Görev ön denetimden geçmedi: %d adım, %d hatalı", len(plan), len(hatali))
            return Hata("Plan ön denetimden geçmedi, hiçbir adım çalıştırılmadı: " + " ".join(
                f"Adım {a.no}: {a.notlar[0]}." for a in hatali) + " Düzeltilmiş yeni bir plan önerebilirsin.")
        if not tikla_iste(onay, f"Lotus bu planı çalıştırsın mı? {baslik_}", metin, etiketler=("Çalıştır", "Vazgeç")):
            log.info("Görev onaylanmadı: %d adım", len(plan))
            return dis_icerik.KIRLI_RED if kirli else RED_MESAJI
        global _aktif
        with _kilit:
            if _aktif is not None:
                return Hata("Bir görev zaten çalışıyor.")
            _aktif = Yurutucu(baslik_, plan, araclar_, plan_onayi, arayuz, bildir)
            y = _aktif
        y.is_.start()
        return (f"Görev başladı ({len(plan)} adım). Kullanıcıya kısaca başladığını söyle; sonuç bitince [Sistem] "
                "mesajıyla gelecek, şimdiden 'bitti' ya da 'yapıldı' deme.")

    gorev_calistir.kendi_onayi = True  # plan kartını kendisi açar (kirliyken ⚠ ile); ikinci kart açılmaz
    gorev_calistir.kur = kur  # testler: plan araç fabrikası
    return [gorev_calistir]
