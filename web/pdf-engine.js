import * as pdfjsLib from "./vendor/pdf.min.js";
import {
  effectiveMaxPages,
  maxSizeBytes,
  resolvedCompressionParams,
} from "./config.js";

pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  "./vendor/pdf.worker.min.js",
  import.meta.url
).toString();

function getPdfLib() {
  if (!window.PDFLib) {
    throw new Error("PDFライブラリの読み込みに失敗しました。ページを再読み込みしてください。");
  }
  return window.PDFLib;
}

function stripExtension(filename) {
  return filename.replace(/\.pdf$/i, "") || filename;
}

function sanitizePrefix(prefix) {
  const cleaned = (prefix || "").trim().replace(/[\\/:*?"<>|]/g, "");
  return cleaned || "conbini_print";
}

/**
 * pdf-lib のページオブジェクトから大きなラスタ画像の有無を判定する。
 */
function pageHasLargeRasterImage(doc, page) {
  const { PDFDict, PDFName, PDFNumber } = getPdfLib();
  try {
    const resources = page.node.Resources();
    if (!resources) return false;
    const xObjects = resources.lookup(PDFName.of("XObject"));
    if (!(xObjects instanceof PDFDict)) return false;

    const subtypeKey = PDFName.of("Subtype");
    const imageVal = PDFName.of("Image");
    const widthKey = PDFName.of("Width");
    const heightKey = PDFName.of("Height");

    let maxPixels = 0;
    for (const [, ref] of xObjects.entries()) {
      const obj = doc.context.lookup(ref);
      const dict = obj?.dict;
      if (!(dict instanceof PDFDict)) continue;
      const subtype = dict.lookup(subtypeKey);
      if (subtype !== imageVal) continue;

      const wObj = dict.lookup(widthKey);
      const hObj = dict.lookup(heightKey);
      const w = wObj instanceof PDFNumber ? wObj.asNumber() : 0;
      const h = hObj instanceof PDFNumber ? hObj.asNumber() : 0;
      const pixels = w * h;
      if (pixels > maxPixels) maxPixels = pixels;
    }

    // フルページスキャン画像（例: 600x800 以上 ≈ 48万画素以上）を検出
    return maxPixels >= 350_000;
  } catch {
    return false;
  }
}

/**
 * PDFファイルを読み込み、ページ数・サイズ・スキャン/画像主体かを解析する。
 */
export async function inspectPdfFile(file) {
  const { PDFDocument } = getPdfLib();
  const arrayBuf = await file.arrayBuffer();
  const bytes = new Uint8Array(arrayBuf);

  let doc;
  try {
    doc = await PDFDocument.load(bytes, { ignoreEncryption: false });
  } catch (err) {
    const msg = String(err?.message || err);
    if (/encrypt/i.test(msg) || /password/i.test(msg)) {
      throw new Error(`パスワード保護されたPDFは処理できません: ${file.name}`);
    }
    throw new Error(`PDFを開けませんでした（${file.name}）: ${msg}`);
  }

  const pageCount = doc.getPageCount();
  if (pageCount === 0) {
    throw new Error(`ページが存在しないPDFです: ${file.name}`);
  }

  // 最大8ページを等間隔サンプリングして画像主体かどうかを判定
  const sampleCount = Math.min(pageCount, 8);
  const indices = new Set();
  if (sampleCount === pageCount) {
    for (let i = 0; i < pageCount; i++) indices.add(i);
  } else {
    const step = (pageCount - 1) / (sampleCount - 1);
    for (let i = 0; i < sampleCount; i++) indices.add(Math.round(i * step));
  }

  let imageHeavyPages = 0;
  for (const idx of indices) {
    const page = doc.getPage(idx);
    if (pageHasLargeRasterImage(doc, page)) {
      imageHeavyPages += 1;
    }
  }

  const bytesPerPage = bytes.byteLength / pageCount;
  const isScanLike =
    imageHeavyPages / indices.size >= 0.5 ||
    (bytesPerPage >= 300_000 && imageHeavyPages > 0) ||
    bytesPerPage >= 600_000;

  return {
    id: `${Date.now()}_${Math.random().toString(36).slice(2, 9)}`,
    fileName: file.name,
    title: stripExtension(file.name),
    pageCount,
    fileSizeBytes: bytes.byteLength,
    isScanLike,
    bytes,
  };
}

/**
 * UIのリアルタイム見込み表示を高速計算する。
 */
export function estimatePlan({
  songs,
  store,
  printMode,
  compression,
  sizeUnitBase = 1000,
  appendTrailingBlank = false,
}) {
  if (!songs.length) {
    return {
      songCount: 0,
      originalPages: 0,
      estimatedBlankPages: 0,
      combinedPages: 0,
      totalInputBytes: 0,
      scanSongCount: 0,
      willLikelyCompress: false,
      willLikelySplitPages: false,
      willLikelySplitSize: false,
      oversizedSingleSongs: [],
    };
  }

  const originalPages = songs.reduce((sum, s) => sum + s.pageCount, 0);
  let blankPages = 0;
  if (printMode === "duplex") {
    songs.forEach((song, i) => {
      const hasNext = i < songs.length - 1;
      if (song.pageCount % 2 === 1 && (hasNext || appendTrailingBlank)) {
        blankPages += 1;
      }
    });
  }

  const combinedPages = originalPages + blankPages;
  const totalBytes = songs.reduce((sum, s) => sum + s.fileSizeBytes, 0);
  const scanCount = songs.filter((s) => s.isScanLike).length;

  const limitBytes = maxSizeBytes(store, sizeUnitBase);
  const limitPages = effectiveMaxPages(store, printMode);

  let willCompress = false;
  if (compression.mode === "always") {
    willCompress = scanCount > 0 || !compression.protectVectorPdfs;
  } else if (compression.mode === "auto") {
    if (totalBytes > limitBytes && (scanCount > 0 || !compression.protectVectorPdfs)) {
      willCompress = true;
    } else if (songs.some((s) => s.fileSizeBytes > limitBytes)) {
      willCompress = true;
    }
  }

  const oversizedSingleSongs = songs
    .filter((s) => s.pageCount > limitPages)
    .map((s) => s.title);

  return {
    songCount: songs.length,
    originalPages,
    estimatedBlankPages: blankPages,
    combinedPages,
    totalInputBytes: totalBytes,
    scanSongCount: scanCount,
    willLikelyCompress: willCompress,
    willLikelySplitPages: combinedPages > limitPages,
    willLikelySplitSize: totalBytes > limitBytes,
    oversizedSingleSongs,
  };
}

/**
 * 楽譜向けにグレースケール化・コントラスト強調・白背景クリーンアップを行う高速LUT処理。
 */
function enhanceGrayscaleImageData(imageData, contrast, cleanWhiteBg) {
  const data = imageData.data;
  const pixelCount = data.length >>> 2;
  const gray = new Uint8Array(pixelCount);
  const hist = new Uint32Array(256);

  // 1. グレースケール変換＆ヒストグラム集計
  for (let i = 0, p = 0; i < data.length; i += 4, p += 1) {
    const lum = (data[i] * 77 + data[i + 1] * 150 + data[i + 2] * 29) >> 8;
    gray[p] = lum;
    hist[lum] += 1;
  }

  // 中央値輝度を求める
  const half = pixelCount >>> 1;
  let acc = 0;
  let median = 255;
  for (let v = 0; v < 256; v++) {
    acc += hist[v];
    if (acc >= half) {
      median = v;
      break;
    }
  }

  // 2. 256段階の変換LUTを事前計算（各画素への適用を超高速化）
  let lo = 0;
  let hi = 255;
  const isLightPaper = cleanWhiteBg && median >= 170;
  if (isLightPaper) {
    const lowTarget = Math.floor(pixelCount * 0.003);
    const highTarget = Math.floor(pixelCount * 0.98);
    let c = 0;
    for (let v = 0; v < 256; v++) {
      c += hist[v];
      if (c >= lowTarget) {
        lo = v;
        break;
      }
    }
    c = 0;
    for (let v = 0; v < 256; v++) {
      c += hist[v];
      if (c >= highTarget) {
        hi = v;
        break;
      }
    }
    if (hi <= lo + 10) {
      lo = 0;
      hi = 255;
    }
  }

  const lut = new Uint8Array(256);
  const whiteCut = 232;
  for (let v = 0; v < 256; v++) {
    // オートコントラスト
    let x = v;
    if (isLightPaper && hi > lo) {
      x = ((v - lo) * 255) / (hi - lo);
      if (x < 0) x = 0;
      if (x > 255) x = 255;
    }
    // コントラスト強調（中心128）
    if (Math.abs(contrast - 1.0) > 1e-3) {
      x = (x - 128) * contrast + 128;
      if (x < 0) x = 0;
      if (x > 255) x = 255;
    }
    // 紙の薄いグレー背景を純白(255)に整える
    if (isLightPaper) {
      if (x >= whiteCut) {
        x = 255;
      } else {
        x = (x * 255) / whiteCut;
      }
    }
    lut[v] = Math.max(0, Math.min(255, Math.round(x)));
  }

  // 3. LUT適用
  for (let i = 0, p = 0; i < data.length; i += 4, p += 1) {
    const out = lut[gray[p]];
    data[i] = out;
    data[i + 1] = out;
    data[i + 2] = out;
    data[i + 3] = 255;
  }
}

function canvasToJpegBytes(canvas, qualityPercent) {
  const quality = Math.max(0.3, Math.min(0.95, qualityPercent / 100));
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          reject(new Error("画像のJPEG変換に失敗しました。"));
          return;
        }
        blob
          .arrayBuffer()
          .then((buf) => resolve(new Uint8Array(buf)))
          .catch(reject);
      },
      "image/jpeg",
      quality
    );
  });
}

