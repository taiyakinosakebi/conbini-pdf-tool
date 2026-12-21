from __future__ import annotations

import io
from pathlib import Path
from typing import Callable, List, Sequence

import pymupdf
from PIL import Image, ImageEnhance, ImageOps, ImageStat

from .models import (
    CompressionMode,
    CompressionSettings,
    OutputChunkResult,
    PlanEstimate,
    PrintMode,
    ProcessResult,
    SongItem,
    StorePreset,
)

ProgressCallback = Callable[[int, str], None]


class PdfProcessingError(Exception):
    """ユーザーに分かりやすく通知すべきPDF処理エラー。"""


def inspect_pdf(path: Path) -> SongItem:
    """PDFの基本情報と、スキャン／画像主体かどうかを解析する。"""
    resolved = Path(path)
    if not resolved.exists():
        raise PdfProcessingError(f"ファイルが見つかりません: {resolved.name}")

    file_size_bytes = resolved.stat().st_size
    try:
        doc = pymupdf.open(resolved)
    except Exception as exc:
        raise PdfProcessingError(f"PDFを開けませんでした（{resolved.name}）: {exc}") from exc

    try:
        if doc.is_encrypted:
            if not doc.authenticate(""):
                raise PdfProcessingError(
                    f"パスワード保護されたPDFは処理できません: {resolved.name}"
                )

        page_count = len(doc)
        if page_count == 0:
            raise PdfProcessingError(f"ページが存在しないPDFです: {resolved.name}")

        # 最大10ページを等間隔サンプリングして画像占有率を計算
        sample_count = min(page_count, 10)
        if sample_count == page_count:
            indices = list(range(page_count))
        else:
            step = (page_count - 1) / (sample_count - 1)
            indices = sorted({round(i * step) for i in range(sample_count)})

        coverages: list[float] = []
        image_heavy_pages = 0
        for idx in indices:
            page = doc[idx]
            rect = page.rect
            page_area = max(rect.width * rect.height, 1.0)
            img_area = 0.0
            for info in page.get_image_info(xrefs=False):
                bbox = pymupdf.Rect(info["bbox"]) & rect
                if not bbox.is_empty:
                    img_area += bbox.width * bbox.height
            ratio = min(1.0, img_area / page_area)
            coverages.append(ratio)
            if ratio >= 0.45:
                image_heavy_pages += 1

        avg_coverage = sum(coverages) / max(len(coverages), 1)
        bytes_per_page = file_size_bytes / page_count

        # スキャンPDF判定: 画像占有率が高い、または半数以上が画像ページ、または高容量＋中程度画像
        is_scan_like = (
            avg_coverage >= 0.45
            or (image_heavy_pages / len(indices)) >= 0.5
            or (bytes_per_page >= 250_000 and avg_coverage >= 0.25)
        )

        return SongItem(
            path=resolved,
            title=resolved.stem,
            page_count=page_count,
            file_size_bytes=file_size_bytes,
            is_scan_like=is_scan_like,
            image_coverage_ratio=avg_coverage,
        )
    finally:
        doc.close()


def estimate_plan(
    songs: Sequence[SongItem],
    store: StorePreset,
    print_mode: PrintMode,
    compression: CompressionSettings,
    size_unit_base: int = 1000,
    append_trailing_blank: bool = False,
) -> PlanEstimate:
    """UIのリアルタイムプレビュー用に、結合・白紙挿入・圧縮・分割の見込みを高速計算する。"""
    if not songs:
        return PlanEstimate(
            song_count=0,
            original_pages=0,
            estimated_blank_pages=0,
            combined_pages=0,
            total_input_bytes=0,
            scan_song_count=0,
            will_likely_compress=False,
            will_likely_split_pages=False,
            will_likely_split_size=False,
        )

    original_pages = sum(s.page_count for s in songs)
    blank_pages = 0
    if print_mode == PrintMode.DUPLEX:
        for i, song in enumerate(songs):
            has_next = i < len(songs) - 1
            if song.page_count % 2 == 1 and (has_next or append_trailing_blank):
                blank_pages += 1

    combined_pages = original_pages + blank_pages
    total_bytes = sum(s.file_size_bytes for s in songs)
    scan_count = sum(1 for s in songs if s.is_scan_like)

    max_bytes = store.max_size_bytes(size_unit_base)
    max_pages = store.effective_max_pages(print_mode)

    will_compress = False
    if compression.mode == CompressionMode.ALWAYS:
        will_compress = scan_count > 0 or not compression.protect_vector_pdfs
    elif compression.mode == CompressionMode.AUTO:
        if total_bytes > max_bytes and (scan_count > 0 or not compression.protect_vector_pdfs):
            will_compress = True
        elif any(s.file_size_bytes > max_bytes for s in songs):
            will_compress = True

    oversized_single = [s.title for s in songs if s.page_count > max_pages]

    return PlanEstimate(
        song_count=len(songs),
        original_pages=original_pages,
        estimated_blank_pages=blank_pages,
        combined_pages=combined_pages,
        total_input_bytes=total_bytes,
        scan_song_count=scan_count,
        will_likely_compress=will_compress,
        will_likely_split_pages=combined_pages > max_pages,
        will_likely_split_size=total_bytes > max_bytes,
        oversized_single_songs=oversized_single,
    )


