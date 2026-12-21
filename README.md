# 🚗 Adli Trafik Kazası Rekonstrüksiyon Sistemi (AI Forensic Crash Reconstruction)

Maddi Hasarlı Trafik Kazası Tespit Tutanaklarını (el yazısı sürücü ifadeleri ve el çizimi kaza krokisi) çok modlu (**multimodal**) yapay zeka ile analiz ederek **90° kuşbakışı adli kaza simülasyonu** üreten uçtan uca web uygulaması.

---

## 🎯 Proje Amacı ve Çalışma Mantığı

Klasik OCR sistemleri yalnızca metni okuduğu için tutanaklardaki kaza krokisi oklarını, şerit ihlallerini ve çarpışma açılarını gözden kaçırır. Bu proje **PaddleOCR** ve **Multimodal LLM (Gemini)** analizini birleştirir. Gemini yalnızca krokiyi **seçmeli alanlardan oluşan bir sahneye** çevirir (hangi yol, hangi yön, hangi şerit, hangi manevra, tutanaktaki darbe yeri). Araç yörüngeleri, ilk temas anı ve video **kodla, deterministik olarak** hesaplanır; aynı tutanak her seferinde aynı videoyu verir. Kullanıcı sahneyi **İnsan Onaylı (Human-in-the-Loop)** arayüzde krokiyle karşılaştırıp düzeltebilir.

### Veri İşleme Hattı (Pipeline)

1. **Aşama 1 — Ham Metin Çıkarımı (`1_ham_ocr.txt`):** Maskelenmiş tutanaktaki metinler `PaddleOCR` ile okunur. Bölüm başlıklarının konumları kullanılarak 7. (darbe yeri), 8. (kusur kutucukları), 9. (kroki) ve 10. (sürücü görüşleri) bölümler ayrı ayrı kırpılıp büyütülür.
2. **Aşama 2 — Sahne Çıkarımı (`2_sahne.json`):** Tam sayfa ve bölüm kırpıntıları Gemini'ye `response_schema` (`sahne.py` içindeki `Sahne` modeli) ve `temperature=0` ile gönderilir. Model önce `kroki_gozlemi` alanına krokide gördüklerini yazar, ardından alanları seçer. Kural tabanlı doğrulama (ör. tek yönlü yolda ters yön, krokide olmayan kavşak koluna dönüş) tutarsız cevapları reddeder ve modelden düzeltme ister. "lite" modellere düşülmez.
3. **Aşama 3 — Önizleme ve İnsan Onayı (`onizleme.png`):** Sahne, araçların başlangıç konumu ve izleyecekleri yolla birlikte kuşbakışı çizilir. Kullanıcı önizlemeyi orijinal krokiyle karşılaştırır, gerekirse formdan düzeltir.
4. **Aşama 4 — Video:** Aynı hesaplanmış hareketten iki görünüm üretilir:
   * **Kuşbakışı (`output.mp4`):** `sahne.py` yörüngeleri hesaplar, ilk temas anını çarpışma testiyle bulur ve 90° kuşbakışı videoyu üretir. Hesaplanan temas bölgeleri tutanağın 7. bölümüyle karşılaştırılır (`uyumlu` / `yakin` / `uyumsuz`). Kesin sonuç budur.
   * **3D simülasyon (`sahne_3b.mp4`):** `sahne3b.py` aynı yörüngeleri adli kaza animasyonu tarzında çizer: kamera geniş kuşbakışından çarpışma noktasına yaklaşır; üstte "Kaza Krokisi: …" başlığı, yola yazılı sokak adları, yön okları, "A Aracı / B Aracı" etiketleri, araçların geçtiği yolu gösteren kesikli çizgi, kıvılcım ve "Çarpışma Noktası" halkası vardır. Tüm yazılar sahneden gelir; tutanakta olmayan trafik ışığı gibi ögeler çizilmez. Süre tam saniye ve en çok 10 sn'dir (24 fps).

Desteklenen sahneler: dört yol ve T kavşak, kavşaksız düz yol; düz devam, sağa/sola dönüş, şerit değiştirme, bekleyen araç; geniş dönüşle karşı şeride girme. Hızlar ve renkler temsilidir.

---

## 🛠️ Teknoloji Yığını

