"""
Lovoo Bot - Giriş noktası
Kullanım: python main.py
"""

import os
import sys

# Playwright tarayıcı yolunu Windows üzerinde ms-playwright olarak sabitle (PyInstaller uyumluluğu için)
if os.name == 'nt':
    user_profile = os.environ.get("USERPROFILE")
    if user_profile:
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = os.path.join(user_profile, "AppData", "Local", "ms-playwright")

# Proje kökünü Python yoluna ekle
if getattr(sys, 'frozen', False):
    ROOT = os.path.join(os.path.dirname(sys.executable), 'lovoo_bot')
else:
    ROOT = os.path.dirname(os.path.abspath(__file__))

if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def bootstrap():
    """Gerekli dizinleri oluştur, bağımlılıkları kontrol et."""
    for folder in ['data', 'logs']:
        os.makedirs(os.path.join(ROOT, folder), exist_ok=True)

    # Temel dosyaları oluştur (yoksa)
    for fname in ['data/accounts.txt', 'data/proxies.txt', 'data/user_ids.txt']:
        fpath = os.path.join(ROOT, fname)
        if not os.path.exists(fpath):
            open(fpath, 'w', encoding='utf-8').close()

    # Playwright kontrolü ve otomatik tarayıcı kurulumu
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        # GUI üzerinden hata göster
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "Hata",
                "playwright kütüphanesi kurulu değil.\n"
                "Lütfen komut satırından 'pip install -r requirements.txt' çalıştırın."
            )
            root.destroy()
        except Exception:
            pass
        print("[HATA] playwright kurulu değil.")
        print("Çalıştırın: pip install -r requirements.txt")
        sys.exit(1)

    try:
        with sync_playwright() as p:
            executable_path = p.chromium.executable_path
            if not os.path.exists(executable_path):
                # GUI üzerinden indirme durum penceresi aç
                try:
                    import tkinter as tk
                    from tkinter import ttk
                    import threading
                    
                    status_root = tk.Tk()
                    status_root.title("Sistem Kurulumu")
                    status_root.geometry("400x150")
                    status_root.configure(bg='#1e1e2e')
                    status_root.resizable(False, False)
                    
                    # Pencereyi ortala
                    screen_width = status_root.winfo_screenwidth()
                    screen_height = status_root.winfo_screenheight()
                    x = (screen_width - 400) // 2
                    y = (screen_height - 150) // 2
                    status_root.geometry(f"400x150+{x}+{y}")
                    
                    label = tk.Label(
                        status_root,
                        text="Playwright Chromium tarayıcısı eksik.\nOtomatik indiriliyor, lütfen bekleyin...",
                        font=('Segoe UI', 11, 'bold'),
                        bg='#1e1e2e', fg='#e2e8f0'
                    )
                    label.pack(pady=20)
                    
                    # ttk stili özelleştirme
                    style = ttk.Style(status_root)
                    style.theme_use('clam')
                    style.configure('Horizontal.TProgressbar', troughcolor='#334155', background='#7c3aed', thickness=16)
                    
                    progress = ttk.Progressbar(
                        status_root, mode='indeterminate', length=300, style='Horizontal.TProgressbar'
                    )
                    progress.pack(pady=5)
                    progress.start(10)
                    
                    install_error = []
                    
                    def do_install():
                        try:
                            from playwright._impl._driver import compute_driver_executable, get_driver_env
                            import subprocess
                            driver_executable, driver_cli = compute_driver_executable()
                            completed_process = subprocess.run(
                                [driver_executable, driver_cli, "install", "chromium"],
                                env=get_driver_env(),
                                capture_output=True,
                                text=True
                            )
                            if completed_process.returncode != 0:
                                raise Exception(
                                    completed_process.stderr or f"Hata kodu: {completed_process.returncode}"
                                )
                        except Exception as inst_err:
                            install_error.append(inst_err)
                        finally:
                            status_root.after(0, status_root.destroy)
                    
                    t = threading.Thread(target=do_install, daemon=True)
                    t.start()
                    status_root.mainloop()
                    
                    if install_error:
                        raise install_error[0]
                    
                    # Başarı mesajı
                    success_root = tk.Tk()
                    success_root.withdraw()
                    messagebox.showinfo("Başarılı", "Chromium tarayıcısı başarıyla yüklendi! Bot başlatılıyor.")
                    success_root.destroy()
                    
                except Exception as gui_err:
                    # GUI başarısız olursa terminal fallback
                    print(f"[BİLGİ] Playwright Chromium tarayıcısı bulunamadı. Otomatik kurulum başlatılıyor... (Hata: {gui_err})")
                    from playwright._impl._driver import compute_driver_executable, get_driver_env
                    import subprocess
                    driver_executable, driver_cli = compute_driver_executable()
                    completed_process = subprocess.run(
                        [driver_executable, driver_cli, "install", "chromium"],
                        env=get_driver_env(),
                        check=True
                    )
                    print("[BAŞARILI] Playwright Chromium tarayıcısı başarıyla kuruldu.")
    except Exception as e:
        # GUI üzerinden hata göster
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "Kurulum Hatası",
                f"Playwright tarayıcı kurulumu başarısız oldu:\n{e}\n\n"
                "Lütfen komut satırından manuel olarak 'python -m playwright install chromium' çalıştırın."
            )
            root.destroy()
        except Exception:
            pass
        print(f"[UYARI] Playwright tarayıcı kontrolü veya otomatik kurulumu başarısız oldu: {e}")





def main():
    bootstrap()

    from gui.app import LovooApp
    app = LovooApp()
    app.mainloop()


if __name__ == '__main__':
    main()
