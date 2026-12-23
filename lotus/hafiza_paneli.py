"""⚙ › Hafıza paneli (1.4.0 adım 7): HUD'daki listelerin ve düğmelerin Python tarafı.

- Bilgiler / Tercihler: listele (sayfalı), düzenle, sil, hepsini sil. Silme ve düzenleme 5. adımın işlevlerinden
  geçer (unutma.kayitlari_unut / kaydi_duzenle): unutulanlar özeti, .bak yenileme, konuşma satırlarının işaretlenmesi,
  arama dizini. Düzenlemede eski metin unutulmuş sayılır.
- Konuşma kayıtları: günler (sayfalı), bir günün satırları (sayfalı), tek satır silme, gün silme.
  "unutuldu" satırları soluk ve "unutuldu" etiketiyle gösterilir (diskte durduklarını kullanıcı görsün ve isterse
  tamamen silebilsin); aramaya, özete ve modele zaten hiçbir zaman gitmezler.
- Arama: 6. adımdaki arama (arama.ara) — model ve panel aynı yoldan geçer.
- Onay: panel yerel ve kullanıcının kendi eli olduğu için düzenleme ve tek silme ek onay istemez; toplu silmeler
  (hepsini sil, gün sil) ve "her şeyi unut" ekrandaki onay kartından geçer.
- Geri al: tek kayıt/satır silme ve düzenleme hemen UYGULANMAZ, bekletilir (GERI_AL_SURE). Bu sürede listeler ve
  panel araması onu uygulanmış gibi gösterir ama diske, unutulanlara ve arama dizinine hiçbir şey yazılmaz;
  "Geri al" iz bırakmadan iptal eder. Süre dolunca, panel kapanınca, toplu bir işlemden önce ya da Lotus kapanırken
  (bekleyenleri_uygula) uygulanır.
- "unutuldu" satırlarının METNİ panele hiç gönderilmez: yalnız saat ve "unutulan bir satır" bilgisi (tamamen silmek
  için Sil düğmesi kalır).

Panelden gelen hiçbir metin HTML olarak işlenmez (HUD yalnız textContent ile yazar); kimlikler ve günler burada
doğrulanır.
"""
import hashlib
import json
import logging
import re
import secrets
import threading
from datetime import date

from . import unutma
from .onay import RED_MESAJI, secenekli_iste, tikla_iste

SAYFA = 50
EN_FAZLA = 200
KAYNAK_ETIKETI = {"kullanici": "Sen söyledin", "onayli_dis": "Onayladığın dış içerik"}
_GUN = re.compile(r"\d{4}-\d{2}-\d{2}")
_kilit = threading.RLock()  # panel işlemleri sırayla (iki düğmeye art arda basılırsa); kart beklerken TUTULMAZ
_kart_kilidi = threading.Lock()  # panelden aynı anda tek onay kartı
MESGUL = "Başka bir onay kartı açık; önce onu yanıtla. Hiçbir şey silinmedi."


def _kart_acilabilir_mi(onay) -> bool:
    """Açık bir kart varsa panel kartı kuyruğa girmez (düğme 90 sn donmasın): hemen MESGUL döner."""
    return not getattr(onay, "bekliyor", False)
GERI_AL_SURE = 6.5  # sn; HUD bildirimi 6 sn görünür (son anda basılan "Geri al" yarışa düşmesin)
_bekleyen: dict = {}  # belirteç -> {"tur", "uygula", "zamanlayici", ...}
_bekleyen_kilit = threading.Lock()


# ---------------------------------------------------------------- geri al: bekletilen işlemler


def _ertele(tur: str, uygula, **bilgi) -> str:
    belirtec = secrets.token_hex(8)
    z = threading.Timer(GERI_AL_SURE, _uygula, args=(belirtec,))
    z.daemon = True
    with _bekleyen_kilit:
        _bekleyen[belirtec] = dict(bilgi, tur=tur, uygula=uygula, zamanlayici=z)
    z.start()
    return belirtec


