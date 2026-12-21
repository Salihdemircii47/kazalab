import os
import re
import json
import time
import uuid
import base64
import shutil
import secrets
import tempfile
import threading
from contextlib import asynccontextmanager
from datetime import date
from io import BytesIO
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, BackgroundTasks, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageDraw, UnidentifiedImageError
from pydantic import BaseModel
from dotenv import load_dotenv

from pipeline import (
    resmi_oku_satirlari,
    hassas_metni_maskele,
    hassas_veri_adaylarini_bul,
    tutanagi_sahneye_cevir,
)
from sahne import Sahne, SahneHatasi, onizleme_ciz, render_video
from sahne3b import render_video_3b

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# Video/önizleme adreslerinin başına eklenen taban adres. Yerelde http://localhost:8000;
# canlıda ön yüz aynı adresten sunulduğu için boş bırakılır ve adresler göreli (/outputs/...) olur.
API_TABANI = os.getenv("API_TABANI", "http://localhost:8000").rstrip("/")

# --- Canlı ortam ayarları (hepsi isteğe bağlıdır; yerel geliştirmede varsayılanlar yeterlidir) ---
# Boş değilse tüm site/API bu parolayla (HTTP Basic) korunur. Herkese açık yayında mutlaka doldurun.
ERISIM_KULLANICI = os.getenv("ERISIM_KULLANICI", "kazalab")
ERISIM_PAROLASI = os.getenv("ERISIM_PAROLASI", "")
# Gemini anahtarının kötüye kullanımını sınırlamak için günlük tutanak analizi üst sınırı (0 = sınırsız).
GUNLUK_ANALIZ_LIMITI = int(os.getenv("GUNLUK_ANALIZ_LIMITI", "0") or 0)
# Bu süreden eski iş klasörleri (yüklenen maskeli tutanak, videolar) silinir. 0 = silme.
IS_SAKLAMA_SAATI = float(os.getenv("IS_SAKLAMA_SAATI", "0") or 0)
# Aynı anda kaç video üretilsin (CPU'yu tüketir; küçük sunucuda 1 bırakın).
MAKS_ESZAMANLI_RENDER = max(1, int(os.getenv("MAKS_ESZAMANLI_RENDER", "1") or 1))
# Ön yüzün derlenmiş çıktısı bu klasördeyse API ile aynı adresten sunulur.
ON_YUZ_KLASORU = os.getenv("ON_YUZ_KLASORU", "static")
CORS_ORIGINS = [o.strip() for o in os.getenv(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
).split(",") if o.strip()]

# PaddleOCR örneği iş parçacığı güvenli değildir: aynı anda tek OCR çalışır.
_ocr_kilidi = threading.Lock()
_render_semaforu = threading.BoundedSemaphore(MAKS_ESZAMANLI_RENDER)
_analiz_sayaci = {"gun": date.today(), "adet": 0}
_analiz_sayaci_kilidi = threading.Lock()


def _eski_isleri_temizle():
    if IS_SAKLAMA_SAATI <= 0:
        return
    sinir = time.time() - IS_SAKLAMA_SAATI * 3600
    for ad in os.listdir("jobs"):
        yol = os.path.join("jobs", ad)
        try:
            if os.path.isdir(yol) and os.path.getmtime(yol) < sinir:
                shutil.rmtree(yol, ignore_errors=True)
        except OSError:
            pass


@asynccontextmanager
async def _yasam_dongusu(_app: FastAPI):
    durdur = threading.Event()

    def temizlik_dongusu():
        while not durdur.wait(600):
            _eski_isleri_temizle()

    _eski_isleri_temizle()
    iplik = threading.Thread(target=temizlik_dongusu, daemon=True)
    iplik.start()
    yield
    durdur.set()


app = FastAPI(title="Adli Kaza Rekonstrüksiyon API", lifespan=_yasam_dongusu)

# React (Vite) geliştirme sunucusu için CORS izni; canlıda ön yüz aynı adresten geldiği için gerekmez.
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def parola_kontrolu(request: Request, call_next):
    if not ERISIM_PAROLASI or request.method == "OPTIONS" or request.url.path == "/healthz":
        return await call_next(request)
    baslik = request.headers.get("authorization", "")
    if baslik.lower().startswith("basic "):
        try:
            kullanici, _, parola = base64.b64decode(baslik[6:]).decode("utf-8").partition(":")
        except Exception:
            kullanici = parola = ""
        if (secrets.compare_digest(kullanici.encode(), ERISIM_KULLANICI.encode())
                and secrets.compare_digest(parola.encode(), ERISIM_PAROLASI.encode())):
            return await call_next(request)
    return PlainTextResponse("Giriş gerekli.", status_code=401,
                             headers={"WWW-Authenticate": 'Basic realm="KazaLab", charset="UTF-8"'})


