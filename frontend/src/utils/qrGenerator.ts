/* SPDX-License-Identifier: MIT */
/* Copyright (C) 2026 Condominio App Contributors */

import { escapeHtml } from './security';

export type QrEcLevel = 'L' | 'M' | 'Q' | 'H';

export interface QrMatrix {
  version: number;
  size: number;
  modules: Uint8Array;
  ecLevel: QrEcLevel;
  mask: number;
}

export interface QrSvgData {
  viewBox: string;
  totalSize: number;
  pathData: string;
}

export interface QrRenderOptions {
  ecLevel?: QrEcLevel;
  quietZone?: number;
  pixelSize?: number;
  ariaLabel?: string;
}

interface EcSpec {
  readonly ecPerBlock: number;
  readonly g1Blocks: number;
  readonly g1Data: number;
  readonly g2Blocks: number;
  readonly g2Data: number;
}

const EC_LEVEL_BITS: Record<QrEcLevel, number> = {
  L: 1,
  M: 0,
  Q: 3,
  H: 2,
};

function getAlignmentPositions(version: number): number[] {
  if (version < 2) {
    return [];
  }
  const count = Math.floor(version / 7) + 2;
  const last = version * 4 + 10;
  let step = Math.ceil((last - 6) / (count - 1));
  if (step % 2 !== 0) {
    step += 1;
  }
  const positions = [6];
  for (let i = count - 2; i >= 0; i -= 1) {
    positions.push(last - i * step);
  }
  return positions;
}

const EC_RAW: Readonly<Record<QrEcLevel, string>> = {
  L: '0,0,0,0,0;7,1,19,0,0;10,1,34,0,0;15,1,55,0,0;20,1,80,0,0;26,1,108,0,0;18,2,68,0,0;20,2,78,0,0;24,2,97,0,0;30,2,116,0,0;18,2,68,2,69;20,4,81,0,0;24,2,92,2,93;26,4,107,0,0;30,3,115,1,116;22,5,87,1,88;24,5,98,1,99',
  M: '0,0,0,0,0;10,1,16,0,0;16,1,28,0,0;26,1,44,0,0;18,2,32,0,0;24,2,43,0,0;16,4,27,0,0;18,4,31,0,0;22,2,38,2,39;22,3,36,2,37;26,4,43,1,44;30,1,50,4,51;22,6,36,2,37;22,8,37,1,38;24,4,40,5,41;24,5,41,5,42;28,7,45,3,46',
  Q: '0,0,0,0,0;13,1,13,0,0;22,1,22,0,0;18,2,17,0,0;26,2,24,0,0;18,2,15,2,16;24,4,19,0,0;18,2,14,4,15;22,4,18,2,19;20,4,16,4,17;24,6,19,2,20;28,4,22,4,23;26,4,20,6,21;24,8,20,4,21;20,11,16,5,17;30,5,24,7,25;24,15,19,2,20',
  H: '0,0,0,0,0;17,1,9,0,0;28,1,16,0,0;22,2,13,0,0;16,4,9,0,0;22,2,11,2,12;28,4,15,0,0;26,4,13,1,14;26,4,14,2,15;24,4,12,4,13;28,6,15,2,16;24,3,12,8,13;28,7,14,4,15;22,12,11,4,12;24,11,12,5,13;24,11,12,7,13;30,3,15,13,16',
};

function getEcTable(ecLevel: QrEcLevel): EcSpec[] {
  return EC_RAW[ecLevel].split(';').map((entry) => {
    const [ecPerBlock, g1Blocks, g1Data, g2Blocks, g2Data] = entry.split(',').map(Number);
    return { ecPerBlock, g1Blocks, g1Data, g2Blocks, g2Data };
  });
}

interface GaloisTables {
  exp: Uint8Array;
  log: Uint8Array;
}

