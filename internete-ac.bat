@echo off
setlocal
cd /d "%~dp0"
if not exist cloudflared.exe (
  echo cloudflared.exe indiriliyor - kaynak: github.com/cloudflare/cloudflared, Windows amd64
  curl.exe -L -o cloudflared.exe https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe
  if errorlevel 1 echo Indirme basarisiz. & pause & exit /b 1
)
echo.
echo Tunel aciliyor. Asagida gorunen https://....trycloudflare.com adresi internete aciktir, parola ile korunur.
echo Kapatmak icin bu pencereyi kapatin. Once baslat.bat calismis olmali.
cloudflared.exe tunnel --url http://localhost:8000
pause
