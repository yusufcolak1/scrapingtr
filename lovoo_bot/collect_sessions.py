import os
import sys
import time
import json
import random

# Proje kök dizinini sys.path'e ekleyelim
ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

try:
    from playwright.sync_api import sync_playwright, Page
except ImportError:
    print("HATA: Playwright yüklü değil! Lütfen 'pip install playwright' çalıştırın.")
    sys.exit(1)

# PyOTP import (2FA için)
try:
    import pyotp
except ImportError:
    pyotp = None

ACCOUNTS_FILE = os.path.join(ROOT, 'data', 'accounts.txt')
SESSIONS_DIR = os.path.join(ROOT, 'data', 'sessions')
os.makedirs(SESSIONS_DIR, exist_ok=True)

def load_accounts(filepath):
    accounts = []
    if not os.path.exists(filepath):
        print(f"HATA: Hesap dosyası bulunamadı: {filepath}")
        return accounts
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or '@' not in line:
                continue
            parts = line.split(':', 2)
            email = parts[0].strip()
            pwd = parts[1].strip() if len(parts) > 1 else ''
            totp_secret = parts[2].strip() if len(parts) > 2 else ''
            accounts.append({
                'email': email,
                'password': pwd,
                'totp_secret': totp_secret
            })
    return accounts

def get_totp_code(totp_secret):
    if not totp_secret:
        return None
    if len(totp_secret) == 6 and totp_secret.isdigit():
        return totp_secret
    if pyotp:
        try:
            return pyotp.TOTP(totp_secret).now()
        except Exception:
            return None
    return None

def accept_cookies(page: Page):
    for sel in [
        '#onetrust-accept-btn-handler',
        'button:has-text("Allow All")',
        'button:has-text("Accept All")',
        'button:has-text("Alle akzeptieren")',
        'button:has-text("Akzeptieren")',
    ]:
        try:
            el = page.locator(sel).first
            if el.is_visible(timeout=1500):
                el.click()
                time.sleep(0.5)
                break
        except Exception:
            pass

def is_logged_in(page: Page) -> bool:
    url = page.url.lower()
    return (
        'app.lovoo.com' in url
        and 'login' not in url
        and 'get-started' not in url
        and 'confirm-code' not in url
    )

def is_two_factor_screen(page: Page) -> bool:
    url = page.url.lower()
    if 'confirm-code' in url:
        return True
    for sel in [
        'input#CODE',
        'input[placeholder="6-digit code"]',
        'input[placeholder*="digit" i]',
        'input[maxlength="6"]',
    ]:
        try:
            if page.locator(sel).first.is_visible(timeout=1000):
                return True
        except Exception:
            pass
    return False

def enter_2fa(page: Page, code: str) -> bool:
    for sel in [
        'input#CODE',
        'input[placeholder="6-digit code"]',
        'input[placeholder*="digit" i]',
        'input[maxlength="6"]',
    ]:
        try:
            el = page.locator(sel).first
            if el.is_visible(timeout=1500):
                el.fill('')
                el.type(code, delay=100)
                time.sleep(0.5)
                for btn in [
                    'button[data-testid="mfa-confirm-code-submit-button"]',
                    'button:has-text("Continue")',
                    'button:has-text("Weiter")',
                    'button[type="submit"]',
                ]:
                    try:
                        b = page.locator(btn).first
                        if b.is_visible(timeout=1000):
                            b.click()
                            return True
                    except Exception:
                        pass
                el.press('Enter')
                return True
        except Exception:
            pass
    return False

