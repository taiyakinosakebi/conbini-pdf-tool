from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
from PySide6.QtWidgets import QApplication

from src.ui.main_window import MainWindow
from src.ui.settings_dialog import SettingsDialog


def _get_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_main_window_smoke_and_interactions(tmp_path: Path, monkeypatch) -> None:
    # テストでユーザーのAPPDATA設定を汚さないように一時ディレクトリへ隔離
    monkeypatch.setenv("APPDATA", str(tmp_path))

    _get_app()
    win = MainWindow()
    try:
        # テスト用PDFを2曲生成
        p1 = tmp_path / "song_a.pdf"
        p2 = tmp_path / "song_b.pdf"
        for p, n in ((p1, 3), (p2, 2)):
            doc = pymupdf.open()
            for _ in range(n):
                doc.new_page()
            doc.save(p)
            doc.close()

        win._add_pdf_paths([p1, p2])
        assert len(win._songs) == 2
        assert win.song_list.count() == 2
        assert "2曲" in win.preview_summary_lbl.text()
        assert "+白紙 1p" in win.preview_summary_lbl.text()

        # 片面印刷に切り替えると白紙表示が消えること
        win.simplex_radio.setChecked(True)
        assert "+白紙" not in win.preview_summary_lbl.text()

        # コンビニ・サービス切替
        win._on_store_selected("famima")
        assert "ファミリーマート" in win.store_limit_badge.text()
        assert "50ページ" in win.store_limit_badge.text()

        win._on_store_selected("printsmash")
        assert "PrintSmash" in win.store_limit_badge.text()
        assert "30.0 MB" in win.store_limit_badge.text()
        assert "200ページ" in win.store_limit_badge.text()

        # 順番入れ替え（下へ）
        win.song_list.item(0).setSelected(True)
        win._move_selected(1)
        assert win._songs[0].title == "song_b"
        assert win._songs[1].title == "song_a"

        # 設定ダイアログの初期化確認
        dlg = SettingsDialog(win._config, parent=win)
        dlg._on_save()
        updated = dlg.updated_config()
        assert updated.selected_store_id == "printsmash"
        assert updated.stores["printsmash"].max_size_mb == 30.0
        assert updated.stores["printsmash"].max_pages == 200
    finally:
        win.close()
