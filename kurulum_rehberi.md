# 🚀 Yeni Bilgisayarda Lovoo Bot Kurulum Rehberi & Yol Haritası

Bu kılavuz, Lovoo Otomasyon Botu'nu tamamen temiz/yeni kurulmuş bir bilgisayarda (Windows) sıfırdan çalışır hale getirmek için yapılması gereken tüm adımları sırasıyla açıklamaktadır.

---

## 📌 Gereksinimler & Hazırlık Adımları

### 1. Python Kurulumu
1. [Python Resmi Web Sitesi'nden](https://www.python.org/downloads/) en güncel **Python 3.10+** (örn: Python 3.11 veya 3.12) Windows yükleyicisini indirin.
2. Kurulumu başlatırken pencerenin en altında bulunan **"Add python.exe to PATH"** seçeneğini **kesinlikle işaretleyin**.
3. "Install Now" seçeneğine tıklayarak kurulumu tamamlayın.

### 2. Proje Klasörünün Kopyalanması
- Proje klasörünü (`first_oto`) yeni bilgisayarda istediğiniz bir konuma (örn: Masaüstü - `C:\Users\KullaniciAdi\Desktop\first_oto`) kopyalayın.

---

## 🛠 Bağımlılıkların ve Tarayıcının Kurulması

Komut Satırını (PowerShell veya CMD) **Yönetici Olarak** açın ve proje klasörünün içine gidin:
```powershell
cd C:\Users\KullaniciAdi\Desktop\first_oto
```

### 1. Python Paketlerinin Kurulması
Aşağıdaki komutu çalıştırarak gerekli tüm Python kütüphanelerini yükleyin:
```powershell
pip install -r lovoo_bot/requirements.txt
```
*(Eğer requirements.txt dosyasında bulunmayan pyotp gibi ek kütüphaneler gerekirse: `pip install pyotp` çalıştırın).*

### 2. Playwright Tarayıcı Sürücüsünün Yüklenmesi
Botun arka planda Lovoo'ya erişebilmesi için Chromium tarayıcı çekirdeğinin kurulması gerekir:
```powershell
python -m playwright install chromium
```

---

## 📂 Veri ve Yapılandırma Dosyalarının Hazırlanması

Botun çalışabilmesi için `lovoo_bot/data/` klasörünün içindeki dosyaların doldurulması gerekir:

1. **`accounts.txt` (Mesaj Atacak Hesaplar):**
   - Format: `e-posta:şifre` veya `e-posta:şifre:TOTP_Secret`
   - *Örnek:*
     ```text
     ornekhesap1@gmail.com:sifre123
     ornekhesap2@gmail.com:sifre456:JBSWY3DPEHPK3PXP
     ```
2. **`proxies.txt` (Proxy Listesi):**
   - Format: `ip:port:user:pass` veya `ip:port`
   - *Örnek:*
     ```text
     eu.smartproxy.net:3120:username:password
     ```
3. **`user_ids.txt` (Mesaj Gönderilecek Hedef ID'ler):**
   - Satır satır Lovoo kullanıcı ID'lerini ekleyin:
     ```text
     lovoo:user:50b13ee17acab19867000187
     lovoo:user:50f1f56d0c84d3f50700012c
     ```

---

## 🔐 1. Aşama: Oturum Çerezlerini (Cookie) Toplama (Çok Önemli!)

Yeni PC'de hesapların güvenli şekilde giriş yapabilmesi ve Cloudflare / 2FA engellerine takılmaması için botu başlatmadan önce çerezleri toplamalısınız.

1. **`LovooBot.exe`** dosyasını çalıştırın veya terminalden başlatın:
   ```powershell
   python lovoo_bot/main.py
   ```
2. **"Hesaplar"** sekmesine gelin.
3. **`🔐 Oturum Çerezlerini Topla (2FA)`** butonuna basın.
4. Açılan siyah konsol ekranında tarayıcı otomatik açılacaktır:
   - Hesap bilgileri otomatik doldurulur.
   - Eğer hesapta 2FA/E-posta doğrulaması varsa kodu girin ve giriş yapın.
   - Giriş başarılı olduğunda çerezler kaydedilir ve sistem otomatik sonraki hesaba geçer.

---

## ✉ 2. Aşama: Botu Başlatma ve Mesaj Gönderimi

Çerez toplama işlemi tamamlandıktan sonra bot artık hazırdır:

1. Arayüzde **"Mesaj"** sekmesine gidin.
2. Göndermek istediğiniz mesaj şablonlarını yazın veya içe aktarın.
3. Mesajlar arası bekleme sürelerini ayarlayın.
4. **"Kontrol"** sekmesine geçerek **`▶ Mesaj Gönderimini Başlat`** butonuna tıklayın.
5. Bot, çerezleri kullanarak şifre ekranlarına uğramadan doğrudan Lovoo'ya giriş yapacak ve hedef listesindeki kullanıcılara mesajları otomatik olarak iletecektir.

---

## 🧹 3. Aşama: Sistem Temizliği (İsteğe Bağlı)
- Bot çalıştıktan sonra bilgisayardaki gereksiz geçici dosyaları temizlemek için **`Sistem_Temizlik/cleaner.py`** betiğini dilerseniz el ile sağ tıklayıp Yönetici Olarak çalıştırabilir veya bot üzerinden tetikleyebilirsiniz.
