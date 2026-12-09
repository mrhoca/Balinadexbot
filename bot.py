#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BalinaDex Kripto Haber Botu
===========================
Büyük kripto haber sitelerini tarar, sadece ÖNEMLİ haberleri seçer,
Türkçe olarak Telegram'a gönderir. Ayrıca:
  - BTC, ETH, SOL gibi coinlerde 1 saatte sert hareket olursa uyarı atar,
  - önemli ABD verilerinden (TÜFE, NFP, FED...) önce haber verir,
  - ABD borsalarının açılışını ve kapanışını özel bir tabloyla yollar,
  - her sabah (TR saatiyle 10:00) günaydın mesajı, her akşam 20:00'de takip mesajı atar,
  - her pazartesi haftanın önemli gelişmelerini paylaşır,
  - her gün 10:30'da BTC, ETH, SOL; ayrıca 13:00 BTC, 16:00 ETH, 19:00 ve 22:00'de günün en
    hareketli altcoinleri için destek/direnç grafiği (kısa yorumla) yollar,
  - borsaların yeni coin listeleme ve delist duyurularını anında paylaşır,
  - Borsa İstanbul açılış/kapanışında BIST, altın ve döviz tablosu yollar,
  - YouTube kanalına yeni video yüklenince duyurur.

Mesajlarda başka kanalların @ isimleri, t.me linkleri ve site linkleri
otomatik olarak silinir. Sadece senin imzan (IMZA) kalır.