def optimize_lossless_bytes(path: Path) -> bytes:
    """無劣化でPDFストリームを再圧縮・重複排除したバイト列を返す。"""
    doc = pymupdf.open(path)
    try:
        if doc.is_encrypted:
            doc.authenticate("")
        return doc.tobytes(garbage=4, deflate=True)
    finally:
        doc.close()


def _enhance_grayscale_sheet_music(
    gray_img: Image.Image,
    contrast: float,
    clean_white_bg: bool,
) -> Image.Image:
    """楽譜印刷向けにグレースケール画像のコントラスト強調＆白背景クリーンアップを行う。"""
    img = gray_img

    if clean_white_bg:
        # 通常の白地楽譜（中央値または平均輝度が高い）の場合のみ白飛ばし補正を実施
        median_luma = ImageStat.Stat(img).median[0]
        if median_luma >= 170:
            # 軽いオートコントラストでスキャンの霞みを除去
            img = ImageOps.autocontrast(img, cutoff=(0.3, 2.0))

    if abs(contrast - 1.0) > 1e-3:
        img = ImageEnhance.Contrast(img).enhance(contrast)

    if clean_white_bg:
        median_luma = ImageStat.Stat(img).median[0]
        if median_luma >= 175:
            # 紙の薄いグレー背景(230以上)を純白(255)に引き上げ、文字・五線をくっきりさせる
            white_cut = 232
            lut = [
                255 if i >= white_cut else int(round(i * 255.0 / white_cut))
                for i in range(256)
            ]
            img = img.point(lut)

    return img


def compress_pdf_bytes(
    source_bytes: bytes,
    dpi: int,
    contrast: float,
    jpeg_quality: int,
    clean_white_bg: bool = True,
) -> bytes:
    """PDF各ページをグレースケール化・解像度調整・コントラスト強調して再生成する。"""
    src_doc = pymupdf.open(stream=source_bytes, filetype="pdf")
    out_doc = pymupdf.open()
    try:
        zoom = dpi / 72.0
        matrix = pymupdf.Matrix(zoom, zoom)

        for page in src_doc:
            rect = page.rect
            pix = page.get_pixmap(matrix=matrix, colorspace=pymupdf.csGRAY, alpha=False)
            gray_img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
            enhanced = _enhance_grayscale_sheet_music(
                gray_img,
                contrast=contrast,
                clean_white_bg=clean_white_bg,
            )

            img_buf = io.BytesIO()
            enhanced.save(
                img_buf,
                format="JPEG",
                quality=jpeg_quality,
                optimize=True,
            )
            img_bytes = img_buf.getvalue()

            new_page = out_doc.new_page(width=rect.width, height=rect.height)
            new_page.insert_image(new_page.rect, stream=img_bytes)

        return out_doc.tobytes(garbage=4, deflate=True)
    finally:
        out_doc.close()
        src_doc.close()


def build_chunk_pdf_bytes(
    song_entries: Sequence[tuple[SongItem, bytes]],
    print_mode: PrintMode,
    append_trailing_blank: bool = False,
) -> tuple[bytes, int, int]:
    """
    指定された曲群を順番に結合し、両面印刷時は奇数ページ曲の末尾に白紙を挿入する。
    戻り値: (PDFバイト列, 合計ページ数, 挿入した白紙ページ数)
    """
    out_doc = pymupdf.open()
    blank_count = 0
    try:
        total_songs = len(song_entries)
        for idx, (_song, pdf_bytes) in enumerate(song_entries):
            src_doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
            try:
                src_pages = len(src_doc)
                out_doc.insert_pdf(src_doc)

                has_next = idx < total_songs - 1
                if (
                    print_mode == PrintMode.DUPLEX
                    and src_pages % 2 == 1
                    and (has_next or append_trailing_blank)
                ):
                    last_rect = src_doc[-1].rect
                    out_doc.new_page(width=last_rect.width, height=last_rect.height)
                    blank_count += 1
            finally:
                src_doc.close()

        out_bytes = out_doc.tobytes(garbage=4, deflate=True)
        return out_bytes, len(out_doc), blank_count
    finally:
        out_doc.close()


