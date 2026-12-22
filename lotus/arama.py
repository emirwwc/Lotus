"""Geçmiş araması (1.4.0 adım 6): konuşma satırları, günlük özetler ve hafıza kayıtları.

- Türkçe eşleştirme: aksansız küçük harf + yaygın eklerin atılması + ünsüz yumuşaması (kitabı -> kitap,
  koşmak/koşu -> koş, kediden -> kedi). Sorgu ve metin aynı kök bulucudan geçer; kökler önek olarak eşleşir.
- Çok kelimeli sorgu VEYA ile aranır, BM25 ile puanlanır; en iyi 10 sonuç.
- Tarih ifadeleri ("dün", "geçen hafta", "Kasım'da", "3 gün önce"...) tarih süzgecine çevrilir.
- Dizin: veri/arama.db (SQLite FTS5). YALNIZ türetilmiştir: asıl kaynak konusmalar/*.jsonl, ozetler.json ve
  hafiza.json. Dizinde metnin kendisi değil yalnız kökleri ve satır konumu durur; sonuç her zaman asıl kaynaktan
  okunup doğrulanır, bu yüzden "unutuldu" satırları ve silinen günler dizin geride kalsa bile dönmez.
  Bozulursa ya da ARAMA_SURUMU değişirse dosya silinip yeniden kurulur. Gizlilik: PRAGMA secure_delete=ON ve FTS5
  'secure-delete' (silinen kökler dizin parçalarından da çıkar); büyük silmeden sonra VACUUM.
- FTS5 yoksa (ya da dizin açılamıyorsa) aynı kök bulucu ve BM25 ile düz aramaya düşer.
"""
import functools
import logging
import math
import re
import sqlite3
import threading
from datetime import date, timedelta

from . import config, kalici

DOSYA = config.VERI / "arama.db"
ARAMA_SURUMU = "1"
SONUC_ADET = 10
ADAY_ADET = 200
VACUUM_ESIGI = 200  # bu kadar dizin satırı silinince VACUUM
_kilit = threading.RLock()
_fts_yok = False  # bu oturumda FTS5 kurulamadı: düz arama

_SADE = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def sade(metin: str) -> str:
    from .yardimci import tr_kucuk
    return tr_kucuk(metin or "").translate(_SADE).replace("̇", "")


# ---------------------------------------------------------------- Türkçe kök bulucu

# Aksansız yazımla ekler (uzundan kısaya denenir). Tam bir çözümleyici değil: arama için aynı sözcüğün farklı
# çekimlerini aynı köke düşürmek yeterli.
_EKLER = sorted(set("""
lerinden larindan lerinde larinda lerine larina lerini larini lerin larin leri lari ler lar
siniz sunuz sinden sundan sinde sunda sine suna sini sunu
imizden umuzdan imizde umuzda imiz umuz iniz unuz miz muz niz nuz
ndan nden dan den tan ten nda nde da de ta te nin nun yla yle la le
mistim mustum mistin mustun misti mustu mis mus miyor muyor iyor uyor yor
acagim ecegim acak ecek mak mek ma me
dim dik din dum duk tim tik tin tum tuk di du ti tu
yi yu ni nu ya ye na ne in un im um si su lik luk li lu siz suz ca ce ki
i u a e m n
""".split()), key=len, reverse=True)
_YUMUSAMA = {"b": "p", "d": "t", "g": "k"}
_EN_KISA = 4  # kök bundan kısa olmaz (kısa sözcük olduğu gibi kalır)
_MASTAR = ("mak", "mek")  # mastar eki 3 harflik fiil kökü bırakabilir: koşmak -> koş, gelmek -> gel
# Sonu ek gibi görünen ama kök olan sözcükler: buraya gelince ek atma durur (haftalar -> hafta, "haf" değil)
ISTISNALAR = frozenset("""
hafta para kitap masa anne baba hava gece sene saat dakika sabah aksam ders sinema muzik telefon oyun okul
araba kahve cay deniz bilgisayar pazartesi sali carsamba persembe cuma cumartesi pazar ocak subat mart nisan
mayis haziran temmuz agustos eylul ekim kasim aralik istanbul ankara izmir kedi kopek film dizi doktor
""".split())

