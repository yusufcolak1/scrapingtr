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
        print("Launching browser...")
        browser = p.chromium.launch(headless=True) # Let's run headless but take screenshots
        context = browser.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
            viewport={'width': 1280, 'height': 800}
        )
        context.add_cookies(cookies)
        page = context.new_page()

        print("Navigating to discover nearby page...")
        page.goto("https://app.lovoo.com/discover/nearby", wait_until="domcontentloaded", timeout=40000)
        time.sleep(5) # Wait for page elements to load
        
        # Take initial screenshot
        page.screenshot(path="discover_nearby.png")
        print("Saved discover_nearby.png screenshot.")

        # Print URL
        print("Current URL:", page.url)
        
        # List all buttons on the page to find Preferences button
        buttons = page.locator("button").all()
        print(f"Found {len(buttons)} buttons:")
        for idx, btn in enumerate(buttons):
            try:
                text = btn.text_content()
                cls = btn.get_attribute("class")
                testid = btn.get_attribute("data-testid")
                if text or testid or cls:
                    print(f"Button {idx}: Text: '{text.strip()}' | TestID: '{testid}' | Class: '{cls}'")
            except Exception:
                pass

        # Try to find Preferences / Einstellungen button
        pref_btn = None
        for sel in [
            'button[class*="absolute"][class*="right-"]',
            'button:has-text("Preferences")',
            'button:has-text("Einstellungen")',
            'button:has-text("Filters")',
            'button:has-text("Filtrele")'
        ]:
            try:
                el = page.locator(sel).first
                if el.is_visible():
                    pref_btn = el
                    print(f"Found Preferences button using selector: {sel}")
                    break
            except Exception:
                pass

        if pref_btn:
            pref_btn.click()
            time.sleep(3)
            page.screenshot(path="preferences_modal.png")
            print("Saved preferences_modal.png screenshot.")
            
            # Print elements in the modal
            print("\n--- Preferences Modal Elements ---")
            labels = page.locator("label").all()
            for idx, lbl in enumerate(labels):
                try:
                    text = lbl.text_content()
                    for_attr = lbl.get_attribute("for")
                    print(f"Label {idx}: Text: '{text.strip()}' | For: '{for_attr}'")
                except Exception:
                    pass
                    
            inputs = page.locator("input").all()
            for idx, inp in enumerate(inputs):
                try:
                    name = inp.get_attribute("name")
                    inp_id = inp.get_attribute("id")
                    val = inp.get_attribute("value")
                    placeholder = inp.get_attribute("placeholder")
                    print(f"Input {idx}: Name: '{name}' | ID: '{inp_id}' | Value: '{val}' | Placeholder: '{placeholder}'")
                except Exception:
                    pass
                    
            modal_buttons = page.locator("button").all()
            for idx, btn in enumerate(modal_buttons):
                try:
                    text = btn.text_content()
                    cls = btn.get_attribute("class")
                    print(f"Modal Button {idx}: Text: '{text.strip()}' | Class: '{cls}'")
                except Exception:
                    pass
        else:
            print("Preferences button NOT found!")

        browser.close()

if __name__ == "__main__":
    main()
