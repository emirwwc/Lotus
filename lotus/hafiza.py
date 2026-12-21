"""Hafıza: Lotus'un kullanıcı hakkında hatırladığı bilgiler ve tercihleri (veri/hafiza.json).

Kayıt biçimi (1.4.0): {"id", "bilgi", "tur", "tarih", "guncelleme", "kaynak"} (+ tercihlerde isteğe bağlı "konu").
- tur: "bilgi" (kullanıcı hakkında bir gerçek: kedisinin adı, doğum günü) ya da "tercih" (hitap şekli, sevdiği/
  sevmediği şeyler, Lotus'tan beklediği davranış: "kısa cevap ver", "bana Emir de").
- tarih: ilk kayıt günü (YYYY-AA-GG; 1.3.0 ile aynı alan), guncelleme: en son söylendiği an (YYYY-AA-GGTSS:DD).
- Aynı bilgi yeniden söylenirse yeni kayıt açılmaz, guncelleme yenilenir.
- Çelişen tercih: aynı konudaki (hitap, cevap uzunluğu ya da modelin verdiği konu) eski tercih SİLİNİR, en yenisi
  kalır. Geçersiz sayıp saklamak yerine silmek seçildi: model talimatında iki çelişen tercih birden görünmesin ve
  kullanıcının vazgeçtiği bir tercih diskte durmasın.
- 1.3.0 kayıtları okunurken dönüştürülür (tur="bilgi", id üretilir) ve dönüşüm hemen yazılır (id'ler kalıcı olsun).
  Eski biçimli dosyanın üzerine ilk kez yazılmadan önce bir kez hafiza.json.1.3.bak kopyası bırakılır (yalnız
  yoksa). Hafızadan silinen bilgi bu kopyadan da silinir. 1.3.0 yeni dosyayı açarsa fazladan
  alanları yok sayar (bilgi/tarih/kaynak aynı adlarla durur).
"""
import logging
import re
import uuid
from datetime import datetime

from . import config, kalici
from .yardimci import hassas_bilgi_mi, tr_kucuk, tr_sade

DOSYA = config.VERI / "hafiza.json"
KAYNAKLAR = ("kullanici", "onayli_dis")
TURLER = ("bilgi", "tercih")
ESKI_YEDEK_EKI = ".1.3.bak"

# Konusu kendiliğinden anlaşılan tercihler (model konu vermese de çelişki yakalansın)
_HITAP = re.compile(r"\b(bana|beni)\b.*\b(de|diye|hitap|seslen\w*|cagir\w*)\b|\bhitap\b|\badim\b.*\b(de|olarak)\b")
_UZUNLUK = re.compile(r"\b(kisa|kisaca|uzun|uzunca|detayli|ayrintili|oz|uzatma|tek cumle\w*)\b.*"
                      r"\b(cevap\w*|yanit\w*|anlat\w*|konus\w*|acikla\w*|soyle\w*|cumle\w*|ver)\b"
                      r"|\b(cevap\w*|yanit\w*)\b.*\b(kisa|uzun|detayli|ayrintili)\b|\buzatma\b")


def normal(metin: str) -> str:
    """Tekrar karşılaştırması için: Türkçe sade küçük harf, noktalama yok, tek boşluk."""
    return " ".join(re.sub(r"[^\w\s]", " ", tr_sade(metin)).split())


def tercih_konusu(metin: str, konu: str = "") -> str:
    """Tercihin konusu (çelişki yakalamak için). Model verdiyse o, yoksa bilinen kalıplar (hitap, cevap uzunluğu)."""
    if konu and konu.strip():
        return "_".join(normal(konu).split())
    s = normal(metin)
    if _UZUNLUK.search(s):
        return "cevap_uzunlugu"
    if _HITAP.search(s):
        return "hitap"
    return ""


# ---------------------------------------------------------------- arama ve modele giden bütçe (1.4.0 adım 4)

