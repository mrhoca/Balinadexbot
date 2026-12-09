# BalinaDex Bot: Kurulum Rehberi

Bu paket BalinaDex Telegram botunun tamamıdır. Sıfırdan kurmak için aşağıdaki adımları sırayla yap.
Şifreler (token'lar) bu pakette **yoktur**, onları kurulumda kendin gireceksin.

---

## Bot neler yapıyor?

| Ne | Ne zaman (Türkiye saati) |
|---|---|
| Önemli kripto haberleri (Türkçe, tek cümle özet) | Anında; günde en fazla 8, aralarında en az 45 dk, aynı konu tekrar edilmez |
| Kritik haberler: hack, borsa kapanması, saldırı, savaş, ABD verileri (TÜFE, NFP, FED) | Her zaman anında, günlük sınır ve bekleme olmadan (🚨 SON DAKİKA) |
| Binance Futures yeni vadeli kontrat listelemeleri (her coin bir kez; hisse/TradFi kontratları hariç) | Anında |
| Sert fiyat hareketi uyarısı (sadece BTC ve ETH, tek mesaj) | 1 saatte sert hareket olunca |
| Günaydın mesajı + günün ABD verileri | Her gün 10:00 |
| BTC, ETH, SOL grafik analizi (tek tek) | Her gün 10:30 |
| Haftanın önemli gelişmeleri | Her pazartesi 11:00 |
| Borsa İstanbul açılışı: BIST 100/30, gram ve ons altın, dolar/TL, euro/TL | İş günleri 10:15 |
| Borsa İstanbul kapanışı (aynı tablo) | İş günleri 18:20 |
| YouTube'a yüklenen yeni video / Shorts duyurusu | Yüklendikten sonraki ~10 dakika içinde |
| ABD borsası açılışı (tablolu) | Açılış dakikasında (kışın 17:30, yazın 16:30) |
| Önemli ABD verisi uyarısı (TÜFE, NFP, FED...) | Veriden ~1 saat önce |
| Kısa yorumlu analizler: BTC, ETH, en hareketli 2 altcoin | 13:00 BTC, 16:00 ETH, 19:00 ve 22:00 altcoin |
| Takip mesajı (YouTube, Instagram, TikTok linkleri) | Her gün 20:00 |
| ABD borsası kapanışı | Kapanıştan sonra (gece) |

Mesajlarda başka kanalların @ isimleri ve linkleri otomatik silinir, hashtag kullanılmaz.
Sadece imza kalır: `🐋 BalinaDex | @balinadex`

---

## 1) Telegram botu

1. Telegram'da **@BotFather** → `/newbot` → isim ver → `bot` ile biten kullanıcı adı ver.
2. Verilen **token**'ı kaydet (`123456789:AA...`). Kimseyle paylaşma.
3. Kendi botunu aç ve **Başlat**'a bas.
4. **@userinfobot**'a yaz, verdiği **Id** numarası senin `TELEGRAM_CHAT_ID`'n.
5. Kanal için: Kanal → Yöneticiler → botu ekle → **Mesaj gönderme** izni açık olsun.

## 2) GitHub deposu

1. github.com → **New repository** → isim ver → **Public** seç (public depoda GitHub süre sınırı yok) → oluştur.
2. Bu paketteki dosyaları yükle. `.github/workflows/` klasöründeki iki dosya (`haber-bot.yml`, `abd-acilis.yml`)
   bu klasör yolunda durmalı. Telefondan: **Add file → Create new file** → dosya adına
   `.github/workflows/haber-bot.yml` yaz ve içeriği yapıştır (diğeri için de aynısı).
3. GitHub ayarlarında **Settings → Emails → "Keep my email addresses private"** açık olsun.

## 3) Şifreler (Secrets)

Depo → **Settings → Secrets and variables → Actions → New repository secret**.
Adları kopyala-yapıştır yap (Türkçe klavyede "I" harfi "İ" olabiliyor).

| Name | Secret |
|---|---|
| `TELEGRAM_BOT_TOKEN` | BotFather'ın verdiği token |
| `TELEGRAM_CHAT_ID` | @userinfobot'un verdiği sayı |
| `TELEGRAM_KANAL` | Kanalın kullanıcı adı, örn. `@balinadex` |
| `ANTHROPIC_API_KEY` | İsteğe bağlı: daha akıcı Türkçe haber için |
| `MYMEMORY_EPOSTA` | İsteğe bağlı: yedek çevirinin günlük kotasını artırır |

## 4) Zamanında çalışması için cron-job.org

GitHub'ın kendi zamanlayıcısı çok gecikiyor. Bu yüzden ücretsiz cron-job.org servisi botu dakikası dakikasına çalıştırır.

**a) GitHub anahtarı:** https://github.com/settings/personal-access-tokens/new
- Token name: `cron-job`
- Repository access: **Only select repositories** → bot deposu
- Permissions → **Actions: Read and write** (başka izin verme)
- **Generate token** → `github_pat_...` kodunu kaydet.

