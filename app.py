"""Local Text Narration: native Qt UI, async capture/download and CUDA worker."""
import ctypes
import json
import logging
import re
import os
import shutil
import sys
import threading
import time
import textwrap
import uuid
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
from PySide6.QtCore import (QAbstractNativeEventFilter, QObject, QProcess, QRunnable,
                           QThreadPool, QTimer, QUrl, Qt, Signal, QByteArray, QEvent, QPoint, QLocale, QEasingCurve, QVariantAnimation)
from PySide6.QtGui import QAccessible, QAccessibleAnnouncementEvent, QAction, QColor, QDesktopServices, QFont, QLinearGradient, QTextDocument, QIcon, QPainter, QPixmap, QPalette, QPen, QPolygon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QBoxLayout, QCheckBox, QComboBox, QDoubleSpinBox,
    QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QSpinBox, QStackedWidget, QStyle, QSystemTrayIcon,
    QVBoxLayout, QWidget, QTabWidget, QInputDialog, QDockWidget, QToolBar, QFileDialog, QSizePolicy, QLayout)
from core import THEME_NAMES, CATALOG, DATA, DEFAULTS, MODELS, ROOT, SAMPLE, STYLES, VOICES, VOICE_PRESETS, model_voices, atomic_json, clone_folder, clone_profile, cloned_voices, user_presets, download_model, installed, settings
from cloning import VoiceDialog
from appearance import InsetScrollArea, SurfaceCard, THEMES, palette_for, stylesheet_for
from ui_controls import FieldComboBox, TransitionCover, VolumeSlider
from localization import set_language, translate as tr, update_widgets
from windows import capture_selection, hotkey_parts, set_autostart, user32
from playback import StreamPlayer

DATA.mkdir(exist_ok=True)
logging.basicConfig(filename=DATA / "app.log", level=logging.INFO, encoding="utf-8",
                    format="%(asctime)s %(levelname)s %(message)s")

STYLE = """
QWidget { color: #F2E7DA; font-family: 'Segoe UI'; font-size: 14px; }
#shell { background: #1C1917; }
QLabel#title { font-size: 28px; font-weight: 650; }
QLabel#subtitle, QLabel#muted { color: #C2B3A3; }
QLabel#section { font-size: 18px; font-weight: 600; }
QFrame#header { background: #211D1A; border-bottom: 1px solid #443A33; }
QPushButton { background: #302923; border: 1px solid #817064; border-radius: 8px; padding: 9px 14px; min-height: 20px; }
QPushButton:hover { background: #493827; border-color: #D6A36B; }
QPushButton:pressed { background: #55402B; }
QPushButton:focus { border: 2px solid #D6A36B; }
QPushButton:disabled { color: #928477; background: #24201D; border-color: #443A33; }
QPushButton#primary { background: #D6A36B; color: #241B13; border: 1px solid #D6A36B; font-weight: 600; }
QPushButton#primary:hover { background: #E5B985; }
QPushButton#primary:pressed { background: #C18D55; }
QPushButton#primary:focus { border: 2px solid #F2E7DA; }
QPushButton#primary:disabled { background: #574534; color: #BCAC9A; border-color: #574534; }
QPushButton#nav { text-align: left; background: transparent; border: none; padding: 12px 16px; }
QPushButton#nav:hover { background: #302923; }
QPushButton#nav:checked { background: #493827; color: #F4D8AF; font-weight: 600; }
QPushButton#nav:focus { border: 2px solid #D6A36B; }
QPlainTextEdit, QListWidget, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
  background: #201C19; border: 1px solid #817064; border-radius: 8px; padding: 8px;
  selection-background-color: #D6A36B; selection-color: #241B13;
}
QPlainTextEdit#voiceDescription { padding-top: 0; padding-bottom: 0; }
QWidget#readingPage[compact="true"] QPushButton { padding: 5px 8px; }
QPlainTextEdit:focus, QListWidget:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border: 2px solid #D6A36B; }
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled { color: #928477; border-color: #443A33; background: #24201D; }
QComboBox, QSpinBox, QDoubleSpinBox { padding-right: 28px; }
QComboBox::drop-down {
  subcontrol-origin: padding; subcontrol-position: top right; width: 24px;
  background: transparent; border: 0;
}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {
  subcontrol-origin: padding; width: 24px; background: transparent; border: 0;
}
QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-position: top right; }
QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-position: bottom right; }
QComboBox::down-arrow { image: url("@UI_ICONS@/chevron-down.svg"); width: 12px; height: 8px; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url("@UI_ICONS@/chevron-up.svg"); width: 10px; height: 7px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url("@UI_ICONS@/chevron-down.svg"); width: 10px; height: 7px; }
QFrame#choicePopup { background: #302923; border: 1px solid #817064; border-radius: 9px; }
QFrame#choicePopup QAbstractItemView { background: transparent; color: #F2E7DA; border: 0; outline: 0; }
QFrame#choicePopup QAbstractItemView::item { min-height: 25px; padding: 3px 8px; border-radius: 5px; }
QFrame#choicePopup QAbstractItemView::item:selected, QFrame#choicePopup QAbstractItemView::item:hover {
  background: #493827; color: #F4D8AF;
}
QListWidget::item { padding: 10px; border-bottom: 1px solid #443A33; }
QListWidget::item:selected { background: #493827; color: #F4D8AF; }
QListWidget::item:selected:!active { background: #493827; color: #F4D8AF; }
QToolBar { background: transparent; border: 0; padding: 0; }
QToolButton { background: #302923; color: #F2E7DA; border: 1px solid #817064; border-radius: 6px; padding: 6px 12px; }
QToolButton:focus { border: 2px solid #D6A36B; }
QToolButton:checked { background: #493827; color: #F4D8AF; }
QFrame#voiceHeader { background: #26221F; border: 1px solid #443A33; border-radius: 8px; }
QPushButton#panelDisclosure { padding: 6px 12px; }
QPushButton#panelDisclosure:checked { background: #493827; color: #F4D8AF; }
QPushButton#descriptionDisclosure { padding: 3px 8px; font-size: 13px; }
QCheckBox { spacing: 9px; padding: 6px 0; }
QCheckBox::indicator { width: 18px; height: 18px; }
QProgressBar { border: 1px solid #817064; background: #201C19; border-radius: 5px; text-align: center; min-height: 18px; }
QProgressBar::chunk { background: #755032; border-radius: 4px; }
QScrollBar:vertical { width: 14px; background: transparent; margin: 0; }
QScrollBar::handle:vertical { background: #62554B; border: 4px solid transparent; border-radius: 7px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QSlider::groove:horizontal { height: 5px; background: #817064; border-radius: 2px; }
QSlider::handle:horizontal { background: #D6A36B; width: 16px; margin: -6px 0; border-radius: 8px; }
QStatusBar { background: #211D1A; color: #C2B3A3; }
QMenu { background: #26221F; border: 1px solid #817064; padding: 6px; }
QMenu::item { padding: 8px 20px; }
QMenu::item:selected { background: #493827; color: #F4D8AF; }
QToolTip { background: #302923; color: #F2E7DA; border: 1px solid #817064; padding: 6px; }
QTabWidget::pane { border: 1px solid #443A33; border-radius: 8px; }
QTabBar::tab { background: #211D1A; color: #C2B3A3; padding: 10px 20px; border-bottom: 2px solid #443A33; }
QTabBar::tab:selected { color: #F4D8AF; background: #302923; border-bottom: 2px solid #D6A36B; }
QTabBar::tab:focus { border: 2px solid #D6A36B; }
""".replace("@UI_ICONS@", (ROOT / "ui-icons").as_posix())


def dark_palette():
    palette = QPalette()
    for role, color in [(QPalette.ColorRole.Window, "#1C1917"), (QPalette.ColorRole.WindowText, "#F2E7DA"),
                        (QPalette.ColorRole.Base, "#201C19"), (QPalette.ColorRole.AlternateBase, "#26221F"),
                        (QPalette.ColorRole.Text, "#F2E7DA"), (QPalette.ColorRole.Button, "#302923"),
                        (QPalette.ColorRole.ButtonText, "#F2E7DA"), (QPalette.ColorRole.Highlight, "#D6A36B"),
                        (QPalette.ColorRole.HighlightedText, "#241B13"), (QPalette.ColorRole.ToolTipBase, "#302923"),
                        (QPalette.ColorRole.ToolTipText, "#F2E7DA"), (QPalette.ColorRole.PlaceholderText, "#C2B3A3")]:
        palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#928477"))
    for role, color in ((QPalette.ColorRole.Light, "#A99885"), (QPalette.ColorRole.Midlight, "#62554B"),
                        (QPalette.ColorRole.Dark, "#171411"), (QPalette.ColorRole.Mid, "#443A33"),
                        (QPalette.ColorRole.Shadow, "#100E0D")):
        palette.setColor(role, QColor(color))
    return palette


class TaskSignals(QObject):
    result = Signal(object)
    error = Signal(str)
    progress = Signal(int, str)
    finished = Signal()


class Task(QRunnable):
    def __init__(self, function):
        super().__init__()
        self.function = function
        self.signals = TaskSignals()
        self.cancel = threading.Event()

    def run(self):
        try:
            self.signals.result.emit(self.function(self))
        except Exception as exc:
            logging.exception("Background task failed")
            self.signals.error.emit(str(exc))
        finally:
            self.signals.finished.emit()


class HotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, event_type, message):
        from ctypes import wintypes
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == 0x0312 and msg.wParam == 1:
            self.callback()
            return True, 0
        return False, 0


def label(text, kind=None):
    widget = QLabel(tr(text))
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    if kind:
        widget.setObjectName(kind)
    return widget


def button(text, callback, primary=False):
    widget = QPushButton(tr(text))
    if primary:
        widget.setObjectName("primary")
    widget.clicked.connect(callback)
    return widget


def card():
    widget = SurfaceCard()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(20, 20, 20, 20)
    layout.setSpacing(12)
    return widget, layout


class ElidedLabel(QLabel):
    """Keep long text on one line and expose it in the tooltip."""
    def __init__(self):
        super().__init__()
        self.full_text = ""
        self.setObjectName("muted")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(24)

    def setText(self, text):
        self.full_text = text
        self.update_elision()

    def text(self):
        return self.full_text

    def update_elision(self):
        value = tr(self.full_text) if getattr(self, "localized", False) else self.full_text
        self.setToolTip(value)
        self.setAccessibleDescription(value)
        super().setText(self.fontMetrics().elidedText(value.replace("\n", " · "), Qt.TextElideMode.ElideRight, max(1, self.width())))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_elision()


def motion_enabled():
    enabled = ctypes.c_int(1)
    user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
    return bool(enabled.value)


