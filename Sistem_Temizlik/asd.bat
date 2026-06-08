@echo off
title Windows Temizlik
color 0A

echo.
echo ================================
echo      TEMIZLIK BASLADI
echo ================================
echo.

:: TARAYICILARI KAPAT
taskkill /f /im chrome.exe >nul 2>&1
taskkill /f /im msedge.exe >nul 2>&1
taskkill /f /im firefox.exe >nul 2>&1
taskkill /f /im opera.exe >nul 2>&1

echo Tarayicilar kapatildi.
echo.

:: TEMP
echo TEMP temizleniyor...
del /f /s /q "C:\Users\Topya\AppData\Local\Temp\*" >nul 2>&1
for /d %%x in ("C:\Users\Topya\AppData\Local\Temp\*") do rd /s /q "%%x"

:: WINDOWS TEMP
echo Windows Temp temizleniyor...
del /f /s /q "C:\Windows\Temp\*" >nul 2>&1
for /d %%x in ("C:\Windows\Temp\*") do rd /s /q "%%x"

:: PREFETCH
echo Prefetch temizleniyor...
del /f /s /q "C:\Windows\Prefetch\*" >nul 2>&1
for /d %%x in ("C:\Windows\Prefetch\*") do rd /s /q "%%x"

:: RECENT
echo Recent temizleniyor...
del /f /s /q "C:\Users\Topya\AppData\Roaming\Microsoft\Windows\Recent\*" >nul 2>&1
for /d %%x in ("C:\Users\Topya\AppData\Roaming\Microsoft\Windows\Recent\*") do rd /s /q "%%x"

:: AUTOMATIC DESTINATIONS
echo Quick Access temizleniyor...
del /f /s /q "C:\Users\Topya\AppData\Roaming\Microsoft\Windows\Recent\AutomaticDestinations\*" >nul 2>&1
del /f /s /q "C:\Users\Topya\AppData\Roaming\Microsoft\Windows\Recent\CustomDestinations\*" >nul 2>&1

:: INTERNET CACHE
echo Internet cache temizleniyor...
del /f /s /q "C:\Users\Topya\AppData\Local\Microsoft\Windows\INetCache\*" >nul 2>&1

:: HISTORY
echo History temizleniyor...
del /f /s /q "C:\Users\Topya\AppData\Local\Microsoft\Windows\History\*" >nul 2>&1

:: WEBCACHE
echo WebCache temizleniyor...
del /f /s /q "C:\Users\Topya\AppData\Local\Microsoft\Windows\WebCache\*" >nul 2>&1

:: CHROME CACHE
echo Chrome cache temizleniyor...
del /f /s /q "C:\Users\Topya\AppData\Local\Google\Chrome\User Data\Default\Cache\*" >nul 2>&1
del /f /s /q "C:\Users\Topya\AppData\Local\Google\Chrome\User Data\Default\Code Cache\*" >nul 2>&1

:: EDGE CACHE
echo Edge cache temizleniyor...
del /f /s /q "C:\Users\Topya\AppData\Local\Microsoft\Edge\User Data\Default\Cache\*" >nul 2>&1
del /f /s /q "C:\Users\Topya\AppData\Local\Microsoft\Edge\User Data\Default\Code Cache\*" >nul 2>&1

:: FIREFOX CACHE
echo Firefox cache temizleniyor...
rd /s /q "C:\Users\Topya\AppData\Local\Mozilla\Firefox\Profiles" >nul 2>&1

:: WINDOWS LOGS
echo Windows Logs temizleniyor...
del /f /s /q "C:\Windows\Logs\*" >nul 2>&1

:: WER
echo Crash logs temizleniyor...
del /f /s /q "C:\ProgramData\Microsoft\Windows\WER\*" >nul 2>&1

:: WINDOWS UPDATE CACHE
echo Windows Update cache temizleniyor...
del /f /s /q "C:\Windows\SoftwareDistribution\Download\*" >nul 2>&1
for /d %%x in ("C:\Windows\SoftwareDistribution\Download\*") do rd /s /q "%%x"

:: DNS CACHE
echo DNS temizleniyor...
ipconfig /flushdns

:: GERI DONUSUM KUTUSU
echo Geri donusum kutusu temizleniyor...
PowerShell.exe -Command "Clear-RecycleBin -Force" >nul 2>&1

:: INTERNET EXPLORER CACHE
RunDll32.exe InetCpl.cpl,ClearMyTracksByProcess 255

echo.
echo ================================
echo     TEMIZLIK TAMAMLANDI
echo ================================
echo.

pause