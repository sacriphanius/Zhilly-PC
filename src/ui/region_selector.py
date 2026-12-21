import sys
import tempfile

from PyQt5.QtCore import QPoint, QRect, Qt
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import QApplication, QWidget


class RegionSelector(QWidget):
    def __init__(self, out_path: str) -> None:
        super().__init__()
        self._out_path = out_path
        self._origin: QPoint | None = None
        self._current: QPoint | None = None

        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setCursor(Qt.CrossCursor)
        geo = QApplication.primaryScreen().geometry()
        self.setGeometry(geo)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            print("CANCELLED", flush=True)
            QApplication.quit()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._origin = event.pos()
            self._current = event.pos()
            self.update()
        elif event.button() == Qt.RightButton:
            print("CANCELLED", flush=True)
            QApplication.quit()

    def mouseMoveEvent(self, event) -> None:
        if self._origin is not None:
            self._current = event.pos()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._origin is not None and self._current is not None:
            rect = QRect(self._origin, self._current).normalized()
            self.hide()
            QApplication.processEvents()
            if rect.width() >= 12 and rect.height() >= 12:
                screen = QApplication.primaryScreen()
                pix = screen.grabWindow(0, rect.x(), rect.y(), rect.width(), rect.height())
                pix.save(self._out_path, "PNG")
                print(f"OK:{self._out_path}", flush=True)
            else:
                print("CANCELLED", flush=True)
            QApplication.quit()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(5, 10, 20, 95))
        if self._origin is not None and self._current is not None:
            rect = QRect(self._origin, self._current).normalized()
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            p.fillRect(rect, Qt.transparent)
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            p.setPen(QPen(QColor("#00f0ff"), 2.0))
            p.drawRect(rect)


def main() -> None:
    app = QApplication(sys.argv)
    if len(sys.argv) > 1:
        out_path = sys.argv[1]
    else:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            out_path = tf.name
    w = RegionSelector(out_path)
    w.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