Kullanım:
    python bot.py            -> bir kez çalışır (GitHub Actions bunu kullanır)
    python bot.py --test     -> en önemli güncel haberi deneme olarak sana yollar
    python bot.py --kuru     -> hiçbir şey göndermez, mesajları ekrana yazar
    python bot.py --dongu    -> bilgisayarda sürekli çalışır (varsayılan 10 dk'da bir)
"""

import argparse
import hashlib
import html
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import feedparser
import requests


# ─────────────────────────────── AYARLAR ───────────────────────────────
# Hepsi ortam değişkeniyle (GitHub Secrets / workflow env) değiştirilebilir.

def ortam(ad, varsayilan=""):
    deger = os.environ.get(ad, "").strip()
    return deger if deger else varsayilan


TELEGRAM_BOT_TOKEN = ortam("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = ortam("TELEGRAM_CHAT_ID")          # senin kişisel Telegram ID'n
TELEGRAM_KANAL = ortam("TELEGRAM_KANAL")              # örn. @balinadex (boşsa kanala atılmaz)
ANTHROPIC_API_KEY = ortam("ANTHROPIC_API_KEY")        # isteğe bağlı: daha akıcı Türkçe
ANTHROPIC_MODEL = ortam("ANTHROPIC_MODEL", "claude-haiku-5-5")
MYMEMORY_EPOSTA = ortam("MYMEMORY_EPOSTA")                  # isteğe bağlı: yedek çevirinin günlük kotasını artırır

IMZA = ortam("IMZA", "🐋 BalinaDex | @balinadex")
# Mesajda kalmasına izin verilen @ isimleri (gerisi silinir)
IZINLI_KULLANICI_ADLARI = {
    x.strip().lstrip("@").lower()
    for x in ortam("IZINLI_KULLANICI_ADLARI", "balinadex,BalinadexDestek").split(",")
    if x.strip()
}
KAYNAK_LINKI_GOSTER = ortam("KAYNAK_LINKI_GOSTER", "0") == "1"   # varsayılan: kapalı

ONEM_ESIGI_AI = int(ortam("ONEM_ESIGI_AI", "8"))           # yapay zekâ puanı (1-10)
ONEM_ESIGI_KELIME = int(ortam("ONEM_ESIGI_KELIME", "8"))   # anahtar kelime puanı
MAKS_HABER_CALISMA = int(ortam("MAKS_HABER_CALISMA", "2")) # bir çalışmada en fazla haber
GUNLUK_MAKS_HABER = int(ortam("GUNLUK_MAKS_HABER", "8"))   # bir günde en fazla haber
HABER_ARALIK_DK = int(ortam("HABER_ARALIK_DK", "45"))      # iki haber arası en az dakika
SON_DAKIKA_PUAN = int(ortam("SON_DAKIKA_PUAN", "12"))      # bu puan ve üstü aralık beklemez
MAKS_HABER_YASI_SAAT = float(ortam("MAKS_HABER_YASI_SAAT", "6"))

FIYAT_UYARISI = ortam("FIYAT_UYARISI", "1") == "1"
# coingecko_id:SEMBOL:eşik_yüzde  (eşik yazılmazsa FIYAT_ESIGI_YUZDE kullanılır)
FIYAT_COINLER = ortam("FIYAT_COINLER", "bitcoin:BTC:3,ethereum:ETH:4")   # fiyat uyarısı verilecek coinler
TAKIP_COINLER = ortam("TAKIP_COINLER",                                     # haftalık tablo vb. için
                      "bitcoin:BTC,ethereum:ETH,solana:SOL,ripple:XRP,binancecoin:BNB,dogecoin:DOGE")
FIYAT_ESIGI_YUZDE = float(ortam("FIYAT_ESIGI_YUZDE", "3"))
FIYAT_BEKLEME_SAAT = float(ortam("FIYAT_BEKLEME_SAAT", "3"))  # aynı coin için tekrar uyarı arası
COINGECKO_API_KEY = ortam("COINGECKO_API_KEY")

SABAH_MESAJI = ortam("SABAH_MESAJI", "Günaydın bol kazançlar Balinadex ailesi ❤️🔥")
SABAH_SAATI = ortam("SABAH_SAATI", "10:00")                 # Türkiye saati
SABAH_TAKVIM = ortam("SABAH_TAKVIM", "1") == "1"            # sabah mesajına günün ABD verilerini ekle
AKSAM_MESAJI = ortam("AKSAM_MESAJI", "Bizi takip ederek destek olursanız seviniriz❤️\n\n"
                     "https://m.youtube.com/@BalinaDex\n\nhttps://www.instagram.com/balinadex\n\n"
                     "https://tiktok.com/@balinadex")
AKSAM_SAATI = ortam("AKSAM_SAATI", "20:00")                 # Türkiye saati (boş/0 = kapalı)
ABD_VERI_UYARISI = ortam("ABD_VERI_UYARISI", "1") == "1"    # önemli ABD verisinden ~1 saat önce uyar
ABD_BORSA = ortam("ABD_BORSA", "1") == "1"                  # ABD borsası açılış / kapanış mesajı
ABD_ENDEKSLER = ortam("ABD_ENDEKSLER", "^GSPC:S&P 500,^IXIC:Nasdaq,^DJI:Dow Jones")
ABD_ACILIS_TAM = ortam("ABD_ACILIS_TAM", "1") == "1"        # açılış mesajını ayrı zamanlamayla tam saatinde at
HAFTALIK_OZET = ortam("HAFTALIK_OZET", "1") == "1"          # her pazartesi haftalık gelişmeler
HAFTALIK_SAAT = ortam("HAFTALIK_SAAT", "11:00")             # pazartesi, Türkiye saati
ANALIZ = ortam("ANALIZ", "1") == "1"                        # günlük teknik analiz grafikleri
ANALIZ_COINLER = ortam("ANALIZ_COINLER", "BTC,ETH,SOL")
ANALIZ_SAATI = ortam("ANALIZ_SAATI", "10:30")               # her gün, Türkiye saati
ANALIZ_AKSAM = ortam("ANALIZ_AKSAM", "1") == "1"            # gün içi analizler: BTC, ETH + hareketli altcoinler
# saat=coin (Türkiye saati); ALT = o an en hareketli altcoin. Her saatte tek analiz gider.
ANALIZ_AKSAM_PLAN = ortam("ANALIZ_AKSAM_PLAN", "13:00=BTC,16:00=ETH,19:00=ALT,22:00=ALT")
ANALIZ_AKSAM_ALT_ADET = int(ortam("ANALIZ_AKSAM_ALT_ADET", "2"))
LISTELEME = ortam("LISTELEME", "1") == "1"                  # borsa listeleme / delist duyuruları
LISTELEME_BORSALAR = ortam("LISTELEME_BORSALAR", "binance-futures")   # sadece Binance Futures yeni kontratları
TR_PIYASA = ortam("TR_PIYASA", "1") == "1"                  # Borsa İstanbul + altın + döviz mesajları
TR_ACILIS_SAATI = ortam("TR_ACILIS_SAATI", "10:15")         # BIST açılış mesajı (Türkiye saati)
TR_KAPANIS_SAATI = ortam("TR_KAPANIS_SAATI", "18:20")       # BIST kapanış mesajı (Türkiye saati)
YOUTUBE_KANAL = ortam("YOUTUBE_KANAL", "@BalinaDex")        # yeni video duyurusu ("0" = kapalı)
if YOUTUBE_KANAL.lower() in ("0", "-", "kapali", "kapalı"):
    YOUTUBE_KANAL = ""
HASHTAG = ortam("HASHTAG", "0") == "1"                     # Telegram mesajlarına hashtag ekle (varsayılan: hayır)

TR_SAAT = timezone(timedelta(hours=3))      # Türkiye (yaz/kış değişmez)
NY_SAAT = ZoneInfo("America/New_York")      # ABD borsası saati
TAKVIM_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
TARAYICI_TAM = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

KAYNAKLAR = [
    "https://www.coindesk.com/arc/outboundfeeds/rss/?outputType=xml",
    "https://cointelegraph.com/rss",
    "https://www.theblock.co/rss.xml",
    "https://decrypt.co/feed",
]

DURUM_DOSYASI = Path(ortam("DURUM_DOSYASI", str(Path(__file__).with_name("durum.json"))))
TARAYICI = "Mozilla/5.0 (compatible; BalinaDexHaberBot/1.0)"

log = logging.getLogger("haber-bot")


# ─────────────────────────────── VERİ ───────────────────────────────

@dataclass
class Haber:
    kimlik: str
    baslik: str
    ozet: str
    link: str
    zaman: float | None
    puan: int = 0


@dataclass
class Gonderi:
    haber: Haber
    baslik: str
    ozet: str
    etiketler: list = field(default_factory=list)
    son_dakika: bool = False


# ─────────────────────────────── TEMİZLİK ───────────────────────────────

LINK_RE = re.compile(
    r"(https?://\S+|www\.\S+|(?:t|telegram)\.me/\S+"
    r"|\b[\w-]+\.(?:com|io|co|org|net|xyz|news|tv)\b(?:/\S*)?)", re.I)
# @isim (+ Türkçe ek: @kanal'a, @kanal’dan)
KULLANICI_ADI_RE = re.compile(
    r"(?<![\w.@＠])[@＠]([A-Za-z0-9_]{1,64})(?![A-Za-z0-9_])(?:['’][a-zçğıöşüA-ZÇĞİÖŞÜ]+)?")
POST_SONU_RE = re.compile(r"The post .{0,300}? appeared first on .{0,80}?\.?\s*$", re.I | re.S)


def html_temizle(metin):
    """RSS içindeki HTML etiketlerini ve kalıntıları temizler."""
    if not metin:
        return ""
    metin = re.sub(r"<[^>]+>", " ", metin)
    metin = html.unescape(metin)
    metin = POST_SONU_RE.sub("", metin)
    return re.sub(r"\s+", " ", metin).strip()


def _yabanci_var(cumle):
    if LINK_RE.search(cumle):
        return True
    return any(m.group(1).lower() not in IZINLI_KULLANICI_ADLARI for m in KULLANICI_ADI_RE.finditer(cumle))


def yabanci_isimleri_temizle(metin):
    """Başka kanalların @ isimlerini, t.me ve diğer linkleri siler. Sadece izinli @ isimler kalır."""
    if not metin:
        return ""
    # Önce "@X'i takip edin" gibi reklam cümlelerini tamamen at (başka cümle kalıyorsa)
    cumleler = re.split(r"(?<=[.!?…])\s+", metin.strip())
    temiz = [c for c in cumleler if not _yabanci_var(c)]
    if temiz and len(temiz) < len(cumleler):
        metin = " ".join(temiz)
    # Kalan isim ve linkleri tek tek sil
    metin = LINK_RE.sub("", metin)
    metin = KULLANICI_ADI_RE.sub(
        lambda m: m.group(0) if m.group(1).lower() in IZINLI_KULLANICI_ADLARI else "", metin
    )
    metin = re.sub(r"\(\s*(via|kaynak|source)?\s*:?\s*\)", "", metin, flags=re.I)
    metin = re.sub(r"\b(via|kaynak|source)\s*:?\s*$", "", metin.strip(), flags=re.I)
    metin = re.sub(r"[ \t]{2,}", " ", metin)
    metin = re.sub(r"\s+([.,;:!?])", r"\1", metin)
    return metin.strip(" -–—|·").strip()


def ilk_cumleler(metin, adet=2, sinir=350):
    cumleler = re.split(r"(?<=[.!?])\s+", metin)
    sonuc = " ".join(cumleler[:adet]).strip()
    if len(sonuc) > sinir:
        sonuc = sonuc[:sinir].rsplit(" ", 1)[0] + "…"
    return sonuc


# ─────────────────────────────── ÖNEM PUANI ───────────────────────────────

def _desen(kelimeler):
    return [re.compile(r"(?<![a-z0-9])(?:" + k + r")(?![a-z0-9])") for k in kelimeler]


GUCLU = _desen([  # +3
    r"hack(?:s|ed|er|ers)?", r"exploit(?:s|ed)?", r"stolen", r"drain(?:s|ed)?", r"breach(?:es|ed)?",
    r"bankrupt(?:cy)?", r"insolven(?:t|cy)", r"collaps(?:e|es|ed)", r"approv(?:e|es|ed|al)",
    r"reject(?:s|ed)?", r"ban(?:s|ned)?", r"arrest(?:s|ed)?", r"charg(?:ed|es)", r"lawsuits?",
    r"sue(?:s|d)?", r"sec", r"cftc", r"fed", r"fomc", r"federal reserve",
    r"(?:cut|cuts|hike|hikes|raise|raises|holds?) (?:interest )?rates?", r"rate (?:cut|hike)s?",
    r"interest rates?", r"all[- ]time highs?", r"record highs?", r"ath", r"crash(?:es|ed)?",
    r"plung(?:e|es|ed)", r"plummet(?:s|ed)?", r"tumbl(?:e|es|ed)", r"soar(?:s|ed)?",
    r"surg(?:e|es|ed)", r"skyrocket(?:s|ed)?", r"liquidat(?:ion|ions|ed)", r"delist(?:s|ed|ing)?",
    r"halt(?:s|ed)?", r"suspend(?:s|ed)?", r"withdrawals?", r"emergency", r"tariffs?",
    r"executive order", r"strategic (?:bitcoin |crypto )?reserve", r"depeg(?:ged|s)?",
    r"freez(?:e|es)", r"froze(?:n)?", r"blackrock", r"powell", r"trump",
    # savaş, saldırı, kapanma
    r"war", r"invasion", r"invades?", r"missiles?", r"airstrikes?", r"military", r"attacks?", r"attacked",
    r"explosions?", r"terror(?:ism|ist)?", r"nuclear", r"sanctions?", r"shut(?:s|ting)? down", r"shutdown",
    r"closure", r"clos(?:es|ing) (?:its )?(?:doors|operations)",
    # ABD makro verileri
    r"cpi", r"inflation", r"ppi", r"pce", r"non-?farm", r"payrolls?", r"jobs report",
    r"unemployment", r"jobless claims", r"gdp", r"recession", r"rate decision",
])
ORTA = _desen([  # +2
    r"bitcoin", r"btc", r"ethereum", r"ether", r"eth", r"etfs?", r"binance", r"coinbase",
    r"tether", r"usdt", r"usdc", r"stablecoins?", r"regulat(?:ion|ions|or|ors|ory)", r"solana",
    r"xrp", r"ripple", r"inflows?", r"outflows?", r"whales?", r"billion",
    r"\$\d+(?:\.\d+)?\s?(?:b|bn)", r"\$\d{1,3}(?:,\d{3})+", r"\$\d+(?:\.\d+)?\s?k",
])
ZAYIF = _desen([  # +1
    r"million", r"price", r"rall(?:y|ies)", r"drop(?:s|ped)?", r"fall(?:s)?", r"fell", r"rise(?:s)?",
    r"jump(?:s|ed)?", r"sink(?:s)?", r"slid(?:e|es)?", r"dump(?:s|ed)?", r"pump(?:s|ed)?",
    r"climb(?:s|ed)?", r"cool(?:s|ed|ing)?",
])
CEZA_BUYUK = _desen([  # -4
    r"opinion", r"sponsored", r"price predictions?", r"predictions?", r"how to", r"guide",
    r"podcast", r"newsletter", r"what is", r"explained", r"review", r"interview", r"weekly",
    r"recap", r"this week", r"learn", r"top \d+", r"best", r"quiz", r"press release",
])
CEZA_BUYUK += _desen([r"briefing", r"daybook", r"what'?s next", r"here'?s why", r"sports?", r"betting",
                      r"prediction markets?", r"podcasts?", r"week ahead", r"morning"])
CEZA_KUCUK = _desen([r"could", r"might", r"analysts?", r"expects?", r"forecasts?", r"predicts?",
                     r"shares?", r"stocks?", r"says", r"report(?:s|edly)?"])  # -2


def kelime_puani(metin, cezali=True):
    m = (metin or "").lower()
    puan = sum(3 for d in GUCLU if d.search(m))
    puan += sum(2 for d in ORTA if d.search(m))
    puan += sum(1 for d in ZAYIF if d.search(m))
    if cezali:
        puan -= sum(4 for d in CEZA_BUYUK if d.search(m))
        puan -= sum(2 for d in CEZA_KUCUK if d.search(m))
        if "?" in m:
            puan -= 2
    return puan


def onem_puani(haber):
    return kelime_puani(haber.baslik) + min(3, kelime_puani(haber.ozet, cezali=False) // 2)


ETIKETLER = [
    (r"bitcoin|btc", "#Bitcoin"), (r"ethereum|ether|eth", "#Ethereum"), (r"solana", "#Solana"),
    (r"xrp|ripple", "#XRP"), (r"etfs?", "#ETF"), (r"sec", "#SEC"), (r"fed|fomc|powell", "#FED"),
    (r"binance", "#Binance"), (r"coinbase", "#Coinbase"),
    (r"tether|usdt|usdc|stablecoins?", "#Stablecoin"), (r"hack(?:ed|er|ers)?|exploit(?:ed)?", "#Hack"),
]


def otomatik_etiketler(haber):
    m = (haber.baslik + " " + haber.ozet).lower()
    sonuc = []
    for desen, etiket in ETIKETLER:
        if re.search(r"(?<![a-z0-9])(?:" + desen + r")(?![a-z0-9])", m) and etiket not in sonuc:
            sonuc.append(etiket)
    return sonuc[:3] or ["#Kripto"]


# ─────────────────────────────── BENZER HABER ───────────────────────────────

DOLGU = set("the a an to of in on for as and at by with after from is are its it this that over amid "
            "into than new says said will be has have was were".split())
ES_ANLAMLI = {"btc": "bitcoin", "eth": "ethereum", "ether": "ethereum", "sol": "solana"}


def kelimeler(baslik):
    ham = re.findall(r"[a-z0-9$]+", baslik.lower())
    return sorted({ES_ANLAMLI.get(k, k) for k in ham if k not in DOLGU and len(k) > 1})


# Günlük sınırı ve bekleme süresini beklemeden giden kritik konular
KRITIK_RE = re.compile(
    r"\b(hack(?:s|ed|er|ers)?|exploit(?:ed)?|stolen|drain(?:s|ed)?|breach(?:ed)?|bankrupt(?:cy)?|insolven(?:t|cy)|"
    r"collaps(?:e|es|ed)|shut(?:s|ting)? down|shutdown|closure|(?:halts?|suspends?|freez(?:e|es)|pauses?) withdrawals|"
    r"depeg(?:ged|s)?|war|invasion|invades?|missiles?|airstrikes?|military|attacks?|attacked|explosions?|"
    r"terror(?:ism|ist)?|nuclear|sanctions?|emergency|cpi|inflation|non-?farm|payrolls|jobs report|"
    r"unemployment rate|rate (?:cut|hike|decision)|(?:cuts|hikes|holds) (?:interest )?rates|fomc)\b", re.I)


KRITIK_ESIK = int(ortam("KRITIK_ESIK", "6"))   # kritik konularda daha düşük puan yeterli (ör. ABD verisi)


def kritik_mi(haber):
    return haber.puan >= SON_DAKIKA_PUAN or (haber.puan >= KRITIK_ESIK and bool(KRITIK_RE.search(haber.baslik)))


FIYAT_HAREKETI_RE = re.compile(
    r"\b(bitcoin|btc|ether|eth|crypto market|kripto)\b.*\b(falls?|fell|drops?|slides?|slumps?|tumbles?|plunges?|"
    r"sinks?|rises?|jumps?|surges?|rall(?:y|ies)|climbs?|soars?|below|above|lowest|highest|crash(?:es)?|"
    r"rebounds?|recovers?)\b|\b(falls?|drops?|slides?|tumbles?|plunges?|sinks?|rises?|jumps?|surges?|"
    r"below|above)\b.*\b(bitcoin|btc|ether|eth)\b", re.I)
VARLIK_DOLGU = {"bitcoin", "btc", "ether", "eth", "ethereum", "crypto", "cryptocurrency", "bitcoin's", "us", "u.s.",
                "the", "a", "an", "as", "in", "on", "after", "amid", "with", "for", "new", "why", "how", "what", "this",
                "these", "here's", "etf", "etfs", "first", "record", "price", "market", "markets", "will", "says",
                "here", "breaking", "morning", "briefing", "exclusive", "analysis", "opinion", "update", "live",
                "report", "watch", "is", "are", "it", "its", "to", "of", "and", "or", "by", "from", "at", "january",
                "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
                "december", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
# Tek başına çok genel olan isimler (farklı konularda sık geçer); tekrar kontrolünde sayılmaz
GENEL_VARLIK = {"sec", "cftc", "fed", "fomc", "trump", "white house", "congress", "senate", "treasury", "nasdaq",
                "wall street", "asia", "europe", "china", "japan", "korea"}


def fiyat_haberi_mi(baslik):
    return bool(FIYAT_HAREKETI_RE.search(baslik or ""))


def varliklar(baslik):
    """Başlıktaki özel isimler (Trump Media, BlackRock, Strategy...)."""
    kelimeler_ = re.findall(r"(?<![\w$])[A-Za-z][\w'.&-]*", baslik or "")
    sonuc, grup = set(), []
    for k in kelimeler_ + ["."]:
        if k[:1].isupper() and k.lower() not in VARLIK_DOLGU and len(k) > 1:
            grup.append(k.lower())
        else:
            if grup:
                sonuc.add(" ".join(grup))
            grup = []
    return sorted(v for v in sonuc if v not in GENEL_VARLIK)


def benzer_mi(a, b, esik=0.5):
    a, b = set(a), set(b)
    if not a or not b:
        return False
    ortak = len(a & b)
    # ya genel benzerlik yüksek, ya da kısa başlığın büyük kısmı diğerinde geçiyor
    return ortak / len(a | b) >= esik or (ortak >= 4 and ortak / min(len(a), len(b)) >= 0.6)


# ─────────────────────────────── DURUM DOSYASI ───────────────────────────────

def durum_yukle():
    if DURUM_DOSYASI.exists():
        try:
            veri = json.loads(DURUM_DOSYASI.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            log.warning("durum.json okunamadı, sıfırdan başlanıyor.")
            veri = {}
    else:
        veri = {}
    veri.setdefault("baslatildi", False)
    veri.setdefault("gorulen", {})
    veri.setdefault("gonderilenler", [])
    veri.setdefault("fiyat_uyarilari", {})
    veri.setdefault("veri_uyarilari", {})
    return veri


def durum_kaydet(durum):
    simdi = time.time()
    durum["gorulen"] = {k: v for k, v in durum["gorulen"].items() if simdi - v < 7 * 86400}
    durum["gonderilenler"] = [g for g in durum["gonderilenler"] if simdi - g["zaman"] < 8 * 86400][-250:]
    durum["fiyat_uyarilari"] = {k: v for k, v in durum["fiyat_uyarilari"].items() if simdi - v < 86400}
    durum["veri_uyarilari"] = {k: v for k, v in durum["veri_uyarilari"].items() if simdi - v < 3 * 86400}
    DURUM_DOSYASI.write_text(json.dumps(durum, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


# ─────────────────────────────── HABER ÇEKME ───────────────────────────────

def haberleri_cek():
    haberler, gorulen_kimlik = [], set()
    for url in KAYNAKLAR:
        try:
            yanit = requests.get(url, headers={"User-Agent": TARAYICI}, timeout=20)
            yanit.raise_for_status()
            akis = feedparser.parse(yanit.content)
        except Exception as hata:  # noqa: BLE001
            log.warning("Kaynak okunamadı: %s (%s)", url, hata)
            continue
        for g in akis.entries[:40]:
            baslik = html_temizle(g.get("title", ""))
            if not baslik:
                continue
            link = g.get("link", "") or ""
            ozet = html_temizle(g.get("summary", "") or g.get("description", ""))
            zt = g.get("published_parsed") or g.get("updated_parsed")
            zaman = datetime(*zt[:6], tzinfo=timezone.utc).timestamp() if zt else None
            kimlik = hashlib.sha1((link or baslik).encode("utf-8")).hexdigest()[:16]
            if kimlik in gorulen_kimlik:
                continue
            gorulen_kimlik.add(kimlik)
            haberler.append(Haber(kimlik, baslik, ozet, link, zaman))
    log.info("%d haber okundu.", len(haberler))
    return haberler


# ─────────────────────────────── ÇEVİRİ / YAPAY ZEKÂ ───────────────────────────────

CEVIRI_DURUMU = {"google_kapali": False}


def _google_cevir(metin):
    from deep_translator import GoogleTranslator
    return GoogleTranslator(source="auto", target="tr").translate(metin[:4500])


def _mymemory_cevir(metin):
    params = {"q": metin[:480], "langpair": "en|tr"}
    if MYMEMORY_EPOSTA:
        params["de"] = MYMEMORY_EPOSTA
    yanit = requests.get("https://api.mymemory.translated.net/get", params=params,
                         headers={"User-Agent": TARAYICI}, timeout=20)
    yanit.raise_for_status()
    js = yanit.json()
    ceviri = html.unescape(str((js.get("responseData") or {}).get("translatedText") or ""))
    if tam_sayi(js.get("responseStatus")) != 200 or not ceviri or "MYMEMORY WARNING" in ceviri.upper():
        raise ValueError(js.get("responseDetails") or ceviri or "boş yanıt")
    return ceviri


def ucretsiz_cevir(metin):
    """Önce Google, olmazsa MyMemory ile çevirir. İkisi de olmazsa None (İngilizce haber gönderilmez)."""
    if not metin:
        return ""
    if not CEVIRI_DURUMU["google_kapali"]:
        try:
            sonuc = _google_cevir(metin)
            if sonuc:
                return sonuc
        except Exception as hata:  # noqa: BLE001
            log.warning("Google çeviri olmadı, yedek çeviriye geçiliyor: %s", str(hata)[:120])
            if "too many requests" in str(hata).lower():
                CEVIRI_DURUMU["google_kapali"] = True   # bu çalışmada tekrar deneme
    try:
        return _mymemory_cevir(metin)
    except Exception as hata:  # noqa: BLE001
        log.warning("Yedek çeviri de olmadı: %s", str(hata)[:160])
        return None


def kelime_ile_sec(adaylar):
    """API anahtarı yoksa: anahtar kelime puanıyla seç, ücretsiz çeviriyle Türkçeleştir."""
    secilen = [h for h in adaylar if h.puan >= ONEM_ESIGI_KELIME or kritik_mi(h)]
    onemliler = sorted(secilen, key=lambda h: (not kritik_mi(h), -h.puan))
    onemliler = onemliler[:MAKS_HABER_CALISMA + 3]
    gonderiler = []
    for h in onemliler:
        baslik = ucretsiz_cevir(h.baslik)
        if not baslik:
            continue
        ozet_en = ilk_cumleler(yabanci_isimleri_temizle(h.ozet), 1, 170)
        ozet = ucretsiz_cevir(ozet_en) if ozet_en else ""
        if ozet is None:
            ozet = ""
        gonderiler.append(Gonderi(h, baslik, ozet, otomatik_etiketler(h), h.puan >= 10))
    return gonderiler, {h.kimlik for h in adaylar if h not in secilen}


AI_SISTEM = ("Sen BalinaDex adlı Türkçe kripto para Telegram kanalının haber editörüsün. "
             "Sadece geçerli JSON döndürürsün, başka hiçbir şey yazmazsın.")

AI_ISTEM = """Aşağıda İngilizce kripto haberleri var. Görevin:

1) Her haberi Türk kripto yatırımcıları için önemine göre 1-10 arası puanla.
   9-10: piyasayı hemen etkileyen son dakika (büyük borsa hack'i veya iflası, ETF onayı/reddi,
         FED faiz kararı, büyük regülasyon veya yasak, BTC/ETH'de sert hareket, stablecoin depeg,
         beklentiden sapan ABD verisi: TÜFE/enflasyon, tarım dışı istihdam, GSYH, PCE).
   7-8: önemli gelişme (büyük kurumsal alım, önemli dava, büyük ETF giriş/çıkışı, büyük ağ güncellemesi).
   1-6: sıradan haber, analiz, yorum, fiyat tahmini, rehber, röportaj, reklam veya sponsorlu içerik.

