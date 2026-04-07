@echo off
ECHO ============================================
ECHO  JARVIS — Dependency Setup Script
ECHO ============================================
ECHO.

:: Check Python
python --version >nul 2>&1
IF ERRORLEVEL 1 (
    ECHO [ERROR] Python not found. Install from https://python.org
    PAUSE
    EXIT /B 1
)

ECHO [OK] Python found
ECHO.

:: Install pip deps
ECHO Installing Python dependencies...
pip install -r requirements.txt
IF ERRORLEVEL 1 (
    ECHO [ERROR] pip install failed. Check requirements.txt
    PAUSE
    EXIT /B 1
)

ECHO.
ECHO [OK] Python dependencies installed.
ECHO.

:: Check Ollama
ECHO Checking Ollama...
ollama --version >nul 2>&1
IF ERRORLEVEL 1 (
    ECHO [WARNING] Ollama not found.
    ECHO   Install from: https://ollama.com/download
    ECHO   Then run: ollama pull llama3
) ELSE (
    ECHO [OK] Ollama found.
    ECHO.
    ECHO Pulling llama3 model (this may take a while)...
    ollama pull llama3
)

ECHO.
ECHO ============================================
ECHO  Setup complete! Run JARVIS with:
ECHO  python main.py --mode text
ECHO ============================================
PAUSE
