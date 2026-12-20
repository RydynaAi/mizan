@echo off
rem Light setup for small disks (about 7 GB): small model, no PyTorch. Same website.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows\start-mizan.ps1" -Lite %*
if errorlevel 1 pause
