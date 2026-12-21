import {
  defaultConfig,
  effectiveMaxPages,
  loadConfig,
  resolvedCompressionParams,
  saveConfig,
} from "./config.js";
import { estimatePlan, inspectPdfFile, processSongs } from "./pdf-engine.js";

const state = {
  config: loadConfig(),
  songs: [],
  busy: false,
  lastResult: null,
  dragSrcIndex: null,
};

// DOM references
const el = {
  dropZone: document.getElementById("dropZone"),
  fileInput: document.getElementById("fileInput"),
  songList: document.getElementById("songList"),
  songCountBadge: document.getElementById("songCountBadge"),
  addMoreBtn: document.getElementById("addMoreBtn"),
  clearAllBtn: document.getElementById("clearAllBtn"),
  storeBtns: Array.from(document.querySelectorAll(".seg-btn[data-store]")),
  storeLimitBadge: document.getElementById("storeLimitBadge"),
  printModeRadios: Array.from(document.querySelectorAll('input[name="printMode"]')),
  compModeSelect: document.getElementById("compModeSelect"),
  compPresetSelect: document.getElementById("compPresetSelect"),
  compDetailText: document.getElementById("compDetailText"),
  outputPrefixInput: document.getElementById("outputPrefixInput"),
  previewSummary: document.getElementById("previewSummary"),
  previewAction: document.getElementById("previewAction"),
  runBtn: document.getElementById("runBtn"),
  progressWrap: document.getElementById("progressWrap"),
  progressBar: document.getElementById("progressBar"),
  progressText: document.getElementById("progressText"),
  resultSection: document.getElementById("resultSection"),
  resultTitle: document.getElementById("resultTitle"),
  resultMeta: document.getElementById("resultMeta"),
  resultWarnings: document.getElementById("resultWarnings"),
  resultList: document.getElementById("resultList"),
  downloadAllZipBtn: document.getElementById("downloadAllZipBtn"),
  // Settings modal
  openSettingsBtn: document.getElementById("openSettingsBtn"),
  settingsDialog: document.getElementById("settingsDialog"),
  settingsForm: document.getElementById("settingsForm"),
  closeSettingsBtn: document.getElementById("closeSettingsBtn"),
  cancelSettingsBtn: document.getElementById("cancelSettingsBtn"),
  resetSettingsBtn: document.getElementById("resetSettingsBtn"),
  tabBtns: Array.from(document.querySelectorAll(".tab-btn[data-tab]")),
  tabStores: document.getElementById("tabStores"),
  tabCompression: document.getElementById("tabCompression"),
  storeSettingsContainer: document.getElementById("storeSettingsContainer"),
  setDpi: document.getElementById("setDpi"),
  setContrast: document.getElementById("setContrast"),
  setQuality: document.getElementById("setQuality"),
  setCleanWhiteBg: document.getElementById("setCleanWhiteBg"),
  setProtectVector: document.getElementById("setProtectVector"),
  setTrailingBlank: document.getElementById("setTrailingBlank"),
  setSizeUnitBase: document.getElementById("setSizeUnitBase"),
};

function currentStore() {
  return state.config.stores[state.config.selectedStoreId];
}

function formatMb(bytes) {
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function canSharePdfFiles() {
  if (!navigator.share || !navigator.canShare) return false;
  try {
    const dummy = new File([new Uint8Array([37, 80, 68, 70])], "test.pdf", {
      type: "application/pdf",
    });
    return navigator.canShare({ files: [dummy] });
  } catch {
    return false;
  }
}

function triggerDownload(blob, fileName) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = fileName;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

async function sharePdfChunk(chunk) {
  const file = new File([chunk.bytes], chunk.fileName, { type: "application/pdf" });
  try {
    await navigator.share({
      title: chunk.fileName,
      files: [file],
    });
  } catch (err) {
    if (err?.name !== "AbortError") {
      alert(`共有できませんでした: ${err?.message || err}`);
    }
  }
}

/* --- Render UI --- */

function applyConfigToUI() {
  el.storeBtns.forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.store === state.config.selectedStoreId);
  });

  el.printModeRadios.forEach((r) => {
    r.checked = r.value === state.config.printMode;
  });

  el.compModeSelect.value = state.config.compression.mode;
  el.compPresetSelect.value = state.config.compression.preset;
  el.outputPrefixInput.value = state.config.outputPrefix;

  updateStoreBadge();
  updateCompressionLabel();
}