def _try_compress_song(
    original_bytes: bytes,
    dpi: int,
    contrast: float,
    jpeg_quality: int,
    clean_white_bg: bool,
) -> tuple[bytes, bool]:
    """圧縮を試み、実際に小さくなった場合のみ圧縮版を採用する。"""
    compressed = compress_pdf_bytes(
        original_bytes,
        dpi=dpi,
        contrast=contrast,
        jpeg_quality=jpeg_quality,
        clean_white_bg=clean_white_bg,
    )
    if len(compressed) < len(original_bytes):
        return compressed, True
    return original_bytes, False


def _fallback_compress_single_song(
    current_bytes: bytes,
    original_bytes: bytes,
    max_bytes: int,
    base_contrast: float,
    clean_white_bg: bool,
) -> tuple[bytes, bool]:
    """1曲単独で上限サイズを超える場合、段階的に圧縮強度を上げて上限内を目指す。"""
    best_bytes = current_bytes
    changed = current_bytes is not original_bytes

    fallback_steps = [
        (135, max(base_contrast, 1.5), 62),
        (120, max(base_contrast, 1.6), 52),
        (100, max(base_contrast, 1.7), 44),
        (85, max(base_contrast, 1.8), 38),
    ]
    for dpi, contrast, quality in fallback_steps:
        if len(best_bytes) <= max_bytes:
            break
        candidate = compress_pdf_bytes(
            original_bytes,
            dpi=dpi,
            contrast=contrast,
            jpeg_quality=quality,
            clean_white_bg=clean_white_bg,
        )
        if len(candidate) < len(best_bytes):
            best_bytes = candidate
            changed = True

    return best_bytes, changed


def _safe_output_paths(
    output_dir: Path,
    prefix: str,
    chunk_count: int,
    input_paths: set[Path],
) -> List[Path]:
    """入力ファイルと衝突しない安全な出力ファイルパス一覧を生成する。"""
    clean_prefix = "".join(c for c in prefix.strip() if c not in r'\/:*?"<>|') or "conbini_print"
    paths: List[Path] = []
    width = max(2, len(str(chunk_count)))

    for idx in range(chunk_count):
        if chunk_count == 1:
            name = f"{clean_prefix}.pdf"
        else:
            name = f"{clean_prefix}_{idx + 1:0{width}d}.pdf"
        candidate = (output_dir / name).resolve()
        if candidate in input_paths:
            stem = candidate.stem
            candidate = (output_dir / f"{stem}_out.pdf").resolve()
        paths.append(candidate)

    return paths


