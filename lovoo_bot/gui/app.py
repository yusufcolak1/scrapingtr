"""
Ana GUI - tkinter tabanlı Lovoo Bot kontrol paneli.
Sekmeler: Hesaplar, Proxy, Filtreler, Mesaj, Kontrol
"""

import os
import sys
import json
import queue
import threading
import tkinter as tk
from datetime import datetime
from tkinter import ttk, filedialog, messagebox, scrolledtext

# Modüllerin bulunması için proje kökünü ekle
if getattr(sys, 'frozen', False):
    ROOT = os.path.join(os.path.dirname(sys.executable), 'lovoo_bot')
else:
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from modules.account_manager import AccountManager
from modules.proxy_manager import ProxyManager
from modules.scraper import Scraper
from modules.messenger import Messenger
from modules.cleaner_bridge import CleanerBridge
from modules.data_manager import DataManager
from modules.session_manager import SessionManager


CONFIG_FILE = os.path.join(ROOT, 'config.json')
LOG_FILE = os.path.join(ROOT, 'logs', 'bot.log')

# Renk paleti
COLOR_BG = '#1e1e2e'
COLOR_PANEL = '#2a2a3e'
COLOR_ACCENT = '#7c3aed'
COLOR_SUCCESS = '#22c55e'
COLOR_ERROR = '#ef4444'
COLOR_WARNING = '#f59e0b'
COLOR_INFO = '#60a5fa'
COLOR_TEXT = '#e2e8f0'
COLOR_MUTED = '#94a3b8'
COLOR_ENTRY = '#334155'
COLOR_BTN = '#4c1d95'
COLOR_BTN_HOVER = '#6d28d9'
COLOR_BTN_DANGER = '#7f1d1d'


class LovooApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Lovoo Bot — Kontrol Paneli")
        self.geometry("1000x720")
        self.minsize(900, 640)
        self.configure(bg=COLOR_BG)

        # İş parçacıkları arası kuyruk
        self._log_queue = queue.Queue()
        self._running_thread: threading.Thread = None
        self._stop_event = threading.Event()

        # Modüller
        self.account_mgr = AccountManager(self._enqueue_log)
        self.proxy_mgr   = ProxyManager(self._enqueue_log)
        self.cleaner     = CleanerBridge(self._enqueue_log)
        self.data_mgr    = DataManager(self._enqueue_log)
        self.session_mgr = SessionManager(self._enqueue_log)

        # 2FA dialog için threading event
        self._twofa_event = threading.Event()
        self._twofa_code  = ''  # GUI'den alınan kod

        # İstatistikler
        self._stat_total = tk.StringVar(value="0")
        self._stat_sent = tk.StringVar(value="0")
        self._stat_remaining = tk.StringVar(value="0")
        self._stat_error = tk.StringVar(value="0")

        # Cinsiyet Filtreleri (Lovoo Birebir Filtreleme İçin)
        self._interested_men = tk.BooleanVar(value=False)
        self._interested_women = tk.BooleanVar(value=True)
        self._interested_nonbinary = tk.BooleanVar(value=False)
        self._use_cdp = tk.BooleanVar(value=False)

        self._build_ui()
        self._load_config()

        # Otomatik hesap ve proxy yukleme
        default_accounts = os.path.join(ROOT, 'data', 'accounts.txt')
        if os.path.exists(default_accounts):
            try:
                self.account_mgr.load_accounts(default_accounts)
                self._refresh_accounts_tree()
            except Exception as e:
                self._enqueue_log(f"Varsayılan hesaplar yüklenirken hata: {e}", 'error')

        default_proxies = os.path.join(ROOT, 'data', 'proxies.txt')
        if os.path.exists(default_proxies):
            try:
                self.proxy_mgr.load_proxies(default_proxies)
                self._refresh_proxy_tree()
                active = f"{self.proxy_mgr.working_count()} / {len(self.proxy_mgr.get_all_proxies())} çalışıyor"
                self._lbl_active_proxy.config(text=active)
            except Exception as e:
                self._enqueue_log(f"Varsayılan proxyler yüklenirken hata: {e}", 'error')

        self._poll_log_queue()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ─────────────────────────────────────────────────────────────────
    # UI İnşası
    # ─────────────────────────────────────────────────────────────────

    def _build_ui(self):
        # Başlık çubuğu
        header = tk.Frame(self, bg=COLOR_ACCENT, height=50)
        header.pack(fill=tk.X)
        tk.Label(
            header, text="  LOVOO BOT  ",
            font=('Segoe UI', 16, 'bold'),
            bg=COLOR_ACCENT, fg='white'
        ).pack(side=tk.LEFT, padx=12, pady=10)

        # ttk stili
        style = ttk.Style(self)
        style.theme_use('clam')
        self._configure_style(style)

        # Ana notebook (sekmeler)
        self._notebook = ttk.Notebook(self)
        self._notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        self._tab_accounts = ttk.Frame(self._notebook)
        self._tab_proxy = ttk.Frame(self._notebook)
        self._tab_filters = ttk.Frame(self._notebook)
        self._tab_message = ttk.Frame(self._notebook)
        self._tab_control = ttk.Frame(self._notebook)
        self._tab_stats = ttk.Frame(self._notebook)

        self._notebook.add(self._tab_accounts, text='  Hesaplar  ')
        self._notebook.add(self._tab_proxy, text='  Proxy  ')
        self._notebook.add(self._tab_filters, text='  Filtreler  ')
        self._notebook.add(self._tab_message, text='  Mesaj  ')
        self._notebook.add(self._tab_control, text='  Kontrol  ')
        self._notebook.add(self._tab_stats, text='  Analiz & Grafik  ')

        self._build_accounts_tab()
        self._build_proxy_tab()
        self._build_filters_tab()
        self._build_message_tab()
        self._build_control_tab()
        self._build_stats_tab()

        self._notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _configure_style(self, style: ttk.Style):
        style.configure('TNotebook', background=COLOR_BG, borderwidth=0)
        style.configure('TNotebook.Tab',
                        background=COLOR_PANEL, foreground=COLOR_MUTED,
                        padding=[14, 8], font=('Segoe UI', 10))
        style.map('TNotebook.Tab',
                  background=[('selected', COLOR_ACCENT)],
                  foreground=[('selected', 'white')])
        style.configure('TFrame', background=COLOR_PANEL)
        style.configure('TLabel', background=COLOR_PANEL, foreground=COLOR_TEXT,
                        font=('Segoe UI', 10))
        style.configure('TEntry', fieldbackground=COLOR_ENTRY, foreground=COLOR_TEXT,
                        insertcolor=COLOR_TEXT)
        style.configure('TCombobox', fieldbackground=COLOR_ENTRY, foreground=COLOR_TEXT)
        style.configure('TSpinbox', fieldbackground=COLOR_ENTRY, foreground=COLOR_TEXT)
        style.configure('TCheckbutton', background=COLOR_PANEL, foreground=COLOR_TEXT)
        style.configure('Horizontal.TProgressbar', troughcolor=COLOR_ENTRY,
                        background=COLOR_ACCENT, thickness=16)
        style.configure('Treeview',
                        background=COLOR_ENTRY, foreground=COLOR_TEXT,
                        fieldbackground=COLOR_ENTRY, rowheight=24)
        style.configure('Treeview.Heading',
                        background=COLOR_PANEL, foreground=COLOR_MUTED,
                        font=('Segoe UI', 9, 'bold'))
        style.map('Treeview', background=[('selected', COLOR_ACCENT)])

    # ─────────────────────────────────────────────────────────────────
    # Hesaplar Sekmesi
    # ─────────────────────────────────────────────────────────────────

    def _build_accounts_tab(self):
        tab = self._tab_accounts
        tab.configure(style='TFrame')

        # ════════════════════════════════════════════════════════════════
        # SCRAPER HESABI (ID Toplama) — 2FA Destekli
        # ════════════════════════════════════════════════════════════════
        scraper_frame = tk.LabelFrame(
            tab,
            text="  📱  ID Toplama Hesabı  (2FA Destekli) ",
            bg=COLOR_PANEL, fg=COLOR_ACCENT,
            font=('Segoe UI', 10, 'bold'),
            bd=2, relief='groove'
        )
        scraper_frame.pack(fill=tk.X, padx=14, pady=(14, 6))

        # Satır 1: E-posta + Şifre
        sc_row1 = ttk.Frame(scraper_frame)
        sc_row1.pack(fill=tk.X, padx=12, pady=(10, 4))

        ttk.Label(sc_row1, text="E-posta:").pack(side=tk.LEFT, padx=(0, 4))
        self._sc_email_var = tk.StringVar()
        ttk.Entry(sc_row1, textvariable=self._sc_email_var, width=28,
                  font=('Segoe UI', 10)).pack(side=tk.LEFT, padx=(0, 14))

        ttk.Label(sc_row1, text="Şifre:").pack(side=tk.LEFT, padx=(0, 4))
        self._sc_pass_var = tk.StringVar()
        self._sc_pass_entry = ttk.Entry(
            sc_row1, textvariable=self._sc_pass_var,
            show='●', width=22, font=('Segoe UI', 10)
        )
        self._sc_pass_entry.pack(side=tk.LEFT, padx=(0, 6))

        sc_show_var = tk.BooleanVar()
        def toggle_sc_show():
            self._sc_pass_entry.config(show='' if sc_show_var.get() else '●')
        ttk.Checkbutton(sc_row1, text="Göster", variable=sc_show_var,
                        command=toggle_sc_show).pack(side=tk.LEFT)

        # Satır 2: Bağlan butonu + Durum etiketi
        sc_row2 = ttk.Frame(scraper_frame)
        sc_row2.pack(fill=tk.X, padx=12, pady=(4, 10))

        self._btn_sc_connect = self._make_btn(
            sc_row2, "🔗  Bağlan & E-posta Doğrula",
            self._connect_scraper_account
        )
        self._btn_sc_connect.pack(side=tk.LEFT, padx=(0, 12))

        self._btn_sc_clear = self._make_btn(
            sc_row2, "🗑  Oturumu Temizle",
            self._clear_scraper_session, style='danger'
        )
        self._btn_sc_clear.pack(side=tk.LEFT)

        # Durum göstergesi
        self._lbl_sc_status = tk.Label(
            sc_row2,
            text="│  Durum: Bağlı değil",
            bg=COLOR_PANEL, fg=COLOR_MUTED,
            font=('Segoe UI', 9, 'italic')
        )
        self._lbl_sc_status.pack(side=tk.LEFT, padx=(16, 0))

        # Başlangıç durumunu güncelle
        self._refresh_scraper_status()

        # ── Üst buton satırı ──────────────────────────────────────────
        top = ttk.Frame(tab)
        top.pack(fill=tk.X, padx=14, pady=(4, 4))

        self._btn_import_accounts = self._make_btn(
            top, "Hesapları İçe Aktar", self._import_accounts, icon='📂'
        )
        self._btn_import_accounts.pack(side=tk.LEFT, padx=(0, 10))

        self._btn_reset_accounts = self._make_btn(
            top, "Tümünü Sıfırla", self._reset_accounts, style='danger'
        )
        self._btn_reset_accounts.pack(side=tk.LEFT)

        # Seçili hesabı sil
        self._btn_del_account = self._make_btn(
            top, "Seçiliyi Sil", self._delete_selected_account, style='danger'
        )
        self._btn_del_account.pack(side=tk.LEFT, padx=(10, 0))

        # Çerez Topla butonu
        self._btn_collect_sessions = self._make_btn(
            top, "Oturum Çerezlerini Topla (2FA)", self._run_cookie_collector, icon='🔐'
        )
        self._btn_collect_sessions.pack(side=tk.LEFT, padx=(10, 0))

        # ── Ortak Şifre ───────────────────────────────────────────────
        pwd_frame = ttk.Frame(tab)
        pwd_frame.pack(fill=tk.X, padx=14, pady=(2, 4))
        ttk.Label(pwd_frame, text="Ortak Şifre:").pack(side=tk.LEFT, padx=(0, 8))
        self._password_var = tk.StringVar()
        self._entry_password = ttk.Entry(
            pwd_frame, textvariable=self._password_var,
            show='●', width=28, font=('Segoe UI', 10)
        )
        self._entry_password.pack(side=tk.LEFT)
        self._password_var.trace_add('write', self._on_password_change)

        show_var = tk.BooleanVar()
        def toggle_show():
            self._entry_password.config(show='' if show_var.get() else '●')
        ttk.Checkbutton(pwd_frame, text="Göster", variable=show_var,
                        command=toggle_show).pack(side=tk.LEFT, padx=6)

        # ── TEK HESAP EKLEME FORMU ────────────────────────────────────
        add_frame = tk.LabelFrame(
            tab, text="  ➕  Hesap Ekle / Güncelle  ",
            bg=COLOR_PANEL, fg=COLOR_INFO,
            font=('Segoe UI', 9, 'bold'),
            bd=1, relief='groove'
        )
        add_frame.pack(fill=tk.X, padx=14, pady=(0, 6))

        # Satır 1: E-posta + Şifre
        row1 = ttk.Frame(add_frame)
        row1.pack(fill=tk.X, padx=10, pady=(8, 3))

        ttk.Label(row1, text="E-posta:").pack(side=tk.LEFT, padx=(0, 4))
        self._add_email_var = tk.StringVar()
        ttk.Entry(row1, textvariable=self._add_email_var, width=28,
                  font=('Segoe UI', 10)).pack(side=tk.LEFT, padx=(0, 14))

        ttk.Label(row1, text="Şifre:").pack(side=tk.LEFT, padx=(0, 4))
        self._add_pass_var = tk.StringVar()
        self._add_pass_entry = ttk.Entry(
            row1, textvariable=self._add_pass_var,
            show='●', width=20, font=('Segoe UI', 10)
        )
        self._add_pass_entry.pack(side=tk.LEFT, padx=(0, 6))

        add_show_var = tk.BooleanVar()
        def toggle_add_show():
            self._add_pass_entry.config(show='' if add_show_var.get() else '●')
        ttk.Checkbutton(row1, text="Göster", variable=add_show_var,
                        command=toggle_add_show).pack(side=tk.LEFT)

        # Satır 2: 2FA kodu + Ekle butonu
        row2 = ttk.Frame(add_frame)
        row2.pack(fill=tk.X, padx=10, pady=(3, 4))

        ttk.Label(
            row2, text="2FA Kodu / TOTP Secret:",
            foreground=COLOR_WARNING
        ).pack(side=tk.LEFT, padx=(0, 4))

        self._add_totp_var = tk.StringVar()
        ttk.Entry(
            row2, textvariable=self._add_totp_var,
            width=30, font=('Segoe UI', 10)
        ).pack(side=tk.LEFT, padx=(0, 6))

        self._make_btn(
            row2, "\u2705  Hesap Ekle", self._add_single_account
        ).pack(side=tk.LEFT, padx=(10, 0))

        # Lovoo 2FA bilgi notu
        row2b = ttk.Frame(add_frame)
        row2b.pack(fill=tk.X, padx=10, pady=(0, 8))
        ttk.Label(
            row2b,
            text=("\u2139\ufe0f  Lovoo e-posta do\u011frulama kullan\u0131r: Giri\u015f sonras\u0131 "
                  "gelen 6 haneli kodu buraya yaz\u0131n. "
                  "TOTP uygulan\u0131z varsa secret'\u0131 da girebilirsiniz."),
            foreground=COLOR_MUTED,
            font=('Segoe UI', 8, 'italic'),
            wraplength=640, justify='left'
        ).pack(side=tk.LEFT)

        # ── Hesap Listesi (Treeview) ──────────────────────────────────
        cols = ('email', 'durum', '2fa', 'not')
        self._accounts_tree = ttk.Treeview(
            tab, columns=cols, show='headings', height=13
        )
        self._accounts_tree.heading('email', text='E-posta')
        self._accounts_tree.heading('durum', text='Durum')
        self._accounts_tree.heading('2fa',   text='2FA')
        self._accounts_tree.heading('not',   text='Not')
        self._accounts_tree.column('email', width=300)
        self._accounts_tree.column('durum', width=100)
        self._accounts_tree.column('2fa',   width=60,  anchor='center')
        self._accounts_tree.column('not',   width=200)

        # Renk etiketleri
        self._accounts_tree.tag_configure('pending', foreground=COLOR_TEXT)
        self._accounts_tree.tag_configure('active',  foreground=COLOR_WARNING)
        self._accounts_tree.tag_configure('used',    foreground=COLOR_MUTED)
        self._accounts_tree.tag_configure('error',   foreground=COLOR_ERROR)

        sb = ttk.Scrollbar(tab, orient=tk.VERTICAL, command=self._accounts_tree.yview)
        self._accounts_tree.configure(yscrollcommand=sb.set)

        self._accounts_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(14, 0), pady=4)
        sb.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 14), pady=4)

    # ─────────────────────────────────────────────────────────────────
    # Proxy Sekmesi
    # ─────────────────────────────────────────────────────────────────

    def _build_proxy_tab(self):
        tab = self._tab_proxy
        tab.configure(style='TFrame')

        top = ttk.Frame(tab)
        top.pack(fill=tk.X, padx=14, pady=(14, 6))

        self._make_btn(top, "Proxy Listesini İçe Aktar",
                       self._import_proxies, icon='📂').pack(side=tk.LEFT, padx=(0, 10))
        self._make_btn(top, "Tümünü Test Et",
                       self._test_all_proxies).pack(side=tk.LEFT)

        # Aktif proxy göstergesi
        info_frame = ttk.Frame(tab)
        info_frame.pack(fill=tk.X, padx=14, pady=4)
        ttk.Label(info_frame, text="Aktif Proxy:").pack(side=tk.LEFT, padx=(0, 8))
        self._lbl_active_proxy = ttk.Label(info_frame, text="—", foreground=COLOR_MUTED)
        self._lbl_active_proxy.pack(side=tk.LEFT)

        cols = ('host', 'port', 'kullanici', 'durum')
        self._proxy_tree = ttk.Treeview(tab, columns=cols, show='headings', height=20)
        self._proxy_tree.heading('host', text='Host')
        self._proxy_tree.heading('port', text='Port')
        self._proxy_tree.heading('kullanici', text='Kullanıcı')
        self._proxy_tree.heading('durum', text='Durum')
        self._proxy_tree.column('host', width=260)
        self._proxy_tree.column('port', width=80)
        self._proxy_tree.column('kullanici', width=160)
        self._proxy_tree.column('durum', width=100)

        self._proxy_tree.tag_configure('ok', foreground=COLOR_SUCCESS)
        self._proxy_tree.tag_configure('fail', foreground=COLOR_ERROR)

        sb2 = ttk.Scrollbar(tab, orient=tk.VERTICAL, command=self._proxy_tree.yview)
        self._proxy_tree.configure(yscrollcommand=sb2.set)
        self._proxy_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(14, 0), pady=8)
        sb2.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 14), pady=8)

    # ─────────────────────────────────────────────────────────────────
    # Filtreler Sekmesi
    # ─────────────────────────────────────────────────────────────────

    def _build_filters_tab(self):
        tab = self._tab_filters
        tab.configure(style='TFrame')

        frame = ttk.Frame(tab)
        frame.pack(padx=30, pady=20, anchor='nw')

        def row(label, widget_fn, row_num):
            ttk.Label(frame, text=label).grid(row=row_num, column=0, sticky='w', pady=6, padx=(0, 20))
            widget_fn(frame, row_num)

        # Minimum yaş
        self._min_age = tk.IntVar(value=18)
        row("Minimum Yaş:", lambda f, r: ttk.Spinbox(
            f, from_=18, to=99, textvariable=self._min_age, width=8
        ).grid(row=r, column=1, sticky='w'), 0)

        # Maksimum yaş
        self._max_age = tk.IntVar(value=35)
        row("Maksimum Yaş:", lambda f, r: ttk.Spinbox(
            f, from_=18, to=99, textvariable=self._max_age, width=8
        ).grid(row=r, column=1, sticky='w'), 1)

        # Maksimum mesafe
        self._max_distance = tk.IntVar(value=50)
        row("Maksimum Mesafe (km):", lambda f, r: ttk.Spinbox(
            f, from_=1, to=500, textvariable=self._max_distance, width=8
        ).grid(row=r, column=1, sticky='w'), 2)

        # Son aktiflik
        self._last_active = tk.StringVar(value='hepsi')
        row("Son Aktiflik:", lambda f, r: ttk.Combobox(
            f, textvariable=self._last_active,
            values=['bugün', 'bu hafta', 'bu ay', 'hepsi'],
            state='readonly', width=14
        ).grid(row=r, column=1, sticky='w'), 3)

        # İlgi Duyulan Cinsiyet (Interested In) - Lovoo Birebir Filtreleme
        def build_gender_checkboxes(f, r):
            gender_frame = ttk.Frame(f)
            gender_frame.grid(row=r, column=1, sticky='w')
            ttk.Checkbutton(gender_frame, text="Erkekler (Men)", variable=self._interested_men).pack(side=tk.LEFT, padx=(0, 10))
            ttk.Checkbutton(gender_frame, text="Kadınlar (Women)", variable=self._interested_women).pack(side=tk.LEFT, padx=(0, 10))
            ttk.Checkbutton(gender_frame, text="Non-binary", variable=self._interested_nonbinary).pack(side=tk.LEFT)
        row("Aranan Cinsiyet:", build_gender_checkboxes, 4)

        # Profil fotoğrafı zorunlu
        self._require_photo = tk.BooleanVar(value=False)
        row("Profil Fotoğrafı Zorunlu:", lambda f, r: ttk.Checkbutton(
            f, variable=self._require_photo
        ).grid(row=r, column=1, sticky='w'), 5)

        # Maksimum ID sayısı
        self._max_ids = tk.IntVar(value=100)
        row("Çekilecek Maks. ID Sayısı:", lambda f, r: ttk.Spinbox(
            f, from_=10, to=10000, textvariable=self._max_ids,
            increment=10, width=8
        ).grid(row=r, column=1, sticky='w'), 6)

        # Görünmez tarayıcı (headless) seçeneği
        self._headless = tk.BooleanVar(value=True)
        row("Görünmez (Headless) Tarayıcı:", lambda f, r: ttk.Checkbutton(
            f, variable=self._headless
        ).grid(row=r, column=1, sticky='w'), 7)

        # Lokasyon / JSON anahtarı (user_ids.json için)
        self._location_var = tk.StringVar(value='Munich')
        row("Lokasyon (JSON anahtarı):", lambda f, r: ttk.Entry(
            f, textvariable=self._location_var, width=20
        ).grid(row=r, column=1, sticky='w'), 8)

        # Mevcut açık Chrome'a bağlan (CDP) seçeneği
        row("Açık Chrome'a Bağlan (CDP 9222):", lambda f, r: ttk.Checkbutton(
            f, variable=self._use_cdp
        ).grid(row=r, column=1, sticky='w'), 9)

        ttk.Separator(frame, orient='horizontal').grid(
            row=10, column=0, columnspan=2, sticky='ew', pady=12
        )

        self._make_btn(frame, "Filtreleri Kaydet", self._save_config).grid(
            row=11, column=0, columnspan=2, sticky='w'
        )

    # ─────────────────────────────────────────────────────────────────
    # Mesaj Sekmesi
    # ─────────────────────────────────────────────────────────────────

    def _build_message_tab(self):
        tab = self._tab_message
        tab.configure(style='TFrame')

        # Şablon içe aktarma satırı
        import_row = ttk.Frame(tab)
        import_row.pack(fill=tk.X, padx=14, pady=(14, 4))
        self._make_btn(
            import_row, "📂  Şablonları İçe Aktar", self._import_message_templates
        ).pack(side=tk.LEFT, padx=(0, 12))
        
        self._lbl_tmpl_count = ttk.Label(
            import_row,
            text=f"Şablon: {self.data_mgr.message_count()} adet",
            foreground=COLOR_INFO, font=('Segoe UI', 9, 'underline'),
            cursor='hand2'
        )
        self._lbl_tmpl_count.pack(side=tk.LEFT)
        self._lbl_tmpl_count.bind("<Button-1>", lambda e: self._show_templates_popup())

        ttk.Label(
            tab,
            text="Sabit Şablon (boş bırakırsan rastgele seçilir):",
            font=('Segoe UI', 10, 'bold')
        ).pack(anchor='w', padx=14, pady=(6, 4))

        # Şablon metin alanı
        self._msg_text = tk.Text(
            tab, height=7, width=70,
            bg=COLOR_ENTRY, fg=COLOR_TEXT,
            insertbackground=COLOR_TEXT,
            font=('Segoe UI', 11),
            wrap=tk.WORD, relief='flat', bd=2
        )
        self._msg_text.pack(fill=tk.BOTH, padx=14, pady=4)

        # Değişken ipucu etiketi
        ttk.Label(
            tab,
            text="Değişkenler: {isim} → profil adı  |  Boş bırak: rastgele şablon seç",
            foreground=COLOR_MUTED, font=('Segoe UI', 9)
        ).pack(anchor='w', padx=14)

        # Bekleme süresi
        wait_frame = ttk.Frame(tab)
        wait_frame.pack(fill=tk.X, padx=14, pady=10)

        ttk.Label(wait_frame, text="Mesajlar arası bekleme (sn):").pack(side=tk.LEFT, padx=(0, 8))
        self._wait_min = tk.IntVar(value=5)
        self._wait_max = tk.IntVar(value=15)
        ttk.Label(wait_frame, text="Min:").pack(side=tk.LEFT, padx=(0, 4))
        ttk.Spinbox(wait_frame, from_=1, to=300, textvariable=self._wait_min, width=6).pack(side=tk.LEFT)
        ttk.Label(wait_frame, text="Maks:").pack(side=tk.LEFT, padx=(8, 4))
        ttk.Spinbox(wait_frame, from_=1, to=300, textvariable=self._wait_max, width=6).pack(side=tk.LEFT)

        # Gönderim limiti
        limit_frame = ttk.Frame(tab)
        limit_frame.pack(fill=tk.X, padx=14, pady=(0, 10))

        ttk.Label(limit_frame, text="Gönderilecek Kişi Sayısı Limit:").pack(side=tk.LEFT, padx=(0, 8))
        self._msg_limit = tk.IntVar(value=0)
        ttk.Spinbox(limit_frame, from_=0, to=10000, textvariable=self._msg_limit, width=8).pack(side=tk.LEFT)
        ttk.Label(limit_frame, text="(0 = Limitsiz)", foreground=COLOR_MUTED, font=('Segoe UI', 9)).pack(side=tk.LEFT, padx=(6, 0))

        self._make_btn(tab, "Mesaj Ayarlarını Kaydet", self._save_config).pack(
            anchor='w', padx=14, pady=6
        )

    # ─────────────────────────────────────────────────────────────────
    # Kontrol Sekmesi
    # ─────────────────────────────────────────────────────────────────

    def _build_control_tab(self):
        tab = self._tab_control
        tab.configure(style='TFrame')

        # Buton satırı
        btn_row = ttk.Frame(tab)
        btn_row.pack(fill=tk.X, padx=14, pady=(14, 8))

        self._btn_scrape = self._make_btn(btn_row, "▶  ID Topla", self._start_scraper, icon='')
        self._btn_scrape.pack(side=tk.LEFT, padx=(0, 10))

        self._btn_message = self._make_btn(btn_row, "✉  Mesaj Gönder", self._start_messenger, icon='')
        self._btn_message.pack(side=tk.LEFT, padx=(0, 10))

        self._btn_stop = self._make_btn(btn_row, "■  Durdur", self._stop_action, style='danger')
        self._btn_stop.pack(side=tk.LEFT)
        self._btn_stop.config(state=tk.DISABLED)

        # Progress bar
        self._progress = ttk.Progressbar(
            tab, orient=tk.HORIZONTAL, mode='determinate',
            style='Horizontal.TProgressbar'
        )
        self._progress.pack(fill=tk.X, padx=14, pady=(0, 6))

        # İstatistik paneli
        stat_frame = ttk.Frame(tab)
        stat_frame.pack(fill=tk.X, padx=14, pady=(0, 6))
        for col, (key, label, var) in enumerate([
            ("total", "Toplam ID", self._stat_total),
            ("sent", "Gönderilen", self._stat_sent),
            ("remaining", "Kalan", self._stat_remaining),
            ("error", "Hata", self._stat_error),
        ]):
            cell = ttk.Frame(stat_frame, relief='ridge', cursor='hand2')
            cell.grid(row=0, column=col, padx=6, ipadx=14, ipady=6, sticky='ew')
            stat_frame.columnconfigure(col, weight=1)
            
            lbl_title = ttk.Label(cell, text=label, font=('Segoe UI', 9, 'underline'),
                                  foreground=COLOR_MUTED, cursor='hand2')
            lbl_title.pack()
            
            lbl_val = ttk.Label(cell, textvariable=var,
                                font=('Segoe UI', 18, 'bold'),
                                foreground=COLOR_ACCENT, cursor='hand2')
            lbl_val.pack()

            # Click events
            handler = lambda e, k=key: self._show_ids_popup(k)
            cell.bind("<Button-1>", handler)
            lbl_title.bind("<Button-1>", handler)
            lbl_val.bind("<Button-1>", handler)

        # Log alanı
        log_header = ttk.Frame(tab)
        log_header.pack(fill=tk.X, padx=14)
        ttk.Label(log_header, text="Canlı Log", font=('Segoe UI', 10, 'bold')).pack(side=tk.LEFT)
        self._make_btn(log_header, "Temizle", self._clear_log, style='small').pack(side=tk.RIGHT)

        self._log_area = tk.Text(
            tab,
            bg='#0d0d1a', fg=COLOR_TEXT,
            font=('Consolas', 9),
            state=tk.DISABLED,
            wrap=tk.WORD,
            relief='flat'
        )
        self._log_area.tag_config('success', foreground=COLOR_SUCCESS)
        self._log_area.tag_config('error', foreground=COLOR_ERROR)
        self._log_area.tag_config('warning', foreground=COLOR_WARNING)
        self._log_area.tag_config('info', foreground=COLOR_INFO)

        log_sb = ttk.Scrollbar(tab, orient=tk.VERTICAL, command=self._log_area.yview)
        self._log_area.configure(yscrollcommand=log_sb.set)
        self._log_area.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(14, 0), pady=(4, 14))
        log_sb.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 14), pady=(4, 14))

    # ─────────────────────────────────────────────────────────────────
    # Eylemler
    # ─────────────────────────────────────────────────────────────────

    # ── Scraper Hesabı Aksiyonları ────────────────────────────────────

    def _connect_scraper_account(self):
        """ID toplama hesabını bağla ve 2FA doğrulaması yap."""
        email = self._sc_email_var.get().strip()
        pwd   = self._sc_pass_var.get().strip()

        if not email:
            messagebox.showwarning("Eksik", "ID toplama hesabının e-posta adresini girin!")
            return
        if '@' not in email:
            messagebox.showwarning("Geçersiz", "Geçerli bir e-posta adresi girin.")
            return
        if not pwd:
            messagebox.showwarning("Eksik", "Şifre alanı boş!")
            return

        self.session_mgr.set_credentials(email, pwd)

        # Buton devre dışı, durum güncelle
        self._btn_sc_connect.config(state=tk.DISABLED, text="🔄  Bağlanıyor...")
        self._lbl_sc_status.config(
            text="│  Durum: ⏳ Tarayıcı açılıyor...", fg=COLOR_WARNING
        )

        def on_success():
            self.after(0, lambda: self._btn_sc_connect.config(
                state=tk.NORMAL, text="🔗  Bağlan & E-posta Doğrula"
            ))
            self.after(0, self._refresh_scraper_status)
            self.after(0, lambda: messagebox.showinfo(
                "Bağlantı Başarılı",
                f"✅ {email} hesabı başarıyla bağlandı!\n"
                "Oturum kaydedildi. Artık ID toplama başlatabilirsiniz."
            ))

        def on_failure(msg: str):
            self.after(0, lambda: self._btn_sc_connect.config(
                state=tk.NORMAL, text="🔗  Bağlan & E-posta Doğrula"
            ))
            self.after(0, lambda: self._lbl_sc_status.config(
                text="│  Durum: ❌ Bağlantı başarısız", fg=COLOR_ERROR
            ))
            self.after(0, lambda: messagebox.showerror(
                "Bağlantı Hatası", f"Giriş yapılamadı:\n{msg}"
            ))

        self.session_mgr.connect_interactive(
            twofa_code_callback=self._ask_twofa_code,
            on_success=on_success,
            on_failure=on_failure,
        )

    def _ask_twofa_code(self) -> str:
        """
        Arka plan thread'inden çağrılır.
        Ana thread'de bir dialog açar, kullanıcıdan 2FA kodunu alır.
        threading.Event ile senkronize edilir.
        """
        self._twofa_event.clear()
        self._twofa_code = ''

        def show_dialog():
            # Güzel bir toplevel dialog oluştur
            dlg = tk.Toplevel(self)
            dlg.title("✉ 2FA — E-posta Doğrulama Kodu")
            dlg.geometry("440x220")
            dlg.configure(bg=COLOR_BG)
            dlg.resizable(False, False)
            dlg.grab_set()
            dlg.lift()
            dlg.focus_force()

            # Başlık
            tk.Label(
                dlg, text="📧  E-posta Doğrulama Kodu",
                bg=COLOR_BG, fg=COLOR_ACCENT,
                font=('Segoe UI', 13, 'bold')
            ).pack(pady=(20, 4))

            email_lbl = self._sc_email_var.get().strip()
            tk.Label(
                dlg,
                text=f"Lovoo, {email_lbl} adresine\n6 haneli bir kod gönderdi.",
                bg=COLOR_BG, fg=COLOR_TEXT,
                font=('Segoe UI', 10), justify='center'
            ).pack(pady=(0, 12))

            # Kod giriş alanı
            code_var = tk.StringVar()
            code_entry = tk.Entry(
                dlg, textvariable=code_var,
                font=('Segoe UI', 20, 'bold'),
                width=8, justify='center',
                bg=COLOR_ENTRY, fg=COLOR_WARNING,
                insertbackground=COLOR_TEXT,
                relief='flat', bd=4
            )
            code_entry.pack(pady=(0, 12))
            code_entry.focus_set()

            def on_confirm(event=None):
                code = code_var.get().strip()
                if not code:
                    code_entry.config(bg='#4a1a1a')
                    return
                self._twofa_code = code
                dlg.destroy()
                self._twofa_event.set()

            def on_cancel():
                self._twofa_code = ''
                dlg.destroy()
                self._twofa_event.set()

            code_entry.bind('<Return>', on_confirm)

            btn_row = ttk.Frame(dlg)
            btn_row.pack()
            self._make_btn(btn_row, "✅  Onayla", on_confirm).pack(side=tk.LEFT, padx=8)
            self._make_btn(btn_row, "İptal", on_cancel, style='danger').pack(side=tk.LEFT, padx=8)

            dlg.protocol("WM_DELETE_WINDOW", on_cancel)

        # Ana thread'de dialog'u aç
        self.after(0, show_dialog)

        # Arka plan thread'i dialog kapanana kadar bekle
        self._twofa_event.wait(timeout=120)  # 2 dakika zaman aşımı
        return self._twofa_code

    def _clear_scraper_session(self):
        """Kaydedilmiş oturumu sil."""
        if messagebox.askyesno("Onay", "Scraper oturumu silinsin mi?\nBir sonraki bağlantıda tekrar 2FA gerekecek."):
            self.session_mgr.clear_session()
            self._refresh_scraper_status()

    def _refresh_scraper_status(self):
        """Scraper hesabı durum etiketini güncelle."""
        email = self._sc_email_var.get().strip()
        if self.session_mgr.is_ready():
            saved_email = self.session_mgr.get_email() or email
            self._lbl_sc_status.config(
                text=f"│  Durum: ✅ Bağlı  ({saved_email})",
                fg=COLOR_SUCCESS
            )
        else:
            self._lbl_sc_status.config(
                text="│  Durum: ⚠ Bağlı değil — Bağlan butonuna basın",
                fg=COLOR_MUTED
            )

    def _import_accounts(self):
        path = filedialog.askopenfilename(
            title="Hesap Dosyasını Seç",
            filetypes=[("Metin Dosyası", "*.txt"), ("Tüm Dosyalar", "*.*")]
        )
        if not path:
            return
        count = self.account_mgr.load_accounts(path)
        self._refresh_accounts_tree()
        if count > 0:
            messagebox.showinfo("Başarılı", f"{count} hesap yüklendi.")
        else:
            messagebox.showwarning("Uyarı", "Hiç hesap yüklenemedi.")

    def _reset_accounts(self):
        if messagebox.askyesno("Onay", "Tüm hesap durumları sıfırlansın mı?"):
            self.account_mgr.reset_all()
            self._refresh_accounts_tree()

    def _on_password_change(self, *_):
        self.account_mgr.set_password(self._password_var.get())

    def _add_single_account(self):
        """Formdan tek hesap ekle."""
        email  = self._add_email_var.get().strip()
        pwd    = self._add_pass_var.get().strip()
        totp   = self._add_totp_var.get().strip()

        if not email:
            messagebox.showwarning("Eksik", "E-posta alanı boş!")
            return
        if '@' not in email:
            messagebox.showwarning("Geçersiz", "Geçerli bir e-posta adresi girin.")
            return

        ok = self.account_mgr.add_account(email, pwd, totp)
        if ok:
            self._refresh_accounts_tree()
            # Formu temizle
            self._add_email_var.set('')
            self._add_pass_var.set('')
            self._add_totp_var.set('')
            totp_info = " (2FA ✓)" if totp else ""
            messagebox.showinfo("Başarılı", f"Hesap eklendi{totp_info}: {email}")
        else:
            messagebox.showerror("Hata", f"Hesap eklenemedi: {email}")

    def _delete_selected_account(self):
        """Seçili hesabı listeden sil."""
        selected = self._accounts_tree.selection()
        if not selected:
            messagebox.showwarning("Seçim Yok", "Silmek için önce bir hesap seçin.")
            return
        item = self._accounts_tree.item(selected[0])
        email = item['values'][0]
        if messagebox.askyesno("Onay", f"{email} silinsin mi?"):
            self.account_mgr.remove_account(email)
            self._refresh_accounts_tree()

    def _run_cookie_collector(self):
        try:
            import subprocess
            script_path = os.path.join(ROOT, 'collect_sessions.py')
            cmd = f'start cmd /k "python \"{script_path}\""'
            subprocess.Popen(cmd, shell=True)
            self._enqueue_log("Çerez toplayıcı yeni konsol penceresinde başlatıldı.", 'success')
        except Exception as e:
            self._enqueue_log(f"Çerez toplayıcı başlatılamadı: {e}", 'error')

    def _refresh_accounts_tree(self):
        self._accounts_tree.delete(*self._accounts_tree.get_children())
        for acc in self.account_mgr.get_all_accounts():
            tag = {
                'bekliyor':   'pending',
                'aktif':      'active',
                'kullanıldı': 'used',
                'hata':       'error',
            }.get(acc['status'], 'pending')
            has_2fa = '🔐' if acc.get('totp_secret', '').strip() else '—'
            self._accounts_tree.insert(
                '', tk.END,
                values=(acc['email'], acc['status'], has_2fa, acc.get('error', '')),
                tags=(tag,)
            )

    def _import_proxies(self):
        path = filedialog.askopenfilename(
            title="Proxy Dosyasını Seç",
            filetypes=[("Metin Dosyası", "*.txt"), ("Tüm Dosyalar", "*.*")]
        )
        if not path:
            return
        count = self.proxy_mgr.load_proxies(path)
        self._refresh_proxy_tree()
        if count > 0:
            messagebox.showinfo("Başarılı", f"{count} proxy yüklendi.")
        else:
            messagebox.showwarning("Uyarı", "Hiç proxy yüklenemedi.")

    def _refresh_proxy_tree(self):
        self._proxy_tree.delete(*self._proxy_tree.get_children())
        for proxy in self.proxy_mgr.get_all_proxies():
            tag   = 'ok' if proxy['ok'] else 'fail'
            durum = '✓ Çalışıyor' if proxy['ok'] else '✗ Başarısız'
            self._proxy_tree.insert(
                '', tk.END,
                values=(proxy['host'], proxy['port'], proxy.get('user', ''), durum),
                tags=(tag,)
            )

    def _test_all_proxies(self):
        if not self.proxy_mgr.get_all_proxies():
            messagebox.showwarning("Uyarı", "Önce proxy listesini içe aktarın.")
            return

        def status_cb(index, ok):
            self.after(0, self._refresh_proxy_tree)
            active = f"{self.proxy_mgr.working_count()} / {len(self.proxy_mgr.get_all_proxies())} çalışıyor"
            self.after(0, lambda: self._lbl_active_proxy.config(text=active))

        threading.Thread(
            target=self.proxy_mgr.test_all_proxies,
            args=(status_cb,),
            daemon=True
        ).start()
        messagebox.showinfo("Bilgi", "Proxy testi arka planda başlatıldı.")

    def _start_scraper(self):
        if not self._validate_before_start(need_ids=False):
            return

        self._notebook.select(self._tab_control)
        self._set_buttons_running(True)
        self._stop_event.clear()

        filters = {
            'max_ids':       self._max_ids.get(),
            'min_age':       self._min_age.get(),
            'max_age':       self._max_age.get(),
            'max_distance':  self._max_distance.get(),
            'last_active':   self._last_active.get(),
            'require_photo': self._require_photo.get(),
            'headless':      self._headless.get(),
            'location':      self._location_var.get().strip() or 'Genel',
            'interested_men': self._interested_men.get(),
            'interested_women': self._interested_women.get(),
            'interested_nonbinary': self._interested_nonbinary.get(),
            'use_cdp':       self._use_cdp.get(),
        }

        scraper = Scraper(
            self.account_mgr,
            self.proxy_mgr,
            data_manager=self.data_mgr,
            log_callback=self._enqueue_log,
            progress_callback=self._update_progress,
            session_manager=self.session_mgr,   # ← 2FA'lı scraper oturumu
        )
        scraper.set_filters(filters)
        self._current_scraper = scraper

        def run():
            count = scraper.run()
            stats = self.data_mgr.get_stats()
            self._enqueue_log(
                f"ID toplama bitti. Yeni: {count} | Toplam: {stats['total']} | Bekleyen: {stats['pending']}",
                'success'
            )
            self.after(0, lambda: self._set_buttons_running(False))
            self.after(0, lambda: self._stat_total.set(str(stats['total'])))
            self.after(0, lambda: self._stat_remaining.set(str(stats['pending'])))

        self._running_thread = threading.Thread(target=run, daemon=True)
        self._running_thread.start()

    def _start_messenger(self):
        if not self._validate_before_start(need_ids=True):
            return

        # İstatistikleri DataManager'dan güncelle
        stats = self.data_mgr.get_stats()
        self._stat_total.set(str(stats['total']))
        self._stat_sent.set(str(stats['sent']))
        self._stat_remaining.set(str(stats['pending']))

        self._notebook.select(self._tab_control)
        self._set_buttons_running(True)
        self._stop_event.clear()

        messenger = Messenger(
            self.account_mgr,
            self.proxy_mgr,
            data_manager=self.data_mgr,
            cleaner_bridge=self.cleaner,
            log_callback=self._enqueue_log,
            progress_callback=self._update_progress,
            stats_callback=self._update_stats,
        )
        messenger.set_headless(self._headless.get())
        messenger.use_cdp = self._use_cdp.get()
        messenger.set_message_template(self._msg_text.get('1.0', tk.END).strip())
        messenger.set_wait_range(self._wait_min.get(), self._wait_max.get())
        messenger.set_limit(self._msg_limit.get())
        self._current_messenger = messenger

        def run():
            messenger.run()
            s = self.data_mgr.get_stats()
            self.after(0, lambda: self._set_buttons_running(False))
            self.after(0, lambda: self._stat_sent.set(str(s['sent'])))
            self.after(0, lambda: self._stat_remaining.set(str(s['pending'])))

        self._running_thread = threading.Thread(target=run, daemon=True)
        self._running_thread.start()

    def _stop_action(self):
        self._stop_event.set()
        if hasattr(self, '_current_scraper'):
            self._current_scraper.stop()
        if hasattr(self, '_current_messenger'):
            self._current_messenger.stop()
        self._enqueue_log("Durdurma isteği gönderildi...", 'warning')
        self._set_buttons_running(False)

    def _update_progress(self, current: int, total: int):
        if total > 0:
            pct = min(int(current / total * 100), 100)
            self.after(0, lambda: self._progress.config(value=pct))

    def _update_stats(self, sent: int, failed: int, remaining: int):
        self.after(0, lambda: (
            self._stat_sent.set(str(sent)),
            self._stat_error.set(str(failed)),
            self._stat_remaining.set(str(remaining)),
        ))

    # ─────────────────────────────────────────────────────────────────
    # Doğrulama
    # ─────────────────────────────────────────────────────────────────

    def _validate_before_start(self, need_ids: bool = False) -> bool:
        # CDP (Mevcut açık Chrome'a bağlanma) aktifse hesap listesi ve şifre zorunluluğunu tamamen kaldır
        if getattr(self, '_use_cdp', None) and self._use_cdp.get():
            pass
        else:
            is_scraper = not need_ids
            if is_scraper and self.session_mgr.is_ready():
                # Scraper session hazır, hesap listesi ve ortak şifre kontrollerini atla
                pass
            else:
                if not self.account_mgr.get_all_accounts():
                    messagebox.showwarning("Eksik", "Hesap listesi boş! Önce hesapları içe aktarın.")
                    return False
                if not self.account_mgr.password:
                    messagebox.showwarning("Eksik", "Ortak şifreyi girin.")
                    return False
        if not self.proxy_mgr.get_all_proxies():
            ans = messagebox.askyesno(
                "Proxy Yok",
                "Proxy listesi boş. Proxy olmadan devam etmek istiyor musunuz?"
            )
            if not ans:
                return False
        if need_ids:
            pending = self.data_mgr.get_pending_ids()
            if not pending:
                messagebox.showwarning(
                    "ID Yok",
                    "Gönderilecek ID bulunamadı!\n"
                    "Liderler: 1) Önce ID Topla, 2) Tüm ID'lere mesaj gönderilmiş olabilir."
                )
                return False
        return True

    # ─────────────────────────────────────────────────────────────────
    # Log sistemi
    # ─────────────────────────────────────────────────────────────────

    def _enqueue_log(self, message: str, level: str = 'info'):
        """Thread-safe log ekleme."""
        self._log_queue.put((message, level))
        self._write_log_file(message, level)

    def _poll_log_queue(self):
        """Ana thread'de log kuyruğunu işle."""
        try:
            while True:
                msg, level = self._log_queue.get_nowait()
                self._append_log(msg, level)
        except queue.Empty:
            pass
        self.after(100, self._poll_log_queue)

    def _append_log(self, message: str, level: str = 'info'):
        self._log_area.config(state=tk.NORMAL)
        prefix = {'success': '[✓]', 'error': '[✗]', 'warning': '[!]', 'info': '[i]'}.get(level, '[i]')
        self._log_area.insert(tk.END, f"{prefix} {message}\n", level)
        self._log_area.see(tk.END)
        self._log_area.config(state=tk.DISABLED)

    def _clear_log(self):
        self._log_area.config(state=tk.NORMAL)
        self._log_area.delete('1.0', tk.END)
        self._log_area.config(state=tk.DISABLED)

    def _write_log_file(self, message: str, level: str):
        try:
            os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
            ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            with open(LOG_FILE, 'a', encoding='utf-8') as f:
                f.write(f"[{ts}] [{level.upper()}] {message}\n")
        except Exception:
            pass

    # ─────────────────────────────────────────────────────────────────
    # Config yönetimi
    # ─────────────────────────────────────────────────────────────────

    def _import_message_templates(self):
        """Metin dosyasından mesaj şablonlarını içe aktar."""
        filepath = filedialog.askopenfilename(
            title="Mesaj şablonu dosyası seç",
            filetypes=[
                ("Metin dosyaları", "*.txt"),
                ("Tüm dosyalar", "*.*")
            ],
            initialdir=os.path.join(ROOT, 'data')
        )
        if not filepath:
            return
        count = self.data_mgr.import_messages_from_file(filepath)
        if count > 0:
            self._lbl_tmpl_count.config(text=f"Şablon: {count} adet")
            messagebox.showinfo(
                "İçe Aktarma Tamamlandı",
                f"{count} mesaj şablonu yüklendi.\n"
                "Bot şimdi mesaj gönderirken bunlar arasından rastgele seçecek."
            )

    def _save_config(self):
        config = {
            'filters': {
                'min_age':      self._min_age.get(),
                'max_age':      self._max_age.get(),
                'max_distance': self._max_distance.get(),
                'last_active':  self._last_active.get(),
                'require_photo': self._require_photo.get(),
                'max_ids':      self._max_ids.get(),
                'headless':     self._headless.get(),
                'location':     self._location_var.get().strip() or 'Genel',
                'interested_men': self._interested_men.get(),
                'interested_women': self._interested_women.get(),
                'interested_nonbinary': self._interested_nonbinary.get(),
                'use_cdp':      self._use_cdp.get(),
            },
            'message': {
                'template': self._msg_text.get('1.0', tk.END).strip(),
                'wait_min': self._wait_min.get(),
                'wait_max': self._wait_max.get(),
                'limit':    self._msg_limit.get(),
            },
        }
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            self._enqueue_log("Ayarlar kaydedildi.", 'success')
        except Exception as e:
            self._enqueue_log(f"Ayarlar kaydedilemedi: {e}", 'error')

    def _load_config(self):
        if not os.path.exists(CONFIG_FILE):
            return
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config = json.load(f)

            filters = config.get('filters', {})
            self._min_age.set(filters.get('min_age', 18))
            self._max_age.set(filters.get('max_age', 35))
            self._max_distance.set(filters.get('max_distance', 50))
            self._last_active.set(filters.get('last_active', 'hepsi'))
            self._require_photo.set(filters.get('require_photo', False))
            self._max_ids.set(filters.get('max_ids', 100))
            self._headless.set(filters.get('headless', True))
            self._location_var.set(filters.get('location', 'Munich'))
            self._interested_men.set(filters.get('interested_men', False))
            self._interested_women.set(filters.get('interested_women', True))
            self._interested_nonbinary.set(filters.get('interested_nonbinary', False))
            self._use_cdp.set(filters.get('use_cdp', False))

            message = config.get('message', {})
            tmpl = message.get('template', '')
            if tmpl:
                self._msg_text.delete('1.0', tk.END)
                self._msg_text.insert('1.0', tmpl)
            self._wait_min.set(message.get('wait_min', 5))
            self._wait_max.set(message.get('wait_max', 15))
            self._msg_limit.set(message.get('limit', 0))

            # Şablon sayısını güncelle
            try:
                self._lbl_tmpl_count.config(text=f"Şablon: {self.data_mgr.message_count()} adet")
            except Exception:
                pass

            self._enqueue_log("Ayarlar yüklendi.", 'info')
        except Exception as e:
            self._enqueue_log(f"Ayar yükleme hatası: {e}", 'error')

    def _show_ids_popup(self, key):
        """Toplanan ID'leri popup pencerede gösterir."""
        title_map = {
            "total": "Tüm Toplanan Kullanıcı ID'leri",
            "sent": "Gönderilen Kullanıcı ID'leri",
            "remaining": "Kalan (Gönderilmemiş) Kullanıcı ID'leri",
            "error": "İletişim Hataları"
        }
        title = title_map.get(key, "Kullanıcı ID'leri")
        
        # Pencere oluştur
        pop = tk.Toplevel(self)
        pop.title(title)
        pop.geometry("620x520")
        pop.configure(bg=COLOR_BG)
        pop.transient(self)
        pop.grab_set()

        # Premium Stil başlık
        lbl_head = tk.Label(
            pop, text=title, font=('Segoe UI', 12, 'bold'),
            bg=COLOR_BG, fg=COLOR_TEXT
        )
        lbl_head.pack(pady=10)

        # Veri çekme
        if key == "total":
            loc_data = self.data_mgr.load_all_user_ids()
            lines = []
            for loc, uids in loc_data.items():
                lines.append(f"📍 LOKASYON: {loc} ({len(uids)} adet)")
                for uid in uids:
                    lines.append(f"  • {uid}")
                lines.append("")
            text_content = "\n".join(lines)
        elif key == "sent":
            sent_data = self.data_mgr.load_sent_messages()
            lines = [f"✉ GÖNDERİLENLER ({len(sent_data)} adet):", ""]
            for uid, info in sent_data.items():
                lines.append(f"• {uid}  --> Hesap: {info.get('account')} | Tarih: {info.get('timestamp')}")
                lines.append(f"  Mesaj: {info.get('message')}")
                lines.append("")
            text_content = "\n".join(lines)
        elif key == "remaining":
            pending = self.data_mgr.get_pending_ids()
            text_content = f"⏳ GÖNDERİLMEYİ BEKLEYENLER ({len(pending)} adet):\n\n" + "\n".join(pending)
        else:
            text_content = "Hata kayıtları sistem log dosyasındadır."

        if not text_content.strip():
            text_content = "Gösterilebilecek veri bulunmamaktadır."

        # ScrolledText
        txt = scrolledtext.ScrolledText(
            pop, bg=COLOR_PANEL, fg=COLOR_TEXT, insertbackground=COLOR_TEXT,
            font=('Consolas', 10), wrap=tk.WORD, relief='flat', bd=0
        )
        txt.pack(fill=tk.BOTH, expand=True, padx=14, pady=10)
        txt.insert(tk.END, text_content)
        txt.config(state=tk.DISABLED)

        # Kopyalama butonu
        def copy_all():
            self.clipboard_clear()
            self.clipboard_append(text_content)
            messagebox.showinfo("Başarılı", "İçerik panoya kopyalandı!")

        btn_row = ttk.Frame(pop)
        btn_row.pack(fill=tk.X, padx=14, pady=10)
        
        self._make_btn(btn_row, "📋 Tümünü Kopyala", copy_all).pack(side=tk.LEFT, padx=5)
        self._make_btn(btn_row, "Kapat", pop.destroy, style='danger').pack(side=tk.RIGHT, padx=5)

    def _show_templates_popup(self):
        """İçe aktarılan mesaj şablonlarını gösterir ve düzenleme imkanı sağlar."""
        pop = tk.Toplevel(self)
        pop.title("Mesaj Şablonları")
        pop.geometry("720x570")
        pop.configure(bg=COLOR_BG)
        pop.transient(self)
        pop.grab_set()

        lbl_head = tk.Label(
            pop, text=f"Kayıtlı Mesaj Şablonları ({self.data_mgr.message_count()} adet)",
            font=('Segoe UI', 12, 'bold'), bg=COLOR_BG, fg=COLOR_TEXT
        )
        lbl_head.pack(pady=10)

        lbl_tip = tk.Label(
            pop, text="Mesajlar arasında bir boş satır (Enter) bırakarak doğrudan düzenleyebilirsiniz.",
            font=('Segoe UI', 9, 'italic'), bg=COLOR_BG, fg=COLOR_MUTED
        )
        lbl_tip.pack()

        # Text alanı
        txt = scrolledtext.ScrolledText(
            pop, bg=COLOR_ENTRY, fg=COLOR_TEXT, insertbackground=COLOR_TEXT,
            font=('Segoe UI', 11), wrap=tk.WORD, relief='flat', bd=2
        )
        txt.pack(fill=tk.BOTH, expand=True, padx=14, pady=10)
        
        # Double newline separator as requested: "mesajların arasında bir enter tuşu olacak"
        txt.insert(tk.END, self.data_mgr.messages_as_text())

        def save_changes():
            content = txt.get('1.0', tk.END).strip()
            paragraphs = [p.strip() for p in content.split('\n\n') if p.strip()]
            count = self.data_mgr.save_messages(paragraphs)
            self._lbl_tmpl_count.config(text=f"Şablon: {count} adet")
            self._enqueue_log(f"Mesaj şablonları güncellendi: {count} adet", 'success')
            messagebox.showinfo("Başarılı", "Mesaj şablonları kaydedildi!")
            pop.destroy()

        btn_row = ttk.Frame(pop)
        btn_row.pack(fill=tk.X, padx=14, pady=10)
        
        self._make_btn(btn_row, "💾 Değişiklikleri Kaydet", save_changes).pack(side=tk.LEFT, padx=5)
        self._make_btn(btn_row, "İptal", pop.destroy, style='danger').pack(side=tk.RIGHT, padx=5)

    # ─────────────────────────────────────────────────────────────────
    # Yardımcı
    # ─────────────────────────────────────────────────────────────────

    def _set_buttons_running(self, running: bool):
        state = tk.DISABLED if running else tk.NORMAL
        self._btn_scrape.config(state=state)
        self._btn_message.config(state=state)
        self._btn_stop.config(state=tk.NORMAL if running else tk.DISABLED)

    def _make_btn(self, parent, text: str, command, icon: str = '', style: str = 'normal'):
        colors = {
            'normal': (COLOR_BTN, 'white'),
            'danger': (COLOR_BTN_DANGER, '#fca5a5'),
            'small': (COLOR_PANEL, COLOR_MUTED),
        }
        bg, fg = colors.get(style, colors['normal'])
        btn = tk.Button(
            parent, text=f"{icon}{text}" if icon else text,
            command=command,
            bg=bg, fg=fg,
            activebackground=COLOR_BTN_HOVER, activeforeground='white',
            font=('Segoe UI', 10),
            relief='flat', bd=0,
            padx=14, pady=6,
            cursor='hand2'
        )
        return btn

    def _on_close(self):
        if self._running_thread and self._running_thread.is_alive():
            if not messagebox.askyesno("Çıkış", "Arka planda işlem var. Çıkmak istiyor musunuz?"):
                return
            self._stop_event.set()
        self._save_config()
        self.destroy()

    # ─────────────────────────────────────────────────────────────────
    # İstatistikler ve Görselleştirme (Analiz & Grafik)
    # ─────────────────────────────────────────────────────────────────

    def _build_stats_tab(self):
        tab = self._tab_stats
        tab.configure(style='TFrame')

        # İki kolonlu yerleşim (Sol: yorum ve filtreler, Sağ: grafikler)
        left_col = ttk.Frame(tab)
        left_col.pack(side=tk.LEFT, fill=tk.BOTH, expand=False, padx=10, pady=10)

        # Genişliği 360px olarak sabitleyelim
        left_col.pack_propagate(False)
        left_col.config(width=360)

        right_col = ttk.Frame(tab)
        right_col.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=10, pady=10)

        # ── Sol Kolon Bileşenleri ──────────────────────────────────────
        
        # Yenileme butonu
        btn_frame = ttk.Frame(left_col)
        btn_frame.pack(fill=tk.X, pady=(0, 8))
        self._btn_refresh_stats = self._make_btn(
            btn_frame, "🔄  Verileri Yenile",
            self._refresh_stats
        )
        self._btn_refresh_stats.pack(side=tk.LEFT)

        # İstatistiksel Yorum Kartı
        interp_frame = tk.LabelFrame(
            left_col, text=" 📊 İstatistiksel Yorumlama ",
            bg=COLOR_PANEL, fg=COLOR_ACCENT,
            font=('Segoe UI', 10, 'bold'),
            bd=2, relief='groove'
        )
        interp_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        self._stats_text = scrolledtext.ScrolledText(
            interp_frame, bg=COLOR_ENTRY, fg=COLOR_TEXT, insertbackground=COLOR_TEXT,
            font=('Segoe UI', 9), wrap=tk.WORD, relief='flat', bd=0
        )
        self._stats_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        self._stats_text.config(state=tk.DISABLED)

        # Aktif Filtre Bilgisi Kartı
        filters_frame = tk.LabelFrame(
            left_col, text=" 🔍 Uygulanan Filtreler ",
            bg=COLOR_PANEL, fg=COLOR_INFO,
            font=('Segoe UI', 10, 'bold'),
            bd=2, relief='groove'
        )
        filters_frame.pack(fill=tk.X, expand=False, pady=(0, 8))

        self._lbl_filters_info = ttk.Label(
            filters_frame, text="",
            font=('Segoe UI', 9), justify=tk.LEFT, anchor='nw',
            wraplength=340
        )
        self._lbl_filters_info.pack(fill=tk.X, padx=10, pady=8)

        # Hata Türü ve Dağılımı Kartı
        err_frame = tk.LabelFrame(
            left_col, text=" ⚠️ Hata Türü ve Dağılımı ",
            bg=COLOR_PANEL, fg=COLOR_ERROR,
            font=('Segoe UI', 10, 'bold'),
            bd=2, relief='groove'
        )
        err_frame.pack(fill=tk.X, expand=False)

        cols = ('hata_tipi', 'sayi')
        self._error_stats_tree = ttk.Treeview(
            err_frame, columns=cols, show='headings', height=4
        )
        self._error_stats_tree.heading('hata_tipi', text='Hata Açıklaması')
        self._error_stats_tree.heading('sayi', text='Hesap')
        self._error_stats_tree.column('hata_tipi', width=260)
        self._error_stats_tree.column('sayi', width=60, anchor='center')
        self._error_stats_tree.pack(fill=tk.X, padx=10, pady=8)

        # ── Sağ Kolon Bileşenleri ─────────────────────────────────────
        
        # Grafiklerin çizileceği çerçeve
        self._charts_frame = ttk.Frame(right_col)
        self._charts_frame.pack(fill=tk.BOTH, expand=True)

        self._stats_canvas = None

    def _on_tab_changed(self, event):
        try:
            selected_tab = self._notebook.index(self._notebook.select())
            # 5. sekme bizim istatistik tabımız
            if selected_tab == 5:
                self._refresh_stats()
        except Exception as e:
            pass

    def _refresh_stats(self):
        try:
            import matplotlib
            matplotlib.use("TkAgg")
            import matplotlib.pyplot as plt
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        except Exception as e:
            self._enqueue_log(f"Matplotlib yüklenemedi: {e}", 'error')
            return

        # 1. Verileri topla
        stats = self.data_mgr.get_stats()
        total_scraped = stats.get('total', 0)
        total_sent = stats.get('sent', 0)
        total_pending = stats.get('pending', 0)

        loc_stats = self.data_mgr.get_location_stats()
        accounts = self.account_mgr.get_all_accounts()
        total_accounts = len(accounts)

        # Hesap durumu sayımları
        acc_status_counts = {'bekliyor': 0, 'aktif': 0, 'kullanıldı': 0, 'hata': 0}
        error_details = {}
        for a in accounts:
            status = a.get('status', 'bekliyor')
            if status in acc_status_counts:
                acc_status_counts[status] += 1
            else:
                acc_status_counts['bekliyor'] += 1
            
            if status == 'hata':
                err_msg = a.get('error', '').strip() or 'Bilinmeyen Hata'
                if '2FA' in err_msg:
                    err_cat = '2FA Doğrulama Gerekli'
                elif 'Giris' in err_msg or 'Giriş' in err_msg:
                    err_cat = 'Giriş Hatası (Şifre vb.)'
                elif 'Timeout' in err_msg:
                    err_cat = 'Zaman Aşımı (Timeout)'
                else:
                    err_cat = err_msg[:30]
                error_details[err_cat] = error_details.get(err_cat, 0) + 1

        active_count = acc_status_counts['aktif']
        used_count = acc_status_counts['kullanıldı']
        error_count = acc_status_counts['hata']
        pending_count = acc_status_counts['bekliyor']

        error_rate = (error_count / total_accounts * 100) if total_accounts > 0 else 0.0

        # Hata tablosunu güncelle
        self._error_stats_tree.delete(*self._error_stats_tree.get_children())
        if error_details:
            for err_msg, count in sorted(error_details.items(), key=lambda x: x[1], reverse=True):
                self._error_stats_tree.insert('', tk.END, values=(err_msg, count))
        else:
            self._error_stats_tree.insert('', tk.END, values=('Hata Kaydı Bulunmuyor', 0))

        # 2. İstatistiksel yorum metnini hazırla
        interp = []
        interp.append("🤖 LOVOO BOT DURUM DEĞERLENDİRMESİ\n")
        interp.append(f"• Toplam Toplanan Profil (ID) Sayısı: {total_scraped}")
        interp.append(f"• Başarıyla Gönderilen Mesaj: {total_sent}")
        interp.append(f"• Mesaj Gönderilmeyi Bekleyen: {total_pending}\n")

        interp.append("📈 ID TOPLAMA VE MESAJ ANALİZİ:")
        if total_scraped > 0:
            pct_sent = (total_sent / total_scraped) * 100
            interp.append(f"- Toplanan ID'lerin %{pct_sent:.1f}'ine mesaj gönderimi yapıldı.")
            if pct_sent < 30:
                interp.append("- Yorum: ID havuzu yeterince büyük, mesaj gönderimi yapılabilir.")
            elif pct_sent > 85:
                interp.append("- Yorum: ID havuzu tükenmek üzere! Yeni ID'ler toplamak için ID Toplayıcıyı çalıştırmanız önerilir.")
        else:
            interp.append("- Yorum: Henüz ID toplanmamış. Lütfen önce ID toplayarak sisteme veri çekin.")

        interp.append(f"\n👥 HESAP DURUMU VE HATA ANALİZİ (Toplam: {total_accounts}):")
        interp.append(f"- Sırasını Bekleyen (Hazır) Hesaplar: {pending_count}")
        interp.append(f"- Anlık Çalışan/Aktif Hesaplar: {active_count}")
        interp.append(f"- Kullanılmış Hesaplar: {used_count}")
        interp.append(f"- Hata Almış Hesaplar: {error_count}")

        if total_accounts > 0:
            interp.append(f"- Hesap Hata Oranı: %{error_rate:.1f}")
            if error_rate > 35:
                interp.append("⚠️ Uyarı: Hesapların %35'inden fazlası hata durumunda. Proxy engellerini veya hesap şifrelerini doğrulamak yararlı olabilir.")
            elif error_count > 0:
                interp.append("💡 Bilgi: Hata almış hesapları kontrol edip 'Tümünü Sıfırla' butonuyla tekrar hazır hale getirebilirsiniz.")
            else:
                interp.append("✅ Sorunsuz: Hesap durumları stabil, hiçbir hesap hata durumunda değil.")
        else:
            interp.append("- Sistemde kayıtlı Lovoo hesabı bulunamadı.")

        self._stats_text.config(state=tk.NORMAL)
        self._stats_text.delete('1.0', tk.END)
        self._stats_text.insert(tk.END, "\n".join(interp))
        self._stats_text.config(state=tk.DISABLED)

        # 3. Aktif filtre listesi
        filters = []
        loc = self._location_var.get().strip() or 'Munich'
        min_a = self._min_age.get()
        max_a = self._max_age.get()
        max_d = self._max_distance.get()
        require_ph = 'Evet (Fotoğraflı)' if self._require_photo.get() else 'Hayır (Herkes)'
        
        genders = []
        if self._interested_women.get(): genders.append("Kadın")
        if self._interested_men.get(): genders.append("Erkek")
        if self._interested_nonbinary.get(): genders.append("Non-binary")
        gender_str = ", ".join(genders) if genders else "Belirtilmemiş"

        filters.append(f"📍 Hedef Lokasyon: {loc}")
        filters.append(f"🎂 Yaş Aralığı: {min_a} - {max_a} yaş")
        filters.append(f"👥 Aranan Cinsiyetler: {gender_str}")
        filters.append(f"📏 Maksimum Uzaklık: {max_d} km")
        filters.append(f"📸 Fotoğraf Zorunluluğu: {require_ph}")
        filters.append(f"🌐 Tarayıcı Modu: {'Headless (Görünmez)' if self._headless.get() else 'Headful (Görünür)'}")
        filters.append(f"🔌 CDP (Açık Chrome): {'Aktif' if self._use_cdp.get() else 'Pasif'}")
        
        self._lbl_filters_info.config(text="\n".join(filters))

        # 4. Matplotlib grafikleri çizdir
        if hasattr(self, '_stats_canvas') and self._stats_canvas:
            try:
                self._stats_canvas.get_tk_widget().destroy()
            except Exception:
                pass
            self._stats_canvas = None

        plt.close('all')

        fig = Figure(figsize=(6, 4.5), dpi=100)
        fig.patch.set_facecolor('#2a2a3e') # COLOR_PANEL ile uyumlu arka plan

        # Subplot 1: Donut (Halka) Grafik - Hesap Durumu
        ax1 = fig.add_subplot(1, 2, 1)
        ax1.set_facecolor('#2a2a3e')
        
        labels = ['Bekliyor', 'Aktif', 'Kullanıldı', 'Hata']
        sizes = [pending_count, active_count, used_count, error_count]
        colors = ['#94a3b8', '#f59e0b', '#22c55e', '#ef4444']
        
        pie_data = [(l, s, c) for l, s, c in zip(labels, sizes, colors) if s > 0]
        if pie_data:
            p_labels = [x[0] for x in pie_data]
            p_sizes = [x[1] for x in pie_data]
            p_colors = [x[2] for x in pie_data]
            
            wedges, texts, autotexts = ax1.pie(
                p_sizes, labels=p_labels, colors=p_colors, autopct='%1.1f%%',
                startangle=90, textprops={'color': '#e2e8f0', 'fontsize': 8},
                wedgeprops=dict(width=0.4, edgecolor='#2a2a3e')
            )
            for at in autotexts:
                at.set_color('#1e1e2e')
                at.set_fontsize(8)
                at.set_weight('bold')
        else:
            ax1.pie([1], labels=['Veri Yok'], colors=['#475569'], wedgeprops=dict(width=0.4, edgecolor='#2a2a3e'))
            ax1.text(0, 0, 'Hesap\nBulunmuyor', ha='center', va='center', color='#94a3b8', fontsize=8, fontweight='bold')

        ax1.set_title("Hesap Durum Dağılımı", color='#e2e8f0', fontsize=10, fontweight='bold', pad=10)

        # Subplot 2: Sütun Grafik - Lokasyon Dağılımı
        ax2 = fig.add_subplot(1, 2, 2)
        ax2.set_facecolor('#2a2a3e')

        locations = list(loc_stats.keys())
        counts = list(loc_stats.values())
        
        if locations:
            sorted_locs = sorted(zip(locations, counts), key=lambda x: x[1], reverse=True)[:6]
            sorted_locations = [x[0][:15] + '..' if len(x[0]) > 15 else x[0] for x in sorted_locs]
            sorted_counts = [x[1] for x in sorted_locs]
            
            bars = ax2.bar(sorted_locations, sorted_counts, color='#7c3aed', edgecolor='#2a2a3e', width=0.5)
            
            for bar in bars:
                height = bar.get_height()
                ax2.annotate(f'{height}',
                            xy=(bar.get_x() + bar.get_width() / 2, height),
                            xytext=(0, 2),
                            textcoords="offset points",
                            ha='center', va='bottom', color='#e2e8f0', fontsize=8)
            
            ax2.set_title("Lokasyon Bazlı ID (Top 6)", color='#e2e8f0', fontsize=10, fontweight='bold', pad=10)
            ax2.tick_params(colors='#e2e8f0', labelsize=8)
            plt.setp(ax2.get_xticklabels(), rotation=15, ha='right')
        else:
            ax2.text(0.5, 0.5, 'Kayıtlı ID\nBulunmuyor', ha='center', va='center', color='#94a3b8', fontsize=10, fontweight='bold')
            ax2.set_title("Lokasyon Bazlı ID Dağılımı", color='#e2e8f0', fontsize=10, fontweight='bold', pad=10)
            ax2.get_xaxis().set_visible(False)
            ax2.get_yaxis().set_visible(False)

        # Kenarlıkları kaldır
        for ax in [ax1, ax2]:
            for spine in ax.spines.values():
                spine.set_visible(False)
            ax.grid(False)

        fig.tight_layout()

        self._stats_canvas = FigureCanvasTkAgg(fig, master=self._charts_frame)
        self._stats_canvas.draw()
        self._stats_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