def _analiz_hakki_kullan():
    if GUNLUK_ANALIZ_LIMITI <= 0:
        return
    with _analiz_sayaci_kilidi:
        bugun = date.today()
        if _analiz_sayaci["gun"] != bugun:
            _analiz_sayaci.update(gun=bugun, adet=0)
        if _analiz_sayaci["adet"] >= GUNLUK_ANALIZ_LIMITI:
            raise HTTPException(status_code=429, detail="Günlük tutanak analizi sınırına ulaşıldı. Bilgileri adım adım girerek devam edebilirsiniz.")
        _analiz_sayaci["adet"] += 1

os.makedirs("jobs", exist_ok=True)
# Üretilen videoları tarayıcıda oynatmak için statik dizin
app.mount("/outputs", StaticFiles(directory="jobs"), name="outputs")


@app.get("/healthz")
async def healthz():
    return {"ok": True}


class SahneIstegi(BaseModel):
    sahne: Sahne


def _job_dir(job_id: str):
    if not re.fullmatch(r"[0-9a-f]{8}", job_id or ""):
        raise HTTPException(status_code=404, detail="İş kaydı bulunamadı.")
    job_dir = os.path.join("jobs", job_id)
    if not os.path.exists(os.path.join(job_dir, "status.json")):
        raise HTTPException(status_code=404, detail="İş kaydı bulunamadı.")
    return job_dir


