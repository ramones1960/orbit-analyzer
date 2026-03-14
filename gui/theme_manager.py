"""
Theme manager: applies and stores the application colour scheme.

The default theme is dark with red accents.
All colours are stored as '#RRGGBB' hex strings.
"""

from typing import Dict


DEFAULT_THEME: Dict[str, str] = {
    "bg_color":      "#0a0a0a",
    "surface_color": "#1a1a1a",
    "accent_color":  "#cc0000",
    "text_color":    "#ffffff",
    "grid_color":    "#2a2a2a",
    "plot_bg":       "#111111",
    "panel_bg":      "#161616",
    "input_bg":      "#222222",
    "border_color":  "#3a3a3a",
    "button_hover":  "#ee0000",
    "disabled_text": "#666666",
}


class ThemeManager:
    """Manages the GUI colour theme and generates Qt stylesheets."""

    def __init__(self, theme: Dict[str, str] | None = None):
        self._theme = dict(DEFAULT_THEME)
        if theme:
            self._theme.update(theme)

    # ------------------------------------------------------------------
    # Accessors
    # ------------------------------------------------------------------

    def get(self, key: str, default: str = "#ffffff") -> str:
        return self._theme.get(key, default)

    def as_dict(self) -> Dict[str, str]:
        return dict(self._theme)

    def update(self, updates: Dict[str, str]):
        """Update one or more colours and return self for chaining."""
        self._theme.update(updates)
        return self

    # ------------------------------------------------------------------
    # Qt stylesheet generation
    # ------------------------------------------------------------------

    def global_stylesheet(self) -> str:
        t = self._theme
        return f"""
        /* ── Global ── */
        QWidget {{
            background-color: {t['bg_color']};
            color: {t['text_color']};
            font-family: "Segoe UI", sans-serif;
            font-size: 12px;
        }}

        /* ── Main window & frames ── */
        QMainWindow, QDialog {{
            background-color: {t['bg_color']};
        }}
        QFrame#sidePanel, QFrame#displayPanel {{
            background-color: {t['surface_color']};
            border: 1px solid {t['border_color']};
            border-radius: 4px;
        }}

        /* ── Tab widget ── */
        QTabWidget::pane {{
            border: 1px solid {t['border_color']};
            background-color: {t['surface_color']};
        }}
        QTabBar::tab {{
            background-color: {t['bg_color']};
            color: {t['disabled_text']};
            padding: 6px 14px;
            border: 1px solid {t['border_color']};
            border-bottom: none;
            border-top-left-radius: 4px;
            border-top-right-radius: 4px;
            margin-right: 2px;
        }}
        QTabBar::tab:selected {{
            background-color: {t['surface_color']};
            color: {t['accent_color']};
            border-bottom: 2px solid {t['accent_color']};
        }}
        QTabBar::tab:hover {{
            color: {t['text_color']};
        }}

        /* ── Inputs ── */
        QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox, QTextEdit {{
            background-color: {t['input_bg']};
            color: {t['text_color']};
            border: 1px solid {t['border_color']};
            border-radius: 3px;
            padding: 3px 6px;
            selection-background-color: {t['accent_color']};
        }}
        QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus,
        QComboBox:focus, QTextEdit:focus {{
            border: 1px solid {t['accent_color']};
        }}
        QComboBox::drop-down {{
            border: none;
        }}
        QComboBox QAbstractItemView {{
            background-color: {t['input_bg']};
            color: {t['text_color']};
            selection-background-color: {t['accent_color']};
            border: 1px solid {t['border_color']};
        }}

        /* ── Labels ── */
        QLabel {{
            color: {t['text_color']};
            background-color: transparent;
        }}
        QLabel#sectionHeader {{
            color: {t['accent_color']};
            font-weight: bold;
            font-size: 11px;
            letter-spacing: 1px;
            text-transform: uppercase;
        }}

        /* ── Buttons ── */
        QPushButton {{
            background-color: {t['accent_color']};
            color: {t['text_color']};
            border: none;
            border-radius: 4px;
            padding: 7px 18px;
            font-weight: bold;
        }}
        QPushButton:hover {{
            background-color: {t['button_hover']};
        }}
        QPushButton:pressed {{
            background-color: #990000;
        }}
        QPushButton:disabled {{
            background-color: {t['border_color']};
            color: {t['disabled_text']};
        }}
        QPushButton#secondaryBtn {{
            background-color: {t['surface_color']};
            color: {t['text_color']};
            border: 1px solid {t['border_color']};
        }}
        QPushButton#secondaryBtn:hover {{
            border-color: {t['accent_color']};
        }}

        /* ── Checkboxes ── */
        QCheckBox {{
            color: {t['text_color']};
            spacing: 6px;
        }}
        QCheckBox::indicator {{
            width: 14px; height: 14px;
            border: 1px solid {t['border_color']};
            border-radius: 2px;
            background-color: {t['input_bg']};
        }}
        QCheckBox::indicator:checked {{
            background-color: {t['accent_color']};
            border-color: {t['accent_color']};
        }}

        /* ── GroupBox ── */
        QGroupBox {{
            border: 1px solid {t['border_color']};
            border-radius: 4px;
            margin-top: 10px;
            color: {t['accent_color']};
            font-weight: bold;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 4px;
        }}

        /* ── ScrollBar ── */
        QScrollBar:vertical {{
            background: {t['bg_color']};
            width: 8px;
            border-radius: 4px;
        }}
        QScrollBar::handle:vertical {{
            background: {t['border_color']};
            border-radius: 4px;
            min-height: 20px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: {t['accent_color']};
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0;
        }}

        /* ── Table ── */
        QTableWidget {{
            background-color: {t['surface_color']};
            color: {t['text_color']};
            gridline-color: {t['grid_color']};
            border: 1px solid {t['border_color']};
            border-radius: 3px;
        }}
        QHeaderView::section {{
            background-color: {t['bg_color']};
            color: {t['accent_color']};
            padding: 4px;
            border: 1px solid {t['border_color']};
            font-weight: bold;
            font-size: 11px;
        }}
        QTableWidget::item:selected {{
            background-color: {t['accent_color']};
        }}

        /* ── Progress bar ── */
        QProgressBar {{
            background-color: {t['input_bg']};
            border: 1px solid {t['border_color']};
            border-radius: 3px;
            text-align: center;
            color: {t['text_color']};
        }}
        QProgressBar::chunk {{
            background-color: {t['accent_color']};
            border-radius: 2px;
        }}

        /* ── Status bar ── */
        QStatusBar {{
            background-color: {t['bg_color']};
            color: {t['disabled_text']};
            border-top: 1px solid {t['border_color']};
        }}

        /* ── Splitter ── */
        QSplitter::handle {{
            background-color: {t['border_color']};
        }}
        QSplitter::handle:horizontal {{
            width: 2px;
        }}
        """
