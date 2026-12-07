#!/usr/bin/env python3
"""
BalinaDex Haber Kanalı Botu (@balinadexhaber)

Ekonomi, borsa, döviz/altın ve kripto haberlerini Türkçe olarak haber kanalına yollar.
Her sabah ve gece kanala BalinaDex davet mesajı atar.

Ana BalinaDex botundan (../bot.py) tamamen ayrıdır: kendi ayarları ve kendi durum dosyası
(haber-kanali/durum.json) vardır. Buradaki değişiklikler BalinaDex kanalını etkilemez.

Çalıştırma:
    python haber_botu.py           # normal: yeni haberleri tara, kanala yolla
    python haber_botu.py --test    # sana deneme mesajları + kanal kontrolü
    python haber_botu.py --kuru    # hiçbir şey göndermeden ekrana yaz (deneme)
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
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import feedparser
import requests


# ─────────────────────────────── AYARLAR ───────────────────────────────
# Hepsi workflow dosyasındaki env kısmından değiştirilebilir.

def ortam(ad, varsayilan=""):
    deger = os.environ.get(ad, "").strip()
    return deger if deger else varsayilan


TELEGRAM_BOT_TOKEN = ortam("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = ortam("TELEGRAM_CHAT_ID")                 # senin kişisel ID'n (test ve hata bildirimi)
TELEGRAM_KANAL = ortam("TELEGRAM_KANAL", "@balinadexhaber")  # haberlerin gideceği kanal
MYMEMORY_EPOSTA = ortam("MYMEMORY_EPOSTA")

IMZA = ortam("IMZA", "🐋 BalinaDex Haber | @balinadexhaber")
IZINLI_KULLANICI_ADLARI = {
    x.strip().lstrip("@").lower()
    for x in ortam("IZINLI_KULLANICI_ADLARI", "balinadex,balinadexhaber,BalinadexDestek").split(",")
    if x.strip()
}

ONEM_ESIGI_EN = int(ortam("ONEM_ESIGI_EN", "6"))           # İngilizce kaynaklar için puan eşiği
ONEM_ESIGI_TR = int(ortam("ONEM_ESIGI_TR", "6"))           # Türkçe kaynaklar için puan eşiği
GUNLUK_MAKS_HABER = int(ortam("GUNLUK_MAKS_HABER", "25"))  # bir günde en fazla normal haber
HABER_ARALIK_DK = int(ortam("HABER_ARALIK_DK", "15"))      # iki normal haber arası en az dakika
KOTA_PAYI = int(ortam("KOTA_PAYI", "3"))                    # günlük sınır güne yayılır; bu kadar önden gidebilir
KRITIK_MAKS_CALISMA = int(ortam("KRITIK_MAKS_CALISMA", "2"))
SON_DAKIKA_PUAN = int(ortam("SON_DAKIKA_PUAN", "18"))      # bu puan ve üstü her zaman kritik
KRITIK_ESIK = int(ortam("KRITIK_ESIK", "6"))               # kritik konularda yeterli puan
MAKS_HABER_YASI_SAAT = float(ortam("MAKS_HABER_YASI_SAAT", "4"))
KONU_BEKLEME_SAAT = float(ortam("KONU_BEKLEME_SAAT", "6"))   # aynı isim/konu tekrar arası
FIYAT_KONU_SAAT = float(ortam("FIYAT_KONU_SAAT", "3"))       # fiyat hareketi haberleri arası
SESSIZ_SAATLER = ortam("SESSIZ_SAATLER", "00:00-07:00")      # bu saatlerde sadece kritik haber (0 = kapalı)

SABAH_SAATI = ortam("SABAH_SAATI", "09:00")
SABAH_MESAJI = ortam("SABAH_MESAJI", "☀️ Günaydın Balinadex ailesi, bol kazançlı bir gün dileriz ❤️🔥\n\n"
                     "📢 @Balinadex kanalımıza katılın\n🛠 Ücretsiz trade araçları için: Balinadex.com")
GECE_SAATI = ortam("GECE_SAATI", "22:00")
GECE_MESAJI = ortam("GECE_MESAJI", "🌙 İyi geceler Balinadex ailesi, yarın görüşmek üzere ❤️\n\n"
                    "📢 @Balinadex kanalımıza katılın\n🛠 Ücretsiz trade araçları için: Balinadex.com")

TR_SAAT = timezone(timedelta(hours=3))      # Türkiye (yaz/kış değişmez)
TARAYICI = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

# (adres, dil) — kaynak adları mesajlarda asla görünmez
KAYNAKLAR = [
    # kripto
    ("https://www.coindesk.com/arc/outboundfeeds/rss/?outputType=xml", "en"),
    ("https://cointelegraph.com/rss", "en"),
    ("https://www.theblock.co/rss.xml", "en"),
    ("https://decrypt.co/feed", "en"),
    # dünya ekonomisi ve piyasalar
    ("https://www.cnbc.com/id/20910258/device/rss/rss.html", "en"),
    ("https://www.cnbc.com/id/100003114/device/rss/rss.html", "en"),
    ("https://feeds.content.dowjones.io/public/rss/mw_topstories", "en"),
    # Türkiye ekonomisi, döviz, altın, borsa
    ("https://www.aa.com.tr/tr/rss/default?cat=ekonomi", "tr"),
    ("https://www.bloomberght.com/rss", "tr"),
    ("https://www.trthaber.com/ekonomi_articles.rss", "tr"),
    ("https://www.ntv.com.tr/ekonomi.rss", "tr"),
    ("https://www.haberturk.com/rss/ekonomi.xml", "tr"),
]

DURUM_DOSYASI = Path(ortam("DURUM_DOSYASI", str(Path(__file__).with_name("durum.json"))))

log = logging.getLogger("haber-kanali")


# ─────────────────────────────── VERİ ───────────────────────────────

@dataclass
class Haber:
    kimlik: str
    baslik: str
    ozet: str
    link: str
    zaman: float | None
    dil: str = "en"
    puan: int = 0


# ─────────────────────────────── TEMİZLİK ───────────────────────────────

LINK_RE = re.compile(
    r"(https?://\S+|www\.\S+|(?:t|telegram)\.me/\S+"
    r"|\b[\w-]+\.(?:com|io|co|org|net|xyz|news|tv)(?:\.tr)?\b(?:/\S*)?)", re.I)
KULLANICI_ADI_RE = re.compile(
    r"(?<![\w.@＠])[@＠]([A-Za-z0-9_]{1,64})(?![A-Za-z0-9_])(?:['’][a-zçğıöşüA-ZÇĞİÖŞÜ]+)?")
POST_SONU_RE = re.compile(r"The post .{0,300}? appeared first on .{0,80}?\.?\s*$", re.I | re.S)
# Haber sitesi / ajans adları (mesajda görünmesin)
KAYNAK_ADI_RE = re.compile(
    r"\b(reuters|bloomberg ht|bloomberght|cnbc|marketwatch|dow jones newswires|coindesk|cointelegraph|"
    r"the block|decrypt|anadolu ajansı|aa muhabiri|trt haber|ntv|habertürk|haberturk|investing\.com)\b", re.I)
BASLIK_ONEK_RE = re.compile(r"^\s*(son dakika|sondakika|flaş|flash|breaking|güncelleme|update)\s*[:|!\-–—]+\s*", re.I)
BASLIK_SONEK_RE = re.compile(r"\s*[|\-–—]\s*(bloomberg ht|ntv|trt haber|habertürk|aa|cnbc|marketwatch)\s*$", re.I)
DEVAMI_RE = re.compile(r"(haberin devamı|devamı için|detaylar haberimizde|tıklayın|read more|continue reading)"
                       r".*$", re.I)


def html_temizle(metin):
    if not metin:
        return ""
    metin = re.sub(r"<[^>]+>", " ", metin)
    metin = html.unescape(metin)
    metin = POST_SONU_RE.sub("", metin)
    metin = DEVAMI_RE.sub("", metin)
    return re.sub(r"\s+", " ", metin).strip()


def baslik_temizle(baslik):
    baslik = BASLIK_ONEK_RE.sub("", baslik or "")
    baslik = BASLIK_SONEK_RE.sub("", baslik)
    return baslik.strip()


def _yabanci_var(cumle):
    if LINK_RE.search(cumle) or KAYNAK_ADI_RE.search(cumle):
        return True
    return any(m.group(1).lower() not in IZINLI_KULLANICI_ADLARI for m in KULLANICI_ADI_RE.finditer(cumle))


def yabanci_isimleri_temizle(metin):
    """Başka kanalların @ isimlerini, linkleri ve haber sitesi adlarını siler."""
    if not metin:
        return ""
    cumleler = re.split(r"(?<=[.!?…])\s+", metin.strip())
    temiz = [c for c in cumleler if not _yabanci_var(c)]
    if temiz and len(temiz) < len(cumleler):
        metin = " ".join(temiz)
    metin = LINK_RE.sub("", metin)
    metin = KULLANICI_ADI_RE.sub(
        lambda m: m.group(0) if m.group(1).lower() in IZINLI_KULLANICI_ADLARI else "", metin
    )
    metin = re.sub(r"\(\s*(via|kaynak|source)?\s*:?\s*\)", "", metin, flags=re.I)
    metin = re.sub(r"\b(via|kaynak|source)\s*:?\s*$", "", metin.strip(), flags=re.I)
    metin = re.sub(r"[ \t]{2,}", " ", metin)
    metin = re.sub(r"\s+([.,;:!?])", r"\1", metin)
    return metin.strip(" -–—|·").strip()


def ilk_cumleler(metin, adet=1, sinir=170):
    cumleler = re.split(r"(?<=[.!?])\s+", metin or "")
    sonuc = " ".join(cumleler[:adet]).strip()
    if len(sonuc) > sinir:
        sonuc = sonuc[:sinir].rsplit(" ", 1)[0] + "…"
    return sonuc


def tr_kucuk(metin):
    return (metin or "").replace("I", "ı").replace("İ", "i").lower()


# ─────────────────────────────── ÖNEM PUANI: İNGİLİZCE ───────────────────────────────

def _desen(kelimeler):
    return [re.compile(r"(?<![a-z0-9])(?:" + k + r")(?![a-z0-9])") for k in kelimeler]


GUCLU = _desen([  # +3
    r"hack(?:s|ed|er|ers)?", r"exploit(?:s|ed)?", r"stolen", r"drain(?:s|ed)?", r"breach(?:es|ed)?",
    r"bankrupt(?:cy)?", r"insolven(?:t|cy)", r"collaps(?:e|es|ed)", r"approv(?:e|es|ed|al)",
    r"reject(?:s|ed)?", r"ban(?:s|ned)?", r"arrest(?:s|ed)?", r"charg(?:ed|es)", r"lawsuits?",
    r"sue(?:s|d)?", r"sec", r"cftc", r"fed", r"fomc", r"federal reserve", r"ecb", r"central bank",
    r"(?:cut|cuts|hike|hikes|raise|raises|holds?) (?:interest )?rates?", r"rate (?:cut|hike)s?",
    r"interest rates?", r"all[- ]time highs?", r"record highs?", r"ath", r"crash(?:es|ed)?",
    r"plung(?:e|es|ed)", r"plummet(?:s|ed)?", r"tumbl(?:e|es|ed)", r"soar(?:s|ed)?",
    r"surg(?:e|es|ed)", r"skyrocket(?:s|ed)?", r"liquidat(?:ion|ions|ed)", r"delist(?:s|ed|ing)?",
    r"halt(?:s|ed)?", r"suspend(?:s|ed)?", r"withdrawals?", r"emergency", r"tariffs?",
    r"executive order", r"strategic (?:bitcoin |crypto )?reserve", r"depeg(?:ged|s)?",
    r"freez(?:e|es)", r"froze(?:n)?", r"blackrock", r"powell", r"trump",
    r"war", r"invasion", r"invades?", r"missiles?", r"airstrikes?", r"attacks?", r"attacked",
    r"explosions?", r"terror(?:ism|ist)?", r"nuclear", r"sanctions?", r"shut(?:s|ting)? down", r"shutdown",
    r"closure", r"clos(?:es|ing) (?:its )?(?:doors|operations)", r"opec\+?", r"default(?:s|ed)?",
    r"cpi", r"inflation", r"ppi", r"pce", r"non-?farm", r"payrolls?", r"jobs report",
    r"unemployment", r"jobless claims", r"gdp", r"recession", r"rate decision", r"downgrad(?:e|es|ed)",
])
ORTA = _desen([  # +2
    r"bitcoin", r"btc", r"ethereum", r"ether", r"eth", r"etfs?", r"binance", r"coinbase",
    r"tether", r"usdt", r"usdc", r"stablecoins?", r"regulat(?:ion|ions|or|ors|ory)", r"solana",
    r"xrp", r"ripple", r"inflows?", r"outflows?", r"whales?", r"billion", r"trillion",
    r"\$\d+(?:\.\d+)?\s?(?:b|bn|t)", r"\$\d{1,3}(?:,\d{3})+", r"\$\d+(?:\.\d+)?\s?k",
    r"s&p 500", r"nasdaq", r"dow", r"wall street", r"oil", r"crude", r"gold", r"treasury yields?",
    r"bond yields?", r"dollar", r"yen", r"china", r"turkey", r"turkish", r"lira",
])
ZAYIF = _desen([  # +1
    r"million", r"price", r"rall(?:y|ies)", r"drop(?:s|ped)?", r"fall(?:s)?", r"fell", r"rise(?:s)?",
    r"jump(?:s|ed)?", r"sink(?:s)?", r"slid(?:e|es)?", r"dump(?:s|ed)?", r"pump(?:s|ed)?",
    r"climb(?:s|ed)?", r"cool(?:s|ed|ing)?", r"stocks?", r"markets?", r"economy", r"economic",
    r"rebound(?:s|ed)?", r"recover(?:s|ed|y)?", r"(?:past|above|below|tops?|breaks?|reclaims?) \$\d",
])
CEZA_BUYUK = _desen([  # -4
    r"opinion", r"sponsored", r"price predictions?", r"predictions?", r"how to", r"guide",
    r"podcasts?", r"newsletter", r"what is", r"explained", r"review", r"interview", r"weekly",
    r"recap", r"this week", r"learn", r"top \d+", r"best", r"quiz", r"press release",
    r"briefing", r"daybook", r"what'?s next", r"here'?s why", r"sports?", r"betting",
    r"prediction markets?", r"week ahead", r"morning", r"cramer", r"stocks making", r"biggest moves",
    r"live updates?", r"personal finance", r"retire(?:ment|es)?", r"credit cards?", r"mortgage",
    r"deals?", r"sale", r"coupon", r"gift", r"holiday shopping", r"watch", r"video", r"things to know",
    r"what to know", r"\d+ things", r"\d+ reasons", r"here'?s what", r"explainer", r"sponsor(?:ed)?",
    r"mansion", r"condo", r"hollywood", r"celebrit(?:y|ies)", r"kanye", r"taylor swift",
])
CEZA_KUCUK = _desen([r"could", r"might", r"analysts?", r"expects?", r"forecasts?", r"predicts?",
                     r"says", r"report(?:s|edly)?"])  # -2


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


# ─────────────────────────────── ÖNEM PUANI: TÜRKÇE ───────────────────────────────
# Türkçede kelimeler ek alır (faiz → faizi, faizini), bu yüzden sadece kelime başı kontrol edilir.

def _tr_desen(kelimeler):
    return [re.compile(r"(?<![a-zçğıöşü0-9])(?:" + k + r")") for k in kelimeler]


TR_GUCLU = _tr_desen([  # +3
    r"merkez bankas", r"tcmb", r"fed\b", r"fed'", r"fomc", r"powell", r"avrupa merkez bankas", r"ecb\b",
    r"politika faiz", r"faiz karar", r"faiz indirim", r"faiz artır", r"faizi (?:sabit|indir|artır|yüksel)",
    r"enflasyon", r"tüfe", r"üfe\b", r"yıllık enflasyon", r"aylık enflasyon", r"gsyh", r"gsyih", r"büyüme (?:rakam|veri|oran)",
    r"işsizlik", r"tarım dışı istihdam", r"rekor", r"tarihi zirve", r"tüm zamanların", r"çöktü", r"çöküş",
    r"çakıldı", r"sert (?:düş|yüksel|geril|sat|yükseliş|düşüş)", r"eridi", r"uçtu", r"iflas", r"konkordato",
    r"savaş", r"saldırı", r"füze", r"işgal", r"bombardıman", r"terör", r"nükleer", r"yaptırım",
    r"hack", r"siber saldırı", r"kapatıldı", r"kapatılıyor", r"askıya al", r"olağanüstü", r"resesyon",
    r"kredi not", r"not (?:artırım|indirim)", r"moody", r"fitch", r"asgari ücret", r"trump",
    r"gümrük vergi", r"ek vergi", r"tarife", r"opec",
])
TR_ORTA = _tr_desen([  # +2
    r"dolar", r"euro\b", r"euro'", r"avro", r"sterlin", r"altın", r"gram altın", r"ons", r"gümüş",
    r"borsa istanbul", r"bist", r"borsa", r"bitcoin", r"btc\b", r"ethereum", r"kripto", r"petrol", r"brent",
    r"tahvil", r"rezerv", r"cari açık", r"dış ticaret açığ", r"hazine", r"milyar", r"trilyon", r"spk\b", r"bddk",
    r"tüik", r"faiz", r"akaryakıt", r"benzin", r"motorin", r"zam\b", r"zamm", r"vergi", r"wall street",
    r"nasdaq", r"s&p", r"dow jones", r"emtia", r"\d+ bin dolar", r"swap", r"kur korumalı", r"etf",
])
TR_ZAYIF = _tr_desen([  # +1
    r"yüksel", r"düş(?!ük)", r"geril", r"arttı", r"artış", r"değer kazan", r"değer kaybet", r"aştı", r"kırdı",
    r"piyasa", r"endeks", r"hisse", r"milyon", r"veri", r"açıklandı", r"toparlan", r"yüzde \d",
])
TR_CEZA_BUYUK = _tr_desen([  # -4
    r"köşe yazı", r"röportaj", r"ziyaret", r"fuar", r"tören", r"ödül", r"kampanya", r"sponsor", r"reklam",
    r"nasıl ", r"nedir", r"rehber", r"burç", r"maç", r"hava durumu", r"tarif", r"hediye", r"çekiliş",
    r"eğitim", r"seminer", r"panel", r"konferans", r"festival", r"sergi", r"anma", r"kutla", r"teşekkür",
    r"fotoğraf", r"video", r"galeri", r"canlı yayın", r"ne zaman", r"ne kadar", r"kaç tl", r"hangi",
    r"listesi", r"işte ", r"kimdir", r"hasat", r"çiftçi", r"üretici", r"kooperatif", r"hibe", r"başvuru",
    r"imza", r"protokol", r"yatırım yaptı", r"istihdam sağla", r"mezun", r"öğrenci",
])
TR_RUTIN = _tr_desen([  # -3: her gün tekrarlanan piyasa haberleri
    r"güne .{0,40}başla", r"günü .{0,40}tamamla", r"haftaya .{0,40}başla", r"haftayı .{0,40}tamamla",
    r"seviyesinde", r"işlem görüyor", r"yatay seyr", r"ilk yarı", r"öğle", r"serbest piyasada",
    r"kapalıçarşı", r"güncel", r"fiyatları bugün", r"canlı", r"piyasalarda bugün", r"güne nasıl",
    r"gün ortası", r"yükselişle başla", r"düşüşle başla", r"kapanış", r"açılış", r"son durum",
    r"bugün ne kadar", r"fiyatları …", r"\d+ (?:ocak|şubat|mart|nisan|mayıs|haziran|temmuz|ağustos|eylül|ekim|kasım|aralık) \d{4}",
])
TR_CEZA_KUCUK = _tr_desen([r"olabilir", r"bekleniyor", r"beklenti", r"analist", r"değerlendir",
                          r"açıklama yaptı", r"konuştu", r"yorumla", r"planlıyor", r"hazırlanıyor",
                          # piyasaları az etkileyen başka ülke iç haberleri
                          r"^(?:almanya|fransa|ingiltere|italya|ispanya|japonya|güney kore|hindistan|kanada|"
                          r"avustralya|brezilya|meksika|arjantin|polonya|hollanda|belçika|isveç|norveç|yunanistan|"
                          r"avusturya|isviçre|rusya|ukrayna|macaristan|romanya|bulgaristan|endonezya|pakistan|"
                          r"güney afrika|nijerya|kenya|vietnam|tayland|filipinler|malezya|şili|kolombiya|peru|"
                          r"portekiz|irlanda|danimarka|finlandiya|çekya|yeni zelanda|singapur|tayvan|"
                          r"mısır|suudi arabistan|iran|irak|azerbaycan|kazakistan|özbekistan)\w*['’]?\w* "])  # -2


def tr_kelime_puani(metin, cezali=True):
    m = tr_kucuk(metin)
    puan = sum(3 for d in TR_GUCLU if d.search(m))
    puan += sum(2 for d in TR_ORTA if d.search(m))
    puan += sum(1 for d in TR_ZAYIF if d.search(m))
    if cezali:
        puan -= sum(4 for d in TR_CEZA_BUYUK if d.search(m))
        puan -= sum(3 for d in TR_RUTIN if d.search(m))
        puan -= sum(2 for d in TR_CEZA_KUCUK if d.search(m))
        if "?" in m:
            puan -= 2
    return puan


def onem_puani(haber):
    if haber.dil == "tr":
        return tr_kelime_puani(haber.baslik) + min(3, tr_kelime_puani(haber.ozet, cezali=False) // 2)
    return kelime_puani(haber.baslik) + min(3, kelime_puani(haber.ozet, cezali=False) // 2)


def esik(haber):
    return ONEM_ESIGI_TR if haber.dil == "tr" else ONEM_ESIGI_EN


# ─────────────────────────────── KRİTİK HABER ───────────────────────────────

KRITIK_RE = re.compile(
    r"\b(bankrupt(?:cy)?|insolven(?:t|cy)|"
    r"collaps(?:e|es|ed)|shut(?:s|ting)? down|shutdown|closure|(?:halts?|suspends?|freez(?:e|es)|pauses?) withdrawals|"
    r"depeg(?:ged|s)?|(?<!trade )(?<!price )(?<!tariff )(?<!currency )war|invasion|invades?|airstrikes?|"
    r"(?:missile|drone|rocket|terror(?:ist)?) (?:strikes?|attacks?)|(?:fires?|fired|launch(?:es|ed)?) missiles?|"
    r"missiles? (?:hit|hits|strike|struck)|attack(?:s|ed)? on|explosions?|nuclear (?:strike|attack|test)|"
    r"(?:new|sweeping|imposes?) sanctions|emergency|cpi|inflation (?:data|report|rate|rises|falls|cools|jumps|eases)|"
    r"non-?farm|payrolls|jobs report|unemployment rate|rate (?:cut|hike|decision)|"
    r"(?:cuts|hikes|holds|raises|lowers) (?:interest )?rates|fomc)\b", re.I)
KRITIK_TR_RE = re.compile(
    r"(?<![a-zçğıöşü])(politika faiz|faiz karar|faiz indirim|faiz artır|faizi (?:sabit|indir|artır)|"
    r"yıllık enflasyon|aylık enflasyon|enflasyon (?:rakam|veri|oran)|tüfe|tarım dışı istihdam|"
    r"(?<!ticaret )(?<!kur )(?<!fiyat )savaş|füzeli|füze saldırı|hava saldırı|terör saldırı|saldırı düzenle|"
    r"işgal|bombardıman|terör saldırı|nükleer (?:saldırı|test)|iflas|konkordato|çöktü|çöküş|kapatıldı|"
    r"askıya al|olağanüstü)")


# Hack/siber saldırı sadece kripto, borsa veya banka ile ilgiliyse son dakika sayılır
HACK_RE = re.compile(r"(?<![a-zçğıöşü])(hack|exploit|stolen|drain|breach|siber saldırı|siber saldırıya|çalındı)")
KRIPTO_BAGLAM_RE = re.compile(r"(?<![a-zçğıöşü])(crypto|bitcoin|btc|ether|eth\b|exchange|defi|protocol|token|wallet|"
                              r"bridge|stablecoin|binance|coinbase|bybit|okx|kripto|borsa|banka|cüzdan)")


def kritik_mi(haber):
    if haber.puan >= SON_DAKIKA_PUAN:
        return True
    if haber.puan < KRITIK_ESIK:
        return False
    metin = tr_kucuk(haber.baslik)
    if HACK_RE.search(metin) and KRIPTO_BAGLAM_RE.search(metin):
        return True
    if haber.dil == "tr":
        return bool(KRITIK_TR_RE.search(metin))
    return bool(KRITIK_RE.search(haber.baslik))


# ─────────────────────────────── TEKRAR KONTROLÜ ───────────────────────────────

DOLGU = set("the a an to of in on for as and at by with after from is are its it this that over amid "
            "into than new says said will be has have was were".split())
ES_ANLAMLI = {"btc": "bitcoin", "eth": "ethereum", "ether": "ethereum", "sol": "solana"}
TR_DOLGU = set("ve ile bir bu şu için de da mi mı en çok daha olarak oldu etti eden olan gibi kadar sonra önce "
               "yeni son göre ise ama ancak hem her tüm diye the of".split())


def kelimeler(baslik):
    """İngilizce başlığın anahtar kelimeleri."""
    ham = re.findall(r"[a-z0-9$]+", baslik.lower())
    return sorted({ES_ANLAMLI.get(k, k) for k in ham if k not in DOLGU and len(k) > 1})


def kokler(baslik):
    """Türkçe başlığın kelime kökleri (ilk 5 harf) — farklı kaynaktan aynı haberi yakalamak için."""
    ham = re.findall(r"[a-zçğıöşü0-9]+", tr_kucuk(baslik))
    return sorted({k[:5] for k in ham if k not in TR_DOLGU and len(k) > 1})


def benzer_mi(a, b, esik_=0.5):
    a, b = set(a), set(b)
    if not a or not b:
        return False
    ortak = len(a & b)
    return ortak / len(a | b) >= esik_ or (ortak >= 4 and ortak / min(len(a), len(b)) >= 0.6)


FIYAT_HAREKETI_RE = re.compile(
    r"\b(bitcoin|btc|ether|eth|crypto market|kripto)\b.*\b(falls?|fell|drops?|slides?|slumps?|tumbles?|plunges?|"
    r"sinks?|rises?|jumps?|surges?|rall(?:y|ies)|climbs?|soars?|below|above|lowest|highest|crash(?:es)?|"
    r"rebounds?|recovers?)\b|\b(falls?|drops?|slides?|tumbles?|plunges?|sinks?|rises?|jumps?|surges?|"
    r"below|above)\b.*\b(bitcoin|btc|ether|eth)\b", re.I)
TR_FIYAT_RE = re.compile(
    r"(?<![a-zçğıöşü])(dolar|euro|avro|altın|gram altın|ons|borsa|bist|bitcoin|kripto|gümüş)"
    r".*(?<![a-zçğıöşü])(yüksel|düş|geril|art|azal|aştı|kırdı|başla|tamamla|seviye|rekor|kayb|kazan)")
VARLIK_DOLGU = {"bitcoin", "btc", "ether", "eth", "ethereum", "crypto", "cryptocurrency", "bitcoin's", "us", "u.s.",
                "the", "a", "an", "as", "in", "on", "after", "amid", "with", "for", "new", "why", "how", "what", "this",
                "these", "here's", "etf", "etfs", "first", "record", "price", "market", "markets", "will", "says",
                "here", "breaking", "morning", "briefing", "exclusive", "analysis", "opinion", "update", "live",
                "report", "watch", "is", "are", "it", "its", "to", "of", "and", "or", "by", "from", "at", "january",
                "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
                "december", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "stocks",
                "stock", "dow", "oil", "gold", "dollar"}
GENEL_VARLIK = {"sec", "cftc", "fed", "fomc", "trump", "white house", "congress", "senate", "treasury", "nasdaq",
                "wall street", "asia", "europe", "china", "japan", "korea", "türkiye", "abd", "ab", "çin", "rusya",
                "avrupa", "dolar", "euro", "borsa", "altın", "tl", "bist", "borsa istanbul", "tcmb",
                "merkez bankası", "bitcoin", "kripto", "s&p", "son", "dakika"}


FIYAT_GRUBU = {"dolar": "doviz", "euro": "doviz", "avro": "doviz", "altın": "altin", "gram altın": "altin",
               "ons": "altin", "gümüş": "altin", "borsa": "borsa", "bist": "borsa", "bitcoin": "kripto",
               "kripto": "kripto"}


def fiyat_grubu(haber):
    """Fiyat hareketi haberiyse hangi piyasa olduğu (kripto/doviz/altin/borsa), değilse boş."""
    if haber.dil == "tr":
        m = TR_FIYAT_RE.search(tr_kucuk(haber.baslik))
        return FIYAT_GRUBU.get(m.group(1), "diger") if m else ""
    return "kripto" if FIYAT_HAREKETI_RE.search(haber.baslik or "") else ""


def varliklar(haber):
    """Başlıktaki özel isimler (BlackRock, Merkez Bankası...)."""
    if haber.dil == "tr":
        parcalar = re.findall(r"[A-Za-zÇĞİÖŞÜçğıöşü][\wÇĞİÖŞÜçğıöşü.&]*", re.sub(r"['’]\w+", "", haber.baslik))
        sonuc, grup = set(), []
        for i, k in enumerate(parcalar + ["."]):
            buyuk = k[:1].isupper() and len(k) > 1 and (i > 0 or k.isupper())
            if buyuk:
                grup.append(tr_kucuk(k))
            else:
                if grup:
                    sonuc.add(" ".join(grup))
                grup = []
        return sorted(v for v in sonuc if v not in GENEL_VARLIK)
    kelimeler_ = re.findall(r"(?<![\w$])[A-Za-z][\w'.&-]*", haber.baslik or "")
    sonuc, grup = set(), []
    for k in kelimeler_ + ["."]:
        if k[:1].isupper() and k.lower() not in VARLIK_DOLGU and len(k) > 1:
            grup.append(k.lower())
        else:
            if grup:
                sonuc.add(" ".join(grup))
            grup = []
    return sorted(v for v in sonuc if v not in GENEL_VARLIK)


# ─────────────────────────────── DURUM DOSYASI ───────────────────────────────

def durum_yukle():
    veri = {}
    if DURUM_DOSYASI.exists():
        try:
            veri = json.loads(DURUM_DOSYASI.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            log.warning("durum.json okunamadı, sıfırdan başlanıyor.")
    veri.setdefault("baslatildi", False)
    veri.setdefault("gorulen", {})
    veri.setdefault("gonderilenler", [])
    return veri


def durum_kaydet(durum):
    simdi = time.time()
    durum["gorulen"] = {k: v for k, v in durum["gorulen"].items() if simdi - v < 4 * 86400}
    durum["gonderilenler"] = [g for g in durum["gonderilenler"] if simdi - g["zaman"] < 3 * 86400][-300:]
    DURUM_DOSYASI.write_text(json.dumps(durum, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


# ─────────────────────────────── HABER ÇEKME ───────────────────────────────

def haberleri_cek():
    haberler, gorulen_kimlik, sayac = [], set(), {}
    for url, dil in KAYNAKLAR:
        alan = url.split("/")[2]
        try:
            yanit = requests.get(url, headers={"User-Agent": TARAYICI,
                                               "Accept": "application/rss+xml, application/xml, text/xml, */*"},
                                 timeout=20)
            yanit.raise_for_status()
            akis = feedparser.parse(yanit.content)
        except Exception as hata:  # noqa: BLE001
            log.warning("Kaynak okunamadı: %s (%s)", alan, str(hata)[:120])
            sayac[alan] = "HATA"
            continue
        adet = 0
        for g in akis.entries[:40]:
            baslik = baslik_temizle(html_temizle(g.get("title", "")))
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
            haberler.append(Haber(kimlik, baslik, ozet, link, zaman, dil))
            adet += 1
        sayac[alan] = adet
    log.info("Kaynaklar: %s", ", ".join(f"{k}={v}" for k, v in sayac.items()))
    log.info("%d haber okundu.", len(haberler))
    return haberler


# ─────────────────────────────── ÇEVİRİ ───────────────────────────────

CEVIRI_DURUMU = {"google_kapali": False}


def tam_sayi(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return 0


def _google_cevir(metin):
    from deep_translator import GoogleTranslator
    return GoogleTranslator(source="en", target="tr").translate(metin[:4500])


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
    """Önce Google, olmazsa MyMemory. İkisi de olmazsa None (İngilizce haber gönderilmez)."""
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
                CEVIRI_DURUMU["google_kapali"] = True
    try:
        return _mymemory_cevir(metin)
    except Exception as hata:  # noqa: BLE001
        log.warning("Yedek çeviri de olmadı: %s", str(hata)[:160])
        return None


def turkce_metin(haber):
    """(başlık, özet) Türkçe. Çeviri olmazsa None."""
    ozet_ham = ilk_cumleler(yabanci_isimleri_temizle(haber.ozet), 1, 170)
    if haber.dil == "tr":
        # özet başlığı tekrar ediyorsa gösterme
        if ozet_ham and benzer_mi(kokler(ozet_ham), kokler(haber.baslik), 0.45):
            ozet_ham = ""
        return haber.baslik, ozet_ham
    if ozet_ham and benzer_mi(kelimeler(ozet_ham), kelimeler(haber.baslik), 0.4):
        ozet_ham = ""   # özet başlığı tekrar ediyor
    baslik = ucretsiz_cevir(yabanci_isimleri_temizle(haber.baslik))
    if not baslik:
        return None
    ozet = ucretsiz_cevir(ozet_ham) if ozet_ham else ""
    return baslik, (ozet or "")


# ─────────────────────────────── MESAJ ───────────────────────────────

def yazi(metin):
    return html.escape(metin, quote=False)


def linkli_yazi(metin):
    """Sabah/gece mesajları için: güvenli metin + çıplak alan adlarını (Balinadex.com) tıklanır link yapar."""
    return re.sub(r"(?<![\w@/.])([A-Za-z0-9-]+\.(?:com|net|org|io)(?:\.tr)?)(?![\w/])",
                  lambda m: f'<a href="https://{m.group(1).lower()}">{m.group(1)}</a>', yazi(metin))


KATEGORILER = [
    (re.compile(r"(?<![a-zçğıöşü])(bitcoin|btc|ethereum|ether|kripto|crypto|stablecoin|solana|xrp|binance|"
                r"coinbase|token|blockchain|altcoin|tether|defi)"), "🪙"),
    (re.compile(r"(?<![a-zçğıöşü])(tcmb|türkiye|turkey|turkish|bist|borsa istanbul|tüik|dolar/tl|tl\b|lira|"
                r"asgari ücret|hazine ve maliye|şimşek|karahan)"), "🇹🇷"),
    (re.compile(r"(?<![a-zçğıöşü])(altın|gold|gümüş|silver)"), "🥇"),
    (re.compile(r"(?<![a-zçğıöşü])(petrol|brent|oil\b|crude|opec|doğal gaz|natural gas)"), "🛢"),
    (re.compile(r"(?<![a-zçğıöşü])(fed\b|fed'|powell|abd\b|wall street|nasdaq|s&p|dow\b|trump|beyaz saray|"
                r"amerika)"), "🇺🇸"),
]


def kategori_emoji(haber, baslik_tr):
    metin = tr_kucuk(baslik_tr + " " + haber.baslik)
    for desen, emoji in KATEGORILER:
        if desen.search(metin):
            return emoji
    return "📰"


def mesaj_olustur(haber, baslik, ozet, son_dakika, test=False):
    baslik = yabanci_isimleri_temizle(baslik)
    ozet = yabanci_isimleri_temizle(ozet)
    satirlar = []
    if test:
        satirlar.append("🧪 <i>TEST MESAJI</i>")
    if son_dakika:
        satirlar += ["🚨 <b>SON DAKİKA</b>", f"<b>{yazi(baslik)}</b>"]
    else:
        satirlar.append(f"{kategori_emoji(haber, baslik)} <b>{yazi(baslik)}</b>")
    if ozet:
        satirlar += ["", yazi(ozet)]
    if IMZA:
        satirlar += ["", yazi(IMZA)]
    return "\n".join(satirlar)


# ─────────────────────────────── TELEGRAM ───────────────────────────────

KANAL_HATALARI = []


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


def kanala_gonder(metin, kuru=False):
    return telegram_gonder(TELEGRAM_KANAL, metin, kuru)


def kisisel_gonder(metin, kuru=False):
    if TELEGRAM_CHAT_ID:
        return telegram_gonder(TELEGRAM_CHAT_ID, metin, kuru)
    log.info("TELEGRAM_CHAT_ID yok, kişisel mesaj atlanıyor: %s", metin.splitlines()[0])
    return False


def kanal_ipucu(aciklama):
    a = (aciklama or "").lower()
    if "not found" in a:
        return ("Telegram bu kanalı bulamıyor. Kanalın kullanıcı adı doğru mu (@balinadexhaber) ve bot kanala "
                "eklenmiş mi kontrol et.")
    if "rights" in a or "forbidden" in a or "not a member" in a or "admin" in a:
        return ("Bot haber kanalında yönetici değil ya da mesaj gönderme izni kapalı. Kanal → Yöneticiler → "
                "Yönetici ekle → botu seç → 'Mesaj gönderme' iznini aç.")
    return "Haber kanalının ayarlarını kontrol et."


def kanal_kontrol():
    """Kanala mesaj atmadan, botun haber kanalına yazıp yazamayacağını Telegram'a sorar."""
    taban = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/"
    try:
        ben = requests.get(taban + "getMe", timeout=20).json()["result"]
        sohbet = requests.get(taban + "getChat", params={"chat_id": TELEGRAM_KANAL}, timeout=20).json()
        if not sohbet.get("ok"):
            return (f"❌ <b>Haber kanalı kontrolü:</b> {yazi(TELEGRAM_KANAL)} bulunamadı "
                    f"(Telegram: {yazi(sohbet.get('description', '?'))}).\n{yazi(kanal_ipucu('not found'))}")
        bilgi = sohbet["result"]
        ad = bilgi.get("title") or bilgi.get("username") or TELEGRAM_KANAL
        uye = requests.get(taban + "getChatMember", params={"chat_id": TELEGRAM_KANAL, "user_id": ben["id"]},
                           timeout=20).json()
        durum = (uye.get("result") or {}).get("status")
        if durum != "administrator":
            return (f"❌ <b>Haber kanalı kontrolü:</b> @{yazi(ben.get('username', 'bot'))} \"{yazi(ad)}\" "
                    f"kanalında yönetici değil.\n{yazi(kanal_ipucu('rights'))}")
        if bilgi.get("type") == "channel" and not uye["result"].get("can_post_messages"):
            return (f"❌ <b>Haber kanalı kontrolü:</b> Bot \"{yazi(ad)}\" kanalında yönetici ama "
                    "'Mesaj gönderme' izni kapalı. Kanal → Yöneticiler → botu seç → izni aç.")
        return f"✅ <b>Haber kanalı kontrolü:</b> Bot \"{yazi(ad)}\" kanalına mesaj atabiliyor."
    except Exception as hata:  # noqa: BLE001
        return f"⚠️ <b>Haber kanalı kontrolü yapılamadı:</b> {yazi(str(hata).replace(TELEGRAM_BOT_TOKEN or '-', '***'))}"


