"""Theme palettes and decorative artwork for the native window."""
import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import QApplication, QFrame, QScrollArea

# Background, header, surface, field, border, divider, button, hover, pressed,
# primary, primary hover, text on primary, foreground, muted, disabled, selection.
CLASSIC = (
    "#1C1917", "#211D1A", "#26221F", "#201C19", "#817064", "#443A33", "#302923",
    "#493827", "#55402B", "#D6A36B", "#E5B985", "#241B13", "#F2E7DA", "#C2B3A3", "#928477", "#F4D8AF",
)
THEMES = {
    "classic": CLASSIC,
    "alpine": (
        "#211E2B", "#282432", "#302B3A", "#1A1926", "#886D7D", "#574858", "#3B303F",
        "#573B49", "#704B54", "#F3A88E", "#FFC8A7", "#291925", "#FFF1EB", "#DEC0BF", "#AD97A3", "#FFE0D0",
    ),
    "forest": (
        "#192128", "#243035", "#252F34", "#151F25", "#6F8580", "#465953", "#2B3C3D",
        "#3C594B", "#476651", "#B6D7A5", "#D4EABC", "#14281C", "#EDF4EE", "#BED0C6", "#98ADA5", "#E7F5DB",
    ),
    "gold": (
        "#171717", "#211F1D", "#252424", "#191818", "#8E7861", "#494038", "#302D2B",
        "#473B2F", "#594632", "#E2B480", "#F9D8A5", "#241911", "#F7F1E9", "#CEC0B2", "#A79A8D", "#FADEB5",
    ),
    "calm": (
        "#FAF9F4", "#EFECE4", "#F5F2EB", "#FCFAF4", "#96988A", "#D6D3C8", "#EEEAE1",
        "#E1E9DE", "#D1DFD1", "#0F5132", "#216247", "#FCFAF4", "#172D24", "#485D52", "#6E776C", "#153D2C",
    ),
}

# Background light, raised surface light, primary light, secondary accent, radii, display font.
FINISH = {
    "alpine": ("#604654", "#594353", "#FFD6AE", "#B87385", 23, 16, "Segoe UI Variable Display"),
    "forest": ("#354644", "#344440", "#D6E6B4", "#C6A378", 6, 5, "Bahnschrift"),
    "gold": ("#3B3229", "#34312C", "#FFE0AB", "#B38A61", 9, 8, "Century Gothic"),
    "calm": ("#E7E1D2", "#FFFDF7", "#286346", "#B7D9C1", 24, 17, "Georgia"),
}


def palette_for(theme):
    bg, header, surface, field, border, divider, button, hover, pressed, accent, bright, ink, text, muted, disabled, selected = THEMES[theme]
    palette = QPalette()
    for role, value in {
        "Window": bg, "WindowText": text, "Base": field, "AlternateBase": surface,
        "Text": text, "Button": button, "ButtonText": text, "Highlight": accent,
        "HighlightedText": ink, "ToolTipBase": surface, "ToolTipText": text, "PlaceholderText": muted,
        "Light": muted, "Midlight": border, "Dark": bg, "Mid": divider, "Shadow": bg,
    }.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(value))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(disabled))
    return palette


