"""Unutma (1.4.0 adım 5): hafızadan seçerek silme, her şeyi unutma, son söyleneni unutma ve "unutulanlar" listesi.

- Unutulanlar listesi (veri/unutulanlar.json) silinen bilginin METNİNİ saklamaz: yalnız normalize metnin tuzlu
  SHA-256 özeti ve tarih. Tuz kurulum başına rastgeledir ve aynı dosyada durur: özetten metin geri çıkarılamaz ama
  aday bir cümleyle karşılaştırılabilir (günlük özet unutulanı yeniden eklemesin diye).
- Model bir bilgiyi farklı sözcüklerle yeniden çıkarabileceği için yalnız özet karşılaştırması yetmez: unutulan
  bilgiyi taşıyan konuşma satırları "unutuldu" diye işaretlenir. İşaretli satırlar günlük özete, konuşma aramasına ve
  gün hatırlamaya kaynak olmaz (kullanıcı "konuşma kayıtlarından da sil" derse tamamen silinir).
- Bağlam: unutulan şey o anki sohbetin bağlamında da durur. durum.baglam_nesli artırılır; klasik sohbet bir sonraki
  soruda yeniden kurulur, Canlı oturum cevaptan sonra kapanıp temiz talimatla yeniden açılır (Canlı oturumun kendi
  bağlamından tek bir cümle silinemez).
"""
import hashlib
import json
import logging
import os
import re
import secrets
from datetime import date, datetime

from . import config, durum, kalici
from . import hafiza as hm

DOSYA = config.VERI / "unutulanlar.json"
EN_AZ_HARF = 3
KART_SATIRI = 20  # onay kartında listelenen en fazla aday
_KISA_ON_EKLER = re.compile(r"^(kullanici(nin)?|benim|bana|beni)\s+")
_UNUT = re.compile(r"\bunut\w*|\bsil\w*")

# main.py bağlar: konuşma geçmişi (oturumun bellekteki listesi) ve uzun hafıza (günlük özetler)
baglam = {"gecmis": None, "uzun": None}


def bagla(gecmis=None, uzun=None) -> None:
    if gecmis is not None:
        baglam["gecmis"] = gecmis
    if uzun is not None:
        baglam["uzun"] = uzun


# ---------------------------------------------------------------- unutulanlar (tuzlu özet)


def _anahtar(metin: str) -> str:
    s = hm.normal(metin)
    for _ in range(2):
        s = _KISA_ON_EKLER.sub("", s)
    return s


def _oku() -> dict:
    veri = kalici.oku(DOSYA, {})
    if not isinstance(veri, dict) or not isinstance(veri.get("tuz"), str) or len(veri["tuz"]) < 16:
        veri = {"tuz": secrets.token_hex(16), "kayitlar": []}
    if not isinstance(veri.get("kayitlar"), list):
        veri["kayitlar"] = []
    return veri


def _ozet(tuz: str, metin: str) -> str:
    return hashlib.sha256((tuz + "\x00" + _anahtar(metin)).encode("utf-8")).hexdigest()


def unutulanlara_ekle(metinler) -> None:
    metinler = [m for m in metinler if _anahtar(m)]
    if not metinler:
        return
    veri = _oku()
    var = {k.get("ozet") for k in veri["kayitlar"] if isinstance(k, dict)}
    bugun = date.today().isoformat()
    for m in metinler:
        oz = _ozet(veri["tuz"], m)
        if oz not in var:
            veri["kayitlar"].append({"ozet": oz, "tarih": bugun})
            var.add(oz)
    kalici.yaz(DOSYA, veri)


def unutuldu_mu(metin: str) -> bool:
    if not DOSYA.exists():
        return False
    veri = _oku()
    oz = _ozet(veri["tuz"], metin)
    return any(isinstance(k, dict) and k.get("ozet") == oz for k in veri["kayitlar"])


