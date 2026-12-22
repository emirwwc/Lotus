"""HUD bilgi kartları: araç sonuçları sesli cevabın yanında görsel kart olarak da gösterilir.

Araçlar sadece `kartlar.goster("hava", sehir=..., ...)` çağırır; HUD yoksa (yazı modu) hiçbir şey olmaz.
Kart türleri ve alanları ui/index.html içindeki KARTLAR nesnesinde çizilir.
"""
import logging
import threading

_goster = None
_isler: list = []  # arkada() ile başlayan iş parçacıkları (bitenler ayıklanır); testler bekle() ile bitimini bekler
_isler_kilidi = threading.Lock()


def bagla(fonksiyon) -> None:
    """main.py, HUD arayüzünün kart() metodunu buraya bağlar."""
    global _goster
    _goster = fonksiyon


def goster(tur: str, /, **veri) -> None:  # "/" : kart verisinde de "tur" alanı olabilsin
    if tur == "deprem":  # deprem kartı gelince kamera açık kalmasın
        from .yetenekler import gorme
        gorme.kapat("deprem")
    if _goster is None:
        return
    try:
        _goster(tur, veri)
    except Exception:
        logging.exception("Kart gösterilemedi: %s", tur)


def arkada(is_, *args) -> None:
    """Kart için ek veri (ör. grafik) çekmek aracın cevabını geciktirmesin: arka planda çalıştır."""
    if _goster is None:
        return

    def calis():
        try:
            is_(*args)
        except Exception as e:
            logging.warning("Kart verisi alınamadı: %s", e)
    is_parcacigi = threading.Thread(target=calis, daemon=True, name="kart-verisi")
    with _isler_kilidi:
        _isler[:] = [t for t in _isler if t.is_alive()]
        _isler.append(is_parcacigi)
    is_parcacigi.start()


def bekle(sure: float = 5.0) -> bool:
    """Arka planda süren kart işlerinin bitmesini bekler (en fazla `sure` sn). Hepsi bittiyse True."""
    import time
    son = time.monotonic() + sure
    with _isler_kilidi:
        isler = list(_isler)
    for t in isler:
        t.join(max(0.0, son - time.monotonic()))
    with _isler_kilidi:
        _isler[:] = [t for t in _isler if t.is_alive()]
        return not _isler