/**
 * PDFの各ページをブラウザ内でレンダリングし、グレースケール・解像度低下・コントラスト強調して再生成する。
 */
export async function compressPdfBytes(
  sourceBytes,
  { dpi, contrast, jpegQuality, cleanWhiteBg = true },
  onPageProgress = null
) {
  const { PDFDocument } = getPdfLib();

  // pdf.js のワーカーがArrayBufferをdetachするため必ずコピーを渡す
  const loadingTask = pdfjsLib.getDocument({
    data: sourceBytes.slice(),
    useSystemFonts: true,
    isEvalSupported: false,
  });
  const srcPdf = await loadingTask.promise;
  const outDoc = await PDFDocument.create();

  // iOS Safari 等の Canvas メモリ上限対策（最大辺を 3000px に制限）
  const MAX_CANVAS_EDGE = 3000;

  try {
    const numPages = srcPdf.numPages;
    for (let pageNum = 1; pageNum <= numPages; pageNum++) {
      if (onPageProgress) onPageProgress(pageNum, numPages);

      const page = await srcPdf.getPage(pageNum);
      const baseVp = page.getViewport({ scale: 1.0 });
      let scale = dpi / 72.0;
      const maxEdge = Math.max(baseVp.width, baseVp.height);
      if (maxEdge * scale > MAX_CANVAS_EDGE) {
        scale = MAX_CANVAS_EDGE / maxEdge;
      }

      const renderVp = page.getViewport({ scale });
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(renderVp.width));
      canvas.height = Math.max(1, Math.round(renderVp.height));

      const ctx = canvas.getContext("2d", { willReadFrequently: true });
      ctx.fillStyle = "#FFFFFF";
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      await page.render({ canvasContext: ctx, viewport: renderVp }).promise;
      page.cleanup();

      const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
      enhanceGrayscaleImageData(imgData, contrast, cleanWhiteBg);
      ctx.putImageData(imgData, 0, 0);

      const jpgBytes = await canvasToJpegBytes(canvas, jpegQuality);

      // メモリ即時解放（スマホブラウザの安定性確保）
      canvas.width = 0;
      canvas.height = 0;

      const embedded = await outDoc.embedJpg(jpgBytes);
      const newPage = outDoc.addPage([baseVp.width, baseVp.height]);
      newPage.drawImage(embedded, {
        x: 0,
        y: 0,
        width: baseVp.width,
        height: baseVp.height,
      });
    }

    return await outDoc.save({ useObjectStreams: true });
  } finally {
    await srcPdf.destroy();
  }
}