* **Backend:** Python 3.10+, FastAPI, Uvicorn, Pydantic
* **OCR Motoru:** PaddlePaddle `2.6.2`, PaddleOCR `2.8.1`
* **Multimodal LLM & Prompt Engineering:** Google GenAI SDK (`google-genai`), Pillow
* **Video Üretimi:** Kendi deterministik simülasyonumuz (`sahne.py` kuşbakışı, `sahne3b.py` adli animasyon tarzı 3D: Pillow, Shapely, ffmpeg/imageio-ffmpeg)
* **Frontend:** React, Vite, Vanilla CSS

---

## 📁 Proje Klasör Yapısı

```text
kaza-rekonstruksiyon-web/
├── backend/
│   ├── jobs/                 # Her analiz isteği için UUID ile izole edilen geçici çıktı klasörleri
│   ├── .env                  # Gizli API anahtarları (Git'e gönderilmez)
│   ├── .env.example          # API anahtarı şablon dosyası
│   ├── main.py               # FastAPI sunucusu ve asenkron arka plan görevleri
│   ├── pipeline.py           # 4 aşamalı OCR, Multimodal JSON, Prompt ve Video üretim modülü
│   ├── sahne.py              # Sahne şeması, yörünge/temas hesabı ve kuşbakışı video
│   ├── sahne3b.py            # Adli animasyon tarzı 3D video
│   └── requirements.txt      # Python bağımlılıkları
├── frontend/
│   ├── src/
│   │   ├── App.jsx           # Tutanak/manuel giriş, maskeleme onayı ve render arayüzü
│   │   ├── index.css         # Arayüz stilleri
│   │   └── main.jsx          # React giriş noktası
│   ├── index.html
│   └── package.json
├── .gitignore
└── README.md
```

---

## 🚀 Kurulum ve Çalıştırma

Projeyi yerel bilgisayarınızda ayağa kaldırmak için aşağıdaki adımları takip edin.

### Her şey kuruluysa hızlı başlatma (Windows / PowerShell)

Bağımlılıklar kurulu ve `backend/.env` API anahtarlarıyla hazırlanmışsa, kurulum komutlarını tekrar çalıştırmadan iki ayrı terminal açın. Komutlar depo ana klasöründe (`kaza-rekonstruksiyon-web/`) açılan terminaller içindir.

**Terminal 1 — Backend:**

```powershell
cd .\backend
.\venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```

Backend'in hazır olması PaddleOCR'ın yüklenmesi nedeniyle ilk açılışta biraz sürebilir. API'nin çalıştığını `http://localhost:8000/docs` adresinden kontrol edebilirsiniz. `main:app` komutunun `backend/` klasöründe çalıştırılması gerekir; bu klasörde `main.py` ve `pipeline.py` bulunur.

**Terminal 2 — Frontend:**

```powershell
cd .\frontend
npm run dev
```

Uygulamayı `http://localhost:5173` adresinde açın. Backend ve frontend çalışırken iki terminal penceresini de açık bırakın.

---

### İlk kez kurulum

Makinede bağımlılıklar henüz yoksa aşağıdaki ilk kurulum adımlarını izleyin.

### 1. Depoyu Klonlayın

```bash
git clone [https://github.com/KULLANICI_ADIN/REPO_ADIN.git](https://github.com/KULLANICI_ADIN/REPO_ADIN.git)
cd REPO_ADIN
```

### 2. Backend Kurulumu (FastAPI)

```bash
cd backend

# Sanal ortam (virtual environment) oluşturun ve aktif edin
python -m venv venv

# Windows (PowerShell):
.\venv\Scripts\Activate.ps1

# Linux / macOS:
source venv/bin/activate

# Gerekli paketleri kurun
pip install -r requirements.txt
```

`backend/` klasörü içinde `.env.example` dosyasını kopyalayarak `.env` adında yeni bir dosya oluşturun ve API anahtarlarınızı girin:

```env
GEMINI_API_KEY=buraya_gemini_api_anahtarinizi_yazin
```


Backend sunucusunu başlatın:

```bash
uvicorn main:app --reload --port 8000
```

> **Bilgi:** API dokümantasyonunu (Swagger UI) görmek için tarayıcıda `http://localhost:8000/docs` adresini açabilirsiniz.

### 3. Frontend Kurulumu (React + Vite)

Yeni bir terminal sekmesi açın ve `frontend` klasörüne geçin:

```bash
cd frontend
npm install
npm run dev
```

> **Bilgi:** Uygulamaya tarayıcıdan **`http://localhost:5173`** adresinden erişebilirsiniz.

