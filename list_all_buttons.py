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
        try:
            page.goto("https://app.lovoo.com/discover/nearby", wait_until="domcontentloaded", timeout=40000)
            print("Navigation done. Waiting 5s...")
            time.sleep(5)
        except Exception as e:
            print("Navigation Error/Timeout:", e)
        
        print("Current URL:", page.url)
        try:
            page.screenshot(path="list_buttons_screen.png")
            print("Screenshot saved to list_buttons_screen.png")
        except Exception as e:
            print("Screenshot Error:", e)

        print("--- ALL BUTTONS ---")
        try:
            buttons = page.locator("button").all()
            print(f"Found {len(buttons)} buttons.")
            for idx, btn in enumerate(buttons):
                try:
                    text = btn.text_content().strip().replace('\n', ' ')
                    outer_html = btn.evaluate("el => el.outerHTML")
                    print(f"[{idx}] Text: '{text}' | HTML: {outer_html}")
                except Exception as e:
                    print(f"[{idx}] Error: {e}")
        except Exception as e:
            print("Error listing buttons:", e)

        browser.close()

if __name__ == "__main__":
    main()
