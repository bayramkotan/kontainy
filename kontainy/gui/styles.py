"""
kontainy — Qt stil sayfaları
=============================

VenvStudio'nun `src/gui/styles.py` modülünden PORT EDİLMİŞTİR. Palet
adları, ölçüler ve API birebir aynıdır; iki uygulamanın aynı ailede
görünmesi bunun üstüne kuruludur.

Temalar:
  dark             Catppuccin Mocha (varsayılan)
  dark-dracula · dark-tokyo-night · dark-one-dark · dark-gruvbox
  dark-solarized · dark-material · dark-rose-pine
  light-latte · light-github · light-vscode · light-nord · light-solarized

Üç kademeli yazı tipi sistemi:
  primary   başlıklar (varsayılan 22px)
  secondary taban metin (13px)
  tertiary  küçük metin (11px)

⚠️ Ölçüler px cinsindendir, pt değil.
⚠️ Eğitici metin bu tabanın altına inmez — Learn gövdesi fs_learn kullanır.
"""

from functools import lru_cache

from .glyphs import glyph

def _build_theme(c: dict, font_family: str = "", font_size: int = 13,
                 primary_family: str = "", primary_size: int = 22,
                 tertiary_family: str = "", tertiary_size: int = 11) -> str:
    """Build a complete QSS stylesheet from a color palette dict.
    3-level font system: primary (headers), secondary (base), tertiary (small).
    """
    _fallback = '"Segoe UI", "SF Pro Display", "Ubuntu", sans-serif'

    def _resolve_font(family):
        if not family:
            return _fallback
        if '"' not in family:
            return f'"{family}", {_fallback}'
        return family

    font_family = _resolve_font(font_family)          # secondary = base
    primary_family = _resolve_font(primary_family)     # headers
    tertiary_family = _resolve_font(tertiary_family)   # small text

    # Font sizes — guard against 0 or negative values
    font_size     = max(int(font_size or 13),     8)
    primary_size  = max(int(primary_size or 22), 10)
    tertiary_size = max(int(tertiary_size or 11),  8)

    # Font sizes
    fs_header = primary_size                              # 22px default
    fs_subheader = max(primary_size - 8, font_size + 1)   # 14px default
    fs_base = font_size                                   # 13px default
    fs_small = max(tertiary_size, 8)                      # 11px default
    fs_tiny = max(tertiary_size, 8)                        # 11px default
    fs_learn = max(font_size + 5, 18)                      # eğitici gövde

    # Named here rather than called inside the f-string: Python 3.10 cannot
    # parse a quote of the enclosing kind inside one.
    arrow_down = glyph("down", c["fg_muted"])
    arrow_up = glyph("up", c["fg_muted"])
    tick = glyph("check", c["accent_fg"])

    _stylesheet = f"""
/* ── Base ── */
QMainWindow, QDialog {{
    background-color: {c['bg']};
    color: {c['fg']};
}}

QWidget {{
    background-color: {c['bg']};
    color: {c['fg']};
    font-family: {font_family};
    font-size: {font_size}px;
}}

/* ── Sidebar ── */
#sidebar {{
    background-color: {c['sidebar']};
    border-right: 1px solid {c['border']};
}}

#sidebar QPushButton {{
    background-color: transparent;
    color: {c['fg']};
    border: none;
    border-radius: 8px;
    padding: 10px 16px;
    text-align: left;
    font-size: {font_size}px;
}}

#sidebar QPushButton:hover {{
    background-color: {c['hover']};
}}

#sidebar QPushButton:checked, #sidebar QPushButton[active="true"] {{
    background-color: {c['active']};
    color: {c['accent']};
    font-weight: bold;
}}

/* ── Headers ── */
QLabel#header {{
    font-family: {primary_family};
    font-size: {fs_header}px;
    font-weight: bold;
    color: {c['fg']};
    padding: 8px 0;
}}

QLabel#subheader {{
    font-family: {primary_family};
    font-size: {fs_subheader}px;
    color: {c['fg_muted']};
    padding: 4px 0;
}}

/* ── Buttons ── */
QPushButton {{
    background-color: {c['accent']};
    color: {c['accent_fg']};
    border: none;
    border-radius: 8px;
    padding: 8px 20px;
    font-weight: bold;
    font-size: {font_size}px;
}}

QPushButton:hover {{
    background-color: {c['accent_hover']};
}}

QPushButton:pressed {{
    background-color: {c['accent_press']};
}}

QPushButton:disabled {{
    background-color: {c['disabled_bg']};
    color: {c['disabled_fg']};
}}

/* Outlined until the pointer is on it. Filled, the one button that
   destroys things was the loudest thing on every page that had one. */
QPushButton#danger {{
    background-color: transparent;
    color: {c['danger']};
    border: 1px solid {c['danger']};
    padding: 7px 19px;
}}

QPushButton#danger:hover {{
    background-color: {c['danger']};
    color: {c['danger_fg']};
}}

QPushButton#danger:disabled {{
    background-color: transparent;
    color: {c['disabled_fg']};
    border-color: {c['border']};
}}

/* Dismissing a dialog is never its main action. */
QDialogButtonBox QPushButton[text="Cancel"],
QDialogButtonBox QPushButton[text="&Cancel"],
QDialogButtonBox QPushButton[text="Close"],
QDialogButtonBox QPushButton[text="&Close"] {{
    background-color: {c['secondary']};
    color: {c['secondary_fg']};
}}

QPushButton#secondary {{
    background-color: {c['secondary']};
    color: {c['secondary_fg']};
}}

QPushButton#secondary:hover {{
    background-color: {c['secondary_hover']};
}}

QPushButton#success {{
    background-color: {c['success']};
    color: {c['success_fg']};
}}

QPushButton#success:hover {{
    background-color: {c['success_hover']};
}}

/* ── Input Fields ── */
QLineEdit, QComboBox {{
    background-color: {c['input_bg']};
    color: {c['fg']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 8px 12px;
    font-size: {font_size}px;
    selection-background-color: {c['accent']};
    selection-color: {c['accent_fg']};
}}

QLineEdit:focus, QComboBox:focus {{
    border-color: {c['accent']};
}}

QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    border: none;
    width: 28px;
}}

QComboBox::down-arrow {{
    image: {arrow_down};
    width: 14px;
    height: 14px;
}}

QComboBox QAbstractItemView {{
    background-color: {c['input_bg']};
    color: {c['fg']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    selection-background-color: {c['active']};
    selection-color: {c['fg']};
}}

/* ── Tables ── */
QTableWidget, QTreeWidget, QListWidget {{
    background-color: {c['card']};
    alternate-background-color: {c['bg']};
    color: {c['fg']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    gridline-color: {c['border']};
    selection-background-color: {c['active']};
    selection-color: {c['fg']};
}}

QTableWidget::item, QTreeWidget::item, QListWidget::item {{
    padding: 6px;
}}

QHeaderView::section {{
    background-color: {c['sidebar']};
    color: {c['fg_muted']};
    border: none;
    border-bottom: 1px solid {c['border']};
    padding: 8px 10px;
    font-weight: bold;
    text-align: left;
}}

/* ── Scrollbar ── */
QScrollBar:vertical {{
    background-color: {c['bg']};
    width: 10px;
    border-radius: 5px;
}}

QScrollBar::handle:vertical {{
    background-color: {c['scrollbar']};
    border-radius: 5px;
    min-height: 30px;
}}

QScrollBar::handle:vertical:hover {{
    background-color: {c['scrollbar_hover']};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}

QScrollBar:horizontal {{
    background-color: {c['bg']};
    height: 10px;
    border-radius: 5px;
}}

QScrollBar::handle:horizontal {{
    background-color: {c['scrollbar']};
    border-radius: 5px;
    min-width: 30px;
}}

QScrollBar::handle:horizontal:hover {{
    background-color: {c['scrollbar_hover']};
}}

QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}

/* ── GroupBox ── */
QGroupBox {{
    border: 1px solid {c['border']};
    border-radius: 8px;
    margin-top: 12px;
    padding-top: 16px;
    font-weight: bold;
    color: {c['fg_muted']};
}}

QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 8px;
}}

/* ── Tabs ── */
QTabWidget::pane {{
    border: 1px solid {c['border']};
    border-radius: 8px;
    background-color: {c['bg']};
    margin-top: -1px;
}}

QTabBar::tab {{
    background-color: {c['sidebar']};
    color: {c['fg_muted']};
    border: 1px solid {c['border']};
    border-bottom: 2px solid {c['border']};
    padding: 10px 20px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    margin-right: 2px;
}}

QTabBar::tab:selected {{
    background-color: {c['bg']};
    color: {c['accent']};
    font-weight: bold;
    border-bottom: 3px solid {c['accent']};
}}

QTabBar::tab:hover:!selected {{
    background-color: {c['hover']};
    color: {c['fg']};
}}

/* ── Progress Bar ── */
QProgressBar {{
    background-color: {c['border']};
    border: none;
    border-radius: 6px;
    height: 8px;
    text-align: center;
}}

QProgressBar::chunk {{
    background-color: {c['accent']};
    border-radius: 6px;
}}

/* ── Checkbox ── */
QCheckBox {{
    spacing: 8px;
    color: {c['fg']};
}}

QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border: 2px solid {c['border']};
    border-radius: 4px;
    background-color: {c['input_bg']};
}}

QCheckBox::indicator:checked {{
    background-color: {c['accent']};
    border-color: {c['accent']};
    image: {tick};
}}

/* ── Spin Box ── */
QSpinBox {{
    background-color: {c['input_bg']};
    color: {c['fg']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 8px 12px;
    min-height: 18px;
    font-size: {font_size}px;
}}

QSpinBox::up-button, QSpinBox::down-button {{
    subcontrol-origin: border;
    width: 26px;
    border: none;
    background: transparent;
}}
QSpinBox::up-button {{ subcontrol-position: top right; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background: {c['hover']};
}}
QSpinBox::up-arrow {{
    image: {arrow_up}; width: 11px; height: 11px;
}}
QSpinBox::down-arrow {{
    image: {arrow_down}; width: 11px; height: 11px;
}}

QSpinBox:focus {{
    border-color: {c['accent']};
}}

/* ── Tooltip ── */
QToolTip {{
    background-color: {c['input_bg']};
    color: {c['fg']};
    border: 1px solid {c['border']};
    border-radius: 6px;
    padding: 6px;
}}

/* ── StatusBar ── */
QStatusBar {{
    background-color: {c['sidebar']};
    color: {c['fg_muted']};
    border-top: 1px solid {c['border']};
}}

QStatusBar QLabel {{ padding: 0 10px; }}

/* ── TextEdit / PlainTextEdit ── */
QTextEdit, QPlainTextEdit {{
    background-color: {c['sidebar']};
    color: {c['fg']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 8px;
    font-family: "Cascadia Code", "Fira Code", "JetBrains Mono", "Consolas", monospace;
    font-size: {fs_small}px;
}}

/* ── Menu ── */
QMenuBar {{
    background-color: {c['sidebar']};
    color: {c['fg']};
    border-bottom: 1px solid {c['border']};
}}

QMenuBar::item:selected {{
    background-color: {c['hover']};
    border-radius: 4px;
}}

QMenu {{
    background-color: {c['card']};
    color: {c['fg']};
    border: 1px solid {c['border']};
    border-radius: 8px;
    padding: 4px;
}}

QMenu::item {{
    padding: 6px 24px 6px 12px;
    border-radius: 4px;
}}

QMenu::item:selected {{
    background-color: {c['active']};
}}

QMenu::separator {{
    height: 1px;
    background: {c['border']};
    margin: 4px 8px;
}}

/* ── Splitter ── */
QSplitter::handle {{
    background-color: transparent;
}}
QSplitter::handle:hover {{
    background-color: {c['border']};
}}
QLabel#fieldError {{ color: {c['danger']}; }}

/* ── Card-like frames ── */
QFrame#card {{
    background-color: {c['card']};
    border: 1px solid {c['border']};
    border-radius: 12px;
    padding: 16px;
}}

/* ── Progress Dialog ── */
QProgressDialog {{
    background-color: {c['bg']};
}}

/* ── Input Dialog ── */
QInputDialog {{
    background-color: {c['bg']};
}}

"""

    # ── B63: Linux input height fix ────────────────────────────────────────
    # On Linux, Qt uses a different font metrics engine (fontconfig/freetype)
    # which results in QLineEdit / QComboBox / QSpinBox being rendered shorter
    # than on Windows. Enforce a comfortable minimum height platform-wide.
    import sys as _sys
    if _sys.platform == "linux":
        _linux_input_height = max(font_size + 11, 24)   # scales with font size
        _linux_text_height  = max(font_size + 16, 28)
        _stylesheet = _stylesheet + f"""
/* ── Linux input height fix (B63) ── */
QLineEdit, QComboBox {{
    min-height: {_linux_input_height}px;
    padding-top: 4px;
    padding-bottom: 4px;
}}
QSpinBox {{
    min-height: {_linux_input_height}px;
    padding-top: 4px;
    padding-bottom: 4px;
}}
QTextEdit, QPlainTextEdit {{
    min-height: {_linux_text_height * 3}px;
}}
QComboBox::drop-down {{
    min-height: {_linux_input_height}px;
}}
"""
    # The shell's own widgets — top bar, navigation, page furniture —
    # styled from this same palette rather than from constants of their
    # own, so every theme renders the new shell correctly.
    from .shell import shell_qss
    return _stylesheet + shell_qss({
        **c,
        "fs_base": fs_base, "fs_small": fs_small, "fs_tiny": fs_tiny,
        "fs_header": fs_header, "fs_subheader": fs_subheader,
    })


