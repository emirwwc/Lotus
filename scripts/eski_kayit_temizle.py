"""Eski kayıtlardaki hassas bilgileri bulur ve (istenirse) temizler. Tek seferlik kullanım içindir.

Lotus artık şifre/PIN, kimlik, kart ve IBAN numaralarını hafızaya ve özetlere almıyor, konuşma kayıtlarında
maskeliyor. Bu betik, bu süzgeç eklenmeden ÖNCE yazılmış kayıtlar için:
  - hafiza.json           : hassas kayıt silinir
  - ozetler.json          : özetten hassas cümleler çıkarılır
  - konusmalar/*.jsonl    : hassas parçalar "[gizlendi]" ile maskelenir (satırın geri kalanı korunur)

Kullanım (Lotus'u önce kapat):
  .venv\\Scripts\\python scripts\\eski_kayit_temizle.py               -> sadece RAPOR (hiçbir şey değişmez)
  .venv\\Scripts\\python scripts\\eski_kayit_temizle.py --uygula      -> önce .yedek kopyası, sonra temizlik
  .venv\\Scripts\\python scripts\\eski_kayit_temizle.py --klasor <veri klasörü>

Klasör verilmezse proje içindeki veri\\ ve hazır sürümün %APPDATA%\\Lotus\\veri klasörü (hangileri varsa) taranır.
Hassas içerik ekrana ASLA yazılmaz; sadece dosya adı ve kayıt/satır numarası gösterilir.
UYARI: .yedek dosyaları temizlenmemiş (hassas) veriyi içerir. Sonucu kontrol ettikten sonra onları sil.
"""
import argparse
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))

from lotus.yardimci import hassas_bilgi_mi, hassas_cumleleri_cikar, hassas_maskele  # noqa: E402

OZET_YER_TUTUCU = "(Özet gizlilik nedeniyle kaydedilmedi.)"  # uzun_hafiza ile aynı


def varsayilan_klasorler() -> list:
    adaylar = [KOK / "veri"]
    if os.environ.get("APPDATA"):
        adaylar.append(Path(os.environ["APPDATA"]) / "Lotus" / "veri")
    return [k for k in adaylar if k.is_dir()]


def _sirala(numaralar: list) -> str:
    return ", ".join(f"{n}." for n in numaralar)


# ---- tarama: her biri (bulgu, (gelecek zaman, geçmiş zaman) fiil, yeni içerik ya da None) döndürür
SIL, TEMIZLE, MASKELE = ("silinecek", "silindi"), ("temizlenecek", "temizlendi"), ("maskelenecek", "maskelendi")


def hafiza_tara(yol: Path):
    kayitlar = json.loads(yol.read_text(encoding="utf-8"))
    bulunan = [i for i, k in enumerate(kayitlar, 1) if hassas_bilgi_mi(str(k.get("bilgi", "")))]
    if not bulunan:
        return None, SIL, None
    temiz = [k for i, k in enumerate(kayitlar, 1) if i not in bulunan]
    return f"{len(bulunan)} kayıt ({_sirala(bulunan)} kayıt)", SIL, json.dumps(temiz, ensure_ascii=False, indent=2)


def ozetler_tara(yol: Path):
    ozetler = json.loads(yol.read_text(encoding="utf-8"))
    bulunan = [g for g, o in sorted(ozetler.items()) if hassas_bilgi_mi(str(o.get("ozet", "")))]
    if not bulunan:
        return None, TEMIZLE, None
    for g in bulunan:
        ozetler[g]["ozet"] = hassas_cumleleri_cikar(ozetler[g]["ozet"]) or OZET_YER_TUTUCU
    return (f"{len(bulunan)} günün özeti ({', '.join(bulunan)})", TEMIZLE,
            json.dumps(ozetler, ensure_ascii=False, indent=2))


