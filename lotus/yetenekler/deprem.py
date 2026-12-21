"""Deprem bildirimi: AFAD'ın resmî deprem verisi (ulaşılamazsa Kandilli Rasathanesi).

BU BİR ERKEN UYARI SİSTEMİ DEĞİLDİR: kaynaklar depremi olduktan birkaç dakika sonra yayımlar.

- Arka planda 2 dakikada bir yeni depremlere bakılır. Lotus açılmadan önce olan depremler bildirilmez.
- Eşik (.env): Türkiye'de DEPREM_ESIK (4,5) ve üstü ya da VARSAYILAN_SEHIR'e DEPREM_YAKIN_KM (100) içinde
  DEPREM_YAKIN_ESIK (3,5) ve üstü. DEPREM_BILDIRIM=0 tamamen kapatır.
- Bildirim her zaman HUD kartı olarak görünür. Sesli bildirim takılma altyapısıyla aynı kuyruktan gider;
  SESLI_ESIK (5,0) ve üstü oyun modunda, Lotus meşgulken ya da kullanıcı bilgisayar başında değilken bile
  söylenir; küçükler o sırada sadece kart olur.
- Kaynak yalnızca deprem Kandilli'den geldiyse (AFAD'a ulaşılamadıysa) söylenir ve kartta yazar.
- Aynı deprem iki kez bildirilmez; AFAD ile Kandilli'nin verdiği kayıtlar zaman ±2 dk ve konum ±30 km içindeyse
  aynı deprem sayılır.

Doğrulanmış kaynak biçimleri (2026-12):
- AFAD: https://servisnet.afad.gov.tr/apigateway/deprem/apiv2/event/filter (eski deprem.afad.gov.tr/apiv2 adresi
  buraya yönlendirir). JSON liste; sayılar metin, "date" saat dilimsiz UTC ("2026-12-12T08:24:03").
- Kandilli: http://www.koeri.boun.edu.tr/scripts/lst0.asp (https zaman aşımına uğruyor). windows-1254 metin,
  <pre> içinde sabit sütunlu satırlar; saat Türkiye saati (UTC+3).
"""
import logging
import math
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx

from .. import config, durum, kartlar
from ..onay import Hata
from ..yardimci import tr_sade
from .duygu import ciddi_an
from .takilma import bosta_saniye

AFAD_URL = "https://servisnet.afad.gov.tr/apigateway/deprem/apiv2/event/filter"
KANDILLI_URL = "http://www.koeri.boun.edu.tr/scripts/lst0.asp"
BASLIK = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Lotus"}
TR_SAAT = timezone(timedelta(hours=3))  # Türkiye yaz saati uygulamıyor

ARALIK_SN = 120          # kontrol sıklığı
SESLI_ESIK = 5.0         # bu ve üstü meşgulken / oyun modunda / bilgisayar başında değilken de sesli söylenir
UZAKTA_SN = 120          # takılmayla aynı: bu kadar süre klavye/fare kullanılmadıysa kullanıcı uzakta
ESLESME_SN = 120         # iki kayıt aynı deprem mi: zaman farkı
ESLESME_KM = 30          #                          konum farkı
EN_GEC_DK = 60           # bundan eski depremler (geç yayımlanan/düzeltilen) bildirilmez
SAKLAMA = timedelta(days=2)

# Türkiye'yi kabaca içine alan kutu (Kandilli'de ülke bilgisi yok) ve kutuya giren komşu yerler
TR_KUTU = (35.8, 42.3, 25.6, 44.9)
_YABANCI = ("yunanistan", "iran", "irak", "suriye", "gurcistan", "ermenistan", "bulgaristan", "azerbaycan",
            "nahcivan", "kibris", "girit", "rodos", "sisam", "midilli", "sakiz", "istankoy", "lubnan", "israil",
            "makedonya", "romanya", "rum yonetimi")


@dataclass
class Deprem:
    zaman: datetime          # UTC (saat dilimli)
    enlem: float
    boylam: float
    buyukluk: float
    derinlik: float | None   # km
    yer: str
    kaynak: str              # "AFAD" ya da "Kandilli"
    turkiye: bool
    tur: str = ""            # ML, MW...