2) Puanı {esik} ve üzeri olan haberler için Türkçe gönderi yaz:
   - "baslik": en fazla 90 karakter, net ve doğal Türkçe, abartısız.
   - "ozet": TEK kısa cümle, en fazla 160 karakter: ne oldu ve neden önemli. Gereksiz detay yok.
   - "etiketler": 1-3 hashtag (örn. "#Bitcoin", "#ETF").
   - "son_dakika": gerçekten acil bir gelişmeyse true, değilse false.

3) KESİN KURALLAR:
   - Hiçbir haber sitesinin, Telegram/X/YouTube kanalının adını, @kullanıcı adını veya linkini YAZMA.
     "... sitesine göre", "kaynak:" gibi ifadeler kullanma.
   - Yatırım tavsiyesi verme, "al" veya "sat" deme.
   - Rakamları ve isimleri doğru aktar, metinde olmayan bilgi ekleme.
   - Aynı olayı anlatan birden fazla haber varsa sadece en iyisini seç.
   - "Son gönderilenler" listesindeki bir olayla aynı olan haberi seçme.

Sadece şu biçimde JSON döndür (önemli haber yoksa boş liste):
{{"haberler":[{{"id":"...","skor":8,"son_dakika":false,"baslik":"...","ozet":"...","etiketler":["#Bitcoin"]}}]}}

Son gönderilenler:
{son}

Haberler:
{haberler}"""


def json_cikar(metin):
    bas, son = metin.find("{"), metin.rfind("}")
    if bas == -1 or son == -1:
        raise ValueError("Yanıtta JSON yok")
    return json.loads(metin[bas:son + 1])


def tam_sayi(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return 0


def ai_ile_sec(adaylar, durum, esik=None, on_eleme=True):
    """API anahtarı varsa: yapay zekâ önem puanlar ve Türkçe gönderiyi yazar."""
    esik = ONEM_ESIGI_AI if esik is None else esik
    secilecek = [h for h in adaylar if h.puan >= 1] if on_eleme else list(adaylar)
    secilecek = sorted(secilecek, key=lambda h: -(h.zaman or 0))[:30]
    if not secilecek:
        return [], {h.kimlik for h in adaylar}
    yakin = [g for g in durum["gonderilenler"] if time.time() - g.get("zaman", 0) < 48 * 3600]
    son = "\n".join("- " + g.get("baslik", "") for g in yakin[-15:]) or "- (yok)"
    liste = json.dumps([{"id": h.kimlik, "baslik": yabanci_isimleri_temizle(h.baslik),
                         "ozet": ilk_cumleler(yabanci_isimleri_temizle(h.ozet), 3, 500)}
                        for h in secilecek], ensure_ascii=False)
    yanit = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": ANTHROPIC_MODEL, "max_tokens": 3000, "system": AI_SISTEM,
              "messages": [{"role": "user", "content": AI_ISTEM.format(
                  esik=esik, son=son, haberler=liste)}]},
        timeout=90,
    )
    if yanit.status_code == 404:
        log.error("Model bulunamadı: ANTHROPIC_MODEL ayarını kontrol et (%s).", ANTHROPIC_MODEL)
    yanit.raise_for_status()
    metin = "".join(b.get("text", "") for b in yanit.json().get("content", []) if b.get("type") == "text")
    veri = json_cikar(metin)

    kimlikten = {h.kimlik: h for h in secilecek}
    gonderiler = []
    for k in veri.get("haberler", []):
        h = kimlikten.get(str(k.get("id")))
        skor = tam_sayi(k.get("skor"))
        if not h or skor < esik or not k.get("baslik"):
            continue
        h.puan = skor
        gonderiler.append(Gonderi(h, str(k["baslik"]), str(k.get("ozet", "")),
                                  [str(e) for e in k.get("etiketler", [])][:3],
                                  bool(k.get("son_dakika")) or h.puan >= 9))
    gonderiler.sort(key=lambda g: -g.haber.puan)
    secilen = {g.haber.kimlik for g in gonderiler}
    # Yapay zekânın önemsiz bulduğu (ve ön elemeden geçemeyen) haberler görüldü sayılır
    return gonderiler, {h.kimlik for h in adaylar if h.kimlik not in secilen}


# ─────────────────────────────── MESAJ ───────────────────────────────

def yazi(metin):
    """Telegram HTML için güvenli metin."""
    return html.escape(metin, quote=False)


def etiket_satiri(metin):
    """HASHTAG açıksa mesajın sonuna eklenecek hashtag satırı."""
    return ["", metin] if HASHTAG and metin else []


def etiket_temizle(etiket):
    e = re.sub(r"[^\wçğıöşüÇĞİÖŞÜ]", "", etiket)
    return "#" + e if e else ""


def mesaj_olustur(g, test=False):
    baslik = yabanci_isimleri_temizle(g.baslik)
    ozet = yabanci_isimleri_temizle(g.ozet)
    etiketler = [etiket_temizle(x) for x in g.etiketler
                 if not str(x).strip().startswith(("@", "＠")) and not LINK_RE.search(str(x))]
    etiketler = list(dict.fromkeys(e for e in etiketler if e))
    satirlar = []
    if test:
        satirlar.append("🧪 <i>TEST MESAJI</i>")
    if g.son_dakika:
        satirlar += ["🚨 <b>SON DAKİKA</b>", f"<b>{yazi(baslik)}</b>"]
    else:
        satirlar.append(f"📰 <b>{yazi(baslik)}</b>")
    if ozet:
        satirlar += ["", yazi(ozet)]
    satirlar += etiket_satiri(" ".join(etiketler))
    if KAYNAK_LINKI_GOSTER and g.haber.link:
        satirlar += ["", f'<a href="{html.escape(g.haber.link, quote=True)}">Detay</a>']
    if IMZA:
        satirlar += ["", yazi(IMZA)]
    return "\n".join(satirlar)


def tr_sayi(x, ondalik=2):
    s = f"{x:,.{ondalik}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def tr_fiyat(p):
    if p >= 1000:
        return "$" + tr_sayi(p, 0)
    if p >= 1:
        return "$" + tr_sayi(p, 2)
    return "$" + tr_sayi(p, 4)


def tr_yuzde(x):
    return ("+" if x >= 0 else "-") + "%" + tr_sayi(abs(x), 1)


# ─────────────────────────────── TELEGRAM ───────────────────────────────

KANAL_HATALARI = []   # bu çalışmada kanala gönderilemeyen mesajların Telegram hata açıklamaları


def telegram_gonder(chat_id, metin, kuru=False, onizleme=False):
    if kuru:
        print(f"\n──── [{chat_id}] ────\n{metin}\n")
        return True
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    for _ in range(3):
        try:
            yanit = requests.post(url, json={"chat_id": chat_id, "text": metin, "parse_mode": "HTML",
                                             "disable_web_page_preview": not onizleme}, timeout=20)
            if yanit.status_code == 429:
                bekle = yanit.json().get("parameters", {}).get("retry_after", 5)
                time.sleep(min(int(bekle), 60))
                continue
            if yanit.ok and yanit.json().get("ok"):
                return True
            log.error("Telegram gönderemedi (%s): %s", chat_id, yanit.text[:300])
            if chat_id == TELEGRAM_KANAL:
                try:
                    KANAL_HATALARI.append(yanit.json().get("description", yanit.text[:200]))
                except ValueError:
                    KANAL_HATALARI.append(yanit.text[:200])
            return False
        except requests.RequestException as hata:
            log.warning("Telegram bağlantı hatası: %s", str(hata).replace(TELEGRAM_BOT_TOKEN or "-", "***"))
            time.sleep(3)
    return False


def haber_hedefleri():
    return list(dict.fromkeys(x for x in (TELEGRAM_CHAT_ID, TELEGRAM_KANAL) if x))


def kanal_ipucu(aciklama):
    a = (aciklama or "").lower()
    if "not found" in a:
        return ("Telegram bu kanalı bulamıyor. TELEGRAM_KANAL değeri kanalın kullanıcı adı olmalı (örn. @balinadex). "
                "Kanal gizliyse (kullanıcı adı yoksa) kanal ID'si gerekir. Bot kanala eklenmiş olmalı.")
    if "rights" in a or "forbidden" in a or "not a member" in a or "admin" in a:
        return ("Bot kanalda yönetici değil ya da mesaj gönderme izni kapalı. Kanal → Yöneticiler → botu seç → "
                "'Mesaj gönderme' iznini aç.")
    return "Kanal ayarlarını ve TELEGRAM_KANAL değerini kontrol et."


def kanal_kontrol():
    """Kanala mesaj atmadan, botun kanala yazıp yazamayacağını Telegram'a sorar."""
    if not TELEGRAM_KANAL:
        return ("⚠️ <b>Kanal kontrolü:</b> TELEGRAM_KANAL şifresi boş, bu yüzden mesajlar sadece sana geliyor. "
                "GitHub → Settings → Secrets → Actions kısmına TELEGRAM_KANAL adıyla kanalın kullanıcı adını "
                "(örn. @balinadex) ekle.")
    taban = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/"
    try:
        ben = requests.get(taban + "getMe", timeout=20).json()["result"]
        sohbet = requests.get(taban + "getChat", params={"chat_id": TELEGRAM_KANAL}, timeout=20).json()
        if not sohbet.get("ok"):
            return (f"❌ <b>Kanal kontrolü:</b> {yazi(TELEGRAM_KANAL)} bulunamadı "
                    f"(Telegram: {yazi(sohbet.get('description', '?'))}).\n{yazi(kanal_ipucu('not found'))}")
        bilgi = sohbet["result"]
        ad = bilgi.get("title") or bilgi.get("username") or TELEGRAM_KANAL
        if bilgi.get("type") == "private":
            return (f"❌ <b>Kanal kontrolü:</b> {yazi(TELEGRAM_KANAL)} bir kanal değil, kişisel hesap. "
                    "TELEGRAM_KANAL'a kanalın kullanıcı adını yazmalısın.")
        uye = requests.get(taban + "getChatMember", params={"chat_id": TELEGRAM_KANAL, "user_id": ben["id"]},
                           timeout=20).json()
        durum = (uye.get("result") or {}).get("status")
        if bilgi.get("type") == "channel":
            if durum != "administrator":
                return (f"❌ <b>Kanal kontrolü:</b> @{yazi(ben.get('username', 'bot'))} \"{yazi(ad)}\" kanalında "
                        f"yönetici değil.\n{yazi(kanal_ipucu('rights'))}")
            if not uye["result"].get("can_post_messages"):
                return (f"❌ <b>Kanal kontrolü:</b> Bot \"{yazi(ad)}\" kanalında yönetici ama "
                        "'Mesaj gönderme' izni kapalı. Kanal → Yöneticiler → botu seç → izni aç.")
        elif durum not in ("member", "administrator", "creator"):
            return f"❌ <b>Kanal kontrolü:</b> Bot \"{yazi(ad)}\" grubunda üye değil. Botu gruba ekle."
        return f"✅ <b>Kanal kontrolü:</b> Bot \"{yazi(ad)}\" kanalına mesaj atabiliyor."
    except Exception as hata:  # noqa: BLE001
        return f"⚠️ <b>Kanal kontrolü yapılamadı:</b> {yazi(str(hata).replace(TELEGRAM_BOT_TOKEN or '-', '***'))}"