BUTCE = 3000  # Gemini talimatındaki hafıza bölümü (karakter): tercihlerin tamamı + sığdığı kadar bilgi
TERCIH_AZAMI = 300  # tek bir tercihin talimattaki en uzun hali (çok uzun bir kayıt bütçeyi yutmasın)
BILGI_AZAMI = 300
ARAMA_ADET = 10
_SORU_KELIMELERI = frozenset(
    "ne neydi nedir neler nerede hangi hangisi nasil kim kimdi kac benim bana beni hakkinda hatirliyor hatirliyormusun "
    "hatirla hatirlat musun misin mi mu bir ile icin ve da de ki sey seyi soyle soyler biliyor biliyormusun bil "
    "kayitli kaydettin hafizanda hafiza hafizada".split())


def kokler(metin: str) -> set:
    """Arama kökleri (tek arama yolu: lotus/arama.py kök bulucusu): soru/dolgu kelimeleri atılır, ekler ve ünsüz
    yumuşaması çözülür (kitap/kitabı, kedimin/kedisinin aynı köke düşer)."""
    from . import arama
    return {k for k in arama.kokler(metin or "", sorgu=True) if k not in _SORU_KELIMELERI}


def metin_kokleri(metin: str) -> list:
    """Bir kaydın/satırın kökleri (sorgu kökleriyle önek olarak karşılaştırılır)."""
    from . import arama
    return arama.kokler(metin or "")


def _puan(sorgu_kokleri: set, metin: str) -> int:
    if not sorgu_kokleri:
        return 0
    kelimeler = metin_kokleri(metin)
    return sum(1 for kok in sorgu_kokleri if any(w.startswith(kok) for w in kelimeler))


def _sira(k: dict) -> str:
    return str(k.get("guncelleme") or k.get("tarih") or "")


def _tercih_mi(k: dict) -> bool:
    return k.get("tur") == "tercih"


def _kisalt(metin: str, sinir: int) -> str:
    metin = " ".join(str(metin).split())
    return metin if len(metin) <= sinir else metin[:sinir - 1].rstrip() + "…"


def ara(kayitlar: list, sorgu: str, adet: int = ARAMA_ADET) -> list:
    """Hafızada arama: konuşma aramasıyla aynı kök bulucu ve BM25 (lotus/arama.py); eşitlikte en yeni önce."""
    from . import arama
    kk = sorted(kokler(sorgu))
    if not kk:
        return []
    belgeler = [{"kayit": k, "gun": _sira(k), "kokler": metin_kokleri(k.get("bilgi", ""))}
                for k in kayitlar if isinstance(k, dict) and str(k.get("bilgi", "")).strip()]
    return [b["kayit"] for _, b in arama._bm25(belgeler, kk)[:adet]]


def talimat_metni(kayitlar: list, baglam: str = "", butce: int = BUTCE) -> str:
    """Gemini talimatına giden hafıza bölümü. Tercihlerin tamamı her zaman; bilgilerden önce bağlamla (son
    konuşmalar) ilgili olanlar, sonra en yeniler, toplam yaklaşık `butce` karakter. Kalan bilgi sayısı yazılır,
    model onlara hafizada_ara ile ulaşır."""
    kayitlar = [k for k in kayitlar if isinstance(k, dict) and str(k.get("bilgi", "")).strip()]
    if not kayitlar:
        return "(henüz bir şey kaydedilmedi)"
    tercihler = sorted((k for k in kayitlar if _tercih_mi(k)), key=_sira)
    bilgiler = [k for k in kayitlar if not _tercih_mi(k)]
    parcalar = []
    if tercihler:
        parcalar.append("Tercihleri (bunlara her zaman uy):")
        parcalar += [f"- {_kisalt(k['bilgi'], TERCIH_AZAMI)}" for k in tercihler]
    not_metni = lambda n: (f"(Burada gösterilmeyen {n} bilgi daha var: aklında olmayan bir şey sorulursa önce "  # noqa: E731
                           "hafizada_ara kullan.)")
    baslik = "Bilgiler:"
    kalan = butce - sum(len(p) + 1 for p in parcalar) - len(baslik) - 1
    if len(bilgiler) > 0:
        kalan -= len(not_metni(len(bilgiler))) + 1  # bilgi dışarıda kalırsa not için yer
    kk = kokler(baglam)
    # önce bağlamla ilgili olanlar, sonra en yeniler; sığmayan ilk satırda durulur (eski kısa kayıtlar araya girmez)
    sirali = sorted(bilgiler, key=lambda k: (_puan(kk, k["bilgi"]), _sira(k)), reverse=True)
    secilen = []
    for k in sirali:
        satir = f"- {_kisalt(k['bilgi'], BILGI_AZAMI)} ({k.get('tarih', '')})"
        if len(satir) + 1 > kalan:
            break
        secilen.append((k, satir))
        kalan -= len(satir) + 1
    if secilen:
        secilen.sort(key=lambda x: _sira(x[0]))  # okunur sıra: eskiden yeniye
        parcalar.append(baslik)
        parcalar += [s for _, s in secilen]
    disarida = len(bilgiler) - len(secilen)
    if disarida:
        parcalar.append(not_metni(disarida))
    return "\n".join(parcalar)