def kanal_hata_bildirimi(durum, kuru=False):
    """Kanala gönderim başarısızsa sana günde bir kez sebebini yazar."""
    bugun = datetime.now(TR_SAAT).strftime("%Y-%m-%d")
    if not KANAL_HATALARI or durum.get("kanal_hata_tarih") == bugun:
        return
    son = KANAL_HATALARI[-1]
    if kisisel_gonder(f"⚠️ <b>Haber kanalına mesaj gönderilemedi</b>\nTelegram: {yazi(son)}\n\n"
                      f"{yazi(kanal_ipucu(son))}", kuru):
        durum["kanal_hata_tarih"] = bugun


# ─────────────────────────────── SABAH / GECE MESAJI ───────────────────────────────

def _saat(metin):
    try:
        sa, dk = (int(x) for x in metin.split(":"))
        return sa, dk
    except ValueError:
        return None


def gunluk_mesaj(durum, anahtar, saat, metin, kuru=False, simdi_tr=None):
    """Belirtilen saatten itibaren 3 saat içinde, günde bir kez kanala mesaj atar."""
    if not metin or saat in ("", "0"):
        return 0
    sd = _saat(saat)
    if not sd:
        return 0
    simdi_tr = simdi_tr or datetime.now(TR_SAAT)
    bugun = simdi_tr.strftime("%Y-%m-%d")
    baslangic = simdi_tr.replace(hour=sd[0], minute=sd[1], second=0, microsecond=0)
    if durum.get(anahtar) == bugun or not (baslangic <= simdi_tr < baslangic + timedelta(hours=3)):
        return 0
    if kanala_gonder(linkli_yazi(metin), kuru):
        durum[anahtar] = bugun
        return 1
    return 0