def kanal_hata_bildirimi(durum, kuru=False):
    """Kanala gönderim başarısızsa sana günde bir kez sebebini yazar."""
    bugun = datetime.now(TR_SAAT).strftime("%Y-%m-%d")
    if not KANAL_HATALARI or durum.get("kanal_hata_tarih") == bugun:
        return
    son = KANAL_HATALARI[-1]
    if kisisel_gonder(f"⚠️ <b>Mesaj kanala gönderilemedi</b>\nTelegram: {yazi(son)}\n\n{yazi(kanal_ipucu(son))}", kuru):
        durum["kanal_hata_tarih"] = bugun


def kisisel_gonder(metin, kuru):
    if TELEGRAM_CHAT_ID:
        return telegram_gonder(TELEGRAM_CHAT_ID, metin, kuru)
    log.info("TELEGRAM_CHAT_ID yok, kişisel mesaj atlanıyor: %s", metin.splitlines()[0])
    return False


# ─────────────────────────────── FİYAT UYARISI ───────────────────────────────

def fiyat_coinleri(liste=None):
    sonuc = []
    for parca in (FIYAT_COINLER if liste is None else liste).split(","):
        p = [x.strip() for x in parca.split(":") if x.strip()]
        if len(p) >= 2:
            esik = float(p[2]) if len(p) >= 3 else FIYAT_ESIGI_YUZDE
            sonuc.append((p[0], p[1].upper(), esik))
    return sonuc


def fiyat_mesaji(sembol, fiyat, d1, d24):
    simge, yon = ("🟢📈", "yükseldi") if d1 > 0 else ("🔴📉", "düştü")
    satirlar = [f"{simge} <b>{sembol} son 1 saatte {tr_yuzde(d1).lstrip('+-')} {yon}</b>", "",
                f"Fiyat: {tr_fiyat(fiyat)}"]
    if d24 is not None:
        satirlar.append(f"24 saatlik değişim: {tr_yuzde(d24)}")
    satirlar += etiket_satiri(f"#{sembol} #Kripto")
    if IMZA:
        satirlar += ["", yazi(IMZA)]
    return "\n".join(satirlar)


def kripto_piyasa():
    """CoinGecko'dan takip edilen coinlerin fiyat ve değişimlerini alır."""
    coinler = list({c[0]: c for c in fiyat_coinleri() + fiyat_coinleri(TAKIP_COINLER)}.values())
    if not coinler:
        return []
    basliklar = {"accept": "application/json", "User-Agent": TARAYICI}
    if COINGECKO_API_KEY:
        basliklar["x-cg-demo-api-key"] = COINGECKO_API_KEY
    try:
        yanit = requests.get(
            "https://api.coingecko.com/api/v3/coins/markets",
            params={"vs_currency": "usd", "ids": ",".join(c[0] for c in coinler),
                    "price_change_percentage": "1h,24h,7d"},
            headers=basliklar, timeout=20)
        yanit.raise_for_status()
        veri = yanit.json()
        return veri if isinstance(veri, list) else []
    except Exception as hata:  # noqa: BLE001
        log.warning("Fiyatlar alınamadı: %s", hata)
        return []


def toplu_fiyat_mesaji(liste):
    """Aynı anda birden fazla coin sert hareket ederse tek mesaj."""
    dusus = all(d1 < 0 for _, _, d1, _ in liste)
    satirlar = [("🔴📉 <b>Kripto piyasasında sert düşüş</b>" if dusus else
                 "🟢📈 <b>Kripto piyasasında sert yükseliş</b>" if all(d1 > 0 for _, _, d1, _ in liste) else
                 "⚡ <b>Kripto piyasasında sert hareket</b>"), ""]
    for sembol, fiyat, d1, d24 in liste:
        yon = "yükseldi" if d1 > 0 else "düştü"
        satirlar.append(f"{sembol} son 1 saatte {tr_yuzde(d1).lstrip('+-')} {yon} → {tr_fiyat(fiyat)}")
    if IMZA:
        satirlar += ["", yazi(IMZA)]
    return "\n".join(satirlar)


def fiyat_kontrol(durum, veriler, kuru=False):
    ayar = {c[0]: c for c in fiyat_coinleri()}
    simdi, tetik = time.time(), []
    for v in veriler:
        c = ayar.get(v.get("id"))
        d1 = v.get("price_change_percentage_1h_in_currency")
        fiyat = v.get("current_price")
        if not c or d1 is None or fiyat is None or abs(d1) < c[2]:
            continue
        anahtar = f"{c[0]}:{'yukari' if d1 > 0 else 'asagi'}"
        if simdi - durum["fiyat_uyarilari"].get(anahtar, 0) < FIYAT_BEKLEME_SAAT * 3600:
            continue
        tetik.append((anahtar, c[1], fiyat, d1, v.get("price_change_percentage_24h_in_currency")))
    if not tetik:
        return 0
    if len(tetik) == 1:
        _, sembol, fiyat, d1, d24 = tetik[0]
        metin = fiyat_mesaji(sembol, fiyat, d1, d24)
    else:
        metin = toplu_fiyat_mesaji([(t[1], t[2], t[3], t[4]) for t in tetik])
    if any([telegram_gonder(h, metin, kuru) for h in haber_hedefleri()]):
        for t in tetik:
            durum["fiyat_uyarilari"][t[0]] = simdi
        return 1
    return 0


# ─────────────────────────────── ABD EKONOMİK TAKVİM ───────────────────────────────

VERI_ADLARI = [
    (r"core cpi m/m", "Çekirdek TÜFE (Aylık)"), (r"core cpi y/y", "Çekirdek TÜFE (Yıllık)"),
    (r"cpi m/m", "TÜFE (Aylık)"), (r"cpi y/y", "TÜFE (Yıllık)"),
    (r"core ppi m/m", "Çekirdek ÜFE (Aylık)"), (r"ppi m/m", "ÜFE (Aylık)"),
    (r"core pce price index m/m", "Çekirdek PCE (Aylık)"), (r"core pce price index y/y", "Çekirdek PCE (Yıllık)"),
    (r"pce price index m/m", "PCE (Aylık)"), (r"pce price index y/y", "PCE (Yıllık)"),
    (r"adp non-farm employment change", "ADP Özel Sektör İstihdamı"),
    (r"non-farm employment change", "Tarım Dışı İstihdam (NFP)"),
    (r"average hourly earnings m/m", "Ortalama Saatlik Kazançlar (Aylık)"),
    (r"unemployment rate", "İşsizlik Oranı"), (r"unemployment claims", "Haftalık İşsizlik Başvuruları"),
    (r"federal funds rate", "FED Faiz Kararı"), (r"fomc statement", "FOMC Bildirisi"),
    (r"fomc press conference", "FOMC Basın Toplantısı"), (r"fomc meeting minutes", "FOMC Tutanakları"),
    (r"fomc economic projections", "FOMC Ekonomik Projeksiyonlar"),
    (r"advance gdp q/q", "GSYH Öncü (Çeyreklik)"), (r"prelim gdp q/q", "GSYH Ön (Çeyreklik)"),
    (r"final gdp q/q", "GSYH Nihai (Çeyreklik)"),
    (r"core retail sales m/m", "Çekirdek Perakende Satışlar (Aylık)"), (r"retail sales m/m", "Perakende Satışlar (Aylık)"),
    (r"ism manufacturing pmi", "ISM İmalat PMI"), (r"ism services pmi", "ISM Hizmet PMI"),
    (r"jolts job openings", "JOLTS İş İlanları"), (r"cb consumer confidence", "CB Tüketici Güveni"),
    (r"(?:prelim |revised )?uom consumer sentiment", "Michigan Tüketici Güveni"),
    (r"empire state manufacturing index", "Empire State İmalat Endeksi"),
    (r"philly fed manufacturing index", "Philly FED İmalat Endeksi"),
]


