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
import json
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
HARIC_RE = re.compile(r"(futures|perpetual|\bperps?\b|equity|copy trading|tokeni[sz]ed|stock|tradfi|margin|"
                      r"\bon earn\b|simple earn|\bconvert\b|\bloan\b|options|trading bot|alpha|migration|pre-market|"
                      r"pre-launch|xstocks?|\betf\b)", re.I)
COIN_TEKRAR_GUN = 7   # aynı borsada aynı coin için bu kadar gün içinde ikinci duyuru gönderilmez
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


FUTURES_RE = re.compile(r"binance futures will launch", re.I)
FUTURES_HARIC_RE = re.compile(r"(tradfi|pre-ipo|delist|stock|equity|bstocks?)", re.I)
VADELI_CIFT_RE = re.compile(r"\b([A-Z0-9]{2,15}?)(USDT|USDC)\b")


def binance_futures_duyurulari():
    """Binance Futures'ın yeni kripto vadeli kontrat duyuruları: (kimlik, başlık, None, kod)."""
    js = _json("https://www.binance.com/bapi/composite/v1/public/cms/article/catalog/list/query",
               {"catalogId": 48, "pageNo": 1, "pageSize": 20})
    return [(f"binancef:{a['id']}", a.get("title", ""), None, a.get("code"))
            for a in js["data"]["articles"]
            if FUTURES_RE.search(a.get("title", "")) and not FUTURES_HARIC_RE.search(a.get("title", ""))]


def vadeli_ciftler(baslik, kod=None):
    """Başlıktan (yoksa duyuru metninden) vadeli çiftleri bulur: ['HYPE/USDC', 'TRX/USDC']."""
    bul = lambda metin: list(dict.fromkeys(f"{m.group(1)}/{m.group(2)}" for m in VADELI_CIFT_RE.finditer(metin)  # noqa: E731
                                           if m.group(1) not in ("USDT", "USDC", "BUSD")))
    ciftler = bul(baslik)
    if not ciftler and kod:
        detay = _json("https://www.binance.com/bapi/composite/v1/public/cms/article/detail/query",
                      {"articleCode": kod})
        govde = json.dumps((detay.get("data") or {}).get("body", ""))
        ciftler = bul(govde)[:10]
    return ciftler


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
        ad_metni = re.sub(r"[-/_](?:USDT|USDC|USD|EUR|TRY)$", "", " ".join(ad), flags=re.I)
        coinler.append(f"{ad_metni} ({ticker})" if ad_metni and ad_metni.upper() != ticker else ticker)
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

