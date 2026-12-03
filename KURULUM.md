# BalinaDex Haber Botu: Kurulum

Bot ne yapar:
- CoinDesk, Cointelegraph, The Block ve Decrypt'i 10 dakikada bir tarar.
- Sadece **önemli** haberleri seçer: hack, ETF kararı, FED, regülasyon, sert düşüş/yükseliş, borsa sorunları gibi.
- Haberi **Türkçe** olarak Telegram'dan sana (ve istersen @balinadex kanalına) yollar.
- BTC, ETH, SOL, XRP, BNB, DOGE'de 1 saatte sert hareket olursa fiyat uyarısı atar.
- **Her sabah 10:00 (TR):** "Günaydın bol kazançlar Balinadex ailesi ❤️🔥" + o gün açıklanacak önemli ABD verileri.
- **Her akşam 20:00 (TR):** "Bizi takip ederek destek olursanız seviniriz❤️" + YouTube, Instagram ve TikTok linkleri.
- **Listeleme ve delist duyuruları:** Binance, OKX, Bitget yeni coin listeleme duyuruları, Binance delist duyuruları; Coinbase, BtcTurk ve Paribu'da yeni coin işleme açılınca anında mesaj.
- **ABD verileri:** TÜFE, NFP, FED faiz kararı, GSYH, PCE gibi önemli verilerden yaklaşık 1 saat önce beklenti ve önceki değerle uyarı atar.
- **Her pazartesi 11:00 (TR):** "Haftanın önemli gelişmeleri": bu haftanın ABD verileri (gün gün), geçen haftanın öne çıkan haberleri ve kripto haftalık performans tablosu.
- **Her gün 10:30 (TR):** BTC, ETH ve SOL için 4 saatlik grafik: destek/direnç bölgeleri, trend çizgileri ve trend bulutu, üzerinde BalinaDex yazısıyla. Her coin ayrı gönderi olarak, altında kısa seviye özetiyle gider.
- **Her akşam 19:00 (TR):** BTC, ETH ve son 24 saatin en hareketli 2 altcoini için grafik; her birinin altında seviyeleri anlatan kısa, doğal bir yorum.
- **ABD borsası:** Açılış mesajı tam açılış dakikasında gider (TR saatiyle kışın 17:30, yazın 16:30; ilk fiyatlar oluşsun diye ~45 sn sonra). Bunu ayrı bir zamanlama (`abd-acilis.yml`) yapar. Kapanışta da S&P 500, Nasdaq, Dow Jones için tablolu mesaj gider. Hafta sonu ve tatillerde atmaz.
- Mesajlarda **başka kanalların @ isimleri, t.me linkleri ve site linkleri otomatik silinir**. Sadece senin imzan kalır: `🐋 BalinaDex | @balinadex`. Telegram mesajlarında hashtag kullanılmaz (`HASHTAG: "1"` ile açılabilir).

Ücretsiz çalışır. İstersen sonradan yapay zekâ anahtarı ekleyip daha akıcı Türkçe alabilirsin.

---

## 1) Telegram botunu oluştur (2 dk)
1. Telegram'da **@BotFather**'ı aç → `/newbot` yaz.
2. Bota bir isim ver (örn. `BalinaDex Haber`), sonra `bot` ile biten bir kullanıcı adı (örn. `balinadex_haber_bot`).
3. BotFather sana bir **token** verir (`123456789:AA...` gibi). Bunu kopyala, kimseyle paylaşma.
4. Kendi botunu aç ve **Başlat (Start)** butonuna bas. (Basmazsan bot sana yazamaz.)

## 2) Telegram ID'ni öğren
- **@userinfobot**'a herhangi bir mesaj at. Sana `Id: 123456789` gibi bir sayı verir. Bu senin `TELEGRAM_CHAT_ID`'n.

## 3) (İsteğe bağlı) @balinadex kanalına da göndersin
- Kanal ayarları → Yöneticiler → Yönetici ekle → botunu seç → **Mesaj gönderme** izni açık olsun.
- İlk başta sadece kendine gelsin, beğenirsen kanalı ekle. Önerim bu.

## 4) GitHub'a yükle
1. github.com'da hesap aç → sağ üstte **+** → **New repository**.
2. İsim: `balinadex-haber-botu` → **Private** seç → **Create repository**.
3. **Add file → Upload files** ile `bot.py` ve `requirements.txt` dosyalarını yükle → **Commit changes**.
4. **Add file → Create new file** → dosya adı kutusuna aynen şunu yaz:
   `.github/workflows/haber-bot.yml`
   İçine `haber-bot.yml` dosyasının içeriğini yapıştır → **Commit changes**.

