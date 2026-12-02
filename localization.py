import json
import re
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QSignalBlocker, Qt, QTranslator
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QAbstractButton, QComboBox, QDockWidget, QLabel, QLineEdit,
                               QListWidget, QPlainTextEdit, QSpinBox, QStatusBar, QTabWidget,
                               QToolBar, QWidget)


LANGUAGE = "ru"
PARAMETER = re.compile(r"\{(\d+)\}")


@lru_cache(maxsize=1)
def catalog():
    return json.loads(Path(__file__).with_name("locale-en.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=2)
def lookup(source):
    entries = catalog().items()
    if source == "en":
        entries = [(en, ru) for ru, en in entries]
    exact, patterns = {}, []
    for key, value in entries:
        fields = PARAMETER.findall(key)
        if not fields:
            exact.setdefault(key, value)
            continue
        if sorted(fields) != sorted(PARAMETER.findall(value)):
            continue
        chunks = PARAMETER.split(key)
        regex = "".join(re.escape(chunk) if i % 2 == 0 else f"(?P<p{chunk}>.*?)"
                        for i, chunk in enumerate(chunks))
        patterns.append((sum(map(len, chunks[::2])), re.compile(regex, re.DOTALL), value))
    return exact, sorted(patterns, key=lambda row: row[0], reverse=True)


def translate(text, source="ru"):
    if not isinstance(text, str) or not text or source == LANGUAGE:
        return text
    exact, patterns = lookup(source)
    result = exact.get(text)
    if result is None and text != text.strip() and text.strip() in exact:
        return text[:len(text) - len(text.lstrip())] + exact[text.strip()] + text[len(text.rstrip()):]
    if result is None and "\n" in text:
        result = exact.get(" ".join(text.split()))
    if result is not None:
        return result
    for _, pattern, template in patterns:
        match = pattern.fullmatch(text)
        if match:
            return PARAMETER.sub(lambda n: exact.get(match["p" + n[1]], match["p" + n[1]]), template)
    return text


def set_language(app, language):
    global LANGUAGE
    LANGUAGE = language
    if hasattr(app, "locale_translator"):
        app.removeTranslator(app.locale_translator)
    app.locale_translator = QTranslator(app)
    if language == "ru" and app.locale_translator.load(
        "qtbase_ru", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    ):
        app.installTranslator(app.locale_translator)


def update_widgets(root, source):
    def update(getter, setter):
        original = getter()
        updated = translate(original, source)
        if updated != original:
            setter(updated)

    for widget in [root, *root.findChildren(QWidget)]:
        update(widget.accessibleName, widget.setAccessibleName)
        if not hasattr(widget, "full_text"):
            update(widget.toolTip, widget.setToolTip)
            update(widget.accessibleDescription, widget.setAccessibleDescription)
        if hasattr(widget, "full_text"):
            widget.update_elision()
        elif isinstance(widget, (QLabel, QAbstractButton)) and not widget.property("verbatim"):
            update(widget.text, widget.setText)
        if isinstance(widget, (QDockWidget, QToolBar)):
            update(widget.windowTitle, widget.setWindowTitle)
        elif isinstance(widget, QComboBox) and widget.objectName() != "interfaceLanguage":
            with QSignalBlocker(widget):
                for i in range(widget.count()):
                    key = widget.itemData(i)
                    if not (isinstance(key, str) and key.startswith("user:")):
                        widget.setItemText(i, translate(widget.itemText(i), source))
                    tip = widget.itemData(i, Qt.ItemDataRole.ToolTipRole)
                    if isinstance(tip, str):
                        widget.setItemData(i, translate(tip, source), Qt.ItemDataRole.ToolTipRole)
        elif isinstance(widget, QListWidget) and widget.accessibleName() not in ("Ожидающие фрагменты", "Queued fragments"):
            for i in range(widget.count()):
                item = widget.item(i)
                update(item.text, item.setText)
                update(item.toolTip, item.setToolTip)
        elif isinstance(widget, QTabWidget):
            for i in range(widget.count()):
                widget.setTabText(i, translate(widget.tabText(i), source))
        elif isinstance(widget, (QLineEdit, QPlainTextEdit)):
            update(widget.placeholderText, widget.setPlaceholderText)
        elif isinstance(widget, QSpinBox):
            update(widget.suffix, widget.setSuffix)
            update(widget.specialValueText, widget.setSpecialValueText)
        elif isinstance(widget, QStatusBar):
            update(widget.currentMessage, widget.showMessage)
    for action in root.findChildren(QAction):
        update(action.text, action.setText)
        update(action.toolTip, action.setToolTip)