# ═══════════════════════════════════════════════════════════════════════════════
# Color Palettes
# ═══════════════════════════════════════════════════════════════════════════════

_DARK_KONTAINY = {
    # Slate, not black: the map's network areas have to be darker or lighter
    # than what they sit on and still leave room for the boxes inside them.
    'bg': '#1a1d27', 'fg': '#eceef4', 'fg_muted': '#a9b0c2',

    'warning': '#edb267',
    'sidebar': '#232733', 'border': '#363c4c',
    'hover': '#2c3140', 'active': '#39415a',
    'card': '#232733', 'input_bg': '#2c3140',
    'scrollbar': '#454d61', 'scrollbar_hover': '#6d768d',
    'accent': '#8aa6ff', 'accent_fg': '#141a2e',
    'accent_hover': '#a5bbff', 'accent_press': '#728fee',
    'danger': '#ff8878', 'danger_fg': '#2c0f0b', 'danger_hover': '#ffa396',
    'success': '#5fc7ac', 'success_fg': '#0c211c', 'success_hover': '#7dd5be',
    'secondary': '#2c3140', 'secondary_fg': '#eceef4', 'secondary_hover': '#363c4c',
    'disabled_bg': '#2c3140', 'disabled_fg': '#838ba0',
}

_LIGHT_KONTAINY = {
    # The daylight half of the same pair. "auto" picks between the two.
    'bg': '#eceef3', 'fg': '#1d2230', 'fg_muted': '#565d70',

    'warning': '#8f5200',
    'sidebar': '#ffffff', 'border': '#d3d7e1',
    'hover': '#e3e6ee', 'active': '#d6dcee',
    'card': '#ffffff', 'input_bg': '#ffffff',
    'scrollbar': '#c0c5d2', 'scrollbar_hover': '#969db0',
    'accent': '#2f55c8', 'accent_fg': '#ffffff',
    'accent_hover': '#2648b0', 'accent_press': '#1e3b95',
    'danger': '#b42a22', 'danger_fg': '#ffffff', 'danger_hover': '#97211a',
    'success': '#0f6f5c', 'success_fg': '#ffffff', 'success_hover': '#0c5a4b',
    'secondary': '#e3e6ee', 'secondary_fg': '#1d2230', 'secondary_hover': '#d3d7e1',
    'disabled_bg': '#e3e6ee', 'disabled_fg': '#6f768a',
}