def unutulanlardan_cikar(metin: str) -> None:
    """Kullanıcı unuttuğu bir şeyi kendisi yeniden kaydettirirse (hafizaya_kaydet) listeden çıkar."""
    if not DOSYA.exists():
        return
    veri = _oku()
    oz = _ozet(veri["tuz"], metin)
    kalan = [k for k in veri["kayitlar"] if not (isinstance(k, dict) and k.get("ozet") == oz)]
    if len(kalan) != len(veri["kayitlar"]):
        veri["kayitlar"] = kalan
        kalici.yaz(DOSYA, veri, silme=True)


# ---------------------------------------------------------------- eşleşme


def sorgu_kokleri(sorgu: str) -> list:
    """Silme sorgusunun kökleri; soru/dolgu kelimeleri ve 'unut/sil' atılır."""
    return sorted(k for k in hm.kokler(sorgu) if not _UNUT.fullmatch(k) and k not in ("unu", "sil"))


def _kelimeler(metin: str) -> list:
    """Metnin kökleri (sorgu kökleriyle aynı kök bulucudan: lotus/arama.py)."""
    return hm.metin_kokleri(metin)


def _hepsi_var(kokler, metin: str) -> bool:
    w = _kelimeler(metin)
    return bool(kokler) and all(any(x.startswith(k) for x in w) for k in kokler)


def kayit_eslesir(kokler, metin: str) -> bool:
    return _hepsi_var(kokler, metin)


def satir_eslesir(metin: str, sorgu_kok: list, bilgiler: list) -> bool:
    """Konuşma satırı unutulan bilgiyi taşıyor mu: sorgunun bütün kökleri geçiyor ya da silinen bir kaydın köklerinin
    en az %60'ı (en az 2'si; tek köklü kayıtta 1) geçiyor."""
    return satir_eslestirici(sorgu_kok, bilgiler)(metin)


