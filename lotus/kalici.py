"""Kalıcı JSON dosyaları için güvenli okuma/yazma (hafıza, notlar, özetler, hatırlatıcılar, kişilik, ayarlar...).

- Atomik yazım: önce aynı klasörde geçici dosyaya yazılır, diske işlenir (fsync), sonra os.replace ile asıl dosyanın
  yerine geçer. Yazım yarıda kalırsa (elektrik kesildi, disk doldu) asıl dosya eski haliyle durur.
- Tek yedek (<ad>.bak): her yazımdan önce asıl dosya geçerliyse onun bir kopyası. Silme işlemlerinde (unut, not sil)
  yedek de yeni içerikle yenilenir: silinen bilgi yedekte kalmasın.
- Okuma: dosya bozuksa boş veriyle açılıp ÜZERİNE YAZILMAZ. Önce yedekten açılır; ikisi de bozuksa bozuk dosya
  <ad>.bozuk-<tarih> olarak kenara alınır ve boş başlanır. İki durumda da kullanıcıya HUD'da söylenir.
- Yazım güvencesi: asıl dosya o an okunamıyor/bozuksa yazmadan önce kenara alınır; hiçbir veri sessizce ezilmez.
- Asıl dosya yoksa (kullanıcı silmiş olabilir) yedekten geri getirilmez: silinen veri dirilmesin.
- Geçici okuma hatası (antivirüs, başka programın kilidi) bozukluk değildir: kısa aralıklarla yeniden denenir, dosya
  kenara alınmaz. Yine okunamazsa yedekten (o da yoksa boş) açılır ama o dosyaya YAZILMAZ (eski ya da boş veri
  asıl dosyadaki yeni bilginin üzerine yazılmasın); dosya sonradan okunabilirse yazma yeniden serbest kalır.
"""
import json
import logging
import os
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

ADLAR = {"hafiza.json": "Hafıza", "notlar.json": "Notlar", "ozetler.json": "Günlük özetler",
         "hatirlaticilar.json": "Hatırlatıcılar", "kisilik.json": "Kişilik ayarları", "kelimeler.json": "Kelime defteri",
         "takilma.json": "Takılma ayarı", "hud.json": "Pencere ayarları"}

_kilit = threading.RLock()
_bildirici = None
_bekleyen: list[str] = []
_bildirilen: set[str] = set()
_okunamayan: set[str] = set()  # okunamadığı için boş açılan dosyalar: üzerine yazılmaz


def _anahtar(yol) -> str:
    """_okunamayan için yol anahtarı: aynı dosya farklı yazılsa da (büyük/küçük harf, ./.., göreli) tek anahtar."""
    try:
        return os.path.normcase(os.path.abspath(str(yol)))
    except (OSError, ValueError):
        return os.path.normcase(str(yol))


OKUMA_BEKLEME = (0.05, 0.2, 0.5)  # geçici OSError'da yeniden deneme aralıkları (sn)
OKUNAMADI = None  # _cozumle durumu: geçici okuma hatası (bozuk değil)


def bildirici_ayarla(f) -> None:
    """Kullanıcıya söyleme işlevi (ör. arayuz.bilgi). Önceden biriken bildirimler hemen iletilir."""
    global _bildirici
    with _kilit:
        _bildirici = f
        bekleyen, _bekleyen[:] = list(_bekleyen), []
    for m in bekleyen:
        _ilet(f, m)


def _ilet(f, mesaj: str) -> None:
    try:
        f(mesaj)
    except Exception:  # noqa: BLE001  arayüz kapanmış olabilir
        log.warning("Kalıcı dosya bildirimi gösterilemedi")


def _bildir(yol: Path, mesaj: str) -> None:
    with _kilit:
        if str(yol) in _bildirilen:  # aynı dosya için oturumda bir kez
            return
        _bildirilen.add(str(yol))
        f = _bildirici
        if f is None:
            _bekleyen.append(mesaj)
            return
    _ilet(f, mesaj)


def yedek_yolu(yol: Path) -> Path:
    return yol.with_name(yol.name + ".bak")


def _ad(yol: Path) -> str:
    return ADLAR.get(yol.name, yol.name)


def _cozumle(yol: Path, tur):
    """Dosyayı oku ve çöz: (True, veri), bozuksa (False, None), okunamıyorsa (OKUNAMADI, None). Beklenen türde
    değilse de bozuk sayılır. Okuma hatası (OSError) bozukluk değildir: birkaç kez kısa bekleyip yeniden denenir."""
    for bekle in (*OKUMA_BEKLEME, None):
        try:
            metin = yol.read_text(encoding="utf-8")
            break
        except UnicodeDecodeError:
            return False, None
        except OSError:
            if bekle is None:
                return OKUNAMADI, None
            time.sleep(bekle)
    try:
        veri = json.loads(metin)
    except ValueError:  # JSONDecodeError
        return False, None
    if tur is not None and not isinstance(veri, tur):
        return False, None
    return True, veri


