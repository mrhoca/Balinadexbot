# BalinaDex Haber Kanalı Botu (@balinadexhaber)

Ana BalinaDex botundan **tamamen ayrı** çalışır. BalinaDex kanalına hiçbir şey göndermez, ana botun dosyalarını kullanmaz.

## Ne yapar?

| Özellik | Açıklama |
|---|---|
| 📰 Haberler | Kripto, dünya ekonomisi, Türkiye ekonomisi, döviz, altın ve borsa haberleri. Türkçe kaynaklar olduğu gibi, İngilizce kaynaklar Türkçeye çevrilerek gider. |
| 🚨 Son dakika | Faiz kararı, enflasyon verisi, savaş/saldırı, hack, iflas gibi haberler beklemeden gider. |
| ⏱ Düzen | Günde en fazla 25 haber, güne yayılarak gider (iki haber arası en az 15 dk). 00:00–07:00 arası sadece son dakika. |
| ☀️ 09:00 | Günaydın + BalinaDex davet mesajı |
| 🌙 22:00 | İyi geceler + BalinaDex davet mesajı |

Mesajlarda başka kanalların @ isimleri, linkleri veya haber sitesi adları görünmez.

## Kurulum

Tek şart: **@balinadexbot** botu @balinadexhaber kanalında **yönetici** olmalı ve **Mesaj gönderme** izni açık olmalı.

Bot ayrı bir zamanlayıcı istemez: ana BalinaDex botu her çalıştığında (10 dakikada bir) bu da ardından çalışır.

## Ayarlar

`.github/workflows/haber-kanali.yml` dosyasındaki `env` kısmından değiştirilir:

- `GUNLUK_MAKS_HABER`: günlük haber sayısı (son dakika hariç)
- `HABER_ARALIK_DK`: iki haber arası en az dakika
- `ONEM_ESIGI_TR` / `ONEM_ESIGI_EN`: yükseltirsen daha az ama daha önemli haber gelir
- `SESSIZ_SAATLER`: gece sadece son dakika gönderilen saatler (`0` = kapalı)
- `SABAH_SAATI`, `SABAH_MESAJI`, `GECE_SAATI`, `GECE_MESAJI`: günlük mesajlar

## Test

GitHub → Actions → **BalinaDex Haber Kanalı** → Run workflow:

- `test`: sana örnek haber, sabah ve gece mesajı + kanal kontrolü gelir (kanala bir şey gitmez)
- `kuru`: hiçbir şey göndermez, sadece kayda yazar