---

## 🔌 API Uç Noktaları (Endpoints)

| Metot | Uç Nokta | Açıklama |
| :--- | :--- | :--- |
| `POST` | `/api/inspect` | Görseli yerel OCR ile inceler, hassas olabilecek alanları ve koordinatlarını döner. Ham görsel kalıcı olarak saklanmaz. |
| `POST` | `/api/analyze` | `file`, `redactions` (JSON koordinat listesi) ve `privacy_confirmed=true` alır. Seçilen bölgeleri görselde karartır; yalnızca maskelenmiş görseli OCR ve multimodal analizde kullanır, OCR metnindeki tespit edilen kişisel veri kalıplarını da arındırır. |
| `POST` | `/api/analyze/manual` | Tutanak olmadan, `Sahne` şemasındaki yol ve araç bilgileriyle iş oluşturur. |
| `POST` | `/api/preview/{job_id}` | Düzenlenen sahnenin statik önizlemesini yeniden çizer (`{"sahne": ...}`). |
| `POST` | `/api/render/{job_id}` | Onaylanan sahneden arka planda video üretimini başlatır (`{"sahne": ...}`). Kuşbakışı ve 3D simülasyon videoları üretilir. |
| `GET` | `/api/status/{job_id}` | İş durumunu (`rendering`, `completed`, `failed`), `video_url` (kuşbakışı) ve `video_3b_url` alanlarını döner. |

### Arayüz akışı

Sol gezinme menüsü daraltılıp genişletilebilir. İlk bilgi girişi aşamasında analiz/çıktı paneli gizlenir; tutanak ve maskeleme önizlemesi daha geniş alanda incelenebilir. Görsele tıklayarak büyütülmüş önizleme açılır; yakınlaştırma kontrolleriyle %300'e kadar inceleme yapılabilir ve yakın görünümde doğrudan yeni maskeleme alanları seçilebilir. Analiz tamamlanınca senaryo inceleme ve video çıktısı aşamaları görünür.

### Hassas veri ve maskeleme

Tutanak akışında yerel OCR, kişisel veri örüntülerine ek olarak benzer standart form düzenindeki alan etiketlerini ve konumlarını kullanır. Bölüm başlıkları ile sınır satırları güvenilir biçimde tanınırsa tanıklar, sürücüler, trafik sigortası ve Yeşil Kart/Pasaport bölümleri grup halinde maskeleme adayı olur; araç bilgilerinde ise yalnızca marka-model satırı açık bırakılır. Bu gruplar önizlemede ayrı ayrı seçilip kapatılabilir ve birden fazla maske alanı içerebilir. Bölüm 4 ve 6 maskeleri araç sütunlarıyla sınırlıdır; ortadaki kusur/ihlal tablosu, kaza tarihi/yeri, olay anlatımı ve kroki korunur. Otomatik tespit her belgeyi veya el yazısını bulamayabileceğinden kullanıcı tutanağın tamamını incelemeli ve eksik alanları elle işaretlemelidir. Gerekli bölüm/sınır/marka-model işaretleri tanınmazsa uygulama geniş bir alanı otomatik karartmaz; mevcut alan adaylarını kontrol edip eksikleri elle maskeleyin. Anlatım/krokide bulunan açık kimlik, telefon, e-posta veya plaka örüntüleri yine maske adayı olur. Maskelenmiş bölgeler siyah piksellere dönüştürülür ve Gemini'ye gönderilen görsel bu maskelenmiş kopyadır; OCR metnindeki eşleşen kişisel veri kalıpları da harici analize gönderilmeden önce arındırılır. Manuel girişte kişisel veri eklenmemesi gerektiği hatırlatılır; API kimlik numarası, telefon, e-posta, plaka ve etiketli kişisel bilgi satırlarını analiz öncesi reddeder.

---

## 🤝 Ekip Çalışması ve Git Akışı

Kod çakışmalarını önlemek için doğrudan **`main`** dalına push yapılmamalıdır:

1. **Güncel geliştirme dalına geçin:**
   ```bash
   git checkout develop
   git pull origin develop
   ```

2. **Üzerinde çalışacağınız özellik için yeni bir dal açın:**
   ```bash
   git checkout -b feature/ozellik-adi
   ```

3. **Değişikliklerinizi commit edip kendi dalınıza gönderin ve `develop` dalına Pull Request (PR) açın.**
