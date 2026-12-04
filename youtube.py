# -*- coding: utf-8 -*-
"""
YouTube yeni video takibi
=========================
Kanalın video listesini (RSS) okur; yeni video veya Shorts yüklenince
Telegram'a duyurulacak mesajı hazırlar. Başlıktaki hashtag'ler silinir.
"""

import html
import logging
import re
import time

import feedparser
import requests

log = logging.getLogger("haber-bot")

TARAYICI = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9"}


def kanal_id_bul(kanal):
    """'@BalinaDex' gibi kullanıcı adından kanal kimliğini (UC...) bulur."""
    if re.fullmatch(r"UC[\w-]{22}", kanal):
        return kanal
    adres = f"https://www.youtube.com/{kanal if kanal.startswith('@') else '@' + kanal}"
    yanit = requests.get(adres, headers=TARAYICI, timeout=20)
    yanit.raise_for_status()
    bulunan = re.findall(r'"(?:externalId|channelId)":"(UC[\w-]{22})"', yanit.text)
    bulunan += re.findall(r"youtube\.com/channel/(UC[\w-]{22})", yanit.text)
    if not bulunan:
        raise ValueError("kanal kimliği bulunamadı")
    return bulunan[0]


def baslik_temizle(baslik):
    b = html.unescape(baslik or "")
    b = re.sub(r"#[^\s#]+", "", b)                       # hashtag'ler
    b = re.sub(r"(?<![\w.@])@[A-Za-z0-9_.]+", "", b)     # @ isimleri
    b = re.sub(r"https?://\S+", "", b)
    b = re.sub(r"\s{2,}", " ", b).strip(" -|·")
    return b.strip()


def videolar(kanal_id):
    yanit = requests.get("https://www.youtube.com/feeds/videos.xml", params={"channel_id": kanal_id},
                         headers=TARAYICI, timeout=20)
    yanit.raise_for_status()
    akis = feedparser.parse(yanit.content)
    sonuc = []
    for g in akis.entries:
        vid = g.get("yt_videoid") or g.get("id", "").split(":")[-1]
        if not vid:
            continue
        link = g.get("link") or f"https://www.youtube.com/watch?v={vid}"
        sonuc.append({"id": vid, "baslik": baslik_temizle(g.get("title", "")), "link": link,
                      "shorts": "/shorts/" in link})
    return sonuc


def mesaj(video, imza="", test=False):
    satirlar = ["🧪 <i>TEST MESAJI</i>"] if test else []
    satirlar.append("🎬 <b>Yeni Shorts yayında!</b>" if video["shorts"] else "🎬 <b>Yeni video yayında!</b>")
    if video["baslik"]:
        satirlar += ["", html.escape(video["baslik"], quote=False)]
    satirlar += ["", f"▶️ İzle: {html.escape(video['link'], quote=False)}"]
    if imza:
        satirlar += ["", html.escape(imza, quote=False)]
    return "\n".join(satirlar)


def yeni_videolar(durum, kanal):
    """Gönderilecek (video, işaretle) listesi. İlk çalışmada mevcut videoları kaydeder, mesaj üretmez."""
    kayit = durum.setdefault("youtube", {})
    if kayit.get("kanal") != kanal:
        kayit.clear()
        kayit["kanal"] = kanal
    try:
        if not kayit.get("kanal_id"):
            kayit["kanal_id"] = kanal_id_bul(kanal)
        liste = videolar(kayit["kanal_id"])
    except Exception as hata:  # noqa: BLE001
        log.warning("YouTube okunamadı (%s): %s", kanal, str(hata)[:150])
        return []
    gorulen = kayit.setdefault("gorulen", {})
    if not kayit.get("baslatildi"):
        for v in liste:
            gorulen[v["id"]] = time.time()
        kayit["baslatildi"] = True
        return []
    yeniler = [v for v in liste if v["id"] not in gorulen]
    # en eski yeni video önce
    yeniler.reverse()
    # 60 günden eski kayıtları temizle
    for k in [k for k, t in gorulen.items() if time.time() - t > 60 * 86400 and k not in {v["id"] for v in liste}]:
        del gorulen[k]
    return [(v, lambda i=v["id"]: gorulen.__setitem__(i, time.time())) for v in yeniler[:3]]