# Takvimde "yüksek" işaretli olmasa da her zaman takip edilen ABD verileri
ONEMLI_VERI_RE = re.compile(
    r"\b(cpi|ppi|pce|gdp|non-farm|unemployment|jolts|ism (manufacturing|services)|retail sales|"
    r"federal funds|fomc|fed chair|consumer confidence|consumer sentiment)\b", re.I)


def tr_veri_adi(baslik):
    b = (baslik or "").strip()
    for desen, ad in VERI_ADLARI:
        if re.fullmatch(desen, b, re.I):
            return ad
    m = re.fullmatch(r"fed chair (.+) speaks", b, re.I)
    if m:
        return f"FED Başkanı {m.group(1)} konuşuyor"
    m = re.fullmatch(r"(.+) speaks", b, re.I)
    if m:
        return f"{m.group(1)} konuşuyor"
    return b


def tr_deger(s):
    s = (s or "").strip()
    m = re.fullmatch(r"([<>]?)(-?)(\d+(?:\.\d+)?)%", s)
    if m:
        return f"{m.group(1)}{m.group(2)}%{m.group(3).replace('.', ',')}"
    return s.replace(".", ",")


def takvim_al(durum):
    """Bu haftanın önemli (High) ABD verilerini getirir; 6 saat önbellekte tutar."""
    onbellek = durum.get("takvim") or {}
    if onbellek.get("surum") != 2:
        onbellek = {}
    if "olaylar" in onbellek and time.time() - onbellek.get("zaman", 0) < 6 * 3600:
        return onbellek["olaylar"]
    try:
        yanit = requests.get(TAKVIM_URL, headers={"User-Agent": TARAYICI_TAM}, timeout=20)
        yanit.raise_for_status()
        veri = yanit.json()
    except Exception as hata:  # noqa: BLE001
        log.warning("Ekonomik takvim alınamadı: %s", hata)
        return onbellek.get("olaylar", [])
    olaylar = []
    for o in veri if isinstance(veri, list) else []:
        if str(o.get("country", "")).upper() != "USD":
            continue
        if str(o.get("impact", "")).lower() != "high" and not ONEMLI_VERI_RE.search(str(o.get("title", ""))):
            continue
        try:
            zaman = datetime.fromisoformat(str(o.get("date"))).timestamp()
        except ValueError:
            continue
        olaylar.append({"baslik": str(o.get("title", "")), "zaman": zaman,
                        "beklenti": str(o.get("forecast") or ""), "onceki": str(o.get("previous") or "")})
    olaylar.sort(key=lambda o: o["zaman"])
    durum["takvim"] = {"zaman": time.time(), "olaylar": olaylar, "surum": 2}
    return olaylar


def tr_saat(zaman):
    return datetime.fromtimestamp(zaman, TR_SAAT).strftime("%H:%M")


def veri_mesaji(zaman, grup, test=False):
    kalan = (zaman - time.time()) / 60
    satirlar = ["🧪 <i>TEST MESAJI</i>"] if test else []
    satirlar.append("⏰🇺🇸 <b>ABD VERİSİ YAKLAŞIYOR</b>")
    if 0 < kalan <= 120:
        satirlar.append(f"🕒 Saat <b>{tr_saat(zaman)}</b> (TR) • {max(1, round(kalan))} dk kaldı")
    else:
        gun = datetime.fromtimestamp(zaman, TR_SAAT).strftime("%d.%m")
        satirlar.append(f"🕒 {gun} saat <b>{tr_saat(zaman)}</b> (TR)")
    satirlar.append("")
    for o in grup[:6]:
        satirlar.append(f"📊 <b>{yazi(tr_veri_adi(o['baslik']))}</b>")
        detay = []
        if o.get("beklenti"):
            detay.append(f"Beklenti: {yazi(tr_deger(o['beklenti']))}")
        if o.get("onceki"):
            detay.append(f"Önceki: {yazi(tr_deger(o['onceki']))}")
        if detay:
            satirlar.append("      " + "  •  ".join(detay))
    satirlar += ["", "⚠️ Açıklama anında piyasada sert hareketler olabilir."] + etiket_satiri("#ABD #Makro #Kripto")
    if IMZA:
        satirlar += ["", yazi(IMZA)]
    return "\n".join(satirlar)


def zamana_gore_grupla(olaylar):
    gruplar = {}
    for o in olaylar:
        gruplar.setdefault(int(o["zaman"]), []).append(o)
    return sorted(gruplar.items())


def abd_veri_uyarisi(durum, kuru=False):
    simdi = time.time()
    yakin = [o for o in takvim_al(durum)
             if 0 < o["zaman"] - simdi <= 65 * 60 and str(int(o["zaman"])) not in durum["veri_uyarilari"]]
    adet = 0
    for zaman, grup in zamana_gore_grupla(yakin):
        if any([telegram_gonder(h, veri_mesaji(zaman, grup), kuru) for h in haber_hedefleri()]):
            durum["veri_uyarilari"][str(zaman)] = simdi
            adet += 1
    return adet


# ─────────────────────────────── SABAH MESAJI ───────────────────────────────

def sabah_metni(durum, simdi_tr):
    satirlar = [yazi(SABAH_MESAJI)]
    if SABAH_TAKVIM:
        bugun = [o for o in takvim_al(durum)
                 if datetime.fromtimestamp(o["zaman"], TR_SAAT).date() == simdi_tr.date()]
        if bugun:
            satirlar += ["", "📅 <b>Bugün ABD'de önemli veriler</b>"]
            for o in bugun[:8]:
                ek = f" • Beklenti {yazi(tr_deger(o['beklenti']))}" if o.get("beklenti") else ""
                satirlar.append(f"🕒 {tr_saat(o['zaman'])} • {yazi(tr_veri_adi(o['baslik']))}{ek}")
            satirlar.append("<i>Saatler Türkiye saatidir.</i>")
    return "\n".join(satirlar)


def sabah_saati(simdi_tr):
    try:
        sa, dk = (int(x) for x in SABAH_SAATI.split(":"))
    except ValueError:
        sa, dk = 10, 0
    return simdi_tr.replace(hour=sa, minute=dk, second=0, microsecond=0)


def sabah_mesaji(durum, kuru=False):
    simdi_tr = datetime.now(TR_SAAT)
    bugun = simdi_tr.strftime("%Y-%m-%d")
    baslangic = sabah_saati(simdi_tr)
    if durum.get("sabah_tarih") == bugun or not (baslangic <= simdi_tr < baslangic + timedelta(hours=3)):
        return 0
    if any([telegram_gonder(h, sabah_metni(durum, simdi_tr), kuru) for h in haber_hedefleri()]):
        durum["sabah_tarih"] = bugun
        return 1
    return 0


def aksam_mesaji(durum, kuru=False):
    """Her akşam takip/destek mesajı (sosyal medya linkleriyle)."""
    if not AKSAM_MESAJI or AKSAM_SAATI in ("", "0"):
        return 0
    simdi_tr = datetime.now(TR_SAAT)
    bugun = simdi_tr.strftime("%Y-%m-%d")
    try:
        sa, dk = (int(x) for x in AKSAM_SAATI.split(":"))
    except ValueError:
        sa, dk = 20, 0
    baslangic = simdi_tr.replace(hour=sa, minute=dk, second=0, microsecond=0)
    if durum.get("aksam_tarih") == bugun or not (baslangic <= simdi_tr < baslangic + timedelta(hours=3)):
        return 0
    if any([telegram_gonder(h, yazi(AKSAM_MESAJI), kuru) for h in haber_hedefleri()]):
        durum["aksam_tarih"] = bugun
        return 1
    return 0


# ─────────────────────────────── ABD BORSASI ───────────────────────────────

def abd_endeksleri():
    sonuc = []
    for parca in ABD_ENDEKSLER.split(","):
        if ":" in parca:
            sembol, ad = parca.split(":", 1)
            sonuc.append((sembol.strip(), ad.strip()))
    return sonuc


def yahoo_meta(sembol):
    son_hata = None
    for sunucu in ("query1", "query2"):
        try:
            yanit = requests.get(f"https://{sunucu}.finance.yahoo.com/v8/finance/chart/{quote(sembol)}",
                                 params={"range": "1d", "interval": "5m"},
                                 headers={"User-Agent": TARAYICI_TAM, "accept": "application/json"}, timeout=20)
            yanit.raise_for_status()
            return yanit.json()["chart"]["result"][0]["meta"]
        except Exception as hata:  # noqa: BLE001
            son_hata = hata
    log.warning("Borsa verisi alınamadı (%s): %s", sembol, son_hata)
    return None


def borsa_verisi():
    sonuc = []
    for sembol, ad in abd_endeksleri():
        meta = yahoo_meta(sembol)
        if not meta:
            continue
        fiyat = meta.get("regularMarketPrice")
        onceki = meta.get("chartPreviousClose") or meta.get("previousClose")
        if not fiyat or not onceki:
            continue
        donem = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
        sonuc.append({"ad": ad, "fiyat": float(fiyat), "degisim": (float(fiyat) / float(onceki) - 1) * 100,
                      "son_islem": meta.get("regularMarketTime") or 0,
                      "acilis": donem.get("start"), "kapanis": donem.get("end")})
    return sonuc


def _yorum(ort, tur):
    if tur == "acilis":
        esikler = [(1, "🚀 Güne güçlü alımlarla başladı"), (0.2, "🟢 Güne alıcılı başladı"),
                   (-0.2, "➖ Güne yatay başladı"), (-1, "🔴 Güne satıcılı başladı")]
        son = "🩸 Güne sert satışlarla başladı"
    else:
        esikler = [(1.5, "🚀 Güçlü bir yükseliş günü"), (0.3, "📈 Gün alıcılı kapandı"),
                   (-0.3, "➖ Gün yatay kapandı"), (-1.5, "📉 Gün satıcılı kapandı")]
        son = "🩸 Sert düşüş günü"
    for esik, metin in esikler:
        if (esik > 0 and ort >= esik) or (esik <= 0 and ort > esik):
            return metin
    return son


def borsa_mesaji(tur, veriler, kripto=None, test=False):
    ort = sum(v["degisim"] for v in veriler) / len(veriler)
    satirlar = ["🧪 <i>TEST MESAJI</i>"] if test else []
    if tur == "acilis":
        satirlar.append("🇺🇸🔔 <b>ABD BORSALARI AÇILDI</b>")
    else:
        satirlar.append("🇺🇸🏁 <b>ABD BORSALARI KAPANDI</b>")
    genislik = max(len(v["ad"]) for v in veriler)
    tablo = []
    for v in veriler:
        ok = "▲" if v["degisim"] >= 0 else "▼"
        tablo.append(f"{v['ad']:<{genislik}}  {tr_sayi(v['fiyat'], 2):>10}  {ok} %{tr_sayi(abs(v['degisim']), 2)}")
    satirlar += ["", "<pre>" + yazi("\n".join(tablo)) + "</pre>", f"<b>{_yorum(ort, tur)}</b>"]
    if tur == "kapanis":
        ilk = veriler[0]
        yon = "yükselişle" if ilk["degisim"] >= 0 else "düşüşle"
        satirlar.append(f"📊 {yazi(ilk['ad'])} günü <b>%{tr_sayi(abs(ilk['degisim']), 2)} {yon}</b> kapattı.")
    btc = next((k for k in (kripto or []) if k.get("id") == "bitcoin"), None)
    if btc and btc.get("current_price"):
        d24 = btc.get("price_change_percentage_24h_in_currency")
        ek = f" (24s {tr_yuzde(d24)})" if d24 is not None else ""
        satirlar += ["", f"₿ Bitcoin: {tr_fiyat(btc['current_price'])}{ek}"]
    satirlar += etiket_satiri("#ABDBorsası #SP500 #Nasdaq")
    if IMZA:
        satirlar += ["", yazi(IMZA)]
    return "\n".join(satirlar)


