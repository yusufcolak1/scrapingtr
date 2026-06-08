import os
import sys
import json
import time

# Set browser path before importing playwright
user_profile = os.environ.get("USERPROFILE") or os.environ.get("HOME")
if user_profile:
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = os.path.join(user_profile, "AppData", "Local", "ms-playwright")

from playwright.sync_api import sync_playwright

def main():
    session_file = r"c:\Users\u\Desktop\first_oto\lovoo_bot\data\scraper_session.json"
    if not os.path.exists(session_file):
        print("Scraper session file not found!")
        return

    with open(session_file, "r") as f:
        cookies = json.load(f)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
            viewport={'width': 1280, 'height': 800}
        )
        context.add_cookies(cookies)
        page = context.new_page()

        print("Navigating...")
        page.goto("https://app.lovoo.com/discover/nearby", wait_until="domcontentloaded", timeout=40000)
        time.sleep(5)

        # Accept cookie consent if visible
        consent_btn = page.locator("button#accept-recommended-btn-handler").first
        if consent_btn.is_visible():
            print("Accepting cookie consent...")
            consent_btn.click()
            time.sleep(3)
        else:
            print("Cookie consent banner not visible.")

        print("--- FILTERED BUTTONS ---")
        buttons = page.locator("button").all()
        for idx, btn in enumerate(buttons):
            try:
                text = btn.text_content().strip().replace('\n', ' ')
                outer_html = btn.evaluate("el => el.outerHTML")
                
                # Check if it is a OneTrust button
                is_onetrust = any(x in outer_html.lower() for x in ["onetrust", "ot-", "accept-recommended", "cookie", "privacy"])
                
                if not is_onetrust:
                    text_clean = "".join([c if ord(c) < 128 else '?' for c in text])
                    outer_html_clean = "".join([c if ord(c) < 128 else '?' for c in outer_html])
                    print(f"[{idx}] Text: '{text_clean}' | HTML: {outer_html_clean}")
            except Exception as e:
                print(f"[{idx}] Error: {e}")

        browser.close()

if __name__ == "__main__":
    main()