_DARK_CATPPUCCIN = {
    'bg': '#1e1e2e', 'fg': '#cdd6f4', 'fg_muted': '#a6adc8',

    'warning': '#f9e2af',
    'sidebar': '#181825', 'border': '#313244',
    'hover': '#313244', 'active': '#45475a',
    'card': '#1e1e2e', 'input_bg': '#313244',
    'scrollbar': '#45475a', 'scrollbar_hover': '#585b70',
    'accent': '#89b4fa', 'accent_fg': '#1e1e2e',
    'accent_hover': '#b4d0fb', 'accent_press': '#74c7ec',
    'danger': '#f38ba8', 'danger_fg': '#1e1e2e', 'danger_hover': '#f5a3b8',
    'success': '#a6e3a1', 'success_fg': '#1e1e2e', 'success_hover': '#b8eab4',
    'secondary': '#45475a', 'secondary_fg': '#cdd6f4', 'secondary_hover': '#585b70',
    'disabled_bg': '#45475a', 'disabled_fg': '#6c7086',
}

_LIGHT_LATTE = {
    'bg': '#eff1f5', 'fg': '#4c4f69', 'fg_muted': '#6c6f85',

    'warning': '#df8e1d',
    'sidebar': '#e6e9ef', 'border': '#ccd0da',
    'hover': '#dce0e8', 'active': '#bcc0cc',
    'card': '#ffffff', 'input_bg': '#ffffff',
    'scrollbar': '#bcc0cc', 'scrollbar_hover': '#acb0be',
    'accent': '#1e66f5', 'accent_fg': '#ffffff',
    'accent_hover': '#4080f7', 'accent_press': '#1a5ce0',
    'danger': '#d20f39', 'danger_fg': '#ffffff', 'danger_hover': '#e03e5c',
    'success': '#40a02b', 'success_fg': '#ffffff', 'success_hover': '#56b343',
    'secondary': '#ccd0da', 'secondary_fg': '#4c4f69', 'secondary_hover': '#bcc0cc',
    'disabled_bg': '#dce0e8', 'disabled_fg': '#9ca0b0',
}

