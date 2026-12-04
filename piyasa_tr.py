# -*- coding: utf-8 -*-
"""
Türkiye piyasaları: Borsa İstanbul, altın ve döviz
==================================================
BIST 100, BIST 30, gram altın, ons altın, dolar/TL ve euro/TL için
günlük değişimli tablo hazırlar (açılış ve kapanış mesajları).
"""

import html
import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import requests

log = logging.getLogger("haber-bot")

TR_SAAT = timezone(timedelta(hours=3))
ONS_GRAM = 31.1034768
TARAYICI = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
            "accept": "application/json"}


def tr_sayi(x, ondalik=2):
    s = f"{x:,.{ondalik}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def yahoo_meta(sembol):
    for sunucu in ("query1", "query2"):
        try:
            yanit = requests.get(f"https://{sunucu}.finance.yahoo.com/v8/finance/chart/{quote(sembol)}",
                                 params={"range": "1d", "interval": "5m"}, headers=TARAYICI, timeout=20)
            yanit.raise_for_status()
            return yanit.json()["chart"]["result"][0]["meta"]
        except Exception as hata:  # noqa: BLE001
            son = hata
    log.warning("Piyasa verisi alınamadı (%s): %s", sembol, son)
    return None


def altin_spot():
    try:
        yanit = requests.get("https://api.gold-api.com/price/XAU", headers=TARAYICI, timeout=20)
        yanit.raise_for_status()
        fiyat = float(yanit.json()["price"])
        return fiyat if fiyat > 0 else None
    except Exception as hata:  # noqa: BLE001
        log.warning("Anlık altın fiyatı alınamadı: %s", hata)
        return None


def _fiyat_onceki(meta):
    if not meta:
        return None, None
    fiyat = meta.get("regularMarketPrice")
    onceki = meta.get("chartPreviousClose") or meta.get("previousClose")
    if not fiyat or not onceki:
        return None, None
    return float(fiyat), float(onceki)


def veriler():
    """Tablo satırları ve BIST seans bilgisi. BIST verisi yoksa None."""
    meta = {s: yahoo_meta(s) for s in ("XU100.IS", "XU030.IS", "USDTRY=X", "EURTRY=X", "GC=F")}
    bist, bist_onceki = _fiyat_onceki(meta["XU100.IS"])
    if bist is None:
        return None
    satirlar = [("BIST 100", tr_sayi(bist, 2), (bist / bist_onceki - 1) * 100)]
    b30, b30_onceki = _fiyat_onceki(meta["XU030.IS"])
    if b30:
        satirlar.append(("BIST 30", tr_sayi(b30, 2), (b30 / b30_onceki - 1) * 100))

    usd, usd_onceki = _fiyat_onceki(meta["USDTRY=X"])
    eur, eur_onceki = _fiyat_onceki(meta["EURTRY=X"])
    gc, gc_onceki = _fiyat_onceki(meta["GC=F"])
    ons = altin_spot() or gc
    ons_degisim = (gc / gc_onceki - 1) * 100 if gc else None
    if ons and usd and ons_degisim is not None:
        gram = ons / ONS_GRAM * usd
        gram_onceki = (ons / (1 + ons_degisim / 100)) / ONS_GRAM * usd_onceki
        satirlar.append(("Gram altın", "₺" + tr_sayi(gram, 0), (gram / gram_onceki - 1) * 100))
    if ons and ons_degisim is not None:
        satirlar.append(("Ons altın", "$" + tr_sayi(ons, 0), ons_degisim))
    if usd:
        satirlar.append(("Dolar/TL", tr_sayi(usd, 2), (usd / usd_onceki - 1) * 100))
    if eur:
        satirlar.append(("Euro/TL", tr_sayi(eur, 2), (eur / eur_onceki - 1) * 100))

    donem = (meta["XU100.IS"].get("currentTradingPeriod") or {}).get("regular") or {}
    return {"satirlar": satirlar, "bist_degisim": satirlar[0][2], "acilis": donem.get("start"),
            "kapanis": donem.get("end"), "son_islem": meta["XU100.IS"].get("regularMarketTime") or 0}


def _yorum(d, tur):
    if tur == "acilis":
        for esik, metin in ((1, "🚀 Borsa güne güçlü alımlarla başladı"), (0.2, "🟢 Borsa güne alıcılı başladı"),
                            (-0.2, "➖ Borsa güne yatay başladı"), (-1, "🔴 Borsa güne satıcılı başladı")):
            if (esik > 0 and d >= esik) or (esik <= 0 and d > esik):
                return metin
        return "🩸 Borsa güne sert satışlarla başladı"
    for esik, metin in ((1.5, "🚀 Borsada güçlü bir yükseliş günü"), (0.3, "📈 Borsa günü alıcılı kapattı"),
                        (-0.3, "➖ Borsa günü yatay kapattı"), (-1.5, "📉 Borsa günü satıcılı kapattı")):
        if (esik > 0 and d >= esik) or (esik <= 0 and d > esik):
            return metin
    return "🩸 Borsada sert düşüş günü"


def mesaj(tur, v, imza="", test=False):
    esc = lambda m: html.escape(m, quote=False)  # noqa: E731
    genislik_ad = max(len(a) for a, _, _ in v["satirlar"])
    genislik_deger = max(len(d) for _, d, _ in v["satirlar"])
    tablo = [f"{a:<{genislik_ad}}  {d:>{genislik_deger}}  {'▲' if p >= 0 else '▼'} %{tr_sayi(abs(p), 2)}"
             for a, d, p in v["satirlar"]]
    satirlar = ["🧪 <i>TEST MESAJI</i>"] if test else []
    satirlar.append("🇹🇷🔔 <b>BORSA İSTANBUL AÇILDI</b>" if tur == "acilis" else "🇹🇷🏁 <b>BORSA İSTANBUL KAPANDI</b>")
    satirlar += ["", "<pre>" + esc("\n".join(tablo)) + "</pre>", f"<b>{_yorum(v['bist_degisim'], tur)}</b>"]
    if tur == "kapanis":
        d = v["bist_degisim"]
        satirlar.append(f"📊 BIST 100 günü <b>%{tr_sayi(abs(d), 2)} {'yükselişle' if d >= 0 else 'düşüşle'}</b> kapattı.")
    if imza:
        satirlar += ["", esc(imza)]
    return "\n".join(satirlar)


def tr_tarih(zaman):
    return datetime.fromtimestamp(zaman, TR_SAAT).strftime("%Y-%m-%d")