## 5) Şifreleri (Secrets) ekle
Depoda **Settings → Secrets and variables → Actions → New repository secret**:

| İsim | Değer |
|---|---|
| `TELEGRAM_BOT_TOKEN` | BotFather'dan aldığın token |
| `TELEGRAM_CHAT_ID` | @userinfobot'un verdiği sayı |
| `TELEGRAM_KANAL` | `@balinadex` (kanala da gitsin istersen, yoksa ekleme) |
| `ANTHROPIC_API_KEY` | İsteğe bağlı: daha akıcı Türkçe ve daha akıllı haber seçimi için |

## 6) Dene ve başlat
1. Depoda **Actions** sekmesi → solda **BalinaDex Haber Botu** → **Run workflow** → mod: **test** → Run.
   Telegram'a 🧪 TEST mesajları gelir: bir haber, sabah mesajı, borsa tablosu ve sıradaki ABD verisi. Böylece görünümü görürsün (kanala gitmez).
2. Sonra bir kez **mod: normal** ile çalıştır. Sana "✅ Bot çalışıyor" mesajı gelir.
3. Bitti. Artık bot 10 dakikada bir kendisi çalışır.

---

## Ayarlar
`haber-bot.yml` içindeki `# İstersen buradan ayarla` bölümünden değiştirebilirsin:
- `ONEM_ESIGI_KELIME`: Çok haber geliyorsa 7-8 yap, az geliyorsa 5 yap.
- `ONEM_ESIGI_AI`: Yapay zekâ anahtarı varsa aynı mantık (1-10).
- `FIYAT_UYARISI`: `0` yaparsan fiyat uyarıları kapanır.
- `IMZA`: Mesajların altındaki imza.
- `SABAH_MESAJI` / `SABAH_SAATI`: Sabah mesajının metni ve saati (Türkiye saati).
- `SABAH_TAKVIM`: `0` yaparsan sabah mesajına ABD verileri eklenmez.
- `AKSAM_MESAJI` / `AKSAM_SAATI`: Akşam takip mesajının metni ve saati (`0` = kapalı).
- `ABD_VERI_UYARISI`, `ABD_BORSA`, `HAFTALIK_OZET`: `0` yaparsan o özellik kapanır.
- `HAFTALIK_SAAT`: Pazartesi özetinin saati (Türkiye saati).
- `LISTELEME` / `LISTELEME_BORSALAR`: Listeleme takibini aç/kapat ve hangi borsalar (binance, okx, bitget, kucoin, coinbase, btcturk, paribu).
- `ANALIZ_AKSAM`, `ANALIZ_AKSAM_SAATI`: Akşam analizini aç/kapat ve saati.
- `ANALIZ`, `ANALIZ_COINLER`, `ANALIZ_SAATI`: Günlük grafiklerin açık/kapalı durumu, hangi coinler (BTC, ETH, SOL, XRP, DOGE) ve saati.

Not: ABD verisinin **sonucu** (açıklanan rakam), kripto sitelerinde haber olunca haber filtresinden geçip gelir.
Bot 10 dakikada bir çalıştığı için mesajlar birkaç dakika geç gelebilir (örn. sabah mesajı 10:05 civarı).

## Sorun olursa
- **Mesaj gelmiyor:** Botuna Start'a bastın mı? Token ve ID doğru mu? Actions sekmesinde kırmızı çarpıya tıklayıp hata satırına bak.
- **"Permission denied" / push hatası:** Settings → Actions → General → Workflow permissions → **Read and write permissions** seç.
- **Kanala gitmiyor:** Bot kanalda yönetici mi, mesaj gönderme izni var mı?
- GitHub zamanlanmış çalışmaları bazen birkaç dakika geciktirir, bu normal.

## Bilgisayarda çalıştırmak (isteğe bağlı)
```
pip install -r requirements.txt
set TELEGRAM_BOT_TOKEN=...        (Mac/Linux: export TELEGRAM_BOT_TOKEN=...)
set TELEGRAM_CHAT_ID=...
python bot.py --kuru              # göndermeden ekrana yazar
python bot.py --test              # sana deneme mesajı atar
python bot.py --dongu --dakika 10 # 10 dakikada bir sürekli çalışır
```
