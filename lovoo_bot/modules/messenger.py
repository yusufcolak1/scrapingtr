"""
Mesaj gonderme botu.
DataManager uzerinden kalici veri okuyup yazar:
  - user_ids.json  -> gonderilecek kullanicilar
  - sent_messages.json -> gonderilenlerin kaydi
  - messages.json  -> mesaj sablonlari (rastgele secim)

2FA isteyen hesaplar otomatik olarak atlanir ve bir sonraki hesaba gecilir.
"""

import os
import time
import random
import threading
from typing import Optional, Callable
from urllib.parse import quote

from playwright.sync_api import sync_playwright, Page, TimeoutError as PWTimeout

from modules.cleaner_bridge import CleanerBridge
from modules.data_manager   import DataManager

import sys

if getattr(sys, 'frozen', False):
    ROOT = os.path.join(os.path.dirname(sys.executable), 'lovoo_bot')
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


LOVOO_PROFILE_URL = 'https://app.lovoo.com/profile/{user_id_encoded}'
MAX_RETRIES  = 3
PAGE_TIMEOUT = 30_000  # ms


class Messenger:
    def __init__(
        self,
        account_manager,
        proxy_manager,
        data_manager: Optional[DataManager]    = None,
        cleaner_bridge: Optional[CleanerBridge] = None,
        log_callback: Optional[Callable]        = None,
        progress_callback: Optional[Callable]   = None,
        stats_callback: Optional[Callable]      = None,
    ):
        self.account_manager = account_manager
        self.proxy_manager   = proxy_manager
        self.data_mgr        = data_manager or DataManager(log_callback)
        self.cleaner         = cleaner_bridge or CleanerBridge(log_callback)
        self.log      = log_callback      or (lambda msg, level='info': None)
        self.progress = progress_callback or (lambda current, total: None)
        self.stats    = stats_callback    or (lambda sent, failed, remaining: None)
        self._stop_event = threading.Event()
        self.headless = True
        self.use_cdp  = False

        # Mesaj ayarlari
        self.message_template = ''
        self.min_wait = 5
        self.max_wait = 15
        self.limit = 0

    def set_message_template(self, template: str):
        self.message_template = template.strip()

    def set_wait_range(self, min_s: int, max_s: int):
        self.min_wait = min_s
        self.max_wait = max_s

    def set_headless(self, headless: bool):
        self.headless = headless

    def set_limit(self, limit: int):
        self.limit = limit

    def stop(self):
        self._stop_event.set()
        self.log("Durdurma istegi alindi (messenger).", 'info')

    def _get_session_path(self, email: str) -> str:
        """Hesap icin cookie dosya yolunu dondur."""
        session_dir = os.path.join(ROOT, 'data', 'sessions')
        os.makedirs(session_dir, exist_ok=True)
        safe_email = email.replace('@', '_').replace('.', '_')
        return os.path.join(session_dir, f"session_{safe_email}.json")

    def _load_cookies(self, context, email: str) -> bool:
        """Varsa hesabin cookie'lerini context'e yukler."""
        session_path = self._get_session_path(email)
        if os.path.exists(session_path):
            try:
                import json
                with open(session_path, 'r', encoding='utf-8') as f:
                    cookies = json.load(f)
                if cookies:
                    context.add_cookies(cookies)
                    self.log(f"{email} için çerezler başarıyla yüklendi.", 'info')
                    return True
            except Exception as e:
                self.log(f"{email} çerez yükleme hatası: {e}", 'warning')
        return False

    def _save_cookies(self, context, email: str):
        """Hesabin mevcut cookie'lerini dosyaya kaydeder."""
        session_path = self._get_session_path(email)
        try:
            import json
            cookies = context.cookies()
            with open(session_path, 'w', encoding='utf-8') as f:
                json.dump(cookies, f, indent=4)
            self.log(f"{email} için çerezler kaydedildi.", 'info')
        except Exception as e:
            self.log(f"{email} çerez kaydetme hatası: {e}", 'warning')

    # ==================================================================
    # ANA CALISMA DONGUSU
    # ==================================================================

    def run(self):
        """Mesaj gonderme dongusu."""
        self._stop_event.clear()

        pending_ids = self.data_mgr.get_pending_ids()
        if not pending_ids:
            self.log("Gonderilecek yeni ID kalmadi!", 'warning')
            return

        if self.limit and self.limit > 0:
            self.log(f"Mesaj gonderim limiti: {self.limit} kisi", 'info')
            pending_ids = pending_ids[:self.limit]

        total = len(pending_ids)
        
        # Mesaj şablonu kontrolü
        if not self.message_template and self.data_mgr.message_count() == 0:
            self.log("Mesaj şablonu yok! Lütfen önce mesaj şablonlarını içe aktarın.", 'error')
            return
        
        self.log(
            f"Mesaj gonderme basladi. Hedef: {total} | "
            f"Sablon sayisi: {self.data_mgr.message_count()}",
            'info'
        )
        self.progress(0, total)

        sent_count   = 0
        failed_count = 0

        # Temizligi sadece basinda ve sonunda calistir (her mesajda degil)
        self.cleaner.run()

        user_idx = 0

        try:
            from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

            while user_idx < total and not self._stop_event.is_set():
                # Bir hesap al
                account = self.account_manager.get_next_account()
                if not account:
                    self.log("Kullanilabilir hesap kalmadi!", 'error')
                    break

                # Hesabin sifresi var mi kontrol et
                if not account.get('password'):
                    self.log(f"Hesabin sifresi yok: {account['email']}. Ortak sifre kullanilacak.", 'warning')
                    if not self.account_manager.password:
                        self.log("Ortak sifre de girilmemis! Bu hesap atlanıyor.", 'error')
                        self.account_manager.mark_error(account['email'], 'Sifre yok')
                        continue
                    account['password'] = self.account_manager.password

                self.log(f"Kullanilan hesap: {account['email']}", 'info')

                playwright_inst = None
                browser = None
                page = None
                account_limit_hit = False

                try:
                    playwright_inst = sync_playwright().start()

                    if self.use_cdp:
                        self.log("CDP uzerinden Chrome'a baglaniliyor...", 'info')
                        try:
                            browser = playwright_inst.chromium.connect_over_cdp("http://localhost:9222")
                            context = browser.contexts[0] if browser.contexts else browser.new_context()
                            page = context.pages[0] if context.pages else context.new_page()
                        except Exception as cdp_err:
                            self.log(f"CDP Baglanti Hatasi: {cdp_err}", 'error')
                            self._safe_cleanup(None, playwright_inst)
                            break
                    else:
                        launch_opts = {'headless': self.headless}
                        context_opts = {}
                        proxy = None
                        if self.proxy_manager and self.proxy_manager.has_working_proxies():
                            proxy = self.proxy_manager.get_proxy_for_browser()
                        if proxy:
                            context_opts['proxy'] = proxy

                        browser = playwright_inst.chromium.launch(**launch_opts)
                        context = browser.new_context(
                            **context_opts,
                            ignore_https_errors=True,
                            user_agent=(
                                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                                'AppleWebKit/537.36 (KHTML, like Gecko) '
                                'Chrome/124.0.0.0 Safari/537.36'
                            ),
                            viewport={'width': 1280, 'height': 800},
                        )
                        page = context.new_page()

                    page.set_default_timeout(PAGE_TIMEOUT)

                    # Giris yap (CDP ise atla)
                    if not self.use_cdp:
                        login_result = self._login(page, account)
                        if login_result == 'skip_2fa':
                            self.log(f"2FA gerektiren hesap: {account['email']} — atlanıyor.", 'error')
                            self.account_manager.mark_error(account['email'], '2FA gerekli')
                            self._safe_cleanup(browser, playwright_inst)
                            continue
                        elif not login_result:
                            self.log(f"Giris basarisiz: {account['email']}", 'error')
                            self.account_manager.mark_error(account['email'], 'Giris basarisiz')
                            self._safe_cleanup(browser, playwright_inst)
                            continue

                    self.log(f"Hesap girisi basarili, mesaj gonderimi basliyor...", 'success')

                    # Bu hesap aktifken mesajları gönder
                    while user_idx < total and not self._stop_event.is_set() and not account_limit_hit:
                        user_id = pending_ids[user_idx]
                        remaining = total - user_idx - 1
                        self.log(f"[{user_idx+1}/{total}] Hedef: {user_id}", 'info')

                        try:
                            # Profil sayfasina git
                            user_id_encoded = quote(user_id, safe='')
                            profile_url = LOVOO_PROFILE_URL.format(user_id_encoded=user_id_encoded)
                            self.log(f"Profil sayfasina gidiliyor: {profile_url}", 'info')
                            page.goto(profile_url, wait_until='domcontentloaded', timeout=40000)
                            self._human_wait(2, 4)

                            # Oturum düşme / yönlendirme kontrolü
                            current_url = page.url.lower()
                            if any(x in current_url for x in ('login', 'get-started', 'signup', 'register')):
                                self.log("Oturum düşmüş veya giriş ekranına yönlendirildi. Yeniden giriş deneniyor...", 'warning')
                                if not self.use_cdp:
                                    login_result = self._login(page, account)
                                    if login_result == 'skip_2fa':
                                        self.log(f"2FA gerektiren hesap: {account['email']} — iptal.", 'error')
                                        account_limit_hit = True
                                        continue
                                    elif not login_result:
                                        self.log("Yeniden giriş başarısız oldu. Yeni hesaba geçiliyor...", 'error')
                                        account_limit_hit = True
                                        continue
                                    self.log("Yeniden giriş başarılı! Profil sayfasına tekrar gidiliyor...", 'success')
                                    page.goto(profile_url, wait_until='domcontentloaded', timeout=40000)
                                    self._human_wait(2, 4)

                            # Profil bulunamadi kontrolu
                            if self._is_profile_not_found(page):
                                self.log(f"Profil bulunamadi, atlaniyor: {user_id}", 'error')
                                failed_count += 1
                                user_idx += 1
                                self.progress(user_idx, total)
                                self.stats(sent_count, failed_count, remaining)
                                continue

                            # Profil adini al
                            profile_name = self._get_profile_name(page)

                            # Mesaj sec
                            if self.message_template:
                                message = self.message_template.replace('{isim}', profile_name)
                            else:
                                message = self.data_mgr.get_random_message(profile_name)

                            # Mesaj gonder
                            send_res = self._do_send_message(page, message)
                            if send_res == "limit":
                                self.log(f"Hesap limit engeline takıldı! Yeni hesaba geçiliyor. ({account['email']})", 'warning')
                                self.account_manager.mark_used(account['email'])
                                account_limit_hit = True
                                continue
                            elif send_res is True:
                                sent_count += 1
                                self.data_mgr.mark_message_sent(user_id, account['email'], message)
                                self.log(f"Mesaj gonderildi: {user_id} <- {account['email']}", 'success')
                                user_idx += 1
                            else:
                                failed_count += 1
                                self.log(f"Mesaj gonderilemedi (genel hata): {user_id}", 'error')
                                user_idx += 1

                        except PWTimeout:
                            self.log(f"Timeout: {user_id}", 'error')
                            failed_count += 1
                            user_idx += 1
                        except Exception as e:
                            self.log(f"Mesaj hatasi ({user_id}): {e}", 'error')
                            failed_count += 1
                            user_idx += 1

                        self.progress(user_idx, total)
                        self.stats(sent_count, failed_count, remaining)

                        # Mesajlar arasi bekleme
                        if user_idx < total and not self._stop_event.is_set() and not account_limit_hit:
                            wait_time = random.randint(self.min_wait, self.max_wait)
                            self.log(f"Sonraki mesaja {wait_time}s bekleniyor...", 'info')
                            for _ in range(wait_time):
                                if self._stop_event.is_set():
                                    break
                                time.sleep(1)

                except Exception as account_err:
                    self.log(f"Hesap döngüsünde hata: {account_err}", 'error')
                finally:
                    self._safe_cleanup(browser, playwright_inst)
                    if not account_limit_hit:
                        self.account_manager.mark_used(account['email'])
                    # Her hesap degisiminde sistem temizligi calistir
                    self.cleaner.run()

        except Exception as e:
            self.log(f"Kritik hata: {e}", 'error')

        # Sonunda temizlik
        self.cleaner.run()

        self.log(
            f"Tum mesajlar islendi. Gonderilen: {sent_count}, Hata: {failed_count}",
            'success' if failed_count == 0 else 'info'
        )

    # ==================================================================
    # TEK MESAJ GONDERIMI
    # ==================================================================

    def _send_message(
        self,
        account: dict,
        proxy: Optional[dict],
        user_id: str,
        attempt_num: int,
    ) -> tuple[bool, str]:
        """Tek bir mesaj gonderme denemesi. (basari, gonderilen_metin) dondurur."""
        playwright = None
        browser    = None

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                playwright = sync_playwright().start()

                if self.use_cdp:
                    self.log("CDP uzerinden Chrome'a baglaniliyor...", 'info')
                    try:
                        browser = playwright.chromium.connect_over_cdp("http://localhost:9222")
                        context = browser.contexts[0] if browser.contexts else browser.new_context()
                        page = context.pages[0] if context.pages else context.new_page()
                    except Exception as cdp_err:
                        self.log(f"CDP Baglanti Hatasi: {cdp_err}", 'error')
                        self._safe_cleanup(None, playwright)
                        return False, ''
                else:
                    launch_opts = {'headless': self.headless}
                    context_opts = {}
                    if proxy:
                        context_opts['proxy'] = proxy

                    browser = playwright.chromium.launch(**launch_opts)
                    context = browser.new_context(
                        **context_opts,
                        ignore_https_errors=True,
                        user_agent=(
                            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                            'AppleWebKit/537.36 (KHTML, like Gecko) '
                            'Chrome/124.0.0.0 Safari/537.36'
                        ),
                        viewport={'width': 1280, 'height': 800},
                    )
                    page = context.new_page()

                page.set_default_timeout(PAGE_TIMEOUT)

                # Giris yap (CDP ise atla)
                if not self.use_cdp:
                    login_result = self._login(page, account)
                    if login_result == 'skip_2fa':
                        # 2FA isteyen hesap — tarayiciyi kapat ve False don
                        self.log(f"2FA gerektiren hesap atlaniyor: {account['email']}", 'warning')
                        self._safe_cleanup(browser, playwright)
                        return False, ''
                    elif not login_result:
                        self.log(f"Giris basarisiz (deneme {attempt}): {account['email']}", 'error')
                        self._safe_cleanup(browser, playwright)
                        browser, playwright = None, None
                        continue

                # Profil sayfasina git (user_id URL encode edilmeli)
                user_id_encoded = quote(user_id, safe='')
                profile_url = LOVOO_PROFILE_URL.format(user_id_encoded=user_id_encoded)
                self.log(f"Profil sayfasina gidiliyor: {profile_url}", 'info')
                page.goto(profile_url, wait_until='domcontentloaded', timeout=40000)
                self._human_wait(2, 4)

                # Profil bulunamadi kontrolu
                if self._is_profile_not_found(page):
                    self.log(f"Profil bulunamadi, atlaniyor: {user_id}", 'error')
                    self._safe_cleanup(browser, playwright)
                    return False, ''

                # Profil adini al
                profile_name = self._get_profile_name(page)

                # Mesaj sec
                if self.message_template:
                    message = self.message_template.replace('{isim}', profile_name)
                else:
                    message = self.data_mgr.get_random_message(profile_name)

                # Mesaj gonder
                send_res = self._do_send_message(page, message)
                if send_res is True:
                    self._safe_cleanup(browser, playwright)
                    return True, message
                elif send_res == "limit":
                    self._safe_cleanup(browser, playwright)
                    return "limit", ""
                else:
                    self.log(f"Mesaj gonderme basarisiz (deneme {attempt})", 'error')
                    self._safe_cleanup(browser, playwright)
                    browser, playwright = None, None
                    self._human_wait(3, 6)

            except PWTimeout:
                self.log(f"Timeout (deneme {attempt}): {user_id}", 'error')
                self._safe_cleanup(browser, playwright)
                browser, playwright = None, None
            except Exception as e:
                self.log(f"Messenger hatasi (deneme {attempt}): {e}", 'error')
                self._safe_cleanup(browser, playwright)
                browser, playwright = None, None

        return False, ''

    # ==================================================================
    # GIRIS (2FA isteyenleri atlama destegi)
    # ==================================================================

    def _login(self, page: Page, account: dict):
        """Lovoo'ya giris yap.

        Returns:
            True  - giris basarili
            False - giris basarisiz (tekrar dene)
            'skip_2fa' - 2FA gerekli, bu hesabi atla
        """
        # 1. Çerezleri yüklemeyi dene
        self._load_cookies(page.context, account['email'])

        # 2. Önce çerezlerin geçerli olup olmadığını kontrol et (ana sayfayı açarak)
        try:
            self.log(f"Oturum kontrol ediliyor: {account['email']}", 'info')
            page.goto('https://app.lovoo.com/', wait_until='domcontentloaded', timeout=25000)
            self._human_wait(1.5, 3)

            # Çerez/Cookie banner'ı veya welcome pencerelerini kapatmayı dene
            for cookie_sel in [
                '#onetrust-accept-btn-handler',
                'button:has-text("Allow All")',
                'button:has-text("Accept All")',
                'button:has-text("Alle akzeptieren")',
                'button:has-text("Akzeptieren")',
            ]:
                try:
                    el = page.locator(cookie_sel).first
                    if el.is_visible(timeout=1000):
                        el.click()
                        self._human_wait(0.5, 1.0)
                        break
                except Exception:
                    pass

            current_url = page.url.lower()
            if not any(x in current_url for x in ('login', 'get-started', 'signup', 'register')):
                self.log(f"Mevcut oturum geçerli, tekrar giriş gerekmez: {account['email']}", 'success')
                return True
            else:
                self.log(f"Oturum çerezleri geçersiz veya süresi dolmuş. Şifre ile giriş yapılacak: {account['email']}", 'warning')
        except Exception as check_err:
            self.log(f"Oturum kontrolü başarısız (şifre ile giriş denenecek): {check_err}", 'warning')

        def _accept_cookies(pg):
            for sel in [
                '#onetrust-accept-btn-handler',
                'button:has-text("Allow All")',
                'button:has-text("Accept All")',
                'button:has-text("Alle akzeptieren")',
                'button:has-text("Akzeptieren")',
            ]:
                try:
                    el = pg.locator(sel).first
                    if el.is_visible(timeout=2000):
                        el.click()
                        self._human_wait(0.5, 1)
                        return
                except Exception:
                    pass

        for attempt in range(1, MAX_RETRIES + 1):
            if self._stop_event.is_set():
                return False

            try:
                self.log(f"Giriş denemesi {attempt}/{MAX_RETRIES}", 'info')
                page.goto('https://app.lovoo.com', wait_until='domcontentloaded', timeout=40000)
                self._human_wait(1.5, 2.5)
                _accept_cookies(page)

                # Eger "Select another login method" veya "Select another profile" varsa tikla
                for reset_sel in [
                    'text="Select another login method"',
                    'text="Select another profile"',
                    'text="Select another"',
                    'text="Mit anderem Profil"',
                ]:
                    try:
                        el = page.locator(reset_sel).first
                        if el.is_visible(timeout=2000):
                            el.click()
                            self._human_wait(1, 2)
                    except Exception:
                        pass

                # Login link / button bul
                login_clicked = False
                for sel in [
                    'a[href*="login"]',
                    'button:has-text("Log in with e-mail")',
                    'a:has-text("Log in with e-mail")',
                    'button:has-text("Mit E-Mail einloggen")',
                    'a:has-text("Mit E-Mail einloggen")',
                    'text="Log in with e-mail"',
                    'text="Mit E-Mail einloggen"',
                    'a:has-text("Log in")',
                    'button:has-text("Log in")',
                    'a:has-text("Einloggen")',
                    'button:has-text("Einloggen")',
                ]:
                    try:
                        el = page.locator(sel).first
                        if el.is_visible(timeout=3000):
                            el.click()
                            login_clicked = True
                            self._human_wait(1, 2)
                            break
                    except Exception:
                        pass

                if not login_clicked:
                    if page.locator('#EMAIL').first.is_visible(timeout=2000):
                        login_clicked = True
                    else:
                        self.log(f"Login link/button bulunamadi (deneme {attempt}) — URL: {page.url}", 'error')
                        continue

                # Email
                try:
                    page.wait_for_selector('#EMAIL', state='visible', timeout=8000)
                except Exception:
                    self.log("E-posta alani yuklenmedi!", 'error')
                    continue

                page.locator('#EMAIL').first.fill(account['email'])
                self._human_wait(0.5, 1.0)

                # Sifre
                try:
                    page.wait_for_selector('#PASSWORD', state='visible', timeout=5000)
                except Exception:
                    self.log("Sifre alani yuklenmedi!", 'error')
                    continue

                page.locator('#PASSWORD').first.fill(account['password'])
                self._human_wait(0.5, 1.0)

                # Sign in
                for btn_sel in [
                    'button#login-button',
                    'button:has-text("Sign in")',
                    'button:has-text("Einloggen")',
                    'button[type="submit"]',
                ]:
                    try:
                        btn = page.locator(btn_sel).first
                        if btn.is_visible(timeout=3000):
                            btn.click()
                            break
                    except Exception:
                        pass
                self._human_wait(3, 5)

                # 2FA kontrolu - 2FA isteyenleri ATLA (veya totp varsa doldur)
                if self._check_two_factor(page):
                    self.log(f"2FA ekrani tespit edildi: {account['email']}", 'warning')
                    totp_code = self._get_2fa_code(account)
                    if totp_code:
                        if self._enter_two_factor_code(page, totp_code):
                            self._human_wait(3, 5)
                        else:
                            self.log("2FA kodu girilemedi!", 'error')
                            continue
                    else:
                        # 2FA kodu yok -> bu hesabi atla
                        self.log(f"[2FA] {account['email']} 2FA istiyor ama kodu yok. Hesap atlaniyor.", 'warning')
                        self.account_manager.mark_error(account['email'], '2FA gerekli - atlandı')
                        return 'skip_2fa'

                current_url = page.url
                if (
                    'get-started' not in current_url
                    and 'login' not in current_url
                    and 'confirm-code' not in current_url
                    and 'app.lovoo.com' in current_url
                ):
                    self.log(f"Giris basarili: {account['email']}", 'success')
                    self._save_cookies(page.context, account['email'])
                    return True

                self.log(f"Giris basarisiz (deneme {attempt}), URL: {current_url}", 'error')
                try:
                    os.makedirs(os.path.join(ROOT, 'logs'), exist_ok=True)
                    page.screenshot(path=os.path.join(ROOT, 'logs', f"login_fail_{account['email'].replace('@','_')}.png"))
                except Exception:
                    pass
                self._human_wait(2, 4)

            except Exception as e:
                self.log(f"Giris hatasi ({attempt}): {e}", 'error')
                try:
                    os.makedirs(os.path.join(ROOT, 'logs'), exist_ok=True)
                    page.screenshot(path=os.path.join(ROOT, 'logs', f"login_err_{account['email'].replace('@','_')}.png"))
                except Exception:
                    pass

        return False

    # ==================================================================
    # MESAJ GONDERME (ICEBREAKER AKISI)
    # ==================================================================

    def _do_send_message(self, page: Page, message: str) -> bool:
        """Lovoo mesaj gonderme akisi. Once icebreaker, sonra chat butonu, sonra dogrudan input."""

        # -----------------------------------------------------------------
        # Adim 0: Sayfanin tam yuklenmesini bekle ve olasi modal/cookie engellerini temizle
        # -----------------------------------------------------------------
        try:
            page.wait_for_load_state('networkidle', timeout=10000)
        except Exception:
            pass  # timeout olsa da devam et
        self._human_wait(1, 2)

        # Çerez/Cookie banner'ı veya welcome pencerelerini kapatmayı dene
        for cookie_sel in [
            '#onetrust-accept-btn-handler',
            'button:has-text("Allow All")',
            'button:has-text("Accept All")',
            'button:has-text("Alle akzeptieren")',
            'button:has-text("Akzeptieren")',
        ]:
            try:
                el = page.locator(cookie_sel).first
                if el.is_visible(timeout=1000):
                    el.click()
                    self._human_wait(0.5, 1.0)
                    break
            except Exception:
                pass

        # Diğer potansiyel popupları ESC tuşu ile kapat
        try:
            page.keyboard.press('Escape')
            self._human_wait(0.2, 0.5)
        except Exception:
            pass

        # -----------------------------------------------------------------
        # Adim 1: Zaten acik bir mesaj input alani var mi?
        # -----------------------------------------------------------------
        existing = self._find_message_input(page, timeout=2000)
        if existing:
            self.log("Direkt mesaj alani mevcut.", 'info')
            return self._type_and_send(page, existing, message)

        # -----------------------------------------------------------------
        # Adim 2: Icebreaker / Chat / Mesaj butonunu bul ve tikla
        # -----------------------------------------------------------------
        btn_selectors = [
            # Icebreaker butonlari
            '[data-testid="send-icebreaker-button"]',
            '[data-testid="match-game-chat-button"]',
            'button[aria-label="Send Icebreaker"]',
            'button[aria-label*="Icebreaker" i]',
            'button[aria-label*="icebreaker" i]',
            'button:has-text("Send Icebreaker")',
            'button:has-text("Icebreaker")',
            # Genel mesaj / chat butonlari
            'button[aria-label*="chat" i]',
            'button[aria-label*="message" i]',
            'button:has-text("Send message")',
            'button:has-text("Message")',
            'button:has-text("Nachricht")',
            'button:has-text("Mesaj")',
            # Genel mesaj / chat butonlari (a tag - scoped to main/content to avoid header)
            'main a[aria-label*="chat" i]',
            'main a[aria-label*="message" i]',
            'main a[href*="/chat/"]',
            'main a:has-text("Chat")',
            'main a:has-text("Message")',
            'main a:has-text("Mesaj")',
            'a[aria-label*="chat" i]:not([data-testid*="nav"]):not(nav a):not(header a)',
            'a[aria-label*="message" i]:not([data-testid*="nav"]):not(nav a):not(header a)',
            # SVG icerikli butonlar (ikon bazli) — son care
            'button[data-testid*="chat"]',
            'button[data-testid*="message"]',
        ]

        clicked_btn = False
        for sel in btn_selectors:
            try:
                el = page.locator(sel).first
                if el.is_visible(timeout=3000):
                    self.log(f"Buton bulundu: {sel}", 'info')
                    try:
                        el.scroll_into_view_if_needed(timeout=2000)
                    except Exception:
                        pass
                    self._human_wait(0.3, 0.6)
                    try:
                        el.evaluate('el => el.click()')
                    except Exception:
                        el.click(force=True)
                    clicked_btn = True
                    self.log(f"Butona tiklandi: {sel}", 'info')
                    break
            except Exception:
                pass

        if not clicked_btn:
            self.log("Hicbir buton bulunamadi, sayfa yapisi kontrol ediliyor...", 'warning')
            try:
                url = page.url
                self.log(f"Mevcut URL: {url}", 'info')
                # Ekran görüntüsü ve HTML kaydet (hata ayıklama için)
                os.makedirs(os.path.join(ROOT, 'logs'), exist_ok=True)
                scr_path = os.path.join(ROOT, 'logs', 'no_button_error.png')
                html_path = os.path.join(ROOT, 'logs', 'no_button_error.html')
                page.screenshot(path=scr_path)
                with open(html_path, 'w', encoding='utf-8') as f:
                    f.write(page.content())
                self.log(f"Hata görseli ve HTML kaydedildi: {scr_path}", 'info')
            except Exception as dump_err:
                self.log(f"Hata görseli kaydedilemedi: {dump_err}", 'error')
                pass
            return False

        self._human_wait(1.5, 3)

        # -----------------------------------------------------------------
        # Adim 3: Mesaj input alanini bul (dialog acildiktan sonra)
        # -----------------------------------------------------------------
        inp = self._find_message_input(page, timeout=8000)
        if not inp:
            self.log("Mesaj alanı doğrudan bulunamadı, olası limit veya engeller kontrol ediliyor...", 'warning')
            
            # Sadece input bulunamadığında, ekranda gerçekten görünür olan metinleri kontrol edelim
            account_limit_hints = [
                "you've run out of icebreakers",
                "no icebreakers left",
                "become a premium member",
                "you can send new ones tomorrow",
                "upgrade to premium",
                "get premium",
            ]
            try:
                # page.content() yerine sadece görünür metinleri tarıyoruz (JS/JSON içi çeviri kalıplarını eliyoruz)
                visible_text = page.locator("body").inner_text().lower()
                
                for hint in account_limit_hints:
                    if hint in visible_text:
                        self.log(f"Hesap Icebreaker limitine ulasti veya premium engeli: '{hint}'", 'error')
                        try:
                            page.keyboard.press('Escape')
                        except Exception:
                            pass
                        return "limit"

                # Per-user limit (zaten icebreaker gönderilmiş)
                if "there is already an icebreaker" in visible_text or "already sent" in visible_text:
                    self.log("Bu kullanıcıya zaten icebreaker gönderilmiş.", 'warning')
                    try:
                        page.keyboard.press('Escape')
                    except Exception:
                        pass
                    return False
            except Exception as e:
                self.log(f"Limit kontrolü sırasında hata: {e}", 'warning')

            self.log("Mesaj alani acilmadi — icebreaker limiti veya premium gerekiyor.", 'error')
            return "limit"

        # Mesaj alanını bulduk, gönderime geç
        return self._type_and_send(page, inp, message)

    def _find_message_input(self, page: Page, timeout: int = 5000):
        """Icebreaker veya chat mesaj giris alanini dondur."""
        selectors = [
            # Placeholder bazli (en guvenilir)
            'input[placeholder="Your message"]',
            'textarea[placeholder="Your message"]',
            'input[placeholder*="message" i]',
            'textarea[placeholder*="message" i]',
            'input[placeholder*="nachricht" i]',
            'textarea[placeholder*="nachricht" i]',
            'input[placeholder*="mesaj" i]',
            'textarea[placeholder*="mesaj" i]',
            'input[placeholder*="yaz" i]',
            'textarea[placeholder*="yaz" i]',
            # data-testid bazli
            'textarea[data-testid="chat-message-input"]',
            'input[data-testid="chat-message-input"]',
            '[data-testid*="message-input"]',
            '[data-testid*="chat-input"]',
            # Dialog / modal icindeki inputlar
            'dialog input[type="text"]',
            'dialog textarea',
            '[role="dialog"] input[type="text"]',
            '[role="dialog"] textarea',
            # Form bazli fallback
            'form textarea',
            'form input[type="text"]',
            # Genel fallback
            'textarea',
            'input[type="text"]',
        ]
        for sel in selectors:
            try:
                el = page.locator(sel).first
                if el.is_visible(timeout=timeout):
                    self.log(f"Mesaj input alani bulundu: {sel}", 'info')
                    return el
            except Exception:
                pass
        return None

    def _type_and_send(self, page: Page, inp, message: str) -> bool:
        """Mesaji yaz ve gonder."""
        try:
            inp.scroll_into_view_if_needed(timeout=2000)
        except Exception:
            pass
        try:
            inp.click()
        except Exception:
            pass
        self._human_wait(0.3, 0.7)

        # Onceki icerik varsa temizle
        inp.fill('')
        # Mesaji yaz (max 250 karakter)
        inp.fill(message[:250])
        self._human_wait(0.5, 1.2)

        # Gonder butonunu ara
        send_btn_selectors = [
            'button:has-text("Send Icebreaker")',
            'button:has-text("Icebreaker senden")',
            'button:has-text("Send")',
            'button:has-text("Senden")',
            'button:has-text("Gönder")',
            'button:has-text("gönder" i)',
            'button:has-text("Buz kırıcı")',
            'button:has-text("Buz kırıcı gönder")',
            '[data-testid*="send"]',
            '[data-testid*="submit"]',
            'form button[type="submit"]:not([disabled])',
            'button[type="submit"]:not([disabled])',
        ]
        for btn_sel in send_btn_selectors:
            try:
                btn = page.locator(btn_sel).first
                if btn.is_visible(timeout=3000):
                    btn.click()
                    self._human_wait(2, 3)
                    try:
                        content = page.content().lower()
                        if 'icebreaker sent' in content or 'waiting for a reply' in content:
                            self.log("Icebreaker gonderildi ve onaylandi.", 'success')
                        else:
                            self.log("Mesaj gonderildi.", 'success')
                    except Exception:
                        self.log("Mesaj gonderildi.", 'success')
                    return True
            except Exception:
                pass

        # Son care: Enter tusuna bas
        try:
            inp.press('Enter')
            self._human_wait(1.5, 2)
            self.log("Mesaj gonderildi (Enter).", 'success')
            return True
        except Exception as e:
            self.log(f"Gonder butonu tiklanamiyor: {e}", 'error')
            return False

    # ==================================================================
    # YARDIMCILAR
    # ==================================================================

    def _get_2fa_code(self, account: dict) -> Optional[str]:
        """Hesaptan 2FA kodunu al."""
        code = self.account_manager.get_totp_code(account['email'])
        if code:
            return code

        totp_secret = account.get('totp_secret', '').strip()
        if not totp_secret:
            return None

        if len(totp_secret) == 6 and totp_secret.isdigit():
            return totp_secret

        try:
            import pyotp as _pyotp
            return _pyotp.TOTP(totp_secret).now()
        except Exception:
            return None

    def _get_profile_name(self, page: Page) -> str:
        """Profil sayfasindan kullanici adini al."""
        for sel in ['h1', '[data-testid="profile-name"]', '.profile-name', 'h2.name']:
            try:
                el = page.locator(sel).first
                if el.is_visible(timeout=2000):
                    name = el.inner_text().strip().split('\n')[0].strip()
                    if name:
                        return name
            except Exception:
                continue
        return 'Kullanici'

    def _is_profile_not_found(self, page: Page) -> bool:
        try:
            # Olası yönlendirmelerin (JS redirect) tamamlanması için biraz bekle
            page.wait_for_load_state('domcontentloaded', timeout=5000)
            page.wait_for_timeout(1500)
            
            url = page.url.lower()
            # Login/get-started sayfasına yönlendirildiyse oturum düşmüş demektir
            if any(x in url for x in ('login', 'get-started', 'signup', 'register')):
                self.log(f"Oturum düştü, profil yerine login sayfasına yönlendirildi: {page.url}", 'error')
                return True
            # Profil URL'sinden discover, nearby veya başka bir sayfaya atıldıysa profil bulunamamıştır
            if 'discover' in url or 'nearby' in url or '/profile/' not in url:
                self.log(f"Profil sayfasına erişilemedi (Yönlendirilen URL: {page.url})", 'error')
                return True
            # Sayfa içeriğinde kesin 404 / profil bulunamadı mesajı var mı?
            content = page.content().lower()
            if any(x in content for x in ('user not found', 'profile not found', 'seite nicht gefunden')):
                return True
            # HTTP 404 status kodu için title'a bak
            title = page.title().lower()
            if '404' in title or 'not found' in title:
                return True

            # Profil sayfasında olması gereken en az bir ana elemanın (ad veya buton) görünürlüğünü kontrol et
            profile_selectors = [
                '[data-testid="match-game-chat-button"]',
                '[data-testid="send-icebreaker-button"]',
                'button[aria-label*="Icebreaker" i]',
                'button[aria-label*="icebreaker" i]',
                'button[aria-label*="chat" i]',
                '[data-testid="profile-name"]',
                '.profile-name',
            ]
            
            has_profile_element = False
            for sel in profile_selectors:
                try:
                    if page.locator(sel).first.is_visible(timeout=3000):
                        has_profile_element = True
                        break
                except Exception:
                    pass
            
            if not has_profile_element:
                self.log(f"Profil öğeleri bulunamadı, profil geçersiz veya yüklenemedi: {page.url}", 'error')
                return True

            return False
        except Exception:
            return False

    def _check_two_factor(self, page: Page) -> bool:
        """2FA ekrani acik mi kontrol et."""
        try:
            if 'confirm-code' in page.url:
                return True
            for sel in [
                'input#CODE',
                'input[placeholder*="digit" i]',
                'input[autocomplete="one-time-code"]',
                'input[maxlength="6"]',
            ]:
                try:
                    if page.locator(sel).first.is_visible(timeout=1500):
                        return True
                except Exception:
                    pass
        except Exception:
            pass
        return False

    def _enter_two_factor_code(self, page: Page, code: str) -> bool:
        """2FA kodunu gir ve onayla."""
        for sel in [
            'input#CODE',
            'input[placeholder*="digit" i]',
            'input[autocomplete="one-time-code"]',
            'input[maxlength="6"]',
        ]:
            try:
                el = page.locator(sel).first
                if el.is_visible(timeout=2000):
                    el.fill('')
                    el.type(code, delay=100)
                    self._human_wait(0.5, 1)
                    for btn_sel in [
                        'button[data-testid="mfa-confirm-code-submit-button"]',
                        'button:has-text("Continue")',
                        'button:has-text("Weiter")',
                        'button[type="submit"]',
                    ]:
                        try:
                            btn = page.locator(btn_sel).first
                            if btn.is_visible(timeout=2000):
                                btn.click()
                                self.log(f"2FA kodu girildi: {code}", 'success')
                                return True
                        except Exception:
                            pass
                    el.press('Enter')
                    self.log(f"2FA kodu girildi (Enter): {code}", 'success')
                    return True
            except Exception:
                continue
        self.log("2FA giris alani bulunamadi!", 'error')
        return False

    def _check_captcha(self, page: Page) -> bool:
        hints = ['captcha', 'recaptcha', 'hcaptcha']
        try:
            return any(hint in page.content().lower() for hint in hints)
        except Exception:
            return False

    def _safe_cleanup(self, browser, playwright):
        """Tarayici ve playwright'i guvenli bir sekilde kapat."""
        try:
            if browser and not self.use_cdp:
                browser.close()
        except Exception:
            pass
        try:
            if playwright:
                playwright.stop()
        except Exception:
            pass

    def _human_wait(self, min_s: float, max_s: float):
        time.sleep(random.uniform(min_s, max_s))