_LIGHT_GITHUB = {
    'bg': '#ffffff', 'fg': '#1f2328', 'fg_muted': '#656d76',

    'warning': '#9a6700',
    'sidebar': '#f6f8fa', 'border': '#d1d9e0',
    'hover': '#eaeef2', 'active': '#ddf4ff',
    'card': '#ffffff', 'input_bg': '#ffffff',
    'scrollbar': '#d1d9e0', 'scrollbar_hover': '#afb8c1',
    'accent': '#0969da', 'accent_fg': '#ffffff',
    'accent_hover': '#0550ae', 'accent_press': '#033d8b',
    'danger': '#cf222e', 'danger_fg': '#ffffff', 'danger_hover': '#a40e26',
    'success': '#1a7f37', 'success_fg': '#ffffff', 'success_hover': '#2da44e',
    'secondary': '#f3f4f6', 'secondary_fg': '#1f2328', 'secondary_hover': '#eaeef2',
    'disabled_bg': '#f3f4f6', 'disabled_fg': '#8b949e',
}

_LIGHT_VSCODE = {
    'bg': '#f3f3f3', 'fg': '#333333', 'fg_muted': '#616161',

    'warning': '#b58900',
    'sidebar': '#e8e8e8', 'border': '#c8c8c8',
    'hover': '#e0e0e0', 'active': '#d6ebff',
    'card': '#ffffff', 'input_bg': '#ffffff',
    'scrollbar': '#c1c1c1', 'scrollbar_hover': '#a0a0a0',
    'accent': '#005fb8', 'accent_fg': '#ffffff',
    'accent_hover': '#0070d1', 'accent_press': '#004f9a',
    'danger': '#c72e42', 'danger_fg': '#ffffff', 'danger_hover': '#d44a5c',
    'success': '#388a34', 'success_fg': '#ffffff', 'success_hover': '#4caf50',
    'secondary': '#e1e1e1', 'secondary_fg': '#333333', 'secondary_hover': '#d4d4d4',
    'disabled_bg': '#e8e8e8', 'disabled_fg': '#a0a0a0',
}

_DARK_DRACULA = {
    'bg': '#282a36', 'fg': '#f8f8f2', 'fg_muted': '#6272a4',

    'warning': '#f1fa8c',
    'sidebar': '#21222c', 'border': '#44475a',
    'hover': '#44475a', 'active': '#44475a',
    'card': '#282a36', 'input_bg': '#44475a',
    'scrollbar': '#44475a', 'scrollbar_hover': '#6272a4',
    'accent': '#bd93f9', 'accent_fg': '#282a36',
    'accent_hover': '#caa9fa', 'accent_press': '#a679f8',
    'danger': '#ff5555', 'danger_fg': '#f8f8f2', 'danger_hover': '#ff7777',
    'success': '#50fa7b', 'success_fg': '#282a36', 'success_hover': '#70fa93',
    'secondary': '#44475a', 'secondary_fg': '#f8f8f2', 'secondary_hover': '#6272a4',
    'disabled_bg': '#44475a', 'disabled_fg': '#6272a4',
}