function buildGaloisTables(): GaloisTables {
  const exp = new Uint8Array(512);
  const log = new Uint8Array(256);
  let value = 1;
  for (let i = 0; i < 255; i += 1) {
    exp[i] = value;
    log[value] = i;
    value <<= 1;
    if (value >= 256) {
      value ^= 0x11d;
    }
  }
  for (let i = 255; i < 512; i += 1) {
    exp[i] = exp[i - 255];
  }
  return { exp, log };
}

function gfMul(gf: GaloisTables, a: number, b: number): number {
  if (a === 0 || b === 0) {
    return 0;
  }
  return gf.exp[gf.log[a] + gf.log[b]];
}

function buildRsGenerator(gf: GaloisTables, degree: number): Uint8Array {
  let poly = new Uint8Array([1]);
  for (let i = 0; i < degree; i += 1) {
    const next = new Uint8Array(poly.length + 1);
    const factor = gf.exp[i];
    for (let j = 0; j < poly.length; j += 1) {
      next[j] ^= poly[j];
      next[j + 1] ^= gfMul(gf, poly[j], factor);
    }
    poly = next;
  }
  return poly;
}

function computeRsEcc(gf: GaloisTables, data: Uint8Array, ecCount: number): Uint8Array {
  const gen = buildRsGenerator(gf, ecCount);
  const work = new Uint8Array(data.length + ecCount);
  work.set(data, 0);
  for (let i = 0; i < data.length; i += 1) {
    const coef = work[i];
    if (coef === 0) {
      continue;
    }
    for (let j = 0; j < gen.length; j += 1) {
      work[i + j] ^= gfMul(gf, gen[j], coef);
    }
  }
  return work.slice(data.length);
}

function getTotalDataBytes(spec: EcSpec): number {
  return spec.g1Blocks * spec.g1Data + spec.g2Blocks * spec.g2Data;
}

function selectVersion(byteLength: number, table: readonly EcSpec[]): number {
  for (let version = 1; version <= 16; version += 1) {
    const countBits = version <= 9 ? 8 : 16;
    const totalBits = getTotalDataBytes(table[version]) * 8;
    const neededBits = 4 + countBits + byteLength * 8;
    if (neededBits <= totalBits) {
      return version;
    }
  }
  throw new Error('El contenido excede la capacidad máxima del generador QR (versión 16).');
}

function pushBits(buffer: number[], value: number, bitCount: number): void {
  for (let i = bitCount - 1; i >= 0; i -= 1) {
    buffer.push((value >>> i) & 1);
  }
}

function encodeByteData(bytes: Uint8Array, version: number, spec: EcSpec): Uint8Array {
  const totalBytes = getTotalDataBytes(spec);
  const bits: number[] = [];

  pushBits(bits, 0b0100, 4);
  pushBits(bits, bytes.length, version <= 9 ? 8 : 16);
  for (const byte of bytes) {
    pushBits(bits, byte, 8);
  }
  pushBits(bits, 0, 4);

  const output = new Uint8Array(totalBytes);
  for (let i = 0; i < bits.length / 8; i += 1) {
    let val = 0;
    for (let b = 0; b < 8; b += 1) {
      val = (val << 1) | bits[i * 8 + b];
    }
    output[i] = val;
  }

  const padBytes = [0xec, 0x11];
  for (let i = bits.length / 8, padIdx = 0; i < totalBytes; i += 1, padIdx += 1) {
    output[i] = padBytes[padIdx % 2];
  }
  return output;
}