# ---------------------------------------------------------------- ayrıştırma


def _sayi(x) -> float | None:
    try:
        sayi = float(str(x).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None
    return sayi if math.isfinite(sayi) else None


def _afad_yeri(metin: str) -> str:
    # "Ege Denizi - [01.49 km] Karaburun (İzmir)" -> "Ege Denizi, Karaburun (İzmir)"
    return re.sub(r"\s*-\s*\[\s*[\d.,]+\s*km\s*\]\s*", ", ", metin).strip(" ,-")


def afad_ayristir(veri) -> list:
    """AFAD JSON listesini Deprem listesine çevirir; eksik/bozuk kayıtlar atlanır."""
    if not isinstance(veri, list):
        return []
    sonuc = []
    for k in veri:
        if not isinstance(k, dict):
            continue
        enlem, boylam, buyukluk = _sayi(k.get("latitude")), _sayi(k.get("longitude")), _sayi(k.get("magnitude"))
        try:
            zaman = datetime.fromisoformat(str(k.get("date", "")).strip().replace("Z", "+00:00"))
        except ValueError:
            continue
        if None in (enlem, boylam, buyukluk) or not (-90 <= enlem <= 90 and -180 <= boylam <= 180):
            continue
        if zaman.tzinfo is None:
            zaman = zaman.replace(tzinfo=timezone.utc)  # AFAD saatleri UTC
        sonuc.append(Deprem(
            zaman=zaman.astimezone(timezone.utc), enlem=enlem, boylam=boylam, buyukluk=buyukluk,
            derinlik=_sayi(k.get("depth")), yer=_afad_yeri(str(k.get("location") or "").strip()) or "Bilinmeyen yer",
            kaynak="AFAD", turkiye=str(k.get("country") or "").strip() == "Türkiye", tur=str(k.get("type") or "")))
    return sonuc


_KANDILLI_SATIR = re.compile(
    r"^(\d{4}\.\d{2}\.\d{2})\s+(\d{2}:\d{2}:\d{2})\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(\d+(?:\.\d+)?)\s+"
    r"(\S+)\s+(\S+)\s+(\S+)\s+(.+?)(?:\s{2,}\S.*)?$")


def _kandilli_turkiye_mi(enlem: float, boylam: float, yer: str) -> bool:
    a, b, c, d = TR_KUTU
    return a <= enlem <= b and c <= boylam <= d and not any(y in tr_sade(yer) for y in _YABANCI)


def kandilli_ayristir(metin: str) -> list:
    """Kandilli lst0.asp metnini Deprem listesine çevirir; biçime uymayan satırlar atlanır.
    Büyüklük: verilen MD/ML/Mw değerlerinin en büyüğü (bildirim için temkinli taraf)."""
    sonuc = []
    for satir in (metin or "").splitlines():
        m = _KANDILLI_SATIR.match(satir.strip())
        if not m:
            continue
        try:
            zaman = datetime.strptime(f"{m[1]} {m[2]}", "%Y.%m.%d %H:%M:%S").replace(tzinfo=TR_SAAT)
        except ValueError:
            continue
        enlem, boylam = float(m[3]), float(m[4])
        degerler = [(_sayi(m[i]), ad) for i, ad in ((6, "MD"), (7, "ML"), (8, "MW"))]
        degerler = [(v, ad) for v, ad in degerler if v is not None and v > 0]
        if not degerler or not (-90 <= enlem <= 90 and -180 <= boylam <= 180):
            continue
        buyukluk, tur = max(degerler)
        yer = re.sub(r"\s+", " ", m[9]).strip().title()
        sonuc.append(Deprem(zaman=zaman.astimezone(timezone.utc), enlem=enlem, boylam=boylam, buyukluk=buyukluk,
                            derinlik=_sayi(m[5]), yer=yer, kaynak="Kandilli",
                            turkiye=_kandilli_turkiye_mi(enlem, boylam, m[9]), tur=tur))
    return sonuc


# ---------------------------------------------------------------- kaynaklar (ağ)


def afad_son(saat: float, min_buyukluk: float) -> list:
    bitis = datetime.now(timezone.utc) + timedelta(minutes=5)  # bilgisayar saati biraz geride olabilir
    baslangic = bitis - timedelta(hours=saat, minutes=5)
    r = httpx.get(AFAD_URL, params={"start": f"{baslangic:%Y-%m-%dT%H:%M:%S}", "end": f"{bitis:%Y-%m-%dT%H:%M:%S}",
                                    "orderby": "timedesc", "minmag": min_buyukluk, "limit": 500},
                  headers=BASLIK, timeout=15, follow_redirects=True)
    r.raise_for_status()
    return afad_ayristir(r.json())


def kandilli_son(saat: float, min_buyukluk: float) -> list:
    r = httpx.get(KANDILLI_URL, headers=BASLIK, timeout=15, follow_redirects=True)
    r.raise_for_status()
    sinir = datetime.now(timezone.utc) - timedelta(hours=saat)
    return [d for d in kandilli_ayristir(r.content.decode("windows-1254", errors="replace"))
            if d.zaman >= sinir and d.buyukluk >= min_buyukluk]


# ---------------------------------------------------------------- hesaplar


def uzaklik_km(enlem1: float, boylam1: float, enlem2: float, boylam2: float) -> float:
    """İki nokta arası büyük daire uzaklığı (haversine)."""
    r = math.radians
    a = (math.sin(r(enlem2 - enlem1) / 2) ** 2
         + math.cos(r(enlem1)) * math.cos(r(enlem2)) * math.sin(r(boylam2 - boylam1) / 2) ** 2)
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


def ayni_deprem(a: Deprem, b: Deprem) -> bool:
    return (abs((a.zaman - b.zaman).total_seconds()) <= ESLESME_SN
            and uzaklik_km(a.enlem, a.boylam, b.enlem, b.boylam) <= ESLESME_KM)


def bildirilmeli(d: Deprem, uzaklik: float | None) -> bool:
    if d.turkiye and d.buyukluk >= config.DEPREM_ESIK:
        return True
    return uzaklik is not None and uzaklik <= config.DEPREM_YAKIN_KM and d.buyukluk >= config.DEPREM_YAKIN_ESIK


def _ondalik(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def _yerel(d: Deprem) -> datetime:
    return d.zaman.astimezone(TR_SAAT)


def kart_verisi(d: Deprem, uzaklik: float | None, sehir: str) -> dict:
    """HUD kartına giden veri. Metinler olduğu gibi gider; HUD bunları yalnızca düz metin olarak yazar."""
    yerel = _yerel(d)
    return {"buyukluk": round(d.buyukluk, 1), "tur": d.tur, "yer": d.yer, "saat": f"{yerel:%H:%M}",
            "tarih": f"{yerel:%d.%m.%Y}", "derinlik": None if d.derinlik is None else round(d.derinlik, 1),
            "uzaklik": None if uzaklik is None else round(uzaklik), "sehir": sehir,
            "kaynak": "" if d.kaynak == "AFAD" else d.kaynak}  # AFAD için kaynak yazılmaz


def bildirim_metni(d: Deprem, uzaklik: float | None, sehir: str) -> str:
    giris = "" if d.kaynak == "AFAD" else f"{d.kaynak}'ye göre "  # AFAD'a ulaşılamadıysa kaynak söylenir
    parca = [f"{giris}{_ondalik(d.buyukluk)} büyüklüğünde deprem", d.yer, f"saat {_yerel(d):%H:%M}"]
    if d.derinlik is not None:
        parca.append(f"derinlik {_ondalik(d.derinlik).replace(',0', '')} km")
    if uzaklik is not None and sehir:
        parca.append(f"{sehir} şehrine yaklaşık {round(uzaklik)} km uzakta")
    return ", ".join(parca) + "."


def talimat(kisa: bool = False) -> str:
    if kisa:
        return ("DEPREM: Deprem bilgisinde kişilik ne olursa olsun şaka yapma; sakin ve kısa konuş, panik yaratma, "
                "tahmin yapma. Bu bir erken uyarı değildir.")
    return ("DEPREM BİLGİSİ: Deprem bildirimi yaparken ya da son_depremler sonucunu anlatırken kişilik modun ve "
            "ruh halin ne olursa olsun şaka, espri ya da abartı yapma. Sakin, kısa ve net konuş, panik yaratma; "
            "hasar, artçı ya da yeni deprem tahmini yapma. Bilgiler AFAD/Kandilli'den gelir ve deprem olduktan "
            "birkaç dakika sonra yayımlanır; bu bir erken uyarı değildir.")


# ---------------------------------------------------------------- takip


class DepremTakip:
    def __init__(self, gonder, musait=lambda: True, kaynaklar=None, simdi=None, konum=None, uzakta=None):
        """gonder(metin): sesli bildirim isteği (takılmayla aynı kuyruk). musait(): Lotus şu an boşta mı.
        kaynaklar: [(ad, fonksiyon(saat, min_buyukluk) -> [Deprem])], sırayla denenir (testlerde sahte verilir).
        konum: (enlem, boylam, şehir adı); verilmezse VARSAYILAN_SEHIR için bir kez aranır.
        uzakta(): kullanıcı bilgisayar başında değil mi (varsayılan: takılmanın kullandığı boşta kalma süresi)."""
        self.gonder = gonder
        self.musait = musait
        self.uzakta = uzakta or (lambda: bosta_saniye() > UZAKTA_SN)
        self.kaynaklar = kaynaklar if kaynaklar is not None else [("AFAD", afad_son), ("Kandilli", kandilli_son)]
        self._simdi = simdi or (lambda: datetime.now(timezone.utc))
        self.acilis = self._simdi()
        self.kayitlar = []  # [{"d": Deprem, "bildirildi": bool}]
        self._konum = konum
        self._konum_son_deneme = 0.0
        self._kilit = threading.Lock()
        if talimat not in durum.ek_talimatlar:
            durum.ek_talimatlar.append(talimat)

    # ---- yardımcılar
    def konum(self):
        if self._konum is None and time.time() - self._konum_son_deneme > 600:
            self._konum_son_deneme = time.time()
            try:
                from ..araclar import konum_bul
                yer = konum_bul(config.VARSAYILAN_SEHIR)
                if yer:
                    self._konum = (float(yer["latitude"]), float(yer["longitude"]), yer.get("name") or config.VARSAYILAN_SEHIR)
            except Exception as e:
                logging.warning("Deprem uzaklığı için şehir konumu bulunamadı: %s", type(e).__name__)
        return self._konum

    def _uzaklik(self, d: Deprem):
        k = self.konum()
        return None if k is None else uzaklik_km(k[0], k[1], d.enlem, d.boylam)

    def mesgul(self) -> bool:
        return durum.oyun_modu or not self.musait()

    def cek(self, saat: float, min_buyukluk: float):
        """(kaynak adı, depremler); hiçbir kaynağa ulaşılamazsa (None, [])."""
        for ad, f in self.kaynaklar:
            try:
                return ad, f(saat, min_buyukluk)
            except Exception as e:
                logging.warning("Deprem kaynağı (%s) okunamadı: %s", ad, e)
        return None, []

    # ---- arka plan
    def basla(self) -> None:
        if config.DEPREM_BILDIRIM:
            threading.Thread(target=self._dongu, daemon=True, name="deprem").start()

    def _dongu(self) -> None:
        while True:
            try:
                self.kontrol()
            except Exception:
                logging.exception("Deprem kontrolü")
            time.sleep(ARALIK_SN)

    def kontrol(self) -> list:
        """Yeni depremlere bakar, gerekenleri bildirir; bildirilenleri döndürür."""
        ad, liste = self.cek(1, min(config.DEPREM_ESIK, config.DEPREM_YAKIN_ESIK))
        if ad is None:
            return []
        simdi = self._simdi()
        bildirilecek = []
        with self._kilit:
            for d in sorted(liste, key=lambda x: x.zaman):
                kayit = next((k for k in self.kayitlar if ayni_deprem(k["d"], d)), None)
                if kayit is None:
                    kayit = {"d": d, "bildirildi": False}
                    self.kayitlar.append(kayit)
                elif d.kaynak == "AFAD" or d.buyukluk > kayit["d"].buyukluk:
                    kayit["d"] = d  # resmî kaynak / düzeltilmiş büyüklük
                if kayit["bildirildi"]:
                    continue
                d = kayit["d"]
                if d.zaman < self.acilis or simdi - d.zaman > timedelta(minutes=EN_GEC_DK):
                    continue  # Lotus açılmadan önceki ya da çok geç gelen deprem
                uzaklik = self._uzaklik(d)
                if bildirilmeli(d, uzaklik):
                    kayit["bildirildi"] = True
                    bildirilecek.append((d, uzaklik))
            self.kayitlar = [k for k in self.kayitlar if simdi - k["d"].zaman <= SAKLAMA]
        for d, uzaklik in bildirilecek:
            self._bildir(d, uzaklik)
        return [d for d, _ in bildirilecek]

    def _bildir(self, d: Deprem, uzaklik) -> None:
        sehir = (self.konum() or (None, None, config.VARSAYILAN_SEHIR))[2]
        ciddi_an()  # bildirim sırasında şakacı duygu (kıskanç, küs, heyecanlı) gösterilmesin
        kartlar.goster("deprem", **kart_verisi(d, uzaklik, sehir))
        if d.buyukluk >= SESLI_ESIK or not (self.mesgul() or self.uzakta()):
            self.gonder(bildirim_metni(d, uzaklik, sehir))

    # ---- araç
    def araclar(self) -> list:
        def son_depremler(saat: int, min_buyukluk: float) -> str:
            """Son depremleri listeler (AFAD, ulaşılamazsa Kandilli). 'Son depremler', 'az önce deprem mi oldu',
            'bugün deprem oldu mu' gibi sorularda kullan. saat: kaç saat geriye bakılsın (1-168; 'az önce' için 1,
            'bugün' için 24); min_buyukluk: en küçük büyüklük (belirtilmediyse 3). Bilgiler deprem olduktan
            birkaç dakika sonra yayımlanır; bu bir erken uyarı değildir."""
            saat = max(1, min(168, int(saat if saat is not None else 24)))
            min_b = max(0.0, min(9.0, float(min_buyukluk if min_buyukluk is not None else 3)))
            ad, liste = self.cek(saat, min_b)
            if ad is None:
                return Hata("Deprem verisine şu an ulaşılamadı (AFAD ve Kandilli).")
            liste = sorted((d for d in liste if d.buyukluk >= min_b), key=lambda d: d.zaman, reverse=True)
            if not liste:
                return f"Son {saat} saatte {_ondalik(min_b)} ve üstü deprem kaydı yok (kaynak: {ad})."
            sehir = (self.konum() or (None, None, config.VARSAYILAN_SEHIR))[2]
            satirlar = []
            for d in liste[:15]:
                u = self._uzaklik(d)
                satirlar.append(f"{_yerel(d):%d.%m %H:%M} — {_ondalik(d.buyukluk)}, {d.yer}"
                                + (f", derinlik {_ondalik(d.derinlik)} km" if d.derinlik is not None else "")
                                + (f", {sehir} şehrine {round(u)} km" if u is not None else ""))
            en_buyuk = max(liste, key=lambda d: d.buyukluk)
            ciddi_an()
            kartlar.goster("deprem", **kart_verisi(en_buyuk, self._uzaklik(en_buyuk), sehir))
            fazla = f" (toplam {len(liste)}, en yeni 15'i)" if len(liste) > 15 else ""
            return (f"Son {saat} saatte {_ondalik(min_b)} ve üstü depremler{fazla}, kaynak {ad}, saatler Türkiye "
                    "saati:\n" + "\n".join(satirlar))

        return [son_depremler]
