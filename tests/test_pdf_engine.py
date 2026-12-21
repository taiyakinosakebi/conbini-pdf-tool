from __future__ import annotations

import io
import random
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageDraw

from src.config import default_config, load_config, save_config
from src.models import (
    CompressionMode,
    CompressionPreset,
    CompressionSettings,
    LimitBasis,
    PrintMode,
    StorePreset,
)
from src.pdf_engine import estimate_plan, inspect_pdf, process_songs


def _make_vector_score_pdf(
    path: Path,
    pages: int,
    title: str = "Score",
    width: float = 595.0,
    height: float = 842.0,
) -> Path:
    """楽譜ソフト書き出しを模したベクター＆テキストPDFを生成する。"""
    doc = pymupdf.open()
    for p in range(pages):
        page = doc.new_page(width=width, height=height)
        page.insert_text((50, 50), f"{title} - Page {p + 1}", fontsize=16)
        # 五線譜風のベクター線を複数描画
        for staff in range(5):
            y0 = 100 + staff * 120
            for line in range(5):
                y = y0 + line * 8
                page.draw_line((40, y), (width - 40, y), color=(0, 0, 0), width=0.8)
            for note_x in range(80, int(width - 60), 45):
                page.draw_circle((note_x, y0 + 16), 4, color=(0, 0, 0), fill=(0, 0, 0))
    doc.save(path)
    doc.close()
    return path


def _make_scanned_pdf(
    path: Path,
    pages: int,
    img_w: int = 2000,
    img_h: int = 2800,
    seed: int = 42,
) -> Path:
    """実機スキャンを模した高解像度カラーJPEG埋め込みPDFを生成する。"""
    rng = random.Random(seed)
    doc = pymupdf.open()
    for p in range(pages):
        img = Image.new("RGB", (img_w, img_h), (242, 238, 228))
        draw = ImageDraw.Draw(img)
        for _ in range(90000):
            x = rng.randint(0, img_w - 1)
            y = rng.randint(0, img_h - 1)
            r = rng.randint(195, 250)
            g = rng.randint(190, 245)
            b = rng.randint(180, 238)
            draw.point((x, y), fill=(r, g, b))
        for staff in range(6):
            y0 = 220 + staff * 380
            for line in range(5):
                y = y0 + line * 26
                draw.line([(120, y), (img_w - 120, y)], fill=(30, 30, 30), width=4)
            for nx in range(180, img_w - 160, 140):
                draw.ellipse([(nx - 16, y0 + 36), (nx + 16, y0 + 62)], fill=(20, 20, 20))

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=95)
        page = doc.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=buf.getvalue())

    doc.save(path, garbage=4, deflate=True)
    doc.close()
    return path


def test_inspect_distinguishes_vector_and_scanned(tmp_path: Path) -> None:
    vec_pdf = _make_vector_score_pdf(tmp_path / "vector_song.pdf", pages=3, title="Vec")
    scan_pdf = _make_scanned_pdf(tmp_path / "scanned_song.pdf", pages=2)

    vec_item = inspect_pdf(vec_pdf)
    scan_item = inspect_pdf(scan_pdf)

    assert vec_item.page_count == 3
    assert vec_item.is_scan_like is False

    assert scan_item.page_count == 2
    assert scan_item.is_scan_like is True


def test_simplex_merge_inserts_no_blanks(tmp_path: Path) -> None:
    s1 = inspect_pdf(_make_vector_score_pdf(tmp_path / "s1.pdf", pages=3, title="S1"))
    s2 = inspect_pdf(_make_vector_score_pdf(tmp_path / "s2.pdf", pages=2, title="S2"))
    s3 = inspect_pdf(_make_vector_score_pdf(tmp_path / "s3.pdf", pages=1, title="S3"))

    store = StorePreset("seven", "セブン", max_size_mb=10.0, max_pages=99)
    out_dir = tmp_path / "out"
    res = process_songs(
        songs=[s1, s2, s3],
        store=store,
        print_mode=PrintMode.SIMPLEX,
        compression=CompressionSettings(mode=CompressionMode.AUTO),
        output_dir=out_dir,
        output_prefix="simplex_test",
    )

    assert len(res.chunks) == 1
    assert res.chunks[0].total_pages == 6
    assert res.chunks[0].blank_pages_inserted == 0
    assert res.used_compression is False
    assert res.was_split is False

    doc = pymupdf.open(res.chunks[0].output_path)
    try:
        assert len(doc) == 6
        assert "S1 - Page 1" in doc[0].get_text()
        assert "S2 - Page 1" in doc[3].get_text()
        assert "S3 - Page 1" in doc[5].get_text()
    finally:
        doc.close()