# Aramada anlamsız (soru, dolgu, konuşma fiilleri): sözcüğün aksansız hali bu öneklerden biriyle başlıyorsa atılır
_DURAK_TAM = frozenset("""
ne neydi nedir neler nerede hangi hangisi nasil kim kimdi kac ben benim bana beni sen sana seni onu bunu sunu bu su
o bir ile icin ve veya da de ki mi mu mis mus miydi miydim miydin muydu muydum hakkinda hani sey seyi
zaman zamandi zamanlar lotus lutfen acaba
""".split())
_DURAK_ONEK = ("bahset", "bahsed", "konus", "soyle", "soylemi", "dedim", "demis", "hatirl", "miydi", "muydu",
               "zamand", "biliyor", "dedig", "soyledig")


def kok(kelime: str) -> str:
    return _kok(sade(kelime))


@functools.lru_cache(maxsize=65536)  # aynı sözcükler çok tekrar eder: dizin kurulumu bu sayede hızlanır
def _kok(k: str) -> str:
    for _ in range(4):  # ekler üst üste gelebilir: kitaplarından -> kitap
        if k in ISTISNALAR:
            return k
        korunan = max((len(i) for i in ISTISNALAR if k.startswith(i)), default=0)  # telefonu: "telefon"un altına inme
        for ek in _EKLER:
            en_kisa = max(3 if ek in _MASTAR else _EN_KISA, korunan)
            if k.endswith(ek) and len(k) - len(ek) >= en_kisa:
                k = k[:-len(ek)]
                break
        else:
            break
    if k in ISTISNALAR:
        return k
    if len(k) >= _EN_KISA and k[-1] in _YUMUSAMA:
        k = k[:-1] + _YUMUSAMA[k[-1]]
        if k in ISTISNALAR:
            return k
    return k


def _durak_mi(sozcuk: str) -> bool:
    return sozcuk in _DURAK_TAM or sozcuk.startswith(_DURAK_ONEK)


def kokler(metin: str, sorgu: bool = False) -> list:
    """Metnin kökleri (sırayla, tekrarlı). sorgu=True: soru/dolgu sözcükleri atılır, tekrarsız."""
    sonuc = []
    for w in re.findall(r"\w+", sade(metin)):
        if len(w) < 2 or (sorgu and (_durak_mi(w) or len(w) < 3)):
            continue
        sonuc.append(_kok(w))
    if sorgu:
        return list(dict.fromkeys(k for k in sonuc if len(k) >= 2))
    return sonuc


# ---------------------------------------------------------------- tarih ifadeleri

AYLAR = ["ocak", "subat", "mart", "nisan", "mayis", "haziran", "temmuz", "agustos", "eylul", "ekim", "kasim",
         "aralik"]
