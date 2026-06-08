@echo off
REM ============================================================
REM  NotaFlow - OPERACAO (uso real)
REM  Sobe API + worker em segundo plano e abre o painel do operador.
REM  Ambiente embutido; NAO apaga dados (a fila persiste).
REM ============================================================
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "PYTHONUTF8=1"

set "PY=%~dp0.venv\Scripts\python.exe"
set "TESSDATA_PREFIX=%LOCALAPPDATA%\tessdata"
if exist "%ProgramFiles%\Tesseract-OCR\tesseract.exe" set "PATH=%ProgramFiles%\Tesseract-OCR;%PATH%"
for /f "delims=" %%F in ('dir /b /s "%LOCALAPPDATA%\Microsoft\WinGet\Packages\oschwartz10612.Poppler_*\pdfinfo.exe" 2^>nul') do set "PATH=%%~dpF;%PATH%"

"%PY%" -m notaflow doctor
if errorlevel 1 (
  echo.
  echo Faltam dependencias. Vou instalar sozinho ^(o Windows pode pedir permissao - clique Sim^)...
  echo.
  "%PY%" -m notaflow setup
  echo.
  echo Instalacao concluida. Feche esta janela e clique no iniciar de novo.
  pause
  exit /b 0
)

"%PY%" -m notaflow init-db
start "NotaFlow API" /min "%PY%" -m notaflow api
start "NotaFlow Worker" /min "%PY%" -m notaflow worker
timeout /t 4 /nobreak >nul
"%PY%" -m notaflow painel