def _durumu_oku(job_dir: str):
    with open(os.path.join(job_dir, "status.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def _dosya_url(job_id: str, dosya_adi: str):
    return f"{API_TABANI}/outputs/{job_id}/{dosya_adi}?v={int(time.time() * 1000)}"


def _sahneyi_kaydet(job_id: str, job_dir: str, sahne: Sahne):
    """Sahneyi kaydeder ve hızlı statik önizlemesini üretir."""
    with open(os.path.join(job_dir, "2_sahne.json"), "w", encoding="utf-8") as f:
        json.dump(sahne.model_dump(), f, ensure_ascii=False, indent=2)
    try:
        onizleme_ciz(sahne, os.path.join(job_dir, "onizleme.png"))
    except SahneHatasi as hata:
        raise HTTPException(status_code=422, detail=str(hata))
    return _dosya_url(job_id, "onizleme.png")


def _kisisel_veri_iceriyor(sahne: Sahne):
    metinler = [sahne.olay_ozeti, sahne.kroki_gozlemi] + [y.ad for y in sahne.yollar] + [a.marka_model for a in sahne.araclar]
    return any(hassas_metni_maskele(m) != m for m in metinler if m)


def durumu_kaydet(job_dir: str, veri: dict):
    with open(os.path.join(job_dir, "status.json"), "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, indent=2)


def _validate_image_upload(file: UploadFile):
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=415, detail="Lütfen geçerli bir görsel dosyası yükleyin.")


async def _read_image_upload(file: UploadFile):
    _validate_image_upload(file)
    image_bytes = await file.read(15 * 1024 * 1024 + 1)
    if len(image_bytes) > 15 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Görsel boyutu 15 MB sınırını aşamaz.")
    try:
        with Image.open(BytesIO(image_bytes)) as image:
            if image.width * image.height > 40_000_000:
                raise HTTPException(status_code=413, detail="Görsel çözünürlüğü işlenemeyecek kadar yüksek.")
            image.verify()
    except (UnidentifiedImageError, OSError):
        raise HTTPException(status_code=415, detail="Yüklenen dosya geçerli bir görsel değil.")
    return image_bytes


def _mask_image(image_bytes: bytes, redactions: list):
    try:
        image = Image.open(BytesIO(image_bytes)).convert("RGB")
    except (UnidentifiedImageError, OSError):
        raise HTTPException(status_code=415, detail="Yüklenen dosya geçerli bir görsel değil.")

    draw = ImageDraw.Draw(image)
    width, height = image.size
    for box in redactions:
        if (
            not isinstance(box, list)
            or len(box) != 4
            or any(not isinstance(value, int) for value in box)
        ):
            raise HTTPException(status_code=422, detail="Maskeleme alanları geçersiz.")
        x1, y1, x2, y2 = box
        x1, y1 = max(0, x1 - 4), max(0, y1 - 4)
        x2, y2 = min(width, x2 + 4), min(height, y2 + 4)
        if x2 <= x1 or y2 <= y1:
            raise HTTPException(status_code=422, detail="Maskeleme alanı görsel sınırları dışında.")
        draw.rectangle((x1, y1, x2, y2), fill="black")
    return image


def _create_report_job(image_bytes: bytes, redactions: list):
    job_id = str(uuid.uuid4())[:8]
    job_dir = os.path.join("jobs", job_id)
    os.makedirs(job_dir, exist_ok=True)

    masked_image = _mask_image(image_bytes, redactions)
    gorsel_yolu = os.path.join(job_dir, "tutanak_maskeli.png")
    masked_image.save(gorsel_yolu, format="PNG")

    with _ocr_kilidi:
        satirlar = resmi_oku_satirlari(gorsel_yolu)
    ham_metin = hassas_metni_maskele("\n".join(s["text"] for s in satirlar), preserve_narrative=True)
    with open(os.path.join(job_dir, "1_ham_ocr.txt"), "w", encoding="utf-8") as f:
        f.write(ham_metin or "")

    sahne, model_adi = tutanagi_sahneye_cevir(ham_metin, gorsel_yolu, satirlar, GEMINI_API_KEY)
    if not sahne:
        raise HTTPException(status_code=503, detail="Tutanak analizi tamamlanamadı. Bilgileri adım adım girerek devam edebilirsiniz.")

    return _create_scene_job(job_id, job_dir, sahne, kaynak="tutanak", model_adi=model_adi)


def _create_scene_job(job_id: str, job_dir: str, sahne: Sahne, kaynak: str, model_adi=None):
    onizleme_url = _sahneyi_kaydet(job_id, job_dir, sahne)
    durum = {
        "job_id": job_id,
        "status": "analyzed",
        "kaynak": kaynak,
        "model": model_adi,
        "sahne": sahne.model_dump(),
        "onizleme_url": onizleme_url,
        "video_url": None,
        "video_3b_url": None,
        "rapor": None,
        "error": None,
    }
    durumu_kaydet(job_dir, durum)
    return durum


def _uretim_suruyor(durum: dict):
    return durum.get("status") == "rendering"


def _adaylari_bul(yol: str):
    with _ocr_kilidi:
        return hassas_veri_adaylarini_bul(yol)


# Tutanak incelemesi yalnızca yerel OCR çalıştırır; ham görsel kalıcı olarak saklanmaz.
@app.post("/api/inspect")
async def inspect_report(file: UploadFile = File(...)):
    image_bytes = await _read_image_upload(file)
    temp_path = None
    try:
        with Image.open(BytesIO(image_bytes)) as image:
            normalized_image = image.convert("RGB")
            width, height = normalized_image.size
        with tempfile.NamedTemporaryFile(delete=False, suffix=".png", dir="jobs") as temp_file:
            temp_path = temp_file.name
        normalized_image.save(temp_path, format="PNG")
        return {
            "width": width,
            "height": height,
            "candidates": await run_in_threadpool(_adaylari_bul, temp_path),
        }
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


# 1. ENDPOINT: Tutanak Yükleme -> OCR + Multimodal JSON + Prompt Üretimi
@app.post("/api/analyze")
async def analyze_report(
    file: UploadFile = File(...),
    redactions: str = Form("[]"),
    privacy_confirmed: bool = Form(False),
):
    if not privacy_confirmed:
        raise HTTPException(status_code=400, detail="Analizden önce maskeleme önizlemesini onaylayın.")
    image_bytes = await _read_image_upload(file)
    try:
        redaction_boxes = json.loads(redactions)
    except json.JSONDecodeError:
        raise HTTPException(status_code=422, detail="Maskeleme alanları geçersiz.")
    if not isinstance(redaction_boxes, list):
        raise HTTPException(status_code=422, detail="Maskeleme alanları geçersiz.")
    _analiz_hakki_kullan()
    return await run_in_threadpool(_create_report_job, image_bytes, redaction_boxes)


@app.post("/api/analyze/manual")
async def analyze_manual_report(sahne: Sahne):
    if _kisisel_veri_iceriyor(sahne):
        raise HTTPException(
            status_code=422,
            detail="Manuel girişte kimlik, telefon, e-posta, plaka veya ad-soyad gibi kişisel bilgileri kullanmayın.",
        )
    job_id = str(uuid.uuid4())[:8]
    job_dir = os.path.join("jobs", job_id)
    os.makedirs(job_dir, exist_ok=True)
    return _create_scene_job(job_id, job_dir, sahne, kaynak="manuel")


# Kullanıcı sahneyi düzelttikçe statik önizlemeyi yeniler (video üretmeden, ~1 sn)
@app.post("/api/preview/{job_id}")
async def update_preview(job_id: str, req: SahneIstegi):
    job_dir = _job_dir(job_id)
    if _kisisel_veri_iceriyor(req.sahne):
        raise HTTPException(status_code=422, detail="Sahne bilgilerinde kişisel veri kullanmayın.")
    durum = _durumu_oku(job_dir)
    if _uretim_suruyor(durum):
        raise HTTPException(status_code=409, detail="Video üretilirken sahne değiştirilemez.")
    durum["sahne"] = req.sahne.model_dump()
    durum["onizleme_url"] = _sahneyi_kaydet(job_id, job_dir, req.sahne)
    durumu_kaydet(job_dir, durum)
    return {"sahne": durum["sahne"], "onizleme_url": durum["onizleme_url"]}


# Arka Plan Video Render Görevi
def arka_planda_video_uret(job_id: str, sahne_verisi: dict):
    """1) Kuşbakışı kesin simülasyon, 2) adli animasyon tarzı 3D video."""
    job_dir = os.path.join("jobs", job_id)
    mevcut_durum = _durumu_oku(job_dir)

    try:
        sahne = Sahne.model_validate(sahne_verisi)
        with open(os.path.join(job_dir, "2_sahne_onayli.json"), "w", encoding="utf-8") as f:
            json.dump(sahne.model_dump(), f, ensure_ascii=False, indent=2)

        with _render_semaforu:
            rapor = render_video(sahne, os.path.join(job_dir, "output.mp4"))
            render_video_3b(sahne, os.path.join(job_dir, "sahne_3b.mp4"))

        mevcut_durum.update(status="completed", sahne=sahne.model_dump(), rapor=rapor, error=None,
                            video_url=_dosya_url(job_id, "output.mp4"),
                            video_3b_url=_dosya_url(job_id, "sahne_3b.mp4"))
        durumu_kaydet(job_dir, mevcut_durum)

    except Exception as e:
        mevcut_durum["status"] = "failed"
        mevcut_durum["error"] = str(e)
        durumu_kaydet(job_dir, mevcut_durum)


# 2. ENDPOINT: Onaylanan Sahneden Asenkron Video Render Başlatma
@app.post("/api/render/{job_id}")
async def start_render(job_id: str, req: SahneIstegi, background_tasks: BackgroundTasks):
    job_dir = _job_dir(job_id)
    if _kisisel_veri_iceriyor(req.sahne):
        raise HTTPException(status_code=422, detail="Sahne bilgilerinde kişisel veri kullanmayın.")
    durum = _durumu_oku(job_dir)
    if _uretim_suruyor(durum):
        raise HTTPException(status_code=409, detail="Bu iş için video zaten üretiliyor.")

    durum.update(status="rendering", sahne=req.sahne.model_dump(), video_url=None, video_3b_url=None,
                 rapor=None, error=None)
    durumu_kaydet(job_dir, durum)

    background_tasks.add_task(arka_planda_video_uret, job_id, req.sahne.model_dump())
    return {"job_id": job_id, "status": "rendering"}


# 3. ENDPOINT: Render Durumu Sorgulama (Polling)
@app.get("/api/status/{job_id}")
async def get_status(job_id: str):
    return _durumu_oku(_job_dir(job_id))


# Derlenmiş ön yüz (varsa) aynı adresten sunulur. Tüm API rotalarından SONRA bağlanmalıdır.
if os.path.isdir(ON_YUZ_KLASORU):
    app.mount("/", StaticFiles(directory=ON_YUZ_KLASORU, html=True), name="on_yuz")
