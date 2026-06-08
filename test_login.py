"""
Login + icebreaker dialog testi — headless=False ile çalışır.
Kullanım:
    python test_login.py email@gmail.com sifre [user_id]

user_id verilmezse user_ids.json'dan ilk ID kullanılır.
"""

import sys
import os
import re

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lovoo_bot')
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from modules.account_manager import AccountManager
from modules.proxy_manager   import ProxyManager
from modules.data_manager    import DataManager
from modules.cleaner_bridge  import CleanerBridge
from modules.messenger       import Messenger


def log(msg, level='info'):
    prefix = {'info': '[i]', 'success': '[✓]', 'error': '[✗]', 'warning': '[!]'}.get(level, '[i]')
    print(f"{prefix} {msg}", flush=True)


def main():
    if len(sys.argv) < 3:
        print("Kullanım: python test_login.py email@gmail.com sifre [lovoo_user_id]")
        sys.exit(1)

    email    = sys.argv[1]
    password = sys.argv[2]

    # Hedef kullanıcı ID
    if len(sys.argv) >= 4:
        target_id = sys.argv[3]
    else:
        dm_tmp = DataManager(log_callback=log)
        ids = dm_tmp.get_all_ids_flat()
        if not ids:
            print("[✗] user_ids.json boş. Komuta ID ver: python test_login.py email sifre lovoo:user:xxx")
            sys.exit(1)
        target_id = ids[0]
        print(f"[i] Otomatik seçilen hedef ID: {target_id}")

    am = AccountManager(log_callback=log)
    am.add_account(email, password)

    pm = ProxyManager(log_callback=log)
    proxy_file = os.path.join(ROOT, 'data', 'proxies.txt')
    if os.path.exists(proxy_file):
        pm.load_proxies(proxy_file)

    dm      = DataManager(log_callback=log)
    cleaner = CleanerBridge(log_callback=log)

    msng = Messenger(
        account_manager=am,
        proxy_manager=pm,
        data_manager=dm,
        cleaner_bridge=cleaner,
        log_callback=log,
    )
    msng.set_headless(False)

    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

    account = am.get_next_account()
    proxy   = pm.get_proxy_for_browser() if pm.has_working_proxies() else None
    if proxy:
        log(f"Proxy: {proxy.get('server','?')}", 'info')

    playwright = sync_playwright().start()
    try:
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context(
            **({"proxy": proxy} if proxy else {}),
            user_agent=(
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                'AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/124.0.0.0 Safari/537.36'
            ),
            viewport={'width': 1280, 'height': 800},
        )
        page = context.new_page()
        page.set_default_timeout(30_000)

        # ── 1. Login ──────────────────────────────────────────────────
        print("\n=== LOGIN TESTİ ===")
        result = msng._login(page, account)
        if result != True:
            print(f"[✗] Giriş başarısız ({result}) — URL: {page.url}")
            input("Enter'a bas...")
            return
        print(f"[✓] Giriş başarılı — URL: {page.url}")

        # ── 2. Profil sayfasına git ───────────────────────────────────
        print(f"\n=== PROFİL TESTİ: {target_id} ===")
        profile_url = f"https://app.lovoo.com/profile/{target_id}"
        page.goto(profile_url, wait_until='domcontentloaded', timeout=40000)
        msng._human_wait(2, 3)
        print(f"[i] Mevcut URL: {page.url}")

        if msng._is_profile_not_found(page):
            print("[✗] Profil bulunamadı.")
            input("Enter'a bas...")
            return
        print("[✓] Profil yüklendi.")

        # ── 3. Icebreaker butonunu ara ────────────────────────────────
        print("\n=== ICEBREAKER BUTONU ===")
        icebreaker_btn = None
        for sel in [
            '[data-testid="match-game-chat-button"]',
            'button[aria-label="Send Icebreaker"]',
            'button[aria-label*="icebreaker" i]',
            'button:has-text("Icebreaker")',
        ]:
            try:
                el = page.locator(sel).first
                if el.is_visible(timeout=4000):
                    icebreaker_btn = el
                    print(f"[✓] Icebreaker butonu bulundu: {sel}")
                    break
            except Exception:
                pass

        if not icebreaker_btn:
            print("[✗] Icebreaker butonu bulunamadı!")
            input("Tarayıcıda incele, Enter'a bas...")
            return

        # ── 4. Butona tıkla ve ne açıldığını gör ─────────────────────
        print("\n=== BUTONA TIKLANIYIR ===")
        try:
            icebreaker_btn.evaluate('el => el.click()')
        except Exception:
            icebreaker_btn.click(force=True)
        msng._human_wait(2, 3)

        # DOM'u kaydet (tıklama sonrası)
        html_after = page.content()
        out_path = os.path.join(os.path.dirname(__file__), 'after_click.html')
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write(html_after)
        print(f"[i] Tıklama sonrası HTML kaydedildi: {out_path}")

        # Input/textarea elementlerini tarayıcıda listele
        elements = page.evaluate("""() => {
            const result = [];
            document.querySelectorAll('input, textarea').forEach(el => {
                result.push({
                    tag: el.tagName,
                    type: el.type || '',
                    placeholder: el.placeholder || '',
                    name: el.name || '',
                    id: el.id || '',
                    dataTestId: el.getAttribute('data-testid') || '',
                    visible: el.offsetParent !== null,
                    classes: el.className.substring(0, 80)
                });
            });
            return result;
        }""")

        print(f"\n[i] Sayfadaki input/textarea elementleri ({len(elements)} adet):")
        for el in elements:
            vis = "GÖRÜNÜR" if el['visible'] else "gizli"
            print(f"  [{vis}] <{el['tag']}> type={el['type']} placeholder={repr(el['placeholder'])} "
                  f"id={repr(el['id'])} data-testid={repr(el['dataTestId'])}")

        # Görünür butonları da listele
        buttons = page.evaluate("""() => {
            const result = [];
            document.querySelectorAll('button').forEach(el => {
                const txt = el.innerText.trim().substring(0, 60);
                if (txt && el.offsetParent !== null) {
                    result.push({text: txt, type: el.type, dataTestId: el.getAttribute('data-testid') || ''});
                }
            });
            return result;
        }""")
        print(f"\n[i] Görünür butonlar ({len(buttons)} adet):")
        for b in buttons:
            print(f"  [{b['type']}] {repr(b['text'])}  data-testid={repr(b['dataTestId'])}")

        input("\nTarayıcıda incele, Enter'a bas (kapatılır)...")
        browser.close()
    finally:
        playwright.stop()


if __name__ == '__main__':
    main()