def satir_eslestirici(sorgu_kok, bilgiler):
    """satir_eslesir'in hızlı hali: kayıtların kökleri bir kez çıkarılır, satırın köklerinin önekleri bir sözlükte
    aranır (500 kayıt x 50.000 satır da saniyeler içinde biter). Kural aynıdır."""
    sorgu_kok = list(sorgu_kok or [])
    gerekli, dizin = [], {}
    for i, b in enumerate(bilgiler):
        kk = hm.kokler(b)
        gerekli.append(max(1 if len(kk) == 1 else 2, -(-len(kk) * 6 // 10)) if kk else 0)
        for k in kk:
            dizin.setdefault(k, []).append(i)

    def eslesir(metin: str) -> bool:
        if sorgu_kok and _hepsi_var(sorgu_kok, metin):
            return True
        if not dizin:
            return False
        bulunan = {}
        for x in _kelimeler(metin):
            for n in range(1, len(x) + 1):
                for i in dizin.get(x[:n], ()):
                    bulunan.setdefault(i, set()).add(x[:n])
        return any(len(kk) >= gerekli[i] > 0 for i, kk in bulunan.items())
    return eslesir


# ---------------------------------------------------------------- ortak akışlar (araçlar ve ⚙ › Hafıza paneli)


def kayitlari_unut(hafiza, adaylar: list, eslesir=None, konusmayi_sil: bool = False, konusma=None) -> int:
    """Kayıtları hafızadan çıkarır ve unutur: hafıza ile .bak yenilenir, 1.3 yedeğinden de silinir, metinler
    unutulanlar özetine girer, bilgiyi taşıyan konuşma satırları işaretlenir (konusmayi_sil: silinir ve günün özet
    cümleleri temizlenir), oturum geçmişinden çıkar, arama dizini hemen güncellenir. Silinen konuşma satırı sayısı."""
    metinler = [k["bilgi"] for k in adaylar]
    if eslesir is None:
        eslesir = satir_eslestirici([], metinler)
    if konusma is None:
        konusma = konusmada_bul(eslesir)
    idler = {k.get("id") for k in adaylar}
    hafiza.kayitlar = [k for k in hafiza.kayitlar if k.get("id") not in idler]
    hafiza._yaz(silme=True)  # silinen bilgi .bak'ta da kalmasın
    hafiza._eski_yedekten_de_sil(lambda k: str(k.get("bilgi", "")) in metinler)
    unutulanlara_ekle(metinler)
    silinen = _konusmayi_unut(konusma, eslesir, konusmayi_sil)
    return silinen


def _konusmayi_unut(konusma: dict, eslesir, sil: bool) -> int:
    silinen = 0
    if sil:
        silinen = konusmayi_duzenle(konusma, sil=True)
        ozetleri_temizle(konusma.keys(), eslesir)
    elif konusma:
        konusmayi_duzenle(konusma, sil=False)  # günlük özet ve arama bunları bir daha kullanmasın
    gecmisten_cikar(eslesir)
    from . import arama
    arama.guncelle(konusma.keys())  # silinen/işaretlenen satırlar ve kayıtlar arama dizininden de hemen çıksın
    return silinen


def duzenleme_hatasi(hafiza, kimlik: str, yeni: str) -> str | None:
    """Düzenleme geçersizse kullanıcıya söylenecek neden; geçerliyse None (hiçbir şey yazmaz)."""
    yeni = " ".join(str(yeni or "").split())
    k = next((k for k in hafiza.kayitlar if k.get("id") == kimlik), None)
    if k is None:
        return "Bu kayıt artık yok (başka bir yerden silinmiş olabilir)."
    if not yeni:
        return "Kayıt boş olamaz; silmek istiyorsan Sil düğmesini kullan."
    if len(yeni) > hm.BILGI_AZAMI:
        return f"Kayıt en fazla {hm.BILGI_AZAMI} harf olabilir."
    if hm.hassas_bilgi_mi(yeni):
        return "Bu metin şifre, kimlik ya da kart numarası gibi hassas bir bilgi içeriyor; hafızaya yazmadım."
    if any(x is not k and hm.normal(x["bilgi"]) == hm.normal(yeni) for x in hafiza.kayitlar):
        return "Bu bilgi hafızada zaten var."
    return None


def kaydi_duzenle(hafiza, kimlik: str, yeni: str) -> dict:
    """Kaydın metnini değiştirir; ESKİ metin unutulmuş sayılır (unutulanlar, .bak ve 1.3 yedeği, onu taşıyan konuşma
    satırları işaretlenir, arama dizini). Kimlik, tür, kaynak ve ilk tarih korunur. {'ok', 'mesaj', 'kayit'}"""
    yeni = " ".join(str(yeni or "").split())
    hata = duzenleme_hatasi(hafiza, kimlik, yeni)
    if hata:
        return {"ok": False, "mesaj": hata}
    k = next(k for k in hafiza.kayitlar if k.get("id") == kimlik)
    eski = k["bilgi"]
    if yeni == eski:
        return {"ok": True, "mesaj": "Değişiklik yok.", "kayit": k}
    ayni = hm.normal(eski) == hm.normal(yeni)  # yalnız yazım/büyük harf düzeltmesi: eski bilgi unutulmaz
    k["bilgi"], k["guncelleme"] = yeni, hm._simdi()
    if k.get("tur") == "tercih":  # tercihin konusu yeni metinden yeniden çıkarılır
        ks = hm.tercih_konusu(yeni, "")
        if ks:
            k["konu"] = ks
        else:
            k.pop("konu", None)
    hafiza._yaz(silme=True)
    if not ayni:
        hafiza._eski_yedekten_de_sil(lambda x: str(x.get("bilgi", "")) == eski)
        unutulanlara_ekle([eski])
        unutulanlardan_cikar(yeni)
        # Eski bilgiyi taşıyan satırlar işaretlenir; ama yalnız ESKİYE ÖZGÜ bir kelime geçiyorsa ("Pamuk" ->
        # "Boncuk" düzeltmesinde "Pamuk"). Yalnız ortak kelimeleri taşıyan satır ("kedimin adı") unutulmaz.
        ozgu = sorted(hm.kokler(eski) - hm.kokler(yeni))
        eski_eslesir = satir_eslestirici([], [eski])

        def eslesir(m: str) -> bool:
            return eski_eslesir(m) and any(x.startswith(k) for x in _kelimeler(m) for k in ozgu)
        if ozgu:
            _konusmayi_unut(konusmada_bul(eslesir), eslesir, False)
        else:
            from . import arama
            arama.guncelle()
    else:
        from . import arama
        arama.guncelle()
    baglami_yenile()
    return {"ok": True, "mesaj": "Kaydedildi.", "kayit": k}


def her_seyi_unut_akisi(hafiza, onay, model_notu: bool = True) -> str:
    """'Her şeyi unut': uyarılı kart (seçenek: konuşma kayıtlarını da sil). Araç ve ⚙ › Hafıza düğmesi aynı yoldan
    geçer. Kullanıcıya söylenecek metni döndürür; reddedilirse RED_MESAJI."""
    from .onay import RED_MESAJI
    evet, secilen = her_seyi_unut_sor(hafiza, onay)
    if not evet:
        return RED_MESAJI
    return her_seyi_unut_uygula(hafiza, secilen, model_notu)


KART_ACIKKEN_NOTU = ("Silme onayladığın anda yapılır: bu kart açıkken hafızaya eklenen kayıtlar da silinir "
                     "(şu an eklenenler dahil).")


def her_seyi_unut_sor(hafiza, onay, panel: bool = False) -> tuple[bool, set]:
    """Yalnız kart: (onaylandı mı, işaretlenenler). Panel kartı kendi kilidini tutmadan sorabilsin diye ayrı.
    panel: kart beklerken hafıza kilitli değil; onay anındaki BÜTÜN kayıtlar silindiği için kartta söylenir."""
    from .onay import secenekli_iste
    adet = len(hafiza.kayitlar)
    tercih = sum(1 for k in hafiza.kayitlar if k.get("tur") == "tercih")
    ayrinti = (f"⚠ DİKKAT: Lotus'un hafızasındaki TÜM kayıtlar silinecek ({adet - tercih} bilgi, {tercih} tercih). "
               "Hafıza dosyası ve tüm yedekleri de silinir. Bu işlem GERİ ALINAMAZ.\n\n"
               "Konuşma kayıtları ve günlük özetler, kutuyu işaretlemezsen diskte kalır ama Lotus onları artık "
               "kullanmaz." + (f"\n\n{KART_ACIKKEN_NOTU}" if panel else ""))
    evet, secilen = secenekli_iste(onay, "Her şey unutulsun mu? (geri alınamaz)", ayrinti,
                                   [("konusma", "Konuşma kayıtlarını ve günlük özetleri de sil")],
                                   ("Her şeyi unut", "Vazgeç"), yalniz_tikla=True)  # geri alınamaz
    return evet, (secilen if evet else set())


def her_seyi_unut_uygula(hafiza, secilen: set, model_notu: bool = True) -> str:
    """Onaylanmış "her şeyi unut"u uygular (o anki bütün kayıtlar)."""
    adet = len(hafiza.kayitlar)
    metinler = [k["bilgi"] for k in hafiza.kayitlar]
    her_seyi_sil(hafiza)
    unutulanlara_ekle(metinler)
    from . import arama
    if "konusma" in secilen:
        gun = tum_konusmalari_sil()
        arama.dizini_sil()  # arama dizini de tamamen silinir
        cevap = f"Her şeyi unuttum: {adet} kayıt ve {gun} günlük konuşma kaydı silindi."
    else:
        tum_konusmalari_isaretle()
        arama.guncelle([p.stem for p in _gun_dosyalari()], buyuk=True)
        cevap = f"Her şeyi unuttum: {adet} kayıt silindi. Konuşma kayıtları diskte duruyor ama artık kullanmıyorum."
    notu = baglami_yenile()
    return cevap + (notu if model_notu else "")


# ---------------------------------------------------------------- konuşma kaydı ve özetler


def _uh():
    from . import uzun_hafiza
    return uzun_hafiza


def _gun_dosyalari():
    return sorted(_uh().KLASOR.glob("*.jsonl"))


def _satirlari_yaz(yol, satirlar: list) -> None:
    """jsonl'ı atomik yeniden yazar (yarım yazımda eski hal kalır)."""
    gecici = yol.with_name(yol.name + ".tmp")
    with open(gecici, "w", encoding="utf-8") as f:
        for s in satirlar:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(gecici, yol)


def konusmada_bul(eslesir) -> dict:
    """{gün(iso): [satır indeksleri]} — eşleşen konuşma satırları (işaretliler dahil)."""
    sonuc = {}
    for yol in _gun_dosyalari():
        satirlar = _uh()._satirlar(date.fromisoformat(yol.stem))
        idx = [i for i, s in enumerate(satirlar) if eslesir(str(s.get("metin", "")))]
        if idx:
            sonuc[yol.stem] = idx
    return sonuc


def konusmayi_duzenle(bulunan: dict, sil: bool) -> int:
    """Eşleşen satırları siler (sil=True) ya da "unutuldu" diye işaretler. Etkilenen satır sayısı."""
    uh = _uh()
    adet = 0
    with uh._kilit:
        for gun, idx in bulunan.items():
            yol = uh.KLASOR / f"{gun}.jsonl"
            satirlar = uh._satirlar(date.fromisoformat(gun))
            secili = set(idx)
            if sil:
                yeni = [s for i, s in enumerate(satirlar) if i not in secili]
            else:
                yeni = [dict(s, unutuldu=True) if i in secili else s for i, s in enumerate(satirlar)]
            adet += len(secili & set(range(len(satirlar))))
            if sil:
                _ozet_sayacini_azalt(gun, len(secili & set(range(len(satirlar)))))
            try:
                if sil and not yeni:
                    yol.unlink(missing_ok=True)
                else:
                    _satirlari_yaz(yol, yeni)
            except OSError:
                logging.exception("Konuşma kaydı düzenlenemedi")
    return adet


def _ozet_sayacini_azalt(gun: str, adet: int) -> None:
    """Silinen satır kadar özetin "kaç satır özetlendi" sayacı azalır (sonraki yeni satırlar özetlensin)."""
    uzun = baglam["uzun"]
    o = uzun.ozetler.get(gun) if uzun is not None else None
    if isinstance(o, dict) and adet:
        o["satir"] = max(0, int(o.get("satir", 0)) - adet)


def _cumleler(metin: str) -> list:
    return [c for c in re.split(r"(?<=[.!?])\s+", str(metin).strip()) if c]


def ozetleri_temizle(gunler, eslesir) -> int:
    """Verilen günlerin özetinden eşleşen cümleleri çıkarır (silinen yedekte de kalmaz). Değişen özet sayısı."""
    uzun = baglam["uzun"]
    if uzun is None:
        return 0
    degisen = 0
    for gun in gunler:
        o = uzun.ozetler.get(gun)
        if not isinstance(o, dict):
            continue
        cumleler = _cumleler(o.get("ozet", ""))
        kalan = [c for c in cumleler if not eslesir(c)]
        if len(kalan) != len(cumleler):
            o["ozet"] = " ".join(kalan) or "(Bu günün özeti unutma isteğiyle silindi.)"
            degisen += 1
    if degisen:
        uzun._yaz(silme=True)
    return degisen


def gecmisten_cikar(eslesir) -> int:
    """Oturumun bellekteki geçmişinden eşleşen satırları çıkarır."""
    gecmis = baglam["gecmis"]
    if gecmis is None:
        return 0
    once = len(gecmis)
    gecmis[:] = [s for s in list(gecmis) if not eslesir(str(s[1]))]  # Satir (dis işareti) korunur
    return once - len(gecmis)


def baglami_yenile() -> str:
    """Sohbet bağlamı yeniden kurulsun. Canlı oturum açıksa kullanıcıya söylenecek dürüst not döner."""
    durum.baglam_nesli += 1
    if durum.live_oturumu is not None:
        return (" Bu sesli oturumun kendi bağlamından tek tek silemediğim için cevabından sonra oturumu yeniden "
                "başlatıyorum. Bunu kullanıcıya kısaca ve dürüstçe söyle.")
    return ""


# ---------------------------------------------------------------- hafıza dosyaları


def hafiza_dosyalari() -> list:
    """hafiza.json, .bak, .1.3.bak ve bozuk kopyaları (hepsi aynı bilgileri taşıyabilir)."""
    ana = hm.DOSYA
    yollar = [ana, kalici.yedek_yolu(ana), ana.with_name(ana.name + hm.ESKI_YEDEK_EKI)]
    yollar += sorted(ana.parent.glob(ana.name + ".bozuk-*")) if ana.parent.exists() else []
    return yollar


def her_seyi_sil(hafiza) -> int:
    adet = len(hafiza.kayitlar)
    hafiza.kayitlar = []
    for yol in hafiza_dosyalari():
        try:
            yol.unlink(missing_ok=True)
        except OSError:
            logging.exception("Hafıza dosyası silinemedi")
    return adet


def tum_konusmalari_sil() -> int:
    uh = _uh()
    adet = 0
    with uh._kilit:
        for yol in _gun_dosyalari():
            try:
                yol.unlink(missing_ok=True)
                adet += 1
            except OSError:
                logging.exception("Konuşma kaydı silinemedi")
    uzun = baglam["uzun"]
    if uzun is not None:
        uzun.ozetler.clear()
        uzun._yaz(silme=True)
    else:
        try:
            kalici.yaz(uh.OZETLER, {}, silme=True)
        except OSError:
            logging.exception("Özetler silinemedi")
    gecmis = baglam["gecmis"]
    if gecmis is not None:
        gecmis[:] = []
    return adet


def tum_konusmalari_isaretle() -> None:
    """Her şey unutulup konuşmalar silinmediyse: mevcut satırlar özet/arama kaynağı olmasın."""
    konusmayi_duzenle(konusmada_bul(lambda m: True), sil=False)


# ---------------------------------------------------------------- son söylenen


def son_sozu_bul(gecmis, simdiki: str | None) -> int | None:
    """Bellekteki geçmişte kullanıcının (bu unut isteği dışındaki) son sözünün indeksi."""
    simdiki_n = hm.normal(simdiki or "")
    for i in range(len(gecmis) - 1, -1, -1):
        kim, metin = gecmis[i]
        if kim != "Sen":
            continue
        n = hm.normal(metin)
        if not n or n == simdiki_n or _UNUT.search(n):
            continue
        return i
    return None


def bugunden_sil(soz: str, cevap: str | None) -> int:
    """Bugünkü konuşma kaydından bu sözün son geçtiği satırı (ve hemen ardından gelen Lotus cevabını) siler."""
    from .yardimci import hassas_maskele
    uh = _uh()
    yol = uh._gun_dosyasi(date.today())
    satirlar = uh._satirlar(date.today())
    hedef = hm.normal(hassas_maskele(soz))
    for i in range(len(satirlar) - 1, -1, -1):
        s = satirlar[i]
        if s.get("kim") == "Sen" and hm.normal(str(s.get("metin", ""))) == hedef:
            sil = {i}
            if i + 1 < len(satirlar) and satirlar[i + 1].get("kim") == "Lotus":
                sil.add(i + 1)
            _ozet_sayacini_azalt(date.today().isoformat(), len(sil))
            with uh._kilit:
                yeni = [x for j, x in enumerate(satirlar) if j not in sil]
                try:
                    if yeni:
                        _satirlari_yaz(yol, yeni)
                    else:
                        yol.unlink(missing_ok=True)
                except OSError:
                    logging.exception("Konuşma kaydı düzenlenemedi")
                    return 0
            return len(sil)
    return 0


def kart_listesi(kayitlar: list) -> str:
    satirlar = [f"{i}. [{'tercih' if k.get('tur') == 'tercih' else 'bilgi'}] {k['bilgi']} ({k.get('tarih', '')})"
                for i, k in enumerate(kayitlar[:KART_SATIRI], 1)]
    if len(kayitlar) > KART_SATIRI:
        satirlar.append(f"… ve {len(kayitlar) - KART_SATIRI} kayıt daha")
    return "\n".join(satirlar)


def simdi() -> str:
    """Bugünün tarihi (YYYY-AA-GG; özet anahtarı)."""
    return datetime.now().strftime("%Y-%m-%d")
