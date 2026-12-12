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

Gecikme: TCMB sunucusunda TLS el sıkışması ~3 sn sürebiliyor ve zaman zaman bağlantı zaman aşımına uğruyor. Bu
yüzden: tek bir httpx.Client (bağlantı yeniden kullanılır); bugünün kuru Lotus açılınca ve iş günlerinde yayım
saatinden sonra ARKA PLANDA indirilir (arka_planda_baslat); kullanıcı sorduğunda önbellekten cevap verilir.
Önbellekte güncel kur yoksa TCMB en fazla KULLANICI_BEKLEME sn beklenir (indirme arkada sürer ve önbelleğe
yazar). TCMB başarısız olursa BASARISIZ_BEKLEME boyunca hiç denenmez: önbellekte yakın tarihli (beklenenden en
fazla ESKI_KUR_SINIRI gün eski) bir TCMB kuru varsa o tarihiyle verilir, yoksa Avrupa Merkez Bankası'na düşülür.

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
from datetime import date, datetime, time as saat_bilgisi, timedelta
from pathlib import Path

import httpx

BUGUN_ADRESI = "https://www.tcmb.gov.tr/kurlar/today.xml"
KIMLIK = {"User-Agent": "Lotus/1.0 (kisisel sesli asistan)"}
SAKLAMA_GUNU = 30  # kur_arsivi'nde bundan eski günlerin dosyaları (tatil işaretleri dahil) silinir
KISA_SURE = 30 * 60  # bugünün bülteni beklenip gelmediyse (tatil vb.) today.xml'i bu kadar saniyede bir yeniden dene
KULLANICI_BEKLEME = 4.0  # kullanıcı sorduğunda önbellekte yoksa TCMB en fazla bu kadar beklenir (sn)
BASARISIZ_BEKLEME = 30 * 60  # TCMB başarısız olunca bu kadar süre hiç denenmez
ESKI_KUR_SINIRI = 4  # TCMB'ye ulaşılamazken önbellekteki kur, beklenenden en fazla bu kadar gün eskiyse kullanılır
YAYIM_SAATI = saat_bilgisi(15, 45)  # TCMB kurları iş günlerinde ~15:30'da yayımlar (pay bırakıldı)
ZAMAN_ASIMI = httpx.Timeout(20.0, connect=10.0)  # arka planda; TLS el sıkışması tek başına ~3 sn sürebiliyor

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


def beklenen_bulten_tarihi(simdi: datetime) -> date:
    """Şu an yayımlanmış olması beklenen en yeni bültenin tarihi (tatiller bilinmez, hafta sonu bilinir)."""
    g = simdi.date()
    if g.weekday() < 5 and simdi.time() >= YAYIM_SAATI:
        return g
    g -= timedelta(days=1)
    while g.weekday() >= 5:
        g -= timedelta(days=1)
    return g


def sonraki_yayim(simdi: datetime) -> datetime:
    """Bir sonraki yayım anı (iş günü, YAYIM_SAATI)."""
    g = simdi.date()
    if g.weekday() >= 5 or simdi.time() >= YAYIM_SAATI:
        g += timedelta(days=1)
    while g.weekday() >= 5:
        g += timedelta(days=1)
    return datetime.combine(g, YAYIM_SAATI)