_SAYI = {"bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10}
_AY_EK = r"(?:'?(?:da|de|ta|te|nda|nde)|\s+ay(?:i|inda|indaki)?)"


def _ay_araligi(yil: int, ay: int) -> tuple:
    bas = date(yil, ay, 1)
    son = date(yil + (ay == 12), ay % 12 + 1, 1) - timedelta(days=1)
    return bas, son


def _sayi(s: str) -> int:
    return int(s) if s.isdigit() else _SAYI.get(s, 1)


def tarih_araligi(metin: str, bugun: date | None = None, ciplak_ay: bool = False) -> tuple:
    """(baslangic, bitis, kalan_metin): metindeki tarih ifadesi süzgece çevrilir ve metinden çıkarılır. Tarih yoksa
    (None, None, metin). ciplak_ay=True: tek başına ay adı da süzgeç sayılır (modelin ayrı tarih argümanı)."""
    b = bugun or date.today()
    s = sade(metin)
    pazartesi = b - timedelta(days=b.weekday())
    kurallar = [
        (r"\b(\d{4})-(\d{2})-(\d{2})\s*(?:/|\.\.|ile)\s*(\d{4})-(\d{2})-(\d{2})\b",
         lambda m: (date(int(m[1]), int(m[2]), int(m[3])), date(int(m[4]), int(m[5]), int(m[6])))),
        (r"\b(\d{4})-(\d{2})-(\d{2})\b", lambda m: (date(int(m[1]), int(m[2]), int(m[3])),) * 2),
        (r"\b(\d{4})-(\d{2})\b", lambda m: _ay_araligi(int(m[1]), int(m[2]))),
        (r"\b(evvelsi gun|onceki gun|evvelki gun)\b", lambda m: (b - timedelta(days=2),) * 2),
        (r"\b(dun|dunku|dunden)\b", lambda m: (b - timedelta(days=1),) * 2),
        (r"\b(bugun|bugunku|bu gun)\b", lambda m: (b, b)),
        (r"\b(\d+|bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on) gun (once|evvel)\w*",
         lambda m: (b - timedelta(days=_sayi(m[1])),) * 2),
        (r"\b(\d+|bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on) hafta (once|evvel)\w*",
         lambda m: (pazartesi - timedelta(weeks=_sayi(m[1])), pazartesi - timedelta(weeks=_sayi(m[1]) - 1, days=1))),
        (r"\b(\d+|bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on) ay (once|evvel)\w*",
         lambda m: _ay_araligi(*_ay_geri(b, _sayi(m[1])))),
        (r"\bson (\d+|bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on) (gun|hafta|ay)\w*",
         lambda m: (b - timedelta(days=_sayi(m[1]) * {"gun": 1, "hafta": 7, "ay": 30}[m[2]] - 1), b)),
        (r"\b(gecen|onceki) hafta\w*", lambda m: (pazartesi - timedelta(weeks=1), pazartesi - timedelta(days=1))),
        (r"\bbu hafta\w*", lambda m: (pazartesi, b)),
        (r"\b(gecen|onceki) ay\w*", lambda m: _ay_araligi(*_ay_geri(b, 1))),
        (r"\bbu ay\w*", lambda m: (date(b.year, b.month, 1), b)),
        (r"\b(gecen|onceki) (yil|sene)\w*", lambda m: (date(b.year - 1, 1, 1), date(b.year - 1, 12, 31))),
        (r"\bbu (yil|sene)\w*", lambda m: (date(b.year, 1, 1), b)),
        (r"\b(" + "|".join(AYLAR) + r")(?:\s+(\d{4}))?" + (r"(?:" + _AY_EK + r")?" if ciplak_ay else _AY_EK)
         + r"\b",
         lambda m: _ay_araligi(int(m[2]) if m[2] else (b.year if AYLAR.index(m[1]) + 1 <= b.month else b.year - 1),
                               AYLAR.index(m[1]) + 1)),
    ]
    for desen, cevir in kurallar:
        m = re.search(desen, s)
        if m:
            try:
                bas, son = cevir(m)
            except ValueError:
                continue
            kalan = s[:m.start()] + " " + s[m.end():]
            return min(bas, son), max(bas, son), " ".join(kalan.split())
    return None, None, metin


def _ay_geri(b: date, n: int) -> tuple:
    ay = b.month - n
    yil = b.year
    while ay < 1:
        ay += 12
        yil -= 1
    return yil, ay


# ---------------------------------------------------------------- asıl kaynaklar


def _uh():
    from . import uzun_hafiza
    return uzun_hafiza


def _gun_dosyalari() -> list:
    k = _uh().KLASOR
    return sorted(k.glob("*.jsonl")) if k.exists() else []


def _imza(yol) -> str:
    try:
        st = yol.stat()
        return f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return ""


def _ozetler() -> dict:
    yol = _uh().OZETLER
    v = kalici.oku(yol, {}) if yol.exists() else {}
    return v if isinstance(v, dict) else {}


def _hafiza_kayitlari() -> list:
    from . import hafiza as hm
    v = kalici.oku(hm.DOSYA, []) if hm.DOSYA.exists() else []
    return [k for k in v if isinstance(k, dict) and isinstance(k.get("bilgi"), str)] if isinstance(v, list) else []


def _gun_belgeleri(gun: str) -> list:
    """(sira, metin, dis) — o günün görünür (unutulmamış) satırları."""
    satirlar = _uh()._satirlar(date.fromisoformat(gun))
    return [(i, str(s.get("metin", "")), bool(s.get("dis"))) for i, s in enumerate(satirlar) if not s.get("unutuldu")]


# ---------------------------------------------------------------- dizin (FTS5)

_FTS_SQL = ("CREATE VIRTUAL TABLE IF NOT EXISTS belge USING fts5(kokler, tur UNINDEXED, gun UNINDEXED, "
            "sira UNINDEXED, ref UNINDEXED, dis UNINDEXED, tokenize='unicode61')")


def _dosyalari_sil() -> None:
    for ek in ("", "-journal", "-wal", "-shm"):
        try:
            DOSYA.with_name(DOSYA.name + ek).unlink(missing_ok=True)
        except OSError:
            logging.exception("Arama dizini silinemedi")


def _ac() -> sqlite3.Connection:
    DOSYA.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DOSYA, timeout=5)
    try:
        con.execute("PRAGMA secure_delete=ON")  # silinen sayfalar sıfırlanır
        con.execute("PRAGMA journal_mode=DELETE")
        con.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
        surum = con.execute("SELECT v FROM meta WHERE k='surum'").fetchone()
        if surum is not None and surum[0] != ARAMA_SURUMU:
            raise sqlite3.DatabaseError("arama dizini sürümü değişti")
        con.execute(_FTS_SQL)
        if surum is None:  # yeni dizin: ayarlar bir kez yazılır (her açılışta yazılmaz; dosya boşuna değişmesin)
            con.execute("INSERT INTO belge(belge, rank) VALUES('secure-delete', 1)")  # kökler parçalardan da silinir
            con.execute("INSERT OR REPLACE INTO meta VALUES('surum', ?)", (ARAMA_SURUMU,))
        con.execute("SELECT count(*) FROM belge").fetchone()  # bozuk dosya burada yakalanır
        con.commit()
        return con
    except Exception:
        con.close()
        raise


