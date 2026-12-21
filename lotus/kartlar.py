"""HUD bilgi kartları: araç sonuçları sesli cevabın yanında görsel kart olarak da gösterilir.

Araçlar sadece `kartlar.goster("hava", sehir=..., ...)` çağırır; HUD yoksa (yazı modu) hiçbir şey olmaz.
Kart türleri ve alanları ui/index.html içindeki KARTLAR nesnesinde çizilir.
"""
import logging
import threading

_goster = None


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
    threading.Thread(target=calis, daemon=True).start()