def sessiz_mi(simdi_tr):
    if SESSIZ_SAATLER in ("", "0"):
        return False
    try:
        bas, son = (_saat(x.strip()) for x in SESSIZ_SAATLER.split("-"))
        an = simdi_tr.hour * 60 + simdi_tr.minute
        b, s = bas[0] * 60 + bas[1], son[0] * 60 + son[1]
    except (TypeError, ValueError):
        return False
    return b <= an < s if b <= s else (an >= b or an < s)


def gunluk_kota(simdi_tr):
    """Günlük sınırı güne yayar: şu saate kadar en fazla kaç normal haber gitmiş olabilir."""
    bas_dk, son_dk = 0, 24 * 60
    if SESSIZ_SAATLER not in ("", "0"):
        try:
            sessiz_bas, sessiz_son = (_saat(x.strip()) for x in SESSIZ_SAATLER.split("-"))
            if sessiz_bas[0] * 60 + sessiz_bas[1] <= sessiz_son[0] * 60 + sessiz_son[1]:
                bas_dk = sessiz_son[0] * 60 + sessiz_son[1]   # sessiz saatler bitince gün başlar
                son_dk = (sessiz_bas[0] * 60 + sessiz_bas[1]) or 24 * 60
        except (TypeError, ValueError):
            pass
    an = simdi_tr.hour * 60 + simdi_tr.minute
    oran = min(1.0, max(0.0, (an - bas_dk) / max(1, son_dk - bas_dk)))
    return min(GUNLUK_MAKS_HABER, int(GUNLUK_MAKS_HABER * oran) + KOTA_PAYI)


