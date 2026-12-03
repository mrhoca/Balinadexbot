# -*- coding: utf-8 -*-
"""
BalinaDex teknik analiz grafikleri
==================================
BTC, ETH, SOL gibi coinler için 4 saatlik grafik çizer:
  - destek ve direnç bölgeleri (geçmiş tepe/dip noktalarından),
  - trend çizgileri (yükselen dipler / alçalan tepeler),
  - trend bulutu (hareketli ortalama çizgisi yerine renkli bant),
  - üstte "BalinaDex" yazısı ve @balinadex.
Stil: "Derin Okyanus" (koyu lacivert, camgöbeği/turkuaz; sarı ve krem yok).
"""

import io
import logging
from datetime import datetime, timedelta, timezone

import numpy as np
import requests
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

log = logging.getLogger("haber-bot")

TR_SAAT = timezone(timedelta(hours=3))
TARAYICI = "Mozilla/5.0 (compatible; BalinaDexHaberBot/1.0)"

KRAKEN_CIFT = {"BTC": "XBTUSD", "ETH": "ETHUSD", "SOL": "SOLUSD", "XRP": "XRPUSD", "DOGE": "XDGUSD",
               "ADA": "ADAUSD", "AVAX": "AVAXUSD", "LINK": "LINKUSD", "DOT": "DOTUSD", "LTC": "LTCUSD",
               "SUI": "SUIUSD", "TRX": "TRXUSD", "XLM": "XLMUSD", "UNI": "UNIUSD", "NEAR": "NEARUSD",
               "BCH": "BCHUSD", "AAVE": "AAVEUSD", "APT": "APTUSD", "ARB": "ARBUSD", "OP": "OPUSD"}
BITSTAMP_CIFT = {k: k.lower() + "usd" for k in KRAKEN_CIFT}

RENK = {
    "arka_ust": "#0B2E4D", "arka_alt": "#020C17", "kenar": "#03121F",
    "izgara": "#1A4466", "yazi": "#E8F6FF", "soluk": "#7FA9C9",
    "yukselis": "#2EE6A8", "dusus": "#FF4F6E",
    "direnc": "#FF5C7A", "destek": "#2BD4F5", "trend": "#E8F6FF",
    "bulut_boga": "#1FD1C1", "bulut_ayi": "#FF4F6E", "fiyat": "#9BE7FF", "marka": "#2BD4F5",
}
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül",
         "Ekim", "Kasım", "Aralık"]
AYLAR_KISA = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]


# ─────────────────────────────── YARDIMCI ───────────────────────────────

def tr_sayi(x, ondalik):
    s = f"{x:,.{ondalik}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def fiyat_yaz(p):
    if p >= 1000:
        return "$" + tr_sayi(p, 0)
    if p >= 10:
        return "$" + tr_sayi(p, 2)
    if p >= 1:
        return "$" + tr_sayi(p, 3)
    return "$" + tr_sayi(p, 4)


def ema(x, n):
    a = 2 / (n + 1)
    out = np.empty_like(x)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def atr(h, l, c, n=14):
    onceki = np.concatenate([[c[0]], c[:-1]])
    tr = np.maximum(h - l, np.maximum(np.abs(h - onceki), np.abs(l - onceki)))
    return ema(tr, n)


# ─────────────────────────────── VERİ ───────────────────────────────

def mumlari_al(sembol, dakika=240):
    """[zaman, açılış, yüksek, düşük, kapanış] dizisi döndürür (eskiden yeniye)."""
    hatalar = []
    cift = KRAKEN_CIFT.get(sembol)
    if cift:
        try:
            yanit = requests.get("https://api.kraken.com/0/public/OHLC",
                                 params={"pair": cift, "interval": dakika},
                                 headers={"User-Agent": TARAYICI}, timeout=20)
            yanit.raise_for_status()
            js = yanit.json()
            if js.get("error"):
                raise ValueError(js["error"])
            sonuc = js["result"]
            anahtar = next(k for k in sonuc if k != "last")
            veri = np.array([[float(x) for x in satir[:5]] for satir in sonuc[anahtar]])
            if len(veri) >= 80:
                return veri
        except Exception as hata:  # noqa: BLE001
            hatalar.append(f"1: {hata}")
    cift = BITSTAMP_CIFT.get(sembol)
    if cift:
        try:
            yanit = requests.get(f"https://www.bitstamp.net/api/v2/ohlc/{cift}/",
                                 params={"step": dakika * 60, "limit": 1000},
                                 headers={"User-Agent": TARAYICI}, timeout=20)
            yanit.raise_for_status()
            satirlar = yanit.json()["data"]["ohlc"]
            veri = np.array([[float(s["timestamp"]), float(s["open"]), float(s["high"]),
                              float(s["low"]), float(s["close"])] for s in satirlar])
            veri = veri[np.argsort(veri[:, 0])]
            if len(veri) >= 80:
                return veri
        except Exception as hata:  # noqa: BLE001
            hatalar.append(f"2: {hata}")
    log.warning("Grafik verisi alınamadı (%s): %s", sembol, "; ".join(hatalar) or "veri yok")
    return None


