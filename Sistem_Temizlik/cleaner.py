import os
import shutil
import subprocess
from pathlib import Path
import ctypes
import sys

is_silent = "--silent" in sys.argv or "--bot" in sys.argv

# =========================
# YÖNETİCİ KONTROLÜ
# =========================

def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except:
        return False

if not is_admin():
    print("Bu script yönetici olarak çalıştırılmalı.")
    if not is_silent:
        input("ENTER...")
        exit()
    else:
        print("Bot/Sessiz modda çalışıyor: Yönetici hakları yok, sadece kullanıcı düzeyindeki klasörler temizlenecek.")

# =========================
# GÜVENLİ SİLME
# =========================

def delete_item(path):
    try:
        if os.path.isfile(path) or os.path.islink(path):
            try:
                os.chmod(path, 0o777)
            except:
                pass
            os.remove(path)

        elif os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)

        if not is_silent:
            print(f"[SİLİNDİ] {path}")

    except PermissionError:
        pass
    except OSError as e:
        # WinError 32: Dosya başka bir işlem tarafından kullanılıyor (sharing violation)
        if getattr(e, 'winerror', None) == 32 or e.errno == 13:
            pass
        else:
            print(f"[HATA] {path} -> {e}")
    except Exception as e:
        print(f"[HATA] {path} -> {e}")

# =========================
# KLASÖR TEMİZLEME
# =========================

def clear_folder(folder):
    folder = Path(folder)

    if not folder.exists():
        print(f"[YOK] {folder}")
        return

    print(f"\n[TEMİZLENİYOR] {folder}")

    try:
        for item in folder.iterdir():
            delete_item(str(item))
    except Exception as e:
        print(f"[ERİŞİM HATASI] {folder} -> {e}")

# =========================
# IE / INTERNET CACHE
# =========================

def clear_ie_data():

    commands = [
        'RunDll32.exe InetCpl.cpl,ClearMyTracksByProcess 1',
        'RunDll32.exe InetCpl.cpl,ClearMyTracksByProcess 2',
        'RunDll32.exe InetCpl.cpl,ClearMyTracksByProcess 8',
        'RunDll32.exe InetCpl.cpl,ClearMyTracksByProcess 16',
        'RunDll32.exe InetCpl.cpl,ClearMyTracksByProcess 32',
        'RunDll32.exe InetCpl.cpl,ClearMyTracksByProcess 255'
    ]

    for cmd in commands:
        try:
            subprocess.run(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            print(f"[OK] {cmd}")
        except Exception as e:
            print(f"[HATA] {cmd} -> {e}")

# =========================
# USERNAME
# =========================

try:
    username = os.getlogin()
except Exception:
    import getpass
    username = getpass.getuser()

# =========================
# DİZİNLER (Dinamik)
# =========================

local_appdata = os.environ.get('LOCALAPPDATA', rf"C:\Users\{username}\AppData\Local")
appdata = os.environ.get('APPDATA', rf"C:\Users\{username}\AppData\Roaming")
user_profile = os.environ.get('USERPROFILE', rf"C:\Users\{username}")

paths = [
    # TEMP
    os.path.join(local_appdata, "Temp"),
    os.path.join(local_appdata, "Tmp"),
    r"C:\Windows\Temp",
]

if is_admin():
    paths.extend([
        r"C:\Windows\Prefetch",
        r"C:\ProgramData\Microsoft\Windows\WER",
        r"C:\Windows\Logs",
        r"C:\Windows\SoftwareDistribution\Download",
    ])

paths.extend([
    # RECENT
    os.path.join(appdata, r"Microsoft\Windows\Recent"),

    # QUICK ACCESS
    os.path.join(appdata, r"Microsoft\Windows\Recent\AutomaticDestinations"),
    os.path.join(appdata, r"Microsoft\Windows\Recent\CustomDestinations"),

    # INTERNET CACHE
    os.path.join(local_appdata, r"Microsoft\Windows\INetCache"),
    os.path.join(local_appdata, r"Microsoft\Windows\History"),
    os.path.join(local_appdata, r"Microsoft\Windows\WebCache"),

    # CHROME CACHE
    os.path.join(local_appdata, r"Google\Chrome\User Data\Default\Cache"),
    os.path.join(local_appdata, r"Google\Chrome\User Data\Default\Code Cache"),

    # EDGE CACHE
    os.path.join(local_appdata, r"Microsoft\Edge\User Data\Default\Cache"),
    os.path.join(local_appdata, r"Microsoft\Edge\User Data\Default\Code Cache"),

    # FIREFOX CACHE
    os.path.join(local_appdata, r"Mozilla\Firefox\Profiles"),
])

# =========================
# TARAYICILARI KAPAT
# =========================

browsers = [
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "opera.exe",
]

for browser in browsers:
    subprocess.run(f"taskkill /f /im {browser}", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# =========================
# TEMİZLİK
# =========================

print("\n===== TEMİZLİK BAŞLADI =====\n")

for p in paths:
    clear_folder(p)

# INTERNET EXPLORER CACHE
clear_ie_data()

# DNS CACHE
try:
    subprocess.run("ipconfig /flushdns", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("\n[OK] DNS cache temizlendi")
except:
    pass

# Geri Dönüşüm Kutusu
try:
    subprocess.run(
        'PowerShell.exe -Command "Clear-RecycleBin -Force"',
        shell=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    print("[OK] Geri dönüşüm kutusu temizlendi")
except:
    pass

if not is_silent:
    input("\nÇıkmak için ENTER...")