@echo off
:: ============================================================
::  JARVIS — Windows Service Uninstaller
:: ============================================================
SETLOCAL

SET NSSM=C:\nssm\win64\nssm.exe
SET SERVICE_NAME=JarvisAI

net session >nul 2>&1
IF ERRORLEVEL 1 (
    ECHO [ERROR] Must run as Administrator.
    PAUSE
    EXIT /B 1
)

ECHO Stopping and removing JARVIS service...
"%NSSM%" stop %SERVICE_NAME%
"%NSSM%" remove %SERVICE_NAME% confirm

ECHO JARVIS service removed.
PAUSE