function updateStoreBadge() {
  const store = currentStore();
  const effPages = effectiveMaxPages(store, state.config.printMode);
  const pageDesc =
    store.limitBasis === "sheets" && state.config.printMode === "duplex"
      ? `${store.maxPages}枚（両面 ${effPages}ページ）`
      : `${effPages}ページ`;
  el.storeLimitBadge.textContent = `${store.name}の上限: 容量 ${store.maxSizeMb.toFixed(
    1
  )} MB まで / ${pageDesc} まで`;
}

function updateCompressionLabel() {
  const comp = state.config.compression;
  const isOff = comp.mode === "off";
  el.compPresetSelect.disabled = isOff;
  if (isOff) {
    el.compDetailText.textContent = "画像の再圧縮は行いません（無劣化結合・分割のみ）。";
    return;
  }
  const { dpi, contrast, jpegQuality } = resolvedCompressionParams(comp);
  const protectNote = comp.protectVectorPdfs ? "／楽譜ソフトPDFは保護" : "";
  el.compDetailText.textContent = `設定値: グレースケール・${dpi} DPI・コントラスト ${contrast.toFixed(
    2
  )}・画質 ${jpegQuality}%${protectNote}`;
}

function renderSongList() {
  el.songList.innerHTML = "";
  const isDuplex = state.config.printMode === "duplex";
  const total = state.songs.length;

  el.songCountBadge.textContent = `${total}曲`;
  el.clearAllBtn.disabled = state.busy || total === 0;
  el.runBtn.disabled = state.busy || total === 0;

  state.songs.forEach((song, idx) => {
    const hasNext = idx < total - 1;
    const needsBlank =
      isDuplex &&
      song.pageCount % 2 === 1 &&
      (hasNext || state.config.appendTrailingBlankOnDuplex);

    const li = document.createElement("li");
    li.className = "song-item";
    li.draggable = !state.busy;
    li.dataset.index = String(idx);

    li.addEventListener("dragstart", (e) => {
      state.dragSrcIndex = idx;
      li.classList.add("dragging");
      e.dataTransfer.effectAllowed = "move";
    });
    li.addEventListener("dragend", () => {
      state.dragSrcIndex = null;
      li.classList.remove("dragging");
      el.songList.querySelectorAll(".drag-target").forEach((n) => n.classList.remove("drag-target"));
    });
    li.addEventListener("dragover", (e) => {
      if (state.dragSrcIndex === null || state.dragSrcIndex === idx) return;
      e.preventDefault();
      li.classList.add("drag-target");
    });
    li.addEventListener("dragleave", () => {
      li.classList.remove("drag-target");
    });
    li.addEventListener("drop", (e) => {
      if (state.dragSrcIndex === null || state.dragSrcIndex === idx) return;
      e.preventDefault();
      const [moved] = state.songs.splice(state.dragSrcIndex, 1);
      state.songs.splice(idx, 0, moved);
      state.dragSrcIndex = null;
      renderSongList();
      updatePreview();
    });

    const num = document.createElement("div");
    num.className = "song-index";
    num.textContent = String(idx + 1);
    num.title = "ドラッグして順番を並べ替え";

    const info = document.createElement("div");
    info.className = "song-info";

    const name = document.createElement("div");
    name.className = "song-name";
    name.textContent = song.fileName;
    name.title = song.fileName;

    const meta = document.createElement("div");
    meta.className = "song-meta";
    meta.innerHTML = `
      <span>${song.pageCount}ページ</span>
      ${needsBlank ? '<span class="badge badge-blank">+白紙1p</span>' : ""}
      <span>${formatMb(song.fileSizeBytes)}</span>
      <span class="badge ${song.isScanLike ? "badge-scan" : "badge-vector"}">
        ${song.isScanLike ? "スキャン/画像" : "楽譜ソフト等"}
      </span>
    `;

    info.append(name, meta);

    const actions = document.createElement("div");
    actions.className = "song-actions";

    const upBtn = document.createElement("button");
    upBtn.type = "button";
    upBtn.className = "icon-btn";
    upBtn.textContent = "↑";
    upBtn.ariaLabel = "上へ移動";
    upBtn.disabled = state.busy || idx === 0;
    upBtn.addEventListener("click", () => moveSong(idx, -1));

    const downBtn = document.createElement("button");
    downBtn.type = "button";
    downBtn.className = "icon-btn";
    downBtn.textContent = "↓";
    downBtn.ariaLabel = "下へ移動";
    downBtn.disabled = state.busy || idx === total - 1;
    downBtn.addEventListener("click", () => moveSong(idx, 1));

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "icon-btn danger";
    delBtn.textContent = "✕";
    delBtn.ariaLabel = "削除";
    delBtn.disabled = state.busy;
    delBtn.addEventListener("click", () => removeSong(idx));

    actions.append(upBtn, downBtn, delBtn);
    li.append(num, info, actions);
    el.songList.appendChild(li);
  });
}