def _uygula(belirtec: str) -> bool:
    # _kilit önce alınır: zamanlayıcı bir işlemi uygularken çağrılan bekleyenleri_uygula (ör. Lotus kapanırken)
    # o yazım bitene kadar bekler; yarım kalmış bir işlem olmaz.
    with _kilit:
        with _bekleyen_kilit:
            is_ = _bekleyen.pop(belirtec, None)
        if is_ is None:
            return False
        is_["zamanlayici"].cancel()
        try:
            is_["uygula"]()
        except Exception:
            logging.exception("Bekletilen hafıza işlemi uygulanamadı")
        return True


def geri_al(belirtec) -> dict:
    with _bekleyen_kilit:
        is_ = _bekleyen.pop(str(belirtec or ""), None)
    if is_ is None:
        return {"ok": False, "mesaj": "Geri almak için geç kaldın; işlem uygulandı."}
    is_["zamanlayici"].cancel()
    return {"ok": True, "mesaj": "Geri alındı."}


def bekleyenleri_uygula() -> dict:
    """Süresi dolmamış bütün işlemleri şimdi uygular (panel kapanınca, toplu işlemden önce, Lotus kapanırken)."""
    with _bekleyen_kilit:
        belirtecler = list(_bekleyen)
    adet = sum(1 for b in belirtecler if _uygula(b))
    return {"ok": True, "uygulanan": adet}


def _bekleyenler(tur: str) -> list:
    with _bekleyen_kilit:
        return [dict(i) for i in _bekleyen.values() if i["tur"] == tur]


def _silinecek_kayitlar() -> set:
    return {i["kimlik"] for i in _bekleyenler("kayit_sil")}


def _duzenlemeler() -> dict:
    return {i["kimlik"]: i["yeni"] for i in _bekleyenler("duzenle")}


def _silinecek_satirlar() -> set:
    return {(i["gun"], i["imza"]) for i in _bekleyenler("satir_sil")}


def _uh():
    from . import uzun_hafiza
    return uzun_hafiza


def _uzun():
    return unutma.baglam["uzun"]


def hazir_mi() -> bool:
    return _uzun() is not None


def _sayfa(bas, adet, varsayilan=SAYFA) -> tuple[int, int]:
    try:
        bas = max(0, int(bas or 0))
    except (TypeError, ValueError):
        bas = 0
    try:
        adet = min(EN_FAZLA, max(1, int(adet or varsayilan)))
    except (TypeError, ValueError):
        adet = varsayilan
    return bas, adet


def _gun(gun) -> str | None:
    gun = str(gun or "")
    if not _GUN.fullmatch(gun):
        return None
    try:
        date.fromisoformat(gun)
    except ValueError:
        return None
    return gun


# ---------------------------------------------------------------- bilgiler ve tercihler


def _kayit_ogesi(k: dict) -> dict:
    kaynak = k.get("kaynak") if k.get("kaynak") in KAYNAK_ETIKETI else "kullanici"
    return {"id": str(k.get("id", "")), "bilgi": str(k.get("bilgi", "")),
            "tur": "tercih" if k.get("tur") == "tercih" else "bilgi", "tarih": str(k.get("tarih", "")),
            "guncelleme": str(k.get("guncelleme", "")), "kaynak": kaynak, "kaynak_etiketi": KAYNAK_ETIKETI[kaynak]}


def kayitlar(tur="bilgi", bas=0, adet=SAYFA) -> dict:
    """Bir türün kayıtları, en yeni önce: {'kayitlar', 'toplam', 'bas', 'bilgi', 'tercih'}"""
    hafiza = _uzun().hafiza
    tercih_mi = tur == "tercih"
    silinecek, duzen = _silinecek_kayitlar(), _duzenlemeler()
    hepsi = [dict(k, bilgi=duzen[k.get("id")]) if k.get("id") in duzen else k
             for k in hafiza.kayitlar if isinstance(k, dict) and k.get("id") not in silinecek]
    secili = [k for k in hepsi if (k.get("tur") == "tercih") == tercih_mi]
    secili.sort(key=lambda k: str(k.get("guncelleme") or k.get("tarih") or ""), reverse=True)
    bas, adet = _sayfa(bas, adet)
    tercih = sum(1 for k in hepsi if k.get("tur") == "tercih")
    return {"kayitlar": [_kayit_ogesi(k) for k in secili[bas:bas + adet]], "toplam": len(secili), "bas": bas,
            "bilgi": len(hepsi) - tercih, "tercih": tercih}


