"""
Hesap yöneticisi - Lovoo hesaplarını yükler, rotasyon ve durum takibi yapar.
Her hesabın kendi şifresi ve isteğe bağlı 2FA (TOTP) anahtarı olabilir.
"""

import sys
import json
import os
import threading
import time
from typing import Optional, Callable

# pyotp isteğe bağlı — kurulu değilse 2FA çalışmaz ama diğerleri etkilenmez
try:
    import pyotp
    _PYOTP_AVAILABLE = True
except ImportError:
    _PYOTP_AVAILABLE = False


if getattr(sys, 'frozen', False):
    ROOT = os.path.join(os.path.dirname(sys.executable), 'lovoo_bot')
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATA_DIR = os.path.join(ROOT, 'data')
ACCOUNTS_FILE = os.path.join(DATA_DIR, 'accounts.txt')
STATE_FILE    = os.path.join(DATA_DIR, 'account_states.json')

STATUS_PENDING = 'bekliyor'
STATUS_USED    = 'kullanıldı'
STATUS_ERROR   = 'hata'
STATUS_ACTIVE  = 'aktif'


class AccountManager:
    def __init__(self, log_callback: Optional[Callable] = None):
        self.accounts       = []   # [{'email', 'password', 'totp_secret', 'status', 'error'}]
        self.password       = ''   # Ortak şifre (eski uyumluluk için)
        self._lock          = threading.Lock()
        self._current_index = 0
        self.log            = log_callback or (lambda msg, level='info': None)

    # ─────────────────────────────────────────────────────────────────
    # Yükleme
    # ─────────────────────────────────────────────────────────────────

    def load_accounts(self, filepath: str) -> int:
        """Dosyadan hesap listesini yükle.
        Desteklenen formatlar:
          email
          email:şifre
          email:şifre:TOTP_secret
        """
        with self._lock:
            self.accounts = []
            self._current_index = 0
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    for line in f:
                        line = line.strip()
                        if not line or '@' not in line:
                            continue
                        parts = line.split(':', 2)
                        email       = parts[0].strip()
                        pwd         = parts[1].strip() if len(parts) > 1 else ''
                        totp_secret = parts[2].strip() if len(parts) > 2 else ''
                        self.accounts.append({
                            'email':       email,
                            'password':    pwd,
                            'totp_secret': totp_secret,
                            'status':      STATUS_PENDING,
                            'error':       '',
                        })
                self.log(f"{len(self.accounts)} hesap yüklendi.", 'success')
                self._load_state()
                return len(self.accounts)
            except FileNotFoundError:
                self.log(f"Hesap dosyası bulunamadı: {filepath}", 'error')
                return 0
            except Exception as e:
                self.log(f"Hesap yükleme hatası: {e}", 'error')
                return 0

    def add_account(self, email: str, password: str, totp_secret: str = '') -> bool:
        """GUI formundan tek hesap ekle."""
        with self._lock:
            email = email.strip()
            if not email or '@' not in email:
                self.log("Geçersiz e-posta adresi!", 'error')
                return False
            # Zaten var mı?
            for acc in self.accounts:
                if acc['email'].lower() == email.lower():
                    # Güncelle
                    acc['password']    = password.strip()
                    acc['totp_secret'] = totp_secret.strip()
                    self.log(f"Hesap güncellendi: {email}", 'info')
                    self._save_state()
                    return True
            self.accounts.append({
                'email':       email,
                'password':    password.strip(),
                'totp_secret': totp_secret.strip(),
                'status':      STATUS_PENDING,
                'error':       '',
            })
            self._save_state()
            self.log(f"Hesap eklendi: {email}", 'success')
            return True

    def remove_account(self, email: str) -> bool:
        """Hesabı listeden sil."""
        with self._lock:
            before = len(self.accounts)
            self.accounts = [a for a in self.accounts if a['email'].lower() != email.lower()]
            if len(self.accounts) < before:
                self._save_state()
                self.log(f"Hesap silindi: {email}", 'info')
                return True
            return False

    # ─────────────────────────────────────────────────────────────────
    # 2FA (TOTP)
    # ─────────────────────────────────────────────────────────────────

    def get_totp_code(self, email: str) -> Optional[str]:
        """Hesaba ait anlık TOTP kodunu döndür."""
        if not _PYOTP_AVAILABLE:
            self.log("pyotp kurulu değil — 2FA devre dışı.", 'warning')
            return None
        with self._lock:
            for acc in self.accounts:
                if acc['email'].lower() == email.lower():
                    secret = acc.get('totp_secret', '').strip()
                    if not secret:
                        return None
                    try:
                        totp = pyotp.TOTP(secret)
                        code = totp.now()
                        self.log(f"2FA kodu üretildi: {email}", 'info')
                        return code
                    except Exception as e:
                        self.log(f"TOTP üretim hatası ({email}): {e}", 'error')
                        return None
        return None

    # ─────────────────────────────────────────────────────────────────
    # Ortak şifre (eski uyumluluk)
    # ─────────────────────────────────────────────────────────────────

    def set_password(self, password: str):
        self.password = password

    # ─────────────────────────────────────────────────────────────────
    # Hesap seçimi
    # ─────────────────────────────────────────────────────────────────

    def _resolve_password(self, acc: dict) -> str:
        """Hesabın kendi şifresi varsa onu, yoksa ortak şifreyi döndür."""
        return acc.get('password', '') or self.password

    def get_next_account(self) -> Optional[dict]:
        """Sıradaki kullanılmamış hesabı döndür."""
        with self._lock:
            for i, acc in enumerate(self.accounts):
                if acc['status'] == STATUS_PENDING:
                    acc['status'] = STATUS_ACTIVE
                    self._current_index = i
                    self._save_state()
                    self.log(f"Hesap alındı: {acc['email']}", 'info')
                    return {
                        'email':       acc['email'],
                        'password':    self._resolve_password(acc),
                        'totp_secret': acc.get('totp_secret', ''),
                        'index':       i,
                    }
            self.log("Kullanılabilir hesap kalmadı!", 'error')
            return None

    def get_account_by_index(self, index: int) -> Optional[dict]:
        """Belirli index'teki hesabı döndür."""
        with self._lock:
            if 0 <= index < len(self.accounts):
                acc = self.accounts[index]
                return {
                    'email':       acc['email'],
                    'password':    self._resolve_password(acc),
                    'totp_secret': acc.get('totp_secret', ''),
                    'index':       index,
                }
            return None

    # ─────────────────────────────────────────────────────────────────
    # Durum işaretleme
    # ─────────────────────────────────────────────────────────────────

    def mark_used(self, email: str):
        with self._lock:
            for acc in self.accounts:
                if acc['email'] == email:
                    acc['status'] = STATUS_USED
                    break
            self._save_state()
            self.log(f"Hesap kullanıldı işaretlendi: {email}", 'info')

    def mark_error(self, email: str, reason: str = ''):
        with self._lock:
            for acc in self.accounts:
                if acc['email'] == email:
                    acc['status'] = STATUS_ERROR
                    acc['error']  = reason
                    break
            self._save_state()
            self.log(f"Hesap hata işaretlendi: {email} — {reason}", 'error')

    def mark_pending(self, email: str):
        with self._lock:
            for acc in self.accounts:
                if acc['email'] == email:
                    acc['status'] = STATUS_PENDING
                    acc['error']  = ''
                    break
            self._save_state()

    def get_all_accounts(self) -> list:
        with self._lock:
            return list(self.accounts)

    def has_available_accounts(self) -> bool:
        with self._lock:
            return any(a['status'] == STATUS_PENDING for a in self.accounts)

    def pending_count(self) -> int:
        with self._lock:
            return sum(1 for a in self.accounts if a['status'] == STATUS_PENDING)

    def reset_all(self):
        with self._lock:
            for acc in self.accounts:
                acc['status'] = STATUS_PENDING
                acc['error']  = ''
            self._current_index = 0
            self._save_state()
        self.log("Tüm hesaplar sıfırlandı.", 'info')

    # ─────────────────────────────────────────────────────────────────
    # Kalıcı durum
    # ─────────────────────────────────────────────────────────────────

    def _save_state(self):
        try:
            os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
            data = {
                'accounts': [
                    {
                        'email':       a['email'],
                        'password':    a.get('password', ''),
                        'totp_secret': a.get('totp_secret', ''),
                        'status':      a['status'],
                        'error':       a['error'],
                    }
                    for a in self.accounts
                ]
            }
            with open(STATE_FILE, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self.log(f"Durum kaydedilemedi: {e}", 'error')

    def _load_state(self):
        if not os.path.exists(STATE_FILE):
            return
        try:
            with open(STATE_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
            saved = {item['email']: item for item in data.get('accounts', [])}
            for acc in self.accounts:
                if acc['email'] in saved:
                    s = saved[acc['email']]
                    acc['status']      = s.get('status', STATUS_PENDING)
                    acc['error']       = s.get('error', '')
                    # Kaydedilmiş şifre / secret varsa ve o hesap boşsa al
                    if not acc.get('password') and s.get('password'):
                        acc['password'] = s['password']
                    if not acc.get('totp_secret') and s.get('totp_secret'):
                        acc['totp_secret'] = s['totp_secret']
            self.log("Önceki hesap durumları yüklendi.", 'info')
        except Exception:
            pass
