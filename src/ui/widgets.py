from __future__ import annotations

from pathlib import Path
from typing import List

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QKeyEvent,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import QAbstractItemView, QListWidget


def extract_pdf_paths_from_urls(urls) -> List[Path]:
    """ドロップされたURL一覧からPDFファイルを抽出する（フォルダドロップにも対応）。"""
    found: List[Path] = []
    for url in urls:
        if not url.isLocalFile():
            continue
        p = Path(url.toLocalFile())
        if p.is_file() and p.suffix.lower() == ".pdf":
            found.append(p)
        elif p.is_dir():
            pdfs = sorted(
                (child for child in p.iterdir() if child.is_file() and child.suffix.lower() == ".pdf"),
                key=lambda x: x.name.lower(),
            )
            found.extend(pdfs)
    return found


class SongListWidget(QListWidget):
    """外部PDFのドラッグ＆ドロップ追加と、内部ドラッグによる順番並べ替えの両対応リスト。"""

    files_dropped = Signal(list)
    order_changed = Signal()
    delete_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("SongList")
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDropIndicatorShown(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSpacing(2)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            if extract_pdf_paths_from_urls(event.mimeData().urls()):
                event.acceptProposedAction()
                return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls():
            paths = extract_pdf_paths_from_urls(event.mimeData().urls())
            if paths:
                self.files_dropped.emit(paths)
                event.acceptProposedAction()
            return
        super().dropEvent(event)
        self.order_changed.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_requested.emit()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self.count() == 0:
            painter = QPainter(self.viewport())
            painter.save()
            painter.setPen(QColor("#94A3B8"))
            font = painter.font()
            font.setPointSize(11)
            font.setBold(True)
            painter.setFont(font)
            rect = self.viewport().rect().adjusted(24, 24, -24, -24)
            painter.drawText(
                rect,
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                "ここにPDFファイルをドラッグ＆ドロップ\n\n"
                "（複数ファイル・フォルダもまとめて追加できます）\n"
                "または左下の「＋ PDFを追加」をクリック",
            )
            painter.restore()
