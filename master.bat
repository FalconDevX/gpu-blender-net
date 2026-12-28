@echo off
title Farma Blender - MASTER
cd /d "%~dp0"
set "PY="
for /d %%V in ("%ProgramFiles%\Blender Foundation\Blender *") do for /d %%P in ("%%V\*") do if exist "%%P\python\bin\python.exe" set "PY=%%P\python\bin\python.exe"
if not defined PY (
  echo Nie widze Blendera w "%ProgramFiles%\Blender Foundation".
  pause
  exit /b 1
)
netsh advfirewall firewall show rule name="Farma Blender" >nul 2>&1
if errorlevel 1 (
  echo Windows zapyta o zgode: inne komputery w Twojej sieci musza miec dostep do portu 8765.
  powershell -NoProfile -Command "Start-Process netsh -Verb RunAs -Wait -ArgumentList 'advfirewall firewall add rule name=\"Farma Blender\" dir=in action=allow protocol=TCP localport=8765 remoteip=localsubnet'"
)
"%PY%" farma\master.py
pause