function updatePreview() {
  const store = currentStore();
  const est = estimatePlan({
    songs: state.songs,
    store,
    printMode: state.config.printMode,
    compression: state.config.compression,
    sizeUnitBase: state.config.sizeUnitBase,
    appendTrailingBlank: state.config.appendTrailingBlankOnDuplex,
  });

  if (est.songCount === 0) {
    el.previewSummary.textContent = "合計: 0曲";
    el.previewAction.textContent = "PDFファイルを追加すると、処理見込みを表示します。";
    el.previewAction.className = "preview-status muted";
    return;
  }

  const blankInfo =
    est.estimatedBlankPages > 0
      ? ` (+白紙 ${est.estimatedBlankPages}p = 計 ${est.combinedPages}p)`
      : "";
  el.previewSummary.textContent = `合計: ${est.songCount}曲 / ${
    est.originalPages
  }ページ${blankInfo} / ${formatMb(est.totalInputBytes)}`;

  const notes = [];
  let level = "ok";

  if (est.oversizedSingleSongs.length > 0) {
    notes.push(
      `⚠ 単曲でページ上限を超える曲があります（${est.oversizedSingleSongs.join("、")}）。`
    );
    level = "warn";
  }
  if (est.willLikelyCompress) {
    notes.push(
      est.scanSongCount > 0
        ? `スキャン系PDF（${est.scanSongCount}曲）を簡易圧縮します。`
        : "簡易圧縮を実行します。"
    );
    if (level === "ok") level = "info";
  }
  if (est.willLikelySplitPages) {
    notes.push(
      `ページ上限（${effectiveMaxPages(
        store,
        state.config.printMode
      )}p）を超えるため、曲の区切りで自動分割します。`
    );
    if (level === "ok") level = "info";
  } else if (est.willLikelySplitSize) {
    notes.push(
      `容量上限（${store.maxSizeMb.toFixed(
        1
      )}MB）を超えるため、圧縮後も超過する場合は曲の区切りで自動分割します。`
    );
    if (level === "ok") level = "info";
  }

  if (!notes.length) {
    notes.push("上限内のため、圧縮なし・1ファイルでそのまま出力できる見込みです。");
  }

  el.previewAction.textContent = notes.join(" ");
  el.previewAction.className = `preview-status ${level}`;
}

