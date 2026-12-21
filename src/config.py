from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .models import (
    AppConfig,
    CompressionMode,
    CompressionPreset,
    CompressionSettings,
    LimitBasis,
    PrintMode,
    StorePreset,
)


def default_stores() -> dict[str, StorePreset]:
    return {
        "seven": StorePreset(
            id="seven",
            name="セブン-イレブン",
            max_size_mb=10.0,
            max_pages=99,
            limit_basis=LimitBasis.PAGES,
            note="ネットプリント標準（10MB / 99ページ）。店頭Wi-Fiのマルチコピーアプリは30MBまで対応。",
        ),
        "famima": StorePreset(
            id="famima",
            name="ファミリーマート",
            max_size_mb=10.0,
            max_pages=50,
            limit_basis=LimitBasis.PAGES,
            note="ネットワークプリント標準（10MB / B5〜B4は50ページ、A3は30ページ）。PrintSmashは30MBまで。",
        ),
        "lawson": StorePreset(
            id="lawson",
            name="ローソン",
            max_size_mb=10.0,
            max_pages=50,
            limit_basis=LimitBasis.PAGES,
            note="ネットワークプリント標準（10MB / B5〜B4は50ページ、A3は30ページ）。PrintSmashは30MBまで。",
        ),
        "printsmash": StorePreset(
            id="printsmash",
            name="PrintSmash",
            max_size_mb=30.0,
            max_pages=200,
            limit_basis=LimitBasis.PAGES,
            note="ファミマ・ローソン店頭Wi-Fiアプリ（1ファイル30MB / 200ページまで。1回の印刷上限は機種により30〜50ページのため、必要に応じ変更可）。",
        ),
    }


def default_config() -> AppConfig:
    return AppConfig(
        selected_store_id="seven",
        print_mode=PrintMode.DUPLEX,
        compression=CompressionSettings(),
        stores=default_stores(),
        output_dir="",
        output_prefix="conbini_print",
        open_folder_after=True,
        size_unit_base=1000,
        append_trailing_blank_on_duplex=False,
    )


def get_config_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        base = Path(appdata) / "ConbiniPdfTool"
    else:
        base = Path.home() / ".conbini_pdf_tool"
    return base / "config.json"


def _store_to_dict(store: StorePreset) -> dict[str, Any]:
    return {
        "id": store.id,
        "name": store.name,
        "max_size_mb": store.max_size_mb,
        "max_pages": store.max_pages,
        "limit_basis": store.limit_basis.value,
        "note": store.note,
    }


def _store_from_dict(data: dict[str, Any], fallback: StorePreset) -> StorePreset:
    try:
        basis = LimitBasis(data.get("limit_basis", fallback.limit_basis.value))
    except ValueError:
        basis = fallback.limit_basis
    return StorePreset(
        id=str(data.get("id", fallback.id)),
        name=str(data.get("name", fallback.name)),
        max_size_mb=max(0.5, float(data.get("max_size_mb", fallback.max_size_mb))),
        max_pages=max(1, int(data.get("max_pages", fallback.max_pages))),
        limit_basis=basis,
        note=str(data.get("note", fallback.note)),
    )


def load_config(path: Path | None = None) -> AppConfig:
    cfg = default_config()
    target = path or get_config_path()
    if not target.exists():
        return cfg

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return cfg

    if not isinstance(raw, dict):
        return cfg

    stores_raw = raw.get("stores", {})
    if isinstance(stores_raw, dict):
        defaults = default_stores()
        merged_stores: dict[str, StorePreset] = {}
        for store_id, fallback in defaults.items():
            entry = stores_raw.get(store_id)
            if isinstance(entry, dict):
                merged_stores[store_id] = _store_from_dict(entry, fallback)
            else:
                merged_stores[store_id] = fallback
        cfg.stores = merged_stores

    selected = raw.get("selected_store_id", cfg.selected_store_id)
    if selected in cfg.stores:
        cfg.selected_store_id = selected

    try:
        cfg.print_mode = PrintMode(raw.get("print_mode", cfg.print_mode.value))
    except ValueError:
        pass

    comp_raw = raw.get("compression", {})
    if isinstance(comp_raw, dict):
        try:
            mode = CompressionMode(comp_raw.get("mode", cfg.compression.mode.value))
        except ValueError:
            mode = cfg.compression.mode
        try:
            preset = CompressionPreset(comp_raw.get("preset", cfg.compression.preset.value))
        except ValueError:
            preset = cfg.compression.preset
        cfg.compression = CompressionSettings(
            mode=mode,
            preset=preset,
            dpi=max(72, min(300, int(comp_raw.get("dpi", cfg.compression.dpi)))),
            contrast=max(1.0, min(3.0, float(comp_raw.get("contrast", cfg.compression.contrast)))),
            jpeg_quality=max(30, min(95, int(comp_raw.get("jpeg_quality", cfg.compression.jpeg_quality)))),
            clean_white_bg=bool(comp_raw.get("clean_white_bg", cfg.compression.clean_white_bg)),
            protect_vector_pdfs=bool(comp_raw.get("protect_vector_pdfs", cfg.compression.protect_vector_pdfs)),
        )

    cfg.output_dir = str(raw.get("output_dir", cfg.output_dir))
    cfg.output_prefix = str(raw.get("output_prefix", cfg.output_prefix)) or "conbini_print"
    cfg.open_folder_after = bool(raw.get("open_folder_after", cfg.open_folder_after))
    size_base = int(raw.get("size_unit_base", cfg.size_unit_base))
    cfg.size_unit_base = 1024 if size_base == 1024 else 1000
    cfg.append_trailing_blank_on_duplex = bool(
        raw.get("append_trailing_blank_on_duplex", cfg.append_trailing_blank_on_duplex)
    )
    return cfg


def save_config(cfg: AppConfig, path: Path | None = None) -> None:
    target = path or get_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "selected_store_id": cfg.selected_store_id,
        "print_mode": cfg.print_mode.value,
        "compression": {
            "mode": cfg.compression.mode.value,
            "preset": cfg.compression.preset.value,
            "dpi": cfg.compression.dpi,
            "contrast": cfg.compression.contrast,
            "jpeg_quality": cfg.compression.jpeg_quality,
            "clean_white_bg": cfg.compression.clean_white_bg,
            "protect_vector_pdfs": cfg.compression.protect_vector_pdfs,
        },
        "stores": {sid: _store_to_dict(st) for sid, st in cfg.stores.items()},
        "output_dir": cfg.output_dir,
        "output_prefix": cfg.output_prefix,
        "open_folder_after": cfg.open_folder_after,
        "size_unit_base": cfg.size_unit_base,
        "append_trailing_blank_on_duplex": cfg.append_trailing_blank_on_duplex,
    }
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
