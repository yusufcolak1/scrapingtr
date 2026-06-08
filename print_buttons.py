import os
import json
import time
from playwright.sync_api import sync_playwright

# Set browser path before importing playwright
user_profile = os.environ.get("USERPROFILE") or os.environ.get("HOME")
if user_profile:
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = os.path.join(user_profile, "AppData", "Local", "ms-playwright")

def main():
    session_file = r"c:\Users\u\Desktop\first_oto\lovoo_bot\data\scraper_session.json"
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

        page.goto("https://app.lovoo.com/discover/nearby", wait_until="domcontentloaded", timeout=40000)
        time.sleep(5)

        btns = page.locator('button').all()
        print(f"Total buttons: {len(btns)}")
        for i, btn in enumerate(btns):
            try:
                text = btn.text_content().strip().replace('\n', ' ')
                text_clean = "".join([c if ord(c) < 128 else '?' for c in text])
                aria = btn.get_attribute("aria-label") or ""
                aria_clean = "".join([c if ord(c) < 128 else '?' for c in aria])
                role = btn.get_attribute("role") or ""
                cls = btn.get_attribute("class") or ""
                print(f"[{i}] Text: '{text_clean}' | Aria: '{aria_clean}' | Role: '{role}' | Class: '{cls[:60]}'")
            except Exception as e:
                print(f"[{i}] Error: {e}")
                
        browser.close()

if __name__ == "__main__":
    main()
