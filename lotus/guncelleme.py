"""Yeni sürüm bildirimi.

Lotus açıldıktan ~30 sn sonra, sonra en fazla günde bir kez GitHub'daki son yayına (releases/latest) bakar. Daha yeni
bir sürüm varsa HUD'da küçük bir kart gösterir ve (oyun modunda ya da deprem kartı varken değilse) bir kez kısaca söyler.

GÜVENLİK VE GİZLİLİK
- Otomatik indirme ve kurulum YOK: sadece bildirim ve sürüm sayfasını açma.
- İstekte kimlik, kurulum kimliği ya da istatistik yok; anahtar yok. Tek başlık sabit User-Agent "Lotus/<sürüm>".
- Ayarlarda "Yeni sürümleri kontrol et" kapalıysa hiç istek atılmaz (sözlü sorulduğunda da).
- Açılan adres API'den gelen URL değil: sabit önek + ^v\\d+\\.\\d+\\.\\d+$ ile doğrulanmış etiket.
- Yayın notlarından gelen metin düz metne çevrilir ve kısaltılır; HUD onu da yalnız metin düğümü olarak yazar.
- Ağ yok, 403/429, 5xx, bozuk JSON: sessizce geçilir, log'a tek satır (içerik değil, durum kodu ya da hata türü).
"""
import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import config, durum, surum

API_ADRESI = "https://api.github.com/repos/emirwwc/Lotus/releases/latest"
SAYFA_ONEKI = "https://github.com/emirwwc/Lotus/releases/tag/"
ETIKET = re.compile(r"^v(\d{1,4})\.(\d{1,4})\.(\d{1,4})$")
DOSYA = config.VERI / "guncelleme.json"

ILK_GECIKME = 30            # sn: açılıştan sonra ilk kontrol
ARALIK = 24 * 3600          # sn: otomatik kontroller arası en az süre
UYANMA = 3600               # sn: arka plan döngüsü bu aralıkla bakar (istek değil; istek günde en fazla 1)
GOSTERIM_ARASI = 24 * 3600  # sn: kart gösterildi ama seçim yapılmadıysa en erken bir gün sonra yeniden
ERTELEME = 3 * 24 * 3600    # sn: "Daha sonra"
ZAMAN_ASIMI = 5             # sn
OZET_SINIRI = 220           # karakter


def ayar_acik() -> bool:
    """Ayarlardaki "Yeni sürümleri kontrol et" (varsayılan açık)."""
    from .arayuz import hud_ayarlari
    return hud_ayarlari().get("guncelleme_kontrol", True) is not False


def surum_sayilari(metin) -> tuple | None:
    """"v1.2.3" ya da "1.2.3" → (1, 2, 3); bozuksa None."""
    metin = str(metin or "").strip()
    m = ETIKET.match(metin if metin.startswith("v") else "v" + metin)
    return tuple(int(x) for x in m.groups()) if m else None


def daha_yeni_mi(etiket, mevcut=None) -> bool:
    """Sayısal karşılaştırma (1.10.0 > 1.9.0). Etiket ya da mevcut sürüm bozuksa False."""
    yeni, simdiki = surum_sayilari(etiket), surum_sayilari(mevcut or surum.SURUM)
    return yeni is not None and simdiki is not None and yeni > simdiki


def sayfa_adresi(etiket) -> str | None:
    """Yalnız sabit önek + doğrulanmış etiket. API'den gelen URL hiç kullanılmaz."""
    etiket = str(etiket or "")
    return SAYFA_ONEKI + etiket if ETIKET.fullmatch(etiket) else None


def duz_ozet(notlar, sinir: int = OZET_SINIRI) -> str:
    """Yayın notlarından kısa düz metin özet: madde başlıkları (**Başlık:**) varsa onlar, yoksa ilk düz satırlar.
    HTML etiketleri, Markdown işaretleri ve bağlantı adresleri atılır; uzunsa kısaltılır."""
    metin = str(notlar or "")
    metin = metin.split("### Kurulum")[0].split("### Dosyanın resmî")[0]
    metin = re.sub(r"<[^>]*>", " ", metin)                     # HTML etiketleri
    metin = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", metin)     # [ad](adres) → ad
    basliklar = re.findall(r"^\s*[-*]\s+\*\*(.+?)\*\*", metin, flags=re.M)
    if basliklar:
        parcalar = [b.strip().rstrip(":").strip() for b in basliklar]
    else:
        parcalar = [s.strip(" -*#>\t") for s in metin.splitlines()]
        parcalar = [p for p in parcalar if p and not p.startswith("```")]
    ozet = " · ".join(p for p in parcalar if p)
    ozet = re.sub(r"[*_`#>]+", "", ozet)
    ozet = "".join(c for c in ozet if c.isprintable())
    ozet = re.sub(r"\s+", " ", ozet).strip()
    if len(ozet) > sinir:
        ozet = ozet[:sinir - 1].rsplit(" ", 1)[0].rstrip(" ·,;:") + "…"
    return ozet