# ─────────────────────────────── ANALİZ ───────────────────────────────

def pivotlar(h, l, k=5):
    n = len(h)
    tepe = [i for i in range(k, n - k) if h[i] >= h[i - k:i + k + 1].max()]
    dip = [i for i in range(k, n - k) if l[i] <= l[i - k:i + k + 1].min()]
    return tepe, dip


def seviyeler(h, l, c, a, tepe, dip):
    """En yakın 2 direnç ve 2 destek seviyesi."""
    n, fiyat = len(c), c[-1]
    noktalar = sorted([(h[i], i) for i in tepe] + [(l[i], i) for i in dip])
    tol = max(0.5 * a, fiyat * 0.004)
    kumeler = []
    for p, i in noktalar:
        if kumeler and p - np.mean(kumeler[-1]["f"]) <= tol:
            kumeler[-1]["f"].append(p)
            kumeler[-1]["i"].append(i)
        else:
            kumeler.append({"f": [p], "i": [i]})
    adaylar = []
    for k in kumeler:
        agirlik = np.array([0.4 + 0.6 * i / n for i in k["i"]])
        adaylar.append({"seviye": float(np.average(k["f"], weights=agirlik)), "dokunus": len(k["f"]),
                        "son": max(k["i"])})
    bosluk = 0.3 * a

    def sec(liste):
        guclu = [s for s in liste if s["dokunus"] >= 2 or s["son"] > n * 0.65]
        secilen = []
        for s in guclu or liste:
            if all(abs(s["seviye"] - x["seviye"]) > 1.2 * a for x in secilen):
                secilen.append(s)
            if len(secilen) == 2:
                break
        return [s["seviye"] for s in secilen]

    direnc = sec(sorted([s for s in adaylar if s["seviye"] > fiyat + bosluk], key=lambda s: s["seviye"]))
    destek = sec(sorted([s for s in adaylar if s["seviye"] < fiyat - bosluk], key=lambda s: -s["seviye"]))
    return direnc, destek


def trend_cizgisi(idx, deger, c, tur, tol, bas):
    """Dip (destek) veya tepe (direnç) noktalarından en iyi trend çizgisini bulur."""
    n = len(c)
    noktalar = [(i, v) for i, v in zip(idx, deger) if i >= bas]
    en_iyi = None
    for a in range(len(noktalar)):
        for b in range(a + 1, len(noktalar)):
            (i, vi), (j, vj) = noktalar[a], noktalar[b]
            if j - i < 6 or j < bas + (n - bas) * 0.35:
                continue
            m = (vj - vi) / (j - i)
            cizgi = vi + m * (np.arange(i, n) - i)
            if tur == "destek":
                kirik = c[i:] < cizgi - tol
            else:
                kirik = c[i:] > cizgi + tol
            ihlal = int(np.sum(kirik))
            # en fazla 1 kapanış dışarıda, son 12 mumda hiç kırılım yok
            if ihlal > 1 or kirik[-12:].any() or abs(cizgi[-1] - c[-1]) / c[-1] > 0.10:
                continue
            dokunus = sum(1 for k, vk in noktalar if k >= i and abs(vk - (vi + m * (k - i))) <= tol)
            skor = dokunus * 2 + (j - i) / n + j / n - ihlal * 1.5
            if en_iyi is None or skor > en_iyi[0]:
                en_iyi = (skor, i, vi, m, dokunus)
    if en_iyi and en_iyi[4] >= 2:
        _, i, vi, m, dokunus = en_iyi
        return {"i": i, "v": vi, "m": m, "dokunus": dokunus, "son": vi + m * (n - 1 - i)}
    return None