/**
 * 指定された曲群を順番に結合し、両面印刷時は奇数ページ曲の末尾に白紙を1ページ挿入する。
 */
export async function buildChunkPdfBytes(
  songEntries,
  printMode,
  appendTrailingBlank = false
) {
  const { PDFDocument } = getPdfLib();
  const outDoc = await PDFDocument.create();
  let blankCount = 0;
  const totalSongs = songEntries.length;

  for (let idx = 0; idx < totalSongs; idx++) {
    const { bytes } = songEntries[idx];
    const srcDoc = await PDFDocument.load(bytes);
    const pageIndices = srcDoc.getPageIndices();
    const copiedPages = await outDoc.copyPages(srcDoc, pageIndices);
    for (const p of copiedPages) {
      outDoc.addPage(p);
    }

    const hasNext = idx < totalSongs - 1;
    if (
      printMode === "duplex" &&
      pageIndices.length % 2 === 1 &&
      (hasNext || appendTrailingBlank)
    ) {
      const lastPage = srcDoc.getPage(pageIndices.length - 1);
      const { width, height } = lastPage.getSize();
      outDoc.addPage([width, height]);
      blankCount += 1;
    }
  }

  const outBytes = await outDoc.save({ useObjectStreams: true });
  return {
    bytes: outBytes,
    totalPages: outDoc.getPageCount(),
    blankCount,
  };
}

