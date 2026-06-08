"""
Proxy yöneticisi - Proxy yükleme, test etme ve rotasyon işlemleri.
Format: host:port:kullanici:sifre (her satır)
"""

import threading
import requests
from typing import Optional, Callable


class ProxyManager:
    def __init__(self, log_callback: Optional[Callable] = None):
        self.proxies = []   # [{'host': str, 'port': str, 'user': str, 'pass': str, 'ok': bool}]
        self._lock = threading.Lock()
        self._index = 0
        self.log = log_callback or (lambda msg, level='info': None)

    def load_proxies(self, filepath: str) -> int:
        """Proxy listesini dosyadan yükle."""
        with self._lock:
            self.proxies = []
            self._index = 0
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        parts = line.split(':')
                        if len(parts) == 4:
                            self.proxies.append({
                                'host': parts[0],
                                'port': parts[1],
                                'user': parts[2],
                                'pass': parts[3],
                                'ok': True
                            })
                        elif len(parts) == 2:
                            # Kullanıcı adı/şifresiz proxy
                            self.proxies.append({
                                'host': parts[0],
                                'port': parts[1],
                                'user': '',
                                'pass': '',
                                'ok': True
                            })
                        else:
                            self.log(f"Geçersiz proxy formatı: {line}", 'error')
                self.log(f"{len(self.proxies)} proxy yüklendi.", 'success')
                return len(self.proxies)
            except FileNotFoundError:
                self.log(f"Proxy dosyası bulunamadı: {filepath}", 'error')
                return 0
            except Exception as e:
                self.log(f"Proxy yükleme hatası: {e}", 'error')
                return 0

    def test_proxy(self, proxy: dict, timeout: int = 10) -> bool:
        """Tek bir proxy'yi test et."""
        try:
            url = 'https://api.ipify.org?format=json'
            proxy_url = self._build_proxy_url(proxy)
            proxies = {'https': proxy_url, 'http': proxy_url}
            resp = requests.get(url, proxies=proxies, timeout=timeout)
            if resp.status_code == 200:
                ip = resp.json().get('ip', '?')
                self.log(f"Proxy OK: {proxy['host']}:{proxy['port']} → IP: {ip}", 'success')
                return True
            return False
        except Exception as e:
            self.log(f"Proxy başarısız: {proxy['host']}:{proxy['port']} — {e}", 'error')
            return False

    def test_all_proxies(self, status_callback: Optional[Callable] = None):
        """Tüm proxyleri test et, GUI güncelleme callback'i ile."""
        with self._lock:
            proxies_copy = list(self.proxies)

        for i, proxy in enumerate(proxies_copy):
            result = self.test_proxy(proxy)
            with self._lock:
                if i < len(self.proxies):
                    self.proxies[i]['ok'] = result
            if status_callback:
                status_callback(i, result)

    def get_next_proxy(self) -> Optional[dict]:
        """Round-robin ile sıradaki çalışan proxy'yi döndür."""
        with self._lock:
            if not self.proxies:
                self.log("Proxy listesi boş!", 'error')
                return None

            # Çalışan proxy'leri filtrele
            working = [p for p in self.proxies if p['ok']]
            if not working:
                self.log("Tüm proxy'ler başarısız!", 'error')
                return None

            proxy = working[self._index % len(working)]
            self._index = (self._index + 1) % len(working)
            self.log(f"Proxy seçildi: {proxy['host']}:{proxy['port']}", 'info')
            return dict(proxy)

    def get_proxy_for_browser(self) -> Optional[dict]:
        """Playwright için proxy dict döndür."""
        proxy = self.get_next_proxy()
        if not proxy:
            return None
        result = {
            'server': f"http://{proxy['host']}:{proxy['port']}"
        }
        if proxy['user']:
            result['username'] = proxy['user']
            result['password'] = proxy['pass']
        return result

    def mark_failed(self, proxy: dict):
        """Proxy'yi başarısız olarak işaretle."""
        with self._lock:
            for p in self.proxies:
                if p['host'] == proxy.get('host') and p['port'] == proxy.get('port'):
                    p['ok'] = False
                    break
        self.log(f"Proxy başarısız işaretlendi: {proxy.get('host')}:{proxy.get('port')}", 'error')

    def get_all_proxies(self) -> list:
        with self._lock:
            return list(self.proxies)

    def has_working_proxies(self) -> bool:
        with self._lock:
            return any(p['ok'] for p in self.proxies)

    def working_count(self) -> int:
        with self._lock:
            return sum(1 for p in self.proxies if p['ok'])

    def _build_proxy_url(self, proxy: dict) -> str:
        if proxy['user']:
            return f"http://{proxy['user']}:{proxy['pass']}@{proxy['host']}:{proxy['port']}"
        return f"http://{proxy['host']}:{proxy['port']}"
