# -*- coding: utf-8 -*-
"""
BalinaDex listeleme takibi
==========================
Borsaların yeni coin listeleme (ve delist) duyurularını yakalar:
  - Duyuru takibi: Binance (listeleme + delist), OKX, Bitget, KuCoin
  - Yeni coin takibi: Coinbase, BtcTurk, Paribu (yeni işlem çifti açılınca)
Mesajlarda link ve başka kanal adı yok; sadece borsa adı ve coin.
"""

import html
import logging
import re
import time

import requests

log = logging.getLogger("haber-bot")

TARAYICI = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
            "Accept": "application/json", "lang": "en", "clienttype": "web"}

BORSA_ADI = {"binance": "Binance", "okx": "OKX", "bitget": "Bitget", "kucoin": "KuCoin",
             "coinbase": "Coinbase", "btcturk": "BtcTurk", "paribu": "Paribu"}
BORSA_DA = {"Binance": "Binance'te", "OKX": "OKX'te", "Bitget": "Bitget'te", "KuCoin": "KuCoin'de",
            "Coinbase": "Coinbase'te", "BtcTurk": "BtcTurk'te", "Paribu": "Paribu'da"}

LISTELEME_RE = re.compile(r"\b(will list|to list|gets listed|is listed|will launch .*spot|for spot trading|"
                          r"hodler airdrops?|launchpool|megadrop|world premiere|innovation)\b", re.I)
DELIST_RE = re.compile(r"\b(will delist|to delist|delisting of)\b", re.I)
HARIC_RE = re.compile(r"(futures|perpetual|copy trading|tokeni[sz]ed|stock|tradfi|margin|\bon earn\b|simple earn|"
                      r"\bconvert\b|\bloan\b|options|trading bot|alpha|migration|pre-market)", re.I)
TICKER_RE = re.compile(r"\(([A-Z0-9]{2,15})\)")
CIFT_RE = re.compile(r"\b([A-Z0-9]{2,15})/(?:USDT|USDC|USD|EUR|TRY)\b")
DOLGU = {"binance", "will", "list", "lists", "listed", "add", "adds", "launch", "launches", "introducing",
         "support", "supports", "delist", "and", "on", "the", "okx", "kucoin", "bitget", "to", "gets", "of",
         "notice", "spot", "new", "a", "an", "in", "for"}


def _json(url, params=None):
    yanit = requests.get(url, params=params, headers=TARAYICI, timeout=20)
    yanit.raise_for_status()
    return yanit.json()


# ─────────────────────────────── KAYNAKLAR ───────────────────────────────

def binance_duyurulari(katalog):
    js = _json("https://www.binance.com/bapi/composite/v1/public/cms/article/catalog/list/query",
               {"catalogId": katalog, "pageNo": 1, "pageSize": 10})
    return [(f"binance:{a['id']}", a.get("title", ""), None) for a in js["data"]["articles"]]


def okx_duyurulari():
    js = _json("https://www.okx.com/api/v5/support/announcements", {"annType": "announcements-new-listings"})
    sonuc = []
    for blok in js.get("data", []):
        for d in blok.get("details", []):
            sonuc.append((f"okx:{d.get('url') or d.get('title')}", d.get("title", ""),
                          int(d.get("pTime", 0)) / 1000 or None))
    return sonuc


def bitget_duyurulari():
    js = _json("https://api.bitget.com/api/v2/public/annoucements", {"language": "en_US", "annType": "coin_listings"})
    return [(f"bitget:{d['annId']}", d.get("annTitle", ""), int(d.get("cTime", 0)) / 1000 or None)
            for d in js.get("data", [])]


def kucoin_duyurulari():
    js = _json("https://api.kucoin.com/api/v3/announcements",
               {"annType": "new-listings", "lang": "en_US", "pageSize": 10})
    return [(f"kucoin:{d['annId']}", d.get("annTitle", ""), int(d.get("cTime", 0)) / 1000 or None)
            for d in js.get("data", {}).get("items", [])]


def coinbase_coinleri():
    urunler = _json("https://api.exchange.coinbase.com/products")
    return {u["base_currency"] for u in urunler
            if u.get("status") == "online" and not u.get("trading_disabled") and u.get("base_currency")}


def btcturk_coinleri():
    js = _json("https://api.btcturk.com/api/v2/server/exchangeinfo")
    return {s["numerator"] for s in js["data"]["symbols"] if s.get("status") == "TRADING" and s.get("numerator")}


def paribu_coinleri():
    js = _json("https://www.paribu.com/ticker")
    return {k.rsplit("_", 1)[0] for k in js if "_" in k}


DUYURU_KAYNAKLARI = {
    "binance": lambda: binance_duyurulari(48) + binance_duyurulari(161),   # 48: yeni listeleme, 161: delist
    "okx": okx_duyurulari,
    "bitget": bitget_duyurulari,
    "kucoin": kucoin_duyurulari,
}
COIN_KAYNAKLARI = {"coinbase": coinbase_coinleri, "btcturk": btcturk_coinleri, "paribu": paribu_coinleri}


# ─────────────────────────────── METİN ───────────────────────────────