def _baglan() -> sqlite3.Connection | None:
    """Dizine bağlanır; bozuksa ya da sürüm değiştiyse silip yeniden kurar. FTS5 yoksa None (düz arama)."""
    global _fts_yok
    if _fts_yok:
        return None
    for deneme in range(2):
        try:
            return _ac()
        except sqlite3.OperationalError as e:
            if "fts5" in str(e).lower() or "no such module" in str(e).lower():
                logging.warning("SQLite FTS5 yok; düz aramaya geçildi")
                _fts_yok = True
                _dosyalari_sil()
                return None
            hata = e
        except (sqlite3.DatabaseError, OSError) as e:
            hata = e
        logging.warning("Arama dizini açılamadı (%s); yeniden kuruluyor", type(hata).__name__)
        _dosyalari_sil()
    return None


def _belge_ekle(con, tur: str, gun: str, sira: int, ref: str, metin: str, dis: bool) -> None:
    kk = " ".join(kokler(metin))
    if kk:
        con.execute("INSERT INTO belge(kokler, tur, gun, sira, ref, dis) VALUES (?,?,?,?,?,?)",
                    (kk, tur, gun, sira, ref, int(dis)))


def _sil(con, kosul: str, args=()) -> int:
    return con.execute(f"DELETE FROM belge WHERE {kosul}", args).rowcount


def _senkronla(con, zorla=()) -> int:
    """Dizini asıl kaynaklarla eşitler (imzası değişen gün/dosya yeniden dizinlenir). Silinen dizin satırı sayısı."""
    zorla = set(zorla)
    silinen = 0
    meta = dict(con.execute("SELECT k, v FROM meta").fetchall())
    gunler = {}
    for yol in _gun_dosyalari():
        gunler[yol.stem] = _imza(yol)
    for anahtar in [k for k in meta if k.startswith("k:")]:
        gun = anahtar[2:]
        if gun not in gunler:
            silinen += _sil(con, "tur='konusma' AND gun=?", (gun,))
            con.execute("DELETE FROM meta WHERE k=?", (anahtar,))
    for gun, imza in gunler.items():
        if meta.get("k:" + gun) == imza and gun not in zorla:
            continue
        silinen += _sil(con, "tur='konusma' AND gun=?", (gun,))
        for sira, metin, dis in _gun_belgeleri(gun):
            _belge_ekle(con, "konusma", gun, sira, "", metin, dis)
        con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", ("k:" + gun, imza))
    for anahtar, yol, kur in (("ozetler", _uh().OZETLER, _ozetleri_dizinle),
                              ("hafiza", _hafiza_yolu(), _hafizayi_dizinle)):
        imza = _imza(yol)
        if meta.get(anahtar) != imza or anahtar in zorla:
            silinen += _sil(con, "tur=?", ("ozet" if anahtar == "ozetler" else "hafiza",))
            kur(con)
            con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (anahtar, imza))
    con.commit()
    return silinen


def _hafiza_yolu():
    from . import hafiza as hm
    return hm.DOSYA


def _ozetleri_dizinle(con) -> None:
    for gun, o in _ozetler().items():
        if isinstance(o, dict) and o.get("ozet"):
            _belge_ekle(con, "ozet", gun, 0, "", str(o["ozet"]), False)