_DARK_TOKYO_NIGHT = {
    'bg': '#1a1b26', 'fg': '#c0caf5', 'fg_muted': '#565f89',

    'warning': '#e0af68',
    'sidebar': '#16161e', 'border': '#292e42',
    'hover': '#292e42', 'active': '#364a82',
    'card': '#1a1b26', 'input_bg': '#292e42',
    'scrollbar': '#292e42', 'scrollbar_hover': '#364a82',
    'accent': '#7aa2f7', 'accent_fg': '#1a1b26',
    'accent_hover': '#90b4f8', 'accent_press': '#6690f6',
    'danger': '#f7768e', 'danger_fg': '#1a1b26', 'danger_hover': '#f98ba0',
    'success': '#9ece6a', 'success_fg': '#1a1b26', 'success_hover': '#b0d880',
    'secondary': '#292e42', 'secondary_fg': '#c0caf5', 'secondary_hover': '#364a82',
    'disabled_bg': '#292e42', 'disabled_fg': '#565f89',
}

_DARK_ONE_DARK = {
    'bg': '#282c34', 'fg': '#abb2bf', 'fg_muted': '#5c6370',

    'warning': '#e5c07b',
    'sidebar': '#21252b', 'border': '#3e4451',
    'hover': '#2c313c', 'active': '#3e4451',
    'card': '#282c34', 'input_bg': '#3e4451',
    'scrollbar': '#3e4451', 'scrollbar_hover': '#4b5263',
    'accent': '#61afef', 'accent_fg': '#282c34',
    'accent_hover': '#7bbef1', 'accent_press': '#4d9edd',
    'danger': '#e06c75', 'danger_fg': '#282c34', 'danger_hover': '#e88891',
    'success': '#98c379', 'success_fg': '#282c34', 'success_hover': '#a8cf8d',
    'secondary': '#3e4451', 'secondary_fg': '#abb2bf', 'secondary_hover': '#4b5263',
    'disabled_bg': '#3e4451', 'disabled_fg': '#5c6370',
}

_DARK_GRUVBOX = {
    'bg': '#282828', 'fg': '#ebdbb2', 'fg_muted': '#a89984',

    'warning': '#fabd2f',
    'sidebar': '#1d2021', 'border': '#3c3836',
    'hover': '#3c3836', 'active': '#504945',
    'card': '#282828', 'input_bg': '#3c3836',
    'scrollbar': '#504945', 'scrollbar_hover': '#665c54',
    'accent': '#83a598', 'accent_fg': '#282828',
    'accent_hover': '#9ab5a8', 'accent_press': '#689d8d',
    'danger': '#fb4934', 'danger_fg': '#282828', 'danger_hover': '#fc6355',
    'success': '#b8bb26', 'success_fg': '#282828', 'success_hover': '#c8cb48',
    'secondary': '#504945', 'secondary_fg': '#ebdbb2', 'secondary_hover': '#665c54',
    'disabled_bg': '#3c3836', 'disabled_fg': '#7c6f64',
}

_DARK_SOLARIZED = {
    'bg': '#002b36', 'fg': '#839496', 'fg_muted': '#657b83',

    'warning': '#b58900',
    'sidebar': '#073642', 'border': '#073642',
    'hover': '#073642', 'active': '#0d4f63',
    'card': '#002b36', 'input_bg': '#073642',
    'scrollbar': '#073642', 'scrollbar_hover': '#0d4f63',
    'accent': '#268bd2', 'accent_fg': '#fdf6e3',
    'accent_hover': '#3a9dde', 'accent_press': '#1a79be',
    'danger': '#dc322f', 'danger_fg': '#fdf6e3', 'danger_hover': '#e84d4a',
    'success': '#859900', 'success_fg': '#fdf6e3', 'success_hover': '#9ab100',
    'secondary': '#073642', 'secondary_fg': '#839496', 'secondary_hover': '#0d4f63',
    'disabled_bg': '#073642', 'disabled_fg': '#586e75',
}

_DARK_MATERIAL = {
    'bg': '#212121', 'fg': '#eeffff', 'fg_muted': '#546e7a',

    'warning': '#ffcb6b',
    'sidebar': '#1a1a1a', 'border': '#2d2d2d',
    'hover': '#2d2d2d', 'active': '#3d3d3d',
    'card': '#212121', 'input_bg': '#2d2d2d',
    'scrollbar': '#3d3d3d', 'scrollbar_hover': '#546e7a',
    'accent': '#82aaff', 'accent_fg': '#212121',
    'accent_hover': '#9ab8ff', 'accent_press': '#6a8eee',
    'danger': '#f07178', 'danger_fg': '#212121', 'danger_hover': '#f48a90',
    'success': '#c3e88d', 'success_fg': '#212121', 'success_hover': '#cfed9e',
    'secondary': '#2d2d2d', 'secondary_fg': '#eeffff', 'secondary_hover': '#3d3d3d',
    'disabled_bg': '#2d2d2d', 'disabled_fg': '#546e7a',
}

