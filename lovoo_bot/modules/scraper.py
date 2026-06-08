"""
User ID toplayıcı - Lovoo discover/nearby sayfasından kullanıcı ID'lerini toplar.
Playwright kullanır. Sonuçları DataManager aracılığıyla user_ids.json'a kaydeder.
"Show more" butonuna basma ve scroll ile lazy-load desteği mevcuttur.
"""

import re
import time
import random
import threading
from typing import Optional, Callable, Set, List

from playwright.sync_api import sync_playwright, Page, TimeoutError as PWTimeout

from modules.data_manager import DataManager



LOVOO_LOGIN_URL    = 'https://app.lovoo.com'
LOVOO_DISCOVER_URL = 'https://app.lovoo.com/discover/nearby'
ID_PATTERN = re.compile(r'lovoo:user:[a-zA-Z0-9]+')
PROFILE_LINK_PATTERN = re.compile(r'/profile/(lovoo:user:[a-zA-Z0-9]+)')

MAX_RETRIES  = 3
PAGE_TIMEOUT = 30_000  # ms


class Scraper:
    def __init__(
        self,
        account_manager,
        proxy_manager,
        data_manager: Optional[DataManager] = None,
        log_callback: Optional[Callable] = None,
        progress_callback: Optional[Callable] = None,
        session_manager=None,
    ):
        self.account_manager = account_manager
        self.proxy_manager   = proxy_manager
        self.data_mgr        = data_manager or DataManager(log_callback)
        self.log      = log_callback      or (lambda msg, level='info': None)
        self.progress = progress_callback or (lambda current, total: None)
        self.session_mgr     = session_manager
        self._stop_event = threading.Event()

        self.filters = {
            'max_ids':       100,
            'min_age':       18,
            'max_age':       99,
            'max_distance':  100,
            'last_active':   'hepsi',
            'require_photo': False,
            'headless':      True,
            'location':      'Genel',
        }

    def set_filters(self, filters: dict):
        self.filters.update(filters)

    def stop(self):
        self._stop_event.set()
        self.log("Durdurma istegi alindi (scraper).", 'info')

    # ==================================================================
    # ANA CALISMA DONGUSU
    # ==================================================================

    def run(self) -> int:
        """ID toplama islemini baslat. Dondurur: eklenen yeni ID sayisi."""
        self._stop_event.clear()
        location = self.filters.get('location', 'Genel').strip() or 'Genel'
        max_ids  = self.filters.get('max_ids', 100)

        existing_ids: Set[str] = set(self.data_mgr.get_all_ids_flat())
        self.log(
            f"Mevcut toplam ID: {len(existing_ids)} | "
            f"Lokasyon: {location} | Hedef: {max_ids} yeni ID",
            'info'
        )

        account = self.account_manager.get_next_account() if self.account_manager else None

        if not account and not (self.session_mgr and self.session_mgr.is_ready()):
            use_cdp = self.filters.get('use_cdp', False)
            if not use_cdp:
                self.log("ID toplama icin kullanilabilir hesap yok!", 'error')
                return 0

        proxy = (
            self.proxy_manager.get_proxy_for_browser()
            if self.proxy_manager and self.proxy_manager.has_working_proxies() else None
        )

        new_ids: List[str] = []
        playwright = None
        browser    = None

        try:
            playwright = sync_playwright().start()
            use_cdp = self.filters.get('use_cdp', False)
            session_loaded = False

            # ── Tarayici baslat veya CDP ile baglan ──
            if use_cdp:
                self.log("CDP Debug Port 9222 uzerinden Chrome'a baglaniliyor...", 'info')
                try:
                    browser = playwright.chromium.connect_over_cdp("http://localhost:9222")
                    context = browser.contexts[0] if browser.contexts else browser.new_context()
                    page = context.pages[0] if context.pages else context.new_page()
                    session_loaded = True
                except Exception as cdp_err:
                    self.log(f"CDP Baglanti Hatasi: {cdp_err}", 'error')
                    if playwright:
                        playwright.stop()
                    return 0
            else:
                launch_opts = {'headless': self.filters.get('headless', True)}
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

            # ── Oturum / giris ──
            if not use_cdp:
                if self.session_mgr and self.session_mgr.is_ready():
                    session_loaded = self.session_mgr.load_cookies_into_context(context)
                    if session_loaded:
                        self.log(f"Cookie'lerden yuklendi: {self.session_mgr.get_email()}", 'success')

                if not session_loaded:
                    if not account:
                        self.log("Oturum yok ve hesap mevcut degil!", 'error')
                        return 0
                    if not self._login(page, account):
                        self.account_manager.mark_error(account['email'], 'Giris basarisiz')
                        return 0
                else:
                    # Cookie gecerliligini dogrula
                    page.goto(LOVOO_LOGIN_URL, wait_until='domcontentloaded', timeout=40_000)
                    self._human_wait(1, 2)
                    url = page.url
                    if 'get-started' in url or 'login' in url:
                        self.log("Cookie gecersiz, normal girise donuluyor...", 'warning')
                        if not account:
                            self.log("Cookie gecersiz ve hesap yok!", 'error')
                            return 0
                        if not self._login(page, account):
                            self.account_manager.mark_error(account['email'], 'Giris basarisiz')
                            return 0

            # ── Discover sayfasina git ──
            self.log("Discover sayfasina gidiliyor...", 'info')
            page.goto(LOVOO_DISCOVER_URL, wait_until='domcontentloaded', timeout=40000)
            self._human_wait(3, 5)

            # Profil kartlarini bekle
            try:
                page.wait_for_selector(
                    'a[href*="/profile/"]',
                    state='attached', timeout=15000
                )
                self.log("Profil kartlari yuklendi.", 'info')
            except Exception:
                self.log("Profil kartlari bulunamadi, tarama devam ediyor...", 'warning')

            # ── Filtreleri uygula ──
            self._apply_filters_on_site(page)

            # ── Scroll + Show More ile ID topla ──
            scroll_attempts   = 0
            max_scroll        = 500
            consecutive_empty = 0
            ids_before_scroll = 0

            while (
                len(new_ids) < max_ids
                and not self._stop_event.is_set()
                and scroll_attempts < max_scroll
                and consecutive_empty < 35
            ):
                # Oturum düşme / yönlendirme kontrolü
                current_url = page.url.lower()
                if any(x in current_url for x in ('login', 'get-started', 'signup', 'register')):
                    self.log("Scraper oturumu düşmüş! Yeniden giriş yapılıyor...", 'warning')
                    if not use_cdp:
                        if not self._login(page, account):
                            self.log("Scraper yeniden giriş başarısız oldu. İşlem durduruluyor.", 'error')
                            break
                        self.log("Yeniden giriş başarılı! Discover sayfasına tekrar gidiliyor...", 'success')
                        page.goto(LOVOO_DISCOVER_URL, wait_until='domcontentloaded', timeout=40000)
                        self._human_wait(3, 5)
                        self._apply_filters_on_site(page)

                # ── Sayfadan ID'leri cek ──
                found = []
                try:
                    # 1. Resim kaynaklarından ID'leri topla (en güvenli yol)
                    img_elements = page.locator('img[src*="users/pictures/"]').all()
                    for img in img_elements:
                        try:
                            src = img.get_attribute('src') or ''
                            m = re.search(r'users/pictures/([a-fA-F0-9]{24})/', src)
                            if m:
                                found.append(f"lovoo:user:{m.group(1)}")
                        except Exception:
                            continue

                    # 2. Profil linklerinden topla
                    if not found:
                        profile_links = page.locator('a[href*="/profile/lovoo:user:"]').all()
                        for link in profile_links:
                            try:
                                href = link.get_attribute('href') or ''
                                m = PROFILE_LINK_PATTERN.search(href)
                                if m:
                                    found.append(m.group(1))
                            except Exception:
                                continue

                    # 3. Fallback: HTML'den regex ile dene
                    if not found:
                        html = page.content()
                        found = PROFILE_LINK_PATTERN.findall(html)
                        if not found:
                            found = ID_PATTERN.findall(html)
                except Exception as ext_err:
                    self.log(f"ID ayıklama hatası: {ext_err}", 'warning')
                    try:
                        html = page.content()
                        found = ID_PATTERN.findall(html)
                    except Exception:
                        pass

                batch_new = []
                for uid in found:
                    if uid not in existing_ids:
                        existing_ids.add(uid)
                        batch_new.append(uid)
                        new_ids.append(uid)

                if batch_new:
                    self.data_mgr.add_ids_for_location(location, batch_new)
                    consecutive_empty = 0
                    self.log(
                        f"ID: {len(new_ids)}/{max_ids} "
                        f"(+{len(batch_new)}) [{location}]",
                        'info'
                    )
                    self.progress(len(new_ids), max_ids)
                else:
                    consecutive_empty += 1

                # ── GERÇEK sayfa-sonu tespiti ──
                # ÖNEMLİ: page.content() her zaman JSON bundle içinde
                # "We have already shown you everyone" string'ini içerir.
                # Bu yüzden GÖRÜNÜR DOM elementlerine bakmalıyız.
                try:
                    end_found = page.evaluate('''
                        () => {
                            const endSignals = [
                                "we have already shown you everyone",
                                "wir haben dir bereits alle gezeigt",
                                "herkesi gösterdik",
                                "tüm kullanıcıları gösterdik",
                                "there are no more",
                                "no more results"
                            ];
                            // Sadece görünür text node'larını tara
                            const walker = document.createTreeWalker(
                                document.body,
                                NodeFilter.SHOW_TEXT,
                                null
                            );
                            let node;
                            while (node = walker.nextNode()) {
                                const el = node.parentElement;
                                if (!el) continue;
                                const style = window.getComputedStyle(el);
                                if (style.display === "none" || style.visibility === "hidden" || style.opacity === "0") continue;
                                const txt = node.textContent.toLowerCase().trim();
                                if (txt.length < 5) continue;
                                for (const sig of endSignals) {
                                    if (txt.includes(sig)) return txt;
                                }
                            }
                            return null;
                        }
                    ''')
                    if end_found:
                        self.log(f"Sayfa sonu tespit edildi: '{end_found}'. Tarama tamamlandi.", 'success')
                        break
                except Exception:
                    pass

                if len(new_ids) >= max_ids:
                    break

                # ── "Show more" butonuna bas ──
                show_more_clicked = self._click_show_more(page)

                if show_more_clicked:
                    # Show More sonrası yeni içerik yüklensin diye bekle
                    self._human_wait(2.5, 4.0)
                    # Show More sonrası da scroll yap, lazy load için
                    try:
                        page.evaluate('window.scrollTo(0, document.body.scrollHeight)')
                        self._human_wait(1.0, 2.0)
                    except Exception:
                        pass
                    consecutive_empty = 0  # Buton tıklandı, sıfırla
                else:
                    # ── Scroll ile lazy load tetikle ──
                    try:
                        # Önce sayfanın en altına git
                        page.evaluate('window.scrollTo(0, document.body.scrollHeight)')
                        self._human_wait(0.5, 1.0)

                        # İç container'ları da scroll et
                        page.evaluate('''
                            () => {
                                const containers = document.querySelectorAll(
                                    "div[class*='overflow'], div[class*='scroll'], main, section"
                                );
                                containers.forEach(el => {
                                    if (el.scrollHeight > el.clientHeight + 50) {
                                        el.scrollTop = el.scrollHeight;
                                    }
                                });
                            }
                        ''')

                        # PageDown ile içeriği zorla
                        for _ in range(5):
                            page.keyboard.press("PageDown")
                            self._human_wait(0.15, 0.3)

                        # Son olarak end'e git ve biraz geri gel (tetikleyici olarak)
                        page.keyboard.press("End")
                        self._human_wait(0.3, 0.5)

                    except Exception as scroll_err:
                        self.log(f"Scroll hatası: {scroll_err}", 'warning')

                    self._human_wait(1.5, 2.5)

                scroll_attempts += 1

                # Her 20 scroll'da durum bildir
                if scroll_attempts % 20 == 0:
                    self.log(
                        f"Tarama devam ediyor... Scroll: {scroll_attempts} | "
                        f"Toplanan: {len(new_ids)}/{max_ids}",
                        'info'
                    )

            self.log(
                f"ID toplama tamamlandi. Yeni: {len(new_ids)} | Lokasyon: {location}",
                'success'
            )
            if account:
                self.account_manager.mark_used(account['email'])

        except PWTimeout:
            self.log("Sayfa zaman asimi (scraper).", 'error')
            if account:
                self.account_manager.mark_error(account['email'], 'Timeout')
        except Exception as e:
            self.log(f"Scraper hatasi: {e}", 'error')
            if account:
                self.account_manager.mark_error(account['email'], str(e))
        finally:
            try:
                use_cdp = self.filters.get('use_cdp', False)
                if browser and not use_cdp:
                    browser.close()
                if playwright:
                    playwright.stop()
            except Exception:
                pass

        return len(new_ids)

    # ==================================================================
    # SHOW MORE BUTONU
    # ==================================================================

    def _click_show_more(self, page: Page) -> bool:
        """'Show more' / 'Mehr anzeigen' / 'Daha fazla' butonunu bul ve tikla."""
        for sel in [
            'button:has-text("Show more")',
            'button:has-text("Mehr anzeigen")',
            'button:has-text("show more")',
            'button:has-text("Load more")',
            'button:has-text("Weitere")',
            'button:has-text("Daha fazla")',
            'button:has-text("daha")',
            'button:has-text("göster")',
            'button:has-text("Göster")',
            'button:has-text("Load")',
            'button:has-text("Show")',
            'button[class*="load-more"]',
            'button[class*="show-more"]',
            'button[class*="showMore"]',
            'a:has-text("Show more")',
            'a:has-text("Mehr anzeigen")',
            'a:has-text("Daha fazla")',
        ]:
            try:
                btn = page.locator(sel).first
                if btn.is_visible(timeout=1500):
                    btn.scroll_into_view_if_needed(timeout=2000)
                    self._human_wait(0.3, 0.8)
                    btn.click()
                    self.log("'Show more' butonuna basildi.", 'info')
                    self._human_wait(2, 4)
                    return True
            except Exception:
                continue
        return False

    # ==================================================================
    # GIRIS
    # ==================================================================

    def _login(self, page: Page, account: dict) -> bool:
        """Lovoo'ya giris yap. 2FA destegi dahil."""
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                self.log(f"Giris deneniyor ({attempt}/{MAX_RETRIES}): {account['email']}", 'info')
                page.goto(LOVOO_LOGIN_URL, wait_until='domcontentloaded', timeout=40000)
                self._human_wait(1, 2)

                # Cookie consent
                for cookie_sel in [
                    '#onetrust-accept-btn-handler',
                    'button:has-text("Allow All")',
                    'button:has-text("Accept All")',
                    'button:has-text("Alle akzeptieren")',
                    'button:has-text("Akzeptieren")',
                ]:
                    try:
                        el = page.locator(cookie_sel).first
                        if el.is_visible(timeout=2000):
                            el.click()
                            self._human_wait(0.5, 1)
                            break
                    except Exception:
                        pass

                # Eger "Select another login method" veya "Select another profile" varsa tikla (temiz giris ekranina donmek icin)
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
                        self.log(f"Login link/button bulunamadi (deneme {attempt})", 'error')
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

                # 2FA kontrolu
                if self._check_two_factor(page):
                    self.log(f"2FA ekrani tespit edildi: {account['email']}", 'warning')
                    totp_code = self._get_2fa_code(account)
                    if totp_code:
                        if not self._enter_two_factor_code(page, totp_code):
                            self.log("2FA kodu girilemedi!", 'error')
                            continue
                        self._human_wait(3, 5)
                    else:
                        self.log(f"2FA kodu mevcut degil: {account['email']}", 'error')
                        continue

                current_url = page.url
                if (
                    'get-started' not in current_url
                    and 'login' not in current_url
                    and 'confirm-code' not in current_url
                    and 'app.lovoo.com' in current_url
                ):
                    self.log(f"Giris basarili: {account['email']}", 'success')
                    return True

                self.log(f"Giris basarisiz (deneme {attempt}), URL: {current_url}", 'error')
                self._human_wait(2, 4)

            except PWTimeout:
                self.log(f"Giris timeout ({attempt})", 'error')
            except Exception as e:
                self.log(f"Giris hatasi ({attempt}): {e}", 'error')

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

    def _apply_filters_on_site(self, page: Page):
        """Sitedeki filtreleme penceresini acip GUI ayarlariyla gunceller."""
        try:
            self.log("Filtre ayarlari siteye uygulaniyor...", 'info')

            # 1. Preferences butonunu bul
            pref_btn = None
            for sel in [
                'button[aria-label="Search filter"]',
                'button[aria-label="Filters"]',
                'button:has-text("Filter Icon")',
                'button[class*="absolute"][class*="right-"]',
                'button:has-text("Preferences")',
                'button:has-text("Einstellungen")',
            ]:
                try:
                    el = page.locator(sel).first
                    if el.is_visible(timeout=2000):
                        pref_btn = el
                        break
                except Exception:
                    pass

            if not pref_btn:
                self.log("Filtre butonu bulunamadi. Filtreleme atlaniyor.", 'warning')
                return

            pref_btn.click()
            self._human_wait(1.5, 2.5)

            # 2. Lokasyon guncelleme
            target_location = self.filters.get('location', '').strip()
            if target_location and target_location != 'Genel':
                self._update_location(page, target_location)

            # 3. Cinsiyet (Interested In)
            genders = [
                ('Men', 'Männer', self.filters.get('interested_men', False)),
                ('Women', 'Frauen', self.filters.get('interested_women', True)),
                ('Non-binary persons', 'Nicht-binär', self.filters.get('interested_nonbinary', False))
            ]

            for en_label, de_label, should_be_checked in genders:
                for lbl in [en_label, de_label]:
                    try:
                        btn = page.locator(f'button[role="checkbox"]:has-text("{lbl}")').first
                        if btn.is_visible(timeout=1500):
                            state = btn.get_attribute('data-state') or 'unchecked'
                            is_checked = (state == 'checked')
                            if is_checked != should_be_checked:
                                self.log(f"Cinsiyet guncelleniyor: {lbl} -> {should_be_checked}", 'info')
                                btn.click()
                                self._human_wait(0.5, 1.0)
                            break
                    except Exception:
                        pass

            # 4. Yas Sliders
            sliders = page.locator('[role="slider"]')
            if sliders.count() >= 2:
                target_min = int(self.filters.get('min_age', 18))
                target_max = int(self.filters.get('max_age', 40))
                self.log(f"Yas araligi ayarlaniyor: {target_min} - {target_max}", 'info')

                for slider_idx, target_val in [(0, target_min), (1, target_max)]:
                    try:
                        slider = sliders.nth(slider_idx)
                        slider.focus()
                        self._human_wait(0.3, 0.6)

                        # Adjust using keyboard arrows by checking the aria-valuenow attribute
                        for _ in range(80):
                            val_now_str = slider.get_attribute("aria-valuenow")
                            if not val_now_str or not val_now_str.isdigit():
                                break
                            current_val = int(val_now_str)
                            if current_val == target_val:
                                break
                            elif current_val < target_val:
                                page.keyboard.press("ArrowRight")
                            else:
                                page.keyboard.press("ArrowLeft")
                            self._human_wait(0.05, 0.1)
                    except Exception as slider_err:
                        self.log(f"Slider {slider_idx} ayarlama hatasi: {slider_err}", 'warning')

            # 5. Apply butonu
            for sel in [
                'button:has-text("Apply")',
                'button:has-text("Anwenden")',
                'button:has-text("Speichern")',
            ]:
                try:
                    btn = page.locator(sel).first
                    if btn.is_visible(timeout=2000):
                        btn.click()
                        self.log("Filtreler basariyla uygulandi.", 'success')
                        self._human_wait(2, 3)
                        return
                except Exception:
                    pass

            self.log("Apply butonu bulunamadi!", 'warning')

        except Exception as e:
            self.log(f"Filtre uygulama hatasi: {e}", 'warning')

    def _update_location(self, page: Page, target_location: str):
        """Sitedeki konumu guncelle."""
        try:
            current_city = ""
            for lbl in ['City', 'Wohnort', 'Ort']:
                try:
                    el = page.locator(f'label:has-text("{lbl}") + *').first
                    if el.is_visible(timeout=1500):
                        current_city = el.text_content() or ""
                        break
                except Exception:
                    pass

            # Harf/karakter temizleme ve karşılaştırma (örn: "Berlin, Germany" ile "Berlin (Berlin, Germany)" eşleşmeli)
            city_clean = re.split(r'[,(]', current_city)[0].strip().lower()
            target_clean = re.split(r'[,(]', target_location)[0].strip().lower()

            if target_clean and city_clean and (target_clean in city_clean or city_clean in target_clean):
                self.log(f"Zaten hedef lokasyonda: {current_city} (Hedef: {target_location})", 'info')
                return  # zaten dogru konum

            search_query = re.split(r'[,(]', target_location)[0].strip()
            self.log(f"Lokasyon degistiriliyor: {current_city} -> {search_query} ({target_location})", 'info')

            for sel in [
                'button:has-text("Change location")',
                'button:has-text("+ Change location")',
                'button:has-text("Ort ändern")',
            ]:
                try:
                    btn = page.locator(sel).first
                    if btn.is_visible(timeout=2000):
                        btn.click()
                        self._human_wait(1.5, 2.5)
                        break
                except Exception:
                    pass

            # Arama inputu
            try:
                inp = page.locator('input#hometown').first
                if inp.is_visible(timeout=2000):
                    inp.fill(search_query)
                    self._human_wait(2.5, 4.0)

                    # Autocomplete sec
                    selected = False
                    for opt_sel in [
                        'li.w-full button',
                        'li button',
                        'button[class*="text-start"]',
                        'button[role="option"]'
                    ]:
                        try:
                            # Eşleşen şehir ismini içeren seçeneğe tıklamaya çalış
                            opt_loc = page.locator(opt_sel)
                            opt_count = opt_loc.count()
                            for i in range(opt_count):
                                opt = opt_loc.nth(i)
                                if opt.is_visible(timeout=1000):
                                    txt = opt.text_content().strip()
                                    if search_query.lower() in txt.lower():
                                        self.log(f"Secilen sehir: {txt}", 'info')
                                        opt.click()
                                        selected = True
                                        self._human_wait(1.5, 2.5)
                                        break
                            if selected:
                                break
                        except Exception:
                            pass

                    # Eşleşme bulunamazsa ilk seçeneği seç (fallback)
                    if not selected:
                        for opt_sel in [
                            'li.w-full button',
                            'li button',
                            'button[class*="text-start"]',
                            'button[role="option"]'
                        ]:
                            try:
                                opt = page.locator(opt_sel).first
                                if opt.is_visible(timeout=1500):
                                    self.log(f"Secilen sehir (ilk secenek): {opt.text_content()}", 'info')
                                    opt.click()
                                    selected = True
                                    self._human_wait(1.5, 2.5)
                                    break
                            except Exception:
                                pass
            except Exception:
                pass

            # Eger "Use" (Benutzen / Ort secmeyi onayla) butonu varsa tikla
            use_btn_clicked = False
            for sel in [
                'button:has-text("Use")',
                'button:has-text("Benutzen")',
                'button:has-text("Anwenden")',
                'button:has-text("Ort übernehmen")',
            ]:
                try:
                    btn = page.locator(sel).first
                    if btn.is_visible(timeout=2000):
                        btn.click()
                        use_btn_clicked = True
                        self._human_wait(1.5, 2.5)
                        break
                except Exception:
                    pass

            if not use_btn_clicked:
                # Geri don (eski fallback)
                for sel in ['button:has-text("Back")', 'button:has-text("Zurück")']:
                    try:
                        btn = page.locator(sel).first
                        if btn.is_visible(timeout=2000):
                            btn.click()
                            self._human_wait(1.5, 2.5)
                            break
                    except Exception:
                        pass

        except Exception as e:
            self.log(f"Lokasyon guncelleme hatasi: {e}", 'warning')

    def _human_wait(self, min_s: float, max_s: float):
        time.sleep(random.uniform(min_s, max_s))