def _hafizayi_dizinle(con) -> None:
    for k in _hafiza_kayitlari():
        _belge_ekle(con, "hafiza", str(k.get("tarih", "")), 0, str(k.get("id", "")), k["bilgi"], False)


def guncelle(gunler=(), buyuk: bool = False) -> None:
    """Silme/unutmadan sonra çağrılır: verilen günler (ve imzası değişen her şey) hemen yeniden dizinlenir; silinen
    metnin kökleri dizinden anında çıkar. Büyük silmede (ya da çok satır silinince) VACUUM."""
    with _kilit:
        con = _baglan()
        if con is None:
            return
        try:
            silinen = _senkronla(con, zorla=set(gunler) | {"ozetler", "hafiza"})
            if buyuk or silinen >= VACUUM_ESIGI:
                con.execute("VACUUM")
        except sqlite3.DatabaseError:
            logging.warning("Arama dizini güncellenemedi; silinip yeniden kurulacak")
            con.close()
            _dosyalari_sil()
            return
        finally:
            try:
                con.close()
            except Exception:
                pass


def hazirla() -> None:
    """Açılışta arka planda: dizin yoksa ya da geride kaldıysa kurulur (ilk arama beklemesin)."""
    try:
        with _kilit:
            con = _baglan()
            if con is not None:
                try:
                    _senkronla(con)
                finally:
                    con.close()
    except Exception:
        logging.exception("Arama dizini hazırlanamadı")


def dizini_sil() -> None:
    """"Her şeyi unut" + konuşma kayıtları: dizin dosyası tamamen silinir (sonraki aramada boş kurulur)."""
    with _kilit:
        _dosyalari_sil()


# ---------------------------------------------------------------- arama


def _fts_sorgusu(kk: list) -> str:
    return " OR ".join(f'"{k}"*' for k in kk)


def _bm25(belgeler: list, kk: list) -> list:
    """Düz arama: [(puan, belge)] — BM25 (k1=1.2, b=0.75), kökler önek eşleşmesiyle."""
    if not belgeler:
        return []
    ort = sum(len(b["kokler"]) for b in belgeler) / len(belgeler) or 1
    n = len(belgeler)
    df = {k: sum(1 for b in belgeler if any(t.startswith(k) for t in b["kokler"])) for k in kk}
    sonuc = []
    for b in belgeler:
        puan = 0.0
        for k in kk:
            tf = sum(1 for t in b["kokler"] if t.startswith(k))
            if tf:
                idf = math.log((n - df[k] + 0.5) / (df[k] + 0.5) + 1)
                puan += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * len(b["kokler"]) / ort))
        if puan > 0:
            sonuc.append((puan, b))
    sonuc.sort(key=lambda x: (x[0], x[1]["gun"]), reverse=True)  # yüksek puan, eşitlikte yeni gün önce
    return sonuc


def _tum_belgeler(bas, son) -> list:
    belgeler = []
    for yol in _gun_dosyalari():
        if not _aralikta(yol.stem, bas, son):
            continue
        for sira, metin, dis in _gun_belgeleri(yol.stem):
            belgeler.append({"tur": "konusma", "gun": yol.stem, "sira": sira, "ref": "", "kokler": kokler(metin)})
    for gun, o in _ozetler().items():
        if isinstance(o, dict) and o.get("ozet") and _aralikta(gun, bas, son):
            belgeler.append({"tur": "ozet", "gun": gun, "sira": 0, "ref": "", "kokler": kokler(str(o["ozet"]))})
    if bas is None:
        for k in _hafiza_kayitlari():
            belgeler.append({"tur": "hafiza", "gun": str(k.get("tarih", "")), "sira": 0, "ref": str(k.get("id", "")),
                             "kokler": kokler(k["bilgi"])})
    return belgeler


def _aralikta(gun: str, bas, son) -> bool:
    return bas is None or (bas.isoformat() <= gun <= son.isoformat())