def analiz_hesapla(veri):
    t, o, h, l, c = veri.T
    n = len(c)
    a = atr(h, l, c)
    a_son = float(a[-1])
    e20, e50 = ema(c, 20), ema(c, 50)
    tepe, dip = pivotlar(h, l, 5)
    direnc, destek = seviyeler(h, l, c, a_son, tepe, dip)
    tol = max(0.35 * a_son, c[-1] * 0.003)
    bas = max(0, n - 150)
    t_destek = trend_cizgisi(dip, [l[i] for i in dip], c, "destek", tol, bas)
    t_direnc = trend_cizgisi(tepe, [h[i] for i in tepe], c, "direnc", tol, bas)
    if e20[-1] > e50[-1] and c[-1] > e50[-1]:
        egilim = "yukselis"
    elif e20[-1] < e50[-1] and c[-1] < e50[-1]:
        egilim = "dusus"
    else:
        egilim = "yatay"
    geri = min(6, n - 1)  # 6 x 4 saat = 24 saat
    return {"fiyat": float(c[-1]), "degisim24": float((c[-1] / c[-1 - geri] - 1) * 100),
            "direnc": direnc, "destek": destek, "trend_destek": t_destek, "trend_direnc": t_direnc,
            "egilim": egilim, "atr": a_son, "e20": e20, "e50": e50}


# ─────────────────────────────── ÇİZİM ───────────────────────────────

def _etiketleri_ayir(etiketler, min_ara):
    """Birbirine çok yakın fiyat etiketlerini dikeyde aralar."""
    etiketler = sorted(etiketler, key=lambda e: e[0])
    for k in range(1, len(etiketler)):
        if etiketler[k][0] - etiketler[k - 1][0] < min_ara:
            etiketler[k] = (etiketler[k - 1][0] + min_ara,) + etiketler[k][1:]
    return etiketler