def _kenara_al(yol: Path) -> Path | None:
    hedef = yol.with_name(f"{yol.name}.bozuk-{datetime.now():%Y%m%d-%H%M%S}")
    n = 2
    while hedef.exists():
        hedef = yol.with_name(f"{yol.name}.bozuk-{datetime.now():%Y%m%d-%H%M%S}-{n}")
        n += 1
    try:
        os.replace(yol, hedef)
        return hedef
    except OSError:
        log.warning("Bozuk dosya kenara alınamadı: %s", yol.name)
        return None


def oku(yol, varsayilan, tur=None):
    """JSON dosyasını okur. Yoksa varsayilan (kopyası değil; çağıran yeni nesne versin). Bozuksa yedekten,
    yedek de bozuksa bozuk dosyayı kenara alıp varsayilan döner. tur: beklenen tür (list, dict)."""
    yol = Path(yol)
    if tur is None and varsayilan is not None:
        tur = type(varsayilan)
    with _kilit:
        if not yol.exists():
            return varsayilan
        tamam, veri = _cozumle(yol, tur)
        if tamam:
            _okunamayan.discard(_anahtar(yol))
            return veri
        yedek = yedek_yolu(yol)
        ytamam, yveri = _cozumle(yedek, tur) if yedek.exists() else (False, None)
        if tamam is OKUNAMADI:  # bozuk değil, şu an açılamıyor: kenara alınmaz, yerine yazılmaz
            # yedek daha eski olabilir: onun üstüne kurulan veri asıl dosyadaki yeni bilgiyi ezmesin
            _okunamayan.add(_anahtar(yol))
            if ytamam is True:
                log.warning("%s okunamadı, yedekten açıldı", yol.name)
                _bildir(yol, f"{_ad(yol)} dosyası ({yol.name}) şu an okunamadı (başka bir program kullanıyor "
                             "olabilir); yedeğinden açıldı. Asıl dosya korunuyor: bu oturumda değişiklik "
                             "kaydedilmeyecek. Lotus'u yeniden başlatmayı dene.")
                return yveri
            log.warning("%s okunamadı; boş açıldı, üzerine yazılmayacak", yol.name)
            _bildir(yol, f"{_ad(yol)} dosyası ({yol.name}) şu an okunamadı (başka bir program kullanıyor olabilir). "
                         "Veri silinmedi; bu oturumda değişiklik kaydedilmeyecek. Lotus'u yeniden başlatmayı dene.")
            return varsayilan
        kenar = _kenara_al(yol)
        kenar_ad = f" Bozuk dosya '{kenar.name}' olarak saklandı." if kenar else ""
        if ytamam:
            log.warning("%s bozuk bulundu, yedekten açıldı", yol.name)
            try:  # asıl dosya yedekten yeniden kurulur (yedek olduğu gibi kalır)
                _atomik_yaz(yol, yedek.read_text(encoding="utf-8"))
            except OSError:
                log.warning("%s yedekten geri yazılamadı", yol.name)
            _bildir(yol, f"{_ad(yol)} dosyası ({yol.name}) bozuk bulundu, yedeğinden açıldı. Son değişiklik "
                         f"kaybolmuş olabilir.{kenar_ad}")
            return yveri
        if ytamam is OKUNAMADI:  # asıl bozuk, yedek şu an açılamıyor: yedek varken boşla ezilmesin
            _okunamayan.add(_anahtar(yol))
        log.warning("%s ve yedeği bozuk, boş başlanıyor", yol.name)
        _bildir(yol, f"{_ad(yol)} dosyası ({yol.name}) ve yedeği bozuk bulundu; boş başlanıyor.{kenar_ad}")
        return varsayilan


def _atomik_yaz(yol: Path, metin: str) -> None:
    gecici = yol.with_name(f".{yol.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(gecici, "w", encoding="utf-8", newline="\n") as f:
            f.write(metin)
            f.flush()
            os.fsync(f.fileno())
        os.replace(gecici, yol)
    except BaseException:
        try:
            gecici.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def yaz(yol, veri, *, girinti: int | None = 2, silme: bool = False) -> None:
    """Atomik yazım + tek yedek. silme=True: bir şey silindi (unut, not sil); yedek de yeni içerikle yenilenir.
    Hata olursa (disk dolu, izin) asıl dosya eski haliyle kalır ve hata yükseltilir."""
    yol = Path(yol)
    metin = json.dumps(veri, ensure_ascii=False, indent=girinti)
    with _kilit:
        if _anahtar(yol) in _okunamayan:  # okunamadığı için boş açıldı: gerçek veri boşla ezilmesin
            raise OSError(f"{yol.name} okunamadığı için boş açıldı; üzerine yazılmıyor")
        yol.parent.mkdir(parents=True, exist_ok=True)
        yedek = yedek_yolu(yol)
        if yol.exists():
            tamam, _ = _cozumle(yol, None)
            if tamam is OKUNAMADI:  # şu an açılamıyor (kilit): bozuk sayılıp kenara alınmaz, yedeği bozulmaz
                pass
            elif tamam and not silme:
                gecici_yedek = yedek.with_name(f".{yedek.name}.tmp")
                shutil.copyfile(yol, gecici_yedek)
                os.replace(gecici_yedek, yedek)
            elif not tamam:  # bozuk asıl dosya sessizce ezilmesin
                _kenara_al(yol)
        _atomik_yaz(yol, metin)
        if silme:
            _atomik_yaz(yedek, metin)
