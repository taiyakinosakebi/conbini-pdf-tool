from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..models import ProcessResult, StorePreset


class ResultDialog(QDialog):
    """処理完了後に、出力ファイル一覧・ページ数・容量・警告を分かりやすく表示するダイアログ。"""

    def __init__(
        self,
        result: ProcessResult,
        store: StorePreset,
        output_dir: Path,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("PDF作成が完了しました")
        self.setMinimumSize(680, 420)
        self._output_dir = output_dir

        self._build_ui(result, store)

    def _build_ui(self, result: ProcessResult, store: StorePreset) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.setContentsMargins(16, 16, 16, 16)

        # サマリーカード
        summary_card = QFrame()
        summary_card.setObjectName("Card")
        s_layout = QVBoxLayout(summary_card)
        s_layout.setContentsMargins(14, 12, 14, 12)
        s_layout.setSpacing(6)

        in_mb = result.total_input_bytes / (1024 * 1024)
        out_mb = result.total_output_bytes / (1024 * 1024)
        title_lbl = QLabel(
            f"出力完了: {len(result.chunks)} ファイル作成（対象: {store.name}）"
        )
        title_lbl.setObjectName("AppTitle")
        s_layout.addWidget(title_lbl)

        flags = []
        flags.append(f"合計 {result.total_input_songs} 曲")
        flags.append(f"容量 {in_mb:.2f} MB → {out_mb:.2f} MB")
        if result.used_compression:
            flags.append("簡易圧縮あり")
        if result.was_split:
            flags.append(f"曲の区切りで {len(result.chunks)} 分割")

        meta_lbl = QLabel("  /  ".join(flags))
        meta_lbl.setObjectName("MutedText")
        s_layout.addWidget(meta_lbl)
        root.addWidget(summary_card)

        # 警告エリア（必要な場合のみ）
        if result.warnings:
            warn_frame = QFrame()
            warn_frame.setStyleSheet(
                "background-color: #FFFBEB; border: 1px solid #F59E0B; border-radius: 8px;"
            )
            w_layout = QVBoxLayout(warn_frame)
            w_layout.setContentsMargins(12, 10, 12, 10)
            w_lbl = QLabel("⚠ ご確認事項:\n" + "\n".join(f"・{w}" for w in result.warnings))
            w_lbl.setWordWrap(True)
            w_lbl.setStyleSheet("color: #92400E; font-weight: 600;")
            w_layout.addWidget(w_lbl)
            root.addWidget(warn_frame)

        # 出力ファイル一覧テーブル
        table = QTableWidget(len(result.chunks), 5)
        table.setHorizontalHeaderLabels(["ファイル名", "含まれる曲", "ページ数", "サイズ", "判定"])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)

        for row, chunk in enumerate(result.chunks):
            name_item = QTableWidgetItem(chunk.output_path.name)
            songs_text = "、".join(chunk.song_titles)
            if chunk.compressed_song_titles:
                songs_text += f"  [圧縮: {len(chunk.compressed_song_titles)}曲]"
            songs_item = QTableWidgetItem(songs_text)

            page_text = f"{chunk.total_pages}p"
            if chunk.blank_pages_inserted > 0:
                page_text += f" (白紙+{chunk.blank_pages_inserted})"
            page_item = QTableWidgetItem(page_text)
            page_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            size_item = QTableWidgetItem(f"{chunk.file_size_mb:.2f} MB")
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            status_item = QTableWidgetItem("OK (上限内)" if chunk.within_limits else "上限超過")
            status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if chunk.within_limits:
                status_item.setForeground(QColor("#15803D"))
            else:
                status_item.setForeground(QColor("#B45309"))

            table.setItem(row, 0, name_item)
            table.setItem(row, 1, songs_item)
            table.setItem(row, 2, page_item)
            table.setItem(row, 3, size_item)
            table.setItem(row, 4, status_item)

        table.resizeRowsToContents()
        root.addWidget(table, 1)

        # ボタン行
        btn_row = QHBoxLayout()
        open_btn = QPushButton("出力フォルダを開く")
        open_btn.setObjectName("PrimaryButton")
        open_btn.clicked.connect(self._open_folder)

        close_btn = QPushButton("閉じる")
        close_btn.clicked.connect(self.accept)

        btn_row.addStretch()
        btn_row.addWidget(open_btn)
        btn_row.addWidget(close_btn)
        root.addLayout(btn_row)

    def _open_folder(self) -> None:
        if self._output_dir.exists():
            os.startfile(str(self._output_dir))