def kayit_duzenle(kimlik, metin) -> dict:
    """Doğrulama hemen; yazım GERI_AL_SURE sonra (geri alınabilir). {'ok', 'mesaj', 'kayit', 'geri'}"""
    kimlik, yeni = str(kimlik or ""), " ".join(str(metin or "").split())
    hafiza = _uzun().hafiza
    if kimlik in _silinecek_kayitlar():
        return {"ok": False, "mesaj": "Bu kayıt silinmek üzere."}
    hata = unutma.duzenleme_hatasi(hafiza, kimlik, yeni)
    if hata:
        return {"ok": False, "mesaj": hata}
    k = next(k for k in hafiza.kayitlar if k.get("id") == kimlik)
    onceki = _duzenlemeler().get(kimlik, k["bilgi"])
    if yeni == onceki:
        return {"ok": True, "mesaj": "Değişiklik yok.", "kayit": _kayit_ogesi(dict(k, bilgi=onceki))}
    for i in _bekleyenler("duzenle"):  # aynı kayda art arda düzenleme: önceki bekleyen hemen uygulanır
        if i["kimlik"] == kimlik:
            bekleyenleri_uygula()
            break

    def uygula():
        sonuc = unutma.kaydi_duzenle(_uzun().hafiza, kimlik, yeni)
        if not sonuc.get("ok"):
            logging.warning("Bekletilen düzenleme uygulanamadı")
    geri = _ertele("duzenle", uygula, kimlik=kimlik, yeni=yeni)
    return {"ok": True, "mesaj": "Değiştirildi.", "geri": geri, "kayit": _kayit_ogesi(dict(k, bilgi=yeni))}


def kayit_sil(kimlik) -> dict:
    """Tek kayıt: ek onay yok (kullanıcının kendi eli); GERI_AL_SURE sonra uygulanır. Konuşma satırları silinmez,
    "unutuldu" diye işaretlenir."""
    kimlik = str(kimlik or "")
    hafiza = _uzun().hafiza
    if kimlik in _silinecek_kayitlar() or not any(k.get("id") == kimlik for k in hafiza.kayitlar):
        return {"ok": False, "mesaj": "Bu kayıt artık yok (başka bir yerden silinmiş olabilir)."}
    if kimlik in _duzenlemeler():
        bekleyenleri_uygula()  # önce bekleyen düzenleme yazılsın, sonra (yeni metniyle) silinsin

    def uygula():
        h = _uzun().hafiza
        k = next((k for k in h.kayitlar if k.get("id") == kimlik), None)
        if k is not None:
            unutma.kayitlari_unut(h, [k])
            unutma.baglami_yenile()
    geri = _ertele("kayit_sil", uygula, kimlik=kimlik)
    return {"ok": True, "mesaj": "Silindi.", "geri": geri}


