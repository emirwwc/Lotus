"""Türkiye Cumhuriyet Merkez Bankası (TCMB) gösterge niteliğindeki döviz kurları.

Kaynak (doğrulandı, 12.12.2026):
- Son yayımlanan bülten: https://www.tcmb.gov.tr/kurlar/today.xml
  (hafta sonu, tatil ve o günün kuru yayımlanmadan önceki saatlerde bir önceki iş gününün bültenini verir;
  bültenin tarihi kök öğedeki Tarih="GG.AA.YYYY" alanındadır)
- Arşiv: https://www.tcmb.gov.tr/kurlar/YYYYMM/GGAAYYYY.xml  (yayım olmayan günlerde 404)

Biçim: <Tarih_Date Tarih="11.12.2026" ...><Currency Kod="USD"><Unit>1</Unit><ForexBuying>..</ForexBuying>
<ForexSelling>..</ForexSelling><BanknoteBuying>..</BanknoteBuying><BanknoteSelling>..</BanknoteSelling>...
Değerler `Unit` birim içindir (ör. JPY 100 yen üzerinden). Bazı para birimlerinde efektif (banknot) kur yoktur,
bazı alanlar boş olabilir.

Kurlar iş günlerinde günde bir kez yayımlanır; anlık piyasa kuru DEĞİLDİR.

Önbellek: yayımlanmış günlerin bültenleri değişmediği için veri klasöründe (kur_arsivi/) tutulur;
yayım olmayan geçmiş günler de "yok" olarak işaretlenir. SAKLAMA_GUNU'nden eski dosyalar açılışta ve her yeni
kayıtta silinir (grafik için en fazla ~3 hafta geriye bakılır). today.xml kısa süre bellekte tutulur; bugünün bülteni
yayımlandıysa gün boyunca tekrar indirilmez.
"""
import json
import logging
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

BUGUN_ADRESI = "https://www.tcmb.gov.tr/kurlar/today.xml"
KIMLIK = {"User-Agent": "Lotus/1.0 (kisisel sesli asistan)"}
SAKLAMA_GUNU = 30  # kur_arsivi'nde bundan eski günlerin dosyaları (tatil işaretleri dahil) silinir
KISA_SURE = 30 * 60  # henüz bugünün bülteni yoksa today.xml'i bu kadar saniyede bir yeniden dene

# kur türü -> (XML alanı, sesli ad)
TURLER = {
    "doviz_satis": ("ForexSelling", "döviz satış"),
    "doviz_alis": ("ForexBuying", "döviz alış"),
    "efektif_satis": ("BanknoteSelling", "efektif satış"),
    "efektif_alis": ("BanknoteBuying", "efektif alış"),
}
VARSAYILAN_TUR = "doviz_satis"
GUNLER = ["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"]


class TcmbHatasi(Exception):
    """TCMB'ye ulaşılamadı ya da cevap okunamadı."""


def arsiv_adresi(g: date) -> str:
    return f"https://www.tcmb.gov.tr/kurlar/{g:%Y%m}/{g:%d%m%Y}.xml"


@dataclass
class Bulten:
    tarih: date
    kurlar: dict = field(default_factory=dict)  # kod -> {"birim": int, "doviz_satis": float|None, ...}

    def deger(self, kod: str, tur: str = VARSAYILAN_TUR) -> float | None:
        """1 birim para biriminin TL karşılığı (Unit'e bölünmüş); yoksa None."""
        k = self.kurlar.get(kod)
        if not k or k.get(tur) is None:
            return None
        return k[tur] / k["birim"]

    def sozluk(self) -> dict:
        return {"tarih": self.tarih.isoformat(), "kurlar": self.kurlar}

    @classmethod
    def sozlukten(cls, v: dict) -> "Bulten":
        return cls(date.fromisoformat(v["tarih"]), v["kurlar"])


def _sayi(metin: str | None) -> float | None:
    try:
        d = float((metin or "").strip().replace(",", "."))
    except ValueError:
        return None
    return d if d > 0 else None


def ayristir(ham: bytes | str) -> Bulten:
    """TCMB XML'ini ayrıştırır. Kök ya da tarih bozuksa TcmbHatasi; bozuk tek tek alanlar atlanır (None)."""
    try:
        kok = ET.fromstring(ham)
        tarih = datetime.strptime(kok.get("Tarih", ""), "%d.%m.%Y").date()
    except (ET.ParseError, ValueError) as e:
        raise TcmbHatasi(f"TCMB cevabı okunamadı ({type(e).__name__})") from None
    kurlar = {}
    for c in kok.findall("Currency"):
        kod = (c.get("CurrencyCode") or c.get("Kod") or "").strip().upper()
        try:
            birim = int((c.findtext("Unit") or "1").strip())
        except ValueError:
            continue
        if not kod or birim <= 0:
            continue
        degerler = {tur: _sayi(c.findtext(alan)) for tur, (alan, _) in TURLER.items()}
        if not any(v is not None for v in degerler.values()):
            continue
        kurlar[kod] = {"birim": birim, **degerler}
    if not kurlar:
        raise TcmbHatasi("TCMB cevabında kur yok")
    return Bulten(tarih, kurlar)


def tur_sec(metin: str) -> str:
    """Kullanıcının istediği kur türü: 'alış', 'efektif', 'banknot' ... (varsayılan döviz satış)."""
    from ..yardimci import tr_sade
    m = tr_sade(metin or "")
    efektif = "efektif" in m or "banknot" in m
    alis = "alis" in m
    return ("efektif_" if efektif else "doviz_") + ("alis" if alis else "satis")