def adaylar(kk: list, bas=None, son=None, adet: int = ADAY_ADET) -> list:
    """[{tur, gun, sira, ref}] puan sırasıyla (en iyi önce). Dizin kullanılamazsa düz arama."""
    with _kilit:
        con = _baglan()
        if con is not None:
            try:
                _senkronla(con)
                sql = "SELECT tur, gun, sira, ref, bm25(belge) FROM belge WHERE belge MATCH ?"
                args = [f"kokler: ({_fts_sorgusu(kk)})"]
                if bas is not None:
                    sql += " AND tur != 'hafiza' AND gun BETWEEN ? AND ?"
                    args += [bas.isoformat(), son.isoformat()]
                sql += " ORDER BY bm25(belge), gun DESC LIMIT ?"
                args.append(adet)
                return [{"tur": t, "gun": g, "sira": int(s), "ref": r, "puan": -float(p)}
                        for t, g, s, r, p in con.execute(sql, args)]
            except sqlite3.DatabaseError as e:
                logging.warning("Arama dizini sorgulanamadı (%s); düz aramaya geçiliyor", type(e).__name__)
                con.close()
                con = None
                _dosyalari_sil()
            finally:
                if con is not None:
                    con.close()
    return [dict(b, puan=p) for p, b in _bm25(_tum_belgeler(bas, son), kk)][:adet]


def _cift_puani(liste: list) -> list:
    """Kullanıcı satırı, hemen ardından gelen (eşleşen) cevapla birlikte puanlanır: soru ve cevap bir bütündür
    ('film izledim' -> 'Interstellar'ı izledim' + 'Muhteşem bir film'). Kısa bir cevap, sorunun önüne geçmez."""
    puan = {(a["gun"], a["sira"]): a["puan"] for a in liste if a["tur"] == "konusma"}
    sonuc = []
    for a in liste:
        p = a["puan"]
        if a["tur"] == "konusma":
            p += puan.get((a["gun"], a["sira"] + 1), 0.0)
        sonuc.append(dict(a, toplam=p))
    sonuc.sort(key=lambda a: (a["toplam"], a["gun"]), reverse=True)
    return sonuc


def _satir_metni(s: dict, sinir: int = 300) -> str:
    return str(s.get("metin", ""))[:sinir]


def ara(sorgu: str, tarih: str = "", adet: int = SONUC_ADET) -> dict:
    """{"sonuclar": [metin satırları], "ogeler": [aynı sonuçlar yapılandırılmış: tur, gun, saat, sira, kim, metin,
    dis, alt, id], "bas", "son", "kokler", "hata"}. Sonuçlar asıl kaynaktan doğrulanır (⚙ › Hafıza paneli de
    "ogeler"i kullanır: model ve panel aynı aramadan geçer)."""
    bas = son = None
    if tarih and tarih.strip():
        bas, son, kalan = tarih_araligi(tarih, ciplak_ay=True)
        if bas is None:
            return {"hata": "Tarih 'dün', 'geçen hafta', 'Kasım', '3 gün önce', 'YYYY-AA' ya da 'YYYY-AA-GG' "
                            "biçiminde olmalı."}
    b2, s2, sorgu_kalan = tarih_araligi(sorgu or "")
    if bas is None and b2 is not None:
        bas, son = b2, s2
    kk = kokler(sorgu_kalan if b2 is not None else (sorgu or ""), sorgu=True)
    if not kk and bas is None:
        return {"hata": "Aramak için en az bir anlamlı kelime ya da bir tarih ver."}
    if not kk:
        ikili = _araliktakiler(bas, son, adet)
        return {"sonuclar": [s for s, _ in ikili], "ogeler": [o for _, o in ikili], "bas": bas, "son": son,
                "kokler": kk}
    gun_onbellek, ozetler, hafiza = {}, None, None
    sonuc, ogeler, gosterilen = [], [], set()  # gösterilen: (gün, sıra) — "→" ile gösterilen cevap ayrıca tekrar edilmez
    for a in _cift_puani(adaylar(kk, bas, son)):
        if a["tur"] == "konusma":
            if (a["gun"], a["sira"]) in gosterilen:
                continue
            if a["gun"] not in gun_onbellek:
                gun_onbellek[a["gun"]] = _uh()._satirlar(date.fromisoformat(a["gun"]))
            satirlar = gun_onbellek[a["gun"]]
            satir = _konusma_sonucu(a["gun"], a["sira"], satirlar, kk)
            oge = _konusma_ogesi(a["gun"], a["sira"], satirlar[a["sira"]]) if satir else None
            if satir:
                gosterilen.add((a["gun"], a["sira"]))
                if "\n    → " in satir:
                    gosterilen.add((a["gun"], a["sira"] + 1))
                if "\n    ← " in satir:
                    gosterilen.add((a["gun"], a["sira"] - 1))
        elif a["tur"] == "ozet":
            ozetler = _ozetler() if ozetler is None else ozetler
            o = ozetler.get(a["gun"])
            satir = f"[günlük özet] {a['gun']}: {o['ozet'][:400]}" if isinstance(o, dict) and o.get("ozet") else None
            oge = {"tur": "ozet", "gun": a["gun"], "metin": o["ozet"][:400]} if satir else None
        else:
            hafiza = _hafiza_kayitlari() if hafiza is None else hafiza
            k = next((k for k in hafiza if str(k.get("id", "")) == a["ref"]), None)
            satir = (f"[hafıza · {'tercih' if k.get('tur') == 'tercih' else 'bilgi'}] {k['bilgi']} "
                     f"({k.get('tarih', '')})") if k else None
            oge = {"tur": "hafiza", "alt": "tercih" if k.get("tur") == "tercih" else "bilgi", "id": k.get("id"),
                   "metin": k["bilgi"], "gun": str(k.get("tarih", ""))} if k else None
        if satir and satir not in sonuc:
            sonuc.append(satir)
            ogeler.append(oge)
        if len(sonuc) >= adet:
            break
    return {"sonuclar": sonuc, "ogeler": ogeler, "bas": bas, "son": son, "kokler": kk}