def process_songs(
    songs: Sequence[SongItem],
    store: StorePreset,
    print_mode: PrintMode,
    compression: CompressionSettings,
    output_dir: Path,
    output_prefix: str = "conbini_print",
    size_unit_base: int = 1000,
    append_trailing_blank: bool = False,
    progress_cb: ProgressCallback | None = None,
) -> ProcessResult:
    """
    コンビニ印刷用PDFのメイン処理パイプライン。
    順序:
      1. 読み込み＆無劣化最適化
      2. 結合チェック（両面時は奇数曲の後ろに白紙挿入）
      3. 容量上限を超えそうな場合の簡易圧縮（スキャン優先・楽譜ソフトPDF保護）
      4. それでも容量またはページ数の上限を超える場合、曲の区切りで自動分割
      5. ファイル書き出し
    """
    if not songs:
        raise PdfProcessingError("処理対象のPDFが選択されていません。")

    def report(pct: int, msg: str) -> None:
        if progress_cb:
            progress_cb(pct, msg)

    max_bytes = store.max_size_bytes(size_unit_base)
    max_pages = store.effective_max_pages(print_mode)
    total_input_bytes = sum(s.file_size_bytes for s in songs)
    warnings: List[str] = []

    # 1. 各曲の無劣化読み込み
    report(5, "PDFを読み込んでいます...")
    original_bytes_list: List[bytes] = []
    for idx, song in enumerate(songs):
        pct = 5 + int(15 * (idx + 1) / len(songs))
        report(pct, f"読み込み中 ({idx + 1}/{len(songs)}): {song.title}")
        original_bytes_list.append(optimize_lossless_bytes(song.path))

    working_bytes_list: List[bytes] = list(original_bytes_list)
    compressed_flags: List[bool] = [False] * len(songs)

    # 2. まず無圧縮での結合状態を確認
    report(25, "結合後の容量とページ数を確認しています...")
    initial_entries = list(zip(songs, working_bytes_list))
    combined_bytes, combined_pages, combined_blanks = build_chunk_pdf_bytes(
        initial_entries,
        print_mode=print_mode,
        append_trailing_blank=append_trailing_blank,
    )

    # 3. 圧縮判定＆実行（結合 -> 圧縮）
    dpi, contrast, jpeg_quality = compression.resolved_params()
    should_compress_pass = False
    if compression.mode == CompressionMode.ALWAYS:
        should_compress_pass = True
    elif compression.mode == CompressionMode.AUTO:
        if len(combined_bytes) > max_bytes or any(len(b) > max_bytes for b in working_bytes_list):
            should_compress_pass = True

    if should_compress_pass and compression.mode != CompressionMode.OFF:
        # 圧縮対象を選定（楽譜ソフトPDF保護が有効ならスキャンPDFを優先）
        target_indices: List[int] = []
        for idx, song in enumerate(songs):
            if song.is_scan_like:
                target_indices.append(idx)
            elif not compression.protect_vector_pdfs:
                target_indices.append(idx)
            elif len(working_bytes_list[idx]) > max_bytes:
                # 保護ONでも、単曲で上限を超える場合は分割不能なので圧縮対象に含める
                target_indices.append(idx)

        for step, idx in enumerate(target_indices):
            song = songs[idx]
            pct = 30 + int(35 * (step + 1) / max(len(target_indices), 1))
            report(pct, f"簡易圧縮中 ({step + 1}/{len(target_indices)}): {song.title}")
            new_bytes, did_compress = _try_compress_song(
                original_bytes_list[idx],
                dpi=dpi,
                contrast=contrast,
                jpeg_quality=jpeg_quality,
                clean_white_bg=compression.clean_white_bg,
            )
            working_bytes_list[idx] = new_bytes
            compressed_flags[idx] = did_compress

        # 圧縮後も単曲で容量上限を超える曲があれば、フォールバック圧縮を試みる
        for idx, song in enumerate(songs):
            if len(working_bytes_list[idx]) > max_bytes:
                report(68, f"追加圧縮で上限内への調整中: {song.title}")
                fb_bytes, did_fb = _fallback_compress_single_song(
                    current_bytes=working_bytes_list[idx],
                    original_bytes=original_bytes_list[idx],
                    max_bytes=max_bytes,
                    base_contrast=contrast,
                    clean_white_bg=compression.clean_white_bg,
                )
                working_bytes_list[idx] = fb_bytes
                if did_fb:
                    compressed_flags[idx] = True

        # 圧縮後の全体結合を再確認
        report(72, "圧縮後の結合サイズを確認しています...")
        combined_bytes, combined_pages, combined_blanks = build_chunk_pdf_bytes(
            list(zip(songs, working_bytes_list)),
            print_mode=print_mode,
            append_trailing_blank=append_trailing_blank,
        )

    # 4. 自動分割（それでも上限を超える場合、曲の区切りで分割）
    chunk_payloads: List[tuple[List[int], bytes, int, int, List[str]]] = []

    if len(combined_bytes) <= max_bytes and combined_pages <= max_pages:
        report(85, "上限内に収まりました（1ファイルで出力します）...")
        chunk_payloads.append(
            (list(range(len(songs))), combined_bytes, combined_pages, combined_blanks, [])
        )
    else:
        report(76, "上限を超えるため曲の区切りで自動分割しています...")
        current_indices: List[int] = []
        current_built: tuple[bytes, int, int] | None = None

        for idx in range(len(songs)):
            pct = 76 + int(14 * (idx + 1) / len(songs))
            report(pct, f"分割位置を調整中 ({idx + 1}/{len(songs)})...")

            candidate_indices = current_indices + [idx]
            candidate_entries = [(songs[i], working_bytes_list[i]) for i in candidate_indices]
            cand_bytes, cand_pages, cand_blanks = build_chunk_pdf_bytes(
                candidate_entries,
                print_mode=print_mode,
                append_trailing_blank=append_trailing_blank,
            )

            fits = len(cand_bytes) <= max_bytes and cand_pages <= max_pages

            if fits:
                current_indices = candidate_indices
                current_built = (cand_bytes, cand_pages, cand_blanks)
            else:
                if current_indices and current_built is not None:
                    # 現在のグループを確定して次のファイルへ
                    chunk_payloads.append(
                        (current_indices, current_built[0], current_built[1], current_built[2], [])
                    )
                    # 新しいグループを現在の曲だけで開始
                    solo_entries = [(songs[idx], working_bytes_list[idx])]
                    solo_bytes, solo_pages, solo_blanks = build_chunk_pdf_bytes(
                        solo_entries,
                        print_mode=print_mode,
                        append_trailing_blank=append_trailing_blank,
                    )
                    solo_fits = len(solo_bytes) <= max_bytes and solo_pages <= max_pages
                    if solo_fits:
                        current_indices = [idx]
                        current_built = (solo_bytes, solo_pages, solo_blanks)
                    else:
                        solo_warns = _build_oversize_warnings(
                            songs[idx].title,
                            len(solo_bytes),
                            solo_pages,
                            max_bytes,
                            max_pages,
                            store,
                        )
                        warnings.extend(solo_warns)
                        chunk_payloads.append(
                            ([idx], solo_bytes, solo_pages, solo_blanks, solo_warns)
                        )
                        current_indices = []
                        current_built = None
                else:
                    # 1曲目から単曲で上限オーバー（曲の途中では切らない）
                    solo_warns = _build_oversize_warnings(
                        songs[idx].title,
                        len(cand_bytes),
                        cand_pages,
                        max_bytes,
                        max_pages,
                        store,
                    )
                    warnings.extend(solo_warns)
                    chunk_payloads.append(
                        ([idx], cand_bytes, cand_pages, cand_blanks, solo_warns)
                    )
                    current_indices = []
                    current_built = None

        if current_indices and current_built is not None:
            chunk_payloads.append(
                (current_indices, current_built[0], current_built[1], current_built[2], [])
            )

    # 5. ファイル書き出し
    report(92, "PDFファイルを書き出しています...")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    input_resolved = {s.path.resolve() for s in songs}
    out_paths = _safe_output_paths(output_dir, output_prefix, len(chunk_payloads), input_resolved)

    chunk_results: List[OutputChunkResult] = []
    total_output_bytes = 0
    for out_path, (indices, pdf_bytes, total_pages, blank_pages, chunk_warns) in zip(
        out_paths, chunk_payloads
    ):
        out_path.write_bytes(pdf_bytes)
        total_output_bytes += len(pdf_bytes)
        chunk_results.append(
            OutputChunkResult(
                output_path=out_path,
                song_titles=[songs[i].title for i in indices],
                total_pages=total_pages,
                blank_pages_inserted=blank_pages,
                file_size_bytes=len(pdf_bytes),
                compressed_song_titles=[songs[i].title for i in indices if compressed_flags[i]],
                warnings=chunk_warns,
                within_limits=(len(pdf_bytes) <= max_bytes and total_pages <= max_pages),
            )
        )

    report(100, "完了しました！")
    return ProcessResult(
        chunks=chunk_results,
        total_input_songs=len(songs),
        total_input_bytes=total_input_bytes,
        total_output_bytes=total_output_bytes,
        used_compression=any(compressed_flags),
        was_split=len(chunk_results) > 1,
        warnings=warnings,
    )


def _build_oversize_warnings(
    song_title: str,
    actual_bytes: int,
    actual_pages: int,
    max_bytes: int,
    max_pages: int,
    store: StorePreset,
) -> List[str]:
    msgs: List[str] = []
    if actual_pages > max_pages:
        msgs.append(
            f"「{song_title}」は1曲単独でページ上限を超えています"
            f"（{actual_pages}ページ / {store.name}上限 {max_pages}ページ）。"
            f"曲の途中分割は行わずに1ファイルで出力しました。"
        )
    if actual_bytes > max_bytes:
        actual_mb = actual_bytes / (1024 * 1024)
        msgs.append(
            f"「{song_title}」は1曲単独で容量上限を超えています"
            f"（{actual_mb:.2f}MB / {store.name}上限 {store.max_size_mb:.1f}MB）。"
            f"店頭Wi-Fiアプリ（30MB上限）の利用や手動分割をご検討ください。"
        )
    return msgs