class VoiceDescription(QPlainTextEdit):
    def __init__(self, value):
        super().__init__(value)
        self.setObjectName("voiceDescription")
        self.setTabChangesFocus(True)
        self.setFixedHeight(40)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.textChanged.connect(self.limit_text)

    def text(self):
        return self.toPlainText()

    def setText(self, value):
        self.setPlainText(value)

    def setCursorPosition(self, position):
        cursor = self.textCursor()
        cursor.setPosition(position)
        self.setTextCursor(cursor)

    def limit_text(self):
        if len(self.text()) > 1000:
            cursor = self.textCursor()
            cursor.setPosition(len(self.text()[:1000].encode("utf-16-le")) // 2)
            cursor.movePosition(cursor.MoveOperation.End, cursor.MoveMode.KeepAnchor)
            cursor.removeSelectedText()
        if self.lineWrapMode() == self.LineWrapMode.WidgetWidth:
            self.setFixedHeight(self.expanded_height())

    def expanded_height(self):
        document = QTextDocument()
        document.setDefaultFont(self.font())
        document.setPlainText(self.text())
        document.setTextWidth(max(80, self.width() - 24))
        return max(168, int(document.size().height()) + 16)

    def update_vertical_alignment(self):
        if self.lineWrapMode() == self.LineWrapMode.NoWrap:
            self.document().setDocumentMargin(0)
            gap = max(0, self.height() - self.fontMetrics().lineSpacing() - 4)
            self.setViewportMargins(0, gap // 2, 0, gap - gap // 2)
        else:
            self.document().setDocumentMargin(4)
            self.setViewportMargins(0, 3, 0, 3)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange):
            self.update_vertical_alignment()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_vertical_alignment()
        if (event.size().width() != event.oldSize().width() and
                self.lineWrapMode() == self.LineWrapMode.WidgetWidth):
            self.setFixedHeight(self.expanded_height())

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.window().description_toggle.setChecked(True)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.window().description_toggle.isChecked():
            self.window().description_toggle.setChecked(False)
            return
        super().keyPressEvent(event)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = settings()
        set_language(QApplication.instance(), self.cfg["language"])
        self.setLocale(QLocale(self.cfg["language"]))
        try:self.model_profiles=json.loads((DATA/"model-settings.json").read_text(encoding="utf-8"))
        except (OSError,ValueError):self.model_profiles={}
        if not isinstance(self.model_profiles,dict):self.model_profiles={}
        self.setWindowTitle("Local Text Narration")
        self.setMinimumSize(820, 620)
        available = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1160, available.width() - 40), min(800, available.height() - 40))
        self.move(available.center() - self.rect().center())
        self.tasks = []
        self.downloads = {}
        self.capture_busy = False
        self.last_error = ""
        self.request = 0
        self.active = None
        self.previewing = False
        self.generated = False
        self.audio_queue = []
        self.export_job = None
        self.playing_file = None
        self.paused = False
        self.worker = None
        self.loaded_model = None
        self.commands = []
        self.buffer = b""
        self.last_activity = time.monotonic()
        self.quitting = False
        self.clone_preparing = None
        self.clone_dialog = None
        self.preload_request = None
        self.player = StreamPlayer(self)
        self.player.set_volume(self.cfg["volume"] / 100)
        self.player.set_speed(self.cfg["speed"])
        self.player.set_pitch(self.cfg["pitch"])
        self.player.started.connect(self.playback_started)
        self.player.finished.connect(self.playback_finished)
        self.player.processed.connect(self.audio_processed)
        self.player.error.connect(self.playback_error)
        self.setWindowIcon(self.make_icon())
        self.playback_settings_timer = QTimer(self)
        self.playback_settings_timer.setSingleShot(True)
        self.playback_settings_timer.setInterval(250)
        self.playback_settings_timer.timeout.connect(self.save_settings)
        self.build_ui()
        if self.cfg["theme"] != "classic" or QApplication.instance().property("appearanceTheme") not in (None, "classic"):
            self.apply_theme()
        else:
            self.update_caption()
        for control in self.findChildren(QWidget):
            if control.toolTip():
                control.setToolTip(tr(textwrap.fill(control.toolTip(), width=68)))
        self.build_tray()
        self.refresh_catalog()
        self.hotkey_filter = HotkeyFilter(self.capture)
        QApplication.instance().installNativeEventFilter(self.hotkey_filter)
        self.hotkey_registered = False
        self.register_hotkey(self.cfg["hotkey"])
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.idle_check)
        self.timer.start(1000)
        if self.cfg["preload"] and installed(self.cfg["model"]):
            QTimer.singleShot(300, self.preload)

    def make_icon(self, phase=None, state="idle"):
        pixmap = QPixmap(64, 64)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        theme = self.cfg["theme"]
        colors = THEMES[theme]
        radius = {"classic": 15, "alpine": 24, "forest": 9, "gold": 12, "calm": 27}[theme]
        top, bottom, ink = colors[10], colors[9], colors[11]
        if state == "error":
            top, bottom = {
                "classic": ("#D65E55", "#A82F35"), "alpine": ("#D98176", "#8B414F"),
                "forest": ("#BD785C", "#864B39"), "gold": ("#BA7549", "#874731"),
                "calm": ("#A94A3F", "#7B342E"),
            }[theme]
            ink = "#FFFFFF"
        elif state == "speaking":
            top, bottom = ("#347658", "#0F5132") if theme == "calm" else (colors[8], colors[7])
            ink = "#FFFFFF" if theme == "calm" else colors[12]
        gradient = QLinearGradient(0, 0, 64, 64)
        gradient.setColorAt(0, QColor(top))
        gradient.setColorAt(1, QColor(bottom))
        foreground = QColor(ink)
        painter.setBrush(gradient)
        painter.setPen(QPen(QColor(colors[10]), 1.5))
        painter.drawRoundedRect(1, 1, 62, 62, radius, radius)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(foreground)
        if state == "error":
            painter.drawRoundedRect(28, 12, 8, 27, 3, 3)
            painter.drawEllipse(28, 46, 8, 8)
        elif state == "speaking":
            painter.drawPolygon(QPolygon([QPoint(12, 25), QPoint(22, 25), QPoint(34, 15),
                                          QPoint(34, 49), QPoint(22, 39), QPoint(12, 39)]))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(foreground, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(29, 14, 24, 36, -65 * 16, 130 * 16)
        elif state == "paused":
            for x in (21, 35):
                painter.drawRoundedRect(x, 17, 8, 30, 2, 2)
        elif phase is None:
            for x, height in [(16, 14), (24, 30), (32, 42), (40, 26), (48, 14)]:
                painter.drawRoundedRect(x - 2, (64 - height) // 2, 4, height, 2, 2)
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(foreground, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(13, 13, 38, 38, -phase * 45 * 16, 250 * 16)
        painter.end()
        return QIcon(pixmap)

    def build_ui(self):
        shell = QWidget()
        shell.setObjectName("shell")
        self.setCentralWidget(shell)
        outer = QVBoxLayout(shell)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = QFrame()
        header.setObjectName("header")
        row = QHBoxLayout(header)
        row.setContentsMargins(20, 6, 20, 6)
        self.brand_icon = QLabel()
        self.brand_icon.setPixmap(self.windowIcon().pixmap(20, 20))
        row.addWidget(self.brand_icon)
        row.addWidget(label("Local Text Narration", "section"))
        row.addStretch()
        self.navigation = {}
        self.header_navigation = row
        self.nav_group = QWidget()
        self.nav_buttons = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.nav_group)
        self.nav_buttons.setContentsMargins(0, 0, 0, 0)
        self.nav_buttons.setSpacing(6)
        for index, text in ((0, "Чтение"), (3, "Настройки")):
            nav = button(text, lambda checked=False, i=index: self.navigate(i))
            nav.setObjectName("nav")
            nav.setMinimumWidth(96)
            nav.setCheckable(True)
            self.nav_buttons.addWidget(nav)
            self.navigation[index] = nav
        row.addWidget(self.nav_group)
        outer.addWidget(header)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.nav_rail = QFrame()
        self.nav_rail.setObjectName("navigationRail")
        self.rail_navigation = QVBoxLayout(self.nav_rail)
        self.rail_navigation.setContentsMargins(8, 14, 8, 10)
        self.rail_navigation.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.nav_rail.hide()
        body.addWidget(self.nav_rail)
        self.pages = QStackedWidget()
        body.addWidget(self.pages, 1)
        outer.addLayout(body, 1)
        self.build_reading()
        self.build_catalog()
        self.build_settings()
        self.build_reading_workspace()
        self.navigate(0)
        self.statusBar().showMessage(tr("Выделите текст в любом приложении и нажмите " + self.cfg["hotkey"]))

    def page(self, title, subtitle):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        layout.addWidget(label(title, "title"))
        layout.addWidget(label(subtitle, "subtitle"))
        self.pages.addWidget(page)
        return layout

    def build_reading_workspace(self):
        reading, library, voice, settings_page = [self.pages.widget(i) for i in range(4)]
        for widget in (reading, library, voice, settings_page):
            self.pages.removeWidget(widget)
        self.workspace = QMainWindow()
        self.workspace.setAutoFillBackground(False)
        self.workspace.setObjectName("readingWorkspace")
        self.workspace.setCentralWidget(reading)
        self.reading_content = reading
        reading.show()
        self.workspace.setDockOptions(QMainWindow.DockOption(0))
        self.workspace_toolbar = QToolBar(tr("Панель голоса"), reading)
        self.workspace_toolbar.setMovable(False)
        self.active_voice_row.addWidget(self.workspace_toolbar)
        self.model_picker = FieldComboBox()
        self.model_picker.setAccessibleName(tr("Модель озвучки"))
        self.model_picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.model_picker.setMinimumContentsLength(12)
        for key, value in CATALOG.items():
            if not value.get("hidden"):
                self.model_picker.addItem(tr(value["name"]),key)
                self.model_picker.setItemData(self.model_picker.count()-1,tr(value["description"]+" · "+value["size"]),Qt.ItemDataRole.ToolTipRole)
        self.model_picker.setCurrentIndex(self.model_picker.findData(self.cfg["model"]))
        self.model_picker.currentIndexChanged.connect(lambda: self.choose_model(self.model_picker.currentData()))
        model_card, model_layout = card()
        model_layout.setContentsMargins(16, 16, 16, 16)
        model_label = label("Модель озвучки", "section")
        model_label.setBuddy(self.model_picker)
        model_layout.addWidget(model_label)
        model_layout.addWidget(self.model_picker)
        self.voice_editor_container.insertWidget(0, model_card)
        self._workspace_ready = False
        self.panel_timer = QTimer(self)
        self.panel_timer.setSingleShot(True)
        self.panel_timer.timeout.connect(lambda: self.save_workspace())
        self.voice_dock = QDockWidget(tr("Панель голоса"), self.workspace)
        self.library_dock = QDockWidget(tr("Голоса и модели"), self.workspace)
        # One scrolling editor owns all related controls; legacy library routes target it.
        self.own_voice_section = self.library_tabs.widget(0)
        self.library_tabs.removeTab(0)
        self.clone_list.setMaximumHeight(180)
        self.model_management=QWidget()
        model_management_layout=QVBoxLayout(self.model_management)
        model_management_layout.setContentsMargins(0,0,0,0)
        for info, *_ in self.catalog_rows.values():
            model_management_layout.addWidget(info.parentWidget())
        self.model_details_toggle = button("Файлы моделей и источники", lambda: None)
        self.model_details_toggle.setCheckable(True)
        self.model_details_toggle.setToolTip(tr("Состояние установки, размер, лицензия, скачивание и удаление выбранной модели."))
        self.model_details_toggle.toggled.connect(lambda expanded: self.reveal(self.model_management, expanded))
        self.model_management.hide()
        self.model_settings_layout.insertWidget(0, self.model_details_toggle)
        self.model_settings_layout.insertWidget(1, self.model_management)
        self.own_voice_toggle=button("Мои записи для этой модели",lambda:None)
        self.own_voice_toggle.setCheckable(True)
        self.own_voice_toggle.setToolTip(tr("Выбрать, переименовать, изменить образец или удалить собственный голос. Записи других моделей здесь не показываются."))
        self.own_voice_toggle.toggled.connect(lambda expanded: self.reveal(self.own_voice_section, expanded))
        self.own_voice_section.hide()
        self.voice_editor_container.insertWidget(self.voice_editor_container.count()-1,self.own_voice_toggle)
        self.voice_editor_container.insertWidget(self.voice_editor_container.count()-1,self.own_voice_section)
        self.library_tabs.hide()
        for dock, widget, name in ((self.voice_dock, voice, "voicePanel"), (self.library_dock, library, "libraryPanel")):
            widget.layout().itemAt(0).widget().hide()
            widget.layout().itemAt(1).widget().hide()
            widget.layout().setContentsMargins(12, 12, 12, 12)
            dock.setObjectName(name)
            dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
            dock.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea)
            dock.setWidget(widget)
            self.workspace.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
            if dock is self.voice_dock:
                dock.setWindowTitle(tr("Панель голоса"))
                header = QFrame()
                header.setObjectName("voiceHeader")
                bar = QHBoxLayout(header)
                bar.setContentsMargins(16, 5, 12, 5)
                bar.addWidget(label("Панель голоса", "section"), 1)
                collapse = button("Свернуть", lambda: self.set_voice_panel(False))
                collapse.setObjectName("panelDisclosure")
                collapse.setAccessibleName(tr("Свернуть панель голоса"))
                bar.addWidget(collapse)
                dock.setTitleBarWidget(header)
                self.voice_toggle = QAction(tr("Настроить голос"), self)
                self.voice_toggle.setCheckable(True)
                self.voice_toggle.setToolTip(tr("Открыть или свернуть панель голоса"))
                self.voice_toggle.triggered.connect(self.set_voice_panel)
                self.workspace_toolbar.addAction(self.voice_toggle)
            dock.toggleViewAction().setToolTip(tr("Открыть или скрыть панель. Черновик сохраняется при закрытии."))
            dock.visibilityChanged.connect(self.panel_visibility_changed)
            dock.dockLocationChanged.connect(self.schedule_workspace_save)
        self.voice_dock.hide()
        self.library_dock.hide()
        self.pages.addWidget(self.workspace)
        self.pages.addWidget(settings_page)
        try:
            saved = json.loads((DATA / "workspace.json").read_text(encoding="utf-8"))
            if isinstance(saved.get("state"), str) and len(saved["state"]) < 32000:
                if self.workspace.restoreState(QByteArray.fromBase64(saved["state"].encode()), 1):
                    self.voice_dock.setProperty("sized", True)
                    self.library_dock.setProperty("sized", True)
        except (OSError, ValueError, AttributeError):
            pass
        if self.workspace.dockWidgetArea(self.voice_dock) != Qt.DockWidgetArea.RightDockWidgetArea:
            visible = not self.voice_dock.isHidden()
            self.workspace.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.voice_dock)
            self.voice_dock.setVisible(visible)
            self.voice_dock.setProperty("sized", False)
        self._workspace_ready = True
        self.reading_content.installEventFilter(self)
        self.voice_toggle.setChecked(not self.voice_dock.isHidden())
        self.workspace.removeDockWidget(self.library_dock)
        self.library_dock.hide()
        self.update_reading_panels()

    def transition(self, area, change, duration=145, easing=QEasingCurve.Type.OutCubic):
        if not area.isVisible() or not motion_enabled():
            change()
            return
        frame = area.grab()
        prior = getattr(area, "_cover", None)
        if prior:
            prior.hide()
            prior.deleteLater()
        cover = TransitionCover(area, frame)
        area._cover = cover
        cover.show()
        cover.raise_()
        change()
        cover.raise_()
        animation = QVariantAnimation(cover)
        animation.setStartValue(1.0)
        animation.setEndValue(0.0)
        animation.setDuration(duration)
        animation.setEasingCurve(easing)
        animation.valueChanged.connect(cover.fade)

        def finish():
            if area._cover is cover:
                area._cover = None
                cover.hide()
                cover.deleteLater()

        animation.finished.connect(finish)
        animation.start()

    def reveal(self, widget, expanded):
        self.transition(widget.parentWidget(), lambda: widget.setVisible(expanded))

    def set_voice_panel(self, expanded):
        dock = self.voice_dock
        self.voice_toggle.setChecked(expanded)
        if expanded == (not dock.isHidden()):
            return

        def change():
            if not expanded:
                focus = QApplication.focusWidget()
                if focus and dock.isAncestorOf(focus):
                    self.workspace_toolbar.widgetForAction(self.voice_toggle).setFocus()
            dock.setVisible(expanded)
            if expanded:
                dock.raise_()

        self.transition(self.workspace, change, 160)

    def set_description_expanded(self, expanded):
        field = self.voice_description

        def change():
            field.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded if expanded else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            field.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth if expanded else QPlainTextEdit.LineWrapMode.NoWrap)
            self.description_toggle.setText(tr("Свернуть описание" if expanded else "Развернуть описание"))
            field.setFixedHeight(field.expanded_height() if expanded else 40)
            field.update_vertical_alignment()

        self.transition(self.voice_scroll.viewport(), change)

    def schedule_workspace_save(self, *_):
        if self._workspace_ready and self.isVisible() and self.pages.currentIndex() == 0:
            self.panel_timer.start(250)

    def panel_visibility_changed(self, visible):
        dock = self.sender()
        if not isinstance(dock,QDockWidget): return
        if self._workspace_ready:
            self.voice_toggle.setChecked(not self.voice_dock.isHidden())
            self.update_reading_panels()
        if self._workspace_ready and visible and not dock.property("sized"):
            self.workspace.resizeDocks([dock], [395], Qt.Orientation.Horizontal)
            dock.setProperty("sized", True)
        self.schedule_workspace_save()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "reading_content"):
            self.update_reading_panels()
            self.update_theme_layout()

    def eventFilter(self, source, event):
        if (source is getattr(self, "reading_content", None) and
                event.type() == QEvent.Type.Resize and not getattr(self, "_reading_layout_pending", False)):
            self._reading_layout_pending = True
            QTimer.singleShot(0, self.update_reading_panels)
        return super().eventFilter(source, event)

    def update_reading_panels(self):
        self._reading_layout_pending = False
        dock_open = not self.voice_dock.isHidden()
        narrow_window = self.width() < 1080
        narrow_controls = dock_open and (narrow_window or self.reading_content.width() < 565)
        direction = QBoxLayout.Direction.TopToBottom if narrow_controls else QBoxLayout.Direction.LeftToRight
        if self.transport_heading.direction() != direction:
            for layout in (self.transport_heading, self.transport_controls, self.queue_actions):
                layout.setDirection(direction)
            self.reading_content.setProperty("compact", narrow_controls)
            self.reading_content.style().unpolish(self.reading_content)
            self.reading_content.style().polish(self.reading_content)
        margin = 12 if narrow_controls else 16 if narrow_window else 30 if self.cfg["theme"] == "calm" else 24
        self.reading_content.layout().setContentsMargins(margin, 8, margin, 8)
        forest_grid = self.cfg["theme"] == "forest" and not narrow_window and not dock_open
        self.editor_body.setDirection(QBoxLayout.Direction.LeftToRight if forest_grid else QBoxLayout.Direction.TopToBottom)
        self.queue_card.setMaximumWidth(290 if forest_grid else 16777215)
        self.queue_card.layout().setAlignment(Qt.AlignmentFlag.AlignTop if forest_grid else Qt.AlignmentFlag(0))
        self.mode_label.setVisible(not dock_open or narrow_controls)
        self.current_text.setVisible(bool(self.active) and bool(self.current_text.full_text))

    def save_workspace(self):
        if getattr(self, "_workspace_ready", False):
            atomic_json(DATA / "workspace.json", dict(state=bytes(self.workspace.saveState(1).toBase64()).decode("ascii")))

    def build_reading(self):
        outer = self.page("Чтение", "")
        outer.parentWidget().setObjectName("readingPage")
        outer.itemAt(1).widget().hide()
        outer.setSpacing(8)
        outer.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        scroll = InsetScrollArea()
        scroll.setMinimumHeight(155)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.reading_cards = layout
        self.shortcut_hint = ElidedLabel()
        self.shortcut_hint.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        heading = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        heading.addWidget(outer.takeAt(0).widget())
        heading.addWidget(self.shortcut_hint, 1)
        outer.insertLayout(0, heading)
        self.setup_card, setup = card()
        self.setup_message = label("", "section")
        self.setup_button = button("Скачать модель", self.resolve_reading_setup, True)
        setup.addWidget(self.setup_message)
        setup.addWidget(self.setup_button)
        layout.addWidget(self.setup_card)
        tools = QHBoxLayout()
        self.voice_card, active_layout = card()
        active_card = self.voice_card
        active_layout.setContentsMargins(10, 4, 10, 4)
        self.active_voice = ElidedLabel()
        self.active_voice.setObjectName("section")
        self.active_voice_detail = ElidedLabel()
        active_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        active_names = QVBoxLayout()
        active_names.setSpacing(5)
        active_names.addWidget(self.active_voice)
        active_names.addWidget(self.active_voice_detail)
        active_row.addLayout(active_names, 1)
        self.active_voice_row = active_row
        active_layout.addLayout(active_row)
        layout.addWidget(active_card)
        self.voice = FieldComboBox()
        self.voice.setAccessibleName(tr("Голос озвучки"))
        for name in VOICES:
            self.voice.addItem(tr(name), name)
        self.voice.setCurrentText(self.cfg["voice"])
        self.voice.currentTextChanged.connect(self.change_voice)
        self.mode_label = label("Новый фрагмент")
        tools.addWidget(self.mode_label)
        self.mode = FieldComboBox()
        self.mode.setAccessibleName(tr("Поведение нового фрагмента"))
        self.mode.setToolTip(tr("Выберите, что делать при получении нового фрагмента во время чтения."))
        self.mode.addItem(tr("Заменить текущий"), "replace")
        self.mode.addItem(tr("В очередь"), "queue")
        self.mode.setCurrentIndex(0 if self.cfg["mode"] == "replace" else 1)
        self.mode.currentIndexChanged.connect(lambda: self.update_setting("mode", self.mode.currentData()))
        tools.addWidget(self.mode)
        editor_card, editor_layout = card()
        editor_layout.setContentsMargins(12, 8, 12, 8)
        editor_layout.setSpacing(6)
        editor_heading = QHBoxLayout()
        editor_heading.addWidget(label("Текст для чтения", "section"), 1)
        editor_heading.addWidget(button("Пример", lambda: self.editor.setPlainText(SAMPLE)))
        editor_layout.addLayout(editor_heading)
        self.editor = QPlainTextEdit()
        self.editor.setMinimumHeight(48)
        self.editor.setAccessibleName(tr("Текст для озвучки"))
        self.editor.setPlaceholderText(tr("Вставьте текст…\n\nРусский и English могут встречаться в одном фрагменте."))
        self.editor.setTabChangesFocus(True)
        editor_layout.addWidget(self.editor, 1)
        self.editor_card = editor_card
        self.editor_body = QBoxLayout(QBoxLayout.Direction.TopToBottom)
        self.editor_body.setContentsMargins(0, 0, 0, 0)
        self.editor_body.setSpacing(8)
        self.editor_body.addWidget(editor_card, 1)
        layout.addLayout(self.editor_body, 1)
        queue_card, queue_layout = card()
        self.queue_card = queue_card
        self.queue_title = label("Очередь", "section")
        queue_layout.addWidget(self.queue_title)
        self.queue_hint = label("Новые фрагменты появятся здесь\nв режиме очереди.", "muted")
        queue_layout.addWidget(self.queue_hint)
        self.queue_list = QListWidget()
        self.queue_list.setAccessibleName(tr("Ожидающие фрагменты"))
        queue_layout.addWidget(self.queue_list, 1)
        queue_actions = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.queue_actions = queue_actions
        self.resume_queue_button = button("Продолжить очередь", self.next_queued)
        self.resume_queue_button.hide()
        queue_actions.addWidget(self.resume_queue_button)
        self.remove_queue_button = button("Удалить выбранный", self.remove_queued)
        self.clear_queue_button = button("Очистить очередь", self.clear_queue)
        queue_actions.addWidget(self.remove_queue_button)
        queue_actions.addWidget(self.clear_queue_button)
        queue_actions.addStretch()
        queue_layout.addLayout(queue_actions)
        self.queue_list.setMaximumHeight(120)
        self.queue_list.currentRowChanged.connect(lambda row: self.remove_queue_button.setVisible(row >= 0))
        self.editor_body.addWidget(queue_card)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        transport, tl = card()
        self.reading_transport = transport
        transport.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        tl.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        tl.setContentsMargins(12, 10, 12, 10)
        tl.setSpacing(6)
        tl.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.state = ElidedLabel()
        self.state.localized = True
        self.state.setObjectName("section")
        self.state.setText("Готово к чтению")
        self.notice = label("")
        self.notice.hide()
        self.recovery = button("Открыть журналы", self.recover_feedback)
        self.recovery.hide()
        self.feedback_error = QHBoxLayout()
        self.feedback_error.addWidget(self.notice, 1)
        self.feedback_error.addWidget(self.recovery)
        tl.addLayout(self.feedback_error)
        self.current_text = ElidedLabel()
        transport_heading = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.transport_heading = transport_heading
        transport_heading.addWidget(self.state)
        self.read_button = button("Озвучить", self.read_editor, True)
        self.export_button=button("Сохранить WAV…",self.export_editor)
        self.export_button.setToolTip(tr("Отдельно создаёт аудиофайл из текста в редакторе, без воспроизведения. Использует применённый голос, подачу, скорость и тональность; результат новой генерации может отличаться от прошлого чтения."))
        self.export_button.setAccessibleName(tr("Сохранить озвучку текста в аудиофайл"))
        tl.addLayout(transport_heading)
        tl.addWidget(self.current_text)
        self.result_detail = ElidedLabel()
        self.result_detail.hide()
        tl.addWidget(self.result_detail)
        row = QHBoxLayout()
        self.pause_button = button("Пауза", self.toggle_pause)
        self.stop_button = button("Остановить", self.stop)
        playback_actions = QHBoxLayout()
        playback_actions.addWidget(self.pause_button)
        playback_actions.addWidget(self.stop_button)
        transport_heading.addLayout(playback_actions)
        primary_actions = QHBoxLayout()
        primary_actions.addWidget(self.read_button)
        primary_actions.addWidget(self.export_button)
        transport_heading.addLayout(primary_actions)
        row.addWidget(label("Скорость"))
        self.speed = QDoubleSpinBox()
        self.speed.setRange(.5, 2)
        self.speed.setSingleStep(.1)
        self.speed.setSuffix("×")
        self.speed.setValue(self.cfg["speed"])
        self.speed.setAccessibleName(tr("Скорость воспроизведения"))
        self.speed.valueChanged.connect(self.change_speed)
        row.addWidget(self.speed)
        row.addWidget(label("Громкость"))
        self.volume = VolumeSlider()
        self.volume.setRange(0, 100)
        self.volume.setValue(self.cfg["volume"])
        self.volume.setAccessibleName(tr("Громкость"))
        self.volume.valueChanged.connect(self.change_volume)
        self.volume.setMinimumWidth(56)
        row.addWidget(self.volume, 1)
        self.operation_progress = QProgressBar()
        self.operation_progress.setRange(0, 1)
        self.operation_progress.setValue(0)
        self.operation_progress.setTextVisible(False)
        self.operation_progress.setFixedHeight(20)
        self.operation_progress.setAccessibleName(tr("Прогресс подготовки озвучки"))
        self.progress_detail = ElidedLabel()
        self.progress_detail.localized = True
        self.progress_detail.setText("Нет активной обработки")
        progress_row = QHBoxLayout()
        progress_row.addWidget(self.operation_progress, 1)
        progress_row.addWidget(self.progress_detail, 1)
        tl.addLayout(progress_row)
        self.transport_controls = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.transport_controls.addLayout(row)
        self.transport_controls.addLayout(tools)
        tl.addLayout(self.transport_controls)
        outer.addWidget(transport)

    def build_catalog(self):
        page_layout = self.page("Найдите свой голос", "Открытые модели · русский и английский · локальная озвучка")
        self.library_tabs = QTabWidget()
        page_layout.addWidget(self.library_tabs)
        own_page = QWidget()
        own_layout = QVBoxLayout(own_page)
        own_layout.setContentsMargins(8, 8, 8, 8)
        own_layout.addWidget(label("Ваши голоса", "section"))
        own_layout.addWidget(label("Загрузите запись или запишите голос с микрофона. Подготовка выполняется один раз, затем голос доступен для чтения по горячей клавише.", "muted"))
        add_voice = button("Добавить голос", self.open_voice_dialog, True)
        add_voice.setToolTip(tr("Открывает два шага: запись или аудиофайл, затем точный текст и разовая подготовка голоса."))
        own_layout.addWidget(add_voice)
        self.clone_list = QListWidget()
        self.clone_list.setAccessibleName(tr("Мои подготовленные голоса"))
        self.clone_list.setToolTip(tr("Выберите образец и нажмите «Использовать» с указанным движком. Голос станет активным для нового чтения. Переключение движка здесь выполняется явно."))
        own_layout.addWidget(self.clone_list, 1)
        self.clone_empty = label("Голосов пока нет. Для первого образца лучше записать 8–12 секунд чистой речи одного человека.", "muted")
        self.clone_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout = QVBoxLayout(self.clone_list.viewport())
        empty_layout.setContentsMargins(32, 24, 32, 24)
        empty_layout.addWidget(self.clone_empty)
        row = QGridLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setColumnStretch(0, 1)
        row.setColumnStretch(1, 1)
        for index, (title, callback, tooltip) in enumerate((
                ("Использовать", self.use_selected_clone, "Выбирает голос для горячей клавиши и заранее загружает его движок."),
                ("Слушать образец", self.listen_selected_clone, "Проигрывает сохранённый эталон, заменяя текущее чтение."),
                ("Изменить…", self.edit_selected_voice, "Название, образец и расшифровка. Старый голос сохраняется до успешной подготовки нового."),
                ("Удалить голос", self.delete_selected_clone, "После подтверждения удаляет голос, его образец и признаки. Исходный импортированный файл не изменяется."))):
            control = button(title, callback, title == "Использовать")
            if title == "Использовать":
                self.use_clone_button = control
            control.setToolTip(tr(tooltip))
            row.addWidget(control, index // 2, index % 2)
        self.clone_actions = QWidget()
        self.clone_actions.setLayout(row)
        own_layout.addWidget(self.clone_actions)
        refine_row=QVBoxLayout()
        refine_row.setContentsMargins(0, 0, 0, 0)
        self.refine_voice_button=button("Добавить запись для уточнения…",self.refine_selected_voice)
        self.refine_voice_button.setToolTip(tr("Qwen Base и XTTS: добавьте другой чистый фрагмент того же человека. До восьми образцов. Пересчитываются признаки, веса модели не обучаются. Предыдущую версию можно вернуть."))
        self.rollback_voice_button=button("Вернуть предыдущую версию",self.rollback_voice)
        self.rollback_voice_button.setToolTip(tr("Возвращает голос и связанные пресеты к версии до последнего уточнения."))
        refine_row.addWidget(self.refine_voice_button);refine_row.addWidget(self.rollback_voice_button)
        self.refine_actions=QWidget();self.refine_actions.setLayout(refine_row);own_layout.addWidget(self.refine_actions)
        self.clone_list.currentRowChanged.connect(self.clone_selection_changed)
        self.asr_shortcut = button("Скачать распознавание образца · Whisper large-v3", lambda: (self.library_tabs.setCurrentIndex(1), self.download("asr")))
        self.asr_shortcut.setToolTip(tr("Дополнительная модель для локальной расшифровки записи. Можно вместо неё вписать текст вручную."))
        own_layout.addWidget(self.asr_shortcut)
        self.library_tabs.addTab(own_page, tr("Мои голоса"))
        model_page = QWidget()
        model_layout = QVBoxLayout(model_page)
        self.library_tabs.addTab(model_page, tr("Модели"))
        preset_page = QWidget()
        preset_layout = QVBoxLayout(preset_page)
        preset_layout.addWidget(label("Сохранённые пресеты", "section"))
        preset_layout.addWidget(label("Пресет хранит голос и подачу для конкретного движка. Выбор строки ничего не меняет. Открытие явно выбирает указанный движок; параметры включаются кнопкой «Применить голос».", "muted"))
        self.preset_list = QListWidget()
        self.preset_list.setAccessibleName(tr("Библиотека пресетов"))
        preset_layout.addWidget(self.preset_list, 1)
        self.open_preset_button = button("Открыть пресет в редакторе", self.open_library_preset, True)
        preset_layout.addWidget(self.open_preset_button)
        self.library_tabs.addTab(preset_page, tr("Пресеты"))
        scroll = InsetScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        scroll.setWidget(content)
        model_layout.addWidget(scroll)
        layout.addWidget(label("Qwen CustomVoice: 9 голосов. VoiceDesign: голос по описанию. Общий Qwen Base (4.5 ГБ) сохраняет одного диктора и скачивается автоматически.\nOmniVoice закрепляет голос по выбранным атрибутам. Первая подготовка нового голоса занимает больше времени.", "muted"))
        layout.addWidget(button("Открыть библиотеку Hugging Face", lambda: QDesktopServices.openUrl(QUrl("https://huggingface.co/models?pipeline_tag=text-to-speech&language=ru"))))
        self.catalog_rows = {}
        for key, model in CATALOG.items():
            if model.get("hidden") and key != "asr":
                continue
            frame, cl = card()
            cl.addWidget(label(model["name"], "section"))
            cl.addWidget(label(model["description"] + " · " + model["size"], "muted"))
            if model.get("license"):
                cl.addWidget(label("Лицензия: " + model["license"] + (" · Built with Fish Audio · для личного/исследовательского использования" if key == "fish2" else " · некоммерческая модель" if key == "xtts2" else ""), "muted"))
            info = label("Hugging Face · " + model["repo"], "muted")
            cl.addWidget(info)
            progress = QProgressBar()
            progress.setAccessibleName(tr("Прогресс скачивания " + model["name"]))
            progress.hide()
            cl.addWidget(progress)
            row = QGridLayout()
            download = button("Скачать", lambda checked=False, k=key: self.download(k), True)
            choose = button("Использовать", lambda checked=False, k=key: self.choose_model(k))
            if key == "asr":
                choose.hide()
            delete = button("Удалить", lambda checked=False, k=key: self.delete_model(k))
            row.addWidget(download, 0, 0)
            row.addWidget(choose, 0, 1)
            row.addWidget(delete, 1, 0)
            row.addWidget(button("Источник", lambda checked=False, repo=model["repo"]: QDesktopServices.openUrl(QUrl("https://huggingface.co/" + repo))), 1, 1)
            cl.addLayout(row)
            layout.addWidget(frame)
            self.catalog_rows[key] = (info, progress, download, choose, delete)
        frame, fl = card()
        fl.addWidget(label("Прослушать голос", "section"))
        self.preview_voice = FieldComboBox()
        self.preview_voice.setAccessibleName(tr("Голос для прослушивания"))
        for name, description in VOICES.items():
            self.preview_voice.addItem(f"{name} — {tr(description)}", name)
        self.preview_voice.setCurrentIndex(max(0,self.preview_voice.findData(self.cfg["voice"])))
        fl.addWidget(self.preview_voice)
        fl.addWidget(label("Пример на русском с английскими вставками. Прослушивание заменяет текущее чтение.", "muted"))
        fl.addWidget(button("Прослушать выбранный голос", self.preview, True))
        layout.addWidget(frame)
        layout.addStretch()
        self.refresh_clones()

    def open_voice_dialog(self):
        self.clone_dialog = VoiceDialog(self)
        index=self.clone_dialog.engine.findData(self.cfg["model"])
        if index >= 0:self.clone_dialog.engine.setCurrentIndex(index)
        self.clone_dialog.open()

    def refresh_clones(self):
        profiles = [p for p in cloned_voices() if p["engine"] == self.cfg["model"]]
        selected = self.selected_clone()
        if selected not in {p["id"] for p in profiles}: selected = self.cfg["clone_voice"]
        self.clone_list.clear()
        for profile in profiles:
            item = QListWidgetItem(tr(profile["name"] if profile.get("base_name") else profile["name"] + " · " + CATALOG[profile["engine"]]["name"]))
            item.setData(Qt.ItemDataRole.UserRole, profile["id"])
            count=1+len(profile.get("samples",[]))
            if count>1:item.setText(tr(item.text()+f" · {count} образцов"))
            item.setToolTip(tr(f'Готовый голос · {count} образцов · {profile["duration"]+sum(s["duration"] for s in profile.get("samples",[])):.1f} с. Признаки сохранены.'))
            self.clone_list.addItem(item)
            if profile["id"] == selected:
                self.clone_list.setCurrentItem(item)
        self.clone_empty.setVisible(self.clone_list.count() == 0)
        self.clone_actions.setVisible(self.clone_list.count() > 0)
        self.clone_actions.setEnabled(self.clone_list.currentRow() >= 0)
        self.refine_actions.setVisible(self.clone_list.count()>0)
        self.clone_selection_changed(self.clone_list.currentRow())
        self.refresh_voice_choices()

    def refresh_voice_choices(self):
        saved = "clone:" + self.cfg["clone_voice"] if self.cfg["clone_voice"] else self.cfg["voice"]
        selected = self.voice.currentData() if getattr(self, "voice_model", None) == self.cfg["model"] else saved
        self.voice_model = self.cfg["model"]
        self.voice.blockSignals(True)
        self.voice.clear()
        kind = CATALOG[self.cfg["model"]].get("kind", "custom")
        if kind in ("custom", "external"):
            for name, description in model_voices(self.cfg["model"]).items():
                self.voice.addItem(tr(name + " · " + description), name)
                self.voice.setItemData(self.voice.count() - 1, tr(description), Qt.ItemDataRole.ToolTipRole)
        elif kind == "omni":
            self.voice.addItem(tr("Создать голос по атрибутам"), "generated")
            if not self.cfg["clone_voice"] and not str(selected).startswith("clone:"):
                selected = "generated"
        profiles = [p for p in cloned_voices() if p["engine"] == self.cfg["model"]]
        for profile in profiles:
            self.voice.addItem(tr(profile["name"] + " · мой голос"), "clone:" + profile["id"])
            self.voice.setItemData(self.voice.count() - 1, tr(profile["name"]), Qt.ItemDataRole.ToolTipRole)
        self.voice.setCurrentIndex(max(0, self.voice.findData(selected)))
        self.voice.setEnabled(self.voice.count() > 0)
        self.voice.blockSignals(False)

    def selected_clone(self):
        item = self.clone_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def clone_selection_changed(self, index):
        self.clone_actions.setEnabled(index >= 0)
        self.refine_voice_button.setEnabled(False)
        self.rollback_voice_button.setVisible(False)
        if index >= 0:
            try:
                profile = clone_profile(self.selected_clone())
                self.refine_voice_button.setEnabled(profile["engine"] in ("qwen-base","xtts2") and len(profile.get("samples",[]))<7)
                self.rollback_voice_button.setVisible(bool(profile.get("previous_version")))
                self.use_clone_button.setText(tr("Выбрать голос"))
            except (ValueError, OSError):
                self.use_clone_button.setText(tr("Использовать"))

    def refresh_presets_library(self):
        selected = self.preset_list.currentItem()
        selected = selected.data(Qt.ItemDataRole.UserRole) if selected else None
        self.preset_list.clear()
        for key, value in self.available_presets().items():
            engine = value.get("model", "qwen-design")
            name = value["name"] if key.startswith("user:") else tr(value["name"])
            item = QListWidgetItem(name + " · " + tr(CATALOG[engine]["name"]))
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.preset_list.addItem(item)
            if key == selected:
                self.preset_list.setCurrentItem(item)

    def open_library_preset(self):
        item = self.preset_list.currentItem()
        if not item:
            self.inform("Выберите пресет в списке.", True)
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        preset = self.available_presets().get(key)
        if not preset:
            self.refresh_presets_library()
            return
        engine = preset.get("model", "qwen-design")
        if not installed(engine):
            self.open_models()
            self.inform("Для пресета скачайте " + CATALOG[engine]["name"], True)
            return
        if engine != self.cfg["model"]:
            self.choose_model(engine)
        self.navigate(2)
        self.character_preset.blockSignals(True)
        self.character_preset.setCurrentIndex(self.character_preset.findData(key))
        self.character_preset.blockSignals(False)
        self.apply_character_preset()
        self.character_preset.setFocus()

    def use_selected_clone(self):
        if self.selected_clone():
            self.activate_clone(self.selected_clone())
        else:
            self.inform("Выберите голос в списке.")

    def activate_clone(self, identity, keep_worker=False):
        try:
            profile = clone_profile(identity)
        except ValueError as exc:
            self.inform(str(exc), True)
            self.refresh_clones()
            return False
        self.stop(advance=False)
        if not keep_worker and self.worker and self.worker.property("engine") != "qwen":
            process, self.worker = self.worker, None
            process.kill()
            self.commands.clear()
            self.loaded_model = None
        self.cfg.update(model=profile["engine"], clone_voice=identity, voice_preset="custom")
        bank=model_voices(profile["engine"])
        if bank and self.cfg["voice"] not in bank:self.cfg["voice"]=next(iter(bank))
        self.voice_model = None
        self.persist()
        self.shortcut_hint.setText(tr(self.cfg["hotkey"] + " · " + profile["name"]))
        self.refresh_catalog()
        self.navigate(0)
        self.inform("Выбран голос «" + profile["name"] + "». Озвучить выделение: " + self.cfg["hotkey"])
        if not keep_worker:
            self.preload()
        else:
            self.state.setText("Голос готов к чтению")
        return True

    def prepare_clone(self, dialog):
        self.stop(advance=False)
        self.commands.clear()
        self.request += 1
        self.clone_preparing = (self.request, dialog)
        self.begin_operation("Подготовка голосового образца…")
        identity, engine = dialog.pending_variants.pop(0) if getattr(dialog,"pending_variants",None) else (dialog.identity,dialog.engine.currentData())
        self.send(dict(type="prepare_clone", id=self.request, model=engine, clone_voice=identity))

    def edit_selected_voice(self):
        identity = self.selected_clone()
        if not identity:
            self.inform("Выберите свой голос.",True)
            return
        profile = clone_profile(identity)
        dialog = VoiceDialog(self)
        dialog.edit_identity = identity
        dialog.name.setText(profile.get("base_name",profile["name"]))
        dialog.engine.clear()
        dialog.engine.addItem(tr(CATALOG[profile["engine"]]["name"]),profile["engine"])
        if profile["engine"] in ("qwen-base","omni") and not profile.get("samples"):
            dialog.engine.addItem(tr("Обработать обоими · Qwen + OmniVoice"),"both")
        if not profile.get("samples"):dialog.engine.addItem(tr("Все установленные движки · одна запись"),"all")
        dialog.transcript.setPlainText(profile["transcript"])
        shutil.copy2(clone_folder(identity)/"reference.wav",dialog.folder/"reference.wav")
        dialog.editing_samples=profile.get("samples",[])
        dialog.editing_family=profile.get("family_id")
        for sample in dialog.editing_samples:shutil.copy2(clone_folder(identity)/sample["file"],dialog.folder/sample["file"])
        if (clone_folder(identity)/"recording.wav").is_file():
            shutil.copy2(clone_folder(identity)/"recording.wav",dialog.folder/"recording.wav")
        dialog.info = dict(duration=profile["duration"])
        dialog.set_stage(1)
        self.clone_dialog = dialog
        dialog.open()

    def finish_voice_edit(self, dialog):
        old = getattr(dialog,"edit_identity",None)
        if not old:
            return
        engine = clone_profile(old)["engine"]
        new = next(i for i,e in dialog.variants if e==engine)
        clone_profile(new)  # Do not retire the working version unless its replacement is valid.
        keep_previous=getattr(dialog,"append_identity",None) or getattr(dialog,"editing_family",None)
        if keep_previous:
            previous=clone_profile(old)
            previous.update(archived=True,family_id=previous.get("family_id",old))
            atomic_json(clone_folder(old)/"profile.json",previous)
        presets = user_presets()
        for preset in presets.values():
            if preset.get("clone_voice") == old: preset["clone_voice"] = new
        atomic_json(DATA/"presets.json",presets)
        if self.cfg["clone_voice"] == old: self.cfg["clone_voice"] = new
        for value in self.model_profiles.values():
            if isinstance(value,dict) and value.get("clone_voice")==old:value["clone_voice"]=new
        if not keep_previous:shutil.rmtree(clone_folder(old))

    def refine_selected_voice(self):
        identity=self.selected_clone()
        if not identity:return
        profile=clone_profile(identity)
        if profile["engine"] not in ("qwen-base","xtts2") or len(profile.get("samples",[]))>=7:
            self.inform("Для уточнения нужны Qwen Base или XTTS; максимум восемь образцов.",True);return
        dialog=VoiceDialog(self);dialog.append_identity=identity;dialog.edit_identity=identity
        dialog.setWindowTitle(tr("Уточнить существующий голос"))
        dialog.name.setText(profile.get("base_name",profile["name"]))
        dialog.engine.clear();dialog.engine.addItem(tr(CATALOG[profile["engine"]]["name"]),profile["engine"])
        dialog.prepare_button.setText(tr("Добавить запись и уточнить голос"))
        dialog.status.setText(tr(f'В голосе уже {1+len(profile.get("samples",[]))} образцов. Запишите новый текст тем же обычным голосом. Основная запись сохранится; это уточнение признаков, не обучение весов.'))
        dialog.refresh();self.clone_dialog=dialog;dialog.open()

    def rollback_voice(self):
        identity=self.selected_clone()
        if not identity:return
        current=clone_profile(identity);previous=current.get("previous_version")
        if not previous:return
        old=clone_profile(previous)
        if old["engine"]!=current["engine"] or old.get("family_id",previous)!=current.get("family_id",identity):self.inform("Предыдущая версия несовместима.",True);return
        self.stop(advance=False)
        old["archived"]=False;atomic_json(clone_folder(previous)/"profile.json",old)
        current["archived"]=True;atomic_json(clone_folder(identity)/"profile.json",current)
        presets=user_presets()
        for value in presets.values():
            if value.get("clone_voice")==identity:value["clone_voice"]=previous
        atomic_json(DATA/"presets.json",presets)
        for value in self.model_profiles.values():
            if isinstance(value,dict) and value.get("clone_voice")==identity:value["clone_voice"]=previous
        if self.cfg["clone_voice"]==identity:self.cfg["clone_voice"]=previous
        self.persist();self.refresh_clones();self.refresh_summary()
        self.inform("Предыдущая версия голоса восстановлена. Связанные пресеты обновлены.")

    def regenerate_narrator(self):
        if self.active or self.preload_request is not None or self.clone_preparing:
            return
        if not installed(self.cfg["model"]):
            self.inform("Скачайте выбранную модель перед созданием диктора.",True)
            return
        self.draft_narrator = uuid.uuid4().hex
        self.character_preset.setCurrentIndex(0)
        self.request += 1
        self.preload_request = self.request
        self.begin_operation("Запуск подготовки модели…")
        options = self.cfg | self.style_values()
        self.send(dict(type="preload",id=self.request,**options))
        if not self.active:
            self.state.setText("Готовлю новый вариант диктора…")
        self.inform("Создаю нового диктора. Прослушайте вариант и примените; прежний вариант доступен в сохранённом пресете.")

    def cancel_clone(self, dialog):
        if self.clone_preparing and self.clone_preparing[1] is dialog:
            self.clone_preparing = None
            if self.worker:
                process, self.worker = self.worker, None
                process.kill()
            self.commands.clear()
            self.loaded_model = None
            dialog.busy = False
            self.set_operation_progress("Подготовка голосового образца отменена", 0, 1)

    def listen_reference(self, source):
        if not Path(source).is_file():
            self.inform("Сначала добавьте образец.", True)
            return
        self.stop(advance=False)
        self.request += 1
        self.active = self.request
        self.begin_operation("Открытие голосового образца…")
        self.generated = True
        self.set_operation_progress("Голосовой образец готов к воспроизведению", 1, 1)
        destination = DATA / "audio" / ("preview-" + uuid.uuid4().hex + ".wav")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        self.player.start(self.active)
        self.player.set_pitch(0)
        self.player.set_speed(1)
        self.player.enqueue(dict(id=self.active, path=str(destination), index=0, total=1, text="Голосовой образец"))
        self.player.finish(self.active)
        self.refresh_summary()

    def listen_selected_clone(self):
        if self.selected_clone():
            self.listen_reference(clone_folder(self.selected_clone()) / "reference.wav")

    def delete_selected_clone(self):
        identity = self.selected_clone()
        if not identity:
            return
        profile = clone_profile(identity)
        if QMessageBox.question(self, tr("Удалить свой голос?"), tr("Удалить «" + profile["name"] + "», все его записи и сохранённые версии?"), QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        if self.cfg["clone_voice"] == identity:
            self.stop(advance=False)
            self.unload()
            self.cfg.update(clone_voice="", voice_preset="custom")
            self.persist()
        folder = clone_folder(identity)
        def remove(task):
            if folder.parent != (DATA / "voices" / "library").resolve():
                raise ValueError("Недопустимый путь голоса")
            family=profile.get("family_id",identity)
            targets=[folder]
            for candidate in folder.parent.iterdir():
                if candidate==folder:continue
                try:
                    meta=json.loads((candidate/"profile.json").read_text(encoding="utf-8"))
                    if isinstance(meta,dict) and meta.get("family_id")==family:targets.append(clone_folder(candidate.name))
                except (OSError,ValueError):continue
            for target in targets:
                try:
                    prepared=json.loads((target/"prepared.json").read_text(encoding="utf-8"))
                    name=prepared.get("cache_file","") if isinstance(prepared,dict) else ""
                    if isinstance(name,str) and re.fullmatch(r"[a-f0-9]{64}\.pt",name):(DATA/"voices"/profile["engine"]/name).unlink(missing_ok=True)
                except (OSError,ValueError):pass
                shutil.rmtree(target)
        self.background(remove, lambda value: (self.refresh_clones(), self.refresh_catalog(), self.inform("Голос удалён.")))

    def build_settings(self):
        layout = self.page("Голос и подача", "Выберите голос, настройте подачу, прослушайте и примените. Чтение использует применённые параметры.")
        self.voice_notice = label("")
        self.voice_notice.hide()
        layout.addWidget(self.voice_notice)
        scroll = InsetScrollArea()
        self.voice_scroll = scroll
        scroll.setMinimumHeight(48)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scrollbar_width = scroll.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent, None, scroll)
        # Match the scrollbar on the left so the form and footer share the dock's center.
        scroll.setViewportMargins(scrollbar_width, 0, 0, 0)
        content = QWidget()
        centered = QHBoxLayout(content)
        centered.setContentsMargins(12, 0, 12, 12)
        centered.addStretch()
        column = QWidget()
        column.setMaximumWidth(520)
        centered.addWidget(column, 100)
        centered.addStretch()
        container = QVBoxLayout(column)
        self.voice_editor_container = container
        container.setContentsMargins(0, 0, 0, 0)
        container.setSpacing(12)
        frame, fl = card()
        fl.setContentsMargins(16, 16, 16, 16)
        fl.addWidget(label("Голос и манера чтения", "section"))
        self.style_support = label("", "muted")
        fl.addWidget(self.style_support)
        self.add_recording_button = button("Добавить голос из записи…", self.open_voice_dialog)
        self.regenerate_button = button("Перегенерировать диктора голоса", self.regenerate_narrator)
        self.regenerate_button.setToolTip(tr("Создаёт новый эталон в рамках выбранного голоса и подачи. Каждый вариант закреплён для повторных чтений и сохраняется в пресете. Изменение описания или подачи также создаёт другой эталон. Для записи диктор задан образцом."))
        form = QFormLayout()
        self.pitch = QSpinBox()
        self.style_form = form
        form.addRow(tr("Голос"), self.voice)
        advanced_form = QFormLayout()
        self.advanced_form = advanced_form
        for fields in (form, advanced_form):
            fields.setContentsMargins(0, 0, 0, 0)
            fields.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
            fields.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            fields.setVerticalSpacing(8)
        self.character_preset = FieldComboBox()
        self.character_preset.addItem(tr("Свои параметры"), "custom")
        for key, preset in self.available_presets().items():
            self.character_preset.addItem(preset["name"] if key.startswith("user:") else tr(preset["name"]), key)
        self.character_preset.setCurrentIndex(self.character_preset.findData(self.cfg["voice_preset"]))
        self.character_preset.setAccessibleName(tr("Пресет голоса и подачи"))
        form.addRow(tr("Пресет"), self.character_preset)
        self.pitch.setRange(-6, 6)
        self.pitch.setSuffix(tr(" полутонов"))
        self.pitch.setValue(int(self.cfg["pitch"]))
        advanced_form.addRow(tr("Высота голоса"), self.pitch)
        self.reading_style = FieldComboBox()
        for key, (title, _) in STYLES.items():
            self.reading_style.addItem(tr(title), key)
        self.reading_style.setCurrentIndex(self.reading_style.findData(self.cfg["style"]))
        form.addRow(tr("Манера чтения"), self.reading_style)
        self.emotion_strength = QSpinBox()
        self.emotion_strength.setRange(0, 100)
        self.emotion_strength.setValue(int(self.cfg["emotion_strength"]))
        form.addRow(tr("Сила эмоции"), self.emotion_strength)
        self.style_prompt = QLineEdit(self.cfg["style_prompt"])
        self.style_prompt.setMaxLength(1000)
        self.style_prompt.setPlaceholderText(tr("Например: спокойный рассказ, без драматических акцентов"))
        form.addRow(tr("Своя инструкция"), self.style_prompt)
        self.voice_description = VoiceDescription(self.cfg["voice_description"])
        self.voice_description.setCursorPosition(0)
        self.voice_description.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.voice_description.update_vertical_alignment()
        self.voice_description.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        description_header = QWidget()
        description_row = QHBoxLayout(description_header)
        description_row.setContentsMargins(0, 0, 0, 0)
        description_label = label("Описание голоса")
        description_label.setBuddy(self.voice_description)
        description_row.addWidget(description_label, 1)
        self.description_toggle = button("Развернуть описание", lambda: None)
        self.description_toggle.setObjectName("descriptionDisclosure")
        self.description_toggle.setCheckable(True)
        self.description_toggle.toggled.connect(self.set_description_expanded)
        description_row.addWidget(self.description_toggle)
        form.addRow(description_header, self.voice_description)
        self.character_preset.currentIndexChanged.connect(self.apply_character_preset)
        self.reading_style.currentIndexChanged.connect(self.refresh_instruction_mode)
        self.omni_attributes = FieldComboBox()
        for value in ("female, low pitch", "female, moderate pitch", "male, low pitch", "male, moderate pitch", "female, whisper", "male, whisper"):
            self.omni_attributes.addItem(tr(value))
        self.omni_attributes.setCurrentText(self.cfg["omni_attributes"])
        advanced_form.addRow(tr("Атрибуты OmniVoice"), self.omni_attributes)
        self.pronunciation = FieldComboBox()
        self.pronunciation.addItem(tr("Плавное чтение целых предложений"), "smooth")
        self.pronunciation.addItem(tr("Разделять русский и английский"), "strict")
        self.pronunciation.setCurrentIndex(self.pronunciation.findData(self.cfg["pronunciation"]))
        advanced_form.addRow(tr("Смешанный текст"), self.pronunciation)
        for combo in (self.voice, self.character_preset, self.reading_style, self.pronunciation, self.omni_attributes):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(12)
        for title, widget in (("Высота голоса", self.pitch), ("Манера чтения", self.reading_style), ("Сила эмоции", self.emotion_strength), ("Своя инструкция", self.style_prompt), ("Описание голоса", self.voice_description), ("Атрибуты OmniVoice", self.omni_attributes), ("Смешанный текст", self.pronunciation)):
            widget.setAccessibleName(tr(title))
        fl.addLayout(form)
        voice_actions=QHBoxLayout()
        voice_actions.addWidget(self.add_recording_button)
        fl.addLayout(voice_actions)
        self.update_preset_button = button("Сохранить изменения пресета", self.update_user_preset)
        self.update_preset_button.setToolTip(tr("Перезаписывает выбранный пресет, включая силу эмоций. Для чтения нажмите «Применить голос»."))
        self.save_preset_button = button("Запомнить как пресет…", self.save_user_preset)
        self.delete_preset_button = button("Удалить выбранный пресет…", self.delete_user_preset)
        form.insertRow(2, self.delete_preset_button)
        self.advanced_toggle = QCheckBox(tr("Дополнительно и пресеты"))
        fl.addWidget(self.advanced_toggle)
        self.advanced_panel = QWidget()
        self.advanced_panel.setLayout(advanced_form)
        for action in (self.regenerate_button, self.update_preset_button, self.save_preset_button):
            advanced_form.addRow(action)
        self.advanced_panel.hide()
        self.advanced_toggle.toggled.connect(lambda expanded: self.reveal(self.advanced_panel, expanded))
        fl.addWidget(self.advanced_panel)
        footer = QWidget()
        self.voice_footer = footer
        footer.setMaximumWidth(520)
        footer_row = QHBoxLayout()
        footer_row.setContentsMargins(scrollbar_width + 12, 0, scrollbar_width + 12, 0)
        footer_row.addStretch()
        footer_row.addWidget(footer, 100)
        footer_row.addStretch()
        voice_actions = QHBoxLayout(footer)
        voice_actions.setContentsMargins(0, 0, 0, 0)
        voice_actions.setSpacing(8)
        self.save_style_button = button("Применить", self.save_style, True)
        self.save_style_button.setAccessibleName(tr("Применить голос для чтения"))
        self.preview_style_button = button("Прослушать", self.preview_style)
        self.preview_style_button.setAccessibleName(tr("Прослушать настройки голоса"))
        voice_actions.addWidget(self.save_style_button, 1)
        voice_actions.addWidget(self.preview_style_button, 1)
        discard = button("Сбросить", self.discard_voice_draft)
        discard.setAccessibleName(tr("Отменить изменения черновика голоса"))
        voice_actions.addWidget(discard, 1)
        container.addWidget(frame)
        container.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)
        layout.addLayout(footer_row)
        layout = self.page("Настройки приложения", "Язык, горячая клавиша и управление моделями.")
        scroll = InsetScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        container = QVBoxLayout(content)
        container.setContentsMargins(0, 0, 0, 0)
        language_card, language_layout = card()
        language_layout.addWidget(label("Язык интерфейса", "section"))
        self.language_picker = FieldComboBox()
        self.language_picker.setObjectName("interfaceLanguage")
        self.language_picker.addItem("Русский", "ru")
        self.language_picker.addItem("English", "en")
        self.language_picker.setCurrentIndex(self.language_picker.findData(self.cfg["language"]))
        self.language_picker.setAccessibleName(tr("Язык интерфейса"))
        self.language_picker.setToolTip(tr("Язык интерфейса меняется сразу. Текст и голос сохраняются."))
        self.language_picker.currentIndexChanged.connect(self.change_language)
        language_layout.addWidget(self.language_picker)
        theme_label = label("Тема оформления", "section")
        language_layout.addWidget(theme_label)
        self.theme_picker = FieldComboBox()
        self.theme_picker.setAccessibleName(tr("Тема оформления"))
        theme_label.setBuddy(self.theme_picker)
        for key, name in THEME_NAMES.items():
            self.theme_picker.addItem(tr(name), key)
        self.theme_picker.setCurrentIndex(self.theme_picker.findData(self.cfg["theme"]))
        self.theme_picker.currentIndexChanged.connect(self.change_theme)
        language_layout.addWidget(self.theme_picker)
        container.addWidget(language_card)
        frame, fl = card()
        fl.addWidget(label("Запуск и окно", "section"))
        self.autostart = QCheckBox(tr("Запускать при входе в Windows"))
        self.autostart.setChecked(self.cfg["autostart"])
        fl.addWidget(self.autostart)
        self.start_tray = QCheckBox(tr("При автозапуске открываться в трее"))
        self.start_tray.setChecked(self.cfg["start_in_tray"])
        fl.addWidget(self.start_tray)
        self.close_tray = QCheckBox(tr("При закрытии окна скрывать в трей"))
        self.close_tray.setChecked(self.cfg["close_to_tray"])
        fl.addWidget(self.close_tray)
        fl.addWidget(label("Полностью завершить приложение можно командой «Выход» в трее.", "muted"))
        container.addWidget(frame)
        frame, fl = card()
        fl.addWidget(label("Горячая клавиша", "section"))
        form = QFormLayout()
        self.hotkey = QLineEdit(self.cfg["hotkey"])
        self.hotkey.setAccessibleName(tr("Горячая клавиша озвучки"))
        form.addRow(tr("Озвучить выделение"), self.hotkey)
        fl.addLayout(form)
        fl.addWidget(label("Например: Ctrl+Alt+Space или Ctrl+Shift+F8. Выделение получается напрямую или через копирование с восстановлением буфера.", "muted"))
        container.addWidget(frame)
        frame, fl = card()
        fl.addWidget(label("Модель в памяти", "section"))
        self.preload_check = QCheckBox(tr("Загружать модель при запуске для быстрого чтения"))
        self.preload_check.setChecked(self.cfg["preload"])
        fl.addWidget(self.preload_check)
        form = QFormLayout()
        self.idle = QSpinBox()
        self.idle.setRange(0, 240)
        self.idle.setSuffix(tr(" мин"))
        self.idle.setSpecialValueText(tr("Никогда"))
        self.idle.setValue(int(self.cfg["idle_minutes"]))
        self.idle.setAccessibleName(tr("Время до выгрузки модели"))
        form.addRow(tr("Выгружать после бездействия"), self.idle)
        fl.addLayout(form)
        self.model_state = label("Модель не загружена", "muted")
        fl.addWidget(self.model_state)
        row = QHBoxLayout()
        row.addWidget(button("Загрузить сейчас", self.preload))
        row.addWidget(button("Выгрузить сейчас", self.unload))
        fl.addLayout(row)
        fl.addWidget(label("Во время подготовки, чтения, паузы и при ожидающей очереди модель не выгружается по таймеру.", "muted"))
        container.addWidget(frame)
        models_card, self.model_settings_layout = card()
        container.addWidget(models_card)
        container.addWidget(button("Открыть папку журналов", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(DATA)))))
        container.addStretch()
        scroll.setWidget(content)
        self.settings_scroll = scroll
        layout.addWidget(scroll)
        layout.addWidget(button("Сохранить настройки приложения", self.save_preferences, True))
        for widget, text in ((self.pitch, "Изменяет высоту на ±6 полутонов, не меняя скорость. 0 сохраняет исходную высоту голоса."),
            (self.character_preset, "Показывает только пресеты выбранного движка. Выбор заполняет черновик, не меняет движок и активный голос. Нажмите «Применить голос» или сначала «Прослушать»."),
            (self.reading_style, "Готовые варианты, а не закрытый список возможностей модели. Своя инструкция заменяет готовую манеру. Для клонированного голоса используется манера образца."),
            (self.emotion_strength, "Низкая, средняя или высокая сила эмоции задаётся словами. Это не точный процент воздействия модели."),
            (self.style_prompt, "Полностью заменяет готовую манеру и силу эмоции. Текст передаётся без перевода. В локальном сравнении английский устойчивее управлял темпом; русский допускается, но исполнение надо прослушать."),
            (self.voice_description, "Описание тембра, возраста и характера для VoiceDesign. Английский устойчивее управлял высотой в локальном сравнении; русские описания тоже принимаются без перевода. Образы персонажей — стилизации, не точные копии."),
            (self.omni_attributes, "OmniVoice поддерживает ограниченные атрибуты. Выбор новых атрибутов создаёт другой сохранённый голос."),
            (self.pronunciation, "Плавное чтение сохраняет предложение целиком. Разделение русского и английского явно задаёт язык, но может добавить паузы на границах."),
            (self.save_style_button, "Применяет голос и подачу к следующему чтению и горячей клавише, без запуска речи. Настройки окна и автозапуска сохраняются отдельно."),
            (self.preview_style_button, "Читает пример с параметрами из полей без их сохранения. Заменяет текущее чтение."),
            (self.save_preset_button, "Сохраняет отдельную именованную преднастройку текущего голоса и его подачи. Не запускает речь."),
            (self.delete_preset_button, "Удаляет выбранный пресет. Применённый голос и записи сохраняются."),
            (self.preload_check, "Заранее загружает модель и готовые признаки голоса. При горячей клавише не потребуется холодная загрузка."),
            (self.idle, "Выгружает модель после бездействия. Голоса остаются на диске; новое чтение после выгрузки потребует холодного старта."),
            (self.voice, "Только голоса выбранного движка. Выбор меняет черновик, но не движок. Для включения нажмите «Применить голос». Другие движки выбираются отдельно в библиотеке моделей.")):
            widget.setToolTip(tr(text))
        self.refresh_style_controls()

    def refresh_style_controls(self):
        if hasattr(self,"model_picker"):
            self.model_picker.blockSignals(True)
            self.model_picker.setCurrentIndex(self.model_picker.findData(self.cfg["model"]))
            self.model_picker.blockSignals(False)
        key = self.cfg["model"]
        kind = CATALOG[key].get("kind", "custom")
        self.refresh_voice_choices()
        cloning = str(self.voice.currentData()).startswith("clone:")
        self.add_recording_button.setVisible(kind in ("clone","omni","external"))
        self.regenerate_button.setVisible(kind not in ("clone","external") and not cloning)
        expressive = (key == "qwen17" or kind == "design") and not cloning
        for widget in (self.reading_style, self.emotion_strength, self.style_prompt):
            widget.setEnabled(expressive)
        self.voice_description.setEnabled(kind == "design")
        self.rebuild_presets()
        self.character_preset.setEnabled(self.character_preset.count() > 1)
        self.style_form.setRowVisible(self.character_preset,self.character_preset.count()>1)
        self.omni_attributes.setEnabled(kind == "omni")
        self.style_form.setRowVisible(self.voice, kind in ("custom", "clone", "omni", "external"))
        self.preview_voice.setEnabled(kind == "custom")
        self.style_form.setRowVisible(self.reading_style, expressive)
        self.style_form.setRowVisible(self.emotion_strength, expressive)
        self.emotion_strength.setToolTip(tr("Сила выбранной эмоции: слабая, средняя или сильная. Для Qwen это словесная инструкция, не точный процент изменения звука."))
        self.refresh_instruction_mode()
        if key == "chatterbox":
            self.style_form.labelForField(self.emotion_strength).setText(tr("Выразительность"))
            self.emotion_strength.setAccessibleName(tr("Выразительность Chatterbox"))
            self.style_form.setRowVisible(self.emotion_strength, True)
            self.emotion_strength.setEnabled(True)
            self.emotion_strength.setToolTip(tr("Нативная выразительность Chatterbox: 0–100. Значение 50 соответствует рекомендованному exaggeration=0.5; высокие значения могут замедлять речь."))
        else:
            self.style_form.labelForField(self.emotion_strength).setText(tr("Сила эмоции"))
            self.emotion_strength.setAccessibleName(tr("Сила эмоции"))
        self.style_form.setRowVisible(self.voice_description, kind == "design")
        self.advanced_form.setRowVisible(self.omni_attributes, False)
        if kind == "omni" and not cloning:
            self.advanced_toggle.setChecked(True)
            self.advanced_form.setRowVisible(self.omni_attributes, True)
        self.update_preset_delete_button()
        self.save_style_button.setEnabled(kind != "clone" or cloning)
        self.preview_style_button.setEnabled((kind != "clone" or cloning) and not self.export_job)
        self.style_support.setText(tr("Тембр и манера берутся из записи." if cloning or kind == "clone" else "Черновик — примените голос или прослушайте изменения."))

    def available_presets(self):
        hidden = self.cfg["hidden_builtin_presets"]
        return {key: value for key, value in (VOICE_PRESETS | user_presets()).items() if key not in hidden}

    def rebuild_presets(self, selected=None):
        selected = selected or self.character_preset.currentData() or self.cfg["voice_preset"]
        self.character_preset.blockSignals(True)
        self.character_preset.clear()
        self.character_preset.addItem(tr("Свои параметры"), "custom")
        for key, value in self.available_presets().items():
            if not key.startswith("user:") and self.cfg["model"] != "qwen-design":
                continue
            if key.startswith("user:") and value["model"] != self.cfg["model"]:
                continue
            self.character_preset.addItem(value["name"] if key.startswith("user:") else tr(value["name"]), key)
        self.character_preset.setCurrentIndex(max(0, self.character_preset.findData(selected)))
        self.character_preset.blockSignals(False)
        self.update_preset_button.setEnabled(self.character_preset.currentData() != "custom")
        self.style_form.setRowVisible(self.character_preset,self.character_preset.count()>1)
        self.update_preset_delete_button()

    def refresh_instruction_mode(self):
        custom = self.reading_style.currentData() == "custom"
        expressive = self.cfg["model"] in ("qwen17", "qwen-design") and not str(self.voice.currentData()).startswith("clone:")
        self.style_form.setRowVisible(self.style_prompt, expressive and custom)
        self.style_prompt.setEnabled(expressive and custom)
        native_emotion=self.cfg["model"]=="chatterbox"
        self.emotion_strength.setEnabled(native_emotion or (expressive and not custom))
        self.style_form.setRowVisible(self.emotion_strength, native_emotion or (expressive and not custom))

    def update_user_preset(self):
        key = self.character_preset.currentData()
        presets = user_presets()
        preset = (VOICE_PRESETS | presets).get(key)
        if not preset:
            return
        presets[key] = self.style_values() | dict(name=preset["name"], model=self.cfg["model"], voice_preset=key)
        atomic_json(DATA / "presets.json", presets)
        self.refresh_presets_library()
        self.inform("Изменения пресета «" + preset["name"] + "» сохранены. Для чтения нажмите «Применить голос».")

    def save_user_preset(self, name=None):
        if not isinstance(name, str):
            name, accepted = QInputDialog.getText(self, tr("Запомнить преднастройку"), tr("Название пресета:"))
            if not accepted:
                return
        name = name.strip()
        presets = user_presets()
        if not name or len(name) > 80 or any(v["name"].casefold() == name.casefold() for v in presets.values()):
            self.inform("Введите уникальное название пресета, до 80 символов.", True)
            return
        key = "user:" + uuid.uuid4().hex
        presets[key] = self.style_values() | dict(name=name, model=self.cfg["model"])
        atomic_json(DATA / "presets.json", presets)
        self.rebuild_presets(key)
        self.refresh_presets_library()
        self.character_preset.setEnabled(True)
        self.delete_preset_button.setEnabled(True)
        self.inform("Пресет «" + name + "» сохранён без запуска речи.")

    def update_preset_delete_button(self):
        selected = self.character_preset.currentData()
        available = selected not in (None, "custom")
        self.style_form.setRowVisible(self.delete_preset_button, available)
        self.delete_preset_button.setEnabled(available)

    def delete_user_preset(self):
        key = self.character_preset.currentData()
        preset = self.available_presets().get(key)
        if not preset:
            return
        if QMessageBox.question(self, tr("Удалить пресет?"),
                tr(f'Удалить пресет «{preset["name"]}»? Применённый голос и записи сохранятся.'),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        presets = user_presets()
        if key in VOICE_PRESETS:
            self.cfg["hidden_builtin_presets"] = [*self.cfg["hidden_builtin_presets"], key]
        if key in presets:
            del presets[key]
            atomic_json(DATA / "presets.json", presets)
        if self.cfg["voice_preset"] == key:
            self.cfg["voice_preset"] = "custom"
        for profile in self.model_profiles.values():
            if isinstance(profile, dict) and profile.get("voice_preset") == key:
                profile["voice_preset"] = "custom"
        self.persist()
        self.rebuild_presets("custom")
        self.refresh_presets_library()
        self.refresh_summary()
        self.inform("Пресет удалён. Применённый голос и записи сохранены.")

    def style_values(self):
        choice = self.voice.currentData()
        clone = choice.removeprefix("clone:") if str(choice).startswith("clone:") else ""
        return dict(voice=choice if choice in model_voices(self.cfg["model"]) else self.cfg["voice"], clone_voice=clone, narrator_id=getattr(self,"draft_narrator",self.cfg["narrator_id"]),
            speed=getattr(self, "draft_speed", self.speed.value()), pitch=self.pitch.value(), style=self.reading_style.currentData(), voice_preset=self.character_preset.currentData(),
            emotion_strength=self.emotion_strength.value(), style_prompt=self.style_prompt.text().strip() if self.reading_style.currentData() == "custom" else "",
            voice_description=self.voice_description.text().strip(), omni_attributes=self.omni_attributes.currentText(),
            pronunciation=self.pronunciation.currentData())

    def apply_character_preset(self):
        key = self.character_preset.currentData()
        self.update_preset_button.setEnabled(key != "custom")
        self.update_preset_delete_button()
        self.update_preset_delete_button()
        preset = self.available_presets().get(key)
        if preset:
            self.draft_narrator = preset.get("narrator_id", "")
            if "model" in preset:
                if preset["model"] != self.cfg["model"]:
                    return
                choice = "clone:" + preset["clone_voice"] if preset.get("clone_voice") else preset.get("voice", "Ryan")
                if self.cfg["model"] == "omni" and not preset.get("clone_voice"):
                    choice = "generated"
                index = self.voice.findData(choice)
                if index < 0 and preset.get("clone_voice"):
                    self.inform("Голос этого пресета удалён. Добавьте образец или выберите другой пресет.", True)
                    self.rebuild_presets("custom")
                    return
                if index >= 0:
                    self.voice.blockSignals(True)
                    self.voice.setCurrentIndex(index)
                    self.voice.blockSignals(False)
                    self.refresh_style_controls()
                self.draft_speed = preset.get("speed", 1)
            self.voice_description.setText(preset["voice_description"])
            self.voice_description.setCursorPosition(0)
            self.style_prompt.setText(preset["style_prompt"])
            self.reading_style.setCurrentIndex(self.reading_style.findData("custom" if preset["style_prompt"].strip() else preset["style"]))
            self.emotion_strength.setValue(preset["emotion_strength"])
            self.pitch.setValue(int(preset.get("pitch", 0)))
            self.pronunciation.setCurrentIndex(self.pronunciation.findData(preset.get("pronunciation", "smooth")))
            self.omni_attributes.setCurrentText(preset.get("omni_attributes", self.cfg["omni_attributes"]))
            self.rebuild_presets(key)
            self.refresh_instruction_mode()
            self.update_preset_delete_button()

    def save_style(self):
        if self.cfg["model"] == "qwen-design" and not self.voice_description.text().strip():
            self.inform("Выберите готовый пресет или введите описание создаваемого голоса.", True)
            self.voice_description.setFocus()
            return
        choice = self.voice.currentData()
        if self.cfg["model"] == "qwen-base" and not str(choice).startswith("clone:"):
            self.inform("Добавьте голос из записи в библиотеке. Для этого движка нужен образец.", True)
            return
        if str(choice).startswith("clone:"):
            try:
                profile = clone_profile(choice.removeprefix("clone:"))
                if profile["engine"] != self.cfg["model"]:
                    raise ValueError("Голос несовместим с выбранным движком.")
            except (ValueError, OSError) as exc:
                self.inform(str(exc), True)
                return
        values = self.style_values()
        voice_changed = any(self.cfg.get(key) != value for key, value in values.items()
                            if key not in ("speed", "pitch", "pronunciation", "voice_preset"))
        self.cfg.update(values)
        self.speed.blockSignals(True)
        self.speed.setValue(self.cfg["speed"])
        self.speed.blockSignals(False)
        self.persist()
        self.refresh_summary()
        self.inform("Голос применён. Следующее чтение и горячая клавиша используют эти параметры.")
        if voice_changed and self.cfg["preload"] and not self.active:
            self.preload()

    def preview_style(self):
        self.submit(SAMPLE, force=True, voice_settings=self.style_values())

    def discard_voice_draft(self):
        self.voice_model = None
        self.character_preset.blockSignals(True)
        self.rebuild_presets(self.cfg["voice_preset"])
        self.character_preset.blockSignals(False)
        self.voice_description.setText(self.cfg["voice_description"])
        self.voice_description.setCursorPosition(0)
        self.style_prompt.setText(self.cfg["style_prompt"])
        self.reading_style.setCurrentIndex(self.reading_style.findData(self.cfg["style"]))
        self.emotion_strength.setValue(int(self.cfg["emotion_strength"]))
        self.pitch.setValue(int(self.cfg["pitch"]))
        self.pronunciation.setCurrentIndex(self.pronunciation.findData(self.cfg["pronunciation"]))
        self.omni_attributes.setCurrentText(self.cfg["omni_attributes"])
        self.draft_speed = self.cfg["speed"]
        self.draft_narrator = self.cfg["narrator_id"]
        self.refresh_style_controls()
        self.voice_notice.hide()

    def build_tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip("Local Text Narration")
        menu = QMenu(self)
        menu.addAction(tr("Открыть приложение"), self.show_window)
        self.tray_pause = menu.addAction(tr("Пауза"), self.toggle_pause)
        self.tray_stop = menu.addAction(tr("Остановить"), self.stop)
        self.tray_resume = menu.addAction(tr("Продолжить очередь"), self.next_queued)
        self.tray_clear = menu.addAction(tr("Очистить очередь"), self.clear_queue)
        self.tray_unload = menu.addAction(tr("Выгрузить модель"), self.unload)
        menu.addSeparator()
        menu.addAction(tr("Выход"), self.quit_app)
        menu.aboutToShow.connect(self.refresh_request_controls)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.show_window()
            if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        self.tray.show()
        self.processing_frame = 0
        self.processing_visible = False
        self.processing_timer = QTimer(self)
        self.processing_timer.timeout.connect(self.refresh_processing_icon)
        self.processing_timer.setInterval(150)
        self.refresh_theme_icons()

    def refresh_theme_icons(self):
        self.idle_icon = self.make_icon()
        self.error_icon = self.make_icon(state="error")
        self.speaking_icon = self.make_icon(state="speaking")
        self.paused_icon = self.make_icon(state="paused")
        self.processing_icons = [self.make_icon(phase) for phase in range(8)]
        self.brand_icon.setPixmap(self.idle_icon.pixmap(20, 20))
        self.refresh_processing_icon()

    def refresh_request_controls(self):
        reading = self.active is not None and not self.export_job
        exporting = self.export_job is not None
        preparing = self.preload_request is not None
        queued = self.queue_list.count()
        stopping = reading or exporting or preparing
        pause = "Продолжить" if self.paused else "Пауза"
        if exporting:
            stop = "Отменить сохранение"
        elif not reading:
            stop = "Отменить подготовку"
        else:
            stop = "Остановить и далее" if queued else "Остановить"
        self.pause_button.setText(tr(pause))
        self.pause_button.setVisible(reading)
        self.pause_button.setEnabled(reading)
        self.stop_button.setText(tr(stop))
        self.stop_button.setToolTip(tr("Останавливает текущий фрагмент и запускает следующий." if reading and queued else stop))
        self.stop_button.setVisible(stopping)
        self.stop_button.setEnabled(stopping)
        self.regenerate_button.setEnabled(not stopping and not self.clone_preparing)
        blocked = bool(exporting or self.clone_preparing or self.setup_required)
        self.read_button.setEnabled(not blocked)
        self.export_button.setEnabled(not blocked)
        self.preview_style_button.setEnabled(
            not exporting and self.model_available and not self.clone_preparing and
            (self.cfg["model"] != "qwen-base" or
                             str(self.voice.currentData()).startswith("clone:"))
        )
        self.tray_pause.setText(tr(pause))
        self.tray_pause.setVisible(reading)
        self.tray_stop.setText(tr(stop))
        self.tray_stop.setVisible(stopping)
        resume_queue = bool(queued and not stopping and not self.capture_busy and not blocked)
        self.resume_queue_button.setVisible(resume_queue)
        self.tray_resume.setVisible(resume_queue)
        self.tray_clear.setVisible(bool(queued))
        self.tray_unload.setVisible(not self.active and not queued and not self.clone_preparing and
                                    (self.loaded_model is not None or preparing))
        progressing = bool(self.active or preparing or self.capture_busy or self.clone_preparing)
        self.progress_detail.setVisible(progressing and not self.last_error and
                                        not (self.active and self.generated and not exporting) and
                                        not (self.capture_busy and not self.active))
        self.operation_progress.setVisible(not self.progress_detail.isHidden() and
                                           bool(getattr(self, "work_total", None)))
        self.refresh_processing_icon()

    def refresh_processing_icon(self):
        busy = bool(self.capture_busy or self.preload_request is not None or self.clone_preparing
                    or self.export_job or (self.active is not None and not self.generated))
        speaking = self.active is not None and self.playing_file and not self.paused and not self.export_job
        if self.last_error:
            icon, status = self.error_icon, "Ошибка: " + self.last_error[:150]
        elif speaking:
            icon, status = self.speaking_icon, "Озвучка" + (" · обработка продолжается" if busy else "")
        elif busy:
            icon = self.processing_icons[self.processing_frame]
            self.processing_frame = (self.processing_frame + 1) % len(self.processing_icons)
            status = "Подготавливаю озвучку…"
        else:
            icon, status = (self.paused_icon, "На паузе") if self.paused else (self.idle_icon, "Готово")
        if self.windowIcon().cacheKey() != icon.cacheKey():
            self.setWindowIcon(icon)
            self.tray.setIcon(icon)
        tip = tr("Local Text Narration · " + status)
        if self.tray.toolTip() != tip:
            self.tray.setToolTip(tip)
        self.processing_visible = bool(busy and not speaking and not self.last_error)
        if self.processing_visible:
            if not self.processing_timer.isActive():
                self.processing_timer.start()
        else:
            self.processing_timer.stop()

    def set_operation_progress(self, text, completed=None, total=None):
        if total is None:
            # Until the worker has planned this request, keep an honest static zero.
            self.operation_progress.setRange(0, 100)
            self.operation_progress.setValue(0)
        else:
            self.operation_progress.setRange(0, max(1, total))
            self.operation_progress.setValue(completed)
        self.progress_detail.setText(text)
        self.operation_progress.setAccessibleDescription(tr(text))
        if hasattr(self, "tray_pause"):
            self.refresh_request_controls()

    def begin_operation(self, text):
        self.last_error = ""
        self.work_completed = 0
        self.work_total = None
        self.notice.hide()
        self.recovery.hide()
        self.result_detail.hide()
        self.result_detail.setText("")
        self.voice_notice.hide()
        self.set_operation_progress(text)

    def update_operation_progress(self, event):
        identity = event.get("id")
        current = {i for i in (self.active, self.preload_request,
                   self.clone_preparing[0] if self.clone_preparing else None) if i is not None}
        if identity not in current:
            return
        kind = event["type"]
        if kind == "work_progress":
            self.work_completed, self.work_total = event["completed"], event["total"]
            if not (0 <= self.work_completed <= self.work_total and self.work_total > 0):
                return
            remaining = self.work_total - self.work_completed
            percent = self.work_completed * 100 // self.work_total
            self.set_operation_progress(
                f"{event['detail']} · {percent}% · осталось шагов: {remaining} из {self.work_total}",
                self.work_completed, self.work_total)
        elif kind in ("loading", "preparing_voice", "progress", "generating"):
            # Stage notifications must not reset an already measured overall counter.
            if not getattr(self, "work_total", None):
                detail = "Подготовка голоса" if kind == "preparing_voice" else "Подготовка движка"
                self.set_operation_progress(detail + " · ожидаю план обработки", 0, 100)
        elif kind == "error":
            self.set_operation_progress("Обработка прервана из-за ошибки", 0, 1)
        elif kind in ("done", "clone_prepared"):
            if event.get("cancelled"):
                self.set_operation_progress("Обработка отменена", 0, 1)
            elif not self.export_job:
                self.set_operation_progress("Подготовка завершена · 100%", 1, 1)

    def navigate(self, index):
        target = 1 if index == 3 else 0
        if self.pages.currentIndex() != target:
            self.transition(self.pages, lambda: self.pages.setCurrentIndex(target), 120)
        self.statusBar().setVisible(index == 3)
        if index in (1, 2):
            self.set_voice_panel(True)
        for i, widget in self.navigation.items():
            widget.setChecked(i == (3 if index == 3 else 0))

    def show_window(self):
        self.hide()  # Re-show even when Windows initially suppressed the launcher window.
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def inform(self, message, error=False, *, recovery=None):
        if error:
            self.last_error = message
            if self.active is None and self.preload_request is None and not self.clone_preparing:
                self.set_operation_progress("Операция не выполнена · см. сообщение об ошибке", 0, 1)
        logging.log(logging.ERROR if error else logging.INFO, message)
        self.notice.setText(tr(message[:500]))
        self.notice.setAccessibleDescription(tr(message[:500]))
        light = self.cfg["theme"] == "calm"
        color = ("#8F302A" if light else "#F1A29D") if error else ("#15543A" if light else "#B9C998")
        self.notice.setStyleSheet(f"color: {color}; padding: 8px;")
        self.notice.setVisible(error)
        if error:
            self.result_detail.hide()
            if self.isVisible() and QAccessible.isActive():
                event = QAccessibleAnnouncementEvent(self.notice, tr(message[:500]))
                event.setPoliteness(QAccessible.AnnouncementPoliteness.Assertive)
                QAccessible.updateAccessibility(event)
        self.recovery.setVisible(error and recovery is not None)
        if recovery is not None:
            self.recovery.setText(tr("К тексту" if recovery == "editor" else "Открыть журналы"))
            self.recovery_target = recovery
        if error:
            if not self.active:
                self.state.setText("Операция не выполнена")
            self.refresh_request_controls()
        if hasattr(self, "voice_notice"):
            self.voice_notice.setText(tr(message[:500]))
            self.voice_notice.setStyleSheet(self.notice.styleSheet())
            self.voice_notice.setVisible(self.pages.currentIndex() == 0 and not self.voice_dock.isHidden())
        self.statusBar().showMessage(tr(message[:250]))
        if error and not self.isVisible():
            self.tray.showMessage("Local Text Narration", tr(message[:250]), QSystemTrayIcon.MessageIcon.Warning)

    def recover_feedback(self):
        if self.recovery_target == "editor":
            self.editor.setFocus()
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(DATA)))

    def background(self, function, result=None, error=None, progress=None):
        task = Task(function)
        if result:
            task.signals.result.connect(result)
        task.signals.error.connect(error or (lambda message: self.inform(message, True)))
        if progress:
            task.signals.progress.connect(progress)
        self.tasks.append(task)
        task.signals.finished.connect(lambda: self.tasks.remove(task) if task in self.tasks else None)
        QThreadPool.globalInstance().start(task)
        return task

    def save_settings(self):
        atomic_json(DATA / "settings.json", self.cfg)
        self.playback_settings_timer.stop()

    def persist(self):
        self.save_settings()
        atomic_json(DATA / "model-settings.json", self.model_profiles)

    def update_setting(self, key, value):
        self.cfg[key] = value
        if key in ("speed", "volume"):
            self.playback_settings_timer.start()
            return
        self.persist()
        if key == "mode":
            self.refresh_summary()

    def change_voice(self, value):
        value = self.voice.currentData()
        if hasattr(self, "style_form"):
            self.character_preset.setCurrentIndex(0)
            self.refresh_style_controls()

    def change_speed(self, value):
        self.draft_speed = value
        self.player.set_speed(value)
        self.update_setting("speed", value)

    def change_volume(self, value):
        self.player.set_volume(value / 100)
        self.update_setting("volume", value)

    def register_hotkey(self, text):
        try:
            modifiers, key = hotkey_parts(text)
            if self.hotkey_registered:
                user32.UnregisterHotKey(None, 1)
            if not user32.RegisterHotKey(None, 1, modifiers, key):
                # Recover the existing key when the proposed shortcut is occupied.
                old_mod, old_key = hotkey_parts(self.cfg["hotkey"])
                self.hotkey_registered = bool(user32.RegisterHotKey(None, 1, old_mod, old_key))
                raise ValueError("Горячая клавиша занята другой программой. Выберите другое сочетание.")
            self.hotkey_registered = True
            return True
        except ValueError as exc:
            self.inform(str(exc), True)
            return False

    def change_theme(self, index):
        theme = self.theme_picker.itemData(index)
        if theme in THEMES and theme != self.cfg["theme"]:
            def change():
                self.cfg["theme"] = theme
                self.apply_theme()

            self.transition(self.centralWidget(), change, 235, QEasingCurve.Type.InOutCubic)
            self.save_settings()

    def apply_theme(self):
        theme = self.cfg["theme"]
        application = QApplication.instance()
        application.setProperty("appearanceTheme", theme)
        application.setPalette(palette_for(theme))
        application.setStyleSheet(stylesheet_for(STYLE, theme))
        self.update_theme_layout()
        self.update_reading_panels()
        self.update_caption()
        if hasattr(self, "tray"):
            self.refresh_theme_icons()

    def update_caption(self):
        theme = self.cfg["theme"]
        colors = THEMES[theme]
        attributes = [(20, int(theme != "calm"))]
        for attribute, hex_color in ((35, colors[1]), (36, colors[12])):
            color = QColor(hex_color)
            attributes.append((attribute, color.red() | color.green() << 8 | color.blue() << 16))
        for attribute, value in attributes:
            native = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                int(self.winId()), attribute, ctypes.byref(native), ctypes.sizeof(native)
            )

    def update_theme_layout(self):
        theme = self.cfg["theme"]
        roomy = self.height() >= 750 and self.width() >= 1040
        rail = theme == "gold" and self.width() >= 1160
        if rail != (not self.nav_rail.isHidden()):
            self.nav_rail.setVisible(rail)
            (self.rail_navigation if rail else self.header_navigation).addWidget(self.nav_group)
            self.nav_buttons.setDirection(QBoxLayout.Direction.TopToBottom if rail else QBoxLayout.Direction.LeftToRight)
            self.nav_group.show()

        inset = 10 if theme == "classic" else 18 if roomy else 13
        pad = 10 if theme != "classic" and roomy else 6
        self.voice_card.layout().setContentsMargins(inset, pad, inset, pad)
        self.reading_cards.setSpacing(12 if theme in ("alpine", "calm") else 8 if theme == "gold" else 6)
        padding = 18 if theme == "calm" and roomy else 12
        self.editor_card.layout().setContentsMargins(padding, 10 if theme != "classic" else 8, padding, 10 if theme != "classic" else 8)

    def change_language(self, index):
        previous = self.cfg["language"]
        language = self.language_picker.itemData(index)
        if language not in ("ru", "en") or previous == language:
            return
        self.cfg["language"] = language
        set_language(QApplication.instance(), language)
        self.setLocale(QLocale(language))
        update_widgets(self, previous)
        self.refresh_summary()
        self.persist()

    def save_preferences(self):
        new_hotkey = self.hotkey.text().strip()
        if not self.register_hotkey(new_hotkey):
            self.navigate(3)
            self.hotkey.setStyleSheet("border: 2px solid #F1A29D;")
            self.hotkey.setFocus()
            return
        self.hotkey.setStyleSheet("")
        try:
            set_autostart(self.autostart.isChecked())
        except OSError as exc:
            self.inform(f"Не удалось настроить автозапуск: {exc}", True)
            return
        self.cfg.update(hotkey=new_hotkey, autostart=self.autostart.isChecked(),
                        start_in_tray=self.start_tray.isChecked(), close_to_tray=self.close_tray.isChecked(),
                        preload=self.preload_check.isChecked(), idle_minutes=self.idle.value())
        self.persist()
        self.refresh_summary()
        self.inform("Настройки сохранены. Озвучить выделение: " + new_hotkey)

    def capture(self):
        if self.capture_busy:
            return
        self.capture_busy = True
        if not self.active:
            self.state.setText("Получаю выделенный текст…")
        self.begin_operation("Получение выделенного текста…")
        foreground = user32.GetForegroundWindow()
        self.statusBar().showMessage(tr("Получаю выделенный текст…"))
        def complete(text):
            self.capture_busy = False
            self.editor.setPlainText(text)
            self.statusBar().showMessage(tr("Выделение получено · " + self.cfg["hotkey"]))
            self.submit(text)
        def failure(message):
            self.capture_busy = False
            self.set_operation_progress("Не удалось получить выделенный текст", 0, 1)
            self.inform(message, True, recovery="editor")
        self.background(lambda task: capture_selection(foreground), complete, failure)

    def read_editor(self):
        self.submit(self.editor.toPlainText())

    def export_editor(self):
        if self.export_job:return
        text=self.editor.toPlainText().strip()
        if not text:self.inform("Добавьте текст для сохранения озвучки.",True);self.editor.setFocus();return
        path,_=QFileDialog.getSaveFileName(self,tr("Сохранить озвучку без воспроизведения"),tr("Озвучка.wav"),tr("Аудиофайл WAV (*.wav)"))
        if not path:return
        destination=Path(path)
        if destination.suffix.lower()!='.wav':
            destination=destination.with_name(destination.name+'.wav')
            if destination.exists() and QMessageBox.question(self,tr("Заменить аудиофайл?"),tr("Файл «"+destination.name+"» уже существует. Заменить его после успешной генерации?"),QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        self.submit(text,force=True,export_path=destination)

    def save_export(self,event):
        job=self.export_job
        source=Path(event['path'])
        if not source.resolve().is_relative_to((DATA/'audio').resolve()):
            self.inform("Некорректный путь готового аудио.",True);self.stop(advance=False);return
        self.state.setText("Сохраняю аудиофайл…")
        self.set_operation_progress("Сохраняю файл · остался 1 шаг",
                                    getattr(self, "work_completed", 0), getattr(self, "work_total", None))
        def save(task):
            destination=job['destination']
            staging=destination.with_name(destination.name+'.'+uuid.uuid4().hex+'.part')
            try:
                shutil.copyfile(source,staging)
                if task.cancel.is_set():raise InterruptedError("Сохранение отменено")
                os.replace(staging,destination)
                return str(destination)
            finally:
                staging.unlink(missing_ok=True);source.unlink(missing_ok=True)
        def complete(path):
            if self.export_job is not job:return
            self.export_job=None;self.active=None;self.last_activity=time.monotonic()
            self.state.setText("Аудиофайл сохранён")
            self.result_detail.setText(path)
            self.set_operation_progress("Аудиофайл сохранён · 100%", 1, 1)
            self.inform("Озвучка сохранена: "+path);self.refresh_summary()
        def failed(message):
            if self.export_job is not job:return
            self.inform("Не удалось сохранить аудиофайл: "+message,True);self.stop(advance=False)
        job['task']=self.background(save,complete,failed)

    def preview(self):
        options = dict(voice=self.preview_voice.currentData(), clone_voice="") if CATALOG[self.cfg["model"]].get("kind", "custom") == "custom" else None
        self.submit(SAMPLE, force=True, voice_settings=options)

    def submit(self, text, force=False, voice_settings=None, export_path=None):
        if self.export_job:
            self.inform("Дождитесь сохранения аудио или нажмите «Остановить».",True)
            return
        if self.clone_preparing or (self.clone_dialog and self.clone_dialog.busy):
            self.inform("Завершите подготовку или запись голосового образца.", True)
            return
        text = text.strip()
        if not text:
            self.inform("Добавьте текст или выделите его в другом приложении.", True)
            self.editor.setFocus()
            return
        if len(text) > 100000:
            self.inform("Фрагмент слишком большой: выберите до 100 000 символов.", True)
            return
        if not installed(self.cfg["model"]):
            self.inform("Скачайте модель, чтобы озвучить этот текст.", True)
            self.navigate(0)
            self.refresh_summary()
            self.setup_button.setFocus()
            return
        effective = self.cfg | (voice_settings or {})
        if effective["model"] == "qwen-base":
            try:
                if not effective["clone_voice"] or clone_profile(effective["clone_voice"])["engine"] != "qwen-base":
                    raise ValueError()
            except (ValueError, OSError):
                self.inform("Добавьте или выберите голос из записи, чтобы озвучить этот текст.", True)
                self.navigate(0)
                self.refresh_summary()
                self.setup_button.setFocus()
                return
        self.notice.hide()
        self.recovery.hide()
        if self.active and self.cfg["mode"] == "queue" and not force:
            item = QListWidgetItem(text[:100].replace("\n", " ") + ("…" if len(text) > 100 else ""))
            item.setData(Qt.ItemDataRole.UserRole, text)
            item.setToolTip(text[:1000])
            self.queue_list.addItem(item)
            self.refresh_summary()
            self.inform("Фрагмент добавлен в очередь.")
            return
        if self.active or self.preload_request is not None:
            self.stop(advance=False)
        if export_path:
            self.request+=1;self.active=self.request
            self.export_job=dict(id=self.active,destination=export_path)
            self.begin_operation("Запуск подготовки аудиофайла…")
            self.last_activity=time.monotonic()
            self.state.setText("Создаю аудиофайл без воспроизведения…")
            self.current_text.setText(text[:200])
            self.send(dict(type='export',id=self.active,text=text,**{key:effective[key] for key in
                ('model','voice','style','emotion_strength','style_prompt','voice_description','omni_attributes','pronunciation','clone_voice','narrator_id','speed','pitch')}))
            self.refresh_summary()
        else:self.start_text(text, voice_settings)

    def start_text(self, text, voice_settings=None):
        speech_cfg = self.cfg | (voice_settings or {})
        self.request += 1
        self.active = self.request
        self.begin_operation("Запуск подготовки речи…")
        self.player.start(self.active)
        self.player.set_pitch(speech_cfg["pitch"])
        self.player.set_speed(speech_cfg["speed"])
        self.generated = False
        self.paused = False
        self.last_activity = time.monotonic()
        self.previewing = voice_settings is not None
        self.state.setText("Прослушивание черновика" if self.previewing else "Подготавливаю речь…")
        self.statusBar().showMessage(tr("Подготавливаю речь…"))
        self.current_text.setText((tr("Прослушивание черновика: ") if voice_settings else "") + text[:200])
        self.send(dict(type="speak", id=self.active, text=text, **{key: speech_cfg[key] for key in
            ("model", "voice", "style", "emotion_strength", "style_prompt", "voice_description", "omni_attributes", "pronunciation", "clone_voice", "narrator_id")}))
        self.refresh_summary()

    def ensure_worker(self):
        model = self.commands[0].get("model", self.cfg["model"]) if self.commands else self.cfg["model"]
        engine = model if CATALOG[model].get("backend") else "omni" if model == "omni" else "qwen"
        omni = model == "omni"
        if self.worker and self.worker.state() != QProcess.ProcessState.NotRunning:
            if self.worker.property("engine") == engine:
                return
            process, self.worker = self.worker, None
            process.kill()
            self.loaded_model = None
        self.buffer = b""
        process = QProcess(self)
        process.setProgram(str(ROOT / "runtime" / "python.exe"))
        process.setProperty("omni", omni)
        process.setProperty("engine",engine)
        process.setArguments(["-u", str(ROOT / "external_worker.py"),model] if CATALOG[model].get("backend") else ["-u", str(ROOT / "worker.py")] + (["--omni"] if omni else []))
        process.setWorkingDirectory(str(ROOT))
        process.readyReadStandardOutput.connect(self.process_stdout_ready)
        process.readyReadStandardError.connect(self.process_stderr_ready)
        process.started.connect(self.flush_commands)
        process.finished.connect(self.process_finished)
        process.errorOccurred.connect(self.process_start_error)
        self.worker = process
        process.start()

    def send(self, command):
        self.commands.append(command)
        self.ensure_worker()
        self.flush_commands()

    def process_stdout_ready(self):
        self.worker_output(self.sender())

    def process_stderr_ready(self):
        self.worker_stderr(self.sender())

    def process_finished(self, code, status):
        self.worker_finished(self.sender(),code)

    def process_start_error(self, error):
        self.worker_start_error(self.sender(),error)

    def flush_commands(self):
        if self.worker and self.worker.state() == QProcess.ProcessState.Running:
            self.worker.setProperty('pid',int(self.worker.processId()))
            while self.commands:
                self.worker.write((json.dumps(self.commands.pop(0), ensure_ascii=False) + "\n").encode("utf-8"))

    def worker_stderr(self, process):
        logging.info("Worker: %s", bytes(process.readAllStandardError()).decode("utf-8", "replace").strip())

    def worker_finished(self, process, code):
        pid=process.property('pid')
        if isinstance(pid,int) and pid>0:
            for path in (DATA/'audio').glob(f'export-{pid}-*.part'):
                try:path.unlink(missing_ok=True)
                except OSError:logging.warning("Не удалось удалить незавершённый экспорт: %s",path)
        if self.worker is not process:
            process.deleteLater()
            return
        self.worker = None
        self.loaded_model = None
        if self.preload_request is not None and not self.quitting:
            self.inform("Процесс подготовки модели завершился. Повторите операцию.", True, recovery="logs")
            self.set_operation_progress("Подготовка прервана из-за ошибки", 0, 1)
        self.preload_request = None
        self.commands.clear()
        if self.clone_preparing:
            _, dialog = self.clone_preparing
            self.clone_preparing = None
            message = "Процесс подготовки завершился. Повторите подготовку; образец сохранён в этом окне."
            dialog.failed(message)
            if not self.quitting:
                self.inform(message, True)
        if self.active and not self.quitting:
            self.inform("Процесс озвучки завершился. Повторите чтение; подробности в журнале.", True, recovery="logs")
            self.stop(advance=False)
        self.model_state.setText(tr("Модель не загружена"))
        self.refresh_request_controls()
        process.deleteLater()

    def worker_start_error(self, process, error):
        if process is self.worker and error == QProcess.ProcessError.FailedToStart:
            self.inform("Не удалось запустить процесс озвучки. Проверьте папку runtime.", True)
            self.worker_finished(process, -1)

    def worker_output(self, process):
        if process is not self.worker:
            process.readAllStandardOutput()
            return
        self.buffer += bytes(process.readAllStandardOutput())
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            try:
                self.worker_event(json.loads(line))
            except (ValueError, KeyError, TypeError):
                logging.exception("Invalid worker message: %r", line[:300])

    def worker_event(self, event):
        relevant = event.get("id") is not None and event.get("id") in (
            self.active, self.preload_request, self.clone_preparing[0] if self.clone_preparing else None)
        self.update_operation_progress(event)
        kind = event["type"]
        if kind == "ready":
            self.model_state.setText(tr("Доступна " + event["gpu"] + " · CUDA " + event["cuda"]))
        if kind == "loaded":
            self.loaded_model = event["model"]
            self.model_state.setText(tr(CATALOG[self.loaded_model]["name"] + f' в памяти · {event["memory_mb"]} МБ'))
            self.last_activity = time.monotonic()
        if kind == "unloaded":
            self.loaded_model = None
            self.model_state.setText(tr("Модели выгружены · CUDA-процесс готов к повторной загрузке"))
            if self.state.text() == "Выгружаю модели…":
                self.state.setText("Модели выгружены · готовы к повторной загрузке")
            self.refresh_request_controls()
        if kind == "fatal":
            if self.clone_preparing:
                _, dialog = self.clone_preparing
                self.clone_preparing = None
                dialog.failed(event["message"])
            self.inform(event["message"], True, recovery="logs")
            self.stop(advance=False)
            return
        if self.clone_preparing and event.get("id") == self.clone_preparing[0]:
            _, dialog = self.clone_preparing
            if kind == "clone_prepared":
                self.clone_preparing = None
                if getattr(dialog,"pending_variants",None):
                    self.prepare_clone(dialog)
                    return
                self.cfg["preload"] = dialog.fast_start.isChecked()
                self.preload_check.setChecked(self.cfg["preload"])
                try:
                    self.finish_voice_edit(dialog)
                except (ValueError,OSError) as exc:
                    dialog.failed(str(exc))
                    self.inform(str(exc), True)
                    return
                dialog.prepared()
                self.refresh_clones()
                variants = getattr(dialog,"variants",[(event["clone_voice"],event.get("model",self.cfg["model"]))])
                selected = next((i for i,e in variants if e==self.cfg["model"]),variants[0][0])
                self.activate_clone(selected, keep_worker=selected==event["clone_voice"])
            elif kind == "error":
                self.clone_preparing = None
                dialog.failed(event["message"])
                self.inform(event["message"], True)
            elif kind in ("loading", "preparing_voice"):
                dialog.status.setText(tr("Подготавливаю признаки голоса локально…"))
            return
        if event.get("id") != self.active:
            if event.get("id") == self.preload_request and kind in ("done", "error"):
                self.preload_request = None
                self.regenerate_button.setEnabled(True)
                if not self.active:
                    self.state.setText("Голос готов к чтению")
                self.refresh_request_controls()
            if kind in ("audio","exported"):
                Path(event["path"]).unlink(missing_ok=True)
            if kind == "error" and relevant:
                self.inform(event["message"], True)
            return
        if self.export_job:
            if kind=='exported':self.save_export(event)
            elif kind=='generating':self.state.setText(f'Создаю аудиофайл · часть {event["index"]+1} из {event["total"]}')
            elif kind=='loading':self.state.setText("Загружаю модель для сохранения…")
            elif kind=='preparing_voice':self.state.setText("Подготавливаю голос для сохранения…")
            elif kind=='error':self.inform(event['message'],True);self.stop(advance=False)
            elif kind=='done' and not self.export_job.get('task'):
                self.inform("Создание аудиофайла прервано.",True);self.stop(advance=False)
            return
        if kind == "loading" and not self.paused:
            self.state.setText("Загружаю модель…")
        elif kind == "preparing_voice" and not self.paused:
            self.state.setText("Подготавливаю сохранённый голос…")
        elif kind == "voice_reference":
            logging.info("Speaker reference: %s", event["reference"])
        elif kind == "generating" and not self.playing_file and not self.paused:
            self.state.setText("Прослушивание черновика" if self.previewing else "Подготавливаю речь…")
        elif kind == "audio":
            logging.info("Audio timing: %s", {k: event[k] for k in ("id", "index", "seconds", "duration")})
            self.player.enqueue(event)
        elif kind == "done":
            self.generated = True
            self.player.finish(self.active)
            self.refresh_request_controls()
        elif kind == "error":
            self.inform(event["message"], True, recovery="logs")
            self.stop(advance=False)

    def audio_processed(self, identity):
        if self.worker and self.worker.state() == QProcess.ProcessState.Running:
            self.worker.write((json.dumps(dict(type="consumed", id=identity)) + "\n").encode())

    def playback_started(self, event):
        if event["id"] != self.active:
            return
        self.playing_file = event["path"]
        self.current_text.setText(event["text"])
        if not self.paused:
            caption = "Прослушиваю черновик" if self.previewing else "Читаю"
            self.state.setText(f'{caption} · часть {event["index"] + 1} из {event["total"]}')
            self.statusBar().showMessage(tr("Читаю · " + self.cfg["hotkey"]))
        self.current_text.setVisible(bool(self.current_text.full_text))
        self.refresh_request_controls()

    def playback_finished(self, identity):
        if identity == self.active:
            self.playing_file = None
            self.active = None
            self.state.setText("Прослушивание завершено" if self.previewing else "Чтение завершено")
            self.previewing = False
            self.statusBar().showMessage(tr(self.state.text()))
            self.last_activity = time.monotonic()
            self.next_queued()
            self.refresh_summary()

    def playback_error(self, message):
        if self.active:
            self.inform("Проверьте устройство вывода в настройках звука Windows и повторите чтение. " + message,
                        True, recovery="logs")
            self.stop(advance=False)

    def toggle_pause(self):
        if not self.active or self.export_job:
            return
        self.paused = not self.paused
        if self.paused:
            self.player.pause()
            self.state.setText("На паузе")
        elif self.playing_file:
            self.player.resume()
            self.state.setText("Прослушиваю черновик…" if self.previewing else "Читаю…")
        else:
            self.player.resume()
            self.state.setText("Прослушивание черновика" if self.previewing else "Подготавливаю речь…")
        self.refresh_summary()
        self.statusBar().showMessage(tr(self.state.text()))

    def stop(self, checked=False, advance=True):
        exporting = self.export_job is not None
        if exporting or self.preload_request is not None:
            advance = False
        if self.export_job and self.export_job.get('task'):self.export_job['task'].cancel.set()
        self.export_job=None
        had_active = self.active is not None
        self.active = None
        self.paused = False
        self.generated = False
        self.player.stop()
        paths = [item["path"] for item in self.audio_queue]
        if self.playing_file:
            paths.append(self.playing_file)
        self.audio_queue.clear()
        self.playing_file = None
        for path in paths:
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                pass
        if (had_active or self.preload_request is not None) and self.worker:
            if self.cfg["model"] == "omni" or CATALOG[self.cfg["model"]].get("backend"):
                # Omni's diffusion call has no cancellation hook; release its process.
                process, self.worker = self.worker, None
                process.kill()
                self.commands.clear()
                self.loaded_model = None
                self.model_state.setText(tr("Модель выгружена после остановки"))
            else:
                self.commands.append(dict(type="cancel"))
                self.flush_commands()
        self.preload_request = None
        self.regenerate_button.setEnabled(True)
        self.set_operation_progress("Обработка прервана из-за ошибки" if self.last_error else "Обработка остановлена", 0, 1)
        outcome = ("Операция не выполнена" if self.last_error else "Сохранение отменено" if exporting
                   else "Чтение остановлено" if had_active else "Готово к чтению")
        self.previewing = False
        self.state.setText(outcome)
        self.statusBar().showMessage(tr(outcome))
        self.last_activity = time.monotonic()
        if advance:
            self.next_queued()
        self.refresh_summary()

    def next_queued(self):
        if not self.active and self.queue_list.count():
            item = self.queue_list.takeItem(0)
            self.start_text(item.data(Qt.ItemDataRole.UserRole))

    def remove_queued(self):
        row = self.queue_list.currentRow()
        if row >= 0:
            self.queue_list.takeItem(row)
        self.refresh_summary()

    def clear_queue(self):
        self.queue_list.clear()
        self.refresh_summary()

    def refresh_summary(self):
        kind = CATALOG[self.cfg["model"]].get("kind", "custom")
        if self.cfg["clone_voice"]:
            try:
                name = clone_profile(self.cfg["clone_voice"])["name"]
            except (ValueError, OSError):
                name = "Голос из записи недоступен"
            manner = "Манера из голосового образца"
        elif kind == "design":
            name = self.available_presets().get(self.cfg["voice_preset"], {}).get("name", "Голос по своему описанию")
            manner = STYLES[self.cfg["style"]][0]
        elif kind == "omni":
            name = "Голос по атрибутам: " + self.cfg["omni_attributes"]
            manner = "Манера созданного образца"
        elif kind == "clone":
            name = "Голос ещё не выбран"
            manner = "Добавьте голос из записи в библиотеке"
        else:
            name = self.cfg["voice"]
            manner = STYLES[self.cfg["style"]][0] if self.cfg["model"] == "qwen17" else "Манера готового голоса"
        self.active_voice.setText(name if self.cfg["clone_voice"] or str(self.cfg["voice_preset"]).startswith("user:") else tr(name))
        detail = tr(CATALOG[self.cfg["model"]]["name"]) + " · " + tr(manner)
        if kind in ("custom", "external") and not self.cfg["clone_voice"]:
            detail = model_voices(self.cfg["model"]).get(self.cfg["voice"],self.cfg["voice"]) + "\n" + detail
        self.active_voice_detail.setText(tr(detail))
        self.active_voice.setAccessibleDescription(tr("Применённый голос · " + detail))
        if str(self.cfg["voice_preset"]).startswith("user:") and kind != "design":
            preset = user_presets().get(self.cfg["voice_preset"])
            if preset:
                self.active_voice_detail.setText(tr(detail + "\nПресет: " + preset["name"]))
        self.shortcut_hint.setText(tr("Озвучить выделение · " + self.cfg["hotkey"]))
        queued = self.queue_list.count()
        self.queue_card.setVisible(self.cfg["mode"] == "queue" or queued > 0)
        self.queue_title.setText(tr(f"Очередь · {queued}"))
        self.queue_list.setVisible(bool(queued))
        self.remove_queue_button.setVisible(self.queue_list.currentRow() >= 0)
        self.clear_queue_button.setVisible(bool(queued))
        self.queue_hint.setVisible(not queued)
        self.result_detail.setVisible(bool(self.result_detail.full_text) and not self.active and not self.last_error)
        self.update_reading_panels()
        self.model_available = installed(self.cfg["model"])
        files_missing = not self.model_available
        recording_missing = kind == "clone" and name in ("Голос ещё не выбран", "Голос из записи недоступен")
        self.setup_required = files_missing or recording_missing
        self.setup_card.setVisible(self.setup_required)
        self.setup_message.setText(tr("Нужно скачать модель" if files_missing else "Для Qwen3 Base нужен голос из записи"))
        self.setup_button.setText(tr("Открыть файлы модели" if files_missing else "Выбрать или добавить запись…"))
        self.setup_button.setToolTip(tr("Модель скачивается один раз для локальной озвучки." if files_missing else
                                   "Откройте свои записи, чтобы выбрать готовый голос или добавить новый."))
        self.refresh_request_controls()

    def preload(self):
        if not installed(self.cfg["model"]):
            self.inform("Сначала скачайте модель.", True)
            self.navigate(1)
            return
        if self.active:
            return
        if self.cfg["model"] == "qwen-base" and not self.cfg["clone_voice"]:
            return
        if self.preload_request is not None:
            self.commands.append(dict(type="cancel"))
            self.flush_commands()
        self.request += 1
        self.preload_request = self.request
        self.begin_operation("Запуск подготовки модели…")
        self.state.setText("Готовлю быстрый старт…")
        self.send(dict(type="preload", id=self.request, **{key: self.cfg[key] for key in
            ("model", "voice", "style", "emotion_strength", "style_prompt", "voice_description", "omni_attributes", "pronunciation", "clone_voice", "narrator_id")}))
        self.model_state.setText(tr("Загружаю модель…"))
        self.last_activity = time.monotonic()

    def unload(self, checked=False, *, automatic=False):
        if self.active or self.queue_list.count() or self.clone_preparing:
            self.inform("Остановите чтение и очистите очередь перед выгрузкой модели.", True)
            return
        self.commands.clear()
        if self.worker:
            self.commands.append(dict(type="cancel"))
            self.request += 1
            self.send(dict(type="unload", id=self.request))
            self.model_state.setText(tr("Выгружаю модели…"))
        else:
            self.model_state.setText(tr("Модель не загружена"))
        self.preload_request = None
        self.regenerate_button.setEnabled(True)
        self.loaded_model = None
        if not automatic:
            self.state.setText("Выгружаю модели…" if self.worker else "Модель загрузится при первом чтении")
            self.result_detail.hide()
        self.refresh_request_controls()
        self.last_activity = time.monotonic()

    def idle_check(self):
        if self.clone_preparing:
            return
        minutes = self.cfg["idle_minutes"]
        if minutes and self.loaded_model and not self.active and not self.queue_list.count():
            if time.monotonic() - self.last_activity >= minutes * 60:
                self.unload(automatic=True)

    def refresh_catalog(self):
        if hasattr(self,"model_picker"):
            self.model_picker.blockSignals(True)
            self.model_picker.setCurrentIndex(self.model_picker.findData(self.cfg["model"]))
            self.model_picker.blockSignals(False)
            self.refresh_clones()
            clonable=self.cfg["model"] in ("qwen-base","omni") or CATALOG[self.cfg["model"]].get("clone",False)
            self.own_voice_toggle.setVisible(clonable)
            self.own_voice_section.setVisible(clonable and self.own_voice_toggle.isChecked())
            self.own_voice_toggle.setText(tr("Мои записи для этой модели · " + str(self.clone_list.count())))
        self.refresh_presets_library()
        self.asr_shortcut.setVisible(False)
        for key, (info, progress, download, choose, delete) in self.catalog_rows.items():
            info.parentWidget().setVisible(True)
            available = installed(key)
            downloading = key in self.downloads
            download.setText(tr("Отменить скачивание" if downloading else "Скачана" if available else "Скачать"))
            download.setEnabled(downloading or not available)
            choose.setEnabled(available and self.cfg["model"] != key)
            choose.setText(tr("Выбрана" if self.cfg["model"] == key else "Использовать"))
            delete.setEnabled((MODELS / key).exists() and not downloading)
            if not downloading:
                info.setText(tr(("Скачана · " if available else "Не скачана · ") + "Hugging Face · " + CATALOG[key]["repo"]))
        self.refresh_style_controls()
        self.refresh_summary()

    def download(self, key):
        if key in self.downloads:
            self.downloads[key].cancel.set()
            self.catalog_rows[key][0].setText(tr("Отменяю скачивание…"))
            return
        info, bar, *_ = self.catalog_rows[key]
        bar.setValue(0)
        bar.show()
        last_percent = [-1]
        def run(task):
            def progress(percent, filename):
                if percent != last_percent[0]:
                    last_percent[0] = percent
                    task.signals.progress.emit(percent, filename)
            download_model(key, progress, task.cancel)
            return key
        def finish(message=None):
            self.downloads.pop(key, None)
            bar.hide()
            self.refresh_catalog()
            if message:
                info.setText(tr(message[:200]))
                self.inform(message, True)
            else:
                self.inform(CATALOG[key]["name"] + " скачана. Можно прослушать голоса.")
                if self.cfg["preload"] and self.cfg["model"] == key:
                    self.preload()
        task = self.background(run, lambda result: finish(), finish,
                               lambda percent, filename: (bar.setValue(percent), info.setText(tr(f"{percent}% · {filename}"))))
        self.downloads[key] = task
        self.refresh_catalog()

    def choose_model(self, key):
        if CATALOG[key].get("hidden"):
            return
        self.stop(advance=False)
        self.commands.clear()
        if not self.worker:
            self.loaded_model = None
            self.model_state.setText(tr("Модель не загружена"))
        fields=("voice","clone_voice","voice_preset","narrator_id","style","emotion_strength","style_prompt","voice_description","omni_attributes","pitch","pronunciation")
        profiles=self.model_profiles
        profiles[self.cfg["model"]]={field:self.cfg[field] for field in fields}
        saved=profiles.get(key,{})
        if not isinstance(saved,dict):saved={}
        values={field:saved.get(field,DEFAULTS[field]) if isinstance(saved.get(field,DEFAULTS[field]),type(DEFAULTS[field])) else DEFAULTS[field] for field in fields}
        for field in ("emotion_strength","pitch"):
            if isinstance(saved.get(field),(int,float)) and not isinstance(saved[field],bool):values[field]=saved[field]
        values["emotion_strength"]=max(0,min(100,values["emotion_strength"]))
        values["pitch"]=max(-6,min(6,values["pitch"]))
        for field in fields:
            if isinstance(values[field],str):values[field]=values[field][:1000]
        if values["style"] not in STYLES:values["style"]="neutral"
        if values["pronunciation"] not in ("smooth","strict"):values["pronunciation"]="smooth"
        if not re.fullmatch(r"[a-f0-9]{32}|",values["narrator_id"]):values["narrator_id"]=""
        if values["voice_preset"] not in ("custom", *self.available_presets()):values["voice_preset"]="custom"
        bank=model_voices(key)
        if bank and values["voice"] not in bank:values["voice"]=next(iter(bank))
        if values["clone_voice"]:
            try:
                if clone_profile(values["clone_voice"])["engine"] != key:values["clone_voice"]=""
            except ValueError:values["clone_voice"]=""
        self.cfg.update(model=key,**values)
        self.persist()
        self.discard_voice_draft()
        self.shortcut_hint.setText(tr(self.cfg["hotkey"] + " · " + CATALOG[key]["name"]))
        self.refresh_catalog()
        self.inform("Выбрана " + CATALOG[key]["name"])
        if self.pages.currentIndex() == 0:
            self.navigate(2)
        if self.cfg["preload"] and installed(key) and (CATALOG[key].get("kind") != "clone" or self.cfg["clone_voice"]):
            self.preload()

    def resolve_reading_setup(self):
        if not installed(self.cfg["model"]):
            self.open_models()
        else:
            self.own_voice_toggle.setChecked(True)
            self.navigate(2)
            self.own_voice_toggle.setFocus()

    def open_models(self):
        self.navigate(3)
        self.model_details_toggle.setChecked(True)
        self.model_details_toggle.setFocus()
        self.settings_scroll.ensureWidgetVisible(self.model_details_toggle)

    def delete_model(self, key):
        answer = QMessageBox.question(self, tr("Удалить модель?"),
            tr(CATALOG[key]["name"] + " будет удалена с диска. Её можно скачать снова."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.loaded_model == key or (self.worker and self.cfg["model"] == key):
            self.stop(advance=False)
            if self.worker:
                process, self.worker = self.worker, None
                process.kill()
                # Delete asynchronously after Windows releases the weight file handles.
                process.finished.connect(lambda: self.delete_files(key))
                self.loaded_model = None
                self.model_state.setText(tr("Модель не загружена"))
                return
        self.delete_files(key)

    def delete_files(self, key):
        def run(task):
            target = (MODELS / key).resolve()
            if target.parent != MODELS.resolve() or key not in CATALOG:
                raise ValueError("Недопустимый путь модели")
            shutil.rmtree(target)
        self.background(run, lambda result: (self.refresh_catalog(), self.inform("Модель удалена.")))

    def closeEvent(self, event):
        if self.playback_settings_timer.isActive():
            self.save_settings()
        self.panel_timer.stop()
        self.save_workspace()
        if not self.quitting and self.cfg["close_to_tray"] and QSystemTrayIcon.isSystemTrayAvailable():
            event.ignore()
            self.hide()
        else:
            self.quit_app()
            event.accept()

    def quit_app(self):
        if self.playback_settings_timer.isActive():
            self.save_settings()
        self.panel_timer.stop()
        self.save_workspace()
        self.quitting = True
        if self.clone_dialog and not self.clone_dialog.closed:
            self.clone_dialog.reject()
        for task in self.tasks:
            task.cancel.set()
        self.stop(advance=False)
        if self.worker:
            self.worker.kill()
            self.worker.waitForFinished(2000)
        user32.UnregisterHotKey(None, 1)
        self.tray.hide()
        self.player.close()
        QApplication.instance().quit()


def main():
    application = QApplication(sys.argv)
    application.setApplicationName("Local Text Narration")
    application.setQuitOnLastWindowClosed(False)
    application.setStyle("Fusion")
    application.setPalette(dark_palette())
    application.setFont(QFont("Segoe UI", 10))
    application.setStyleSheet(STYLE)
    socket = QLocalSocket()
    socket.connectToServer("LocalTextNarration-v1")
    if socket.waitForConnected(300):
        socket.write(b"show")
        socket.waitForBytesWritten(300)
        return
    QLocalServer.removeServer("LocalTextNarration-v1")
    server = QLocalServer(application)
    server.listen("LocalTextNarration-v1")
    window = Window()
    def second_instance():
        client = server.nextPendingConnection()
        if client:
            client.close()
            client.deleteLater()
        window.show_window()
    server.newConnection.connect(second_instance)
    if "--autostart" not in sys.argv or not window.cfg["start_in_tray"] or not QSystemTrayIcon.isSystemTrayAvailable():
        window.show()
        QTimer.singleShot(0, window.show_window)
    sys.exit(application.exec())


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("Application startup failed")
        raise