def hepsini_sil(onay, tur="bilgi") -> dict:
    """Bir türün bütün kayıtları: onay kartı (seçenek: bunları taşıyan konuşma satırlarını da sil)."""
    if onay is None:
        return {"ok": False, "mesaj": "Onay sorulamıyor; hiçbir şey silinmedi."}
    bekleyenleri_uygula()
    if not _kart_acilabilir_mi(onay) or not _kart_kilidi.acquire(blocking=False):
        return {"ok": False, "mesgul": True, "mesaj": MESGUL}
    try:
        with _kilit:
            hafiza = _uzun().hafiza
            tercih_mi = tur == "tercih"
            adaylar = [k for k in hafiza.kayitlar if (k.get("tur") == "tercih") == tercih_mi]
            ad = "tercih" if tercih_mi else "bilgi"
            if not adaylar:
                return {"ok": False, "mesaj": f"Silinecek {ad} yok."}
            metinler = [k["bilgi"] for k in adaylar]
            eslesir = unutma.satir_eslestirici([], metinler)
            konusma = unutma.konusmada_bul(eslesir)
            satir = sum(len(v) for v in konusma.values())
        secenekler = [("konusma", f"Konuşma kayıtlarından da sil ({satir} satır, {len(konusma)} günün özeti)")] \
            if satir else []
        ayrinti = (unutma.kart_listesi(adaylar) + f"\n\nBu {len(adaylar)} {ad} hafızadan ve yedeklerinden silinecek."
                   + (" Kutuyu işaretlemezsen konuşma kaydındaki satırlar diskte kalır ama Lotus onları artık "
                      "kullanmaz." if satir else ""))
        # Kart beklerken panel kilidi tutulmaz: liste, düzenleme ve tek silme düğmeleri donmaz
        evet, secilen = secenekli_iste(onay, f"Bütün {ad}ler silinsin mi? ({len(adaylar)} kayıt)", ayrinti,
                                       secenekler, ("Hepsini sil", "Vazgeç"), yalniz_tikla=True)  # geri alınamaz
        if not evet:
            return {"ok": False, "mesaj": "Vazgeçildi; hiçbir şey silinmedi."}
        sil = "konusma" in secilen
        bekleyenleri_uygula()
        with _kilit:  # kart açıkken değişmiş olabilir: yalnız kartta gösterilip hâlâ duran kayıtlar silinir
            duran = {x.get("id") for x in hafiza.kayitlar}
            adaylar = [k for k in adaylar if k.get("id") in duran]
            if not adaylar:
                return {"ok": False, "mesaj": f"Silinecek {ad} kalmadı; kart açıkken silinmişler."}
            metinler = [k["bilgi"] for k in adaylar]
            eslesir = unutma.satir_eslestirici([], metinler)
            konusma = unutma.konusmada_bul(eslesir)
            silinen = unutma.kayitlari_unut(hafiza, adaylar, eslesir, konusmayi_sil=sil, konusma=konusma)
            unutma.baglami_yenile()
    finally:
        _kart_kilidi.release()
    mesaj = f"{len(adaylar)} {ad} silindi."
    if sil:
        mesaj += f" Konuşma kayıtlarından {silinen} satır da silindi."
    return {"ok": True, "mesaj": mesaj}


def her_seyi_unut(onay) -> dict:
    """5. adımdaki 'her şeyi unut' kartıyla aynı akış."""
    if onay is None:
        return {"ok": False, "mesaj": "Onay sorulamıyor; hiçbir şey silinmedi."}
    from . import durum
    bekleyenleri_uygula()
    if not _kart_acilabilir_mi(onay) or not _kart_kilidi.acquire(blocking=False):
        return {"ok": False, "mesgul": True, "mesaj": MESGUL}
    try:
        evet, secilen = unutma.her_seyi_unut_sor(_uzun().hafiza, onay, panel=True)  # kart beklerken kilit tutulmaz
        if not evet:
            return {"ok": False, "mesaj": "Vazgeçildi; hiçbir şey silinmedi."}
        bekleyenleri_uygula()
        with _kilit:
            cevap = unutma.her_seyi_unut_uygula(_uzun().hafiza, secilen, model_notu=False)
    finally:
        _kart_kilidi.release()
    if durum.live_oturumu is not None:
        cevap += " Sesli oturum, şu anki cevaptan sonra temiz bir bağlamla yeniden başlayacak."
    return {"ok": True, "mesaj": cevap}


# ---------------------------------------------------------------- konuşma kayıtları


