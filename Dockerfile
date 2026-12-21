# ---- 1) Ön yüzü derle (React + Vite) ----
FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Boş değer: ön yüz API'yi kendi adresinden (göreli /api/...) çağırır.
ENV VITE_API_BASE=""
RUN npm run build

# ---- 2) Arka uç + derlenmiş ön yüz ----
# NEDEN Ubuntu (python:slim DEĞİL): libpaddle.so kendi zlib kopyasını dışa açıyor (inflateReset2 vb.).
# python:3.12-slim'de import sırasında "Segmentation fault (inflateReset2)" çıktı; büyük olasılıkla resmi Python
# imajında zlib ayrı bir modül olduğu için paddle'ın kopyasıyla çakışıyor. Ubuntu'nun Python'unda zlib yerleşiktir
# ve bu yapılandırmada import/PNG/zlib testleri geçti.
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
# opencv/paddle için sistem kütüphaneleri, videodaki yazılar için DejaVu yazı tipi
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3.12 python3.12-venv ca-certificates \
      libgl1 libglib2.0-0t64 libgomp1 fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

# Çoğu barındırma servisi konteyneri root olmayan kullanıcıyla çalıştırır (ubuntu imajındaki 1000 numaralı kullanıcı silinir)
RUN userdel -r ubuntu 2>/dev/null; useradd -m -u 1000 kaza
RUN python3.12 -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH \
    HOME=/home/kaza \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ON_YUZ_KLASORU=/app/static \
    API_TABANI=""
WORKDIR /app

COPY backend/requirements.docker.txt .
RUN pip install --no-cache-dir -r requirements.docker.txt

COPY --chown=kaza:kaza backend/ ./
COPY --chown=kaza:kaza --from=ui /ui/dist ./static
RUN mkdir -p /app/jobs && chown -R kaza:kaza /app /home/kaza

USER kaza

# Bağımlılıklar ve zlib çakışması: hata varsa burada, model indirmeden önce görünür
RUN python -c "import paddle, paddleocr, cv2, shapely, imageio_ffmpeg, fastapi, zlib, io; zlib.decompress(zlib.compress(b'kaza'*100)); from PIL import Image; b=io.BytesIO(); Image.new('RGB',(20,20)).save(b,'PNG'); Image.open(io.BytesIO(b.getvalue())).load(); print('importlar ve zlib tamam')"

# OCR modellerini şimdi indir: ilk istekte indirme/bekleme olmasın, sunucu internetsiz de çalışsın.
RUN python -c "from paddleocr import PaddleOCR; PaddleOCR(use_angle_cls=True, lang='tr')"

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('PORT','8000'))"

# PORT değişkenini veren platformlar (Render, Railway, Cloud Run...) için sh ile genişletilir.
# Tek işçi: OCR modeli bellekte bir kez tutulur, işler arka plan iş parçacıklarında çalışır.
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