class Tcmb:
    def __init__(self, klasor: Path | None = None, get=None, bugun=None, saat=None, simdi=None):
        """klasor: kalıcı arşiv önbelleği (varsayılan veri/kur_arsivi). get: istemci.get yerine (testler).
        simdi: datetime.now yerine; bugun: date.today yerine (verilmezse simdi'den; sadece bugun verilirse
        saat 12:00 sayılır); saat: time.monotonic yerine (testlerde sahte)."""
        if klasor is None:
            from .. import config
            klasor = config.VERI / "kur_arsivi"
        self.klasor = Path(klasor)
        self._get_ozel = get
        self._istemci = None  # tek httpx.Client: bağlantı (TLS) yeniden kullanılır
        if simdi is None:
            simdi = (lambda: datetime.combine(bugun(), saat_bilgisi(12, 0))) if bugun else datetime.now
        self._simdi = simdi
        self._bugun = bugun or (lambda: self._simdi().date())
        self._saat = saat or time.monotonic
        self._son = None      # (zaman, Bulten): today.xml'in son başarılı cevabı
        self._hata = None     # son TCMB hatasının zamanı (BASARISIZ_BEKLEME için)
        self._suren = None    # (Event, kutu): süren today.xml indirmesi (aynı anda ikinci istek atılmaz)
        self._kilit = threading.Lock()
        self._dur = None      # arka plan iş parçacığını durdurma olayı
        self.indirmeler = 0   # testler ve log için
        self.temizle()  # açılışta eski günleri sil

    def bugun(self) -> date:
        return self._bugun()

    # ---- ağ
    def _get(self, adres, **k):
        if self._get_ozel is not None:
            return self._get_ozel(adres, **k)
        with self._kilit:
            if self._istemci is None:
                self._istemci = httpx.Client(headers=KIMLIK, timeout=ZAMAN_ASIMI, follow_redirects=True)
            istemci = self._istemci
        return istemci.get(adres, **k)

    def kapat(self) -> None:
        if self._dur is not None:
            self._dur.set()
        if self._istemci is not None:
            self._istemci.close()

    def beklemede(self) -> bool:
        """TCMB yakın zamanda başarısız oldu, şimdilik denenmiyor mu?"""
        return self._hata is not None and self._saat() - self._hata < BASARISIZ_BEKLEME

    def _basarisiz(self) -> None:
        with self._kilit:
            self._hata = self._saat()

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

    def en_yeni(self, gun_sayisi: int = 10) -> Bulten | None:
        """Önbellekteki en yeni bülten (bellek ya da disk)."""
        bugun = self._bugun()
        aday = self._son[1] if self._son else None
        for i in range(gun_sayisi):
            b = self._onbellekten(bugun - timedelta(days=i))
            if isinstance(b, Bulten):
                return b if aday is None or b.tarih >= aday.tarih else aday
        return aday

    def _indir(self, adres: str):
        self.indirmeler += 1
        try:
            r = self._get(adres, headers=KIMLIK, timeout=ZAMAN_ASIMI, follow_redirects=True)
        except httpx.HTTPError as e:
            raise TcmbHatasi(f"TCMB'ye ulaşılamadı ({type(e).__name__})") from None
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise TcmbHatasi(f"TCMB {r.status_code} döndürdü")
        return ayristir(r.content)

    def _bugunu_indir(self) -> Bulten:
        """today.xml'i indirir, önbelleğe yazar. Hata: TcmbHatasi (ve BASARISIZ_BEKLEME başlar)."""
        try:
            bulten = self._indir(BUGUN_ADRESI)
            if bulten is None:
                raise TcmbHatasi("TCMB bugünün kurlarını vermedi (404)")
        except TcmbHatasi:
            self._basarisiz()
            raise
        except Exception as e:  # noqa: BLE001  beklenmeyen her şey de "ulaşılamadı" sayılır
            self._basarisiz()
            raise TcmbHatasi(f"TCMB'den kur alınamadı ({type(e).__name__})") from None
        with self._kilit:
            self._hata = None
            self._son = (self._saat(), bulten)
            if bulten.tarih <= self._bugun():
                self._onbellege(bulten.tarih, bulten)  # yayımlanmış gün: arşive de koy
        return bulten

    def _bugunu_getir(self, bekle: float | None) -> Bulten:
        """Süren bir indirme varsa ona katılır, yoksa başlatır; en fazla `bekle` sn bekler (None: sonuna kadar).
        Süre dolarsa indirme arkada sürer ve bitince önbelleğe yazar."""
        with self._kilit:
            if self._suren is None:
                olay, kutu = threading.Event(), {}
                self._suren = (olay, kutu)
                threading.Thread(target=self._indirme_isi, args=(olay, kutu), daemon=True,
                                 name="tcmb-indir").start()
            olay, kutu = self._suren
        if not olay.wait(bekle):
            self._basarisiz()  # yavaş: 30 dk TCMB'yi bekletme (indirme yine de biterse kendiliğinden düzelir)
            raise TcmbHatasi(f"TCMB {bekle:g} sn içinde cevap vermedi")
        if "hata" in kutu:
            raise kutu["hata"]
        return kutu["bulten"]

    def _indirme_isi(self, olay, kutu) -> None:
        try:
            kutu["bulten"] = self._bugunu_indir()
        except TcmbHatasi as e:
            kutu["hata"] = e
        finally:
            with self._kilit:
                self._suren = None
            olay.set()

    # ---- veriler
    def guncel_mi(self, bulten: Bulten | None) -> bool:
        return bulten is not None and bulten.tarih >= beklenen_bulten_tarihi(self._simdi())

    def sor(self, bekle="kullanici") -> tuple:
        """(Bulten, not). bekle: "kullanici" (KULLANICI_BEKLEME sn), saniye ya da None (sonuna kadar). Önce önbellek; güncel değilse TCMB (en fazla `bekle` sn). TCMB olmazsa ya da
        beklemedeyse önbellekteki yakın tarihli kur (not: ulaşılamadı açıklaması); o da yoksa TcmbHatasi."""
        if bekle == "kullanici":
            bekle = KULLANICI_BEKLEME
        eldeki = self.en_yeni()
        if self.guncel_mi(eldeki):
            return eldeki, ""
        with self._kilit:
            son = self._son
        if son and self._saat() - son[0] < KISA_SURE:
            return son[1], ""  # TCMB yakın zamanda sorulup en yenisinin bu olduğunu söyledi (tatil vb.)
        if not self.beklemede():
            try:
                return self._bugunu_getir(bekle), ""
            except TcmbHatasi as e:
                hata = e
        else:
            hata = TcmbHatasi("TCMB yakın zamanda cevap vermedi, şimdilik denenmiyor")
        beklenen = beklenen_bulten_tarihi(self._simdi())
        if eldeki is not None and (beklenen - eldeki.tarih).days <= ESKI_KUR_SINIRI:
            return eldeki, ("Merkez Bankası'na (TCMB) şu an ulaşılamadı; önbellekteki son TCMB kuru verildi, "
                            "tarihini söyle.")
        raise hata

    def son_bulten(self, bekle="kullanici") -> Bulten:
        """Son yayımlanan bülten. Olmazsa TcmbHatasi."""
        return self.sor(bekle)[0]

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
        if self.beklemede():
            return None  # TCMB yavaş/ulaşılamıyor: grafik için de bekletme ("yok" da yazma)
        try:
            bulten = self._indir(arsiv_adresi(g))
        except TcmbHatasi:
            self._basarisiz()
            raise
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

    # ---- arka planda güncelleme
    def arka_plan_adimi(self) -> float:
        """Bir güncelleme adımı: gerekiyorsa bugünün kurunu ve grafik arşivini indirir. Sonraki adıma kadar
        beklenecek saniyeyi döndürür."""
        try:
            if not self.guncel_mi(self.en_yeni()) and not self.beklemede():
                self._bugunu_getir(None)
            if self.en_yeni() is not None:
                self.son_gunler(7)  # grafik için arşiv günleri de hazır olsun
        except TcmbHatasi as e:
            logging.warning("TCMB arka plan güncellemesi: %s", e)
        except Exception:  # noqa: BLE001  arka plan iş parçacığı hiçbir koşulda ölmesin
            logging.exception("TCMB arka plan güncellemesi")
        simdi = self._simdi()
        if self.guncel_mi(self.en_yeni()):
            sure = (sonraki_yayim(simdi) - simdi).total_seconds()
        elif self.beklemede():
            sure = BASARISIZ_BEKLEME - (self._saat() - self._hata)
        else:
            sure = KISA_SURE  # beklenen bülten henüz yok (tatil ya da gecikme)
        return min(max(sure, 60.0), 3600.0)  # uyku/hazırda bekletme sonrası saat kaymasın diye en fazla 1 saat

    def arka_planda_baslat(self) -> None:
        """Lotus açılınca: bugünün kurunu ve sonraki yayımları arka planda indir (kullanıcı TCMB'yi beklemesin)."""
        if self._dur is not None:
            return
        self._dur = threading.Event()

        def dongu():
            while not self._dur.is_set():
                self._dur.wait(self.arka_plan_adimi())
        threading.Thread(target=dongu, daemon=True, name="tcmb-arka-plan").start()
