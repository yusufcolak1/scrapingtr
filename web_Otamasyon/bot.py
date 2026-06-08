import asyncio
import logging
import os
from playwright.async_api import async_playwright
from playwright_stealth import stealth_async

# Sistem Loglama Ayarları
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - [%(funcName)s] - %(message)s",
    handlers=[
        logging.FileHandler("bot_operasyon.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)

async def bilgileri_oku(dosya_yolu):
    """Kimlik bilgilerini güvenli bir şekilde okur ve doğrulamasını yapar."""
    try:
        with open(dosya_yolu, 'r', encoding='utf-8') as dosya:
            icerik = dosya.readline().strip()
            if ':' not in icerik:
                raise ValueError("Format hatası: '.txt' dosyası 'kullanici:sifre' formatında olmalıdır.")
            return icerik.split(':', 1)
    except FileNotFoundError:
        logging.critical(f"Kimlik dosyası bulunamadı: {dosya_yolu}")
        raise
    except Exception as e:
        logging.error(f"Dosya okuma hatası: {e}")
        raise

async def sirket_otomasyonu():
    kimlik_dosyasi = "bilgiler.txt"
    oturum_durumu = "auth_state.json"
    
    # 1. Bilgileri al
    hedef_kullanici, hedef_sifre = await bilgileri_oku(kimlik_dosyasi)
    
    # Proxy ayarları (Şirketinin verdiği proxy varsa burayı düzenle, yoksa 'proxy=proxy_ayarlari' kısmını sil)
    proxy_ayarlari = {
        "server": "http://198.51.100.1:8080"
    }

    try:
        # Asenkron Playwright başlatılıyor
        async with async_playwright() as p:
            # headless=False yaparsan tarayıcının açıldığını gözünle görürsün.
            browser = await p.chromium.launch(headless=True, proxy=proxy_ayarlari)
            
            # --- 1. AŞAMA: GİRİŞ VE YETKİLENDİRME ---
            logging.info("1. Browser bağlamı başlatılıyor...")
            context_1 = await browser.new_context()
            page_1 = await context_1.new_page()
            
            # Anti-Bot önlemlerini atlat
            await stealth_async(page_1)

            logging.info("Hedef sitenin giriş sayfasına yönlendiriliyor...")
            await page_1.goto("https://hedefsite.com/login", wait_until="domcontentloaded")
            
            await page_1.fill("input[name='username']", hedef_kullanici)
            await page_1.fill("input[name='password']", hedef_sifre)
            await page_1.click("button[type='submit']")
            
            # Oturum açılışını onayla
            await page_1.wait_for_load_state("networkidle")
            
            await context_1.storage_state(path=oturum_durumu)
            logging.info("Başarılı giriş: Oturum yetkileri kaydedildi.")
            await context_1.close()

            # --- 2. AŞAMA: İZOLE BAĞLAMDA VERİ ÇEKME ---
            logging.info("2. Browser bağlamı oturum bilgileri ile ayağa kaldırılıyor...")
            context_2 = await browser.new_context(storage_state=oturum_durumu)
            page_2 = await context_2.new_page()
            await stealth_async(page_2)

            logging.info("User ID hedefine gidiliyor...")
            await page_2.goto("https://hedefsite.com/user-profile", wait_until="domcontentloaded")
            
            # Elementin görünür olmasını bekle (Maksimum 10 saniye)
            user_id_elementi = page_2.locator("#user-id")
            await user_id_elementi.wait_for(state="visible", timeout=10000)
            
            cekilen_id = await user_id_elementi.inner_text()
            logging.info(f"GÖREV BAŞARILI | ÇEKİLEN USER ID: {cekilen_id}")

            await context_2.close()
            await browser.close()
            
    except Exception as e:
        logging.error(f"Otomasyon döngüsünde kritik hata oluştu: {e}")
        
    finally:
        # Güvenlik adımı: İşlem bittikten sonra arkada yetki dosyası bırakma
        if os.path.exists(oturum_durumu):
            os.remove(oturum_durumu)
            logging.info("Geçici oturum yetki dosyası sistemden temizlendi.")

if __name__ == "__main__":
    asyncio.run(sirket_otomasyonu())