def stylesheet_for(base, theme):
    if theme == "classic":
        return base
    bg, header, surface, field, border, divider, button, hover, pressed, accent, bright, ink, text, muted, disabled, selected = THEMES[theme]
    glow, raised, primary_top, secondary, card_radius, control_radius, font = FINISH[theme]
    colors = dict(zip(CLASSIC, THEMES[theme]))
    colors.update({"#574534": divider, "#BCAC9A": muted, "#24201D": surface, "#C18D55": pressed,
                   "#755032": accent, "#E5B985": bright, "#62554B": border})
    style = re.sub(r"#[\dA-F]{6}\b", lambda match: colors.get(match[0], match[0]), base)
    if theme == "calm":
        style = style.replace("chevron-up.svg", "chevron-up-dark.svg").replace("chevron-down.svg", "chevron-down-dark.svg")
    shared = style + f"""
#shell {{
  background: qradialgradient(cx:.96, cy:.03, radius:1.04, stop:0 {glow}, stop:.59 {header}, stop:1 {bg});
}}
QFrame#header {{
  background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {raised}, stop:.42 {header}, stop:1 {bg});
  border-bottom: 1px solid {divider};
}}
QFrame#voiceHeader {{
  background: qlineargradient(x1:0,y1:0,x2:.34,y2:1, stop:0 {raised}, stop:.66 {surface}, stop:1 {surface});
  border: 1px solid {divider}; border-top-color: {border}; border-radius: {card_radius}px;
}}
QLabel#title, QLabel#section {{ font-family: '{font}', 'Segoe UI'; }}
QLabel#title {{ font-size: 30px; }}
QPushButton, QToolButton, QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QPlainTextEdit, QListWidget {{
  border-radius: {control_radius}px;
}}
QPushButton#primary {{
  color: {ink};
  background: qlineargradient(x1:0,y1:0,x2:.20,y2:1, stop:0 {primary_top}, stop:.54 {accent}, stop:1 {accent});
  border-color: {accent};
}}
QPushButton#primary:focus {{ border: 2px solid {ink}; }}
QPushButton#primary:hover {{ background: {bright}; }}
QPushButton#primary:disabled {{ color: {disabled}; background: {surface}; border-color: {divider}; }}
QProgressBar {{ background: {divider}; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {secondary}, stop:1 {accent}); }}
QFrame#choicePopup {{ background: {surface}; border-color: {border}; }}
QFrame#choicePopup QAbstractItemView::item:selected, QFrame#choicePopup QAbstractItemView::item:hover {{
  background: {hover}; color: {selected};
}}
"""
    details = {
        "alpine": """
#shell { background: qradialgradient(cx:.76,cy:.06,radius:.91,stop:0 #614953,stop:.32 #3D3345,stop:1 #211E2B); }
QWidget { font-family: 'Segoe UI Variable Text', 'Segoe UI'; }
QLabel#title { font-family: 'Segoe UI Variable Display', 'Segoe UI'; font-size: 34px; font-weight: 700; }
QPushButton, QToolButton { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #674956,stop:.43 #493745,stop:1 #332C3C); border-top-color: #9B7480; }
QPushButton#primary { background: qlineargradient(x1:0,y1:0,x2:.48,y2:1,stop:0 #FFE0B5,stop:.38 #F8B198,stop:1 #E38D80); }
QPushButton#nav { border-radius: 20px; }
QFrame#voiceHeader { border-radius: 17px; }
""",
        "forest": """
#shell { background: qlineargradient(x1:0,y1:0,x2:.72,y2:1,stop:0 #354644,stop:.45 #233138,stop:1 #151D25); }
QLabel#title { font-size: 28px; }
QLabel#section { font-size: 17px; }
QPushButton, QToolButton { border-radius: 5px; background: #2A3A39; border-bottom-color: #526B60; }
QPushButton#primary { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #D6E6B4,stop:.58 #ACCEA3,stop:1 #97BEAA); }
QPushButton#nav:checked { border-bottom: 2px solid #B6D7A5; }
QFrame#voiceHeader { border-radius: 6px; border-left: 2px solid #91AE83; }
""",
        "gold": """
#shell { background: qlineargradient(x1:0,y1:0,x2:.3,y2:1,stop:0 #332B24,stop:.33 #1F1E1C,stop:1 #161616); }
QFrame#navigationRail { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #302B26,stop:.86 #25221F,stop:1 #191817); border-right: 1px solid #685240; }
QLabel#title { font-size: 32px; font-weight: 700; }
QLabel#section { color: #EBD0AA; }
QPushButton, QToolButton { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #38332D,stop:1 #252323); }
QPushButton#primary { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFE2AD,stop:.31 #EBC18B,stop:.78 #C99765,stop:1 #B68054); }
QPushButton#nav:checked { border-left: 3px solid #E2B480; color: #FFE1B4; }
""",
        "calm": """
#shell { background: qlineargradient(x1:0,y1:0,x2:.72,y2:1,stop:0 #F9F6EE,stop:.48 #EFE9DD,stop:1 #FAF9F4); }
QFrame#header { background: #F7F2E8; border-color: #DDD7CA; }
QWidget { font-family: 'Calibri', 'Segoe UI'; font-size: 15px; }
QToolBar QToolButton { border-radius: 18px; }
QLabel#title { font-family: Georgia; font-size: 36px; font-weight: 500; }
QLabel#section { font-family: Georgia; font-weight: 500; }
QPushButton, QToolButton { border-radius: 19px; background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFCF5,stop:1 #EDE7DB); border-color: #B5B1A2; }
QPushButton#primary { font-family: Georgia; font-size: 15px; background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #2C674C,stop:.52 #0F5132,stop:1 #103F2F); }
QPushButton#nav:checked { border: 1px solid #B7D9C1; }
QFrame#voiceHeader { border-radius: 22px; border-top-color: #FFFCF5; }
""",
    }
    return shared + details[theme]


class InsetScrollArea(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAutoFillBackground(False)
        self.setStyleSheet("QScrollArea { background: transparent; }")
        self.viewport().setAutoFillBackground(False)

    def setWidget(self, widget):
        super().setWidget(widget)
        # Qt enables an opaque palette fill here by default, independently of the viewport.
        widget.setAutoFillBackground(False)


class SurfaceCard(QFrame):
    def __init__(self):
        super().__init__()
        self.setAutoFillBackground(False)
        self.setFrameShape(QFrame.Shape.NoFrame)

    def paintEvent(self, event):
        theme = QApplication.instance().property("appearanceTheme") or "classic"
        colors = THEMES[theme]
        finish = FINISH.get(theme)
        radius = finish[4] if finish else 12
        inset = {"classic": .5, "alpine": 3, "forest": 2, "gold": 3, "calm": 5}[theme]
        rect = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset - (2 if theme == "calm" else 0))
        if rect.isEmpty():
            return
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        if finish:
            # Shadows use the same path as the surface, and never paint a rectangular backing.
            painter.save()
            shadow_bounds = QPainterPath()
            shadow_bounds.addRoundedRect(QRectF(self.rect()), radius, radius)
            painter.setClipPath(shadow_bounds)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for width, alpha in ((6, 12), (4, 20), (2, 31)):
                painter.setPen(QPen(QColor(48, 41, 31, alpha) if theme == "calm" else QColor(4, 7, 11, alpha + 12), width))
                painter.drawRoundedRect(rect.translated(0, 2), radius, radius)
            painter.restore()
            shine = QLinearGradient(rect.topLeft(), rect.bottomRight() if theme in ("gold", "calm") else rect.bottomLeft())
            shine.setColorAt(0, QColor(finish[1]))
            shine.setColorAt(.74, QColor(colors[2]))
            painter.fillPath(path, shine)
        else:
            painter.fillPath(path, QColor(colors[2]))
        rim = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        rim.setColorAt(0, QColor("#FFFDF3" if theme == "calm" else colors[4] if finish else colors[5]))
        rim.setColorAt(1, QColor(colors[5]))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(rim, 1))
        painter.drawPath(path)
        if theme == "alpine":
            inset_rect = rect.adjusted(2.5, 2.5, -2.5, -2.5)
            painter.setPen(QPen(QColor(224, 172, 173, 45), 1))
            painter.drawRoundedRect(inset_rect, radius - 2, radius - 2)
