@echo off
:: ============================================================
::  JARVIS — Windows Service Installer (via NSSM)
::  Registers JARVIS to start automatically with Windows.
:: ============================================================
SETLOCAL

SET NSSM=C:\nssm\win64\nssm.exe
SET SERVICE_NAME=JarvisAI
SET PYTHON=%~dp0.venv\Scripts\python.exe
IF NOT EXIST "%PYTHON%" SET PYTHON=python
SET JARVIS_DIR=%~dp0
SET JARVIS_MAIN=%JARVIS_DIR%core\watchdog.py

ECHO ============================================
ECHO  JARVIS — Service Installation
ECHO ============================================
ECHO.

:: Check NSSM
IF NOT EXIST "%NSSM%" (
    ECHO [ERROR] NSSM not found at %NSSM%
    ECHO.
    ECHO Download NSSM from https://nssm.cc/download
    ECHO Extract to C:\nssm\
    PAUSE
    EXIT /B 1
)

:: Check if running as admin
net session >nul 2>&1
IF ERRORLEVEL 1 (
    ECHO [ERROR] Must run as Administrator.
    ECHO Right-click this file and select "Run as administrator"
    PAUSE
    EXIT /B 1
)

:: Remove existing service if present
"%NSSM%" status %SERVICE_NAME% >nul 2>&1
IF NOT ERRORLEVEL 1 (
    ECHO Removing existing service...
    "%NSSM%" stop %SERVICE_NAME%
    "%NSSM%" remove %SERVICE_NAME% confirm
)

ECHO Installing JARVIS as Windows Service...

:: Install service
"%NSSM%" install %SERVICE_NAME% "%PYTHON%" "%JARVIS_MAIN%"

:: Configure the service
"%NSSM%" set %SERVICE_NAME% AppDirectory "%JARVIS_DIR%"
"%NSSM%" set %SERVICE_NAME% DisplayName "JARVIS AI Assistant"
"%NSSM%" set %SERVICE_NAME% Description "JARVIS local AI assistant — always-on voice assistant"
"%NSSM%" set %SERVICE_NAME% Start SERVICE_AUTO_START
"%NSSM%" set %SERVICE_NAME% AppEnvironmentExtra "PYTHONIOENCODING=utf-8"

:: Crash recovery: restart after 30s
"%NSSM%" set %SERVICE_NAME% AppThrottle 30000
"%NSSM%" set %SERVICE_NAME% AppRestartDelay 30000

:: Stdio to log files
"%NSSM%" set %SERVICE_NAME% AppStdout "%JARVIS_DIR%data\logs\service_stdout.log"
"%NSSM%" set %SERVICE_NAME% AppStderr "%JARVIS_DIR%data\logs\service_stderr.log"
"%NSSM%" set %SERVICE_NAME% AppRotateFiles 1
"%NSSM%" set %SERVICE_NAME% AppRotateOnline 1
"%NSSM%" set %SERVICE_NAME% AppRotateBytes 10485760

ECHO.
ECHO Starting service...
"%NSSM%" start %SERVICE_NAME%

ECHO.
ECHO ============================================
ECHO  JARVIS service installed and started.
ECHO  It will now start automatically on boot.
ECHO.
ECHO  To check status:  sc query JarvisAI
ECHO  To stop:          sc stop JarvisAI
ECHO  To uninstall:     run scripts\uninstall_service.bat
ECHO ============================================
PAUSE
