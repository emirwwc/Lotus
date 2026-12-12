"""Gerçek Windows Credential Manager denemesi (ELLE çalıştırılır, pytest bunu çalıştırmaz).

    .venv\\Scripts\\python.exe paket\\anahtar_deposu_dene.py

Geçici "Lotus/TEST_<rastgele>" adıyla rastgele bir değer yazar, geri okur, karşılaştırır ve siler; sonra silindiğini
doğrular. Lotus'un gerçek anahtarlarına (Lotus/GEMINI_API_KEY vb.) ve .env'ye DOKUNMAZ: sadece lotus/anahtarlar.py
içe aktarılır, lotus.config içe aktarılmaz (o, .env taşımasını başlatırdı). Değerin kendisi ekrana yazılmaz.
"""
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
assert "lotus.config" not in sys.modules
from lotus.anahtarlar import ONEK, WindowsDeposu  # noqa: E402


def main() -> int:
    depo = WindowsDeposu()
    hedef = f"{ONEK}TEST_{secrets.token_hex(4)}"
    deger = "test_" + secrets.token_urlsafe(32) + "_çğış"  # Türkçe karakterle de dene
    print(f"Deneme kaydı: {hedef}")
    try:
        assert depo.oku(hedef) is None, "bu adla bir kayıt zaten var"
        depo.yaz(hedef, deger)
        print("  yazıldı")
        assert depo.oku(hedef) == deger, "geri okunan değer farklı"
        print("  geri okundu, birebir aynı")
        depo.yaz(hedef, deger + "2")
        assert depo.oku(hedef) == deger + "2", "üzerine yazma çalışmadı"
        print("  üzerine yazma çalışıyor")
    finally:
        silindi = depo.sil(hedef)
        print(f"  silindi: {silindi}")
    assert depo.oku(hedef) is None, "silinen kayıt hâlâ okunuyor"
    assert depo.sil(hedef) is False, "olmayan kaydı silmek False döndürmeli"
    print("  silindiği doğrulandı")
    print("Tamam: Credential Manager okuma/yazma/silme çalışıyor.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
