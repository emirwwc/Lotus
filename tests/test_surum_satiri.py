"""⚙ › Genel'in altındaki "Lotus <sürüm> · Sorun bildir" satırı."""
from pathlib import Path

from lotus import surum

KOK = Path(__file__).resolve().parent.parent
HTML = (KOK / "ui" / "index.html").read_text(encoding="utf-8")


def test_satir_html_de_ve_sorun_baglantisi_yalniz_sorun_sitesini_acar():
    assert ('<p class="kucuk k-surum" id="kSurum">Lotus <span id="kSurumNo"></span> · '
            '<a href="#" id="kSurumSorun">Sorun bildir</a></p>') in HTML
    assert "$('kSurumSorun').onclick = e => { e.preventDefault(); if (api()) api().sorun_sitesi(); };" in HTML
    # sürüm düz metin olarak yazılır (HTML olarak yorumlanmaz)
    assert "$('kSurumNo').textContent = String((bilgi && bilgi.surum) || '');" in HTML
    # Genel bölümünün en altında: Sorun bildirme kutusundan sonra, Hafıza paneli dışında
    assert HTML.index('id="kRaporSonuc"') < HTML.index('id="kSurum"') < HTML.index('id="kDosya"')
    assert HTML.index('id="hPanel"') < HTML.index('id="kSurum"')


def test_ayar_bilgisi_surumu_surum_py_den_verir(monkeypatch):
    from lotus import arayuz, guncelleme, kurulum
    from lotus.yetenekler import gorme
    monkeypatch.setattr(kurulum, "bilgi", lambda: {"anahtar_var": False})
    monkeypatch.setattr(guncelleme, "ayar_acik", lambda: True)
    monkeypatch.setattr(gorme, "ayar_acik", lambda: False)
    api = object.__new__(arayuz.Api)
    api._mod = "live"
    assert api.ayar_bilgisi()["surum"] == surum.SURUM


_SURUM_BETIGI = """
<script>
setTimeout(() => {  // sahte API'nin ayar_bilgisi'ne sürüm eklenir (gerçek yol: ⚙ → kurulumAc('ayar', bilgi))
  const eski = window.pywebview.api;
  window.pywebview = {api: new Proxy({}, {get: (t, ad) => ad === 'ayar_bilgisi'
    ? (async () => ({...(await eski.ayar_bilgisi()), surum: '9.8.7<b>'})) : eski[ad]})};
}, 30);
setTimeout(() => {
  const g = id => document.getElementById(id);
  document.getElementById('sinamaSonuc').textContent = JSON.stringify({
    metin: g('kSurum').textContent, gorunur: g('kSurum').style.display !== 'none',
    kalin: g('kSurum').querySelector('b') !== null});
}, 2500);
</script>
"""


def test_hud_gercek_yoldan_surum_satiri_dolar(tmp_path):
    from test_gpu_indir import hud_ayarlarini_ac
    i = HTML.rindex("</body>")
    s = hud_ayarlarini_ac(tmp_path, "normal", HTML[:i] + _SURUM_BETIGI + HTML[i:])
    assert s == {"metin": "Lotus 9.8.7<b> · Sorun bildir", "gorunur": True, "kalin": False}