def _imza(s: dict) -> str:
    """Satırın kısa özeti: silinecek satırın listelendiği satırla aynı olduğunu doğrular (dosya bu arada
    değiştiyse yanlış satır silinmesin)."""
    return hashlib.sha256(json.dumps(s, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def gunler(bas=0, adet=SAYFA) -> dict:
    """Konuşma kaydı olan günler, en yeni önce: {'gunler': [{gun, satir, unutulan, ozet}], 'toplam', 'bas'}"""
    uh, uzun = _uh(), _uzun()
    dosyalar = sorted(uh.KLASOR.glob("*.jsonl"), reverse=True) if uh.KLASOR.exists() else []
    dosyalar = [p for p in dosyalar if _gun(p.stem)]
    bas, adet = _sayfa(bas, adet)
    sonuc, silinecek = [], _silinecek_satirlar()
    for p in dosyalar[bas:bas + adet]:
        satirlar = [s for s in uh._satirlar(date.fromisoformat(p.stem)) if (p.stem, _imza(s)) not in silinecek]
        o = uzun.ozetler.get(p.stem)
        unutulan = sum(1 for s in satirlar if s.get("unutuldu"))
        sonuc.append({"gun": p.stem, "satir": len(satirlar) - unutulan, "unutulan": unutulan,
                      "ozet": str(o.get("ozet", ""))[:300] if isinstance(o, dict) else ""})
    return {"gunler": sonuc, "toplam": len(dosyalar), "bas": bas}


def gun_ac(gun, bas=0, adet=EN_FAZLA) -> dict:
    """Bir günün satırları: {'gun', 'satirlar': [{sira, saat, kim, metin, dis, unutuldu, imza}], 'toplam', 'ozet'}
    "unutuldu" satırının metni (ve kim/dış bilgisi) DÖNMEZ: yalnız saat, unutuldu=True ve silmek için imza.
    Silinmek üzere bekleyen satırlar listede yoktur; sira dosyadaki gerçek sıradır."""
    gun = _gun(gun)
    if gun is None:
        return {"ok": False, "mesaj": "Geçersiz gün."}
    silinecek = _silinecek_satirlar()
    satirlar = [(i, s) for i, s in enumerate(_uh()._satirlar(date.fromisoformat(gun)))
                if (gun, _imza(s)) not in silinecek]
    bas, adet = _sayfa(bas, adet, EN_FAZLA)
    o = _uzun().ozetler.get(gun)
    return {"ok": True, "gun": gun, "toplam": len(satirlar), "bas": bas,
            "ozet": str(o.get("ozet", "")) if isinstance(o, dict) else "",
            "satirlar": [_satir_ogesi(i, s) for i, s in satirlar[bas:bas + adet]]}


def _satir_ogesi(i: int, s: dict) -> dict:
    if s.get("unutuldu"):
        return {"sira": i, "saat": str(s.get("saat", "")), "kim": "", "metin": "", "dis": False, "unutuldu": True,
                "imza": _imza(s)}
    return {"sira": i, "saat": str(s.get("saat", "")), "kim": str(s.get("kim", "")), "metin": str(s.get("metin", "")),
            "dis": bool(s.get("dis")), "unutuldu": False, "imza": _imza(s)}


def satir_sil(gun, sira, imza) -> dict:
    """Tek satır: ek onay yok, GERI_AL_SURE sonra uygulanır (geri alınabilir)."""
    gun = _gun(gun)
    if gun is None:
        return {"ok": False, "mesaj": "Geçersiz gün."}
    imza = str(imza or "")
    if (gun, imza) in _silinecek_satirlar() or not any(_imza(s) == imza for s in
                                                        _uh()._satirlar(date.fromisoformat(gun))):
        return {"ok": False, "mesaj": "Bu satır artık yok (dosya değişmiş olabilir); listeyi yeniliyorum."}
    geri = _ertele("satir_sil", lambda: _satir_sil_hemen(gun, sira, imza), gun=gun, imza=imza, sira=sira)
    return {"ok": True, "mesaj": "Satır silindi.", "geri": geri}


def _satir_sil_hemen(gun, sira, imza) -> dict:
    """Satır dosyadan silinir; günün özetinden onu taşıyan cümleler çıkar, arama dizini güncellenir; bugünse
    oturumun bellekteki geçmişinden de çıkar."""
    uh = _uh()
    with _kilit:
        satirlar = uh._satirlar(date.fromisoformat(gun))
        try:
            i = int(sira)
        except (TypeError, ValueError):
            i = -1
        if not (0 <= i < len(satirlar) and _imza(satirlar[i]) == str(imza)):
            i = next((j for j, s in enumerate(satirlar) if _imza(s) == str(imza)), -1)  # dosya bu arada değiştiyse
        if i < 0:
            return {"ok": False, "mesaj": "Bu satır artık yok (dosya değişmiş olabilir); listeyi yeniliyorum."}
        metin = str(satirlar[i].get("metin", ""))
        unutma.konusmayi_duzenle({gun: [i]}, sil=True)
        unutma.ozetleri_temizle([gun], unutma.satir_eslestirici([], [metin]))
        from . import arama
        arama.guncelle([gun])
        if gun == date.today().isoformat():
            from .yardimci import hassas_maskele
            if unutma.gecmisten_cikar(lambda m: hassas_maskele(str(m)) == metin or str(m) == metin):
                unutma.baglami_yenile()
    return {"ok": True, "mesaj": "Satır silindi."}


def gun_sil(onay, gun) -> dict:
    """Bütün bir gün: onay kartı."""
    gun = _gun(gun)
    if gun is None:
        return {"ok": False, "mesaj": "Geçersiz gün."}
    if onay is None:
        return {"ok": False, "mesaj": "Onay sorulamıyor; hiçbir şey silinmedi."}
    uh = _uh()
    bekleyenleri_uygula()
    if not _kart_acilabilir_mi(onay) or not _kart_kilidi.acquire(blocking=False):
        return {"ok": False, "mesgul": True, "mesaj": MESGUL}
    try:
        with _kilit:
            if not (uh.KLASOR / f"{gun}.jsonl").exists():
                return {"ok": False, "mesaj": "Bu günün kaydı artık yok."}
            adet = len(uh._satirlar(date.fromisoformat(gun)))
        g = date.fromisoformat(gun)
        evet = tikla_iste(onay, f"{g:%d.%m.%Y} gününün konuşma kaydı silinsin mi?",  # kart beklerken kilit yok
                          f"{adet} satır ve o günün özeti silinecek. Hafızadaki bilgilere dokunulmaz. Geri alınamaz.")
        if not evet:
            return {"ok": False, "mesaj": "Vazgeçildi; hiçbir şey silinmedi."}
        bekleyenleri_uygula()
        with _kilit:
            if not (uh.KLASOR / f"{gun}.jsonl").exists():
                return {"ok": False, "mesaj": "Bu günün kaydı artık yok."}
            _uzun().gunleri_sil([gun])
    finally:
        _kart_kilidi.release()
    return {"ok": True, "mesaj": f"{g:%d.%m.%Y} günü silindi."}


# ---------------------------------------------------------------- arama


def ara(sorgu, tarih="") -> dict:
    """6. adımdaki arama: {'ok', 'sonuclar': [{tur, gun, saat, sira, kim, metin, dis, alt, id}], 'mesaj'}"""
    from . import arama
    sorgu, tarih = str(sorgu or "").strip()[:200], str(tarih or "").strip()[:40]
    if not sorgu and not tarih:
        return {"ok": True, "sonuclar": [], "mesaj": ""}
    r = arama.ara(sorgu, tarih, adet=30)
    if r.get("hata"):
        return {"ok": False, "sonuclar": [], "mesaj": r["hata"]}
    aralik = ""
    if r.get("bas") is not None:
        b, s = r["bas"], r["son"]
        aralik = f"{b:%d.%m.%Y}" if b == s else f"{b:%d.%m.%Y} – {s:%d.%m.%Y}"
    silinecek, duzen = _silinecek_kayitlar(), _duzenlemeler()
    silinecek_satir = {(i["gun"], int(i["sira"])) for i in _bekleyenler("satir_sil")
                       if str(i.get("sira", "")).lstrip("-").isdigit()}
    ogeler = []
    for o in r.get("ogeler", []):
        if not o or (o["tur"] == "hafiza" and o.get("id") in silinecek) \
                or (o["tur"] == "konusma" and (o["gun"], o.get("sira")) in silinecek_satir):
            continue
        if o["tur"] == "hafiza" and o.get("id") in duzen:
            o = dict(o, metin=duzen[o["id"]])
        ogeler.append(o)
    return {"ok": True, "sonuclar": ogeler, "aralik": aralik,
            "mesaj": "" if ogeler else "Bununla ilgili bir şey bulamadım."}