def ciz(sembol, veri, s, gorunen=120, sag_bosluk=24, aralik_ad="4 saatlik"):
    t, o, h, l, c = veri.T
    n = len(c)
    bas = max(0, n - gorunen)
    x = np.arange(n)

    fig = plt.figure(figsize=(12, 6.75), dpi=150, facecolor=RENK["kenar"])
    ax = fig.add_axes([0.035, 0.10, 0.875, 0.74])
    ax.set_facecolor(RENK["arka_alt"])
    okyanus = LinearSegmentedColormap.from_list("okyanus", [RENK["arka_alt"], RENK["arka_ust"]])
    ax.imshow(np.linspace(0, 1, 256).reshape(-1, 1), extent=[0, 1, 0, 1], transform=ax.transAxes,
              origin="lower", aspect="auto", cmap=okyanus, zorder=-10)

    # Görünen fiyat aralığı (yakın seviyeler de sığsın)
    alt, ust = float(l[bas:].min()), float(h[bas:].max())
    for sv in s["direnc"][:1] + s["destek"][:1]:
        if alt * 0.93 < sv < ust * 1.07:
            alt, ust = min(alt, sv), max(ust, sv)
    pay = (ust - alt) * 0.07
    alt, ust = alt - pay, ust + pay
    yukseklik = ust - alt

    # Trend bulutu
    xs, a20, a50 = x[bas:], s["e20"][bas:], s["e50"][bas:]
    ax.fill_between(xs, a20, a50, where=a20 >= a50, interpolate=True, color=RENK["bulut_boga"],
                    alpha=0.17, linewidth=0, zorder=2)
    ax.fill_between(xs, a20, a50, where=a20 < a50, interpolate=True, color=RENK["bulut_ayi"],
                    alpha=0.14, linewidth=0, zorder=2)

    # Destek / direnç bölgeleri
    yari = max(0.22 * s["atr"], yukseklik * 0.006)
    etiketler = []
    for sv in s["direnc"]:
        ax.axhspan(sv - yari, sv + yari, color=RENK["direnc"], alpha=0.15, zorder=1, linewidth=0)
        ax.axhline(sv, color=RENK["direnc"], lw=1.0, ls=(0, (6, 4)), alpha=0.85, zorder=3)
        etiketler.append((sv, f"DİRENÇ  {fiyat_yaz(sv)}", RENK["direnc"]))
    for sv in s["destek"]:
        ax.axhspan(sv - yari, sv + yari, color=RENK["destek"], alpha=0.15, zorder=1, linewidth=0)
        ax.axhline(sv, color=RENK["destek"], lw=1.0, ls=(0, (6, 4)), alpha=0.85, zorder=3)
        etiketler.append((sv, f"DESTEK  {fiyat_yaz(sv)}", RENK["destek"]))

    # Trend çizgileri
    for tc in (s["trend_destek"], s["trend_direnc"]):
        if not tc:
            continue
        x0, x1 = max(tc["i"], bas), n - 1 + sag_bosluk * 0.45
        y0, y1 = tc["v"] + tc["m"] * (x0 - tc["i"]), tc["v"] + tc["m"] * (x1 - tc["i"])
        ax.plot([x0, x1], [y0, y1], color=RENK["trend"], lw=1.8, alpha=0.9, zorder=6, solid_capstyle="round")

    # Mumlar
    min_govde = yukseklik * 0.0015
    for i in range(bas, n):
        renk = RENK["yukselis"] if c[i] >= o[i] else RENK["dusus"]
        ax.vlines(i, l[i], h[i], color=renk, linewidth=1.0, alpha=0.95, zorder=4)
        ax.add_patch(Rectangle((i - 0.33, min(o[i], c[i])), 0.66, max(abs(c[i] - o[i]), min_govde),
                               facecolor=renk, edgecolor=renk, linewidth=0.5, zorder=5))

    # Güncel fiyat
    ax.axhline(c[-1], color=RENK["fiyat"], lw=0.9, ls=(0, (1, 3)), alpha=0.8, zorder=3)
    ax.annotate(fiyat_yaz(c[-1]), xy=(1.0, c[-1]), xycoords=("axes fraction", "data"), xytext=(4, 0),
                textcoords="offset points", va="center", ha="left", fontsize=10, weight="bold",
                color=RENK["kenar"], zorder=10, annotation_clip=False,
                bbox=dict(boxstyle="round,pad=0.3", fc=RENK["fiyat"], ec="none"))

    # Seviye etiketleri (sağdaki boşlukta)
    for y, yazi, renk in _etiketleri_ayir([e for e in etiketler if alt < e[0] < ust], yukseklik * 0.05):
        ax.text(n + 1.0, y, yazi, va="center", ha="left", fontsize=9, weight="bold", color=RENK["kenar"],
                zorder=9, bbox=dict(boxstyle="round,pad=0.28", fc=renk, ec="none", alpha=0.92))

    # Filigran
    ax.text(0.5, 0.5, "BalinaDex", transform=ax.transAxes, fontsize=84, weight="bold", color="#FFFFFF",
            alpha=0.045, ha="center", va="center", zorder=0)

    # Eksenler
    ax.set_xlim(bas - 1, n - 1 + sag_bosluk)
    ax.set_ylim(alt, ust)
    ax.set_autoscale_on(False)
    for k in ax.spines.values():
        k.set_visible(False)
    ax.yaxis.tick_right()
    ax.tick_params(colors=RENK["soluk"], labelsize=9, length=0, pad=6)
    ax.grid(axis="y", color=RENK["izgara"], alpha=0.35, lw=0.6)
    ax.grid(axis="x", color=RENK["izgara"], alpha=0.18, lw=0.6)
    ondalik = 0 if c[-1] >= 1000 else (2 if c[-1] >= 10 else 4)
    # Güncel fiyat etiketinin üstüne binen eksen yazısını gizle
    ax.yaxis.set_major_formatter(plt.FuncFormatter(
        lambda v, _: "" if abs(v - c[-1]) < yukseklik * 0.035 else tr_sayi(v, ondalik)))
    adim = max(1, (n - bas) // 6)
    konumlar = list(range(bas + adim // 2, n, adim))
    ax.set_xticks(konumlar)
    ax.set_xticklabels([f"{datetime.fromtimestamp(t[i], TR_SAAT).day} "
                        f"{AYLAR_KISA[datetime.fromtimestamp(t[i], TR_SAAT).month - 1]}" for i in konumlar])

    # Başlık ve marka
    simdi = datetime.now(TR_SAAT)
    fig.text(0.035, 0.925, f"{sembol}/USD", fontsize=24, weight="bold", color=RENK["yazi"])
    fig.text(0.035, 0.877, f"{aralik_ad.capitalize()} grafik • {simdi.day} {AYLAR[simdi.month - 1]} {simdi.year}",
             fontsize=11, color=RENK["soluk"])
    egilim = {"yukselis": ("▲ YÜKSELİŞ EĞİLİMİ", RENK["yukselis"]),
              "dusus": ("▼ DÜŞÜŞ EĞİLİMİ", RENK["dusus"]),
              "yatay": ("◆ YATAY / KARARSIZ", RENK["soluk"])}[s["egilim"]]
    fig.text(0.47, 0.915, egilim[0], ha="center", va="center", fontsize=12, weight="bold", color=RENK["kenar"],
             bbox=dict(boxstyle="round,pad=0.45", fc=egilim[1], ec="none"))
    fig.text(0.91, 0.925, "BalinaDex", ha="right", fontsize=24, weight="bold", color=RENK["marka"])
    fig.text(0.91, 0.877, "@balinadex", ha="right", fontsize=11, color=RENK["soluk"])

    # Açıklama
    x_ac = 0.035
    for yazi, renk in (("■ Direnç bölgesi", RENK["direnc"]), ("■ Destek bölgesi", RENK["destek"]),
                       ("— Trend çizgisi", RENK["trend"]), ("▒ Trend bulutu", RENK["bulut_boga"])):
        fig.text(x_ac, 0.035, yazi, fontsize=9.5, color=renk)
        x_ac += 0.135

    tampon = io.BytesIO()
    fig.savefig(tampon, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    return tampon.getvalue()


# ─────────────────────────────── DOĞAL YORUM ───────────────────────────────
# Coin adına ek getirmeyen kalıplar kullanılır ("BTC grafiğinde", "BTC tarafında"),
# böylece hangi coin olursa olsun Türkçe doğru kalır.

def _yuzde(x):
    return "%" + tr_sayi(abs(x), 1)


def yorum_yaz(r, tohum=""):
    import random
    rnd = random.Random(f"{tohum}-{r['sembol']}")
    S, d, f = r["sembol"], r["degisim24"], r["fiyat"]
    R, D = r["direnc"], r["destek"]
    cumleler = []

    # 1) Genel görünüm
    if r["egilim"] == "yukselis":
        secenek = ([f"{S} tarafında alıcılar kontrolü elinde tutuyor, son 24 saatte {_yuzde(d)} yükseliş var.",
                    f"{S} günü pozitif geçiriyor; fiyat 24 saatte {_yuzde(d)} artı yazdı.",
                    f"{S} grafiğinde yükseliş yapısı güçlü, son 24 saatteki artış {_yuzde(d)}."]
                   if d > 1.5 else
                   [f"{S} grafiğinde ana yön yukarı, ancak bugün {_yuzde(d)} geri çekilme yaşandı.",
                    f"{S} yükseliş trendinde ama son 24 saatte {_yuzde(d)} kâr satışı gördü."]
                   if d < -1.5 else
                   [f"{S} yükseliş yapısını koruyor ama bugün hareket sakin.",
                    f"{S} grafiğinde trend hâlâ yukarı yönlü, momentum ise biraz yavaşladı.",
                    f"{S} için tablo olumlu, fakat alıcılar bugün acele etmiyor."])
    elif r["egilim"] == "dusus":
        secenek = ([f"{S} tarafında satış baskısı sürüyor, son 24 saatte {_yuzde(d)} kayıp var.",
                    f"{S} günü ezik geçiriyor; fiyat 24 saatte {_yuzde(d)} geriledi.",
                    f"{S} grafiğinde satıcılar ağır basıyor, düşüş {_yuzde(d)} seviyesinde."]
                   if d < -1.5 else
                   [f"{S} son 24 saatte {_yuzde(d)} toparlandı ama genel eğilim hâlâ aşağı yönlü.",
                    f"{S} tarafında {_yuzde(d)} tepki yükselişi var, fakat düşüş trendi henüz kırılmadı."]
                   if d > 1.5 else
                   [f"{S} düşüş eğiliminden henüz çıkabilmiş değil.",
                    f"{S} grafiğinde baskı devam ediyor ama satışlar biraz yavaşladı.",
                    f"{S} için kısa vadeli görünüm hâlâ zayıf."])
    elif abs(d) > 3:
        secenek = [f"{S} 24 saatte {_yuzde(d)} {'yükseldi' if d > 0 else 'geriledi'} ama grafikte net bir trend oluşmuş değil.",
                   f"{S} tarafında bugün sert bir hareket var ({'+' if d > 0 else '-'}{_yuzde(d)}), yön ise hâlâ netleşmedi."]
    else:
        secenek = [f"{S} bir süredir dar bir bantta sıkışmış durumda.",
                   f"{S} tarafında yön arayışı devam ediyor, ne alıcı ne satıcı net üstünlük kurabildi.",
                   f"{S} grafiği kararsız; fiyat belirgin bir yön çizemiyor."]
    cumleler.append(rnd.choice(secenek))

    # 2) Seviyeler
    r_uzak = (R[0] / f - 1) * 100 if R else None
    d_uzak = (1 - D[0] / f) * 100 if D else None
    if R and r_uzak < 2:
        devam = (f"burayı hacimli geçerse sıradaki durak {fiyat_yaz(R[1])} olur." if len(R) > 1
                 else "burayı geçerse yukarıda ciddi bir engel kalmıyor.")
        cumleler.append(rnd.choice([f"Fiyat {fiyat_yaz(R[0])} direncine dayanmış durumda; {devam}",
                                    f"{fiyat_yaz(R[0])} seviyesi şu an ilk engel; {devam}"]))
    elif D and d_uzak < 2:
        devam = (f"altında kapanış gelirse {fiyat_yaz(D[1])} bölgesine kadar geri çekilme görülebilir."
                 if len(D) > 1 else "altında kapanış gelirse satışlar hızlanabilir.")
        cumleler.append(rnd.choice([f"{fiyat_yaz(D[0])} desteği kritik; {devam}",
                                    f"Gözler {fiyat_yaz(D[0])} desteğinde; {devam}"]))
    elif R and D:
        cumleler.append(rnd.choice([
            f"Yukarıda {fiyat_yaz(R[0])}, aşağıda {fiyat_yaz(D[0])} ana seviyeler; hangi taraf kırılırsa yön de netleşir.",
            f"Fiyat {fiyat_yaz(D[0])} ile {fiyat_yaz(R[0])} arasında; bu aralığın dışına çıkış önemli olacak.",
            f"{fiyat_yaz(R[0])} direnci ile {fiyat_yaz(D[0])} desteği arasındaki sıkışmayı izliyoruz."]))
    elif R:
        cumleler.append(f"İlk direnç {fiyat_yaz(R[0])}; aşağıda yakın bir destek görünmüyor, dikkatli olmak lazım.")
    elif D:
        cumleler.append(f"Yukarıda yakın bir direnç yok, fiyat zirve bölgesinde; ilk destek {fiyat_yaz(D[0])}.")

    # 3) Trend çizgisi (varsa)
    td, tr_ = r.get("trend_destek"), r.get("trend_direnc")
    secim = rnd.random()
    if td and (secim < 0.6 or not tr_):
        ad = "yükselen trend desteği" if td["m"] > 0 else "kanalın alt çizgisi"
        cumleler.append(rnd.choice([
            f"Grafikteki {ad} {fiyat_yaz(td['son'])} civarından geçiyor, bu çizgi korundukça yapı bozulmaz.",
            f"{ad.capitalize()} {fiyat_yaz(td['son'])} civarında, burası ilk savunma hattı."]))
    elif tr_ and secim < 0.9:
        if tr_["m"] < 0:
            cumleler.append(rnd.choice([
                f"Düşen trend çizgisi {fiyat_yaz(tr_['son'])} seviyesinde; bu aşılmadan rahatlama zor.",
                f"{fiyat_yaz(tr_['son'])} civarındaki düşen trend çizgisi hâlâ fiyatı baskılıyor."]))
        else:
            cumleler.append(f"Yükselen kanalın üst çizgisi {fiyat_yaz(tr_['son'])} civarında, orada kâr satışı gelebilir.")

    # 4) Kapanış (bazen)
    if rnd.random() < 0.5:
        cumleler.append(rnd.choice(["Acele etmeden seviyeleri takip etmekte fayda var.",
                                    "Kapanışlara göre durumu yeniden değerlendireceğiz.",
                                    "Hacimle gelen kırılım beklemek daha sağlıklı olur."]))
    return " ".join(cumleler)


def analiz_et(sembol, veri=None):
    """Bir coin için analiz yapar ve grafiği çizer. Veri alınamazsa None döner."""
    veri = mumlari_al(sembol) if veri is None else veri
    if veri is None or len(veri) < 80:
        return None
    sonuc = analiz_hesapla(veri)
    sonuc["sembol"] = sembol
    sonuc["resim"] = ciz(sembol, veri, sonuc)
    return sonuc