def abd_borsa(durum, kripto, kuru=False):
    ny = datetime.now(NY_SAAT)
    if ny.weekday() >= 5:
        return 0
    bugun = ny.strftime("%Y-%m-%d")
    dakika = ny.hour * 60 + ny.minute
    # Açılış mesajını normalde ayrı zamanlama (--abd-acilis) tam saatinde atar.
    # Normal çalışma sadece o atılmadıysa, 20 dakika sonra yedek olarak devreye girer.
    acilis_baslangic = 9 * 60 + 30 + (20 if ABD_ACILIS_TAM else 0)
    acilis_zamani = (acilis_baslangic <= dakika < 11 * 60 and durum.get("borsa_acilis") != bugun
                     and acilis_kaydi() != bugun)
    kapanis_zamani = 13 * 60 <= dakika < 20 * 60 and durum.get("borsa_kapanis") != bugun
    if not (acilis_zamani or kapanis_zamani):
        return 0
    veriler = borsa_verisi()
    if not veriler:
        return 0
    ref = veriler[0]
    if not ref["acilis"] or datetime.fromtimestamp(ref["acilis"], NY_SAAT).strftime("%Y-%m-%d") != bugun:
        log.info("Bugün ABD borsası kapalı (tatil).")
        return 0
    if ref["son_islem"] < ref["acilis"]:
        return 0  # henüz işlem başlamadı
    adet = 0
    if acilis_zamani:
        if any([telegram_gonder(h, borsa_mesaji("acilis", veriler, kripto), kuru) for h in haber_hedefleri()]):
            durum["borsa_acilis"] = bugun
            adet += 1
    if kapanis_zamani and ref["kapanis"] and time.time() >= ref["kapanis"] + 60:
        if any([telegram_gonder(h, borsa_mesaji("kapanis", veriler, kripto), kuru) for h in haber_hedefleri()]):
            durum["borsa_kapanis"] = bugun
            adet += 1
    return adet


# ─────────────────────────────── HAFTALIK ÖZET (PAZARTESİ) ───────────────────────────────

GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül",
         "Ekim", "Kasım", "Aralık"]


def tarih_tr(g):
    return f"{g.day} {AYLAR[g.month - 1]}"


def haftalik_metni(durum, simdi_tr, kripto, test=False):
    pazartesi = (simdi_tr - timedelta(days=simdi_tr.weekday())).date()
    pazar = pazartesi + timedelta(days=6)
    simdi = time.time()
    bolumler = []

    # 1) Bu haftanın önemli ABD verileri
    olaylar = [o for o in takvim_al(durum)
               if o["zaman"] >= simdi - 3600
               and pazartesi <= datetime.fromtimestamp(o["zaman"], TR_SAAT).date() <= pazar]
    if olaylar:
        b = ["🇺🇸 <b>Bu hafta ABD'de önemli veriler</b>"]
        onceki_gun = None
        for i, o in enumerate(olaylar):
            if i >= 14:
                b.append(f"… ve {len(olaylar) - i} veri daha")
                break
            d = datetime.fromtimestamp(o["zaman"], TR_SAAT)
            if d.date() != onceki_gun:
                b.append(f"<b>{GUNLER[d.weekday()]} {d:%d.%m}</b>")
                onceki_gun = d.date()
            ek = f" • Beklenti {yazi(tr_deger(o['beklenti']))}" if o.get("beklenti") else ""
            b.append(f"🕒 {d:%H:%M} • {yazi(tr_veri_adi(o['baslik']))}{ek}")
        bolumler.append(b)

    # 2) Geçen haftanın öne çıkan haberleri
    gecen = [g for g in durum.get("gonderilenler", []) if simdi - g.get("zaman", 0) < 7 * 86400]
    if gecen:
        en_iyi = sorted(gecen, key=lambda g: (-g.get("puan", 0), -g.get("zaman", 0)))[:5]
        bolumler.append(["📰 <b>Geçen haftanın öne çıkanları</b>"] +
                        [f"• {yazi(g.get('baslik', ''))}" for g in en_iyi if g.get("baslik")])

    # 3) Kripto haftalık performans
    semboller = {c[0]: c[1] for c in fiyat_coinleri(TAKIP_COINLER)}
    satirlar = []
    for k in kripto or []:
        d7 = k.get("price_change_percentage_7d_in_currency")
        if k.get("id") in semboller and d7 is not None and k.get("current_price"):
            ok = "▲" if d7 >= 0 else "▼"
            satirlar.append(f"{semboller[k['id']]:<5} {tr_fiyat(k['current_price']):>10}  {ok} %{tr_sayi(abs(d7), 1)}")
    if satirlar:
        bolumler.append(["📊 <b>Kripto haftalık performans</b> (7 gün)", "<pre>" + yazi("\n".join(satirlar)) + "</pre>"])

    if not bolumler:
        return None
    metin = ["🧪 <i>TEST MESAJI</i>"] if test else []
    metin += ["🗓️ <b>HAFTANIN ÖNEMLİ GELİŞMELERİ</b>", f"<i>{tarih_tr(pazartesi)} – {tarih_tr(pazar)}</i>"]
    for b in bolumler:
        metin += [""] + b
    metin += etiket_satiri("#HaftalıkÖzet #Kripto")
    if IMZA:
        metin += ["", yazi(IMZA)]
    return "\n".join(metin)


def haftalik_ozet(durum, kripto, kuru=False):
    simdi_tr = datetime.now(TR_SAAT)
    if simdi_tr.weekday() != 0:
        return 0
    bugun = simdi_tr.strftime("%Y-%m-%d")
    try:
        sa, dk = (int(x) for x in HAFTALIK_SAAT.split(":"))
    except ValueError:
        sa, dk = 11, 0
    baslangic = simdi_tr.replace(hour=sa, minute=dk, second=0, microsecond=0)
    if durum.get("haftalik_tarih") == bugun or not (baslangic <= simdi_tr < baslangic + timedelta(hours=4)):
        return 0
    metin = haftalik_metni(durum, simdi_tr, kripto)
    if metin and any([telegram_gonder(h, metin, kuru) for h in haber_hedefleri()]):
        durum["haftalik_tarih"] = bugun
        return 1
    return 0


# ─────────────────────────────── GÜNLÜK TEKNİK ANALİZ ───────────────────────────────

COIN_SIMGE = {"BTC": "₿", "ETH": "Ξ", "SOL": "◎", "XRP": "✕", "DOGE": "Ð"}
# Akşam analizi için altcoin adayları (CoinGecko kimliği → sembol)
ALT_ADAYLAR = {"solana": "SOL", "ripple": "XRP", "dogecoin": "DOGE", "cardano": "ADA", "avalanche-2": "AVAX",
               "chainlink": "LINK", "polkadot": "DOT", "litecoin": "LTC", "sui": "SUI", "tron": "TRX",
               "stellar": "XLM", "uniswap": "UNI", "near": "NEAR", "bitcoin-cash": "BCH", "aave": "AAVE",
               "aptos": "APT", "arbitrum": "ARB", "optimism": "OP"}
EGILIM_YAZI = {"yukselis": "🟢 Yükseliş eğilimi", "dusus": "🔴 Düşüş eğilimi", "yatay": "⚪ Yatay / kararsız"}


def hareketli_altcoinler():
    """Son 24 saatte en çok hareket eden altcoinleri (en hareketliden başlayarak) döndürür."""
    basliklar = {"accept": "application/json", "User-Agent": TARAYICI}
    if COINGECKO_API_KEY:
        basliklar["x-cg-demo-api-key"] = COINGECKO_API_KEY
    try:
        yanit = requests.get("https://api.coingecko.com/api/v3/coins/markets",
                             params={"vs_currency": "usd", "ids": ",".join(ALT_ADAYLAR)},
                             headers=basliklar, timeout=20)
        yanit.raise_for_status()
        veri = [v for v in yanit.json() if v.get("price_change_percentage_24h") is not None]
        veri.sort(key=lambda v: -abs(v["price_change_percentage_24h"]))
        return [ALT_ADAYLAR[v["id"]] for v in veri if v.get("id") in ALT_ADAYLAR]
    except Exception as hata:  # noqa: BLE001
        log.warning("Hareketli altcoinler alınamadı, sırayla seçiliyor: %s", hata)
        liste = list(ALT_ADAYLAR.values())
        gun = datetime.now(TR_SAAT).timetuple().tm_yday
        return liste[gun % len(liste):] + liste[:gun % len(liste)]


def analizleri_hazirla(semboller=None, en_fazla=None):
    """Verilen coinlerin analizini yapar; en_fazla verilirse o kadar başarılı sonuçta durur."""
    import analiz  # grafik kütüphanesi sadece gerektiğinde yüklenir
    sonuclar = []
    if semboller is None:
        semboller = [x.strip().upper() for x in ANALIZ_COINLER.split(",") if x.strip()]
    for sembol in semboller:
        if en_fazla is not None and len(sonuclar) >= en_fazla:
            break
        try:
            r = analiz.analiz_et(sembol)
        except Exception:  # noqa: BLE001
            log.exception("%s analizi yapılamadı", sembol)
            r = None
        if r:
            sonuclar.append(r)
    return sonuclar


def analiz_aciklamasi(r, simdi_tr, test=False):
    """Tek coin için kısa grafik açıklaması."""
    satirlar = ["🧪 <i>TEST MESAJI</i>"] if test else []
    satirlar.append(f"{COIN_SIMGE.get(r['sembol'], '📊')} <b>{r['sembol']} Günlük Analiz</b> • "
                    f"{simdi_tr.day} {AYLAR[simdi_tr.month - 1]}")
    satirlar.append(f"Fiyat: {tr_fiyat(r['fiyat'])} (24s {tr_yuzde(r['degisim24'])})")
    satirlar.append(EGILIM_YAZI[r["egilim"]])
    if r["direnc"]:
        satirlar.append("🟥 Direnç: " + " / ".join(tr_fiyat(x) for x in r["direnc"]))
    if r["destek"]:
        satirlar.append("🟦 Destek: " + " / ".join(tr_fiyat(x) for x in r["destek"]))
    if r["trend_destek"]:
        satirlar.append(f"📐 Trend desteği: {tr_fiyat(r['trend_destek']['son'])}")
    if r["trend_direnc"]:
        satirlar.append(f"📐 Trend direnci: {tr_fiyat(r['trend_direnc']['son'])}")
    satirlar += etiket_satiri(f"#{r['sembol']} #TeknikAnaliz")
    if IMZA:
        satirlar += ["", yazi(IMZA)]
    return "\n".join(satirlar)


def gorunen_uzunluk(metin):
    return len(html.unescape(re.sub(r"<[^>]+>", "", metin)))


def telegram_album(chat_id, resimler, aciklama, kuru=False):
    """Resim(ler)i açıklamayla yollar: tek resim ayrı gönderi, birden fazlası albüm."""
    if kuru:
        for ad, veri in resimler:
            Path(f"analiz_{ad}.png").write_bytes(veri)
        print(f"\n──── [{chat_id}] albüm: {', '.join(f'analiz_{a}.png' for a, _ in resimler)} ────\n{aciklama}\n")
        return True
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/"
    try:
        if len(resimler) == 1:
            yanit = requests.post(url + "sendPhoto", data={"chat_id": chat_id, "caption": aciklama,
                                                           "parse_mode": "HTML"},
                                  files={"photo": ("grafik.png", resimler[0][1], "image/png")}, timeout=60)
        else:
            medya = [{"type": "photo", "media": f"attach://r{i}"} for i in range(len(resimler))]
            medya[0].update({"caption": aciklama, "parse_mode": "HTML"})
            yanit = requests.post(url + "sendMediaGroup",
                                  data={"chat_id": chat_id, "media": json.dumps(medya, ensure_ascii=False)},
                                  files={f"r{i}": (f"{ad}.png", veri, "image/png")
                                         for i, (ad, veri) in enumerate(resimler)}, timeout=90)
        if yanit.ok and yanit.json().get("ok"):
            return True
        log.error("Telegram grafik gönderemedi (%s): %s", chat_id, yanit.text[:300])
        if chat_id == TELEGRAM_KANAL:
            try:
                KANAL_HATALARI.append(yanit.json().get("description", yanit.text[:200]))
            except ValueError:
                KANAL_HATALARI.append(yanit.text[:200])
    except requests.RequestException as hata:
        log.warning("Telegram bağlantı hatası: %s", str(hata).replace(TELEGRAM_BOT_TOKEN or "-", "***"))
    return False


