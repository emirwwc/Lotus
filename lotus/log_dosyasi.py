"""lotus.log için boyut sınırlı, dönen dosya akışı.

Bütün yazanlar (pythonw'da print/traceback giden sys.stdout/sys.stderr, logging ve zaman çizelgesi) AYNI akışı
kullanır: Windows'ta açık bir dosya yeniden adlandırılamaz, dosyayı tek bir tutamak tutarsa döndürme güvenlidir.

Dosya SINIR baytı aşınca: lotus.log -> lotus.log.1 -> lotus.log.2 -> lotus.log.3 (en eskisi silinir).
Maskeleme (anahtarlar.MaskeliAkis / MaskeliBicim) bu akışın ÜSTÜNDE çalışır; burada metin değiştirilmez.
"""
import logging
import os
import threading
from pathlib import Path

SINIR = 2 * 1024 * 1024  # bayt
YEDEK = 3                # en fazla bu kadar eski dosya

_akislar: dict = {}
_kilit = threading.Lock()


class DonenAkis:
    """Yazılabilir metin akışı (write/flush). Her yazmadan sonra boyutu denetler, gerekirse döndürür."""

    encoding = "utf-8"
    errors = "replace"

    def __init__(self, yol, sinir: int = SINIR, yedek: int = YEDEK):
        self.yol = Path(yol)
        self.sinir, self.yedek = int(sinir), int(yedek)
        self._kilit = threading.RLock()
        self._dosya = None

    def _ac(self):
        if self._dosya is None:
            self.yol.parent.mkdir(parents=True, exist_ok=True)
            self._dosya = open(self.yol, "a", encoding="utf-8", errors="replace", buffering=1)
        return self._dosya

    def write(self, s) -> int:
        if not isinstance(s, str):
            s = str(s)
        with self._kilit:
            d = self._ac()
            n = d.write(s)
            if "\n" in s:  # satır ortasında döndürme: kayıt bölünmesin
                d.flush()
                try:
                    if d.tell() >= self.sinir:
                        self._dondur()
                except (OSError, ValueError):
                    pass
            return n

    def flush(self) -> None:
        with self._kilit:
            if self._dosya is not None:
                try:
                    self._dosya.flush()
                except (OSError, ValueError):
                    pass

    def _dondur(self) -> None:
        self._dosya.close()
        self._dosya = None
        try:
            for i in range(self.yedek - 1, 0, -1):
                eski = self.yol.with_name(f"{self.yol.name}.{i}")
                if eski.exists():
                    os.replace(eski, self.yol.with_name(f"{self.yol.name}.{i + 1}"))
            if self.yedek > 0:
                os.replace(self.yol, self.yol.with_name(f"{self.yol.name}.1"))
            else:
                self.yol.unlink(missing_ok=True)
        except OSError:
            # başka bir program dosyayı tutuyor: döndürülemedi, yazmaya devam (sonraki satırda yine denenir)
            pass

    def isatty(self) -> bool:
        return False

    def fileno(self):
        raise OSError("DonenAkis bir işletim sistemi dosya tanıtıcısı değil")

    def close(self) -> None:
        with self._kilit:
            if self._dosya is not None:
                self._dosya.close()
                self._dosya = None

    @property
    def closed(self) -> bool:
        return False


def ac(yol, sinir: int = SINIR, yedek: int = YEDEK) -> DonenAkis:
    """Aynı yol için tek bir akış (bütün yazanlar paylaşır)."""
    anahtar = str(Path(yol).resolve())
    with _kilit:
        if anahtar not in _akislar:
            _akislar[anahtar] = DonenAkis(yol, sinir, yedek)
        return _akislar[anahtar]


def isleyici(yol, bicim: logging.Formatter | None = None) -> logging.Handler:
    """lotus.log'a (dönen akış üzerinden) yazan logging işleyicisi."""
    h = logging.StreamHandler(ac(yol))
    if bicim is not None:
        h.setFormatter(bicim)
    return h


def dosyalar(yol) -> list:
    """Mevcut log dosyaları, en eskiden en yeniye (lotus.log.3 ... lotus.log)."""
    yol = Path(yol)
    eski = [yol.with_name(f"{yol.name}.{i}") for i in range(YEDEK + 5, 0, -1)]
    return [p for p in eski + [yol] if p.exists()]
