# KazaLab — Canlıya alma (Docker)

Tek konteyner: React ön yüzü + FastAPI arka ucu aynı adresten yayınlanır. OCR modelleri imaja gömülür.

## 0. Önce (zorunlu)
- Sohbete/ekran görüntüsüne/depoya yazılmış **her Gemini anahtarını iptal edip yenisini üretin** (Google AI Studio → API keys).
- Yeni anahtarı yalnızca sunucudaki `.env` dosyasına (veya barındırma panelinin "Environment variables" bölümüne) yazın. `.env` Git'e gönderilmez.

## 1. Ayarlar
```
cp .env.example .env      # Windows: copy .env.example .env
```
`.env` içinde şunları doldurun: `GEMINI_API_KEY`, `ERISIM_PAROLASI` (uzun bir parola). İsteğe bağlı: `GUNLUK_ANALIZ_LIMITI` (Gemini maliyet sınırı), `IS_SAKLAMA_SAATI` (yüklenen maskeli tutanak ve videoların silinme süresi).

## 2. Çalıştırma
```
docker compose up -d --build
```
İlk derleme birkaç dakika sürer (paddle + OCR modelleri iner). Sonra `http://localhost:8000` açılır; tarayıcı kullanıcı adı (`kazalab`) ve parolayı sorar. Sağlık kontrolü: `/healthz`. Günlükler: `docker compose logs -f`.

Güncelleme: `git pull && docker compose up -d --build`.

## 3. İnternete açma — seçenekler
**A) Kendi bilgisayarınız + Cloudflare Tunnel (en hızlı, ücretsiz; demo/sunum için):**
Docker Desktop'ı açıp yukarıdaki komutu çalıştırın, ardından `cloudflared tunnel --url http://localhost:8000` — verdiği `https://….trycloudflare.com` adresi herkese açık olur. Bilgisayar ve komut açık kaldığı sürece çalışır.

**B) Kiralık sunucu (VPS, Ubuntu):** en az 4 GB RAM önerilir. Docker kurun, depoyu klonlayın, `.env`'i oluşturun, `docker compose up -d --build`. Alan adınız varsa Caddy ile otomatik HTTPS: `Caddyfile` içine `alanadi.com { reverse_proxy localhost:8000 }`.

**C) Konteyner barındırma servisleri (Render, Railway, Fly.io, Cloud Run…):** depoyu bağlayın, `Dockerfile` otomatik bulunur; ortam değişkenlerini panelden girin; servisin verdiği `PORT` otomatik kullanılır. En az 4 GB belleğe sahip plan seçin (PaddleOCR için).

## 4. Güvenlik ve gizlilik notları
- Parola HTTP Basic ile gider: **yalnızca HTTPS üzerinden** yayınlayın (A, B+Caddy ve C bunu sağlar).
- Tutanak görselleri kişisel veri içerir: yüklenen görsel kaydedilmeden önce maskelenir; iş klasörleri `IS_SAKLAMA_SAATI` sonra silinir.
- Aynı anda tek OCR ve (varsayılan) tek video üretimi çalışır; kuyruğa giren istekler bekler.
- Parolayı paylaştığınız kişiler Gemini anahtarınızı dolaylı olarak kullanır; `GUNLUK_ANALIZ_LIMITI` bunun maliyetini sınırlar.

## 5. Yerel geliştirme değişmedi
`uvicorn main:app --reload` (backend) ve `npm run dev` (frontend) eskisi gibi çalışır; ön yüz varsayılan olarak `http://localhost:8000` adresini kullanır.
