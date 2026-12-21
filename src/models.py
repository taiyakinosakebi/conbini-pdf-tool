from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import List


class PrintMode(str, Enum):
    SIMPLEX = "simplex"  # 片面印刷
    DUPLEX = "duplex"    # 両面印刷


class LimitBasis(str, Enum):
    PAGES = "pages"      # PDFページ数基準（公式の標準仕様）
    SHEETS = "sheets"    # 印刷用紙枚数基準（両面時は×2ページ換算）


class CompressionMode(str, Enum):
    AUTO = "auto"        # 上限超過時のみ（スキャン優先）
    OFF = "off"          # 圧縮しない
    ALWAYS = "always"    # 常に圧縮する


class CompressionPreset(str, Enum):
    LIGHT = "light"          # 高画質（軽め）
    STANDARD = "standard"    # 標準（バランス）
    STRONG = "strong"        # 高圧縮（強め）
    CUSTOM = "custom"        # カスタム


COMPRESSION_PRESET_VALUES: dict[CompressionPreset, dict[str, float | int]] = {
    CompressionPreset.LIGHT: {"dpi": 200, "contrast": 1.25, "jpeg_quality": 82},
    CompressionPreset.STANDARD: {"dpi": 150, "contrast": 1.45, "jpeg_quality": 72},
    CompressionPreset.STRONG: {"dpi": 120, "contrast": 1.65, "jpeg_quality": 58},
}


@dataclass
class StorePreset:
    id: str
    name: str
    max_size_mb: float
    max_pages: int
    limit_basis: LimitBasis = LimitBasis.PAGES
    note: str = ""

    def effective_max_pages(self, print_mode: PrintMode) -> int:
        if self.limit_basis == LimitBasis.SHEETS and print_mode == PrintMode.DUPLEX:
            return self.max_pages * 2
        return self.max_pages

    def max_size_bytes(self, size_unit_base: int = 1000) -> int:
        return int(self.max_size_mb * (size_unit_base ** 2))


@dataclass
class CompressionSettings:
    mode: CompressionMode = CompressionMode.AUTO
    preset: CompressionPreset = CompressionPreset.STANDARD
    dpi: int = 150
    contrast: float = 1.45
    jpeg_quality: int = 72
    clean_white_bg: bool = True
    protect_vector_pdfs: bool = True

    def resolved_params(self) -> tuple[int, float, int]:
        if self.preset in COMPRESSION_PRESET_VALUES:
            vals = COMPRESSION_PRESET_VALUES[self.preset]
            return int(vals["dpi"]), float(vals["contrast"]), int(vals["jpeg_quality"])
        return self.dpi, self.contrast, self.jpeg_quality


@dataclass
class SongItem:
    path: Path
    title: str
    page_count: int
    file_size_bytes: int
    is_scan_like: bool
    image_coverage_ratio: float

    @property
    def file_size_mb(self) -> float:
        return self.file_size_bytes / (1024 * 1024)

    @property
    def kind_label(self) -> str:
        return "スキャン/画像" if self.is_scan_like else "楽譜ソフト等"


@dataclass
class OutputChunkResult:
    output_path: Path
    song_titles: List[str]
    total_pages: int
    blank_pages_inserted: int
    file_size_bytes: int
    compressed_song_titles: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    within_limits: bool = True

    @property
    def file_size_mb(self) -> float:
        return self.file_size_bytes / (1024 * 1024)


@dataclass
class ProcessResult:
    chunks: List[OutputChunkResult]
    total_input_songs: int
    total_input_bytes: int
    total_output_bytes: int
    used_compression: bool
    was_split: bool
    warnings: List[str] = field(default_factory=list)


@dataclass
class PlanEstimate:
    song_count: int
    original_pages: int
    estimated_blank_pages: int
    combined_pages: int
    total_input_bytes: int
    scan_song_count: int
    will_likely_compress: bool
    will_likely_split_pages: bool
    will_likely_split_size: bool
    oversized_single_songs: List[str] = field(default_factory=list)


@dataclass
class AppConfig:
    selected_store_id: str = "seven"
    print_mode: PrintMode = PrintMode.DUPLEX
    compression: CompressionSettings = field(default_factory=CompressionSettings)
    stores: dict[str, StorePreset] = field(default_factory=dict)
    output_dir: str = ""
    output_prefix: str = "conbini_print"
    open_folder_after: bool = True
    size_unit_base: int = 1000  # 1000=安全側(10MB=10,000,000B), 1024=MiB基準
    append_trailing_blank_on_duplex: bool = False