# ─────────────────────────────── ANA AKIŞ ───────────────────────────────

def adaylari_sirala(haberler):
    return sorted(haberler, key=lambda h: (not kritik_mi(h), -h.puan, -(h.zaman or 0)))


def test_calistir(haberler, durum, kuru=False):
    simdi = time.time()
    guncel = [h for h in haberler if not h.zaman or simdi - h.zaman < 24 * 3600] or haberler
    for dil in ("tr", "en"):
        secenek = [h for h in guncel if h.dil == dil]
        if not secenek:
            continue
        en_iyi = max(secenek, key=lambda h: h.puan)
        metin = turkce_metin(en_iyi)
        if metin:
            kisisel_gonder(mesaj_olustur(en_iyi, metin[0], metin[1], kritik_mi(en_iyi), test=True), kuru)
    if not guncel:
        kisisel_gonder("🧪 Haber botu çalışıyor ama şu an haber kaynaklarına ulaşılamadı.", kuru)
    kisisel_gonder(f"🧪 <i>TEST MESAJI — sabah {yazi(SABAH_SAATI)}</i>\n" + linkli_yazi(SABAH_MESAJI), kuru)
    kisisel_gonder(f"🧪 <i>TEST MESAJI — gece {yazi(GECE_SAATI)}</i>\n" + linkli_yazi(GECE_MESAJI), kuru)
    if not kuru:
        kisisel_gonder(kanal_kontrol())