def _ogeler(durum, borsalar, cevir=None):
    """Gönderilecek listeleme öğeleri (sözlük). İlk çalışmada (veya yeni eklenen borsada)
    mevcut her şeyi kaydeder, öğe üretmez. Aynı coin aynı borsada 7 gün içinde tekrar edilmez."""
    kayit = durum.setdefault("listeleme", {})
    gorulen = kayit.setdefault("duyuru", {})
    coin_son = kayit.setdefault("coin", {})
    simdi = time.time()
    ogeler = []
    bu_tur = set()

    def yeni_coinler(ad, tur, coinler):
        anahtarlar = [f"{ad}:{tur}:{coin_anahtar(c)}" for c in coinler]
        return [c for c, k in zip(coinler, anahtarlar)
                if k not in bu_tur and simdi - coin_son.get(k, 0) > COIN_TEKRAR_GUN * 86400]

    for ad in borsalar:
        if ad == "binance-futures":
            try:
                duyurular = binance_futures_duyurulari()
            except Exception as hata:  # noqa: BLE001
                log.warning("Listeleme kaynağı okunamadı (%s): %s", ad, str(hata)[:150])
                continue
            ilk = f"ilk:{ad}" not in gorulen
            for kimlik, baslik, _zaman, kod in duyurular:
                if kimlik in gorulen:
                    continue
                if ilk:
                    gorulen[kimlik] = simdi
                    continue
                try:
                    ciftler = vadeli_ciftler(baslik, kod)
                except Exception as hata:  # noqa: BLE001
                    log.warning("Futures duyuru metni okunamadı: %s", str(hata)[:150])
                    continue   # sonra tekrar denenir
                anahtarlar = [f"{ad}:vadeli:{c.split('/')[0]}" for c in ciftler]
                yeni = [c for c, k in zip(ciftler, anahtarlar)
                        if k not in bu_tur and simdi - coin_son.get(k, 0) > 30 * 86400]
                if not yeni:
                    gorulen[kimlik] = simdi   # çift bulunamadı ya da bu coin zaten duyuruldu
                    continue
                anahtarlar = [f"{ad}:vadeli:{c.split('/')[0]}" for c in yeni]
                bu_tur.update(anahtarlar)

                def isaretle(k=kimlik, ak=tuple(anahtarlar)):
                    gorulen[k] = time.time()
                    for a_ in ak:
                        coin_son[a_] = time.time()
                ogeler.append({"kimlik": kimlik, "borsa": "Binance Futures", "tur": "vadeli", "coinler": yeni,
                               "ceviri": None, "on_piyasa": bool(re.search(r"pre-market", baslik, re.I)),
                               "isaretle": isaretle})
            gorulen[f"ilk:{ad}"] = simdi

        elif ad in DUYURU_KAYNAKLARI:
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
                coinler = coinleri_bul(baslik)
                ceviri = None
                if coinler:
                    coinler = yeni_coinler(ad, tur, coinler)
                    if not coinler:
                        gorulen[kimlik] = simdi   # bu coin zaten duyuruldu (ör. USDT ve USDC çifti ayrı duyuru)
                        log.info("Listeleme tekrarı atlandı: %s", baslik[:100])
                        continue
                else:
                    ceviri = cevir(baslik) if cevir else None
                    if not ceviri:
                        continue   # çeviri olmadı, sonra tekrar denenir
                anahtarlar = [f"{ad}:{tur}:{coin_anahtar(c)}" for c in coinler]
                bu_tur.update(anahtarlar)

                def isaretle(k=kimlik, ak=tuple(anahtarlar)):
                    gorulen[k] = time.time()
                    for a_ in ak:
                        coin_son[a_] = time.time()
                ogeler.append({"kimlik": kimlik, "borsa": BORSA_ADI[ad], "tur": tur, "coinler": coinler,
                               "ceviri": ceviri, "isaretle": isaretle})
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
                def isaretle(a=ad, y=frozenset(yeni)):
                    kayit[a] = sorted(set(kayit.get(a, [])) | y)
                ogeler.append({"kimlik": f"{ad}:{','.join(sorted(yeni))}", "borsa": BORSA_ADI[ad], "tur": "yeni",
                               "coinler": sorted(yeni), "ceviri": None, "isaretle": isaretle})

    # eski kayıtları temizle (ilk: işaretleri kalır)
    for k in [k for k, v in gorulen.items() if not k.startswith("ilk:") and simdi - v > 30 * 86400]:
        del gorulen[k]
    for k in [k for k, v in coin_son.items() if simdi - v > 30 * 86400]:
        del coin_son[k]
    return ogeler


def coin_anahtar(coin):
    """'Monad (MON)' → 'MON'"""
    m = TICKER_RE.search(coin)
    return (m.group(1) if m else coin).upper()


def _vadeli_satir(oge):
    return ", ".join(oge["coinler"]) + (" (ön piyasa işlemi)" if oge.get("on_piyasa") else "")


