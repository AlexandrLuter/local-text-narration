from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPalette, QPen
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QFrame, QListView, QSlider, QStyle, QStyleOptionSlider, QVBoxLayout, QWidget


class FieldComboBox(QComboBox):
    """Use a themed Qt list anchored to the outer edge of the field."""

    def __init__(self):
        super().__init__()
        self._popup = ChoicePopup(self)

    def view(self):
        return self._popup.rows

    def showPopup(self):
        if self.count() and self.isEnabled():
            self._popup.open_at_field()

    def hidePopup(self):
        if self._popup.isVisible():
            self._popup.hide()
        else:
            super().hidePopup()

    def select_popup_row(self, index):
        if not index.isValid() or not index.flags() & Qt.ItemFlag.ItemIsEnabled:
            return
        self.hidePopup()
        self.setCurrentIndex(index.row())
        self.activated.emit(index.row())
        self.textActivated.emit(self.currentText())


class ChoicePopup(QFrame):
    def __init__(self, field):
        super().__init__(field, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        self.field = field
        self.setObjectName("choicePopup")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
        self.rows = QListView(self)
        self.rows.setAccessibleName(field.accessibleName())
        self.rows.setFrameShape(QFrame.Shape.NoFrame)
        self.rows.setMouseTracking(True)
        self.rows.setUniformItemSizes(True)
        self.rows.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.rows.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.rows.clicked.connect(field.select_popup_row)
        self.rows.installEventFilter(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.addWidget(self.rows)

    def paintEvent(self, event):
        palette = self.field.palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(palette.color(QPalette.ColorRole.Midlight), 1))
        painter.setBrush(palette.color(QPalette.ColorRole.AlternateBase))
        radius = 13 if palette.color(QPalette.ColorRole.Window).lightness() > 175 else 9
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), radius, radius)

    def open_at_field(self):
        self.rows.setModel(self.field.model())
        self.rows.setModelColumn(self.field.modelColumn())
        self.rows.setRootIndex(self.field.rootModelIndex())
        self.rows.setAccessibleName(self.field.accessibleName())
        index = self.field.model().index(self.field.currentIndex(), self.field.modelColumn(), self.rows.rootIndex())
        self.rows.setCurrentIndex(index)
        screen = self.field.screen().availableGeometry()
        below = self.field.mapToGlobal(QPoint(0, self.field.height() + 4))
        top = self.field.mapToGlobal(QPoint(0, -4)).y()
        room_below = screen.bottom() - below.y() + 1
        room_above = top - screen.top()
        row = max(31, self.rows.sizeHintForRow(0))
        desired = row * min(self.field.count(), 8) + 10
        opens_down = room_below >= min(desired, row * 3 + 10) or room_below >= room_above
        height = min(desired, room_below if opens_down else room_above)
        width = min(max(self.field.width(), min(self.rows.sizeHintForColumn(0) + 18, self.field.width() + 100)), screen.width())
        x = max(screen.left(), min(below.x(), screen.right() - width + 1))
        if height > 0:
            self.setGeometry(x, below.y() if opens_down else top - height, width, height)
            self.show()
            self.rows.setFocus(Qt.FocusReason.PopupFocusReason)
            self.rows.scrollTo(index)

    def eventFilter(self, source, event):
        if source is self.rows and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
                self.field.select_popup_row(self.rows.currentIndex())
                return True
            if key == Qt.Key.Key_Escape:
                self.hide()
                return True
            if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                self.hide()
                self.field.focusNextPrevChild(key == Qt.Key.Key_Tab)
                return True
        return super().eventFilter(source, event)

    def hideEvent(self, event):
        super().hideEvent(event)
        QComboBox.hidePopup(self.field)


class VolumeSlider(QSlider):
    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.keyboard_focus = False

    def focusInEvent(self, event):
        self.keyboard_focus = event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        super().focusInEvent(event)
        self.update()

    def keyPressEvent(self, event):
        self.keyboard_focus = True
        super().keyPressEvent(event)
        self.update()

    def paintEvent(self, event):
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        handle = self.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, self
        )
        position = QPointF(handle.center())
        left, right = handle.width() / 2, self.width() - handle.width() / 2
        palette = self.palette()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(palette.color(QPalette.ColorRole.Midlight), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(left, position.y()), QPointF(right, position.y()))
        accent = palette.color(QPalette.ColorRole.Highlight)
        painter.setPen(QPen(accent, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(left, position.y()), position)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        painter.drawEllipse(position, 6, 6)
        if self.hasFocus() and self.keyboard_focus:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(palette.color(QPalette.ColorRole.WindowText), 1.4))
            painter.drawEllipse(position, 8.5, 8.5)


class TransitionCover(QWidget):
    """Blend the old frame while controls on the new layout already accept input."""

    def __init__(self, parent, frame):
        super().__init__(parent)
        self.frame = frame
        self.opacity = 1.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setGeometry(parent.rect())

    def fade(self, value):
        self.opacity = value
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setOpacity(self.opacity)
        painter.drawPixmap(0, 0, self.frame)