_LIGHT_SOLARIZED = {
    'bg': '#fdf6e3', 'fg': '#657b83', 'fg_muted': '#93a1a1',

    'warning': '#b58900',
    'sidebar': '#eee8d5', 'border': '#ddd6bf',
    'hover': '#e8e2cf', 'active': '#cfc9b8',
    'card': '#fdf6e3', 'input_bg': '#ffffff',
    'scrollbar': '#ddd6bf', 'scrollbar_hover': '#ccc5aa',
    'accent': '#268bd2', 'accent_fg': '#fdf6e3',
    'accent_hover': '#3a9dde', 'accent_press': '#1a79be',
    'danger': '#dc322f', 'danger_fg': '#fdf6e3', 'danger_hover': '#e84d4a',
    'success': '#859900', 'success_fg': '#fdf6e3', 'success_hover': '#9ab100',
    'secondary': '#ddd6bf', 'secondary_fg': '#657b83', 'secondary_hover': '#ccc5aa',
    'disabled_bg': '#eee8d5', 'disabled_fg': '#93a1a1',
}

_DARK_ROSE_PINE = {
    'bg': '#191724', 'fg': '#e0def4', 'fg_muted': '#6e6a86',

    'warning': '#f6c177',
    'sidebar': '#1f1d2e', 'border': '#26233a',
    'hover': '#26233a', 'active': '#403d52',
    'card': '#191724', 'input_bg': '#26233a',
    'scrollbar': '#403d52', 'scrollbar_hover': '#524f67',
    'accent': '#c4a7e7', 'accent_fg': '#191724',
    'accent_hover': '#d2b8eb', 'accent_press': '#b596e3',
    'danger': '#eb6f92', 'danger_fg': '#191724', 'danger_hover': '#ef87a6',
    'success': '#9ccfd8', 'success_fg': '#191724', 'success_hover': '#aad8e0',
    'secondary': '#26233a', 'secondary_fg': '#e0def4', 'secondary_hover': '#403d52',
    'disabled_bg': '#26233a', 'disabled_fg': '#6e6a86',
}


_LIGHT_NORD = {
    'bg': '#eceff4', 'fg': '#2e3440', 'fg_muted': '#4c566a',

    'warning': '#b48c33',
    'sidebar': '#e5e9f0', 'border': '#d8dee9',
    'hover': '#dde1e9', 'active': '#d2d8e4',
    'card': '#ffffff', 'input_bg': '#ffffff',
    'scrollbar': '#d8dee9', 'scrollbar_hover': '#c2c9d6',
    'accent': '#5e81ac', 'accent_fg': '#ffffff',
    'accent_hover': '#6e91bc', 'accent_press': '#4e719c',
    'danger': '#bf616a', 'danger_fg': '#ffffff', 'danger_hover': '#d08770',
    'success': '#a3be8c', 'success_fg': '#2e3440', 'success_hover': '#b3ce9c',
    'secondary': '#d8dee9', 'secondary_fg': '#2e3440', 'secondary_hover': '#c8ced9',
    'disabled_bg': '#dde1e9', 'disabled_fg': '#7b88a1',
}


# ═══════════════════════════════════════════════════════════════════════════════
# Color palette registry (themes built on demand with font params)
# ═══════════════════════════════════════════════════════════════════════════════

_PALETTES = {
    'dark-kontainy':     _DARK_KONTAINY,
    'dark':              _DARK_CATPPUCCIN,
    'dark-dracula':      _DARK_DRACULA,
    'dark-tokyo-night':  _DARK_TOKYO_NIGHT,
    'dark-one-dark':     _DARK_ONE_DARK,
    'dark-gruvbox':      _DARK_GRUVBOX,
    'dark-solarized':    _DARK_SOLARIZED,
    'dark-material':     _DARK_MATERIAL,
    'dark-rose-pine':    _DARK_ROSE_PINE,
    'light-kontainy':    _LIGHT_KONTAINY,
    'light-latte':       _LIGHT_LATTE,
    'light-github':      _LIGHT_GITHUB,
    'light-vscode':      _LIGHT_VSCODE,
    'light-nord':        _LIGHT_NORD,
    'light-solarized':   _LIGHT_SOLARIZED,
    'light':             _LIGHT_LATTE,
}

THEME_OPTIONS = [
    ('auto',             'Same as this computer'),
    # Dark
    ('dark-kontainy',    'Dark \u2014 kontainy'),
    ('dark',             'Dark — Catppuccin Mocha'),
    ('dark-dracula',     'Dark — Dracula'),
    ('dark-tokyo-night', 'Dark — Tokyo Night'),
    ('dark-one-dark',    'Dark — One Dark'),
    ('dark-gruvbox',     'Dark — Gruvbox'),
    ('dark-solarized',   'Dark — Solarized'),
    ('dark-material',    'Dark — Material'),
    ('dark-rose-pine',   'Dark — Rosé Pine'),
    # Light
    ('light-kontainy',   'Light \u2014 kontainy'),
    ('light-latte',      'Light — Catppuccin Latte'),
    ('light-github',     'Light — GitHub'),
    ('light-vscode',     'Light — VS Code'),
    ('light-nord',       'Light — Nord'),
    ('light-solarized',  'Light — Solarized'),
]


def resolve_theme(name: str) -> str:
    """"auto" as the palette it means right now; any other name unchanged.

    Asked every time rather than remembered: a desktop that turns dark in
    the evening does it while kontainy is open.
    """
    if name != "auto":
        return name
    dark = True
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        scheme = app.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Light:
            dark = False
        elif scheme != Qt.ColorScheme.Dark:
            # Desktops that do not say: their own window colour does.
            dark = app.property("kontainyStartedDark") is not False
    except (AttributeError, ImportError, TypeError):
        pass                        # no display, or a Qt older than 6.5
    return "dark-kontainy" if dark else "light-kontainy"


