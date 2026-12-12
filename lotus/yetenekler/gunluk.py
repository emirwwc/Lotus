"""Günlük özet: 'günaydın' dendiğinde hava, hatırlatıcılar ve yapılacaklar bir arada."""
from datetime import datetime


def araclar(saat_fn, hava_fn, zamanlayici, notlar) -> list:
    def gunun_ozeti() -> str:
        """Günün özeti: tarih/saat, hava durumu, bugünkü hatırlatıcılar ve bitmemiş işler.
        Kullanıcı 'günaydın', 'bugün neler var', 'günün özeti' dediğinde kullan; sıcak ve kısa özetle."""
        parcalar = [saat_fn(), hava_fn("")]
        bugun = zamanlayici.bugunkuler()
        parcalar.append("Bugünkü hatırlatıcılar: " + (
            "; ".join(f"{datetime.fromisoformat(k['zaman']):%H:%M} {k['mesaj']}" for k in bugun) or "yok"))
        isler = notlar.acik_isler()
        parcalar.append("Bitmemiş işler: " + ("; ".join(isler[:8]) or "yok"))
        return "\n".join(parcalar)

    return [gunun_ozeti]
