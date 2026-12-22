"""1.4.0 adım 8: deneme modunda hafıza niyetleri — "bunu hatırla" dürüst cevabı, tercihler / hitap, "dün / geçen
hafta ne konuştuk" (6. adımdaki tarih süzgeciyle), "hafıza panelini aç" (deneme ve gerçek mod). Yalnız geçici klasör."""
import html as _h
import json
import re
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from lotus import arama, arayuz, dis_icerik, durum, kalici, unutma
from lotus import deneme_modu as dm
from lotus import hafiza as hm
from lotus import uzun_hafiza as uh
from lotus.hafiza import Hafiza

KOK = Path(__file__).resolve().parents[1]
BUGUN = date.today()


@pytest.fixture(autouse=True)
def ortam(tmp_path, monkeypatch):
    monkeypatch.setattr(hm, "DOSYA", tmp_path / "hafiza.json")
    monkeypatch.setattr(unutma, "DOSYA", tmp_path / "unutulanlar.json")
    monkeypatch.setattr(uh, "KLASOR", tmp_path / "konusmalar")
    monkeypatch.setattr(uh, "OZETLER", tmp_path / "ozetler.json")
    monkeypatch.setattr(arama, "DOSYA", tmp_path / "arama.db")
    monkeypatch.setattr(kalici, "_bildirici", None)
    monkeypatch.setattr(kalici, "_bekleyen", [])
    monkeypatch.setattr(kalici, "_bildirilen", set())
    monkeypatch.setattr(durum, "ek_talimatlar", [])
    monkeypatch.setitem(unutma.baglam, "gecmis", None)
    monkeypatch.setitem(unutma.baglam, "uzun", None)
    dis_icerik.sifirla()
    (tmp_path / "konusmalar").mkdir()
    yield tmp_path


def _anlayici(araclar=None):
    return dm.Anlayici(araclar or {}, simdi=lambda: datetime.combine(BUGUN, datetime.min.time()).replace(hour=12))


@pytest.mark.parametrize("metin, niyet", [
    ("hafıza panelini aç", "hafiza_paneli"), ("hafıza ayarlarını göster", "hafiza_paneli"),
    ("Lotus hafıza ekranını açar mısın", "hafiza_paneli"),
    ("dün ne konuştuk", "konusma_ara"), ("geçen hafta neler konuşmuştuk", "konusma_ara"),
    ("3 gün önce ne konuştuğumuzu hatırlıyor musun", "konusma_ara"), ("kasımda konuştuklarımız", "konusma_ara"),
    ("tercihlerim neler", "tercihler"), ("tercihlerimi söyle", "tercihler"), ("bana nasıl hitap ediyorsun", "tercihler"),
    ("bunu hatırla: annemin doğum günü 14 Mart", "hatirla"), ("aklında tut, kedimin adı Pamuk", "hatirla"),
    ("şunu unutma: yarın toplantı var", "hatirla"), ("hafızana kaydet kahveyi sade içerim", "hatirla"),
    # eski niyetler bozulmadı
    ("kedimin adını hatırlıyor musun", "hafiza_ara"), ("hafızanda kahve var mı", "hafiza_ara"),
    ("bunu unut", "unut"), ("Pamuk'u unut", "unut"), ("her şeyi unut", "unut"), ("hakkımda ne biliyorsun", "unut"),
    ("10 dakika sonra hatırlat", "hatirlatici"),
])
def test_niyetler(metin, niyet):
    n = _anlayici().anla(metin)
    assert n is not None and n.ad == niyet, (metin, n)


def test_unutma_demek_silme_karti_acmaz():
    """'Şunu unutma: …' önceden hafizadan_sil'e gidip silme adayı arıyordu."""
    cagri = []
    a = _anlayici({"hafizadan_sil": lambda *x: cagri.append(x) or "silindi"})
    cevap = a.cevapla("şunu unutma: annemin doğum günü 14 Mart")
    assert cagri == [] and "deneme modunda" in cevap.lower() and "anahtar" in cevap


def test_hatirla_durust_cevap_hicbir_sey_kaydetmez():
    cagri = []
    a = _anlayici({"hafizaya_kaydet": lambda *x: cagri.append(x) or "Kaydedildi."})
    cevap = a.cevapla("bunu hatırla: kedimin adı Pamuk")
    assert cevap.startswith("Deneme modunda hafızama bir şey kaydedemiyorum.") and "not al" in cevap
    assert cagri == [] and not hm.DOSYA.exists()


