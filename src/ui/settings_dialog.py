from __future__ import annotations

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import default_config
from ..models import AppConfig, LimitBasis


class SettingsDialog(QDialog):
    """コンビニ別の上限値と簡易圧縮パラメータをカスタマイズする設定ダイアログ。"""

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("上限・圧縮の詳細設定")
        self.setMinimumWidth(560)
        self.setModal(True)

        self._config = copy.deepcopy(config)
        self._store_controls: dict[str, tuple[QDoubleSpinBox, QSpinBox, QComboBox]] = {}

        self._build_ui()
        self._load_values()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.setContentsMargins(16, 16, 16, 16)

        tabs = QTabWidget()
        tabs.addTab(self._build_stores_tab(), "コンビニ別上限")
        tabs.addTab(self._build_compression_tab(), "圧縮・出力の詳細")
        root.addWidget(tabs)

        btn_row = QHBoxLayout()
        reset_btn = QPushButton("初期値に戻す")
        reset_btn.clicked.connect(self._reset_defaults)
        btn_row.addWidget(reset_btn)
        btn_row.addStretch()

        cancel_btn = QPushButton("キャンセル")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("設定を保存")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._on_save)

        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        root.addLayout(btn_row)

    def _build_stores_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        info = QLabel(
            "各コンビニ・アプリの上限値を設定できます。\n"
            "公式仕様の変更や、店頭Wi-Fiアプリ・A3用紙（30ページ上限）等に合わせて調整可能です。"
        )
        info.setObjectName("MutedText")
        info.setWordWrap(True)
        layout.addWidget(info)

        for store_id in ("seven", "famima", "lawson", "printsmash"):
            store = self._config.stores[store_id]
            box = QGroupBox(store.name)
            form = QFormLayout(box)
            form.setSpacing(8)

            size_spin = QDoubleSpinBox()
            size_spin.setRange(0.5, 100.0)
            size_spin.setDecimals(1)
            size_spin.setSingleStep(0.5)
            size_spin.setSuffix(" MB")

            page_spin = QSpinBox()
            page_spin.setRange(1, 999)
            page_spin.setSuffix(" ページ / 枚")

            basis_combo = QComboBox()
            basis_combo.addItem("PDFページ数基準（標準）", LimitBasis.PAGES.value)
            basis_combo.addItem("印刷用紙の枚数基準（両面時は×2ページ換算）", LimitBasis.SHEETS.value)

            form.addRow("容量上限:", size_spin)
            form.addRow("ページ数上限:", page_spin)
            form.addRow("上限の数え方:", basis_combo)

            if store.note:
                note_lbl = QLabel(store.note)
                note_lbl.setObjectName("MutedText")
                note_lbl.setWordWrap(True)
                form.addRow("", note_lbl)

            self._store_controls[store_id] = (size_spin, page_spin, basis_combo)
            layout.addWidget(box)

        layout.addStretch()
        scroll.setWidget(page)
        return scroll

    def _build_compression_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)

        comp_box = QGroupBox("カスタム圧縮パラメータ（強さ「カスタム」選択時に使用）")
        comp_form = QFormLayout(comp_box)
        comp_form.setSpacing(8)

        self.dpi_spin = QSpinBox()
        self.dpi_spin.setRange(72, 300)
        self.dpi_spin.setSingleStep(10)
        self.dpi_spin.setSuffix(" DPI")

        self.contrast_spin = QDoubleSpinBox()
        self.contrast_spin.setRange(1.0, 2.5)
        self.contrast_spin.setDecimals(2)
        self.contrast_spin.setSingleStep(0.05)

        self.quality_spin = QSpinBox()
        self.quality_spin.setRange(30, 95)
        self.quality_spin.setSingleStep(5)
        self.quality_spin.setSuffix(" %")

        comp_form.addRow("解像度（低いほど軽量）:", self.dpi_spin)
        comp_form.addRow("コントラスト強調（1.0=そのまま）:", self.contrast_spin)
        comp_form.addRow("JPEG画質（低いほど軽量）:", self.quality_spin)
        layout.addWidget(comp_box)

        opt_box = QGroupBox("楽譜向け最適化・判定オプション")
        opt_layout = QVBoxLayout(opt_box)
        opt_layout.setSpacing(8)

        self.clean_bg_check = QCheckBox("スキャン楽譜の紙背景を白く整える（音符・五線をくっきり表示）")
        self.protect_vector_check = QCheckBox(
            "楽譜ソフト書き出しPDFを保護し、必要がなければ圧縮をかけない（推奨）"
        )
        self.trailing_blank_check = QCheckBox(
            "両面印刷時、ファイルの最後の曲が奇数ページでも末尾に白紙を追加する（通常はOFF推奨）"
        )

        opt_layout.addWidget(self.clean_bg_check)
        opt_layout.addWidget(self.protect_vector_check)
        opt_layout.addWidget(self.trailing_blank_check)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #E2E8F0;")
        opt_layout.addWidget(sep)

        unit_row = QHBoxLayout()
        unit_row.addWidget(QLabel("1MBの上限判定基準:"))
        self.size_unit_combo = QComboBox()
        self.size_unit_combo.addItem("安全側（1MB = 1,000KB / 上限ギリギリ超過を防止・推奨）", 1000)
        self.size_unit_combo.addItem("標準2進（1MB = 1,024KB / MiB基準）", 1024)
        unit_row.addWidget(self.size_unit_combo, 1)
        opt_layout.addLayout(unit_row)

        layout.addWidget(opt_box)
        layout.addStretch()
        return page

    def _load_values(self) -> None:
        for store_id, (size_spin, page_spin, basis_combo) in self._store_controls.items():
            store = self._config.stores[store_id]
            size_spin.setValue(store.max_size_mb)
            page_spin.setValue(store.max_pages)
            idx = basis_combo.findData(store.limit_basis.value)
            basis_combo.setCurrentIndex(max(0, idx))

        self.dpi_spin.setValue(self._config.compression.dpi)
        self.contrast_spin.setValue(self._config.compression.contrast)
        self.quality_spin.setValue(self._config.compression.jpeg_quality)
        self.clean_bg_check.setChecked(self._config.compression.clean_white_bg)
        self.protect_vector_check.setChecked(self._config.compression.protect_vector_pdfs)
        self.trailing_blank_check.setChecked(self._config.append_trailing_blank_on_duplex)

        unit_idx = self.size_unit_combo.findData(self._config.size_unit_base)
        self.size_unit_combo.setCurrentIndex(max(0, unit_idx))

    def _reset_defaults(self) -> None:
        reply = QMessageBox.question(
            self,
            "初期値に戻す",
            "コンビニ別の上限値と圧縮設定をすべて初期値に戻しますか？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        defaults = default_config()
        self._config.stores = defaults.stores
        self._config.compression.dpi = defaults.compression.dpi
        self._config.compression.contrast = defaults.compression.contrast
        self._config.compression.jpeg_quality = defaults.compression.jpeg_quality
        self._config.compression.clean_white_bg = defaults.compression.clean_white_bg
        self._config.compression.protect_vector_pdfs = defaults.compression.protect_vector_pdfs
        self._config.size_unit_base = defaults.size_unit_base
        self._config.append_trailing_blank_on_duplex = defaults.append_trailing_blank_on_duplex
        self._load_values()

    def _on_save(self) -> None:
        for store_id, (size_spin, page_spin, basis_combo) in self._store_controls.items():
            store = self._config.stores[store_id]
            store.max_size_mb = round(size_spin.value(), 2)
            store.max_pages = page_spin.value()
            store.limit_basis = LimitBasis(basis_combo.currentData())

        self._config.compression.dpi = self.dpi_spin.value()
        self._config.compression.contrast = round(self.contrast_spin.value(), 2)
        self._config.compression.jpeg_quality = self.quality_spin.value()
        self._config.compression.clean_white_bg = self.clean_bg_check.isChecked()
        self._config.compression.protect_vector_pdfs = self.protect_vector_check.isChecked()
        self._config.append_trailing_blank_on_duplex = self.trailing_blank_check.isChecked()
        self._config.size_unit_base = int(self.size_unit_combo.currentData())
        self.accept()

    def updated_config(self) -> AppConfig:
        return self._config
