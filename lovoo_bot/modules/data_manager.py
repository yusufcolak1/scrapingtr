"""
Merkezi veri yöneticisi.
Tüm kalıcı verileri JSON formatında yönetir:
  - user_ids.json     → lokasyon bazlı user ID'ler
  - sent_messages.json → mesaj gönderilmiş kullanıcılar
  - messages.json     → mesaj şablonları (100+ metin)
"""

import sys
import json
import os
import random
import threading
from datetime import datetime
from typing import Callable, Dict, List, Optional, Set

if getattr(sys, 'frozen', False):
    ROOT = os.path.join(os.path.dirname(sys.executable), 'lovoo_bot')
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATA_DIR = os.path.join(ROOT, 'data')
USER_IDS_JSON    = os.path.join(DATA_DIR, 'user_ids.json')
SENT_MSG_JSON    = os.path.join(DATA_DIR, 'sent_messages.json')
MESSAGES_JSON    = os.path.join(DATA_DIR, 'messages.json')


class DataManager:
    def __init__(self, log_callback: Optional[Callable] = None):
        self._lock = threading.Lock()
        self.log = log_callback or (lambda msg, level='info': None)
        os.makedirs(DATA_DIR, exist_ok=True)

    # ──────────────────────────────────────────────────────────────
    # USER ID YÖNETİMİ (lokasyon bazlı JSON)
    # ──────────────────────────────────────────────────────────────

    def load_all_user_ids(self) -> Dict[str, List[str]]:
        """user_ids.json → { "Munich": ["lovoo:user:xxx", ...], ... }"""
        try:
            if os.path.exists(USER_IDS_JSON):
                with open(USER_IDS_JSON, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception as e:
            self.log(f"user_ids.json okuma hatası: {e}", 'error')
        return {}

    def get_ids_for_location(self, location: str) -> List[str]:
        return self.load_all_user_ids().get(location, [])

    def get_all_ids_flat(self) -> List[str]:
        """Tüm lokasyonlardaki ID'leri düz liste olarak döndür (benzersiz)."""
        data = self.load_all_user_ids()
        all_ids: Set[str] = set()
        for loc_ids in data.values():
            if isinstance(loc_ids, list):
                all_ids.update(loc_ids)
        return list(all_ids)

    def get_location_stats(self) -> Dict[str, int]:
        """Her lokasyon için ID sayısını döndür."""
        data = self.load_all_user_ids()
        return {loc: len(ids) for loc, ids in data.items() if isinstance(ids, list)}

    def add_ids_for_location(self, location: str, new_ids: List[str]) -> int:
        """Lokasyon için yeni ID'ler ekle (duplicate kontrolü). Gerçek eklenen sayısını döndür."""
        with self._lock:
            data = self.load_all_user_ids()
            existing = set(data.get(location, []))
            to_add = [uid for uid in new_ids if uid not in existing]
            if to_add:
                existing.update(to_add)
                data[location] = sorted(existing)  # tutarlı sıralama
                self._save_json(USER_IDS_JSON, data)
                self.log(
                    f"[{location}] {len(to_add)} yeni ID eklendi. "
                    f"Bu lokasyon toplam: {len(data[location])}",
                    'success'
                )
            return len(to_add)

    def clear_ids_for_location(self, location: str):
        with self._lock:
            data = self.load_all_user_ids()
            if location in data:
                data.pop(location)
                self._save_json(USER_IDS_JSON, data)
                self.log(f"[{location}] ID listesi temizlendi.", 'warning')

    def clear_all_ids(self):
        """Kayıtlı tüm ID'leri tamamen siler."""
        with self._lock:
            self._save_json(USER_IDS_JSON, {})
            self.log("Kayıtlı tüm ID'ler tamamen temizlendi.", 'warning')

    def clear_sent_messages(self):
        """Gönderilen mesaj geçmişini tamamen temizler."""
        with self._lock:
            self._save_json(SENT_MSG_JSON, {})
            self.log("Tüm gönderilen mesaj geçmişi tamamen temizlendi.", 'warning')

    def list_locations(self) -> List[str]:
        return list(self.load_all_user_ids().keys())

    # ──────────────────────────────────────────────────────────────
    # GÖNDERİLEN MESAJ TAKİBİ (JSON)
    # ──────────────────────────────────────────────────────────────

    def load_sent_messages(self) -> Dict[str, dict]:
        """{ "lovoo:user:xxx": { account, timestamp, message }, ... }"""
        try:
            if os.path.exists(SENT_MSG_JSON):
                with open(SENT_MSG_JSON, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception as e:
            self.log(f"sent_messages.json okuma hatası: {e}", 'error')
        return {}

    def is_message_sent(self, user_id: str) -> bool:
        return user_id in self.load_sent_messages()

    def mark_message_sent(self, user_id: str, account_email: str, message: str):
        with self._lock:
            data = self.load_sent_messages()
            data[user_id] = {
                'account': account_email,
                'timestamp': datetime.now().isoformat(),
                'message': message[:200],  # ilk 200 karakter
            }
            self._save_json(SENT_MSG_JSON, data)

    def get_pending_ids(self) -> List[str]:
        """Mesaj gönderilmemiş tüm ID'leri döndür."""
        all_ids = set(self.get_all_ids_flat())
        sent    = set(self.load_sent_messages().keys())
        return list(all_ids - sent)

    def get_stats(self) -> Dict[str, int]:
        """total, sent, pending, error sayılarını döndür."""
        all_ids = self.get_all_ids_flat()
        sent    = self.load_sent_messages()
        pending = [uid for uid in all_ids if uid not in sent]
        return {
            'total':   len(all_ids),
            'sent':    len(sent),
            'pending': len(pending),
        }

    # ──────────────────────────────────────────────────────────────
    # MESAJ ŞABLONLARI
    # ──────────────────────────────────────────────────────────────

    def load_messages(self) -> List[str]:
        """Kayıtlı mesaj şablonlarını yükle."""
        try:
            if os.path.exists(MESSAGES_JSON):
                with open(MESSAGES_JSON, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    return data.get('messages', [])
        except Exception as e:
            self.log(f"messages.json okuma hatası: {e}", 'error')
        return []

    def import_messages_from_file(self, filepath: str) -> int:
        """
        Metin dosyasından mesaj şablonlarını içe aktar.
        İki format desteklenir:
        
        Format 1 (her satır bir mesaj):
            Merhaba {isim}! Nasılsın?
            Hey {isim}! Wie geht es dir?
        
        Format 2 (boş satırla ayrılmış paragraflar):
            Merhaba {isim}! Nasılsın?
            İkinci satır devam
            
            Hey {isim}! Bu ayrı bir mesaj
        """
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                content = f.read()

            # Docstring bloklarını temizle (""" ... """)
            import re
            content = re.sub(r'""".*?"""', '', content, flags=re.DOTALL)
            
            # Boş satır var mı kontrol et (Format 2 tespiti)
            has_blank_lines = '\n\n' in content.strip()
            
            if has_blank_lines:
                # Format 2: Boş satırla ayrılmış paragraflar
                paragraphs = [p.strip() for p in content.split('\n\n') if p.strip()]
            else:
                # Format 1: Her satır ayrı bir mesaj
                paragraphs = [line.strip() for line in content.splitlines() if line.strip()]

            # Yorum satırlarını, boş/anlamsız satırları filtrele
            raw = []
            for p in paragraphs:
                # Yorum satırlarını atla
                if p.startswith('#'):
                    continue
                # '"""' gibi Python docstring kalıntılarını atla
                if p.strip() in ('"""', "'''", '""', "''"):
                    continue
                # Çok kısa anlamsız mesajları atla (en az 5 karakter)
                if len(p.strip()) < 5:
                    continue
                raw.append(p)

            if raw:
                existing = self.load_messages()
                combined = list(dict.fromkeys(existing + raw))  # sıra koru, deduplicate
                self._save_json(MESSAGES_JSON, {
                    'messages':    combined,
                    'count':       len(combined),
                    'last_import': datetime.now().isoformat(),
                    'source':      os.path.basename(filepath),
                })
                self.log(f"{len(raw)} mesaj okundu. Toplam şablon: {len(combined)}", 'success')
                return len(combined)
            else:
                self.log("Dosyada geçerli mesaj bulunamadı!", 'warning')
        except Exception as e:
            self.log(f"Mesaj içe aktarma hatası: {e}", 'error')
        return 0

    def save_messages(self, messages: List[str]) -> int:
        """Mesaj listesini doğrudan kaydet (GUI Text widget'tan)."""
        with self._lock:
            clean = [m.strip() for m in messages if m.strip()]
            self._save_json(MESSAGES_JSON, {
                'messages':  clean,
                'count':     len(clean),
                'last_save': datetime.now().isoformat(),
            })
            self.log(f"{len(clean)} mesaj şablonu kaydedildi.", 'success')
            return len(clean)

    def messages_as_text(self) -> str:
        """Tüm mesajları boş satırla ayrılmış metin olarak döndür (görüntüleme + düzenleme için)."""
        return '\n\n'.join(self.load_messages())

    def get_random_message(self, profile_name: str = 'Kullanıcı') -> str:
        """Rastgele mesaj şablonu seç ve {isim} yerine profil adını koy."""
        messages = self.load_messages()
        tmpl = random.choice(messages) if messages else "Merhaba {isim}! Nasılsın?"
        return tmpl.replace('{isim}', profile_name)

    def message_count(self) -> int:
        return len(self.load_messages())

    # ──────────────────────────────────────────────────────────────
    # ÖZEL YARDIMCILAR
    # ──────────────────────────────────────────────────────────────

    def _save_json(self, filepath: str, data):
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        tmp = filepath + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, filepath)  # atomic write (dosya bozulmasını engeller)