function interleaveCodewords(gf: GaloisTables, data: Uint8Array, spec: EcSpec): Uint8Array {
  const dataBlocks: Uint8Array[] = [];
  const ecBlocks: Uint8Array[] = [];
  let offset = 0;

  for (let i = 0; i < spec.g1Blocks; i += 1) {
    const block = data.slice(offset, offset + spec.g1Data);
    dataBlocks.push(block);
    ecBlocks.push(computeRsEcc(gf, block, spec.ecPerBlock));
    offset += spec.g1Data;
  }
  for (let i = 0; i < spec.g2Blocks; i += 1) {
    const block = data.slice(offset, offset + spec.g2Data);
    dataBlocks.push(block);
    ecBlocks.push(computeRsEcc(gf, block, spec.ecPerBlock));
    offset += spec.g2Data;
  }

  const totalBlocks = spec.g1Blocks + spec.g2Blocks;
  const maxDataLen = Math.max(spec.g1Data, spec.g2Data);
  const result = new Uint8Array(data.length + totalBlocks * spec.ecPerBlock);
  let idx = 0;

  for (let col = 0; col < maxDataLen; col += 1) {
    for (const block of dataBlocks) {
      if (col < block.length) {
        result[idx] = block[col];
        idx += 1;
      }
    }
  }
  for (let col = 0; col < spec.ecPerBlock; col += 1) {
    for (const block of ecBlocks) {
      result[idx] = block[col];
      idx += 1;
    }
  }
  return result;
}

function setFunctionModule(
  modules: Uint8Array,
  isFunction: Uint8Array,
  size: number,
  row: number,
  col: number,
  dark: boolean,
): void {
  const pos = row * size + col;
  modules[pos] = dark ? 1 : 0;
  isFunction[pos] = 1;
}

function placeFinderPattern(
  modules: Uint8Array,
  isFunction: Uint8Array,
  size: number,
  topRow: number,
  leftCol: number,
): void {
  for (let dr = -1; dr <= 7; dr += 1) {
    const r = topRow + dr;
    if (r < 0 || r >= size) {
      continue;
    }
    for (let dc = -1; dc <= 7; dc += 1) {
      const c = leftCol + dc;
      if (c < 0 || c >= size) {
        continue;
      }
      const inOuter = dr === 0 || dr === 6 || dc === 0 || dc === 6;
      const inInner = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
      const isSeparator = dr === -1 || dr === 7 || dc === -1 || dc === 7;
      const dark = !isSeparator && (inOuter || inInner);
      setFunctionModule(modules, isFunction, size, r, c, dark);
    }
  }
}

function placeAlignmentPattern(
  modules: Uint8Array,
  isFunction: Uint8Array,
  size: number,
  centerRow: number,
  centerCol: number,
): void {
  for (let dr = -2; dr <= 2; dr += 1) {
    for (let dc = -2; dc <= 2; dc += 1) {
      const dark = Math.max(Math.abs(dr), Math.abs(dc)) !== 1;
      setFunctionModule(modules, isFunction, size, centerRow + dr, centerCol + dc, dark);
    }
  }
}

function isFinderOverlap(row: number, col: number, size: number): boolean {
  const topLeft = row <= 8 && col <= 8;
  const topRight = row <= 8 && col >= size - 8;
  const bottomLeft = row >= size - 8 && col <= 8;
  return topLeft || topRight || bottomLeft;
}

function placeTimingAndAlignments(
  modules: Uint8Array,
  isFunction: Uint8Array,
  size: number,
  version: number,
): void {
  for (let i = 8; i < size - 8; i += 1) {
    const dark = i % 2 === 0;
    if (!isFunction[6 * size + i]) {
      setFunctionModule(modules, isFunction, size, 6, i, dark);
    }
    if (!isFunction[i * size + 6]) {
      setFunctionModule(modules, isFunction, size, i, 6, dark);
    }
  }

  const coords = getAlignmentPositions(version);
  for (const r of coords) {
    for (const c of coords) {
      if (!isFinderOverlap(r, c, size)) {
        placeAlignmentPattern(modules, isFunction, size, r, c);
      }
    }
  }
}