def test_duplex_inserts_blank_after_odd_songs_preserving_page_size(tmp_path: Path) -> None:
    # S1: 3ページ（奇数・B4サイズ） -> 後ろに白紙1p挿入（B4サイズ）
    # S2: 2ページ（偶数・A4サイズ） -> 挿入なし
    # S3: 1ページ（奇数・最後の曲） -> 次の曲がないためデフォルトでは挿入なし
    s1 = inspect_pdf(
        _make_vector_score_pdf(tmp_path / "s1.pdf", pages=3, title="S1", width=728.5, height=1031.8)
    )
    s2 = inspect_pdf(_make_vector_score_pdf(tmp_path / "s2.pdf", pages=2, title="S2"))
    s3 = inspect_pdf(_make_vector_score_pdf(tmp_path / "s3.pdf", pages=1, title="S3"))

    store = StorePreset("seven", "セブン", max_size_mb=10.0, max_pages=99)
    out_dir = tmp_path / "out"
    res = process_songs(
        songs=[s1, s2, s3],
        store=store,
        print_mode=PrintMode.DUPLEX,
        compression=CompressionSettings(mode=CompressionMode.AUTO),
        output_dir=out_dir,
        output_prefix="duplex_test",
    )

    assert len(res.chunks) == 1
    assert res.chunks[0].total_pages == 7
    assert res.chunks[0].blank_pages_inserted == 1

    doc = pymupdf.open(res.chunks[0].output_path)
    try:
        assert len(doc) == 7
        # 4ページ目(index 3)が白紙かつB4サイズ
        blank_page = doc[3]
        assert blank_page.get_text().strip() == ""
        assert abs(blank_page.rect.width - 728.5) < 1.0
        assert abs(blank_page.rect.height - 1031.8) < 1.0
        # S2は5ページ目(index 4 = 奇数ページ目＝新しい紙の表)から開始
        assert "S2 - Page 1" in doc[4].get_text()
        # S3は7ページ目(index 6 = 奇数ページ目＝新しい紙の表)から開始
        assert "S3 - Page 1" in doc[6].get_text()
    finally:
        doc.close()


def test_auto_compression_compresses_scan_only_and_protects_vector(tmp_path: Path) -> None:
    vec = inspect_pdf(_make_vector_score_pdf(tmp_path / "vec.pdf", pages=2, title="VecSong"))
    scan = inspect_pdf(_make_scanned_pdf(tmp_path / "scan.pdf", pages=3, img_w=2000, img_h=2800))

    # 元の高解像度JPEGスキャンより厳しく、圧縮後サイズより大きい上限を設定
    assert scan.file_size_bytes > 1_000_000
    tight_limit_mb = round((scan.file_size_bytes * 0.55) / 1_000_000, 2)
    store = StorePreset("custom", "テスト", max_size_mb=max(0.5, tight_limit_mb), max_pages=50)

    out_dir = tmp_path / "out"
    res = process_songs(
        songs=[vec, scan],
        store=store,
        print_mode=PrintMode.DUPLEX,
        compression=CompressionSettings(
            mode=CompressionMode.AUTO,
            preset=CompressionPreset.STANDARD,
            protect_vector_pdfs=True,
        ),
        output_dir=out_dir,
        output_prefix="comp_test",
    )

    assert res.used_compression is True
    assert len(res.chunks) == 1
    chunk = res.chunks[0]
    assert chunk.within_limits is True
    assert "scan" in chunk.compressed_song_titles
    assert "vec" not in chunk.compressed_song_titles
    assert chunk.file_size_bytes < scan.file_size_bytes

    # ベクター曲のテキストが劣化せずそのまま残っていること
    doc = pymupdf.open(chunk.output_path)
    try:
        assert "VecSong - Page 1" in doc[0].get_text()
        assert "VecSong - Page 2" in doc[1].get_text()
    finally:
        doc.close()


def test_auto_split_after_compression_when_still_over_size_limit(tmp_path: Path) -> None:
    """結合 -> 圧縮 -> それでも容量上限を超える場合に曲の区切りで分割されること。"""
    s1 = inspect_pdf(_make_scanned_pdf(tmp_path / "scan1.pdf", pages=3, seed=1))
    s2 = inspect_pdf(_make_scanned_pdf(tmp_path / "scan2.pdf", pages=3, seed=2))
    s3 = inspect_pdf(_make_scanned_pdf(tmp_path / "scan3.pdf", pages=3, seed=3))

    # 圧縮後1曲あたり約0.2〜0.35MB程度なので、0.45MB上限で圧縮後の自動分割が発動する
    store = StorePreset("custom", "テスト", max_size_mb=0.45, max_pages=99)
    out_dir = tmp_path / "out"
    res = process_songs(
        songs=[s1, s2, s3],
        store=store,
        print_mode=PrintMode.DUPLEX,
        compression=CompressionSettings(mode=CompressionMode.AUTO, preset=CompressionPreset.LIGHT),
        output_dir=out_dir,
        output_prefix="size_split",
    )

    assert res.used_compression is True
    assert res.was_split is True
    assert len(res.chunks) >= 2
    assert sum(len(c.song_titles) for c in res.chunks) == 3
    for chunk in res.chunks:
        assert chunk.within_limits is True
        assert chunk.file_size_bytes <= store.max_size_bytes(1000)