def calistir(kuru=False, test=False):
    durum = durum_yukle()
    haberler = haberleri_cek()
    simdi = time.time()
    for h in haberler:
        h.puan = onem_puani(h)

    if test:
        test_calistir(haberler, durum, kuru)
        return

    if kuru:   # ayar yaparken: son 6 saatin haberleri ve puanları
        son6 = sorted((h for h in haberler if h.zaman and simdi - h.zaman < 6 * 3600), key=lambda h: -h.puan)
        for h in son6[:70]:
            log.info("  puan [%s %3d%s] %s", h.dil, h.puan, " K" if kritik_mi(h) else "", h.baslik[:120])

    if not durum["baslatildi"]:
        # İlk çalışma: 1 saatten eski haberlerle kanalı doldurma
        for h in haberler:
            if not h.zaman or simdi - h.zaman > 3600:
                durum["gorulen"][h.kimlik] = simdi
        durum["baslatildi"] = True
        log.info("İlk çalışma: eski haberler görüldü sayıldı.")

    adaylar = []
    for h in haberler:
        if h.kimlik in durum["gorulen"]:
            continue
        if h.zaman and simdi - h.zaman > MAKS_HABER_YASI_SAAT * 3600:
            durum["gorulen"][h.kimlik] = simdi
            continue
        if h.puan < esik(h) and not kritik_mi(h):
            durum["gorulen"][h.kimlik] = simdi   # önemsiz
            continue
        adaylar.append(h)
    adaylar = adaylari_sirala(adaylar)
    log.info("%d aday haber var.", len(adaylar))
    for h in adaylar[:12]:
        log.info("  aday [%s %d%s] %s", h.dil, h.puan, " KRİTİK" if kritik_mi(h) else "", h.baslik[:110])

    simdi_tr = datetime.now(TR_SAAT)
    if durum.get("kanal_hata") and not kuru:
        # Son seferde kanala yazılamadı: bot hâlâ yönetici değilse çeviri harcamadan bekle
        sonuc = kanal_kontrol()
        if not sonuc.startswith("✅"):
            log.warning("Haber kanalına hâlâ yazılamıyor, bu tur atlandı: %s", re.sub(r"<[^>]+>", "", sonuc)[:200])
            KANAL_HATALARI.append(re.sub(r"<[^>]+>", "", sonuc))
            kanal_hata_bildirimi(durum, kuru)
            durum_kaydet(durum)
            return
        durum.pop("kanal_hata", None)
        log.info("Haber kanalına erişim tamam.")
    sessiz = sessiz_mi(simdi_tr)
    bugun_bas = simdi_tr.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    bugunku_normal = [g for g in durum["gonderilenler"] if g["zaman"] >= bugun_bas and not g.get("kritik")]
    son_gonderim = max((g["zaman"] for g in durum["gonderilenler"] if not g.get("kritik")), default=0)
    yakin = [g for g in durum["gonderilenler"] if simdi - g["zaman"] < 36 * 3600]

    gonderilen = kritik_adet = normal_adet = 0
    for h in adaylar:
        kritik = kritik_mi(h)
        if kritik:
            if kritik_adet >= KRITIK_MAKS_CALISMA:
                continue
        else:
            if normal_adet >= 1 or sessiz or len(bugunku_normal) >= gunluk_kota(simdi_tr):
                continue   # sonraki çalışmada tekrar değerlendirilir
            if simdi - son_gonderim < HABER_ARALIK_DK * 60:
                continue

        kel = kelimeler(h.baslik) if h.dil == "en" else []
        varlik = varliklar(h)
        fiyat = fiyat_grubu(h)
        neden = None
        if kel and any(benzer_mi(kel, x.get("kelimeler", [])) for x in yakin):
            neden = "benzer haber"
        elif not kritik and fiyat and any(x.get("fiyat_grubu") == fiyat
                                          and simdi - x["zaman"] < FIYAT_KONU_SAAT * 3600 for x in yakin):
            neden = "yakın zamanda fiyat hareketi haberi var"
        elif varlik and any(set(varlik) & set(x.get("varliklar", [])) for x in yakin
                            if simdi - x["zaman"] < (3 if kritik else KONU_BEKLEME_SAAT) * 3600):
            neden = "aynı konu yakın zamanda işlendi"
        if neden:
            durum["gorulen"][h.kimlik] = simdi
            log.info("Atlandı (%s): %s", neden, h.baslik[:110])
            continue

        if KANAL_HATALARI:
            break   # kanala yazılamıyor; çeviri harcama
        metin = turkce_metin(h)
        if not metin:
            log.info("Çeviri olmadı, sonra denenecek: %s", h.baslik[:110])
            continue
        baslik_tr, ozet_tr = metin
        kok = kokler(baslik_tr)
        if any(benzer_mi(kok, x.get("kokler", [])) for x in yakin):
            durum["gorulen"][h.kimlik] = simdi
            log.info("Atlandı (Türkçesi benzer): %s", baslik_tr[:110])
            continue

        if kanala_gonder(mesaj_olustur(h, baslik_tr, ozet_tr, kritik), kuru):
            durum["gorulen"][h.kimlik] = simdi
            kayit = {"zaman": simdi, "kelimeler": kel, "kokler": kok, "varliklar": varlik, "fiyat_grubu": fiyat,
                     "puan": h.puan, "dil": h.dil, "kritik": kritik, "baslik": baslik_tr}
            durum["gonderilenler"].append(kayit)
            yakin.append(kayit)
            gonderilen += 1
            if kritik:
                kritik_adet += 1
            else:
                normal_adet += 1
                bugunku_normal.append(kayit)
                son_gonderim = simdi
            time.sleep(0 if kuru else 1.5)

    sabah = gunluk_mesaj(durum, "sabah_tarih", SABAH_SAATI, SABAH_MESAJI, kuru, simdi_tr)
    gece = gunluk_mesaj(durum, "gece_tarih", GECE_SAATI, GECE_MESAJI, kuru, simdi_tr)
    if KANAL_HATALARI:
        durum["kanal_hata"] = simdi
    kanal_hata_bildirimi(durum, kuru)
    durum_kaydet(durum)
    log.info("Bitti: %d haber (%d kritik), %d sabah, %d gece mesajı. Bugün toplam normal haber: %d%s",
             gonderilen, kritik_adet, sabah, gece, len(bugunku_normal), " (sessiz saatler)" if sessiz else "")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="BalinaDex Haber Kanalı Botu")
    ap.add_argument("--kuru", action="store_true", help="göndermeden ekrana yaz")
    ap.add_argument("--test", action="store_true", help="sana deneme mesajları gönder")
    a = ap.parse_args()
    test = a.test or ortam("CALISMA_MODU").lower() == "test"
    if not a.kuru and not TELEGRAM_BOT_TOKEN:
        log.error("TELEGRAM_BOT_TOKEN eksik.")
        sys.exit(1)
    calistir(kuru=a.kuru, test=test)


if __name__ == "__main__":
    main()
