from PySide6.QtGui import QColor

THEMES = {
    "modern": {
        "name": "Modern",
        "overlay": "rgba(7, 10, 22, 126)",
        "panel": "rgba(23, 29, 49, 218)",
        "panel_strong": "rgba(14, 18, 33, 240)",
        "tile": "rgba(31, 38, 62, 224)",
        "tile_hover": "rgba(51, 67, 103, 242)",
        "tile_focus": "rgba(48, 69, 108, 248)",
        "text": "#f5f7ff",
        "muted": "rgba(203,211,230,182)",
        "border": "rgba(220,232,255,46)",
        "focus": "rgba(104,218,255,255)",
        "focus_glow": "rgba(68,190,255,170)",
        "accent": "#54baff",
        "font": "Segoe UI, Noto Sans, Arial, sans-serif",
        "radius": 22,
    },
    "aero": {
        "name": "Aero",
        "overlay": "rgba(180, 220, 255, 28)",
        "panel": "rgba(225, 242, 255, 135)",
        "panel_strong": "rgba(235, 248, 255, 190)",
        "tile": "rgba(220, 240, 255, 118)",
        "tile_hover": "rgba(235, 248, 255, 165)",
        "tile_focus": "rgba(245, 252, 255, 195)",
        "text": "#0f2236",
        "muted": "rgba(15,34,54,165)",
        "border": "rgba(255,255,255,170)",
        "focus": "rgba(70,170,255,255)",
        "focus_glow": "rgba(120,210,255,130)",
        "accent": "#2a8cff",
        "font": "Segoe UI, 'Helvetica Neue', Arial, sans-serif",
        "radius": 20,
    },
    "terminal": {
        "name": "Terminal",
        "overlay": "rgba(0, 0, 0, 165)",
        "panel": "rgba(0, 18, 0, 210)",
        "panel_strong": "rgba(0, 12, 0, 235)",
        "tile": "rgba(0, 24, 0, 188)",
        "tile_hover": "rgba(0, 48, 0, 215)",
        "tile_focus": "rgba(0, 58, 0, 235)",
        "text": "#78ff78",
        "muted": "rgba(120,255,120,150)",
        "border": "rgba(90,255,90,85)",
        "focus": "rgba(120,255,120,255)",
        "focus_glow": "rgba(120,255,120,90)",
        "accent": "#78ff78",
        "font": "Menlo, Consolas, 'DejaVu Sans Mono', monospace",
        "radius": 8,
    },
}


def get_theme(name, accent_color=None):
    theme = dict(THEMES.get((name or "modern").lower(), THEMES["modern"]))
    color = QColor(accent_color) if accent_color else QColor()
    if color.isValid():
        theme["accent"] = color.name()
        theme["focus"] = color.name()
        color.setAlpha(125)
        theme["focus_glow"] = f"rgba({color.red()},{color.green()},{color.blue()},{color.alpha()})"
    return theme


def qcolor(value):
    if isinstance(value, QColor):
        return value
    if isinstance(value, str) and value.startswith("rgba"):
        nums = value[value.find("(") + 1 : value.find(")")].split(",")
        return QColor(int(nums[0]), int(nums[1]), int(nums[2]), int(nums[3]))
    return QColor(value)


def app_stylesheet(theme_name, accent_color=None):
    t = get_theme(theme_name, accent_color)
    font = f"font-family: {t['font']};" if t["font"] else ""
    r = t["radius"]
    return f"""
    QWidget {{ background: transparent; color: {t['text']}; {font} }}
    QLabel {{ color: {t['text']}; background: transparent; font-size: 18px; {font} }}
    QLabel#muted, QLabel[muted="true"] {{ color: {t['muted']}; font-size: 16px; }}
    QFrame#panel, QWidget#panel {{
        background: {t['panel']};
        border: 1px solid {t['border']};
        border-radius: {r}px;
    }}
    QWidget[rootSurface="true"] {{
        background: {t['panel_strong']};
    }}
    QPushButton {{
        color: {t['text']};
        background: {t['tile']};
        border: 2px solid {t['border']};
        border-radius: {r}px;
        padding: 10px 18px;
        font-size: 18px;
        font-weight: 600;
        {font}
    }}
    QPushButton:hover {{ background: {t['tile_hover']}; border: 2px solid {t['focus']}; }}
    QPushButton:focus {{ background: {t['tile_focus']}; border: 3px solid {t['focus']}; outline: none; }}
    QPushButton:pressed {{ background: {t['tile_focus']}; }}
    QPushButton:disabled {{
        color: {t['muted']};
        background: {t['tile']};
        border-color: {t['border']};
    }}
    QLineEdit, QTextEdit, QPlainTextEdit, QListWidget, QTreeView, QTableView,
    QTableWidget, QComboBox, QSpinBox, QDoubleSpinBox {{
        color: {t['text']};
        background: {t['panel_strong']};
        border: 2px solid {t['border']};
        border-radius: 12px;
        padding: 8px 12px;
        selection-background-color: {t['accent']};
        {font}
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QListWidget:focus,
    QTreeView:focus, QTableView:focus, QTableWidget:focus, QComboBox:focus,
    QSpinBox:focus, QDoubleSpinBox:focus {{
        border: 3px solid {t['focus']};
    }}
    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
        color: {t['muted']};
    }}
    QListWidget::item {{ padding: 6px; border-radius: 8px; }}
    QTableWidget::item, QTableView::item {{ padding: 8px; border-bottom: 1px solid {t['border']}; }}
    QHeaderView::section {{
        color: {t['text']};
        background: {t['panel']};
        border: 1px solid {t['border']};
        padding: 8px;
        {font}
    }}
    QProgressBar {{
        color: {t['text']};
        background: {t['panel_strong']};
        border: 2px solid {t['border']};
        border-radius: {r}px;
        height: 24px;
        text-align: center;
        {font}
    }}
    QProgressBar::chunk {{ background: {t['accent']}; border-radius: {r - 2}px; }}
    QCheckBox {{ color: {t['text']}; background: transparent; spacing: 8px; {font} }}
    QCheckBox::indicator {{
        width: 22px;
        height: 22px;
        border: 2px solid {t['border']};
        border-radius: 6px;
        background: {t['panel_strong']};
    }}
    QCheckBox::indicator:checked {{ background: {t['accent']}; border-color: {t['focus']}; }}
    QCheckBox::indicator:focus {{ border: 3px solid {t['focus']}; }}
    QSplitter::handle {{ background: {t['border']}; }}
    QScrollArea {{ border: none; background: transparent; }}
    QToolTip, QMenu {{
        color: {t['text']};
        background: {t['panel_strong']};
        border: 1px solid {t['border']};
        border-radius: 10px;
        {font}
    }}
    QMenu::item {{ padding: 8px 20px; }}
    QMenu::item:selected {{ background: {t['tile_hover']}; }}
    QScrollBar:vertical {{ background: transparent; width: 12px; }}
    QScrollBar::handle:vertical {{ background: {t['border']}; border-radius: 6px; min-height: 30px; }}
    """