def test_auto_split_at_song_boundaries_on_page_limit(tmp_path: Path) -> None:
    # ファミマ・ローソン相当の上限10ページで検証
    # S1: 5p (odd), S2: 3p (odd), S3: 5p (odd), S4: 2p (even)
    # 両面時:
    #   S1(5p) + blank(1p) + S2(3p) = 9p <= 10p -> Chunk 1 (S1, S2)
    #   次S3(5p)を足すと S1(5)+1+S2(3)+1+S3(5) = 15p > 10p -> ここで曲の区切り分割!
    #   Chunk 2: S3(5p) + blank(1p) + S4(2p) = 8p <= 10p -> Chunk 2 (S3, S4)
    s1 = inspect_pdf(_make_vector_score_pdf(tmp_path / "01_s1.pdf", pages=5, title="S1"))
    s2 = inspect_pdf(_make_vector_score_pdf(tmp_path / "02_s2.pdf", pages=3, title="S2"))
    s3 = inspect_pdf(_make_vector_score_pdf(tmp_path / "03_s3.pdf", pages=5, title="S3"))
    s4 = inspect_pdf(_make_vector_score_pdf(tmp_path / "04_s4.pdf", pages=2, title="S4"))

    store = StorePreset("famima", "ファミマ", max_size_mb=10.0, max_pages=10)
    out_dir = tmp_path / "out"
    res = process_songs(
        songs=[s1, s2, s3, s4],
        store=store,
        print_mode=PrintMode.DUPLEX,
        compression=CompressionSettings(mode=CompressionMode.AUTO),
        output_dir=out_dir,
        output_prefix="split_pages",
    )

    assert res.was_split is True
    assert len(res.chunks) == 2

    c1, c2 = res.chunks
    assert c1.song_titles == ["01_s1", "02_s2"]
    assert c1.total_pages == 9
    assert c1.blank_pages_inserted == 1
    assert c1.within_limits is True

    assert c2.song_titles == ["03_s3", "04_s4"]
    assert c2.total_pages == 8
    assert c2.blank_pages_inserted == 1
    assert c2.within_limits is True

    # Chunk 2の先頭が新しい紙の表（S3 Page 1）から始まること
    doc2 = pymupdf.open(c2.output_path)
    try:
        assert "S3 - Page 1" in doc2[0].get_text()
        assert doc2[5].get_text().strip() == ""  # S3(5p)の後ろの白紙
        assert "S4 - Page 1" in doc2[6].get_text()  # 7ページ目＝奇数ページ目＝表
    finally:
        doc2.close()


def test_single_oversized_song_not_split_mid_song_and_warns(tmp_path: Path) -> None:
    big = inspect_pdf(_make_vector_score_pdf(tmp_path / "big.pdf", pages=12, title="Big"))
    small = inspect_pdf(_make_vector_score_pdf(tmp_path / "small.pdf", pages=3, title="Small"))

    store = StorePreset("famima", "ファミマ", max_size_mb=10.0, max_pages=10)
    out_dir = tmp_path / "out"
    res = process_songs(
        songs=[big, small],
        store=store,
        print_mode=PrintMode.SIMPLEX,
        compression=CompressionSettings(mode=CompressionMode.AUTO),
        output_dir=out_dir,
        output_prefix="oversize",
    )

    assert len(res.chunks) == 2
    assert res.chunks[0].song_titles == ["big"]
    assert res.chunks[0].total_pages == 12
    assert res.chunks[0].within_limits is False
    assert len(res.warnings) >= 1

    assert res.chunks[1].song_titles == ["small"]
    assert res.chunks[1].total_pages == 3
    assert res.chunks[1].within_limits is True


def test_sheet_limit_basis_doubles_pages_in_duplex(tmp_path: Path) -> None:
    store = StorePreset(
        "famima", "ファミマ", max_size_mb=10.0, max_pages=10, limit_basis=LimitBasis.SHEETS
    )
    assert store.effective_max_pages(PrintMode.SIMPLEX) == 10
    assert store.effective_max_pages(PrintMode.DUPLEX) == 20

    s1 = inspect_pdf(_make_vector_score_pdf(tmp_path / "s1.pdf", pages=8, title="S1"))
    s2 = inspect_pdf(_make_vector_score_pdf(tmp_path / "s2.pdf", pages=8, title="S2"))
    est = estimate_plan([s1, s2], store, PrintMode.DUPLEX, CompressionSettings())
    assert est.will_likely_split_pages is False


def test_config_save_and_load_roundtrip(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.json"
    cfg = default_config()
    cfg.selected_store_id = "lawson"
    cfg.print_mode = PrintMode.SIMPLEX
    cfg.stores["lawson"].max_pages = 30
    cfg.stores["lawson"].max_size_mb = 30.0
    cfg.compression.preset = CompressionPreset.STRONG
    cfg.compression.dpi = 110
    save_config(cfg, cfg_file)

    loaded = load_config(cfg_file)
    assert loaded.selected_store_id == "lawson"
    assert loaded.print_mode == PrintMode.SIMPLEX
    assert loaded.stores["lawson"].max_pages == 30
    assert loaded.stores["lawson"].max_size_mb == 30.0
    assert loaded.compression.preset == CompressionPreset.STRONG
    assert loaded.compression.dpi == 110
