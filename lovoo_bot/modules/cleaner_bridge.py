"""
Sistem temizleyici köprüsü - /Sisrem_Temizlik/cleaner.py'yi subprocess ile çalıştırır.
"""

import subprocess
import os
import sys
from typing import Optional, Callable


# Calisma dizinini algila (EXE veya betik olarak)
if getattr(sys, 'frozen', False):
    _base_dir = os.path.dirname(sys.executable)
else:
    _base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_possible_paths = [
    os.path.join(_base_dir, 'Sistem_Temizlik', 'cleaner.py'),
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'Sistem_Temizlik', 'cleaner.py'),
    os.path.join('C:\\', 'Sistem_Temizlik', 'cleaner.py')
]

CLEANER_PATH = _possible_paths[0]
for p in _possible_paths:
    if os.path.exists(p):
        CLEANER_PATH = p
        break


class CleanerBridge:
    def __init__(self, log_callback: Optional[Callable] = None):
        self.cleaner_path = CLEANER_PATH
        self.log = log_callback or (lambda msg, level='info': None)

    def set_cleaner_path(self, path: str):
        self.cleaner_path = path

    def run(self, timeout: int = 60) -> bool:
        """
        cleaner.py'yi çalıştır. Mevcut değilse uyar ama devam et.
        Başarılıysa True, hata/mevcut değilse False döndür.
        """
        if not os.path.exists(self.cleaner_path):
            self.log(f"Temizleyici bulunamadı: {self.cleaner_path} — atlanıyor.", 'warning')
            return False

        try:
            self.log(f"Sistem temizliği başlatılıyor: {self.cleaner_path}", 'info')
            result = subprocess.run(
                [sys.executable, self.cleaner_path, '--silent'],
                capture_output=True,
                timeout=timeout,
                encoding='utf-8',
                errors='replace',
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0,
            )
            if result.returncode == 0:
                self.log("Sistem temizliği tamamlandı.", 'success')
                if result.stdout and result.stdout.strip():
                    self.log(f"Temizleyici çıktı: {result.stdout.strip()[:500]}", 'info')
                return True
            else:
                stderr_msg = (result.stderr or '').strip()[:300]
                self.log(f"Temizleyici hata kodu {result.returncode}: {stderr_msg}", 'error')
                return False
        except subprocess.TimeoutExpired:
            self.log(f"Temizleyici zaman aşımına uğradı ({timeout}s)", 'error')
            return False
        except Exception as e:
            self.log(f"Temizleyici çalıştırma hatası: {e}", 'error')
            return False