def _uzun_bagla():
    h = Hafiza()
    u = uh.UzunHafiza(h)
    unutma.bagla(uzun=u)
    return h, u


def test_tercihler_ve_hitap():
    a = _anlayici()
    assert a.cevapla("tercihlerim neler") == "Henüz bir tercihini bilmiyorum."
    h, _ = _uzun_bagla()
    h.ekle("Kısa cevap vermesini tercih ediyor", tur="tercih")
    h.ekle("Kedisinin adı Pamuk")  # bilgi: tercihlerde görünmez
    assert a.cevapla("tercihlerim neler") == "Bildiğim tercihlerin: Kısa cevap vermemi tercih ediyorsun."
    assert "kaydetmedim" in a.cevapla("bana nasıl hitap ediyorsun")
    h.ekle("Ona Kaptan diye seslenilmesini istiyor", tur="tercih")
    assert a.cevapla("bana nasıl hitap ediyorsun") == "Sana Kaptan diye seslenmemi istemiştin."
    for i in range(6):
        h.ekle(f"Tercih numarası {i} olan bir şeyi seviyor", tur="tercih")
    assert "Daha fazlası hafıza panelinde." in a.cevapla("tercihlerimi göster")


@pytest.mark.parametrize("kayit, cumle", [
    ("Ona Kaptan diye seslenilmesini istiyor", "Sana Kaptan diye seslenmemi istemiştin."),
    ("Kendisine resmi hitap edilmesini istiyor", "Sana resmi hitap etmemi istemiştin."),
    ("Kısa cevap verilmesini tercih ediyor", "Kısa cevap vermemi tercih ediyorsun."),
    ("Kısa cevap vermesini tercih ediyor.", "Kısa cevap vermemi tercih ediyorsun."),
    ("Caz müziği seviyor", "Caz müziği seviyorsun."), ("Sabah erken aranmayı sevmiyor", "Sabah erken aranmayı sevmiyorsun."),
    ("Kullanıcı acı yemekleri sever", "Acı yemekleri seversin."),
    ("Haberlerin yapılmasını istemiyor", "Haberlerin yapmamı istemiyorsun."),
    ("Kahveyi şekersiz içer", "Kayıtlı tercih: Kahveyi şekersiz içer."),
    ("Metrik birimler", "Kayıtlı tercih: Metrik birimler."),
])
def test_tercih_ikinci_kisiye_cevrilir(kayit, cumle):
    assert dm.tercih_cumlesi(kayit) == cumle


def _yaz(gun, satirlar):
    with open(uh.KLASOR / f"{gun.isoformat()}.jsonl", "a", encoding="utf-8") as f:
        for kim, metin, *ek in satirlar:
            f.write(json.dumps(dict({"saat": "20:00", "kim": kim, "metin": metin}, **(ek[0] if ek else {})),
                               ensure_ascii=False) + "\n")


def test_dun_ve_gecen_hafta_ne_konustuk_tarih_suzgeciyle():
    _, u = _uzun_bagla()
    araclar = {f.__name__: f for f in u.araclar()}
    a = _anlayici(araclar)
    dun = BUGUN - timedelta(days=1)
    gecen_hafta = BUGUN - timedelta(days=BUGUN.weekday() + 3)  # geçen haftanın perşembesi
    _yaz(dun, [("Sen", "Interstellar'ı izledim"), ("Lotus", "Harika bir film.")])
    _yaz(gecen_hafta, [("Sen", "koşuya başladım"), ("Lotus", "Başarılar!"),
                       ("Sen", "gizli konu", {"unutuldu": True})])
    cevap = a.cevapla("dün ne konuştuk")
    assert cevap.startswith("Şunları konuşmuşuz") and "Interstellar" in cevap and "koşu" not in cevap
    cevap = a.cevapla("geçen hafta ne konuşmuştuk")
    assert "koşuya başladım" in cevap and "Interstellar" not in cevap and "gizli" not in cevap
    u.ozetler[dun.isoformat()] = {"ozet": "Interstellar konuşuldu", "satir": 2}
    u._yaz()
    assert a.cevapla("dün ne konuştuk") == f"Şunları konuşmuşuz. {dun:%d.%m}: Interstellar konuşuldu."
    assert a.cevapla("geçen ay ne konuştuk") == "O zamana ait kayıtlı bir konuşma bulamadım." \
        or dun.month != BUGUN.month or gecen_hafta.month != BUGUN.month