async function tryCompressSong(originalBytes, params, onPageProgress) {
  const compressed = await compressPdfBytes(originalBytes, params, onPageProgress);
  if (compressed.byteLength < originalBytes.byteLength) {
    return { bytes: compressed, didCompress: true };
  }
  return { bytes: originalBytes, didCompress: false };
}

async function fallbackCompressSingleSong(
  currentBytes,
  originalBytes,
  limitBytes,
  baseContrast,
  cleanWhiteBg
) {
  let bestBytes = currentBytes;
  let changed = currentBytes !== originalBytes;

  const fallbackSteps = [
    { dpi: 135, contrast: Math.max(baseContrast, 1.5), jpegQuality: 62 },
    { dpi: 120, contrast: Math.max(baseContrast, 1.6), jpegQuality: 52 },
    { dpi: 100, contrast: Math.max(baseContrast, 1.7), jpegQuality: 44 },
    { dpi: 85, contrast: Math.max(baseContrast, 1.8), jpegQuality: 38 },
  ];

  for (const step of fallbackSteps) {
    if (bestBytes.byteLength <= limitBytes) break;
    const candidate = await compressPdfBytes(originalBytes, {
      ...step,
      cleanWhiteBg,
    });
    if (candidate.byteLength < bestBytes.byteLength) {
      bestBytes = candidate;
      changed = true;
    }
  }

  return { bytes: bestBytes, didCompress: changed };
}

function buildOversizeWarnings(title, actualBytes, actualPages, limitBytes, limitPages, store) {
  const msgs = [];
  if (actualPages > limitPages) {
    msgs.push(
      `「${title}」は1曲単独でページ上限を超えています（${actualPages}ページ / ${store.name}上限 ${limitPages}ページ）。曲の途中分割は行わずに1ファイルで出力しました。`
    );
  }
  if (actualBytes > limitBytes) {
    const actualMb = (actualBytes / (1024 * 1024)).toFixed(2);
    msgs.push(
      `「${title}」は1曲単独で容量上限を超えています（${actualMb}MB / ${store.name}上限 ${store.maxSizeMb.toFixed(1)}MB）。店頭Wi-Fiアプリ（30MB上限）の利用や手動分割をご検討ください。`
    );
  }
  return msgs;
}

function buildOutputFileNames(prefix, count) {
  const clean = sanitizePrefix(prefix);
  if (count === 1) return [`${clean}.pdf`];
  const width = Math.max(2, String(count).length);
  return Array.from({ length: count }, (_, idx) => {
    const num = String(idx + 1).padStart(width, "0");
    return `${clean}_${num}.pdf`;
  });
}

/**
 * メイン処理パイプライン: 結合 -> 簡易圧縮 -> それでも上限を超える場合に曲の区切りで自動分割。
 */
