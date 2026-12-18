@echo off
rem Double-click to run Mizan on this computer: installs what is missing, then opens the website.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows\start-mizan.ps1" %*
if errorlevel 1 pause
