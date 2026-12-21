"""Hafıza: Lotus'un kullanıcı hakkında hatırladığı bilgiler (veri/hafiza.json)."""
from datetime import datetime

from . import config, kalici
from .yardimci import hassas_bilgi_mi, tr_kucuk

DOSYA = config.VERI / "hafiza.json"
KAYNAKLAR = ("kullanici", "onayli_dis")


class Hafiza:
    def __init__(self):
        # bozuksa yedekten açılır; boş listeyle açılıp üzerine yazılmaz (lotus/kalici.py)
        self.kayitlar = kalici.oku(DOSYA, [])

    def _yaz(self, silme: bool = False) -> None:
        kalici.yaz(DOSYA, self.kayitlar, silme=silme)

    def ekle(self, bilgi: str, kaynak: str = "kullanici") -> bool:
        """Bilgiyi kaydeder. Hassas bilgi (şifre, kimlik/kart no, IBAN...) içeriyorsa kaydetmez ve False döner.
        kaynak: "kullanici" (kullanıcının kendi sözü / günlük özet) ya da "onayli_dis" (dış içerik okunduktan sonra
        kullanıcı onayıyla kaydedildi). Eski kayıtlarda bu alan yoktur; "kullanici" sayılır."""
        if not bilgi.strip() or hassas_bilgi_mi(bilgi):
            return False
        if kaynak not in KAYNAKLAR:
            kaynak = "kullanici"
        self.kayitlar.append({"bilgi": bilgi.strip(), "tarih": datetime.now().strftime("%Y-%m-%d"),
                              "kaynak": kaynak})
        self._yaz()
        return True

    def sil(self, anahtar: str) -> int:
        once = len(self.kayitlar)
        aranan = tr_kucuk(anahtar)
        self.kayitlar = [k for k in self.kayitlar if aranan not in tr_kucuk(k["bilgi"])]
        self._yaz(silme=True)  # silinen bilgi yedekte de kalmasın
        return once - len(self.kayitlar)

    def ozet(self) -> str:
        if not self.kayitlar:
            return "(henüz bir şey kaydedilmedi)"
        return "\n".join(f"- {k['bilgi']} ({k['tarih']})" for k in self.kayitlar)
