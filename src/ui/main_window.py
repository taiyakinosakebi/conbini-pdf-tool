from __future__ import annotations

import os
from pathlib import Path
from typing import List

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..config import load_config, save_config
from ..models import (
    AppConfig,
    CompressionMode,
    CompressionPreset,
    LimitBasis,
    PrintMode,
    ProcessResult,
    SongItem,
    StorePreset,
)
from ..pdf_engine import PdfProcessingError, estimate_plan, inspect_pdf, process_songs
from .result_dialog import ResultDialog
from .settings_dialog import SettingsDialog
from .widgets import SongListWidget, extract_pdf_paths_from_urls


class ProcessWorker(QThread):
    """UIを固まらせずにPDF結合・圧縮・分割を実行するワーカースレッド。"""

    progress = Signal(int, str)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        songs: List[SongItem],
        store: StorePreset,
        print_mode: PrintMode,
        config: AppConfig,
        output_dir: Path,
        output_prefix: str,
    ) -> None:
        super().__init__()
        self._songs = list(songs)
        self._store = store
        self._print_mode = print_mode
        self._config = config
        self._output_dir = output_dir
        self._output_prefix = output_prefix

    def run(self) -> None:
        try:
            result = process_songs(
                songs=self._songs,
                store=self._store,
                print_mode=self._print_mode,
                compression=self._config.compression,
                output_dir=self._output_dir,
                output_prefix=self._output_prefix,
                size_unit_base=self._config.size_unit_base,
                append_trailing_blank=self._config.append_trailing_blank_on_duplex,
                progress_cb=lambda pct, msg: self.progress.emit(pct, msg),
            )
            self.finished_ok.emit(result)
        except PdfProcessingError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"予期しないエラーが発生しました: {exc}")