def main():
    print("=" * 60)
    print("  LOVOO HESAP OTURUM TOPLAYICI / COOKIE COLLECTOR")
    print("=" * 60)
    print("Bu araç, data/accounts.txt dosyasındaki hesapları tek tek açıp")
    print("oturum çerezlerini (cookie) kaydedecektir. Böylece bot çalışırken")
    print("şifre/2FA aşamalarını tamamen baypas edebilir.")
    print("=" * 60)

    accounts = load_accounts(ACCOUNTS_FILE)
    if not accounts:
        print("İşlenecek hesap bulunamadı. Lütfen data/accounts.txt dosyasını kontrol edin.")
        return

    print(f"Toplam {len(accounts)} hesap yüklendi.\n")

    with sync_playwright() as playwright:
        for idx, acc in enumerate(accounts, 1):
            email = acc['email']
            safe_email = email.replace('@', '_').replace('.', '_')
            session_path = os.path.join(SESSIONS_DIR, f"session_{safe_email}.json")

            print("-" * 60)
            print(f"[{idx}/{len(accounts)}] Hesap: {email}")

            if os.path.exists(session_path):
                choice = input(f"-> Bu hesap için zaten bir oturum mevcut. Yeniden giriş yapılsın mı? [y/N]: ").strip().lower()
                if choice != 'y':
                    print("-> Pas geçildi.")
                    continue

            print("-> Tarayıcı açılıyor (görünür mod)...")
            browser = playwright.chromium.launch(headless=False)
            context = browser.new_context(
                user_agent=(
                    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                    'AppleWebKit/537.36 (KHTML, like Gecko) '
                    'Chrome/124.0.0.0 Safari/537.36'
                ),
                viewport={'width': 1280, 'height': 800}
            )
            page = context.new_page()

            try:
                # Login sayfasına git
                page.goto('https://app.lovoo.com/get-started/email/login', wait_until='domcontentloaded', timeout=30000)
                time.sleep(2)
                accept_cookies(page)

                # Email alanını doldur
                email_sels = ['#EMAIL', 'input[type="email"]', 'input[name="email"]']
                for sel in email_sels:
                    try:
                        el = page.locator(sel).first
                        if el.is_visible(timeout=2000):
                            el.fill(email)
                            break
                    except Exception:
                        pass

                # Şifre alanını doldur
                pwd_sels = ['#PASSWORD', 'input[type="password"]', 'input[name="password"]']
                for sel in pwd_sels:
                    try:
                        el = page.locator(sel).first
                        if el.is_visible(timeout=2000):
                            el.fill(acc['password'])
                            break
                    except Exception:
                        pass

                # Eğer şifre ve email doldurulduysa otomatik olarak "Giriş yap" butonuna tıkla
                for btn_sel in ['button:has-text("Sign in")', 'button:has-text("Einloggen")', 'button[type="submit"]']:
                    try:
                        btn = page.locator(btn_sel).first
                        if btn.is_visible(timeout=1500):
                            btn.click()
                            break
                    except Exception:
                        pass

                # 2FA kodu varsa ve ekranda belirdiyse otomatik gir
                time.sleep(3)
                if is_two_factor_screen(page):
                    totp = get_totp_code(acc['totp_secret'])
                    if totp:
                        print(f"-> 2FA Ekranı tespit edildi. TOTP kodu otomatik giriliyor: {totp}")
                        enter_2fa(page, totp)
                    else:
                        print("-> 2FA Ekranı geldi. Lütfen e-postanıza gelen kodu tarayıcıya manuel girin.")

                # Oturum açılana veya kullanıcı tarayıcıyı kapatana kadar bekle
                print("-> Lütfen tarayıcıda giriş işlemini tamamlayın...")
                print("-> Oturum başarıyla açıldığında sistem bunu otomatik algılayıp çerezleri kaydedecektir.")
                
                success = False
                for _ in range(120): # Maksimum 120 saniye bekle
                    time.sleep(1)
                    if is_logged_in(page):
                        success = True
                        break
                    # Eğer tarayıcı manuel kapatıldıysa
                    if browser.contexts == []:
                        break

                if success:
                    cookies = context.cookies()
                    with open(session_path, 'w', encoding='utf-8') as f:
                        json.dump(cookies, f, indent=4)
                    print(f"-> BAŞARILI: Oturum çerezleri kaydedildi ({len(cookies)} adet).")
                else:
                    print("-> HATA: Belirlenen sürede oturum açılamadı veya işlem iptal edildi.")

            except Exception as ex:
                print(f"-> İşlem sırasında hata oluştu: {ex}")
            finally:
                try:
                    browser.close()
                except Exception:
                    pass

    print("\n" + "=" * 60)
    print("Tüm hesapların işlenmesi tamamlandı!")
    print("=" * 60)

if __name__ == '__main__':
    main()