def test_konusma_aramasi_araci_yoksa_durust():
    assert _anlayici().cevapla("dün ne konuştuk") == "O zamana ait kayıtlı bir konuşma bulamadım."


# ---------------------------------------------------------------- hafıza panelini aç


def test_deneme_modu_paneli_acar():
    cagri = []
    a = _anlayici({"hafiza_panelini_ac": lambda: cagri.append(1) or "Hafıza paneli açıldı."})
    assert a.cevapla("hafıza panelini aç") == "Hafıza panelini açtım." and cagri == [1]
    assert _anlayici({"hafiza_panelini_ac": lambda: "Bu modda HUD penceresi yok; hafıza paneli yalnız Lotus "
                                                     "penceresinde açılır."}).cevapla("hafıza panelini aç") \
        .startswith("Bu modda HUD penceresi yok")


def test_hud_paneli_acar_kompakttan_once_doner(monkeypatch):
    hud = arayuz.HudArayuz.__new__(arayuz.HudArayuz)
    hud.pencere, hud.kompakt, js, adimlar = object(), True, [], []
    monkeypatch.setattr(hud, "_js", lambda kod: js.append(kod), raising=False)
    monkeypatch.setattr(hud, "kompakt_yap", lambda acik: adimlar.append(acik) or "", raising=False)
    assert hud.hafiza_paneli_ac() == "Hafıza paneli açıldı."
    assert adimlar == [False] and js == ["lotus.hafizaPaneli()"]
    assert "yalnız Lotus penceresinde" in arayuz.Arayuz().hafiza_paneli_ac()


def test_gercek_modda_model_araci_var():
    kaynak = (KOK / "main.py").read_text(encoding="utf-8")
    assert "def hafiza_panelini_ac() -> str:" in kaynak and "[hud_gorunumu, hafiza_panelini_ac]" in kaynak
    assert dis_icerik.RISK["hafiza_panelini_ac"] == ("ic", "yok")  # yalnız ekranı açar: onay istemez


def test_edge_sesli_komut_paneli_hafiza_sekmesinde_acar(tmp_path):
    from test_gpu_indir import _edge
    edge = _edge()
    if not edge:
        pytest.skip("Microsoft Edge yok")
    betik = """<pre id="sinamaSonuc"></pre><script>
    window.pywebview = {api: new Proxy({
      ayar_bilgisi: async () => ({anahtar_var: false, gemini: {var: false}, groq: {var: false}, sehir: ''}),
      hafiza_listesi: async () => ({ok: true, kayitlar: [], toplam: 0, bas: 0, bilgi: 0, tercih: 0}),
    }, {get: (t, ad) => ad in t ? t[ad] : (async () => ({ok: true}))})};
    setTimeout(() => lotus.hafizaPaneli(), 200);
    setTimeout(() => {
      const g = id => document.getElementById(id);
      g('sinamaSonuc').textContent = JSON.stringify({acik: g('kurulum').classList.contains('acik'),
        hafiza: g('kurulum').classList.contains('hafiza'), bos: g('hListe').textContent});
    }, 1200);
    </script>"""
    html = (KOK / "ui" / "index.html").read_text(encoding="utf-8")
    ui = tmp_path / "ui"
    ui.mkdir()
    i = html.rindex("</body>")
    (ui / "index.html").write_text(html[:i] + betik + html[i:], encoding="utf-8")
    r = subprocess.run([edge, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                        "--disable-extensions", "--disable-sync", f"--user-data-dir={tmp_path / 'profil'}",
                        "--virtual-time-budget=3000", "--dump-dom", (ui / "index.html").as_uri()],
                       capture_output=True, timeout=90, encoding="utf-8", errors="replace")
    m = re.search(r'<pre id="sinamaSonuc">(.*?)</pre>', r.stdout, re.S)
    assert m and m.group(1), r.stdout[-500:] + r.stderr[-500:]
    s = json.loads(_h.unescape(m.group(1)))
    assert s["acik"] and s["hafiza"] and "Henüz hiçbir şey hatırlamıyorum." in s["bos"]