def coinleri_bul(baslik):
    """Başlıktan 'Monad (MON)' gibi coin adlarını çıkarır."""
    coinler = []
    for m in TICKER_RE.finditer(baslik):
        onu = re.findall(r"[\w.\-&]+", baslik[:m.start()])[-4:]
        while onu and onu[0].lower() in DOLGU:
            onu.pop(0)
        # sondan geriye: başka bir coinin ticker'ına ya da dolgu kelimesine kadar
        ad = []
        for kelime in reversed(onu):
            if kelime.lower() in DOLGU or re.fullmatch(r"[A-Z0-9]{2,15}", kelime) and kelime in coinler:
                break
            ad.insert(0, kelime)
        ticker = m.group(1)
        coinler.append(f"{' '.join(ad)} ({ticker})" if ad and ad[-1] != ticker else ticker)
    if not coinler:
        coinler = list(dict.fromkeys(CIFT_RE.findall(baslik)))
    return list(dict.fromkeys(coinler))


def tur_belirle(baslik):
    if HARIC_RE.search(baslik):
        return None
    if DELIST_RE.search(baslik):
        return "delist"
    if LISTELEME_RE.search(baslik):
        return "liste"
    return None


def duyuru_mesaji(borsa, tur, baslik, cevir, imza):
    coinler = coinleri_bul(baslik)
    esc = lambda m: html.escape(m, quote=False)  # noqa: E731
    if coinler:
        liste = ", ".join(coinler[:6]) + (f" ve {len(coinler) - 6} coin daha" if len(coinler) > 6 else "")
        if tur == "delist":
            satirlar = [f"🚫 <b>{borsa.upper()} DELİST</b>",
                        f"{esc(borsa)} şu coinleri listeden çıkarıyor: <b>{esc(liste)}</b>"]
        else:
            satirlar = [f"🆕 <b>{borsa.upper()} LİSTELEME</b>",
                        f"{esc(borsa)} yeni coin listeliyor: <b>{esc(liste)}</b>"]
    else:
        ceviri = cevir(baslik) if cevir else None
        if not ceviri:
            return None
        satirlar = [("🚫" if tur == "delist" else "🆕") + f" <b>{borsa.upper()} DUYURUSU</b>", esc(ceviri)]
    if imza:
        satirlar += ["", esc(imza)]
    return "\n".join(satirlar)


def yeni_coin_mesaji(borsa, coinler, imza):
    liste = ", ".join(sorted(coinler)[:8])
    satirlar = [f"🆕 <b>{BORSA_DA[borsa].upper()} YENİ COIN</b>",
                f"{BORSA_DA[borsa]} işlemler başladı: <b>{html.escape(liste, quote=False)}</b>"]
    if imza:
        satirlar += ["", html.escape(imza, quote=False)]
    return "\n".join(satirlar)


# ─────────────────────────────── ANA KONTROL ───────────────────────────────

def yeni_listelemeler(durum, borsalar, cevir=None, imza="", maks=5):
    """Gönderilecek (anahtar, metin, işaretleme_fonksiyonu) listesi döndürür.
    İlk çalışmada (veya yeni eklenen borsada) mevcut her şeyi kaydeder, mesaj üretmez."""
    kayit = durum.setdefault("listeleme", {})
    gorulen = kayit.setdefault("duyuru", {})
    simdi = time.time()
    mesajlar = []

    for ad in borsalar:
        if ad in DUYURU_KAYNAKLARI:
            try:
                duyurular = DUYURU_KAYNAKLARI[ad]()
            except Exception as hata:  # noqa: BLE001
                log.warning("Listeleme kaynağı okunamadı (%s): %s", ad, str(hata)[:150])
                continue
            ilk = f"ilk:{ad}" not in gorulen
            for kimlik, baslik, zaman in duyurular:
                if kimlik in gorulen:
                    continue
                tur = tur_belirle(baslik)
                eski = zaman is not None and simdi - zaman > 24 * 3600
                if ilk or eski or tur is None:
                    gorulen[kimlik] = simdi
                    continue
                metin = duyuru_mesaji(BORSA_ADI[ad], tur, baslik, cevir, imza)
                if metin is None:
                    continue   # çeviri olmadı, sonra tekrar denenir
                mesajlar.append((kimlik, metin, lambda k=kimlik: gorulen.__setitem__(k, time.time())))
            gorulen[f"ilk:{ad}"] = simdi

        elif ad in COIN_KAYNAKLARI:
            try:
                simdiki = COIN_KAYNAKLARI[ad]()
            except Exception as hata:  # noqa: BLE001
                log.warning("Listeleme kaynağı okunamadı (%s): %s", ad, str(hata)[:150])
                continue
            if len(simdiki) < 10:
                continue   # eksik/bozuk yanıt
            onceki = set(kayit.get(ad, []))
            if not onceki:
                kayit[ad] = sorted(simdiki)   # ilk çalışma: sadece kaydet
                continue
            yeni = simdiki - onceki
            if yeni:
                borsa = BORSA_ADI[ad]

                def isaretle(a=ad, y=frozenset(yeni)):
                    kayit[a] = sorted(set(kayit.get(a, [])) | y)
                mesajlar.append((f"{ad}:{','.join(sorted(yeni))}", yeni_coin_mesaji(borsa, yeni, imza), isaretle))

    # 30 günden eski duyuru kayıtlarını temizle (ilk: işaretleri kalır)
    for k in [k for k, v in gorulen.items() if not k.startswith("ilk:") and simdi - v > 30 * 86400]:
        del gorulen[k]
    return mesajlar[:maks]
