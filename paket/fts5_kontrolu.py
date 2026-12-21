"""Derleme kontrolü: paketteki sqlite3.dll'de FTS5 (ve 'secure-delete' seçeneği) var mı?

Kullanım:  python paket\\fts5_kontrolu.py dist\\Lotus\\_internal
Lotus.exe çalıştırılmaz; yalnız paketin SQLite kitaplığı yüklenip bellekte bir FTS5 tablosu kurulur.
FTS5 yoksa Lotus çökmez (düz aramaya düşer) ama arama yavaşlar: derleme bu durumda durur (çıkış kodu 1).
"""
import ctypes
import sys
from pathlib import Path


def kontrol(klasor: Path) -> tuple[bool, str]:
    dll = klasor / "sqlite3.dll"
    if not dll.exists():
        return False, f"sqlite3.dll bulunamadı: {dll}"
    lib = ctypes.CDLL(str(dll))
    lib.sqlite3_libversion.restype = ctypes.c_char_p
    lib.sqlite3_errmsg.restype = ctypes.c_char_p
    lib.sqlite3_errmsg.argtypes = [ctypes.c_void_p]
    lib.sqlite3_open.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.sqlite3_exec.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    lib.sqlite3_close.argtypes = [ctypes.c_void_p]
    surum = lib.sqlite3_libversion().decode()
    if lib.sqlite3_initialize() != 0:  # bazı derlemelerde kendiliğinden başlatma kapalı
        return False, f"SQLite {surum}: başlatılamadı"
    db = ctypes.c_void_p()
    if lib.sqlite3_open(b":memory:", ctypes.byref(db)) != 0:
        return False, f"SQLite {surum}: bellek veritabanı açılamadı"
    try:
        for sql in (b"CREATE VIRTUAL TABLE t USING fts5(x)",
                    b"INSERT INTO t(t, rank) VALUES('secure-delete', 1)",
                    b"INSERT INTO t(x) VALUES('kitap kedi')",
                    b"DELETE FROM t WHERE x MATCH 'kitap'"):
            if lib.sqlite3_exec(db, sql, None, None, None) != 0:
                return False, f"SQLite {surum}: {sql.decode()} başarısız: {lib.sqlite3_errmsg(db).decode()}"
    finally:
        lib.sqlite3_close(db)
    return True, f"FTS5 var (SQLite {surum}, secure-delete destekli)"


if __name__ == "__main__":
    klasor = Path(sys.argv[1] if len(sys.argv) > 1 else "dist/Lotus/_internal")
    tamam, mesaj = kontrol(klasor)
    print(mesaj)
    sys.exit(0 if tamam else 1)