function renderResult(result) {
  state.lastResult = result;
  const store = currentStore();

  el.resultTitle.textContent = `出力完了: ${result.chunks.length} ファイル作成（対象: ${store.name}）`;
  const parts = [
    `合計 ${result.totalInputSongs} 曲`,
    `容量 ${formatMb(result.totalInputBytes)} → ${formatMb(result.totalOutputBytes)}`,
  ];
  if (result.usedCompression) parts.push("簡易圧縮あり");
  if (result.wasSplit) parts.push(`曲の区切りで ${result.chunks.length} 分割`);
  el.resultMeta.textContent = parts.join(" / ");

  if (result.warnings.length > 0) {
    el.resultWarnings.textContent =
      "⚠ ご確認事項:\n" + result.warnings.map((w) => `・${w}`).join("\n");
    el.resultWarnings.classList.remove("hidden");
  } else {
    el.resultWarnings.classList.add("hidden");
  }

  el.downloadAllZipBtn.classList.toggle("hidden", result.chunks.length < 2);

  const shareSupported = canSharePdfFiles();
  el.resultList.innerHTML = "";

  for (const chunk of result.chunks) {
    const item = document.createElement("div");
    item.className = "result-item";

    const info = document.createElement("div");
    info.className = "result-item-info";

    const fName = document.createElement("div");
    fName.className = "result-file-name";
    fName.textContent = chunk.fileName;

    const songs = document.createElement("div");
    songs.className = "result-songs";
    const compNote =
      chunk.compressedSongTitles.length > 0
        ? ` [圧縮: ${chunk.compressedSongTitles.length}曲]`
        : "";
    songs.textContent = `含まれる曲: ${chunk.songTitles.join("、")}${compNote}`;

    const stats = document.createElement("div");
    stats.className = "result-stats";
    const blankTxt =
      chunk.blankPagesInserted > 0 ? ` (白紙+${chunk.blankPagesInserted})` : "";
    stats.innerHTML = `
      <span>${chunk.totalPages}ページ${blankTxt}</span>
      <span>${formatMb(chunk.fileSizeBytes)}</span>
      <span class="${chunk.withinLimits ? "status-ok" : "status-warn"}">
        ${chunk.withinLimits ? "OK（上限内）" : "⚠ 上限超過"}
      </span>
    `;

    info.append(fName, songs, stats);

    const actions = document.createElement("div");
    actions.className = "result-item-actions";

    if (shareSupported) {
      const shareBtn = document.createElement("button");
      shareBtn.type = "button";
      shareBtn.className = "btn btn-secondary";
      shareBtn.textContent = "共有 / アプリで開く";
      shareBtn.addEventListener("click", () => sharePdfChunk(chunk));
      actions.appendChild(shareBtn);
    }

    const dlBtn = document.createElement("button");
    dlBtn.type = "button";
    dlBtn.className = "btn btn-primary";
    dlBtn.textContent = "保存 (PDF)";
    dlBtn.addEventListener("click", () => {
      const blob = new Blob([chunk.bytes], { type: "application/pdf" });
      triggerDownload(blob, chunk.fileName);
    });

    actions.appendChild(dlBtn);
    item.append(info, actions);
    el.resultList.appendChild(item);
  }

  el.resultSection.classList.remove("hidden");
  el.resultSection.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

/* --- Actions --- */

async function addPdfFiles(fileList) {
  const pdfFiles = Array.from(fileList || []).filter(
    (f) => f.type === "application/pdf" || /\.pdf$/i.test(f.name)
  );
  if (!pdfFiles.length) return;

  setBusy(true, `PDFを読み込んでいます（${pdfFiles.length}件）...`);
  const errors = [];
  for (let i = 0; i < pdfFiles.length; i++) {
    try {
      updateProgress(
        Math.round(((i + 1) / pdfFiles.length) * 100),
        `読み込み中 (${i + 1}/${pdfFiles.length}): ${pdfFiles[i].name}`
      );
      const item = await inspectPdfFile(pdfFiles[i]);
      state.songs.push(item);
    } catch (err) {
      errors.push(err?.message || String(err));
    }
  }
  setBusy(false);
  renderSongList();
  updatePreview();

  if (errors.length > 0) {
    alert("一部のPDFを読み込めませんでした:\n\n" + errors.join("\n"));
  }
}

function moveSong(index, delta) {
  const target = index + delta;
  if (target < 0 || target >= state.songs.length) return;
  [state.songs[index], state.songs[target]] = [state.songs[target], state.songs[index]];
  renderSongList();
  updatePreview();
}

function removeSong(index) {
  state.songs.splice(index, 1);
  renderSongList();
  updatePreview();
}

function setBusy(isBusy, message = "") {
  state.busy = isBusy;
  el.runBtn.disabled = isBusy || state.songs.length === 0;
  el.runBtn.textContent = isBusy ? "処理中..." : "PDFを作成（結合・最適化・分割）";
  el.addMoreBtn.disabled = isBusy;
  el.clearAllBtn.disabled = isBusy || state.songs.length === 0;
  el.openSettingsBtn.disabled = isBusy;
  el.progressWrap.classList.toggle("hidden", !isBusy);
  if (isBusy) {
    updateProgress(0, message || "処理中...");
  }
  renderSongList();
}

function updateProgress(pct, text) {
  el.progressBar.style.width = `${Math.max(0, Math.min(100, pct))}%`;
  el.progressText.textContent = text;
}

async function runProcessing() {
  if (!state.songs.length || state.busy) return;
  el.resultSection.classList.add("hidden");
  setBusy(true, "処理を開始しています...");

  try {
    const result = await processSongs({
      songs: state.songs,
      store: currentStore(),
      printMode: state.config.printMode,
      compression: state.config.compression,
      outputPrefix: state.config.outputPrefix,
      sizeUnitBase: state.config.sizeUnitBase,
      appendTrailingBlank: state.config.appendTrailingBlankOnDuplex,
      onProgress: (pct, msg) => updateProgress(pct, msg),
    });
    setBusy(false);
    renderResult(result);
  } catch (err) {
    setBusy(false);
    alert(`処理エラー:\n${err?.message || err}`);
  }
}

async function downloadAllAsZip() {
  if (!state.lastResult || !window.JSZip) return;
  const zip = new window.JSZip();
  for (const chunk of state.lastResult.chunks) {
    zip.file(chunk.fileName, chunk.bytes);
  }
  const blob = await zip.generateAsync({ type: "blob" });
  const prefix = (state.config.outputPrefix || "conbini_print").trim() || "conbini_print";
  triggerDownload(blob, `${prefix}_all.zip`);
}

/* --- Settings Modal --- */

const STORE_IDS = ["seven", "famima", "lawson", "printsmash"];

function populateSettingsModal(cfg) {
  el.storeSettingsContainer.innerHTML = "";
  for (const sid of STORE_IDS) {
    const st = cfg.stores[sid];
    const fs = document.createElement("fieldset");
    fs.className = "settings-group";
    fs.innerHTML = `
      <legend>${st.name}</legend>
      <div class="field-row-3">
        <label class="field">
          <span class="field-label">容量上限 (MB)</span>
          <input type="number" data-store-field="${sid}:maxSizeMb" min="0.5" max="100" step="0.5" value="${st.maxSizeMb}" />
        </label>
        <label class="field">
          <span class="field-label">ページ上限</span>
          <input type="number" data-store-field="${sid}:maxPages" min="1" max="999" step="1" value="${st.maxPages}" />
        </label>
        <label class="field">
          <span class="field-label">上限の数え方</span>
          <select data-store-field="${sid}:limitBasis">
            <option value="pages" ${st.limitBasis === "pages" ? "selected" : ""}>PDFページ数基準</option>
            <option value="sheets" ${st.limitBasis === "sheets" ? "selected" : ""}>紙の枚数基準（両面×2）</option>
          </select>
        </label>
      </div>
      <p class="muted-note">${st.note}</p>
    `;
    el.storeSettingsContainer.appendChild(fs);
  }

  el.setDpi.value = cfg.compression.dpi;
  el.setContrast.value = cfg.compression.contrast;
  el.setQuality.value = cfg.compression.jpegQuality;
  el.setCleanWhiteBg.checked = cfg.compression.cleanWhiteBg;
  el.setProtectVector.checked = cfg.compression.protectVectorPdfs;
  el.setTrailingBlank.checked = cfg.appendTrailingBlankOnDuplex;
  el.setSizeUnitBase.value = String(cfg.sizeUnitBase);
}

function saveSettingsFromModal() {
  for (const sid of STORE_IDS) {
    const sizeInput = el.storeSettingsContainer.querySelector(
      `[data-store-field="${sid}:maxSizeMb"]`
    );
    const pageInput = el.storeSettingsContainer.querySelector(
      `[data-store-field="${sid}:maxPages"]`
    );
    const basisSelect = el.storeSettingsContainer.querySelector(
      `[data-store-field="${sid}:limitBasis"]`
    );
    const st = state.config.stores[sid];
    st.maxSizeMb = Math.max(0.5, Math.min(100, Number(sizeInput.value) || st.maxSizeMb));
    st.maxPages = Math.max(1, Math.min(999, Math.round(Number(pageInput.value) || st.maxPages)));
    st.limitBasis = basisSelect.value === "sheets" ? "sheets" : "pages";
  }

  state.config.compression.dpi = Math.max(72, Math.min(300, Math.round(Number(el.setDpi.value) || 150)));
  state.config.compression.contrast = Math.max(1.0, Math.min(2.5, Number(el.setContrast.value) || 1.45));
  state.config.compression.jpegQuality = Math.max(30, Math.min(95, Math.round(Number(el.setQuality.value) || 72)));
  state.config.compression.cleanWhiteBg = el.setCleanWhiteBg.checked;
  state.config.compression.protectVectorPdfs = el.setProtectVector.checked;
  state.config.appendTrailingBlankOnDuplex = el.setTrailingBlank.checked;
  state.config.sizeUnitBase = Number(el.setSizeUnitBase.value) === 1024 ? 1024 : 1000;

  saveConfig(state.config);
  applyConfigToUI();
  renderSongList();
  updatePreview();
}

/* --- Event Wiring --- */

function bindEvents() {
  const openPicker = () => {
    if (!state.busy) el.fileInput.click();
  };

  el.dropZone.addEventListener("click", openPicker);
  el.dropZone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      openPicker();
    }
  });
  el.addMoreBtn.addEventListener("click", openPicker);

  el.fileInput.addEventListener("change", async () => {
    if (el.fileInput.files?.length) {
      await addPdfFiles(el.fileInput.files);
      el.fileInput.value = "";
    }
  });

  ["dragenter", "dragover"].forEach((ev) => {
    el.dropZone.addEventListener(ev, (e) => {
      e.preventDefault();
      el.dropZone.classList.add("drag-over");
    });
  });
  ["dragleave", "drop"].forEach((ev) => {
    el.dropZone.addEventListener(ev, (e) => {
      e.preventDefault();
      el.dropZone.classList.remove("drag-over");
    });
  });
  el.dropZone.addEventListener("drop", async (e) => {
    if (e.dataTransfer?.files?.length) {
      await addPdfFiles(e.dataTransfer.files);
    }
  });

  // ウィンドウ全体へのファイルドロップも受け付ける
  window.addEventListener("dragover", (e) => {
    if (e.dataTransfer?.types?.includes("Files")) e.preventDefault();
  });
  window.addEventListener("drop", async (e) => {
    if (e.target === el.dropZone || el.dropZone.contains(e.target)) return;
    if (e.dataTransfer?.files?.length) {
      e.preventDefault();
      await addPdfFiles(e.dataTransfer.files);
    }
  });

  el.clearAllBtn.addEventListener("click", () => {
    state.songs = [];
    renderSongList();
    updatePreview();
  });

  el.storeBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      state.config.selectedStoreId = btn.dataset.store;
      saveConfig(state.config);
      applyConfigToUI();
      updatePreview();
    });
  });

  el.printModeRadios.forEach((radio) => {
    radio.addEventListener("change", () => {
      if (radio.checked) {
        state.config.printMode = radio.value;
        saveConfig(state.config);
        updateStoreBadge();
        renderSongList();
        updatePreview();
      }
    });
  });

  el.compModeSelect.addEventListener("change", () => {
    state.config.compression.mode = el.compModeSelect.value;
    saveConfig(state.config);
    updateCompressionLabel();
    updatePreview();
  });

  el.compPresetSelect.addEventListener("change", () => {
    state.config.compression.preset = el.compPresetSelect.value;
    saveConfig(state.config);
    updateCompressionLabel();
    updatePreview();
  });

  el.outputPrefixInput.addEventListener("input", () => {
    state.config.outputPrefix = el.outputPrefixInput.value.trim() || "conbini_print";
    saveConfig(state.config);
  });

  el.runBtn.addEventListener("click", runProcessing);
  el.downloadAllZipBtn.addEventListener("click", downloadAllAsZip);

  // Settings modal
  el.openSettingsBtn.addEventListener("click", () => {
    populateSettingsModal(state.config);
    el.settingsDialog.showModal();
  });
  el.closeSettingsBtn.addEventListener("click", () => el.settingsDialog.close());
  el.cancelSettingsBtn.addEventListener("click", () => el.settingsDialog.close());

  el.tabBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      el.tabBtns.forEach((b) => b.classList.toggle("active", b === btn));
      el.tabStores.classList.toggle("hidden", target !== "stores");
      el.tabCompression.classList.toggle("hidden", target !== "compression");
    });
  });

  el.resetSettingsBtn.addEventListener("click", () => {
    if (!confirm("コンビニ別の上限値と圧縮設定を初期値に戻しますか？")) return;
    populateSettingsModal(defaultConfig());
  });

  el.settingsForm.addEventListener("submit", (e) => {
    e.preventDefault();
    saveSettingsFromModal();
    el.settingsDialog.close();
  });
}

function registerServiceWorker() {
  if ("serviceWorker" in navigator && window.location.protocol !== "file:") {
    navigator.serviceWorker.register("./sw.js").catch(() => {
      // ローカル検証環境等で登録失敗しても通常利用には影響しない
    });
  }
}

// Init
applyConfigToUI();
renderSongList();
updatePreview();
bindEvents();
registerServiceWorker();
