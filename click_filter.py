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
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
            viewport={'width': 1280, 'height': 800}
        )
        context.add_cookies(cookies)
        page = context.new_page()

        print("Navigating to discover nearby page...")
        page.goto("https://app.lovoo.com/discover/nearby", wait_until="domcontentloaded", timeout=40000)
        time.sleep(5)

        # Print outer HTML of the Filter Icon button
        filter_btn = page.locator("button:has-text('Filter Icon')").first
        if filter_btn.is_visible():
            print("Filter button HTML:", filter_btn.evaluate("el => el.outerHTML"))
            print("Clicking Filter button...")
            filter_btn.click()
            time.sleep(3)
            page.screenshot(path="filter_clicked.png")
            print("Saved filter_clicked.png")
            
            # Print visible elements/labels in the page now
            print("\n--- Visible inputs/labels after clicking filter ---")
            for inp in page.locator("input").all():
                if inp.is_visible():
                    print("Input ID:", inp.get_attribute("id"), "Placeholder:", inp.get_attribute("placeholder"), "Value:", inp.input_value())
            for lbl in page.locator("label").all():
                if lbl.is_visible():
                    print("Label Text:", lbl.text_content())
                    
            # Let's close/cancel filter before location test
            cancel_btn = page.locator("button:has-text('Cancel')").first
            if cancel_btn.is_visible():
                cancel_btn.click()
                time.sleep(2)
        else:
            print("Filter Icon button not visible!")

        # Now test the location button
        # The location button has a city name like Munich. Let's find buttons with class or content matching
        # In the screenshot it's a blue button. Let's find it.
        location_btn = None
        for btn in page.locator("button").all():
            try:
                text = btn.text_content().strip()
                # If it's a city name (like Munich, or containing city names)
                # Let's print any button in the middle or having text
                if text and len(text) > 2 and text != "Filter Icon" and text != "Clear" and text != "Apply" and text != "Cancel":
                    print(f"Candidate location button: '{text}' | HTML: {btn.evaluate('el => el.outerHTML')}")
                    location_btn = btn
            except Exception:
                pass
                
        if location_btn:
            print(f"Clicking location button: '{location_btn.text_content().strip()}'")
            location_btn.click()
            time.sleep(3)
            page.screenshot(path="location_clicked.png")
            print("Saved location_clicked.png")
            
            print("\n--- Visible inputs/labels after clicking location ---")
            for inp in page.locator("input").all():
                if inp.is_visible():
                    print("Input ID:", inp.get_attribute("id"), "Placeholder:", inp.get_attribute("placeholder"))
            for btn in page.locator("button").all():
                if btn.is_visible() and btn.text_content():
                    print("Visible Button Text:", btn.text_content().strip())
        else:
            print("Location button not found!")

        browser.close()

if __name__ == "__main__":
    main()
