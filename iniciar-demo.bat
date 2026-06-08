@echo off
REM ============================================================
REM  NotaFlow - DEMO (um clique)
REM  Ambiente embutido (Tesseract/Poppler/tessdata) + estado limpo.
REM  Sobe: portal fake + API + worker + coleta Selenium + painel.
REM ============================================================
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"

set "PY=%~dp0.venv\Scripts\python.exe"
set "TESSDATA_PREFIX=%LOCALAPPDATA%\tessdata"
if exist "%ProgramFiles%\Tesseract-OCR\tesseract.exe" set "PATH=%ProgramFiles%\Tesseract-OCR;%PATH%"
for /f "delims=" %%F in ('dir /b /s "%LOCALAPPDATA%\Microsoft\WinGet\Packages\oschwartz10612.Poppler_*\pdfinfo.exe" 2^>nul') do set "PATH=%%~dpF;%PATH%"

REM a demo sempre comeca limpa (apaga jobs/arquivos da rodada anterior)
if exist "notaflow.db" del /q "notaflow.db" "notaflow.db-wal" "notaflow.db-shm" 2>nul
if exist "downloads" rmdir /s /q "downloads" 2>nul

"%PY%" -m notaflow doctor
if errorlevel 1 (
  echo.
  echo Faltam dependencias. Vou instalar sozinho ^(o Windows pode pedir permissao - clique Sim^)...
  echo.
  "%PY%" -m notaflow setup
  echo.
  echo Instalacao concluida. Feche esta janela e clique no iniciar-demo de novo.
  pause
  exit /b 0
)

"%PY%" -m notaflow demo --chaos
pause