def get_theme(name: str = "dark", font_family: str = "", font_size: int = 13,
              primary_family: str = "", primary_size: int = 22,
              tertiary_family: str = "", tertiary_size: int = 11) -> str:
    """Return stylesheet for the given theme name with 3-level font settings.

    PERF: cached on (name, fonts, sizes). The returned QSS is a 600+ line
    f-string that is identical for identical inputs — building it on every
    env switch / tab change was wasteful. The cache is global and bounded.
    """
    return _get_theme_cached(resolve_theme(name), font_family, font_size,
                             primary_family, primary_size,
                             tertiary_family, tertiary_size)


@lru_cache(maxsize=64)
def _get_theme_cached(name: str, font_family: str, font_size: int,
                      primary_family: str, primary_size: int,
                      tertiary_family: str, tertiary_size: int) -> str:
    palette = _PALETTES.get(name, _DARK_KONTAINY)
    return _build_theme(palette, font_family=font_family, font_size=font_size,
                        primary_family=primary_family, primary_size=primary_size,
                        tertiary_family=tertiary_family, tertiary_size=tertiary_size)


def tint(colour: str, share: float) -> str:
    """`colour` at `share` opacity, written the way Qt reads it.

    ⚠️ "#e8a33d33" is accent-at-20% in a browser. Qt reads eight digits as
    #AARRGGBB, so the same text meant an almost opaque a33d33 — which is
    why the selected Learn category sat on a brick-red block that belongs
    to no theme.
    """
    digits = colour.lstrip("#")
    r, g, b = (int(digits[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r}, {g}, {b}, {round(share * 255)})"


def risk_colour(c: dict, level: int) -> str:
    """0 safe, 1 careful, 2 dangerous — from the theme, not from a list.

    Three pages each carried their own copy of the Catppuccin pastels, so
    a warning was one yellow on this page and another on the next, and
    neither was legible on a light theme.
    """
    return (c["success"], c["warning"], c["danger"])[max(0, min(2, level))]


def is_dark(c: dict) -> bool:
    digits = c["bg"].lstrip("#")
    r, g, b = (int(digits[i:i + 2], 16) for i in (0, 2, 4))
    return 0.299 * r + 0.587 * g + 0.114 * b < 128


#: (area, line, words) for each network on the map, in the order they are
#: given out. One set for dark backgrounds and one for light, whatever theme
#: is chosen: these separate networks from each other, they are not the
#: theme's own colours, and a theme has one accent rather than four.
_NETWORK_DARK = (("#27314f", "#8aa6ff", "#b9c8ff"),
                 ("#42311f", "#eda463", "#f5c89f"),
                 ("#1f3b36", "#5fc7ac", "#9be0ce"),
                 ("#3a2c44", "#cd97e0", "#e2c0ee"))
_NETWORK_LIGHT = (("#dbe2f7", "#2f55c8", "#2444a5"),
                  ("#f6e3d3", "#a24b06", "#86400a"),
                  ("#d6ebe5", "#0f6f5c", "#0c5a4b"),
                  ("#ebdcef", "#84409a", "#6c3380"))


def network_colours(c: dict, index: int) -> tuple:
    table = _NETWORK_DARK if is_dark(c) else _NETWORK_LIGHT
    return table[index % len(table)]


def _strip_bg(base: str) -> str:
    """A background one step away from `base`, for a command strip.

    B120. The Environments panel put each command on #11111b against a
    #181825 panel -- a strip slightly DARKER than what surrounds it, so the
    commands read as separate blocks. Substituting the palette's `bg` for
    that hex reversed it: #1e1e2e is lighter than the panel, and the strips
    stopped looking like strips.

    No palette carries a "one shade darker than the input background" key,
    so it is derived: darken on a dark theme, lighten on a light one. That
    keeps the effect the same whichever way round the theme runs, which a
    fixed second hex could not.
    """
    try:
        _h = base.lstrip("#")
        _r, _g, _b = (int(_h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return base
    _light = (0.299 * _r + 0.587 * _g + 0.114 * _b) > 128
    # -7 matches the original pair exactly: #181825 -> #11111b was seven
    # points of luminance, not fourteen.
    _d = -7 if not _light else 6
    return "#" + "".join(
        f"{max(0, min(255, _v + _d)):02x}" for _v in (_r, _g, _b))


def cmd_html(c: dict, size: int = 18) -> dict:
    """HTML fragment builders for a Command Reference panel.

    B120 (Bayram: the Projects panel is "renksiz, hic anlasilmiyor"). He was
    right and the difference was not the stylesheet: the Environments panel
    builds coloured HTML -- command in blue, arguments in green, placeholders
    in mauve, comments in grey italics, each line on its own dark strip --
    while Projects called setPlainText and got a wall of one colour.

    These used to be six local functions inside a method in main_window, with
    the colours written in as Catppuccin hex, which is why nothing else could
    reuse them and why they did not follow a light theme. Returned as a dict
    of callables so a caller can do `h = cmd_html(self._c())` and then
    `h["cmd"]("poetry")`.

    Keys:
      cmd    the executable          arg   an argument or path
      ph     a <placeholder>         title a heading with icon and colour
      line   one command line        note  an italic explanation
    """
    _mono = "font-family: Consolas, monospace"
    return {
        "cmd": lambda t: (
            f"<span style='color:{c['accent']};{_mono};font-size:{size}px;"
            f"font-weight:bold;'>{t}</span>"),
        "arg": lambda t: (
            f"<span style='color:{c['success']};{_mono};font-size:{size}px;"
            f"font-weight:bold;'>{t}</span>"),
        "ph": lambda t: (
            f"<span style='color:{c.get('warning', c['accent'])};{_mono};"
            f"font-weight:bold;font-size:{size}px;'>{t}</span>"),
        "title": lambda icon, txt, col=None: (
            f"<p style='font-size:{size}px;font-weight:bold;"
            f"color:{col or c['accent']};margin:6px 0 4px 0;'>"
            f"{icon}{'&nbsp; ' * bool(icon)}{txt}</p>"),
        "line": lambda t: (
            f"<p style='margin:3px 0;font-size:{size - 1}px;font-weight:bold;{_mono};"
            f"color:{c['fg']};background:{_strip_bg(c['input_bg'])};"
            f"padding:5px 10px;"
            f"border-radius:4px;'>{t}</p>"),
        "note": lambda t: (
            f"<p style='margin:6px 0 2px 0;font-size:12px;"
            f"color:{c['fg_muted']};font-style:italic;'>{t}</p>"),
        # The palette itself, so a caller that needs a heading colour can
        # name the MEANING -- success, danger, warning -- instead of pasting
        # a hex value that belongs to one theme.
        "c": c,
    }


def cmd_panel_styles(c: dict) -> tuple:
    """(title, live, hints) stylesheets for a Command Reference panel.

    B120 (Bayram: the Projects panel "bir tuhaf cikiyor" -- not the same font
    or size as the Environments one). It was not: the hints box was 18px
    under Environments and 16px under Projects. Two panels showing the same
    thing, written out twice, drifted.

    They also carried hard-coded Catppuccin values -- #89b4fa, #f9e2af,
    #181825, #cdd6f4 -- so neither followed a light theme. Projects was fixed
    for that and Environments was missed, which is the same two-copies
    problem in its other form.

    This lives in styles.py rather than in either page: projects_page is a
    mixin that MainWindow composes, so importing one from the other would
    invite a circular import.
    """
    return (
        f"font-size: 14px; font-weight: bold; color: {c['accent']}; "
        f"padding: 4px 2px 2px 2px;",

        # The live command keeps the yellow it always had. Bayram: "virtual
        # env'in fontunda backcolor'unda bir problem yoktu!! neden
        # degistirdin!!!" -- he was right; swapping it for the accent colour
        # changed something that was working. Every palette now carries its
        # own 'warning', taken from that theme's published palette, so the
        # dark themes keep their yellow and the light ones get one that can
        # actually be read on a pale background.
        f"color: {c['warning']}; font-size: 20px; font-weight: bold; "
        f"font-family: Consolas, monospace; padding: 10px 12px; "
        f"background: {c['input_bg']}; "
        f"border: 2px solid {c['warning']}; border-radius: 6px;",

        f"background-color: {c['input_bg']}; "
        f"border: 1px solid {c['border']}; "
        f"border-radius: 8px; padding: 8px; color: {c['fg']}; "
        f"font-family: Consolas, monospace; font-size: 18px; "
        f"font-weight: bold;",
    )


def get_colors(name: str = "dark", font_size: int = 13,
               primary_size: int = 22, tertiary_size: int = 11) -> dict:
    """Return the color palette dict for the given theme name.
    Use this in widgets that apply inline styles.
    Includes font size hierarchy values.

    PERF: cached internally. Returns a fresh dict copy on every call so
    callers can safely mutate without poisoning the cache.
    """
    # Guard against 0 or negative font sizes (causes QFont::setPointSize errors)
    font_size     = max(int(font_size or 13),     8)
    primary_size  = max(int(primary_size or 22),  10)
    tertiary_size = max(int(tertiary_size or 11),  8)
    cached = _get_colors_cached(resolve_theme(name), font_size, primary_size,
                                tertiary_size)
    return dict(cached)  # fresh dict per call, cache holds an immutable mapping


@lru_cache(maxsize=128)
def _get_colors_cached(name: str, font_size: int,
                       primary_size: int, tertiary_size: int) -> tuple:
    """Internal cache returning a tuple of (key, value) pairs (immutable, hashable)."""
    # ⚠️ This used to hold its own copy of the palette table while
    # _PALETTES sat forty lines below, and a theme added to one was
    # invisible to the other: get_theme() styled the window correctly
    # while get_colors() handed every inline style the wrong palette.
    # One table, read from one place.
    palettes = _PALETTES
    result = palettes.get(name, _DARK_KONTAINY).copy()
    result['fs_header'] = primary_size
    result['fs_subheader'] = max(primary_size - 8, font_size + 1)
    result['fs_base'] = font_size
    result['fs_small'] = max(tertiary_size, 8)
    result['fs_tiny'] = max(tertiary_size, 8)
    # kontainy'ye özel: eğitici gövde metni tabanın ALTINA inmez.
    result['fs_learn'] = max(font_size + 5, 18)
    return tuple(result.items())


def invalidate_style_cache() -> None:
    """Clear the QSS / palette cache. Call this when settings (theme, font
    size) change at runtime so the next get_theme() / get_colors() call
    rebuilds with the new values."""
    _get_theme_cached.cache_clear()
    _get_colors_cached.cache_clear()