@dataclass
class Sonuc:
    durum: str            # "yeni" | "guncel" | "hata" | "kapali" | "bekle"
    etiket: str = ""
    ozet: str = ""

    @property
    def surum(self) -> str:
        return self.etiket[1:] if self.etiket.startswith("v") else self.etiket


def _http_getir(adres: str) -> tuple:
    """(durum kodu, gövde sözlüğü ya da None). Ağ hatasında istisna."""
    import httpx
    r = httpx.get(adres, timeout=ZAMAN_ASIMI, follow_redirects=False,
                  headers={"User-Agent": f"Lotus/{surum.SURUM}", "Accept": "application/vnd.github+json"})
    if r.status_code != 200:
        return r.status_code, None
    try:
        return 200, r.json()
    except ValueError:
        return 200, None


class Guncelleme:
    def __init__(self, bildir=None, getir=None, simdi=None, ayar=None, dosya: Path | None = None,
                 mevcut: str | None = None, sesli_olabilir=None, ac=None):
        """bildir(sonuc, sesli): HUD kartı (ve sesliyse kısa cümle). getir(adres) → (kod, sözlük).
        sesli_olabilir(): şu an sesli söylenebilir mi (oyun modu / deprem kartı değilse)."""
        self.bildir = bildir or (lambda sonuc, sesli: None)
        self._getir = getir or _http_getir
        self._simdi = simdi or time.time
        self._ayar = ayar or ayar_acik
        self.dosya = Path(dosya or DOSYA)
        self.mevcut = mevcut or surum.SURUM
        self._sesli_olabilir = sesli_olabilir or varsayilan_sesli_olabilir
        self._ac = ac
        self._kilit = threading.Lock()
        self._durdur = threading.Event()

    # ---- kayıt: {"son_kontrol", "bulunan": {etiket, ozet}, "atlanan": [...], "ertele": {etiket: zaman},
    #             "soylenen": [...]} (kimlik ya da kişisel bilgi yok)
    def _oku(self) -> dict:
        try:
            d = json.loads(self.dosya.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _yaz(self, d: dict) -> None:
        try:
            gecici = self.dosya.with_suffix(".tmp")
            gecici.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            gecici.replace(self.dosya)
        except OSError:
            pass

    # ---- kontrol
    def kontrol_et(self, zorla: bool = False) -> Sonuc:
        """zorla=False: günde en fazla 1 istek. zorla=True (sözlü soru): sınır yok. Ayar kapalıysa hiç istek yok."""
        if not self._ayar():
            return Sonuc("kapali")
        with self._kilit:
            d = self._oku()
            simdi = self._simdi()
            son = d.get("son_kontrol")
            if not zorla and isinstance(son, (int, float)) and 0 <= simdi - son < ARALIK:
                return Sonuc("bekle")
            d["son_kontrol"] = simdi  # başarısız denemede de: bir sonraki günü bekle
            self._yaz(d)
            sonuc = self._sorgula()
            if sonuc.durum in ("yeni", "guncel"):
                d = self._oku()
                if sonuc.durum == "yeni":
                    d["bulunan"] = {"etiket": sonuc.etiket, "ozet": sonuc.ozet}
                else:
                    d.pop("bulunan", None)
                self._yaz(d)
            return sonuc

    def _sorgula(self) -> Sonuc:
        try:
            kod, govde = self._getir(API_ADRESI)
        except Exception as e:  # noqa: BLE001  ağ yok, zaman aşımı...: sessizce geç
            logging.info("Güncelleme kontrolü yapılamadı: %s", type(e).__name__)
            return Sonuc("hata")
        if kod != 200:
            kod = kod if isinstance(kod, int) else -1  # log'a yalnız durum kodu (403/429/5xx...), içerik değil
            logging.info("Güncelleme kontrolü: HTTP %s", kod)
            return Sonuc("hata")
        if not isinstance(govde, dict):
            logging.info("Güncelleme kontrolü: yanıt okunamadı")
            return Sonuc("hata")
        if govde.get("draft") or govde.get("prerelease"):
            return Sonuc("guncel")  # taslak ve ön sürümler yok sayılır
        etiket = govde.get("tag_name")
        if not isinstance(etiket, str) or not ETIKET.fullmatch(etiket):
            logging.info("Güncelleme kontrolü: etiket biçimi tanınmadı")
            return Sonuc("hata")
        if not daha_yeni_mi(etiket, self.mevcut):
            return Sonuc("guncel", etiket)
        return Sonuc("yeni", etiket, duz_ozet(govde.get("body")))

    # ---- bildirim
    def bildirilmeli(self, etiket: str) -> bool:
        d = self._oku()
        if etiket in (d.get("atlanan") or []) or not daha_yeni_mi(etiket, self.mevcut):
            return False
        zaman = (d.get("ertele") or {}).get(etiket, 0)
        return not (isinstance(zaman, (int, float)) and self._simdi() < zaman)

    def bildir_gerekirse(self) -> bool:
        """Kayıtlı (ya da yeni bulunan) daha yeni sürüm varsa ve sırası geldiyse kartı göster. Ağ isteği atmaz."""
        if not self._ayar():
            return False
        with self._kilit:
            d = self._oku()
            b = d.get("bulunan") or {}
            etiket = b.get("etiket")
            if not isinstance(etiket, str) or not ETIKET.fullmatch(etiket) or not self.bildirilmeli(etiket):
                return False
            soylenen = d.get("soylenen") or []
            sesli = etiket not in soylenen and self._sesli_olabilir()
            if sesli:
                d["soylenen"] = (soylenen + [etiket])[-10:]
            d.setdefault("ertele", {})[etiket] = self._simdi() + GOSTERIM_ARASI  # seçim yapılmazsa yarın yeniden
            self._yaz(d)
        self.bildir(Sonuc("yeni", etiket, duz_ozet(b.get("ozet"))), sesli)
        return True

    def secim(self, etiket, secim) -> bool:
        """Karttaki düğmeler: "ac" (sürüm sayfası), "sonra" (3 gün), "atla" (bu sürüm için bir daha yok)."""
        etiket = str(etiket or "")
        if not ETIKET.fullmatch(etiket):
            return False
        if secim == "ac":
            adres = sayfa_adresi(etiket)
            if adres is None:
                return False
            (self._ac or _tarayicida_ac)(adres)
            return True
        with self._kilit:
            d = self._oku()
            if secim == "sonra":
                d.setdefault("ertele", {})[etiket] = self._simdi() + ERTELEME
            elif secim == "atla":
                d["atlanan"] = ((d.get("atlanan") or []) + [etiket])[-20:]
            else:
                return False
            self._yaz(d)
        return True

    # ---- arka plan
    def basla(self) -> None:
        threading.Thread(target=self._dongu, daemon=True, name="guncelleme").start()

    def durdur(self) -> None:
        self._durdur.set()

    def _dongu(self) -> None:
        if self._durdur.wait(ILK_GECIKME):
            return
        while not self._durdur.is_set():
            try:
                self.kontrol_et()
                self.bildir_gerekirse()
            except Exception as e:  # noqa: BLE001  asla Lotus'u bozmasın
                logging.info("Güncelleme kontrolü atlandı: %s", type(e).__name__)
            if self._durdur.wait(UYANMA):
                return

    # ---- sözlü soru aracı
    def araclar(self) -> list:
        def guncelleme_kontrol() -> str:
            """Lotus'un yeni bir sürümü çıkmış mı, şimdi GitHub'daki son yayına bakarak kontrol eder ("güncelleme
            var mı", "yeni sürüm çıktı mı"). Hiçbir şey indirmez ya da kurmaz. Sonucu olduğu gibi, dürüstçe söyle."""
            sonuc = self.kontrol_et(zorla=True)
            if sonuc.durum == "kapali":
                return ("Yeni sürüm kontrolü ayarlarda kapalı, bu yüzden bakmadım. İstersen ⚙ ayarlarından "
                        "'Yeni sürümleri kontrol et'i açabilirsin.")
            if sonuc.durum == "hata":
                return "Şu an kontrol edemedim (internet ya da GitHub'a ulaşılamadı). Daha sonra tekrar deneyebilirsin."
            if sonuc.durum == "guncel":
                return f"Lotus güncel: kullandığın sürüm {self.mevcut}, bundan yenisi yok."
            self.bildir(sonuc, False)  # kart; sesli cümleyi cevabın kendisi söyler
            return (f"Yeni sürüm var: Lotus {sonuc.surum} (kullandığın {self.mevcut})."
                    + (f" Yenilikler: {sonuc.ozet}." if sonuc.ozet else "")
                    + " Ekranda kartı var; 'Sayfayı aç' ile indirme sayfasını açabilir. Kendiliğinden indirilmez.")

        return [guncelleme_kontrol]


def varsayilan_sesli_olabilir() -> bool:
    """Oyun modunda ve deprem kartı varken (ciddi an) sesli söyleme, yalnız kart."""
    if durum.oyun_modu:
        return False
    try:
        from .yetenekler.duygu import ciddi_an_mi
        return not ciddi_an_mi()
    except Exception:  # noqa: BLE001
        return True


def _tarayicida_ac(adres: str) -> None:
    import webbrowser

    from . import kapilar
    if kapilar.guvenli_adres_mi(adres):  # webbrowser.open yerel bir yolu (program) da açabilir
        webbrowser.open(adres)


SOZLU_BILDIRIM = "Yeni sürümüm çıktı, ekranda detayı var."