def aksam_analiz_aciklamasi(r, simdi_tr, test=False):
    """Akşam analizi: kısa, doğal bir yorum + seviyeler."""
    import analiz
    satirlar = ["🧪 <i>TEST MESAJI</i>"] if test else []
    ad, simge = (("Gün İçi Analizi", "🕐") if simdi_tr.hour < 17 else
                 ("Akşam Analizi", "🌙") if simdi_tr.hour < 21 else ("Gece Analizi", "🌌"))
    satirlar.append(f"{simge} {COIN_SIMGE.get(r['sembol'], '📊')} <b>{r['sembol']} {ad}</b>")
    satirlar.append(f"Fiyat: {tr_fiyat(r['fiyat'])} (24s {tr_yuzde(r['degisim24'])})")
    satirlar += ["", yazi(analiz.yorum_yaz(r, simdi_tr.strftime("%Y-%m-%d")))]
    seviye = []
    if r["direnc"]:
        seviye.append("🟥 Direnç: " + " / ".join(tr_fiyat(x) for x in r["direnc"]))
    if r["destek"]:
        seviye.append("🟦 Destek: " + " / ".join(tr_fiyat(x) for x in r["destek"]))
    if seviye:
        satirlar += [""] + seviye
    satirlar += etiket_satiri(f"#{r['sembol']} #TeknikAnaliz")
    if IMZA:
        satirlar += ["", yazi(IMZA)]
    return "\n".join(satirlar)


def analiz_gonder(hedefler, sonuclar, test=False, kuru=False, aciklama_fn=None):
    """Her coinin grafiğini kendi açıklamasıyla ayrı gönderi olarak yollar."""
    simdi_tr = datetime.now(TR_SAAT)
    aciklama_fn = aciklama_fn or analiz_aciklamasi
    basarili = False
    for k, r in enumerate(sonuclar):
        if k:
            time.sleep(0 if kuru else 2)
        aciklama = aciklama_fn(r, simdi_tr, test)
        if any([telegram_album(h, [(r["sembol"], r["resim"])], aciklama, kuru) for h in hedefler]):
            basarili = True
    return basarili


def gunluk_analiz(durum, kuru=False):
    simdi_tr = datetime.now(TR_SAAT)
    bugun = simdi_tr.strftime("%Y-%m-%d")
    try:
        sa, dk = (int(x) for x in ANALIZ_SAATI.split(":"))
    except ValueError:
        sa, dk = 10, 30
    baslangic = simdi_tr.replace(hour=sa, minute=dk, second=0, microsecond=0)
    if durum.get("analiz_tarih") == bugun or not (baslangic <= simdi_tr < baslangic + timedelta(hours=4)):
        return 0
    sonuclar = analizleri_hazirla()
    if sonuclar and analiz_gonder(haber_hedefleri(), sonuclar, kuru=kuru):
        durum["analiz_tarih"] = bugun
        return 1
    return 0


def aksam_plan():
    plan = []
    for parca in ANALIZ_AKSAM_PLAN.split(","):
        if "=" in parca:
            saat, coin = parca.split("=", 1)
            dk = _saat(saat.strip(), None)
            if dk is not None and coin.strip():
                plan.append((dk, coin.strip().upper()))
    return sorted(plan)


def aksam_analiz(durum, kuru=False):
    """Gün içine yayılmış analizler: her plan saatinde tek coin (çalışma başına en fazla bir gönderi)."""
    simdi_tr = datetime.now(TR_SAAT)
    bugun = simdi_tr.strftime("%Y-%m-%d")
    kayit = durum.get("aksam_analiz") or {}
    if kayit.get("tarih") != bugun:
        kayit = {"tarih": bugun, "yapilan": [], "altlar": []}
    durum["aksam_analiz"] = kayit
    dakika = simdi_tr.hour * 60 + simdi_tr.minute
    for dk, coin in aksam_plan():
        anahtar = f"{dk}"
        if anahtar in kayit["yapilan"] or not (dk <= dakika < dk + 90):
            continue
        if coin == "ALT":
            adaylar = [x for x in hareketli_altcoinler() if x not in ("BTC", "ETH") and x not in kayit["altlar"]]
            sonuclar = analizleri_hazirla(adaylar, en_fazla=1)
        else:
            sonuclar = analizleri_hazirla([coin])
        if sonuclar and analiz_gonder(haber_hedefleri(), sonuclar, kuru=kuru, aciklama_fn=aksam_analiz_aciklamasi):
            kayit["yapilan"].append(anahtar)
            if coin == "ALT":
                kayit["altlar"].append(sonuclar[0]["sembol"])
            return 1
    return 0


ACILIS_DOSYASI = DURUM_DOSYASI.with_name("acilis_gonderildi.txt")


def acilis_kaydi():
    try:
        return ACILIS_DOSYASI.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def abd_acilis_tam(kuru=False):
    """ABD borsası açılışını bekler ve mesajı açılış dakikasında yollar (ayrı GitHub zamanlaması)."""
    ny = datetime.now(NY_SAAT)
    bugun = ny.strftime("%Y-%m-%d")
    if ny.weekday() >= 5:
        log.info("Hafta sonu, ABD borsası kapalı.")
        return 0
    if acilis_kaydi() == bugun:
        log.info("Bugünün açılış mesajı zaten gönderilmiş.")
        return 0
    acilis = ny.replace(hour=9, minute=30, second=0, microsecond=0)
    kalan = (acilis - ny).total_seconds()
    if not -15 * 60 < kalan <= 40 * 60:
        log.info("Açılış saati bu zamanlamaya denk gelmiyor (yaz/kış saati), çıkılıyor.")
        return 0
    # Tatil kontrolü (beklemeden önce)
    on = borsa_verisi()
    if on and on[0]["acilis"] and datetime.fromtimestamp(on[0]["acilis"], NY_SAAT).strftime("%Y-%m-%d") != bugun:
        log.info("Bugün ABD borsası kapalı (tatil).")
        return 0
    if kalan > 0:
        log.info("Açılışa %d saniye var, bekleniyor.", kalan)
        time.sleep(kalan + 45)   # ilk fiyatlar oluşsun diye 45 sn sonra
    for _ in range(20):          # ~5 dakika boyunca veriyi dene
        veriler = borsa_verisi()
        if veriler:
            ref = veriler[0]
            if ref["acilis"] and datetime.fromtimestamp(ref["acilis"], NY_SAAT).strftime("%Y-%m-%d") != bugun:
                log.info("Bugün ABD borsası kapalı (tatil).")
                return 0
            if ref["son_islem"] >= (ref["acilis"] or 0):
                metin = borsa_mesaji("acilis", veriler, kripto_piyasa())
                if any([telegram_gonder(h, metin, kuru) for h in haber_hedefleri()]):
                    ACILIS_DOSYASI.write_text(bugun, encoding="utf-8")
                    log.info("ABD açılış mesajı gönderildi.")
                    return 1
                return 0
        time.sleep(15)
    log.warning("Açılış verisi alınamadı, mesaj gönderilmedi.")
    return 0


def listeleme_kontrol(durum, kuru=False):
    """Borsalardaki yeni listeleme ve delist duyurularını yollar."""
    import listeleme
    borsalar = [b.strip().lower() for b in LISTELEME_BORSALAR.split(",") if b.strip()]
    adet = 0
    # aynı turdaki listelemeler tek mesajda gider (kanal arka arkaya mesajla dolmasın)
    for _kimlik, metin, isaretle in listeleme.toplu_listeleme(durum, borsalar, cevir=ucretsiz_cevir, imza=IMZA):
        if any([telegram_gonder(h, metin, kuru) for h in haber_hedefleri()]):
            isaretle()
            adet += 1
            time.sleep(0 if kuru else 1)
    return adet


def _saat(metin, varsayilan):
    try:
        sa, dk = (int(x) for x in metin.split(":"))
        return sa * 60 + dk
    except ValueError:
        return varsayilan


def turkiye_piyasa(durum, kuru=False):
    """Borsa İstanbul açılış ve kapanışında altın + döviz tablosu."""
    import piyasa_tr
    simdi_tr = datetime.now(TR_SAAT)
    if simdi_tr.weekday() >= 5:
        return 0
    bugun = simdi_tr.strftime("%Y-%m-%d")
    dakika = simdi_tr.hour * 60 + simdi_tr.minute
    acilis_dk, kapanis_dk = _saat(TR_ACILIS_SAATI, 615), _saat(TR_KAPANIS_SAATI, 1100)
    acilis_zamani = acilis_dk <= dakika < acilis_dk + 120 and durum.get("bist_acilis") != bugun
    kapanis_zamani = kapanis_dk <= dakika < kapanis_dk + 180 and durum.get("bist_kapanis") != bugun
    if not (acilis_zamani or kapanis_zamani):
        return 0
    v = piyasa_tr.veriler()
    if not v or not v["acilis"]:
        return 0
    if piyasa_tr.tr_tarih(v["acilis"]) != bugun:
        log.info("Bugün Borsa İstanbul kapalı (tatil).")
        return 0
    bugun_10 = simdi_tr.replace(hour=10, minute=0, second=0, microsecond=0).timestamp()
    adet = 0
    if acilis_zamani and v["son_islem"] >= bugun_10:
        if any([telegram_gonder(h, piyasa_tr.mesaj("acilis", v, IMZA), kuru) for h in haber_hedefleri()]):
            durum["bist_acilis"] = bugun
            adet += 1
    if kapanis_zamani and v["kapanis"] and v["son_islem"] >= v["kapanis"] - 60:
        if any([telegram_gonder(h, piyasa_tr.mesaj("kapanis", v, IMZA), kuru) for h in haber_hedefleri()]):
            durum["bist_kapanis"] = bugun
            adet += 1
    return adet


def youtube_kontrol(durum, kuru=False):
    """YouTube kanalına yeni video yüklenince kanala duyurur."""
    import youtube
    adet = 0
    for video, isaretle in youtube.yeni_videolar(durum, YOUTUBE_KANAL):
        if any([telegram_gonder(h, youtube.mesaj(video, IMZA), kuru, onizleme=True) for h in haber_hedefleri()]):
            isaretle()
            adet += 1
    return adet


def zamanli_mesajlar(durum, kuru=False):
    """Sabah mesajı, ABD verisi uyarısı, borsa açılış/kapanış ve fiyat uyarıları."""
    kripto = kripto_piyasa() if (FIYAT_UYARISI or ABD_BORSA or HAFTALIK_OZET) else []
    sonuc = {"sabah": 0, "aksam": 0, "haftalik": 0, "analiz": 0, "aksam_analiz": 0, "veri": 0, "borsa": 0,
             "fiyat": 0, "listeleme": 0, "bist": 0, "youtube": 0}
    for ad, calis in (("listeleme", lambda: listeleme_kontrol(durum, kuru) if LISTELEME else 0),
                      ("youtube", lambda: youtube_kontrol(durum, kuru) if YOUTUBE_KANAL else 0),
                      ("bist", lambda: turkiye_piyasa(durum, kuru) if TR_PIYASA else 0),
                      ("sabah", lambda: sabah_mesaji(durum, kuru)),
                      ("aksam", lambda: aksam_mesaji(durum, kuru)),
                      ("analiz", lambda: gunluk_analiz(durum, kuru) if ANALIZ else 0),
                      ("aksam_analiz", lambda: aksam_analiz(durum, kuru) if ANALIZ_AKSAM else 0),
                      ("haftalik", lambda: haftalik_ozet(durum, kripto, kuru) if HAFTALIK_OZET else 0),
                      ("veri", lambda: abd_veri_uyarisi(durum, kuru) if ABD_VERI_UYARISI else 0),
                      ("borsa", lambda: abd_borsa(durum, kripto, kuru) if ABD_BORSA else 0),
                      ("fiyat", lambda: fiyat_kontrol(durum, kripto, kuru) if FIYAT_UYARISI else 0)):
        try:
            sonuc[ad] = calis()
        except Exception:  # noqa: BLE001
            log.exception("%s bölümünde hata (bot çalışmaya devam ediyor)", ad)
    return sonuc


