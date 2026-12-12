"""Müzik: şarkı çalma (YouTube'da ilk sonucu doğrudan oynatır), Spotify'da çalan şarkı ve arama.
(Oynat/duraklat/sonraki için medya_kontrol aracı kullanılır.)

Not: Spotify'da bir şarkıyı doğrudan başlatmak Spotify Web API (OAuth + Premium) ister; bu yüzden şarkı
çalma YouTube üzerinden yapılır.
"""
import ctypes
import os
import re
import urllib.parse
import webbrowser
from ctypes import wintypes

import httpx
import psutil

from ..onay import Hata

u = ctypes.windll.user32


def _spotify_basliklari() -> list:
    pidler = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "spotify.exe"}
    if not pidler:
        return []
    basliklar = []
    geri = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pidler:
            n = u.GetWindowTextLengthW(h)
            if n:
                t = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(h, t, n + 1)
                basliklar.append(t.value)
        return True

    u.EnumWindows(geri(cb), 0)
    return basliklar


def youtube_ilk_video(sorgu: str):
    """YouTube aramasındaki ilk videonun (kimlik, başlık) bilgisini döndürür; bulamazsa None."""
    yanit = httpx.get("https://www.youtube.com/results", params={"search_query": sorgu, "hl": "tr"},
                      headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "tr"},
                      timeout=10, follow_redirects=True)
    # İlk "videoRenderer" bloğu reklam/kanal değil, gerçek video sonucudur
    eslesme = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})".*?"title":\{"runs":\[\{"text":"(.*?)"\}',
                        yanit.text)
    if not eslesme:
        return None
    baslik = eslesme.group(2).encode().decode("unicode_escape").encode("latin-1").decode("utf-8", "replace")
    return eslesme.group(1), baslik


def araclar() -> list:
    def sarki_cal(sorgu: str) -> str:
        """Bir şarkıyı / müziği HEMEN çalar: YouTube'da arar ve ilk videoyu tarayıcıda doğrudan oynatır.
        Kullanıcı 'şu şarkıyı aç/çal', 'rahatlatıcı bir şey çal', 'Duman'dan bir şarkı aç' dediğinde kullan.
        sorgu: şarkı adı, sanatçı ya da tarz (ör. 'Duman Senden Daha Güzel', 'rahatlatıcı lo-fi müzik')."""
        try:
            sonuc = youtube_ilk_video(sorgu)
        except httpx.HTTPError as e:
            return Hata(f"YouTube'a ulaşılamadı: {e}")
        if not sonuc:
            webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(sorgu))
            return "Doğrudan çalınacak video bulunamadı, YouTube'da arama sonuçlarını açtım."
        kimlik, baslik = sonuc
        webbrowser.open(f"https://www.youtube.com/watch?v={kimlik}")
        return f"Çalıyor: {baslik}"

    def calan_sarki() -> str:
        """Spotify'da şu an çalan şarkıyı ve sanatçıyı söyler ('bu şarkı ne', 'kim söylüyor')."""
        basliklar = _spotify_basliklari()
        if not basliklar:
            return Hata("Spotify açık değil.")
        sarki = next((b for b in basliklar if " - " in b), None)
        return f"Çalan: {sarki}" if sarki else "Spotify açık ama şu an bir şey çalmıyor (duraklatılmış)."

    def spotify_ara(sorgu: str) -> str:
        """Sadece kullanıcı özellikle 'Spotify'da ara' derse: Spotify'da arama sayfasını açar (çalmaz,
        sonucu kullanıcı seçer). Şarkıyı hemen çalmak için sarki_cal kullan."""
        try:
            os.startfile("spotify:search:" + urllib.parse.quote(sorgu))
        except OSError:
            return Hata("Spotify yüklü değil ya da açılamadı.")
        return f"Spotify'da '{sorgu}' arandı."

    return [sarki_cal, calan_sarki, spotify_ara]
