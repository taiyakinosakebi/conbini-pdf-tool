const STORAGE_KEY = "conbini_pdf_tool_config_v1";

export const COMPRESSION_PRESET_VALUES = {
  light: { dpi: 200, contrast: 1.25, jpegQuality: 82 },
  standard: { dpi: 150, contrast: 1.45, jpegQuality: 72 },
  strong: { dpi: 120, contrast: 1.65, jpegQuality: 58 },
};

export function defaultStores() {
  return {
    seven: {
      id: "seven",
      name: "セブン-イレブン",
      maxSizeMb: 10.0,
      maxPages: 99,
      limitBasis: "pages",
      note: "ネットプリント標準（10MB / 99ページ）。店頭Wi-Fiのマルチコピーアプリは30MBまで対応。",
    },
    famima: {
      id: "famima",
      name: "ファミリーマート",
      maxSizeMb: 10.0,
      maxPages: 50,
      limitBasis: "pages",
      note: "ネットワークプリント標準（10MB / B5〜B4は50ページ、A3は30ページ）。PrintSmashは30MBまで。",
    },
    lawson: {
      id: "lawson",
      name: "ローソン",
      maxSizeMb: 10.0,
      maxPages: 50,
      limitBasis: "pages",
      note: "ネットワークプリント標準（10MB / B5〜B4は50ページ、A3は30ページ）。PrintSmashは30MBまで。",
    },
    printsmash: {
      id: "printsmash",
      name: "PrintSmash",
      maxSizeMb: 30.0,
      maxPages: 200,
      limitBasis: "pages",
      note: "ファミマ・ローソン店頭Wi-Fiアプリ（1ファイル30MB / 200ページまで。1回の印刷上限は機種により30〜50ページのため、必要に応じ変更可）。",
    },
  };
}

export function defaultConfig() {
  return {
    selectedStoreId: "seven",
    printMode: "duplex", // "duplex" | "simplex"
    compression: {
      mode: "auto", // "auto" | "off" | "always"
      preset: "standard", // "light" | "standard" | "strong" | "custom"
      dpi: 150,
      contrast: 1.45,
      jpegQuality: 72,
      cleanWhiteBg: true,
      protectVectorPdfs: true,
    },
    stores: defaultStores(),
    outputPrefix: "conbini_print",
    sizeUnitBase: 1000, // 1000=安全側(10MB=10,000,000B), 1024=MiB基準
    appendTrailingBlankOnDuplex: false,
  };
}

export function effectiveMaxPages(store, printMode) {
  if (store.limitBasis === "sheets" && printMode === "duplex") {
    return store.maxPages * 2;
  }
  return store.maxPages;
}

export function maxSizeBytes(store, sizeUnitBase = 1000) {
  return Math.floor(store.maxSizeMb * sizeUnitBase * sizeUnitBase);
}

export function resolvedCompressionParams(compression) {
  if (compression.preset in COMPRESSION_PRESET_VALUES) {
    return { ...COMPRESSION_PRESET_VALUES[compression.preset] };
  }
  return {
    dpi: compression.dpi,
    contrast: compression.contrast,
    jpegQuality: compression.jpegQuality,
  };
}

function clamp(val, min, max, fallback) {
  const num = Number(val);
  if (!Number.isFinite(num)) return fallback;
  return Math.min(max, Math.max(min, num));
}

export function loadConfig() {
  const cfg = defaultConfig();
  try {
    const rawStr = localStorage.getItem(STORAGE_KEY);
    if (!rawStr) return cfg;
    const raw = JSON.parse(rawStr);
    if (!raw || typeof raw !== "object") return cfg;

    if (raw.stores && typeof raw.stores === "object") {
      const defaults = defaultStores();
      for (const sid of Object.keys(defaults)) {
        const entry = raw.stores[sid];
        if (entry && typeof entry === "object") {
          cfg.stores[sid] = {
            ...defaults[sid],
            maxSizeMb: clamp(entry.maxSizeMb, 0.5, 100, defaults[sid].maxSizeMb),
            maxPages: Math.round(clamp(entry.maxPages, 1, 999, defaults[sid].maxPages)),
            limitBasis: entry.limitBasis === "sheets" ? "sheets" : "pages",
          };
        }
      }
    }

    if (raw.selectedStoreId && raw.selectedStoreId in cfg.stores) {
      cfg.selectedStoreId = raw.selectedStoreId;
    }
    if (raw.printMode === "simplex" || raw.printMode === "duplex") {
      cfg.printMode = raw.printMode;
    }

    if (raw.compression && typeof raw.compression === "object") {
      const c = raw.compression;
      cfg.compression = {
        mode: ["auto", "off", "always"].includes(c.mode) ? c.mode : "auto",
        preset: ["light", "standard", "strong", "custom"].includes(c.preset)
          ? c.preset
          : "standard",
        dpi: Math.round(clamp(c.dpi, 72, 300, 150)),
        contrast: clamp(c.contrast, 1.0, 2.5, 1.45),
        jpegQuality: Math.round(clamp(c.jpegQuality, 30, 95, 72)),
        cleanWhiteBg:
          typeof c.cleanWhiteBg === "boolean" ? c.cleanWhiteBg : true,
        protectVectorPdfs:
          typeof c.protectVectorPdfs === "boolean" ? c.protectVectorPdfs : true,
      };
    }

    if (typeof raw.outputPrefix === "string" && raw.outputPrefix.trim()) {
      cfg.outputPrefix = raw.outputPrefix.trim();
    }
    cfg.sizeUnitBase = raw.sizeUnitBase === 1024 ? 1024 : 1000;
    cfg.appendTrailingBlankOnDuplex = Boolean(raw.appendTrailingBlankOnDuplex);
  } catch {
    // 破損時は初期値を返す
  }
  return cfg;
}

export function saveConfig(cfg) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(cfg));
  } catch {
    // プライベートブラウズ等で保存不可でも動作継続
  }
}