export async function processSongs({
  songs,
  store,
  printMode,
  compression,
  outputPrefix = "conbini_print",
  sizeUnitBase = 1000,
  appendTrailingBlank = false,
  onProgress = null,
}) {
  if (!songs.length) {
    throw new Error("処理対象のPDFが選択されていません。");
  }

  const report = (pct, msg) => {
    if (onProgress) onProgress(pct, msg);
  };

  const limitBytes = maxSizeBytes(store, sizeUnitBase);
  const limitPages = effectiveMaxPages(store, printMode);
  const totalInputBytes = songs.reduce((sum, s) => sum + s.fileSizeBytes, 0);
  const warnings = [];

  const originalBytesList = songs.map((s) => s.bytes);
  const workingBytesList = [...originalBytesList];
  const compressedFlags = songs.map(() => false);

  // 1. 無圧縮での結合状態を確認
  report(12, "結合後の容量とページ数を確認しています...");
  let combined = await buildChunkPdfBytes(
    songs.map((song, i) => ({ song, bytes: workingBytesList[i] })),
    printMode,
    appendTrailingBlank
  );

  // 2. 圧縮判定＆実行
  const params = resolvedCompressionParams(compression);
  let shouldCompressPass = false;
  if (compression.mode === "always") {
    shouldCompressPass = true;
  } else if (compression.mode === "auto") {
    if (
      combined.bytes.byteLength > limitBytes ||
      workingBytesList.some((b) => b.byteLength > limitBytes)
    ) {
      shouldCompressPass = true;
    }
  }

  if (shouldCompressPass && compression.mode !== "off") {
    const targetIndices = [];
    songs.forEach((song, idx) => {
      if (song.isScanLike) {
        targetIndices.push(idx);
      } else if (!compression.protectVectorPdfs) {
        targetIndices.push(idx);
      } else if (workingBytesList[idx].byteLength > limitBytes) {
        targetIndices.push(idx);
      }
    });

    for (let step = 0; step < targetIndices.length; step++) {
      const idx = targetIndices[step];
      const song = songs[idx];
      const basePct = 20 + Math.floor((45 * step) / Math.max(targetIndices.length, 1));
      report(basePct, `簡易圧縮中 (${step + 1}/${targetIndices.length}): ${song.title}`);

      const res = await tryCompressSong(
        originalBytesList[idx],
        { ...params, cleanWhiteBg: compression.cleanWhiteBg },
        (pageNum, total) => {
          const subPct =
            basePct +
            Math.floor((45 / Math.max(targetIndices.length, 1)) * (pageNum / total));
          report(
            Math.min(65, subPct),
            `簡易圧縮中 (${step + 1}/${targetIndices.length}): ${song.title} (${pageNum}/${total}p)`
          );
        }
      );
      workingBytesList[idx] = res.bytes;
      compressedFlags[idx] = res.didCompress;
    }

    // 単曲で上限を超える曲にはフォールバック圧縮を試行
    for (let idx = 0; idx < songs.length; idx++) {
      if (workingBytesList[idx].byteLength > limitBytes) {
        report(68, `追加圧縮で上限内へ調整中: ${songs[idx].title}`);
        const fb = await fallbackCompressSingleSong(
          workingBytesList[idx],
          originalBytesList[idx],
          limitBytes,
          params.contrast,
          compression.cleanWhiteBg
        );
        workingBytesList[idx] = fb.bytes;
        if (fb.didCompress) compressedFlags[idx] = true;
      }
    }

    report(72, "圧縮後の結合サイズを確認しています...");
    combined = await buildChunkPdfBytes(
      songs.map((song, i) => ({ song, bytes: workingBytesList[i] })),
      printMode,
      appendTrailingBlank
    );
  }

  // 3. 自動分割（曲の区切りで分割）
  const chunkPayloads = [];
  if (combined.bytes.byteLength <= limitBytes && combined.totalPages <= limitPages) {
    report(90, "上限内に収まりました（1ファイルで作成します）...");
    chunkPayloads.push({
      indices: songs.map((_, i) => i),
      bytes: combined.bytes,
      totalPages: combined.totalPages,
      blankCount: combined.blankCount,
      warnings: [],
    });
  } else {
    report(76, "上限を超えるため曲の区切りで自動分割しています...");
    let currentIndices = [];
    let currentBuilt = null;

    for (let idx = 0; idx < songs.length; idx++) {
      const pct = 76 + Math.floor((18 * (idx + 1)) / songs.length);
      report(pct, `分割位置を調整中 (${idx + 1}/${songs.length})...`);

      const candidateIndices = [...currentIndices, idx];
      const candidateBuilt = await buildChunkPdfBytes(
        candidateIndices.map((i) => ({ song: songs[i], bytes: workingBytesList[i] })),
        printMode,
        appendTrailingBlank
      );

      const fits =
        candidateBuilt.bytes.byteLength <= limitBytes &&
        candidateBuilt.totalPages <= limitPages;

      if (fits) {
        currentIndices = candidateIndices;
        currentBuilt = candidateBuilt;
      } else if (currentIndices.length > 0 && currentBuilt) {
        chunkPayloads.push({
          indices: currentIndices,
          bytes: currentBuilt.bytes,
          totalPages: currentBuilt.totalPages,
          blankCount: currentBuilt.blankCount,
          warnings: [],
        });

        const soloBuilt = await buildChunkPdfBytes(
          [{ song: songs[idx], bytes: workingBytesList[idx] }],
          printMode,
          appendTrailingBlank
        );
        const soloFits =
          soloBuilt.bytes.byteLength <= limitBytes && soloBuilt.totalPages <= limitPages;

        if (soloFits) {
          currentIndices = [idx];
          currentBuilt = soloBuilt;
        } else {
          const soloWarns = buildOversizeWarnings(
            songs[idx].title,
            soloBuilt.bytes.byteLength,
            soloBuilt.totalPages,
            limitBytes,
            limitPages,
            store
          );
          warnings.push(...soloWarns);
          chunkPayloads.push({
            indices: [idx],
            bytes: soloBuilt.bytes,
            totalPages: soloBuilt.totalPages,
            blankCount: soloBuilt.blankCount,
            warnings: soloWarns,
          });
          currentIndices = [];
          currentBuilt = null;
        }
      } else {
        const soloWarns = buildOversizeWarnings(
          songs[idx].title,
          candidateBuilt.bytes.byteLength,
          candidateBuilt.totalPages,
          limitBytes,
          limitPages,
          store
        );
        warnings.push(...soloWarns);
        chunkPayloads.push({
          indices: [idx],
          bytes: candidateBuilt.bytes,
          totalPages: candidateBuilt.totalPages,
          blankCount: candidateBuilt.blankCount,
          warnings: soloWarns,
        });
        currentIndices = [];
        currentBuilt = null;
      }
    }

    if (currentIndices.length > 0 && currentBuilt) {
      chunkPayloads.push({
        indices: currentIndices,
        bytes: currentBuilt.bytes,
        totalPages: currentBuilt.totalPages,
        blankCount: currentBuilt.blankCount,
        warnings: [],
      });
    }
  }

  const fileNames = buildOutputFileNames(outputPrefix, chunkPayloads.length);
  let totalOutputBytes = 0;

  const chunks = chunkPayloads.map((cp, idx) => {
    totalOutputBytes += cp.bytes.byteLength;
    return {
      fileName: fileNames[idx],
      bytes: cp.bytes,
      songTitles: cp.indices.map((i) => songs[i].title),
      totalPages: cp.totalPages,
      blankPagesInserted: cp.blankCount,
      fileSizeBytes: cp.bytes.byteLength,
      compressedSongTitles: cp.indices
        .filter((i) => compressedFlags[i])
        .map((i) => songs[i].title),
      warnings: cp.warnings,
      withinLimits:
        cp.bytes.byteLength <= limitBytes && cp.totalPages <= limitPages,
    };
  });

  report(100, "完了しました！");
  return {
    chunks,
    totalInputSongs: songs.length,
    totalInputBytes,
    totalOutputBytes,
    usedCompression: compressedFlags.some(Boolean),
    wasSplit: chunks.length > 1,
    warnings,
  };
}
