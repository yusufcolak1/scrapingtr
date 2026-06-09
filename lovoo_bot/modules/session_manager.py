"""
session_manager.py — ID toplama hesabı için interaktif 2FA oturum yöneticisi.

Akış:
  1. Playwright tarayıcısını GÖRÜNEBİLİR modda açar
  2. Lovoo'ya e-posta + şifre ile giriş yapar
  3. 2FA ekranı gelirse GUI callback'i tetikler → kullanıcı kodu girer
  4. Kod girilince tarayıcıya aktarır, doğrulama tamamlar
  5. Oturum cookie'lerini JSON dosyasına kaydeder
  6. Sonraki scraper çalışmalarında cookie'leri yükleyerek giriş atlanır
"""

import os
import json
import time
import random
import threading
from typing import Optional, Callable

try:
    from playwright.sync_api import sync_playwright, Page, TimeoutError as PWTimeout
    _PW_AVAILABLE = True
except ImportError:
    _PW_AVAILABLE = False

import sys

if getattr(sys, 'frozen', False):
    ROOT = os.path.join(os.path.dirname(sys.executable), 'lovoo_bot')
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SESSION_FILE = os.path.join(ROOT, 'data', 'scraper_session.json')

LOVOO_URL        = 'https://app.lovoo.com'
LOGIN_EMAIL_URL  = '/get-started/email/login'
CONFIRM_CODE_URL = '/get-started/confirm-code'