def test_onizlemeleri(durum, kuru=False):
    """Test modunda yeni mesaj türlerinin görünümünü sadece sana yollar."""
    simdi_tr = datetime.now(TR_SAAT)
    kisisel_gonder("🧪 <i>TEST MESAJI</i>\n" + sabah_metni(durum, simdi_tr), kuru)
    if AKSAM_MESAJI and AKSAM_SAATI not in ("", "0"):
        kisisel_gonder("🧪 <i>TEST MESAJI</i>\n" + yazi(AKSAM_MESAJI), kuru)
    if HAFTALIK_OZET:
        haftalik = haftalik_metni(durum, simdi_tr, kripto_piyasa(), test=True)
        if haftalik:
            kisisel_gonder(haftalik, kuru)
    if TR_PIYASA:
        try:
            import piyasa_tr
            v = piyasa_tr.veriler()
            if v:
                kisisel_gonder(piyasa_tr.mesaj("kapanis", v, IMZA, test=True), kuru)
        except Exception as hata:  # noqa: BLE001
            log.warning("BIST önizlemesi yapılamadı: %s", hata)
    if YOUTUBE_KANAL and TELEGRAM_CHAT_ID:
        try:
            import youtube
            liste = youtube.videolar(youtube.kanal_id_bul(YOUTUBE_KANAL))
            if liste:
                telegram_gonder(TELEGRAM_CHAT_ID, youtube.mesaj(liste[0], IMZA, test=True), kuru, onizleme=True)
        except Exception as hata:  # noqa: BLE001
            log.warning("YouTube önizlemesi yapılamadı: %s", hata)
    if LISTELEME:
        try:
            import listeleme
            ornek = next(((b, t) for _, b, _z in listeleme.binance_duyurulari(48)
                          if (t := listeleme.tur_belirle(b))), None)
            if ornek:
                metin = listeleme.duyuru_mesaji("Binance", ornek[1], ornek[0], ucretsiz_cevir, IMZA)
                if metin:
                    kisisel_gonder("🧪 <i>TEST MESAJI (son Binance listelemesi)</i>\n" + metin, kuru)
        except Exception as hata:  # noqa: BLE001
            log.warning("Listeleme önizlemesi yapılamadı: %s", hata)
    if ANALIZ_AKSAM and TELEGRAM_CHAT_ID:
        alt = analizleri_hazirla([s for s in hareketli_altcoinler() if s not in ("BTC", "ETH")], en_fazla=1)
        if alt:
            analiz_gonder([TELEGRAM_CHAT_ID], alt, test=True, kuru=kuru, aciklama_fn=aksam_analiz_aciklamasi)
    if ANALIZ and TELEGRAM_CHAT_ID:
        sonuclar = analizleri_hazirla()
        if sonuclar:
            analiz_gonder([TELEGRAM_CHAT_ID], sonuclar, test=True, kuru=kuru)
        else:
            kisisel_gonder("🧪 Grafik verisine şu an ulaşılamadı.", kuru)
    if ABD_BORSA:
        veriler = borsa_verisi()
        if veriler:
            kapandi = veriler[0]["kapanis"] and time.time() >= veriler[0]["kapanis"]
            kisisel_gonder(borsa_mesaji("kapanis" if kapandi else "acilis", veriler, kripto_piyasa(), test=True), kuru)
        else:
            kisisel_gonder("🧪 Borsa verisine şu an ulaşılamadı.", kuru)
    if ABD_VERI_UYARISI:
        gelecek = [o for o in takvim_al(durum) if o["zaman"] > time.time()]
        if gelecek:
            zaman, grup = zamana_gore_grupla(gelecek)[0]
            kisisel_gonder(veri_mesaji(zaman, grup, test=True), kuru)
        else:
            kisisel_gonder("🧪 Bu hafta kalan önemli ABD verisi yok (veya takvime ulaşılamadı).", kuru)


# ─────────────────────────────── ANA AKIŞ ───────────────────────────────

def calistir(kuru=False, test=False):
    durum = durum_yukle()
    haberler = haberleri_cek()
    simdi = time.time()
    for h in haberler:
        h.puan = onem_puani(h)

    if test:
        guncel = [h for h in haberler if not h.zaman or simdi - h.zaman < 24 * 3600] or haberler
        if not guncel:
            kisisel_gonder("🧪 Bot çalışıyor ama şu an haber kaynaklarına ulaşılamadı.", kuru)
            test_onizlemeleri(durum, kuru)
            kisisel_gonder(kanal_kontrol(), kuru)
            return
        en_iyi = max(guncel, key=lambda h: h.puan)
        gonderiler = []
        if ANTHROPIC_API_KEY:
            try:
                gonderiler, _ = ai_ile_sec([en_iyi], {"gonderilenler": []}, esik=1, on_eleme=False)
            except Exception as hata:  # noqa: BLE001
                log.warning("Yapay zekâ testi başarısız: %s", hata)
        if not gonderiler:
            baslik = ucretsiz_cevir(en_iyi.baslik) or en_iyi.baslik
            ozet = ucretsiz_cevir(ilk_cumleler(en_iyi.ozet)) or ""
            gonderiler = [Gonderi(en_iyi, baslik, ozet, otomatik_etiketler(en_iyi), en_iyi.puan >= 10)]
        ok = kisisel_gonder(mesaj_olustur(gonderiler[0], test=True), kuru)
        log.info("Test mesajı %s.", "gönderildi" if ok else "GÖNDERİLEMEDİ")
        test_onizlemeleri(durum, kuru)
        kisisel_gonder(kanal_kontrol(), kuru)
        return

    if not durum["baslatildi"]:
        # İlk çalışma: eski haberlerle kanalı doldurmamak için hepsini görüldü say
        for h in haberler:
            durum["gorulen"][h.kimlik] = simdi
        durum["baslatildi"] = True
        kisisel_gonder("✅ <b>BalinaDex Haber Botu çalışıyor!</b>\n\nBundan sonra önemli kripto "
                       "haberleri, ABD verileri, borsa açılış/kapanışı ve sabah mesajı buraya gelecek.", kuru)
        zamanli_mesajlar(durum, kuru)
        durum_kaydet(durum)
        log.info("İlk çalışma tamam: %d haber işaretlendi.", len(haberler))
        return

    adaylar = []
    for h in haberler:
        if h.kimlik in durum["gorulen"]:
            continue
        if h.zaman and simdi - h.zaman > MAKS_HABER_YASI_SAAT * 3600:
            durum["gorulen"][h.kimlik] = simdi
            continue
        adaylar.append(h)
    log.info("%d yeni haber var.", len(adaylar))

    gonderiler, onemsiz = [], set()
    if adaylar:
        if ANTHROPIC_API_KEY:
            try:
                gonderiler, onemsiz = ai_ile_sec(adaylar, durum)
            except Exception as hata:  # noqa: BLE001
                log.warning("Yapay zekâ kullanılamadı, ücretsiz moda geçiliyor: %s", hata)
                gonderiler, onemsiz = kelime_ile_sec(adaylar)
        else:
            gonderiler, onemsiz = kelime_ile_sec(adaylar)
    for k in onemsiz:
        durum["gorulen"][k] = simdi

    gonderilen = 0
    son_kelimeler = [g["kelimeler"] for g in durum["gonderilenler"] if simdi - g["zaman"] < 48 * 3600]
    bugun_bas = datetime.now(TR_SAAT).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    bugunku = [g for g in durum["gonderilenler"] if g["zaman"] >= bugun_bas]
    son_gonderim = max((g["zaman"] for g in durum["gonderilenler"]), default=0)
    kritik_adet = 0
    for g in gonderiler:
        kritik = kritik_mi(g.haber)
        if kritik:
            if kritik_adet >= 3:
                continue
            g.son_dakika = True
        else:
            # normal haberler: çalışma ve günlük sınır, iki haber arası bekleme
            if gonderilen >= MAKS_HABER_CALISMA or len(bugunku) >= GUNLUK_MAKS_HABER:
                continue  # sonraki çalışmada tekrar değerlendirilir (6 saatten eskiyse elenir)
            if simdi - son_gonderim < HABER_ARALIK_DK * 60:
                continue
        son_dakika = kritik
        kel = kelimeler(g.haber.baslik)
        varlik = varliklar(g.haber.baslik)
        fiyat_haberi = fiyat_haberi_mi(g.haber.baslik)
        yakin = [x for x in durum["gonderilenler"] if simdi - x["zaman"] < 12 * 3600]
        neden = None
        if any(benzer_mi(kel, s) for s in son_kelimeler):
            neden = "benzer haber"
        elif not son_dakika and fiyat_haberi and any(x.get("fiyat_haberi") and simdi - x["zaman"] < 6 * 3600
                                                     for x in yakin):
            neden = "son 6 saatte fiyat hareketi haberi zaten var"
        elif varlik and any(set(varlik) & set(x.get("varliklar", [])) for x in yakin
                            if not son_dakika or simdi - x["zaman"] < 3 * 3600):
            neden = "aynı konu yakın zamanda işlendi"
        if neden:
            durum["gorulen"][g.haber.kimlik] = simdi
            log.info("Haber atlandı (%s): %s", neden, g.haber.baslik)
            continue
        metin = mesaj_olustur(g)
        if any([telegram_gonder(hedef, metin, kuru) for hedef in haber_hedefleri()]):
            durum["gorulen"][g.haber.kimlik] = simdi
            kayit = {"zaman": simdi, "kelimeler": kel, "puan": g.haber.puan, "varliklar": varlik,
                     "fiyat_haberi": fiyat_haberi, "baslik": yabanci_isimleri_temizle(g.baslik)}
            durum["gonderilenler"].append(kayit)
            bugunku.append(kayit)
            son_gonderim = simdi
            son_kelimeler.append(kel)
            gonderilen += 1
            kritik_adet += 1 if kritik else 0
            time.sleep(0 if kuru else 1.5)

    z = zamanli_mesajlar(durum, kuru)
    kanal_hata_bildirimi(durum, kuru)
    durum_kaydet(durum)
    log.info("YouTube: %d, BIST/altın: %d mesaj.", z["youtube"], z["bist"])
    log.info("Bitti: %d haber, %d listeleme, %d fiyat, %d ABD verisi, %d borsa, %d sabah, %d akşam, %d haftalık, "
             "%d+%d analiz gönderildi.", gonderilen, z["listeleme"], z["fiyat"], z["veri"], z["borsa"], z["sabah"],
             z["aksam"], z["haftalik"], z["analiz"], z["aksam_analiz"])


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    ap = argparse.ArgumentParser(description="BalinaDex Kripto Haber Botu")
    ap.add_argument("--kuru", action="store_true", help="göndermeden ekrana yaz")
    ap.add_argument("--test", action="store_true", help="sana bir deneme haberi gönder")
    ap.add_argument("--dongu", action="store_true", help="sürekli çalış")
    ap.add_argument("--dakika", type=float, default=10, help="döngü aralığı (dakika)")
    ap.add_argument("--abd-acilis", action="store_true", help="ABD borsa açılışını bekleyip mesaj at")
    a = ap.parse_args()
    test = a.test or ortam("CALISMA_MODU").lower() == "test"   # GitHub'daki "Run workflow" seçimi

    if not a.kuru and not TELEGRAM_BOT_TOKEN:
        log.error("TELEGRAM_BOT_TOKEN eksik. KURULUM.md dosyasındaki adımlara bak.")
        sys.exit(1)
    if not a.kuru and not haber_hedefleri():
        log.error("TELEGRAM_CHAT_ID veya TELEGRAM_KANAL girilmemiş.")
        sys.exit(1)

    if a.abd_acilis:
        abd_acilis_tam(kuru=a.kuru)
        return

    if a.dongu:
        while True:
            try:
                calistir(kuru=a.kuru)
            except Exception:  # noqa: BLE001
                log.exception("Beklenmeyen hata, bir sonraki turda tekrar denenecek.")
            time.sleep(max(1.0, a.dakika) * 60)
    else:
        calistir(kuru=a.kuru, test=test)


if __name__ == "__main__":
    main()
