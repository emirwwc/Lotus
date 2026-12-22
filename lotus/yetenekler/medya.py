"""Windows medya denetimi (SMTC, GlobalSystemMediaTransportControlsSessionManager) ile HEDEFLİ medya.

Genel medya tuşu öndeki/son uygulamaya gider; burada yalnız seçilen uygulamanın (Spotify) oturumu kullanılır.
Duraklatılmışken de çalan şarkı okunur. winrt paketi yoksa ya da yüklenemezse MedyaYok yükselir: çağıran eski
yönteme (pencere başlığı, hedefli WM_APPCOMMAND) düşer. Ağ yok, Web API yok.
"""
import concurrent.futures
import re
from dataclasses import dataclass

SURE = 3.0  # saniye: SMTC cevap vermezse beklenmez
_IS = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="smtc")  # WinRT tek iş parçacığında

TAMAMLANDI = 1  # AsyncStatus.COMPLETED
CALIYOR, DURAKLATILDI = 4, 5  # GlobalSystemMediaTransportControlsSessionPlaybackStatus
TEKRAR = {0: "kapalı", 1: "şarkı", 2: "liste"}  # MediaPlaybackAutoRepeatMode
KOMUTLAR = {"oynat_duraklat": "try_toggle_play_pause_async", "oynat": "try_play_async",
            "duraklat": "try_pause_async", "sonraki": "try_skip_next_async", "onceki": "try_skip_previous_async"}


class MedyaYok(Exception):
    """SMTC kullanılamıyor (winrt yok/yüklenemedi ya da cevap yok)."""


@dataclass
class Durum:
    baslik: str = ""
    sanatci: str = ""
    album: str = ""
    caliyor: bool | None = None
    karisik: bool | None = None  # uygulama bildirmiyorsa None
    tekrar: str | None = None    # "kapalı" / "şarkı" / "liste" ya da None


def spotify_mu(uygulama_kimligi: str) -> bool:
    """Spotify masaüstü ('Spotify.exe') ya da Microsoft Store sürümü (SpotifyAB.SpotifyMusic_…!Spotify).
    Tarayıcıdaki Spotify (Chrome/Edge oturumu) sayılmaz."""
    k = str(uygulama_kimligi or "").strip().lower()
    return bool(re.fullmatch(r"(.*\\)?spotify\.exe", k) or k.startswith("spotifyab.spotifymusic_"))


def _yukle():
    try:
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Yonetici
    except Exception as e:  # noqa: BLE001  paket yok ya da (paketlenmiş exe'de) projeksiyon tablosu eksik
        raise MedyaYok(str(e)) from e
    return Yonetici


def kullanilabilir() -> bool:
    try:
        _yukle()
        return True
    except MedyaYok:
        return False


def _calistir(is_):
    """asyncio kullanılmaz (olay döngüsü yerel soket açar): WinRT işlemleri işçi iş parçacığında senkron beklenir."""
    try:
        return _IS.submit(is_).result(timeout=SURE + 0.5)
    except MedyaYok:
        raise
    except Exception as e:  # noqa: BLE001  zaman aşımı, COM hatası
        raise MedyaYok(type(e).__name__) from e


def _bekle(islem):
    """IAsyncOperation: en çok SURE saniye beklenir, sonucu döner."""
    if int(islem.wait(SURE)) != TAMAMLANDI:
        raise MedyaYok("SMTC cevap vermedi")
    return islem.get_results()


def _oturum(eslesir):
    yonetici = _bekle(_yukle().request_async())
    return next((o for o in yonetici.get_sessions() if eslesir(o.source_app_user_model_id)), None)


def _deger(f, varsayilan=None):
    try:
        return f()
    except Exception:  # noqa: BLE001  uygulama bildirmiyor (IReference boş) ya da tür paketi yok
        return varsayilan


class SmtcSaglayici:
    def durum(self, eslesir=spotify_mu) -> Durum | None:
        """Uygulamanın oturumu yoksa None (uygulama kapalı ya da hiç çalmadı)."""
        def is_():
            o = _oturum(eslesir)
            if o is None:
                return None
            d = Durum()
            ozellik = _bekle(o.try_get_media_properties_async())
            if ozellik is not None:
                d.baslik, d.sanatci, d.album = (ozellik.title or ""), (ozellik.artist or ""), (ozellik.album_title or "")
            bilgi = o.get_playback_info()
            if bilgi is not None:
                durum = _deger(lambda: int(bilgi.playback_status))
                d.caliyor = None if durum is None else durum == CALIYOR
                karisik = _deger(lambda: bilgi.is_shuffle_active)
                d.karisik = None if karisik is None else bool(karisik)
                tekrar = _deger(lambda: bilgi.auto_repeat_mode)
                d.tekrar = None if tekrar is None else TEKRAR.get(_deger(lambda: int(tekrar)))
            return d
        return _calistir(is_)

    def komut(self, ad: str, eslesir=spotify_mu) -> bool | None:
        """True: uygulama kabul etti; False: reddetti; None: oturum yok."""
        yontem = KOMUTLAR[ad]

        def is_():
            o = _oturum(eslesir)
            if o is None:
                return None
            return bool(_bekle(getattr(o, yontem)()))
        return _calistir(is_)


SAGLAYICI = SmtcSaglayici()


def dene() -> int:
    """Derleme kontrolü (Lotus.exe --medya-dene): paketlenmiş exe'de winrt ve medya projeksiyonu yükleniyor mu?
    Hiçbir medya oturumuna bakılmaz. 0 = tamam."""
    try:
        yonetici = _yukle()
        return 0 if callable(getattr(yonetici, "request_async", None)) else 2
    except MedyaYok:
        return 1
