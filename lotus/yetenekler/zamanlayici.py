"""Kalıcı hatırlatıcılar ve alarmlar (veri/hatirlaticilar.json). Lotus kapansa da kaybolmaz."""
import json
import logging
import threading
import time
from datetime import datetime, timedelta

from .. import config, kartlar
from ..onay import Hata
from ..yardimci import HASSAS_KAYIT_RED, kayit_siri_mi

DOSYA = config.VERI / "hatirlaticilar.json"
TEKRARLAR = ("yok", "her_gun", "hafta_ici", "hafta_sonu", "her_hafta")
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
KACIRMA_SINIRI = timedelta(hours=2)  # Lotus kapalıyken kaçırılanlar bu kadar eskiyse yine söylenir


def _uygun(gun: datetime, tekrar: str) -> bool:
    if tekrar == "hafta_ici":
        return gun.weekday() < 5
    if tekrar == "hafta_sonu":
        return gun.weekday() >= 5
    return True


def sonraki(zaman: datetime, tekrar: str) -> datetime:
    adim = timedelta(days=7 if tekrar == "her_hafta" else 1)
    z = zaman + adim
    while not _uygun(z, tekrar):
        z += timedelta(days=1)
    return z


class Zamanlayici:
    def __init__(self, hatirlat):
        """hatirlat(mesaj): zamanı gelince çağrılır."""
        self.hatirlat = hatirlat
        self._kilit = threading.Lock()
        self.kayitlar = []
        if DOSYA.exists():
            try:
                self.kayitlar = json.loads(DOSYA.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                logging.warning("hatirlaticilar.json okunamadı")

    def _yaz(self) -> None:
        DOSYA.write_text(json.dumps(self.kayitlar, ensure_ascii=False, indent=2), encoding="utf-8")

    def basla(self) -> None:
        threading.Thread(target=self._dongu, daemon=True).start()

    def ekle(self, zaman: datetime, mesaj: str, tekrar: str) -> None:
        with self._kilit:
            self.kayitlar.append({"zaman": zaman.isoformat(timespec="seconds"), "mesaj": mesaj, "tekrar": tekrar})
            self.kayitlar.sort(key=lambda k: k["zaman"])
            self._yaz()

    def bugunkuler(self) -> list:
        bugun = datetime.now().date()
        return [k for k in self.kayitlar if datetime.fromisoformat(k["zaman"]).date() == bugun]

    def _dongu(self) -> None:
        while True:
            try:
                self._kontrol()
            except Exception:
                logging.exception("Zamanlayıcı")
            time.sleep(5)

    def _kontrol(self) -> None:
        simdi = datetime.now()
        with self._kilit:
            degisti = False
            for k in list(self.kayitlar):
                z = datetime.fromisoformat(k["zaman"])
                if z > simdi:
                    continue
                gecikme = simdi - z
                if gecikme <= KACIRMA_SINIRI:
                    on_ek = f"(Saat {z:%H:%M} için kaçırılan hatırlatma) " if gecikme > timedelta(minutes=2) else ""
                    threading.Thread(target=self.hatirlat, args=(on_ek + k["mesaj"],), daemon=True).start()
                if k["tekrar"] == "yok":
                    self.kayitlar.remove(k)
                else:
                    while z <= simdi:
                        z = sonraki(z, k["tekrar"])
                    k["zaman"] = z.isoformat(timespec="seconds")
                degisti = True
            if degisti:
                self.kayitlar.sort(key=lambda k: k["zaman"])
                self._yaz()

    def araclar(self) -> list:
        def hatirlatici_kur(dakika: float, mesaj: str) -> str:
            """Belirtilen dakika sonra kullanıcıya hatırlatma yapar (saniye için dakika/60 ver).
            Lotus kapanıp açılsa da kaybolmaz."""
            if dakika <= 0:
                return Hata("Süre sıfırdan büyük olmalı.")
            if kayit_siri_mi(mesaj):
                return Hata(HASSAS_KAYIT_RED.format(ne="hatırlatma"))
            simdi = datetime.now()
            zaman = simdi + timedelta(minutes=dakika)
            self.ekle(zaman, mesaj, "yok")
            kartlar.goster("sayac", mesaj=mesaj, tur="Hatırlatıcı", baslangic=simdi.timestamp() * 1000,
                           bitis=zaman.timestamp() * 1000, saat=f"{zaman:%H:%M}")
            return f"Hatırlatıcı kuruldu: saat {zaman:%H:%M}, '{mesaj}'."

        def alarm_kur(saat: str, mesaj: str, tekrar: str, tarih: str) -> str:
            """Belirli bir saate alarm/hatırlatma kurar.
            saat: 'SS:DD' (ör. '07:30'). tekrar: 'yok', 'her_gun', 'hafta_ici', 'hafta_sonu' veya 'her_hafta'.
            tarih: 'YYYY-AA-GG' ya da boş metin (boşsa bugün; saat geçtiyse yarın)."""
            try:
                ss, dd = (int(x) for x in saat.strip().split(":"))
                gun = datetime.strptime(tarih.strip(), "%Y-%m-%d") if tarih.strip() else datetime.now()
                zaman = gun.replace(hour=ss, minute=dd, second=0, microsecond=0)
            except ValueError:
                return Hata("Saat 'SS:DD', tarih 'YYYY-AA-GG' biçiminde olmalı.")
            if kayit_siri_mi(mesaj):
                return Hata(HASSAS_KAYIT_RED.format(ne="alarm"))
            tekrar = tekrar.strip() if tekrar.strip() in TEKRARLAR else "yok"
            while zaman <= datetime.now() or not _uygun(zaman, tekrar):
                zaman += timedelta(days=1)
            self.ekle(zaman, mesaj, tekrar)
            ne_zaman = f"{zaman:%d.%m} {GUNLER[zaman.weekday()]} {zaman:%H:%M}"
            kartlar.goster("sayac", mesaj=mesaj, tur="Alarm", baslangic=datetime.now().timestamp() * 1000,
                           bitis=zaman.timestamp() * 1000, saat=ne_zaman,
                           tekrar="" if tekrar == "yok" else tekrar.replace("_", " "))
            return f"Alarm kuruldu: {ne_zaman}, '{mesaj}'" + ("" if tekrar == "yok" else f", tekrar: {tekrar}") + "."

        def hatirlaticilari_listele() -> str:
            """Kurulu hatırlatıcı ve alarmları numaralarıyla listeler."""
            if not self.kayitlar:
                return "Kurulu hatırlatıcı yok."
            return "\n".join(
                f"{i}. {datetime.fromisoformat(k['zaman']):%d.%m %H:%M} - {k['mesaj']}"
                + ("" if k["tekrar"] == "yok" else f" ({k['tekrar']})")
                for i, k in enumerate(self.kayitlar, 1))

        def hatirlatici_sil(numara: int) -> str:
            """hatirlaticilari_listele'deki numarasına göre bir hatırlatıcı/alarmı siler."""
            with self._kilit:
                if not 1 <= int(numara) <= len(self.kayitlar):
                    return Hata("Böyle bir numara yok.")
                k = self.kayitlar.pop(int(numara) - 1)
                self._yaz()
            return f"Silindi: {k['mesaj']}."

        return [hatirlatici_kur, alarm_kur, hatirlaticilari_listele, hatirlatici_sil]
