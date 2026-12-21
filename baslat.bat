@echo off
setlocal
cd /d "%~dp0"
echo === KazaLab baslatiliyor ===
where docker >nul 2>nul || (echo Docker bulunamadi. Docker Desktop kurulu ve acik olmali. & pause & exit /b 1)
docker info >nul 2>nul || (echo Docker calismiyor. Docker Desktop'i acin, motor hazir olunca bu dosyayi tekrar calistirin. & pause & exit /b 1)
if not exist .env (
  copy .env.example .env >nul
  echo .env dosyasi olusturuldu.
)
findstr /C:"buraya_" .env >nul && (echo .env icinde GEMINI_API_KEY satirina YENI anahtarinizi yazin, ERISIM_PAROLASI satirina uzun bir parola yazin, kaydedip bu dosyayi tekrar calistirin. & start notepad .env & pause & exit /b 1)
findstr /R /C:"^ERISIM_PAROLASI=$" .env >nul && (echo .env icinde ERISIM_PAROLASI bos. Uzun bir parola yazip kaydedin, sonra bu dosyayi tekrar calistirin. & start notepad .env & pause & exit /b 1)
echo Imaj derleniyor. Ilk seferde 5-15 dakika surer, pencereyi kapatmayin. Ayrinti build.log dosyasina yaziliyor.
docker compose build --progress=plain > build.log 2>&1
if errorlevel 1 (
  echo.
  echo Derleme basarisiz. build.log dosyasinin son satirlari:
  powershell -NoProfile -Command "Get-Content build.log -Tail 40"
  echo.
  echo Bu pencereyi degil, proje klasorundeki build.log dosyasini bana iletin.
  pause
  exit /b 1
)
docker compose up -d
if errorlevel 1 (echo Baslatma basarisiz. Yukaridaki hata metnini bana iletin. & pause & exit /b 1)
echo.
echo Hazir: http://localhost:8000   kullanici: kazalab   parola: .env dosyasindaki ERISIM_PAROLASI
start http://localhost:8000
pause
