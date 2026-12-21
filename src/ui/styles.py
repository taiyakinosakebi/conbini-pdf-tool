"""Windows 11風のクリーンなライトテーマQSSスタイル定義。"""

APP_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #F4F6F9;
    color: #1E293B;
    font-family: "Yu Gothic UI", "Meiryo UI", "Segoe UI", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #1E293B;
    font-family: "Yu Gothic UI", "Meiryo UI", "Segoe UI", sans-serif;
}

QFrame#HeaderBar {
    background-color: #FFFFFF;
    border-bottom: 1px solid #E2E8F0;
}

QLabel#AppTitle {
    font-size: 18px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#AppSubtitle {
    font-size: 12px;
    color: #64748B;
}

QFrame#Card {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
}

QLabel#SectionTitle {
    font-size: 13px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#MutedText {
    font-size: 12px;
    color: #64748B;
}

QLabel#LimitBadge {
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #BFDBFE;
    border-radius: 6px;
    padding: 4px 8px;
    font-size: 12px;
    font-weight: 600;
}

QFrame#PreviewCard {
    background-color: #F8FAFC;
    border: 1px solid #CBD5E1;
    border-radius: 10px;
}

QLabel#PreviewStatusOk {
    color: #15803D;
    font-weight: 600;
    font-size: 12px;
}

QLabel#PreviewStatusInfo {
    color: #1D4ED8;
    font-weight: 600;
    font-size: 12px;
}

QLabel#PreviewStatusWarn {
    color: #B45309;
    font-weight: 600;
    font-size: 12px;
}

QListWidget#SongList {
    background-color: #FFFFFF;
    border: 2px dashed #CBD5E1;
    border-radius: 8px;
    padding: 4px;
    outline: none;
}

QListWidget#SongList::item {
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    margin: 3px 2px;
    padding: 8px 10px;
    background-color: #FFFFFF;
}

QListWidget#SongList::item:hover {
    background-color: #F8FAFC;
    border-color: #94A3B8;
}

QListWidget#SongList::item:selected {
    background-color: #EFF6FF;
    border: 1px solid #2563EB;
    color: #0F172A;
}

QPushButton {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 600;
    color: #334155;
}

QPushButton:hover {
    background-color: #F1F5F9;
    border-color: #94A3B8;
}

QPushButton:pressed {
    background-color: #E2E8F0;
}

QPushButton:disabled {
    background-color: #F8FAFC;
    color: #94A3B8;
    border-color: #E2E8F0;
}

QPushButton#PrimaryButton {
    background-color: #2563EB;
    border: 1px solid #1D4ED8;
    color: #FFFFFF;
    font-size: 14px;
    font-weight: 700;
    padding: 11px 18px;
    border-radius: 8px;
}

QPushButton#PrimaryButton:hover {
    background-color: #1D4ED8;
}

QPushButton#PrimaryButton:pressed {
    background-color: #1E40AF;
}

QPushButton#PrimaryButton:disabled {
    background-color: #93C5FD;
    border-color: #93C5FD;
    color: #EFF6FF;
}

QPushButton#StoreButton {
    background-color: #F8FAFC;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 8px 6px;
    font-weight: 600;
    color: #334155;
}

QPushButton#StoreButton:hover {
    background-color: #F1F5F9;
    border-color: #94A3B8;
}

QPushButton#StoreButton:checked {
    background-color: #2563EB;
    border-color: #1D4ED8;
    color: #FFFFFF;
}

QPushButton#DangerButton {
    color: #B91C1C;
    border-color: #FECACA;
    background-color: #FEF2F2;
}

QPushButton#DangerButton:hover {
    background-color: #FEE2E2;
    border-color: #F87171;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 5px 8px;
    min-height: 20px;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #2563EB;
}

QProgressBar {
    background-color: #E2E8F0;
    border: none;
    border-radius: 5px;
    height: 10px;
    text-align: center;
}

QProgressBar::chunk {
    background-color: #2563EB;
    border-radius: 5px;
}

QTabWidget::pane {
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    background-color: #FFFFFF;
    padding: 8px;
}

QTabBar::tab {
    background-color: #E2E8F0;
    color: #475569;
    padding: 7px 14px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-bottom: none;
}

QTableWidget {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    gridline-color: #F1F5F9;
}

QHeaderView::section {
    background-color: #F8FAFC;
    color: #334155;
    font-weight: 700;
    padding: 6px;
    border: none;
    border-bottom: 1px solid #E2E8F0;
}
"""