class SessionManager:
    """
    ID toplama hesabının oturumunu yönetir.
    GUI thread'inden çağrılır; 2FA kodu için callback kullanır.
    """

    def __init__(self, log_callback: Optional[Callable] = None):
        self.log        = log_callback or (lambda msg, level='info': None)
        self._email     = ''
        self._password  = ''
        self._session_ok = False
        self._lock      = threading.Lock()

    # ─────────────────────────────────────────────────────────────────
    # Hesap bilgisi
    # ─────────────────────────────────────────────────────────────────

    def set_credentials(self, email: str, password: str):
        self._email    = email.strip()
        self._password = password.strip()
        self._session_ok = False

    def get_email(self) -> str:
        return self._email

    def is_ready(self) -> bool:
        """Oturum dosyası mevcut ve hesap ayarlıysa True."""
        return bool(self._email) and os.path.exists(SESSION_FILE)

    def clear_session(self):
        """Kaydedilmiş oturumu sil."""
        if os.path.exists(SESSION_FILE):
            os.remove(SESSION_FILE)
        self._session_ok = False
        self.log("Scraper oturumu temizlendi.", 'info')

    # ─────────────────────────────────────────────────────────────────
    # İnteraktif Bağlantı (2FA dahil)
    # ─────────────────────────────────────────────────────────────────

    def connect_interactive(
        self,
        twofa_code_callback: Callable[[], Optional[str]],
        on_success: Optional[Callable] = None,
        on_failure: Optional[Callable] = None,
    ):
        """
        GÖRÜNEBİLİR tarayıcıda Lovoo'ya bağlanır.
        2FA ekranı gelirse twofa_code_callback() çağrılır
        → kullanıcı GUI'de kodu girer → kod tarayıcıya aktarılır.

        Args:
            twofa_code_callback : () -> str | None   (GUI dialog açar)
            on_success          : () -> None          (başarı callback)
            on_failure          : (msg) -> None       (hata callback)
        """
        if not _PW_AVAILABLE:
            msg = "Playwright kurulu değil! pip install playwright"
            self.log(msg, 'error')
            if on_failure:
                on_failure(msg)
            return

        if not self._email or not self._password:
            msg = "E-posta veya şifre boş!"
            self.log(msg, 'error')
            if on_failure:
                on_failure(msg)
            return

        def _run():
            playwright = None
            browser    = None
            try:
                playwright = sync_playwright().start()
                # Görünür mod (headless=False) — kullanıcı ne olduğunu görsün
                browser = playwright.chromium.launch(headless=False)
                context = browser.new_context(
                    ignore_https_errors=True,
                    user_agent=(
                        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                        'AppleWebKit/537.36 (KHTML, like Gecko) '
                        'Chrome/124.0.0.0 Safari/537.36'
                    ),
                    viewport={'width': 1280, 'height': 800},
                )

                # Mevcut cookie varsa yükle (hızlı re-check)
                if os.path.exists(SESSION_FILE):
                    try:
                        with open(SESSION_FILE, 'r', encoding='utf-8') as f:
                            cookies = json.load(f)
                        context.add_cookies(cookies)
                        self.log("Mevcut oturum cookie'leri yüklendi.", 'info')
                    except Exception:
                        pass

                page = context.new_page()
                page.set_default_timeout(30_000)

                # Anasayfaya git ve oturum geçerliliğini kontrol et
                self.log(f"Lovoo'ya bağlanılıyor: {self._email}", 'info')
                page.goto(LOVOO_URL, wait_until='domcontentloaded', timeout=40_000)
                self._wait(1.5, 2.5)

                # Cookie popup
                self._accept_cookies(page)

                current_url = page.url
                # Eğer zaten giriş yapılıysa (cookie geçerliyse)
                if self._is_logged_in(page):
                    self.log("Mevcut oturum geçerli, tekrar giriş gerekmez.", 'success')
                    self._save_cookies(context)
                    self._session_ok = True
                    if on_success:
                        on_success()
                    browser.close()
                    playwright.stop()
                    return

                # Giriş yap
                ok = self._do_login(page, twofa_code_callback)
                if not ok:
                    msg = f"Giriş başarısız: {self._email}"
                    self.log(msg, 'error')
                    if on_failure:
                        on_failure(msg)
                    browser.close()
                    playwright.stop()
                    return

                # Cookie'leri kaydet
                self._save_cookies(context)
                self._session_ok = True
                self.log(
                    f"Oturum başarıyla kuruldu ve kaydedildi: {self._email}",
                    'success'
                )
                if on_success:
                    on_success()

            except Exception as e:
                msg = f"Bağlantı hatası: {e}"
                self.log(msg, 'error')
                if on_failure:
                    on_failure(msg)
            finally:
                try:
                    if browser:    browser.close()
                    if playwright: playwright.stop()
                except Exception:
                    pass

        t = threading.Thread(target=_run, daemon=True)
        t.start()

    # ─────────────────────────────────────────────────────────────────
    # Scraper için cookie context
    # ─────────────────────────────────────────────────────────────────

    def load_cookies_into_context(self, context) -> bool:
        """Kaydedilmiş cookie'leri Playwright context'e yükle."""
        if not os.path.exists(SESSION_FILE):
            return False
        try:
            with open(SESSION_FILE, 'r', encoding='utf-8') as f:
                cookies = json.load(f)
            context.add_cookies(cookies)
            self.log(f"Scraper oturumu cookie'lerden yüklendi ({len(cookies)} cookie).", 'info')
            return True
        except Exception as e:
            self.log(f"Cookie yükleme hatası: {e}", 'warning')
            return False

    # ─────────────────────────────────────────────────────────────────
    # İç yardımcılar
    # ─────────────────────────────────────────────────────────────────

    def _do_login(self, page: Page, twofa_cb: Callable) -> bool:
        for attempt in range(1, 4):
            try:
                self.log(f"Giriş denemesi {attempt}/3", 'info')

                # Login sayfasına git
                page.goto(f"{LOVOO_URL}{LOGIN_EMAIL_URL}", wait_until='domcontentloaded', timeout=40_000)
                self._accept_cookies(page)
                self._wait(1, 2)

                # Email
                try:
                    page.wait_for_selector('#EMAIL', state='visible', timeout=10_000)
                except Exception:
                    # Alternatif flow — zaten bir "Add account" ekranı olabilir
                    for sel in ['input[type="email"]', 'input[name="EMAIL"]']:
                        try:
                            if page.locator(sel).first.is_visible(timeout=3000):
                                break
                        except Exception:
                            pass

                for sel in ['#EMAIL', 'input[name="EMAIL"]', 'input[type="email"]']:
                    try:
                        el = page.locator(sel).first
                        if el.is_visible(timeout=2000):
                            el.click()
                            self._wait(0.3, 0.6)
                            el.fill(self._email)
                            break
                    except Exception:
                        pass
                self._wait(0.5, 1)

                # Şifre
                for sel in ['#PASSWORD', 'input[name="PASSWORD"]', 'input[type="password"]']:
                    try:
                        el = page.locator(sel).first
                        if el.is_visible(timeout=2000):
                            el.click()
                            self._wait(0.3, 0.6)
                            el.fill(self._password)
                            break
                    except Exception:
                        pass
                self._wait(0.5, 1)

                # Sign in
                page.locator('button:has-text("Sign in")').first.click()
                self._wait(3, 5)

                # ── 2FA Ekranı Kontrolü ────────────────────────────────
                if self._is_two_factor_screen(page):
                    self.log(
                        "✉ 2FA ekranı geldi! E-postanıza gelen "
                        "6 haneli kodu GUI penceresine girin.", 'warning'
                    )
                    # GUI'den kodu al (callback blocking değil — threading.Event)
                    code = twofa_cb()
                    if not code or not code.strip():
                        self.log("2FA kodu girilmedi, iptal edildi.", 'error')
                        return False

                    code = code.strip()
                    self.log(f"2FA kodu alındı: {code} — giriliyor...", 'info')

                    entered = self._enter_2fa(page, code)
                    if not entered:
                        self.log("2FA kodu girilemedi!", 'error')
                        continue
                    self._wait(3, 5)

                # Giriş başarısı kontrolü
                if self._is_logged_in(page):
                    return True

                self.log(f"Giriş henüz onaylanmadı, URL: {page.url}", 'warning')

            except Exception as e:
                self.log(f"Giriş hatası ({attempt}): {e}", 'error')

        return False

    def _is_logged_in(self, page: Page) -> bool:
        url = page.url
        return (
            'app.lovoo.com' in url
            and 'get-started' not in url
            and 'login' not in url
            and 'confirm-code' not in url
        )

    def _is_two_factor_screen(self, page: Page) -> bool:
        try:
            if CONFIRM_CODE_URL.lstrip('/') in page.url:
                return True
            for sel in [
                'input#CODE',
                'input[placeholder="6-digit code"]',
                'input[placeholder*="digit" i]',
            ]:
                try:
                    if page.locator(sel).first.is_visible(timeout=1500):
                        return True
                except Exception:
                    pass
        except Exception:
            pass
        return False

    def _enter_2fa(self, page: Page, code: str) -> bool:
        for sel in [
            'input#CODE',
            'input[placeholder="6-digit code"]',
            'input[placeholder*="digit" i]',
            'input[maxlength="6"]',
        ]:
            try:
                el = page.locator(sel).first
                if el.is_visible(timeout=2000):
                    el.fill('')
                    el.type(code, delay=100)
                    self._wait(0.5, 1)
                    # Submit
                    for btn in [
                        'button[data-testid="mfa-confirm-code-submit-button"]',
                        'button:has-text("Continue")',
                        'button:has-text("Weiter")',
                        'button[type="submit"]',
                    ]:
                        try:
                            b = page.locator(btn).first
                            if b.is_visible(timeout=2000):
                                b.click()
                                return True
                        except Exception:
                            pass
                    el.press('Enter')
                    return True
            except Exception:
                continue
        return False

    def _accept_cookies(self, page: Page):
        for sel in [
            '#onetrust-accept-btn-handler',
            'button:has-text("Allow All")',
            'button:has-text("Accept All")',
            'button:has-text("Alle akzeptieren")',
        ]:
            try:
                el = page.locator(sel).first
                if el.is_visible(timeout=2000):
                    el.click()
                    self._wait(0.5, 1)
                    break
            except Exception:
                pass

    def _save_cookies(self, context):
        try:
            os.makedirs(os.path.dirname(SESSION_FILE), exist_ok=True)
            cookies = context.cookies()
            with open(SESSION_FILE, 'w', encoding='utf-8') as f:
                json.dump(cookies, f, ensure_ascii=False, indent=2)
            self.log(f"{len(cookies)} cookie kaydedildi → {SESSION_FILE}", 'success')
        except Exception as e:
            self.log(f"Cookie kaydedilemedi: {e}", 'error')

    def _wait(self, min_s: float, max_s: float):
        time.sleep(random.uniform(min_s, max_s))