def konusma_tara(yol: Path):
    satirlar = yol.read_text(encoding="utf-8").splitlines()
    bulunan, okunamayan, yeni_satirlar = [], 0, []
    for i, satir in enumerate(satirlar, 1):
        try:
            kayit = json.loads(satir)
            metin = str(kayit.get("metin", ""))
        except (json.JSONDecodeError, AttributeError):
            okunamayan += 1
            yeni_satirlar.append(satir)
            continue
        maskeli = hassas_maskele(metin)
        if maskeli != metin:
            bulunan.append(i)
            kayit["metin"] = maskeli
            satir = json.dumps(kayit, ensure_ascii=False)
        yeni_satirlar.append(satir)
    if not bulunan:
        return None, MASKELE, None
    not_ = f"; {okunamayan} okunamayan satıra dokunulmaz" if okunamayan else ""
    return (f"{len(bulunan)} satır ({_sirala(bulunan)} satır{not_})", MASKELE,
            "\n".join(yeni_satirlar) + "\n")


def _yedek_yolu(yol: Path) -> Path:
    yedek = yol.with_name(yol.name + ".yedek")
    if yedek.exists():  # önceki bir yedeğin üstüne yazma
        yedek = yol.with_name(f"{yol.name}.yedek-{datetime.now():%Y%m%d-%H%M%S}")
    return yedek


def _guvenli_yaz(yol: Path, icerik: str) -> Path:
    """Önce yedek alır, sonra geçici dosyaya yazıp yerine koyar (yarıda kalırsa asıl dosya bozulmaz)."""
    yedek = _yedek_yolu(yol)
    shutil.copy2(yol, yedek)
    gecici = yol.with_name(yol.name + ".tmp")
    gecici.write_text(icerik, encoding="utf-8")
    os.replace(gecici, yol)
    return yedek


def tara(klasor: Path, uygula: bool, yaz=print) -> int:
    """Klasörü tarar; bulunan hassas kayıt içeren dosya sayısını döndürür."""
    hedefler = [(klasor / "hafiza.json", hafiza_tara), (klasor / "ozetler.json", ozetler_tara)]
    hedefler += [(p, konusma_tara) for p in sorted((klasor / "konusmalar").glob("*.jsonl"))]
    sayi = 0
    for yol, tarayici in hedefler:
        if not yol.is_file():
            continue
        ad = yol.relative_to(klasor)
        try:
            bulgu, (gelecek, gecmis), yeni = tarayici(yol)
        except (json.JSONDecodeError, UnicodeDecodeError, OSError, AttributeError, TypeError) as e:
            yaz(f"  {ad}: okunamadı ({type(e).__name__}), atlandı")
            continue
        if yeni is None:
            continue
        sayi += 1
        if uygula:
            yedek = _guvenli_yaz(yol, yeni)
            yaz(f"  {ad}: {bulgu} {gecmis} (yedek: {yedek.name})")
        else:
            yaz(f"  {ad}: {bulgu} {gelecek}")
    return sayi


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Eski Lotus kayıtlarındaki hassas bilgileri bulur / temizler.")
    ap.add_argument("--uygula", action="store_true", help="Temizliği uygula (önce .yedek kopyası alınır)")
    ap.add_argument("--klasor", type=Path, action="append", help="Taranacak veri klasörü (birden çok verilebilir)")
    arg = ap.parse_args(argv)
    klasorler = arg.klasor or varsayilan_klasorler()
    if not klasorler:
        print("Taranacak veri klasörü bulunamadı.")
        return 0
    toplam = 0
    for klasor in klasorler:
        print(f"{klasor}:")
        bulunan = tara(klasor, arg.uygula)
        if not bulunan:
            print("  hassas bilgi içeren kayıt bulunamadı")
        toplam += bulunan
    if toplam and not arg.uygula:
        print("\nHiçbir şey değiştirilmedi. Temizlemek için Lotus'u kapatıp --uygula ile yeniden çalıştır.")
    elif toplam:
        print("\nTemizlendi. .yedek dosyaları temizlenmemiş veriyi içerir: kontrol ettikten sonra sil.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