def _tekli_mesaj(oge, imza):
    if oge["tur"] == "yeni":
        return yeni_coin_mesaji(oge["borsa"], oge["coinler"], imza)
    if oge["tur"] == "vadeli":
        satirlar = ["📈 <b>BINANCE FUTURES LİSTELEME</b>",
                    f"Binance Futures'ta yeni vadeli işlem: <b>{html.escape(_vadeli_satir(oge), quote=False)}</b>"]
        if imza:
            satirlar += ["", html.escape(imza, quote=False)]
        return "\n".join(satirlar)
    if oge["coinler"]:
        esc = lambda m: html.escape(m, quote=False)  # noqa: E731
        coinler = oge["coinler"]
        liste = ", ".join(coinler[:6]) + (f" ve {len(coinler) - 6} coin daha" if len(coinler) > 6 else "")
        if oge["tur"] == "delist":
            satirlar = [f"🚫 <b>{oge['borsa'].upper()} DELİST</b>",
                        f"{esc(oge['borsa'])} şu coinleri listeden çıkarıyor: <b>{esc(liste)}</b>"]
        else:
            satirlar = [f"🆕 <b>{oge['borsa'].upper()} LİSTELEME</b>",
                        f"{esc(oge['borsa'])} yeni coin listeliyor: <b>{esc(liste)}</b>"]
    else:
        satirlar = [("🚫" if oge["tur"] == "delist" else "🆕") + f" <b>{oge['borsa'].upper()} DUYURUSU</b>",
                    html.escape(oge["ceviri"], quote=False)]
    if imza:
        satirlar += ["", html.escape(imza, quote=False)]
    return "\n".join(satirlar)


def birlesik_mesaj(ogeler, imza=""):
    """Birden fazla listeleme tek mesajda: borsa başına bir satır."""
    if len(ogeler) == 1:
        return _tekli_mesaj(ogeler[0], imza)
    esc = lambda m: html.escape(m, quote=False)  # noqa: E731
    gruplar = {}
    for o in ogeler:
        gruplar.setdefault((o["tur"], o["borsa"]), []).append(o)
    bolumler = []
    vadeli = [o for o in ogeler if o["tur"] == "vadeli"]
    if vadeli:
        bolumler.append("\n".join(["📈 <b>BINANCE FUTURES LİSTELEME</b>"] +
                                  [f"• <b>{esc(_vadeli_satir(o))}</b>" for o in vadeli]))
    for tur, baslik in (("liste", "🆕 <b>YENİ LİSTELEMELER</b>"), ("yeni", "🆕 <b>YENİ COINLER</b>"),
                        ("delist", "🚫 <b>DELİST</b>")):
        satirlar = []
        for (t, borsa), grup in gruplar.items():
            if t != tur:
                continue
            coinler = list(dict.fromkeys(c for o in grup for c in o["coinler"]))
            if coinler:
                liste = ", ".join(coinler[:8]) + (f" ve {len(coinler) - 8} coin daha" if len(coinler) > 8 else "")
                ek = " (işlemler başladı)" if tur == "yeni" else ""
                satirlar.append(f"• {esc(borsa)}: <b>{esc(liste)}</b>{ek}")
            for o in grup:
                if o["ceviri"]:
                    satirlar.append(f"• {esc(borsa)}: {esc(o['ceviri'])}")
        if satirlar:
            bolumler.append("\n".join([baslik] + satirlar))
    metin = "\n\n".join(bolumler)
    if imza:
        metin += "\n\n" + esc(imza)
    return metin


def yeni_listelemeler(durum, borsalar, cevir=None, imza="", maks=5):
    """Gönderilecek (anahtar, metin, işaretleme_fonksiyonu) listesi — her öğe ayrı mesaj."""
    return [(o["kimlik"], _tekli_mesaj(o, imza), o["isaretle"]) for o in _ogeler(durum, borsalar, cevir)][:maks]


def toplu_listeleme(durum, borsalar, cevir=None, imza="", maks=12):
    """Bu turdaki tüm listelemeler TEK mesaj olarak: [] ya da [(anahtar, metin, işaretleme)]."""
    ogeler = _ogeler(durum, borsalar, cevir)[:maks]
    if not ogeler:
        return []

    def hepsini_isaretle():
        for o in ogeler:
            o["isaretle"]()
    return [("+".join(o["kimlik"] for o in ogeler)[:200], birlesik_mesaj(ogeler, imza), hepsini_isaretle)]
