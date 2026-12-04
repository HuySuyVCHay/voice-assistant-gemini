"""Мини-ПИПКА: маленький кубик поверх всех окон в углу экрана.

Клик — бросить кубик и сказать команду, двойной клик — открыть главное окно,
перетаскивание — переставить, правый клик — меню."""

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QLabel, QMenu, QVBoxLayout, QWidget

from pipka.dice import DiceWidget
from pipka.system import FONT

DRAG_DISTANCE = 6


class MiniWindow(QWidget):
    talk = Signal()            # клик: хочу сказать команду
    open_main = Signal()       # двойной клик: открыть ПИПКУ
    quit_requested = Signal()  # меню → «Выход»
    hide_requested = Signal()  # меню → «Скрыть мини-кубик»

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("ПИПКА")
        self.setFixedSize(176, 214)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 8, 13, 10)
        layout.setSpacing(2)

        self.dice = DiceWidget(compact=True)
        self.dice.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(self.dice, 0, Qt.AlignmentFlag.AlignHCenter)

        self.label = QLabel("Нажми и скажи")
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setWordWrap(True)
        self.label.setStyleSheet(f"color:#efe9da;font-family:'{FONT}';font-size:9pt;"
                                 "background:transparent;")
        self.label.setFixedHeight(34)
        layout.addWidget(self.label)

        self._press_pos = None
        self._drag_offset = None
        self._dragged = False
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.timeout.connect(self.talk.emit)

        self._text_timer = QTimer(self)
        self._text_timer.setSingleShot(True)
        self._text_timer.timeout.connect(lambda: self.label.setText("Нажми и скажи"))

    def place_default(self):
        """В правый нижний угол экрана, над панелью задач."""
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - self.width() - 16, screen.bottom() - self.height() - 16)

    def show_text(self, text, seconds=6):
        self.label.setText(text if len(text) <= 60 else text[:57] + "…")
        self._text_timer.start(int(seconds * 1000))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(232, 182, 76, 150), 1.5))
        painter.setBrush(QColor(12, 14, 18, 225))
        painter.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 22, 22)
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._drag_offset = self._press_pos - self.frameGeometry().topLeft()
            self._dragged = False

    def mouseMoveEvent(self, event):
        if self._press_pos is None:
            return
        position = event.globalPosition().toPoint()
        if (position - self._press_pos).manhattanLength() > DRAG_DISTANCE:
            self._dragged = True
        if self._dragged:
            self.move(position - self._drag_offset)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self._dragged:
            # ждём чуть-чуть: вдруг это двойной клик
            self._click_timer.start(QGuiApplication.styleHints().mouseDoubleClickInterval())
        self._press_pos = None

    def mouseDoubleClickEvent(self, event):
        self._click_timer.stop()
        self.open_main.emit()

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.addAction("🎲  Открыть ПИПКУ", self.open_main.emit)
        menu.addAction("🎤  Сказать команду", self.talk.emit)
        menu.addSeparator()
        menu.addAction("Скрыть мини-кубик", self.hide_requested.emit)
        menu.addAction("Выход", self.quit_requested.emit)
        menu.exec(event.globalPos())

    def keep_on_screen(self):
        """Если окно оказалось за краем экрана (сменился монитор) — вернуть в угол."""
        visible = any(s.availableGeometry().intersects(self.frameGeometry())
                      for s in QGuiApplication.screens())
        if not visible:
            self.place_default()