def _konusma_ogesi(gun: str, sira: int, s: dict) -> dict:
    return {"tur": "konusma", "gun": gun, "sira": sira, "saat": str(s.get("saat", "")), "kim": str(s.get("kim", "")),
            "metin": _satir_metni(s), "dis": bool(s.get("dis"))}


def _konusma_sonucu(gun: str, sira: int, satirlar: list, kk: list) -> str | None:
    """Doğrulama: satır hâlâ var, unutulmamış ve sorgunun bir kökünü taşıyor. Yoksa None (asla dönmez)."""
    if not 0 <= sira < len(satirlar):
        return None
    s = satirlar[sira]
    if s.get("unutuldu") or not any(t.startswith(k) for t in kokler(str(s.get("metin", ""))) for k in kk):
        return None
    etiket = "konuşma · dış içerik" if s.get("dis") else "konuşma"
    metin = f"[{etiket}] {gun} {s.get('saat', '')} {s.get('kim', '')}: {_satir_metni(s)}"
    if s.get("kim") == "Sen":
        devam = next((x for x in satirlar[sira + 1:sira + 2] if not x.get("unutuldu") and x.get("kim") == "Lotus"),
                     None)
        if devam is not None:
            metin += f"\n    → {devam.get('kim', '')}{' (dış içerik)' if devam.get('dis') else ''}: {_satir_metni(devam)}"
    elif s.get("kim") == "Lotus" and sira > 0:  # cevabın hangi söze verildiği (ör. filmin adı kullanıcı satırında)
        once = satirlar[sira - 1]
        if once.get("kim") == "Sen" and not once.get("unutuldu"):
            metin += f"\n    ← Sen: {_satir_metni(once)}"
    return metin


def _araliktakiler(bas, son, adet: int) -> list:
    """Yalnız tarih verildiyse: aralıktaki günlerin özetleri, sonra son konuşma satırları. [(satır, öğe)]"""
    sonuc = [(f"[günlük özet] {g}: {o['ozet'][:400]}", {"tur": "ozet", "gun": g, "metin": o["ozet"][:400]})
             for g, o in sorted(_ozetler().items(), reverse=True)
             if isinstance(o, dict) and o.get("ozet") and _aralikta(g, bas, son)][:adet]
    for yol in reversed(_gun_dosyalari()):
        if len(sonuc) >= adet:
            break
        if not _aralikta(yol.stem, bas, son):
            continue
        satirlar = _uh()._satirlar(date.fromisoformat(yol.stem))
        for i in range(len(satirlar) - 1, -1, -1):
            s = satirlar[i]
            if s.get("unutuldu"):
                continue
            etiket = "konuşma · dış içerik" if s.get("dis") else "konuşma"
            sonuc.append((f"[{etiket}] {yol.stem} {s.get('saat', '')} {s.get('kim', '')}: {_satir_metni(s, 200)}",
                          _konusma_ogesi(yol.stem, i, s)))
            if len(sonuc) >= adet:
                break
    return sonuc