def kisa_metin(kayitlar: list, sinir: int) -> str:
    """Groq'un kısa talimatı için: önce tercihler, sonra en yeni bilgiler, `sinir` karakteri aşmadan."""
    kayitlar = [k for k in kayitlar if isinstance(k, dict) and str(k.get("bilgi", "")).strip()]
    tercihler = sorted((k for k in kayitlar if _tercih_mi(k)), key=_sira, reverse=True)
    bilgiler = sorted((k for k in kayitlar if not _tercih_mi(k)), key=_sira, reverse=True)
    sonuc = []
    for etiket, grup in (("Tercihler: ", tercihler), ("Bilgiler: ", bilgiler)):
        secilen = []
        for k in grup:
            aday = "; ".join(secilen + [_kisalt(k["bilgi"], 90)])
            if len(" ".join(sonuc + [etiket + aday + "."])) > sinir:
                break
            secilen.append(_kisalt(k["bilgi"], 90))
        if secilen:
            sonuc.append(etiket + "; ".join(secilen) + ".")
    return " ".join(sonuc)


def _simdi() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M")


def _yeni_id() -> str:
    return uuid.uuid4().hex[:12]


class Hafiza:
    def __init__(self):
        # bozuksa yedekten açılır; boş listeyle açılıp üzerine yazılmaz (lotus/kalici.py)
        ham = kalici.oku(DOSYA, [])
        self._eski_bicim = any(isinstance(k, dict) and "id" not in k for k in ham)
        self.kayitlar = []
        atlanan = 0
        for k in ham:
            d = self._donustur(k)
            if d is None:
                atlanan += 1
            else:
                self.kayitlar.append(d)
        if atlanan:
            logging.warning("Hafızada okunamayan %d kayıt atlandı", atlanan)
        self.son_islem = ""  # "eklendi" / "guncellendi" / "degistirildi" (araç cevabı için)
        self.son_silinen = []  # çelişen tercih nedeniyle silinen kayıtların metinleri
        if self._eski_bicim and self.kayitlar:  # dönüşüm hemen kalıcı: id'ler her açılışta değişmesin
            try:
                self._yaz()
            except OSError:
                logging.warning("Hafıza yeni biçime yazılamadı (bir sonraki kayıtta denenecek)")
                self._eski_bicim = True

    @staticmethod
    def _donustur(k) -> dict | None:
        """1.3.0 (ya da eksik alanlı) kaydı yeni biçime getirir; bilgi metni yoksa None."""
        if not isinstance(k, dict) or not isinstance(k.get("bilgi"), str) or not k["bilgi"].strip():
            return None
        d = dict(k)  # bilinmeyen alanlar korunur (ileriki sürümler)
        d["id"] = str(d.get("id") or _yeni_id())
        d["tur"] = d.get("tur") if d.get("tur") in TURLER else "bilgi"
        d["tarih"] = str(d.get("tarih") or datetime.now().strftime("%Y-%m-%d"))
        d["guncelleme"] = str(d.get("guncelleme") or d["tarih"])
        d["kaynak"] = d.get("kaynak") if d.get("kaynak") in KAYNAKLAR else "kullanici"
        return d

    def _eski_yedegi_birak(self) -> None:
        """Eski (1.3.0) biçimli dosyanın üzerine ilk yazımdan önce bir kez hafiza.json.1.3.bak (yalnız yoksa)."""
        if not self._eski_bicim:
            return
        self._eski_bicim = False
        yedek = DOSYA.with_name(DOSYA.name + ESKI_YEDEK_EKI)
        if yedek.exists() or not DOSYA.exists():
            return
        eski = kalici.oku(DOSYA, [])
        if eski:
            kalici.yaz(yedek, eski)

    def _yaz(self, silme: bool = False) -> None:
        self._eski_yedegi_birak()
        kalici.yaz(DOSYA, self.kayitlar, silme=silme)

    def ekle(self, bilgi: str, kaynak: str = "kullanici", tur: str = "bilgi", konu: str = "") -> bool:
        """Bilgiyi ya da tercihi kaydeder. Hassas bilgi (şifre, kimlik/kart no, IBAN...) içeriyorsa kaydetmez ve False
        döner. kaynak: "kullanici" ya da "onayli_dis" (dış içerik okunduktan sonra kullanıcı onayıyla). tur: "bilgi"
        ya da "tercih" (geçersizse bilgi). konu: tercihin konusu (aynı konudaki eski tercih silinir).
        Aynı metin zaten varsa yeni kayıt açılmaz, guncelleme yenilenir. Sonuç self.son_islem'de."""
        bilgi = (bilgi or "").strip()
        self.son_islem, self.son_silinen = "", []
        if not bilgi or hassas_bilgi_mi(bilgi) or hassas_bilgi_mi(konu or ""):
            return False
        kaynak = kaynak if kaynak in KAYNAKLAR else "kullanici"
        tur = tur if tur in TURLER else "bilgi"
        anahtar = normal(bilgi)
        for k in self.kayitlar:
            if normal(k["bilgi"]) == anahtar:  # tekrar: yalnız güncelleme zamanı (ve gerekirse türü) yenilenir
                k["guncelleme"] = _simdi()
                if tur == "tercih":
                    k["tur"] = "tercih"
                self.son_islem = "guncellendi"
                self._yaz()
                return True
        yeni = {"id": _yeni_id(), "bilgi": bilgi, "tur": tur, "tarih": datetime.now().strftime("%Y-%m-%d"),
                "guncelleme": _simdi(), "kaynak": kaynak}
        silme = False
        if tur == "tercih":
            ks = tercih_konusu(bilgi, konu)
            if ks:
                yeni["konu"] = ks
                eski = [k for k in self.kayitlar if k["tur"] == "tercih" and tercih_konusu(k["bilgi"], k.get("konu", "")) == ks]
                if eski:
                    self.son_silinen = [k["bilgi"] for k in eski]
                    self.kayitlar = [k for k in self.kayitlar if k not in eski]
                    silme = True  # vazgeçilen tercih yedekte de kalmasın
        self.kayitlar.append(yeni)
        self.son_islem = "degistirildi" if silme else "eklendi"
        self._yaz(silme=silme)
        return True

    def sil(self, anahtar: str) -> int:
        once = len(self.kayitlar)
        aranan = tr_kucuk(anahtar)
        self.kayitlar = [k for k in self.kayitlar if aranan not in tr_kucuk(k["bilgi"])]
        self._yaz(silme=True)  # silinen bilgi yedekte de kalmasın
        self._eski_yedekten_de_sil(lambda k: aranan in tr_kucuk(str(k.get("bilgi", ""))))
        return once - len(self.kayitlar)

    @staticmethod
    def _eski_yedekten_de_sil(silinecek) -> None:
        """Silinen bilgi hafiza.json.1.3.bak'ta da kalmasın (geri dönüş yedeği unutulanı saklamasın)."""
        yedek = DOSYA.with_name(DOSYA.name + ESKI_YEDEK_EKI)
        if not yedek.exists():
            return
        eski = kalici.oku(yedek, [])
        kalan = [k for k in eski if not (isinstance(k, dict) and silinecek(k))]
        if len(kalan) != len(eski):
            kalici.yaz(yedek, kalan, silme=True)

    def tercihler(self) -> list:
        return [k for k in self.kayitlar if k["tur"] == "tercih"]

    def bilgiler(self) -> list:
        return [k for k in self.kayitlar if k["tur"] != "tercih"]

    def ara(self, sorgu: str, adet: int = ARAMA_ADET) -> list:
        return ara(self.kayitlar, sorgu, adet)

    def ozet(self) -> str:
        if not self.kayitlar:
            return "(henüz bir şey kaydedilmedi)"
        return "\n".join(f"- {k['bilgi']} ({k['tarih']})" for k in self.kayitlar)