class MainWindow(QMainWindow):
    """コンビニ印刷用PDFツールのメインウィンドウ。"""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("コンビニ印刷用PDFツール")
        self.setMinimumSize(940, 660)
        self.resize(1040, 720)
        self.setAcceptDrops(True)

        self._config: AppConfig = load_config()
        self._songs: List[SongItem] = []
        self._worker: ProcessWorker | None = None

        self._build_ui()
        self._apply_config_to_ui()
        self._refresh_song_list_display()
        self._update_preview()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 上部ヘッダー
        header = QFrame()
        header.setObjectName("HeaderBar")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(20, 12, 20, 12)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = QLabel("コンビニ印刷用PDFツール")
        title_lbl.setObjectName("AppTitle")
        sub_lbl = QLabel("複数の楽譜PDFを結合・両面用白紙挿入・簡易圧縮・自動分割（すべて端末内で完結）")
        sub_lbl.setObjectName("AppSubtitle")
        title_col.addWidget(title_lbl)
        title_col.addWidget(sub_lbl)
        h_layout.addLayout(title_col)
        h_layout.addStretch()

        self.settings_btn = QPushButton("上限・圧縮の詳細設定")
        self.settings_btn.clicked.connect(self._open_settings_dialog)
        h_layout.addWidget(self.settings_btn)
        outer.addWidget(header)

        # メイン2ペイン
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 14, 16, 14)
        body_layout.setSpacing(12)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_left_pane())
        splitter.addWidget(self._build_right_pane())
        splitter.setStretchFactor(0, 6)
        splitter.setStretchFactor(1, 5)
        body_layout.addWidget(splitter, 1)

        # 下部プログレス＆ステータスバー
        progress_row = QHBoxLayout()
        progress_row.setSpacing(10)
        self.status_label = QLabel("PDFを追加して設定を選び、「PDFを作成」を押してください。")
        self.status_label.setObjectName("MutedText")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedWidth(240)
        self.progress_bar.setVisible(False)

        progress_row.addWidget(self.status_label, 1)
        progress_row.addWidget(self.progress_bar)
        body_layout.addLayout(progress_row)

        outer.addWidget(body, 1)

    def _build_left_pane(self) -> QWidget:
        card = QFrame()
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        top_row = QHBoxLayout()
        lbl = QLabel("曲リスト（結合する順番）")
        lbl.setObjectName("SectionTitle")
        self.song_count_lbl = QLabel("0曲")
        self.song_count_lbl.setObjectName("MutedText")
        top_row.addWidget(lbl)
        top_row.addStretch()
        top_row.addWidget(self.song_count_lbl)
        layout.addLayout(top_row)

        hint = QLabel("リスト内をドラッグして順番を並べ替えられます。")
        hint.setObjectName("MutedText")
        layout.addWidget(hint)

        self.song_list = SongListWidget()
        self.song_list.files_dropped.connect(self._add_pdf_paths)
        self.song_list.order_changed.connect(self._sync_order_from_list)
        self.song_list.delete_requested.connect(self._remove_selected_songs)
        self.song_list.itemSelectionChanged.connect(self._update_list_buttons)
        layout.addWidget(self.song_list, 1)

        # リスト操作ボタン
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        self.add_btn = QPushButton("＋ PDFを追加")
        self.add_btn.clicked.connect(self._browse_add_pdfs)

        self.up_btn = QPushButton("↑ 上へ")
        self.up_btn.clicked.connect(lambda: self._move_selected(-1))

        self.down_btn = QPushButton("↓ 下へ")
        self.down_btn.clicked.connect(lambda: self._move_selected(1))

        self.remove_btn = QPushButton("削除")
        self.remove_btn.clicked.connect(self._remove_selected_songs)

        self.clear_btn = QPushButton("すべてクリア")
        self.clear_btn.setObjectName("DangerButton")
        self.clear_btn.clicked.connect(self._clear_all_songs)

        btn_row.addWidget(self.add_btn)
        btn_row.addStretch()
        btn_row.addWidget(self.up_btn)
        btn_row.addWidget(self.down_btn)
        btn_row.addWidget(self.remove_btn)
        btn_row.addWidget(self.clear_btn)
        layout.addLayout(btn_row)

        return card

    def _build_right_pane(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 0, 0, 0)
        layout.setSpacing(10)

        # 1. コンビニ選択カード
        store_card = QFrame()
        store_card.setObjectName("Card")
        sc_layout = QVBoxLayout(store_card)
        sc_layout.setContentsMargins(14, 12, 14, 12)
        sc_layout.setSpacing(8)

        sc_head = QHBoxLayout()
        sc_title = QLabel("1. コンビニ選択（上限プリセット）")
        sc_title.setObjectName("SectionTitle")
        sc_head.addWidget(sc_title)
        sc_head.addStretch()
        sc_layout.addLayout(sc_head)

        store_btn_grid = QGridLayout()
        store_btn_grid.setSpacing(6)
        self.store_btn_group = QButtonGroup(self)
        self.store_buttons: dict[str, QPushButton] = {}
        store_defs = (
            ("seven", "セブン-イレブン"),
            ("famima", "ファミリーマート"),
            ("lawson", "ローソン"),
            ("printsmash", "PrintSmash"),
        )
        for i, (store_id, label) in enumerate(store_defs):
            btn = QPushButton(label)
            btn.setObjectName("StoreButton")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _checked=False, sid=store_id: self._on_store_selected(sid))
            self.store_btn_group.addButton(btn)
            self.store_buttons[store_id] = btn
            store_btn_grid.addWidget(btn, i // 2, i % 2)
        sc_layout.addLayout(store_btn_grid)

        self.store_limit_badge = QLabel("")
        self.store_limit_badge.setObjectName("LimitBadge")
        self.store_limit_badge.setWordWrap(True)
        sc_layout.addWidget(self.store_limit_badge)
        layout.addWidget(store_card)

        # 2. 印刷方式カード
        print_card = QFrame()
        print_card.setObjectName("Card")
        pc_layout = QVBoxLayout(print_card)
        pc_layout.setContentsMargins(14, 12, 14, 12)
        pc_layout.setSpacing(6)

        pc_title = QLabel("2. 印刷方式")
        pc_title.setObjectName("SectionTitle")
        pc_layout.addWidget(pc_title)

        self.duplex_radio = QRadioButton("両面印刷（奇数ページの曲の後に白紙を自動挿入）")
        self.simplex_radio = QRadioButton("片面印刷（白紙は挿入しない）")
        self.duplex_radio.toggled.connect(self._on_print_mode_changed)
        pc_layout.addWidget(self.duplex_radio)
        pc_layout.addWidget(self.simplex_radio)
        layout.addWidget(print_card)

        # 3. 簡易圧縮カード
        comp_card = QFrame()
        comp_card.setObjectName("Card")
        cc_layout = QVBoxLayout(comp_card)
        cc_layout.setContentsMargins(14, 12, 14, 12)
        cc_layout.setSpacing(8)

        cc_title = QLabel("3. 簡易圧縮（グレースケール・解像度低下・コントラスト強調）")
        cc_title.setObjectName("SectionTitle")
        cc_layout.addWidget(cc_title)

        comp_row = QHBoxLayout()
        comp_row.setSpacing(8)

        self.comp_mode_combo = QComboBox()
        self.comp_mode_combo.addItem("自動（上限超過時のみ・スキャン優先）", CompressionMode.AUTO.value)
        self.comp_mode_combo.addItem("圧縮しない", CompressionMode.OFF.value)
        self.comp_mode_combo.addItem("常に圧縮する", CompressionMode.ALWAYS.value)
        self.comp_mode_combo.currentIndexChanged.connect(self._on_compression_changed)

        self.comp_preset_combo = QComboBox()
        self.comp_preset_combo.addItem("強さ: 標準", CompressionPreset.STANDARD.value)
        self.comp_preset_combo.addItem("強さ: 軽め（高画質）", CompressionPreset.LIGHT.value)
        self.comp_preset_combo.addItem("強さ: 強め（高圧縮）", CompressionPreset.STRONG.value)
        self.comp_preset_combo.addItem("強さ: カスタム", CompressionPreset.CUSTOM.value)
        self.comp_preset_combo.currentIndexChanged.connect(self._on_compression_changed)

        comp_row.addWidget(self.comp_mode_combo, 3)
        comp_row.addWidget(self.comp_preset_combo, 2)
        cc_layout.addLayout(comp_row)

        self.comp_detail_lbl = QLabel("")
        self.comp_detail_lbl.setObjectName("MutedText")
        cc_layout.addWidget(self.comp_detail_lbl)
        layout.addWidget(comp_card)

        # 4. 出力設定カード
        out_card = QFrame()
        out_card.setObjectName("Card")
        oc_layout = QVBoxLayout(out_card)
        oc_layout.setContentsMargins(14, 12, 14, 12)
        oc_layout.setSpacing(8)

        oc_title = QLabel("4. 出力先")
        oc_title.setObjectName("SectionTitle")
        oc_layout.addWidget(oc_title)

        dir_row = QHBoxLayout()
        self.output_dir_edit = QLineEdit()
        self.output_dir_edit.setPlaceholderText("未指定の場合は最初のPDFと同じフォルダに保存")
        self.output_dir_edit.textChanged.connect(self._on_output_changed)
        browse_dir_btn = QPushButton("参照...")
        browse_dir_btn.clicked.connect(self._browse_output_dir)
        dir_row.addWidget(self.output_dir_edit, 1)
        dir_row.addWidget(browse_dir_btn)
        oc_layout.addLayout(dir_row)

        prefix_row = QHBoxLayout()
        prefix_row.addWidget(QLabel("ファイル名:"))
        self.prefix_edit = QLineEdit()
        self.prefix_edit.setPlaceholderText("conbini_print")
        self.prefix_edit.textChanged.connect(self._on_output_changed)
        prefix_row.addWidget(self.prefix_edit, 1)
        self.open_folder_check = QCheckBox("完了後にフォルダを開く")
        self.open_folder_check.toggled.connect(self._on_output_changed)
        prefix_row.addWidget(self.open_folder_check)
        oc_layout.addLayout(prefix_row)
        layout.addWidget(out_card)

        # 5. リアルタイム見込みカード
        preview_card = QFrame()
        preview_card.setObjectName("PreviewCard")
        pv_layout = QVBoxLayout(preview_card)
        pv_layout.setContentsMargins(14, 10, 14, 10)
        pv_layout.setSpacing(4)

        self.preview_summary_lbl = QLabel("合計: 0曲")
        self.preview_summary_lbl.setObjectName("SectionTitle")
        self.preview_action_lbl = QLabel("PDFファイルを追加すると、処理見込みを表示します。")
        self.preview_action_lbl.setObjectName("MutedText")
        self.preview_action_lbl.setWordWrap(True)
        pv_layout.addWidget(self.preview_summary_lbl)
        pv_layout.addWidget(self.preview_action_lbl)
        layout.addWidget(preview_card)

        # 実行ボタン
        self.run_btn = QPushButton("PDFを作成（結合・最適化・分割）")
        self.run_btn.setObjectName("PrimaryButton")
        self.run_btn.clicked.connect(self._start_processing)
        layout.addWidget(self.run_btn)

        layout.addStretch()
        return panel

    # --- ドラッグ＆ドロップ（ウィンドウ全体でも受け付ける） ---

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() and extract_pdf_paths_from_urls(event.mimeData().urls()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls():
            paths = extract_pdf_paths_from_urls(event.mimeData().urls())
            if paths:
                self._add_pdf_paths(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    # --- 設定同期 ---

    def _current_store(self) -> StorePreset:
        return self._config.stores[self._config.selected_store_id]

    def _apply_config_to_ui(self) -> None:
        sid = self._config.selected_store_id
        if sid in self.store_buttons:
            self.store_buttons[sid].setChecked(True)
        self._update_store_badge()

        self.duplex_radio.blockSignals(True)
        self.simplex_radio.blockSignals(True)
        if self._config.print_mode == PrintMode.DUPLEX:
            self.duplex_radio.setChecked(True)
        else:
            self.simplex_radio.setChecked(True)
        self.duplex_radio.blockSignals(False)
        self.simplex_radio.blockSignals(False)

        self.comp_mode_combo.blockSignals(True)
        m_idx = self.comp_mode_combo.findData(self._config.compression.mode.value)
        self.comp_mode_combo.setCurrentIndex(max(0, m_idx))
        self.comp_mode_combo.blockSignals(False)

        self.comp_preset_combo.blockSignals(True)
        p_idx = self.comp_preset_combo.findData(self._config.compression.preset.value)
        self.comp_preset_combo.setCurrentIndex(max(0, p_idx))
        self.comp_preset_combo.blockSignals(False)
        self._update_compression_label()

        self.output_dir_edit.blockSignals(True)
        self.output_dir_edit.setText(self._config.output_dir)
        self.output_dir_edit.blockSignals(False)

        self.prefix_edit.blockSignals(True)
        self.prefix_edit.setText(self._config.output_prefix)
        self.prefix_edit.blockSignals(False)

        self.open_folder_check.blockSignals(True)
        self.open_folder_check.setChecked(self._config.open_folder_after)
        self.open_folder_check.blockSignals(False)

    def _update_store_badge(self) -> None:
        store = self._current_store()
        eff_pages = store.effective_max_pages(self._config.print_mode)
        if store.limit_basis == LimitBasis.SHEETS and self._config.print_mode == PrintMode.DUPLEX:
            page_desc = f"{store.max_pages}枚（両面 {eff_pages}ページ）"
        else:
            page_desc = f"{eff_pages}ページ"
        self.store_limit_badge.setText(
            f"{store.name}の上限:  容量 {store.max_size_mb:.1f} MB まで  /  {page_desc} まで"
        )

    def _update_compression_label(self) -> None:
        comp = self._config.compression
        is_off = comp.mode == CompressionMode.OFF
        self.comp_preset_combo.setEnabled(not is_off)
        if is_off:
            self.comp_detail_lbl.setText("画像の再圧縮は行いません（無劣化結合・分割のみ）。")
            return
        dpi, contrast, quality = comp.resolved_params()
        protect_note = "／楽譜ソフトPDFは保護" if comp.protect_vector_pdfs else ""
        self.comp_detail_lbl.setText(
            f"設定値: グレースケール・{dpi} DPI・コントラスト {contrast:.2f}・品質 {quality}%{protect_note}"
        )

    def _on_store_selected(self, store_id: str) -> None:
        self._config.selected_store_id = store_id
        self._update_store_badge()
        self._update_preview()
        save_config(self._config)

    def _on_print_mode_changed(self) -> None:
        self._config.print_mode = (
            PrintMode.DUPLEX if self.duplex_radio.isChecked() else PrintMode.SIMPLEX
        )
        self._update_store_badge()
        self._refresh_song_list_display()
        self._update_preview()
        save_config(self._config)

    def _on_compression_changed(self) -> None:
        self._config.compression.mode = CompressionMode(self.comp_mode_combo.currentData())
        self._config.compression.preset = CompressionPreset(self.comp_preset_combo.currentData())
        self._update_compression_label()
        self._update_preview()
        save_config(self._config)

    def _on_output_changed(self) -> None:
        self._config.output_dir = self.output_dir_edit.text().strip()
        self._config.output_prefix = self.prefix_edit.text().strip() or "conbini_print"
        self._config.open_folder_after = self.open_folder_check.isChecked()
        save_config(self._config)

    # --- 曲リスト管理 ---

    def _browse_add_pdfs(self) -> None:
        start_dir = self._config.output_dir or str(Path.home() / "Desktop")
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "結合するPDFファイルを選択",
            start_dir,
            "PDFファイル (*.pdf)",
        )
        if files:
            self._add_pdf_paths([Path(f) for f in files])

    def _add_pdf_paths(self, paths: List[Path]) -> None:
        errors: List[str] = []
        added_count = 0
        for p in paths:
            try:
                item = inspect_pdf(p)
                self._songs.append(item)
                added_count += 1
            except PdfProcessingError as exc:
                errors.append(str(exc))

        if added_count > 0:
            self._refresh_song_list_display()
            self._update_preview()
            self.status_label.setText(f"{added_count} 件のPDFを追加しました。")

        if errors:
            QMessageBox.warning(
                self,
                "一部のPDFを読み込めませんでした",
                "\n".join(errors),
            )

    def _refresh_song_list_display(self) -> None:
        selected_rows = {idx.row() for idx in self.song_list.selectedIndexes()}
        self.song_list.clear()

        is_duplex = self._config.print_mode == PrintMode.DUPLEX
        total = len(self._songs)

        for idx, song in enumerate(self._songs):
            has_next = idx < total - 1
            needs_blank = (
                is_duplex
                and song.page_count % 2 == 1
                and (has_next or self._config.append_trailing_blank_on_duplex)
            )
            blank_badge = "  [+白紙1p]" if needs_blank else ""
            text = (
                f"{idx + 1}.  {song.path.name}\n"
                f"     {song.page_count}ページ{blank_badge}   |   "
                f"{song.file_size_mb:.2f} MB   |   種別: {song.kind_label}"
            )
            list_item = QListWidgetItem(text)
            list_item.setData(Qt.ItemDataRole.UserRole, idx)
            list_item.setToolTip(str(song.path))
            self.song_list.addItem(list_item)
            if idx in selected_rows:
                list_item.setSelected(True)

        self.song_count_lbl.setText(f"{total} 曲")
        self._update_list_buttons()

    def _sync_order_from_list(self) -> None:
        new_order: List[SongItem] = []
        for row in range(self.song_list.count()):
            orig_idx = self.song_list.item(row).data(Qt.ItemDataRole.UserRole)
            if isinstance(orig_idx, int) and 0 <= orig_idx < len(self._songs):
                new_order.append(self._songs[orig_idx])
        if len(new_order) == len(self._songs):
            self._songs = new_order
        self._refresh_song_list_display()
        self._update_preview()

    def _move_selected(self, delta: int) -> None:
        rows = sorted({idx.row() for idx in self.song_list.selectedIndexes()})
        if not rows:
            return
        if delta < 0 and rows[0] == 0:
            return
        if delta > 0 and rows[-1] == len(self._songs) - 1:
            return

        new_selected: set[int] = set()
        iter_rows = rows if delta < 0 else reversed(rows)
        for row in iter_rows:
            target = row + delta
            self._songs[row], self._songs[target] = self._songs[target], self._songs[row]
            new_selected.add(target)

        self._refresh_song_list_display()
        self.song_list.clearSelection()
        for r in new_selected:
            self.song_list.item(r).setSelected(True)
        self._update_preview()

    def _remove_selected_songs(self) -> None:
        rows = sorted({idx.row() for idx in self.song_list.selectedIndexes()}, reverse=True)
        if not rows:
            return
        for r in rows:
            if 0 <= r < len(self._songs):
                del self._songs[r]
        self._refresh_song_list_display()
        self._update_preview()

    def _clear_all_songs(self) -> None:
        if not self._songs:
            return
        self._songs.clear()
        self._refresh_song_list_display()
        self._update_preview()
        self.status_label.setText("曲リストをクリアしました。")

    def _update_list_buttons(self) -> None:
        has_songs = len(self._songs) > 0
        has_sel = len(self.song_list.selectedItems()) > 0
        busy = self._worker is not None and self._worker.isRunning()

        self.add_btn.setEnabled(not busy)
        self.up_btn.setEnabled(not busy and has_sel and len(self._songs) > 1)
        self.down_btn.setEnabled(not busy and has_sel and len(self._songs) > 1)
        self.remove_btn.setEnabled(not busy and has_sel)
        self.clear_btn.setEnabled(not busy and has_songs)
        self.run_btn.setEnabled(not busy and has_songs)

    # --- プレビュー更新 ---

    def _update_preview(self) -> None:
        store = self._current_store()
        est = estimate_plan(
            songs=self._songs,
            store=store,
            print_mode=self._config.print_mode,
            compression=self._config.compression,
            size_unit_base=self._config.size_unit_base,
            append_trailing_blank=self._config.append_trailing_blank_on_duplex,
        )

        if est.song_count == 0:
            self.preview_summary_lbl.setText("合計: 0曲")
            self.preview_action_lbl.setText("PDFファイルを追加すると、処理見込みを表示します。")
            self.preview_action_lbl.setObjectName("MutedText")
            self._repolish(self.preview_action_lbl)
            return

        total_mb = est.total_input_bytes / (1024 * 1024)
        blank_info = (
            f" (+白紙 {est.estimated_blank_pages}p = 計 {est.combined_pages}p)"
            if est.estimated_blank_pages > 0
            else ""
        )
        self.preview_summary_lbl.setText(
            f"合計: {est.song_count}曲  /  {est.original_pages}ページ{blank_info}  /  {total_mb:.2f} MB"
        )

        notes: List[str] = []
        style_name = "PreviewStatusOk"

        if est.oversized_single_songs:
            notes.append(
                f"⚠ 単曲でページ上限を超える曲があります（{', '.join(est.oversized_single_songs)}）。"
            )
            style_name = "PreviewStatusWarn"
        if est.will_likely_compress:
            if est.scan_song_count > 0:
                notes.append(
                    f"スキャン系PDF（{est.scan_song_count}曲）を簡易圧縮します。"
                )
            else:
                notes.append("簡易圧縮を実行します。")
            if style_name == "PreviewStatusOk":
                style_name = "PreviewStatusInfo"
        if est.will_likely_split_pages:
            notes.append(
                f"ページ上限（{store.effective_max_pages(self._config.print_mode)}p）を超えるため、曲の区切りで自動分割します。"
            )
            if style_name == "PreviewStatusOk":
                style_name = "PreviewStatusInfo"
        elif est.will_likely_split_size:
            notes.append(
                f"容量上限（{store.max_size_mb:.1f}MB）を超えるため、圧縮後も超過する場合は曲の区切りで自動分割します。"
            )
            if style_name == "PreviewStatusOk":
                style_name = "PreviewStatusInfo"

        if not notes:
            notes.append("上限内のため、圧縮なし・1ファイルでそのまま出力できる見込みです。")

        self.preview_action_lbl.setText(" ".join(notes))
        self.preview_action_lbl.setObjectName(style_name)
        self._repolish(self.preview_action_lbl)

    @staticmethod
    def _repolish(widget: QWidget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    # --- ダイアログ・出力先 ---

    def _browse_output_dir(self) -> None:
        current = self.output_dir_edit.text().strip() or str(Path.home() / "Desktop")
        chosen = QFileDialog.getExistingDirectory(self, "出力先フォルダを選択", current)
        if chosen:
            self.output_dir_edit.setText(chosen)

    def _open_settings_dialog(self) -> None:
        dlg = SettingsDialog(self._config, parent=self)
        if dlg.exec() == SettingsDialog.DialogCode.Accepted:
            self._config = dlg.updated_config()
            save_config(self._config)
            self._apply_config_to_ui()
            self._refresh_song_list_display()
            self._update_preview()

    # --- 実行処理 ---

    def _resolve_output_dir(self) -> Path:
        raw = self.output_dir_edit.text().strip()
        if raw:
            return Path(raw)
        if self._songs:
            return self._songs[0].path.parent
        return Path.home() / "Desktop"

    def _start_processing(self) -> None:
        if not self._songs:
            return

        output_dir = self._resolve_output_dir()
        prefix = self.prefix_edit.text().strip() or "conbini_print"

        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)
        self.status_label.setText("処理を開始しています...")
        self.settings_btn.setEnabled(False)
        self.run_btn.setText("処理中...")

        self._worker = ProcessWorker(
            songs=self._songs,
            store=self._current_store(),
            print_mode=self._config.print_mode,
            config=self._config,
            output_dir=output_dir,
            output_prefix=prefix,
        )
        self._worker.progress.connect(self._on_worker_progress)
        self._worker.finished_ok.connect(
            lambda res, out_dir=output_dir: self._on_worker_finished(res, out_dir)
        )
        self._worker.failed.connect(self._on_worker_failed)
        self._worker.start()
        self._update_list_buttons()

    def _on_worker_progress(self, pct: int, msg: str) -> None:
        self.progress_bar.setValue(pct)
        self.status_label.setText(msg)

    def _on_worker_finished(self, result: ProcessResult, output_dir: Path) -> None:
        self._reset_after_worker()
        self.status_label.setText(
            f"完了しました: {len(result.chunks)} ファイルを {output_dir} に保存しました。"
        )
        if self._config.open_folder_after and output_dir.exists():
            os.startfile(str(output_dir))

        dlg = ResultDialog(result, self._current_store(), output_dir, parent=self)
        dlg.exec()

    def _on_worker_failed(self, err_msg: str) -> None:
        self._reset_after_worker()
        self.status_label.setText("エラーにより処理を中断しました。")
        QMessageBox.critical(self, "処理エラー", err_msg)

    def _reset_after_worker(self) -> None:
        self.progress_bar.setVisible(False)
        self.settings_btn.setEnabled(True)
        self.run_btn.setText("PDFを作成（結合・最適化・分割）")
        self._worker = None
        self._update_list_buttons()
