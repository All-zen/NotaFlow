@echo off
REM ============================================================
REM  NotaFlow - verificar pre-requisitos (Tesseract/Poppler/Chrome/Excel)
REM  Ambiente embutido: aponta direto pros binarios ja instalados.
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
echo.
pause