function reserveFormatAndVersion(
  modules: Uint8Array,
  isFunction: Uint8Array,
  size: number,
  version: number,
): void {
  for (let i = 0; i <= 8; i += 1) {
    if (i !== 6) {
      setFunctionModule(modules, isFunction, size, 8, i, false);
      setFunctionModule(modules, isFunction, size, i, 8, false);
    }
  }
  for (let i = 0; i < 8; i += 1) {
    setFunctionModule(modules, isFunction, size, 8, size - 1 - i, false);
    if (i < 7) {
      setFunctionModule(modules, isFunction, size, size - 1 - i, 8, false);
    }
  }
  setFunctionModule(modules, isFunction, size, 4 * version + 9, 8, true);

  if (version >= 7) {
    for (let a = 0; a < 6; a += 1) {
      for (let b = 0; b < 3; b += 1) {
        setFunctionModule(modules, isFunction, size, size - 11 + b, a, false);
        setFunctionModule(modules, isFunction, size, a, size - 11 + b, false);
      }
    }
  }
}

function computeBchRemainder(value: number, poly: number, polyDeg: number): number {
  let rem = value;
  const highBit = 1 << polyDeg;
  for (let shift = 17; shift >= polyDeg; shift -= 1) {
    if ((rem & (1 << shift)) !== 0) {
      rem ^= poly << (shift - polyDeg);
    }
  }
  return rem & (highBit - 1);
}

function writeFormatInfo(
  modules: Uint8Array,
  size: number,
  ecLevel: QrEcLevel,
  mask: number,
): void {
  const data = (EC_LEVEL_BITS[ecLevel] << 3) | mask;
  const rem = computeBchRemainder(data << 10, 0x537, 10);
  const bits = ((data << 10) | rem) ^ 0x5412;

  for (let i = 0; i <= 5; i += 1) {
    modules[8 * size + i] = (bits >>> (14 - i)) & 1;
  }
  modules[8 * size + 7] = (bits >>> 8) & 1;
  modules[8 * size + 8] = (bits >>> 7) & 1;
  modules[7 * size + 8] = (bits >>> 6) & 1;
  for (let i = 0; i <= 5; i += 1) {
    modules[(5 - i) * size + 8] = (bits >>> (5 - i)) & 1;
  }

  for (let i = 0; i < 7; i += 1) {
    modules[(size - 1 - i) * size + 8] = (bits >>> (14 - i)) & 1;
  }
  for (let i = 0; i < 8; i += 1) {
    modules[8 * size + (size - 8 + i)] = (bits >>> (7 - i)) & 1;
  }
}

function writeVersionInfo(modules: Uint8Array, size: number, version: number): void {
  if (version < 7) {
    return;
  }
  const rem = computeBchRemainder(version << 12, 0x1f25, 12);
  const bits = (version << 12) | rem;
  for (let i = 0; i < 18; i += 1) {
    const bit = (bits >>> i) & 1;
    const a = Math.floor(i / 3);
    const b = i % 3;
    modules[(size - 11 + b) * size + a] = bit;
    modules[a * size + (size - 11 + b)] = bit;
  }
}

function readCodewordBit(codewords: Uint8Array, bitIndex: number): number {
  const totalBits = codewords.length * 8;
  if (bitIndex >= totalBits) {
    return 0;
  }
  return (codewords[bitIndex >>> 3] >>> (7 - (bitIndex & 7))) & 1;
}

function placeColumnPair(
  modules: Uint8Array,
  isFunction: Uint8Array,
  size: number,
  colBase: number,
  goingUp: boolean,
  codewords: Uint8Array,
  startBitIndex: number,
): number {
  let bitIndex = startBitIndex;
  for (let step = 0; step < size; step += 1) {
    const row = goingUp ? size - 1 - step : step;
    for (let offset = 0; offset < 2; offset += 1) {
      const idx = row * size + (colBase - offset);
      if (!isFunction[idx]) {
        modules[idx] = readCodewordBit(codewords, bitIndex);
        bitIndex += 1;
      }
    }
  }
  return bitIndex;
}

function placeDataBits(
  modules: Uint8Array,
  isFunction: Uint8Array,
  size: number,
  codewords: Uint8Array,
): void {
  let bitIndex = 0;
  let goingUp = true;

  for (let right = size - 1; right >= 1; right -= 2) {
    const colBase = right === 6 ? 5 : right;
    bitIndex = placeColumnPair(modules, isFunction, size, colBase, goingUp, codewords, bitIndex);
    goingUp = !goingUp;
    if (right === 6) {
      right = 5;
    }
  }
}

