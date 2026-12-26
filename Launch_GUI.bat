@echo off
title UVExtractor - Audio Extractor & Mastering Suite
cd /d "%~dp0"

echo =======================================================
echo   UVExtractor - Audio Extractor & Mastering Suite
echo =======================================================
echo Launching Graphical User Interface (GUI)...
echo.

python app.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo An error occurred while launching UVExtractor.
    pause
)