**b) cron-job.org:** https://console.cron-job.org → **Create cronjob** → en altta **IMPORT FROM CURL**.
Aşağıdaki satırlarda `KODUN` yerine anahtarı, `KULLANICI/DEPO` yerine deponu (örn. `mrhoca/Balinadexbot`) yaz.

Haberler (zamanlama: **Every 10 minutes**):
```
curl -X POST -H "Authorization: Bearer KODUN" -H "Accept: application/vnd.github+json" -H "Content-Type: application/json" -d '{"ref":"main","inputs":{"mod":"normal"}}' https://api.github.com/repos/KULLANICI/DEPO/actions/workflows/haber-bot.yml/dispatches
```

Borsa açılışı (zamanlama: **Every hour**):
```
curl -X POST -H "Authorization: Bearer KODUN" -H "Accept: application/vnd.github+json" -H "Content-Type: application/json" -d '{"ref":"main"}' https://api.github.com/repos/KULLANICI/DEPO/actions/workflows/abd-acilis.yml/dispatches
```

## 5) Test

Depo → **Actions** → **BalinaDex Haber Botu** → **Run workflow** → mod: **test**.
Sana özelden örnek mesajlar gelir (kanala gitmez). En sondaki **Kanal kontrolü** mesajı ✅ diyorsa kurulum tamam.
"Test" seçimi kalıcı değildir; bot kendi çalışırken hep normal modda çalışır.

---

## Ayarlar

`.github/workflows/haber-bot.yml` içindeki `# İstersen buradan ayarla` bölümünden değiştirilir:

| Ayar | Ne işe yarar |
|---|---|
| `IMZA` | Mesajların altındaki imza |
| `ONEM_ESIGI_KELIME` | Haber seçiciliği: büyük sayı = daha az haber |
| `FIYAT_UYARISI` | `0` = fiyat uyarıları kapalı |
| `SABAH_MESAJI`, `SABAH_SAATI`, `SABAH_TAKVIM` | Günaydın mesajı, saati, ABD verileri eklensin mi |
| `AKSAM_MESAJI`, `AKSAM_SAATI` | Akşam takip mesajı ve saati (`0` = kapalı) |
| `ABD_VERI_UYARISI`, `ABD_BORSA` | ABD veri uyarıları ve borsa mesajları |
| `HAFTALIK_OZET`, `HAFTALIK_SAAT` | Pazartesi özeti ve saati |
| `ANALIZ`, `ANALIZ_COINLER`, `ANALIZ_SAATI` | Sabah grafik analizi, coinler, saat |
| `ANALIZ_AKSAM`, `ANALIZ_AKSAM_PLAN` | Gün içi analizler: `saat=coin` listesi, `ALT` = en hareketli altcoin |
| `GUNLUK_MAKS_HABER`, `HABER_ARALIK_DK` | Günlük haber sınırı ve iki haber arası bekleme |
| `LISTELEME`, `LISTELEME_BORSALAR` | Listeleme takibi. Varsayılan: `binance-futures`. Diğer seçenekler: binance, okx, bitget, kucoin, coinbase, btcturk, paribu |
| `TR_PIYASA` | Borsa İstanbul + altın + döviz mesajları (`0` = kapalı) |
| `YOUTUBE_KANAL` | Yeni videosu duyurulacak YouTube kanalı, örn. `@BalinaDex` (`0` = kapalı) |
| `HASHTAG` | `1` = mesajlara hashtag ekle |

## Sorun giderme

- **Mesaj gelmiyor:** Botuna Başlat'a bastın mı? Token ve ID doğru mu? Actions sekmesinde kırmızı çarpıya tıklayıp hata satırına bak.
- **Kanala gitmiyor:** Test modundaki "Kanal kontrolü" mesajı sebebini yazar. Bot ayrıca kanala gönderemezse sana özelden bildirir.
- **Mesajlar geç geliyor:** cron-job.org'daki iki işin açık olduğundan emin ol.
- **Push / izin hatası:** Settings → Actions → General → Workflow permissions → **Read and write permissions**.

## Dosyalar

| Dosya | Ne |
|---|---|
| `bot.py` | Ana bot: haberler, zamanlı mesajlar, Telegram gönderimi |
| `analiz.py` | Grafik çizimi, destek/direnç, trend çizgileri, akşam yorumları |
| `listeleme.py` | Borsa listeleme ve delist takibi |
| `piyasa_tr.py` | Borsa İstanbul, altın ve döviz tablosu |
| `youtube.py` | YouTube yeni video takibi |
| `requirements.txt` | Gerekli Python paketleri |
| `.github/workflows/haber-bot.yml` | Ana zamanlama ve ayarlar |
| `.github/workflows/abd-acilis.yml` | ABD borsa açılış mesajı |
| `durum.json` | Botun hafızası (kurulumda yoktur, bot kendisi oluşturur) |