function matchMask(mask: number, r: number, c: number): boolean {
  switch (mask) {
    case 0:
      return (r + c) % 2 === 0;
    case 1:
      return r % 2 === 0;
    case 2:
      return c % 3 === 0;
    case 3:
      return (r + c) % 3 === 0;
    case 4:
      return (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0;
    case 5:
      return ((r * c) % 2) + ((r * c) % 3) === 0;
    case 6:
      return (((r * c) % 2) + ((r * c) % 3)) % 2 === 0;
    default:
      return (((r + c) % 2) + ((r * c) % 3)) % 2 === 0;
  }
}

function applyMask(
  baseModules: Uint8Array,
  isFunction: Uint8Array,
  size: number,
  mask: number,
): Uint8Array {
  const result = new Uint8Array(baseModules);
  for (let r = 0; r < size; r += 1) {
    for (let c = 0; c < size; c += 1) {
      const idx = r * size + c;
      if (!isFunction[idx] && matchMask(mask, r, c)) {
        result[idx] ^= 1;
      }
    }
  }
  return result;
}

function penaltyLine(modules: Uint8Array, size: number, index: number, byRow: boolean): number {
  let score = 0;
  let prev = -1;
  let run = 0;
  let history = 0;
  for (let i = 0; i < size; i += 1) {
    const val = byRow ? modules[index * size + i] : modules[i * size + index];
    if (val === prev) {
      run += 1;
    } else {
      if (run >= 5) {
        score += 3 + (run - 5);
      }
      prev = val;
      run = 1;
    }
    history = ((history << 1) | val) & 0x7ff;
    if (i >= 10 && (history === 0b10111010000 || history === 0b00001011101)) {
      score += 40;
    }
  }
  if (run >= 5) {
    score += 3 + (run - 5);
  }
  return score;
}

function penaltyTwoByTwo(modules: Uint8Array, size: number): number {
  let score = 0;
  for (let r = 0; r < size - 1; r += 1) {
    for (let c = 0; c < size - 1; c += 1) {
      const val = modules[r * size + c];
      if (
        val === modules[r * size + c + 1] &&
        val === modules[(r + 1) * size + c] &&
        val === modules[(r + 1) * size + c + 1]
      ) {
        score += 3;
      }
    }
  }
  return score;
}

function penaltyBalance(modules: Uint8Array): number {
  let dark = 0;
  for (const bit of modules) {
    dark += bit;
  }
  const pct = (dark * 100) / modules.length;
  return Math.floor(Math.abs(pct - 50) / 5) * 10;
}

function computePenalty(modules: Uint8Array, size: number): number {
  let total = penaltyTwoByTwo(modules, size) + penaltyBalance(modules);
  for (let i = 0; i < size; i += 1) {
    total += penaltyLine(modules, size, i, true);
    total += penaltyLine(modules, size, i, false);
  }
  return total;
}

export function generateQrMatrix(text: string, ecLevel: QrEcLevel = 'M'): QrMatrix {
  if (!text) {
    throw new Error('No se puede generar un código QR para una cadena vacía.');
  }
  const bytes = new TextEncoder().encode(text);
  const table = getEcTable(ecLevel);
  const version = selectVersion(bytes.length, table);
  const size = version * 4 + 17;
  const spec = table[version];
  const gf = buildGaloisTables();

  const dataBytes = encodeByteData(bytes, version, spec);
  const codewords = interleaveCodewords(gf, dataBytes, spec);

  const baseModules = new Uint8Array(size * size);
  const isFunction = new Uint8Array(size * size);

  placeFinderPattern(baseModules, isFunction, size, 0, 0);
  placeFinderPattern(baseModules, isFunction, size, 0, size - 7);
  placeFinderPattern(baseModules, isFunction, size, size - 7, 0);
  placeTimingAndAlignments(baseModules, isFunction, size, version);
  reserveFormatAndVersion(baseModules, isFunction, size, version);
  writeVersionInfo(baseModules, size, version);
  placeDataBits(baseModules, isFunction, size, codewords);

  let bestMask = 0;
  let bestScore = Number.POSITIVE_INFINITY;
  let bestModules: Uint8Array = baseModules;

  for (let mask = 0; mask < 8; mask += 1) {
    const candidate = applyMask(baseModules, isFunction, size, mask);
    writeFormatInfo(candidate, size, ecLevel, mask);
    const score = computePenalty(candidate, size);
    if (score < bestScore) {
      bestScore = score;
      bestMask = mask;
      bestModules = candidate;
    }
  }

  return { version, size, modules: bestModules, ecLevel, mask: bestMask };
}

function normalizeQuietZone(quietZone?: number): number {
  if (quietZone === undefined || !Number.isFinite(quietZone)) {
    return 4;
  }
  return Math.max(0, Math.min(16, Math.floor(quietZone)));
}

function normalizePixelSize(pixelSize: number | undefined, defaultSize: number): number {
  if (typeof pixelSize === 'number' && Number.isFinite(pixelSize) && pixelSize > 0) {
    return Math.max(1, Math.floor(pixelSize));
  }
  return defaultSize;
}

export function qrMatrixToSvgPath(matrix: QrMatrix, quietZone = 4): string {
  const margin = normalizeQuietZone(quietZone);
  const { size, modules } = matrix;
  const segments: string[] = [];

  for (let r = 0; r < size; r += 1) {
    let c = 0;
    while (c < size) {
      if (!modules[r * size + c]) {
        c += 1;
        continue;
      }
      const start = c;
      while (c < size && modules[r * size + c]) {
        c += 1;
      }
      const width = c - start;
      segments.push(`M${start + margin} ${r + margin}h${width}v1h-${width}z`);
    }
  }
  return segments.join('');
}

export function buildQrSvgData(text: string, options: QrRenderOptions = {}): QrSvgData {
  const matrix = generateQrMatrix(text, options.ecLevel ?? 'M');
  const margin = normalizeQuietZone(options.quietZone);
  const totalSize = matrix.size + margin * 2;
  return {
    viewBox: `0 0 ${totalSize} ${totalSize}`,
    totalSize,
    pathData: qrMatrixToSvgPath(matrix, margin),
  };
}

export function renderQrSvgString(text: string, options: QrRenderOptions = {}): string {
  const svg = buildQrSvgData(text, options);
  const label = escapeHtml(options.ariaLabel ?? 'Código QR');
  const px = normalizePixelSize(options.pixelSize, 240);
  return [
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${svg.viewBox}" width="${px}" height="${px}" role="img" aria-label="${label}" shape-rendering="crispEdges">`,
    '<rect width="100%" height="100%" fill="#ffffff"/>',
    `<path d="${svg.pathData}" fill="#000000"/>`,
    '</svg>',
  ].join('');
}

export function renderQrToCanvas(
  canvas: HTMLCanvasElement,
  text: string,
  options: QrRenderOptions = {},
): QrMatrix {
  const matrix = generateQrMatrix(text, options.ecLevel ?? 'M');
  const margin = normalizeQuietZone(options.quietZone);
  const scale = normalizePixelSize(options.pixelSize, 4);
  const totalModules = matrix.size + margin * 2;
  const pixelDim = totalModules * scale;

  canvas.width = pixelDim;
  canvas.height = pixelDim;

  const ctx = canvas.getContext('2d');
  if (!ctx) {
    return matrix;
  }

  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, pixelDim, pixelDim);
  ctx.fillStyle = '#000000';

  for (let r = 0; r < matrix.size; r += 1) {
    for (let c = 0; c < matrix.size; c += 1) {
      if (matrix.modules[r * matrix.size + c]) {
        ctx.fillRect((c + margin) * scale, (r + margin) * scale, scale, scale);
      }
    }
  }
  return matrix;
}