def tarih_ifadesi(bulten_tarihi: date, bugun: date) -> str:
    """'' (bugünün kuru), 'cuma günkü (11.12.2026)' (son 6 gün) ya da '11.12.2026 tarihli'."""
    fark = (bugun - bulten_tarihi).days
    if fark <= 0:
        return ""
    if fark < 7:
        return f"{GUNLER[bulten_tarihi.weekday()]} günkü ({bulten_tarihi:%d.%m.%Y})"
    return f"{bulten_tarihi:%d.%m.%Y} tarihli"


class Tcmb:
    def __init__(self, klasor: Path | None = None, get=None, bugun=None, saat=None):
        """klasor: kalıcı arşiv önbelleği (varsayılan veri/kur_arsivi). get: httpx.get yerine (testler).
        bugun: date.today yerine; saat: time.monotonic yerine (testlerde sahte)."""
        if klasor is None:
            from .. import config
            klasor = config.VERI / "kur_arsivi"
        self.klasor = Path(klasor)
        self._get = get or httpx.get
        self._bugun = bugun or date.today
        self._saat = saat or time.monotonic
        self._son = None  # (zaman, Bulten): today.xml'in son cevabı
        self._kilit = threading.Lock()
        self.indirmeler = 0  # testler ve log için
        self.temizle()  # açılışta eski günleri sil

    def bugun(self) -> date:
        return self._bugun()

    # ---- önbellek
    def _dosya(self, g: date) -> Path:
        return self.klasor / f"{g.isoformat()}.json"

    def temizle(self) -> int:
        """SAKLAMA_GUNU'nden eski gün dosyalarını (GGGG-AA-GG.json / .tmp) siler; başka dosyalara dokunmaz."""
        sinir = self._bugun() - timedelta(days=SAKLAMA_GUNU)
        silinen = 0
        try:
            dosyalar = list(self.klasor.iterdir())
        except OSError:
            return 0
        for d in dosyalar:
            if d.suffix not in (".json", ".tmp") or not d.is_file():
                continue
            try:
                gun = date.fromisoformat(d.stem)
            except ValueError:
                continue
            if gun < sinir:
                try:
                    d.unlink()
                    silinen += 1
                except OSError as e:
                    logging.warning("Eski kur dosyası silinemedi: %s", type(e).__name__)
        return silinen

    def _onbellekten(self, g: date):
        """Bulten, "yok" (yayım yok) ya da None (önbellekte değil)."""
        try:
            v = json.loads(self._dosya(g).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if v.get("yok"):
            return "yok"
        try:
            return Bulten.sozlukten(v)
        except (KeyError, ValueError, TypeError):
            return None

    def _onbellege(self, g: date, bulten: Bulten | None) -> None:
        try:
            self.klasor.mkdir(parents=True, exist_ok=True)
            veri = bulten.sozluk() if bulten else {"yok": True}
            gecici = self._dosya(g).with_suffix(".tmp")
            gecici.write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
            gecici.replace(self._dosya(g))
        except OSError as e:
            logging.warning("Kur önbelleğine yazılamadı: %s", type(e).__name__)
        self.temizle()  # yeni kayıtta eski günleri sil

    def _indir(self, adres: str):
        self.indirmeler += 1
        try:
            r = self._get(adres, headers=KIMLIK, timeout=8, follow_redirects=True)
        except httpx.HTTPError as e:
            raise TcmbHatasi(f"TCMB'ye ulaşılamadı ({type(e).__name__})") from None
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise TcmbHatasi(f"TCMB {r.status_code} döndürdü")
        return ayristir(r.content)

    # ---- veriler
    def son_bulten(self) -> Bulten:
        """Son yayımlanan bülten (today.xml). Olmazsa TcmbHatasi."""
        bugun = self._bugun()
        with self._kilit:
            disk = self._onbellekten(bugun)
            if isinstance(disk, Bulten):
                return disk  # bugünün bülteni zaten alınmış: gün boyunca değişmez
            if self._son and self._saat() - self._son[0] < KISA_SURE:
                return self._son[1]
            bulten = self._indir(BUGUN_ADRESI)
            if bulten is None:
                raise TcmbHatasi("TCMB bugünün kurlarını vermedi (404)")
            self._son = (self._saat(), bulten)
            if bulten.tarih <= bugun:
                self._onbellege(bulten.tarih, bulten)  # yayımlanmış gün: arşive de koy
            return bulten

    def gun(self, g: date) -> Bulten | None:
        """O günün bülteni; yayım yoksa None. Geçmiş günler kalıcı önbellekten."""
        bugun = self._bugun()
        if g > bugun or g.weekday() >= 5:  # hafta sonu hiç yayımlanmaz: istek atma
            return None
        with self._kilit:
            disk = self._onbellekten(g)
        if disk == "yok":
            return None
        if isinstance(disk, Bulten):
            return disk
        bulten = self._indir(arsiv_adresi(g))
        with self._kilit:
            if bulten is not None and bulten.tarih == g:
                self._onbellege(g, bulten)
            elif g < bugun:
                self._onbellege(g, None)  # tatil: bir daha sorma
                bulten = None
            else:
                bulten = None  # bugün henüz yayımlanmamış olabilir: önbelleğe "yok" yazma
        return bulten

    def son_gunler(self, adet: int = 7, en_fazla_gun: int = 21) -> list:
        """Son `adet` iş gününün bültenleri (eskiden yeniye). Tatiller atlanır."""
        son = self.son_bulten()
        bultenler = [son]
        g = son.tarih
        for _ in range(en_fazla_gun):
            if len(bultenler) >= adet:
                break
            g -= timedelta(days=1)
            b = self.gun(g)
            if b is not None:
                bultenler.append(b)
        return list(reversed(bultenler))
