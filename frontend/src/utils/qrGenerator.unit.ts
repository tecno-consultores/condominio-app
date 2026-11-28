/* SPDX-License-Identifier: MIT */
/* Copyright (C) 2026 Condominio App Contributors */

import { describe, expect, it, vi } from 'vitest';
import {
  buildQrSvgData,
  generateQrMatrix,
  qrMatrixToSvgPath,
  renderQrSvgString,
  renderQrToCanvas,
  type QrEcLevel,
  type QrMatrix,
} from './qrGenerator';

interface ExpectedEcSpec {
  ec: number;
  g1b: number;
  g1d: number;
  g2b: number;
  g2d: number;
}

function parseExpectedSpecs(raw: string): ExpectedEcSpec[] {
  return raw.split(';').map((s) => {
    const [ec, g1b, g1d, g2b, g2d] = s.split(',').map(Number);
    return { ec, g1b, g1d, g2b, g2d };
  });
}

const EXPECTED_EC_SPECS: Record<QrEcLevel, ExpectedEcSpec[]> = {
  L: parseExpectedSpecs(
    '0,0,0,0,0;7,1,19,0,0;10,1,34,0,0;15,1,55,0,0;20,1,80,0,0;26,1,108,0,0;18,2,68,0,0;20,2,78,0,0;24,2,97,0,0;30,2,116,0,0;18,2,68,2,69;20,4,81,0,0;24,2,92,2,93;26,4,107,0,0;30,3,115,1,116;22,5,87,1,88;24,5,98,1,99',
  ),
  M: parseExpectedSpecs(
    '0,0,0,0,0;10,1,16,0,0;16,1,28,0,0;26,1,44,0,0;18,2,32,0,0;24,2,43,0,0;16,4,27,0,0;18,4,31,0,0;22,2,38,2,39;22,3,36,2,37;26,4,43,1,44;30,1,50,4,51;22,6,36,2,37;22,8,37,1,38;24,4,40,5,41;24,5,41,5,42;28,7,45,3,46',
  ),
  Q: parseExpectedSpecs(
    '0,0,0,0,0;13,1,13,0,0;22,1,22,0,0;18,2,17,0,0;26,2,24,0,0;18,2,15,2,16;24,4,19,0,0;18,2,14,4,15;22,4,18,2,19;20,4,16,4,17;24,6,19,2,20;28,4,22,4,23;26,4,20,6,21;24,8,20,4,21;20,11,16,5,17;30,5,24,7,25;24,15,19,2,20',
  ),
  H: parseExpectedSpecs(
    '0,0,0,0,0;17,1,9,0,0;28,1,16,0,0;22,2,13,0,0;16,4,9,0,0;22,2,11,2,12;28,4,15,0,0;26,4,13,1,14;26,4,14,2,15;24,4,12,4,13;28,6,15,2,16;24,3,12,8,13;28,7,14,4,15;22,12,11,4,12;24,11,12,5,13;24,11,12,7,13;30,3,15,13,16',
  ),
};

const TEST_GF_EXP = new Uint8Array(512);
const TEST_GF_LOG = new Uint8Array(256);
(() => {
  let v = 1;
  for (let i = 0; i < 255; i += 1) {
    TEST_GF_EXP[i] = v;
    TEST_GF_LOG[v] = i;
    v = (v << 1) ^ (v & 0x80 ? 0x11d : 0);
  }
  for (let i = 255; i < 512; i += 1) {
    TEST_GF_EXP[i] = TEST_GF_EXP[i - 255];
  }
})();

function testGfMul(a: number, b: number): number {
  return a === 0 || b === 0 ? 0 : TEST_GF_EXP[TEST_GF_LOG[a] + TEST_GF_LOG[b]];
}

function hasZeroRsSyndrome(block: Uint8Array, ecCount: number): boolean {
  for (let rootExp = 0; rootExp < ecCount; rootExp += 1) {
    const root = TEST_GF_EXP[rootExp];
    let acc = 0;
    for (const byte of block) {
      acc = testGfMul(acc, root) ^ byte;
    }
    if (acc !== 0) {
      return false;
    }
  }
  return true;
}

function expectedAlignCoords(version: number): number[] {
  if (version < 2) {
    return [];
  }
  const count = Math.floor(version / 7) + 2;
  const last = version * 4 + 10;
  let step = Math.ceil((last - 6) / (count - 1));
  if (step % 2 !== 0) {
    step += 1;
  }
  const coords = [6];
  for (let i = count - 2; i >= 0; i -= 1) {
    coords.push(last - i * step);
  }
  return coords;
}

function isFinderZone(r: number, c: number, size: number): boolean {
  return (r <= 8 && c <= 8) || (r <= 8 && c >= size - 8) || (r >= size - 8 && c <= 8);
}

function maskBit(mask: number, r: number, c: number): boolean {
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

function markAlignmentSquare(fn: Uint8Array, size: number, ar: number, ac: number): void {
  for (let dr = -2; dr <= 2; dr += 1) {
    for (let dc = -2; dc <= 2; dc += 1) {
      fn[(ar + dr) * size + (ac + dc)] = 1;
    }
  }
}

function markVersionInMap(fn: Uint8Array, version: number, size: number): void {
  if (version < 7) {
    return;
  }
  for (let i = 0; i < 18; i += 1) {
    const a = Math.floor(i / 3);
    const b = i % 3;
    fn[(size - 11 + b) * size + a] = 1;
    fn[a * size + (size - 11 + b)] = 1;
  }
}

function buildTestFunctionMap(version: number, size: number): Uint8Array {
  const fn = new Uint8Array(size * size);
  for (let r = 0; r < size; r += 1) {
    for (let c = 0; c < size; c += 1) {
      if (isFinderZone(r, c, size) || r === 6 || c === 6) {
        fn[r * size + c] = 1;
      }
    }
  }
  const coords = expectedAlignCoords(version);
  for (const ar of coords) {
    for (const ac of coords) {
      if (!isFinderZone(ar, ac, size)) {
        markAlignmentSquare(fn, size, ar, ac);
      }
    }
  }
  markVersionInMap(fn, version, size);
  return fn;
}

function readColumnPairBits(
  matrix: QrMatrix,
  fn: Uint8Array,
  colBase: number,
  up: boolean,
  bits: number[],
): void {
  const { size, modules, mask } = matrix;
  for (let step = 0; step < size; step += 1) {
    const r = up ? size - 1 - step : step;
    for (let off = 0; off < 2; off += 1) {
      const c = colBase - off;
      const idx = r * size + c;
      if (!fn[idx]) {
        bits.push(modules[idx] ^ (maskBit(mask, r, c) ? 1 : 0));
      }
    }
  }
}

function extractRawCodewords(matrix: QrMatrix, totalCodewords: number): Uint8Array {
  const fn = buildTestFunctionMap(matrix.version, matrix.size);
  const bits: number[] = [];
  let up = true;
  for (let right = matrix.size - 1; right >= 1; right -= 2) {
    const colBase = right === 6 ? 5 : right;
    readColumnPairBits(matrix, fn, colBase, up, bits);
    up = !up;
    if (right === 6) {
      right = 5;
    }
  }
  expect(bits.length).toBeGreaterThanOrEqual(totalCodewords * 8);
  const out = new Uint8Array(totalCodewords);
  for (let i = 0; i < totalCodewords; i += 1) {
    let val = 0;
    for (let b = 0; b < 8; b += 1) {
      val = (val << 1) | bits[i * 8 + b];
    }
    out[i] = val;
  }
  return out;
}

function deinterleaveAndCheckRs(codewords: Uint8Array, spec: ExpectedEcSpec): Uint8Array {
  const blockLens: number[] = [
    ...Array<number>(spec.g1b).fill(spec.g1d),
    ...Array<number>(spec.g2b).fill(spec.g2d),
  ];
  const dataBlocks = blockLens.map((len) => new Uint8Array(len));
  const ecBlocks = blockLens.map(() => new Uint8Array(spec.ec));
  let idx = 0;
  const maxD = Math.max(spec.g1d, spec.g2d);
  for (let col = 0; col < maxD; col += 1) {
    for (let b = 0; b < blockLens.length; b += 1) {
      if (col < blockLens[b]) {
        dataBlocks[b][col] = codewords[idx];
        idx += 1;
      }
    }
  }
  for (let col = 0; col < spec.ec; col += 1) {
    for (let b = 0; b < blockLens.length; b += 1) {
      ecBlocks[b][col] = codewords[idx];
      idx += 1;
    }
  }
  expect(idx).toBe(codewords.length);

  for (let b = 0; b < blockLens.length; b += 1) {
    const full = new Uint8Array(blockLens[b] + spec.ec);
    full.set(dataBlocks[b], 0);
    full.set(ecBlocks[b], blockLens[b]);
    expect(hasZeroRsSyndrome(full, spec.ec)).toBe(true);
  }

  const totalData = spec.g1b * spec.g1d + spec.g2b * spec.g2d;
  const dataStream = new Uint8Array(totalData);
  let offset = 0;
  for (const db of dataBlocks) {
    dataStream.set(db, offset);
    offset += db.length;
  }
  return dataStream;
}

function decodeAndVerifyPayload(matrix: QrMatrix, expectedText: string): void {
  const spec = EXPECTED_EC_SPECS[matrix.ecLevel][matrix.version];
  const totalData = spec.g1b * spec.g1d + spec.g2b * spec.g2d;
  const totalCodewords = totalData + (spec.g1b + spec.g2b) * spec.ec;
  const codewords = extractRawCodewords(matrix, totalCodewords);
  const stream = deinterleaveAndCheckRs(codewords, spec);

  const bits: number[] = [];
  for (const byte of stream) {
    for (let i = 7; i >= 0; i -= 1) {
      bits.push((byte >>> i) & 1);
    }
  }
  const readBits = (pos: number, len: number): number => {
    let val = 0;
    for (let i = 0; i < len; i += 1) {
      val = (val << 1) | bits[pos + i];
    }
    return val;
  };
  expect(readBits(0, 4)).toBe(0b0100);
  const countBits = matrix.version <= 9 ? 8 : 16;
  const byteLen = readBits(4, countBits);
  let cursor = 4 + countBits;
  const decodedBytes = new Uint8Array(byteLen);
  for (let i = 0; i < byteLen; i += 1) {
    decodedBytes[i] = readBits(cursor, 8);
    cursor += 8;
  }
  expect(new TextDecoder().decode(decodedBytes)).toBe(expectedText);

  const termBits = Math.min(4, bits.length - cursor);
  expect(readBits(cursor, termBits)).toBe(0);
  cursor += termBits;
  const padStartByte = Math.ceil(cursor / 8);
  for (let i = padStartByte, p = 0; i < stream.length; i += 1, p += 1) {
    expect(stream[i]).toBe(p % 2 === 0 ? 0xec : 0x11);
  }
}

function readFormatBitsPrimary(matrix: QrMatrix): number {
  const { size, modules } = matrix;
  const coords: Array<[number, number]> = [
    [8, 0],
    [8, 1],
    [8, 2],
    [8, 3],
    [8, 4],
    [8, 5],
    [8, 7],
    [8, 8],
    [7, 8],
    [5, 8],
    [4, 8],
    [3, 8],
    [2, 8],
    [1, 8],
    [0, 8],
  ];
  let raw = 0;
  for (const [r, c] of coords) {
    raw = (raw << 1) | modules[r * size + c];
  }
  return raw;
}

function readFormatBitsSecondary(matrix: QrMatrix): number {
  const { size, modules } = matrix;
  let raw = 0;
  for (let i = 0; i < 7; i += 1) {
    raw = (raw << 1) | modules[(size - 1 - i) * size + 8];
  }
  for (let i = 0; i < 8; i += 1) {
    raw = (raw << 1) | modules[8 * size + (size - 8 + i)];
  }
  return raw;
}

function readVersionBits(matrix: QrMatrix, topRight: boolean): number {
  const { size, modules } = matrix;
  let bits = 0;
  for (let i = 0; i < 18; i += 1) {
    const a = Math.floor(i / 3);
    const b = i % 3;
    const bit = topRight
      ? modules[a * size + (size - 11 + b)]
      : modules[(size - 11 + b) * size + a];
    bits |= bit << i;
  }
  return bits;
}

function bchDivisible(value: number, poly: number, polyDeg: number): boolean {
  let rem = value;
  for (let shift = 17; shift >= polyDeg; shift -= 1) {
    if ((rem & (1 << shift)) !== 0) {
      rem ^= poly << (shift - polyDeg);
    }
  }
  return (rem & ((1 << polyDeg) - 1)) === 0;
}

function assertSingleFinder(modules: Uint8Array, size: number, tr: number, lc: number): void {
  for (let dr = 0; dr < 7; dr += 1) {
    for (let dc = 0; dc < 7; dc += 1) {
      const outer = dr === 0 || dr === 6 || dc === 0 || dc === 6;
      const inner = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
      expect(modules[(tr + dr) * size + (lc + dc)]).toBe(outer || inner ? 1 : 0);
    }
  }
}

function assertFinderAndTiming(matrix: QrMatrix): void {
  const { size, version, modules } = matrix;
  expect(modules[(4 * version + 9) * size + 8]).toBe(1);
  assertSingleFinder(modules, size, 0, 0);
  assertSingleFinder(modules, size, 0, size - 7);
  assertSingleFinder(modules, size, size - 7, 0);
  for (let i = 0; i < 8; i += 1) {
    expect(modules[7 * size + i]).toBe(0);
    expect(modules[i * size + 7]).toBe(0);
    expect(modules[7 * size + (size - 8 + i)]).toBe(0);
    expect(modules[i * size + (size - 8)]).toBe(0);
    expect(modules[(size - 8) * size + i]).toBe(0);
    expect(modules[(size - 8 + i) * size + 7]).toBe(0);
  }
  for (let i = 8; i < size - 8; i += 1) {
    const expected = i % 2 === 0 ? 1 : 0;
    expect(modules[6 * size + i]).toBe(expected);
    expect(modules[i * size + 6]).toBe(expected);
  }
}

function assertAlignmentSquare(modules: Uint8Array, size: number, ar: number, ac: number): void {
  for (let dr = -2; dr <= 2; dr += 1) {
    for (let dc = -2; dc <= 2; dc += 1) {
      const expected = Math.max(Math.abs(dr), Math.abs(dc)) !== 1 ? 1 : 0;
      expect(modules[(ar + dr) * size + (ac + dc)]).toBe(expected);
    }
  }
}

function assertAlignmentsAndMetadata(matrix: QrMatrix): void {
  const { size, version, modules, ecLevel, mask } = matrix;
  for (const ar of expectedAlignCoords(version)) {
    for (const ac of expectedAlignCoords(version)) {
      if (!isFinderZone(ar, ac, size)) {
        assertAlignmentSquare(modules, size, ar, ac);
      }
    }
  }
  const ecMap: Record<QrEcLevel, number> = { L: 1, M: 0, Q: 3, H: 2 };
  const f1 = readFormatBitsPrimary(matrix);
  const f2 = readFormatBitsSecondary(matrix);
  expect(f1).toBe(f2);
  const unmasked = f1 ^ 0x5412;
  expect(bchDivisible(unmasked, 0x537, 10)).toBe(true);
  expect(unmasked >>> 13).toBe(ecMap[ecLevel]);
  expect((unmasked >>> 10) & 7).toBe(mask);

  if (version >= 7) {
    const vBl = readVersionBits(matrix, false);
    const vTr = readVersionBits(matrix, true);
    expect(vBl).toBe(vTr);
    expect(vBl >>> 12).toBe(version);
    expect(bchDivisible(vBl, 0x1f25, 12)).toBe(true);
  }
}

function assertStructuralInvariants(matrix: QrMatrix): void {
  expect(matrix.size).toBe(matrix.version * 4 + 17);
  expect(matrix.modules.length).toBe(matrix.size * matrix.size);
  assertFinderAndTiming(matrix);
  assertAlignmentsAndMetadata(matrix);
}

function independentLinePenalty(
  modules: Uint8Array,
  size: number,
  idx: number,
  row: boolean,
): number {
  let score = 0;
  let prev = -1;
  let run = 0;
  let hist = 0;
  for (let i = 0; i < size; i += 1) {
    const bit = row ? modules[idx * size + i] : modules[i * size + idx];
    if (bit === prev) {
      run += 1;
    } else {
      if (run >= 5) score += 3 + (run - 5);
      prev = bit;
      run = 1;
    }
    hist = ((hist << 1) | bit) & 0x7ff;
    if (i >= 10 && (hist === 0b10111010000 || hist === 0b00001011101)) {
      score += 40;
    }
  }
  if (run >= 5) score += 3 + (run - 5);
  return score;
}

function independentPenalty(modules: Uint8Array, size: number): number {
  let total = 0;
  let dark = 0;
  for (let r = 0; r < size; r += 1) {
    total += independentLinePenalty(modules, size, r, true);
    total += independentLinePenalty(modules, size, r, false);
    for (let c = 0; c < size; c += 1) {
      const val = modules[r * size + c];
      dark += val;
      if (
        r < size - 1 &&
        c < size - 1 &&
        val === modules[r * size + c + 1] &&
        val === modules[(r + 1) * size + c] &&
        val === modules[(r + 1) * size + c + 1]
      ) {
        total += 3;
      }
    }
  }
  const pct = (dark * 100) / modules.length;
  return total + Math.floor(Math.abs(pct - 50) / 5) * 10;
}

function writeFormatToGrid(grid: Uint8Array, size: number, ecLevel: QrEcLevel, mask: number): void {
  const ecBits: Record<QrEcLevel, number> = { L: 1, M: 0, Q: 3, H: 2 };
  const data = (ecBits[ecLevel] << 3) | mask;
  let rem = data << 10;
  for (let shift = 14; shift >= 10; shift -= 1) {
    if ((rem & (1 << shift)) !== 0) rem ^= 0x537 << (shift - 10);
  }
  const bits = ((data << 10) | (rem & 0x3ff)) ^ 0x5412;
  const pCoords: Array<[number, number]> = [
    [8, 0],
    [8, 1],
    [8, 2],
    [8, 3],
    [8, 4],
    [8, 5],
    [8, 7],
    [8, 8],
    [7, 8],
    [5, 8],
    [4, 8],
    [3, 8],
    [2, 8],
    [1, 8],
    [0, 8],
  ];
  pCoords.forEach(([r, c], i) => {
    grid[r * size + c] = (bits >>> (14 - i)) & 1;
  });
  for (let i = 0; i < 7; i += 1) grid[(size - 1 - i) * size + 8] = (bits >>> (14 - i)) & 1;
  for (let i = 0; i < 8; i += 1) grid[8 * size + (size - 8 + i)] = (bits >>> (7 - i)) & 1;
}

function toggleMaskInGrid(grid: Uint8Array, fn: Uint8Array, size: number, mask: number): void {
  for (let r = 0; r < size; r += 1) {
    for (let c = 0; c < size; c += 1) {
      const idx = r * size + c;
      if (!fn[idx] && maskBit(mask, r, c)) {
        grid[idx] ^= 1;
      }
    }
  }
}

function assertOptimalMaskSelected(matrix: QrMatrix): void {
  const fn = buildTestFunctionMap(matrix.version, matrix.size);
  const base = new Uint8Array(matrix.modules);
  toggleMaskInGrid(base, fn, matrix.size, matrix.mask);
  const chosenPenalty = independentPenalty(matrix.modules, matrix.size);
  for (let m = 0; m < 8; m += 1) {
    const candidate = new Uint8Array(base);
    toggleMaskInGrid(candidate, fn, matrix.size, m);
    writeFormatToGrid(candidate, matrix.size, matrix.ecLevel, m);
    expect(chosenPenalty).toBeLessThanOrEqual(independentPenalty(candidate, matrix.size));
  }
}

describe('qrGenerator.ts — QR Code Model 2 (Byte Mode, v1–v16)', () => {
  it('rechaza cadenas vacías y contenidos que exceden la capacidad máxima', () => {
    expect(() => generateQrMatrix('')).toThrow('cadena vacía');
    expect(() => generateQrMatrix('X'.repeat(587), 'L')).toThrow('versión 16');
    expect(() => generateQrMatrix('X'.repeat(451), 'M')).toThrow('versión 16');
    expect(() => generateQrMatrix('X'.repeat(323), 'Q')).toThrow('versión 16');
    expect(() => generateQrMatrix('X'.repeat(251), 'H')).toThrow('versión 16');
  });

  it('codifica, decodifica y valida RS/máscara en tokens cortos v1–v4', () => {
    const cases: Array<{ text: string; ec: QrEcLevel; minV: number; maxV: number }> = [
      { text: 'A', ec: 'M', minV: 1, maxV: 1 },
      { text: 'qr-seed-token-0001.hmac_valid_sig', ec: 'M', minV: 2, maxV: 4 },
      { text: 'Condominio Residencial Peña — Apto 10-Á', ec: 'Q', minV: 2, maxV: 5 },
      { text: '\u0000\u0000\u0000\u0000\u0000\u0000\u0000\u0000', ec: 'L', minV: 1, maxV: 1 },
      { text: '\u00ff'.repeat(14), ec: 'M', minV: 2, maxV: 3 },
      { text: 'UUUUUUUUUUUUUU', ec: 'M', minV: 1, maxV: 1 },
    ];
    for (const item of cases) {
      const qr = generateQrMatrix(item.text, item.ec);
      expect(qr.version).toBeGreaterThanOrEqual(item.minV);
      expect(qr.version).toBeLessThanOrEqual(item.maxV);
      assertStructuralInvariants(qr);
      decodeAndVerifyPayload(qr, item.text);
      assertOptimalMaskSelected(qr);
    }

    const deterministic = generateQrMatrix('A', 'M');
    expect(deterministic.modules).toEqual(generateQrMatrix('A', 'M').modules);
    expect(deterministic.modules).not.toEqual(generateQrMatrix('B', 'M').modules);
    expect(generateQrMatrix('A').ecLevel).toBe('M');
  });

  it('codifica y decodifica tokens reales de pases QR (~167B) y solvencias (~195B) v7–v11', () => {
    const cases: Array<{ text: string; ec: QrEcLevel; minV: number; maxV: number }> = [
      { text: `${'a'.repeat(102)}.${'f'.repeat(64)}`, ec: 'M', minV: 8, maxV: 10 },
      { text: `${'b'.repeat(130)}.${'c'.repeat(64)}`, ec: 'M', minV: 9, maxV: 11 },
    ];
    for (const item of cases) {
      const qr = generateQrMatrix(item.text, item.ec);
      expect(qr.version).toBeGreaterThanOrEqual(item.minV);
      expect(qr.version).toBeLessThanOrEqual(item.maxV);
      assertStructuralInvariants(qr);
      decodeAndVerifyPayload(qr, item.text);
    }
  });

  it.each<[number, QrEcLevel]>([
    [1, 'L'],
    [1, 'H'],
    [2, 'M'],
    [5, 'Q'],
    [7, 'M'],
    [9, 'M'],
    [10, 'M'],
    [14, 'H'],
    [16, 'L'],
  ])(
    'verifica capacidad exacta, decodificación, alineamiento y RS en v%i (%s)',
    (versionTarget, ecLevel) => {
      const spec = EXPECTED_EC_SPECS[ecLevel][versionTarget];
      const totalData = spec.g1b * spec.g1d + spec.g2b * spec.g2d;
      const headerBytes = versionTarget <= 9 ? 2 : 3;
      const maxPayloadBytes = totalData - headerBytes;

      const maxPayload = `${ecLevel}${versionTarget}`.padEnd(maxPayloadBytes, '0123456789ABCDEF');
      const exactMax = maxPayload.slice(0, maxPayloadBytes);
      const qrMax = generateQrMatrix(exactMax, ecLevel);
      expect(qrMax.version).toBe(versionTarget);
      assertStructuralInvariants(qrMax);
      decodeAndVerifyPayload(qrMax, exactMax);

      if (versionTarget === 9) {
        expect(generateQrMatrix('Z'.repeat(maxPayloadBytes + 1), ecLevel).version).toBe(10);
      } else if (versionTarget < 16) {
        expect(generateQrMatrix('Z'.repeat(maxPayloadBytes + 1), ecLevel).version).toBe(
          versionTarget + 1,
        );
      } else {
        expect(() => generateQrMatrix('Z'.repeat(maxPayloadBytes + 1), ecLevel)).toThrow(
          'versión 16',
        );
      }
    },
    10000,
  );

  it('genera SVG exacto módulo por módulo, soporta quietZone/pixelSize y Canvas 2D', () => {
    const text = 'qr-seed-token-0001.hmac_valid_sig';
    const matrix = generateQrMatrix(text, 'M');
    const pathDefault = qrMatrixToSvgPath(matrix);
    const svgData = buildQrSvgData(text, { ecLevel: 'M', quietZone: 2 });
    expect(svgData.totalSize).toBe(matrix.size + 4);
    expect(svgData.viewBox).toBe(`0 0 ${svgData.totalSize} ${svgData.totalSize}`);

    // Reconstruir módulos desde los comandos SVG M{x} {y}h{w}v1h-{w}z
    const reconstructed = new Uint8Array(matrix.size * matrix.size);
    const cmdRe = /M(\d+) (\d+)h(\d+)v1h-(\d+)z/g;
    let match: RegExpExecArray | null = cmdRe.exec(pathDefault);
    while (match) {
      const x = Number(match[1]) - 4;
      const y = Number(match[2]) - 4;
      const w = Number(match[3]);
      expect(Number(match[4])).toBe(w);
      for (let c = x; c < x + w; c += 1) {
        reconstructed[y * matrix.size + c] = 1;
      }
      match = cmdRe.exec(pathDefault);
    }
    expect(reconstructed).toEqual(matrix.modules);

    expect(buildQrSvgData('abc', { quietZone: Number.NaN }).totalSize).toBe(21 + 8);
    expect(buildQrSvgData('abc', { quietZone: -4 }).totalSize).toBe(21);
    expect(buildQrSvgData('abc', { quietZone: 99 }).totalSize).toBe(21 + 32);

    const svgHtml = renderQrSvgString('token-123', {
      pixelSize: 180.9,
      ariaLabel: 'QR <script>"alert"</script>',
    });
    expect(svgHtml).toContain('width="180" height="180"');
    expect(svgHtml).toContain('aria-label="QR &lt;script&gt;&quot;alert&quot;&lt;/script&gt;"');
    expect(svgHtml).toContain('<rect width="100%" height="100%" fill="#ffffff"/>');
    expect(svgHtml).toContain('fill="#000000"/>');
    expect(svgHtml).toMatch(/^<svg[^>]*><rect[^>]*\/><path[^>]*\/><\/svg>$/);
    expect(svgHtml).not.toContain('<script>');

    const svgDefault = renderQrSvgString('token-123', { pixelSize: 0 });
    expect(svgDefault).toContain('width="240" height="240"');
    expect(svgDefault).toContain('aria-label="Código QR"');

    const rects: Array<{ style: string; args: number[] }> = [];
    const mockCtx = {
      fillStyle: '',
      fillRect: vi.fn((x: number, y: number, w: number, h: number) => {
        rects.push({ style: String(mockCtx.fillStyle), args: [x, y, w, h] });
      }),
    } as unknown as CanvasRenderingContext2D;
    const canvasWithCtx = {
      width: 0,
      height: 0,
      getContext: vi.fn().mockReturnValue(mockCtx),
    } as unknown as HTMLCanvasElement;

    const drawn = renderQrToCanvas(canvasWithCtx, 'token-canvas', { pixelSize: 5, quietZone: 1 });
    expect(canvasWithCtx.width).toBe((drawn.size + 2) * 5);
    expect(canvasWithCtx.height).toBe((drawn.size + 2) * 5);
    const darkCount = drawn.modules.reduce((acc, b) => acc + b, 0);
    expect(rects[0]).toEqual({
      style: '#ffffff',
      args: [0, 0, canvasWithCtx.width, canvasWithCtx.height],
    });
    expect(rects[1]).toEqual({ style: '#000000', args: [5, 5, 5, 5] });
    expect(rects.length).toBe(1 + darkCount);

    const canvasNoCtx = {
      width: 0,
      height: 0,
      getContext: vi.fn().mockReturnValue(null),
    } as unknown as HTMLCanvasElement;
    const fallback = renderQrToCanvas(canvasNoCtx, 'token-no-ctx', { pixelSize: -2 });
    expect(canvasNoCtx.width).toBe((fallback.size + 8) * 4);

    // Sanitización de pixelSize fraccionario (< 1) y no finito (Infinity / NaN)
    expect(renderQrSvgString('token-123', { pixelSize: 0.5 })).toContain('width="1" height="1"');
    expect(renderQrSvgString('token-123', { pixelSize: 1 })).toContain('width="1" height="1"');
    expect(renderQrSvgString('token-123', { pixelSize: Number.POSITIVE_INFINITY })).toContain(
      'width="240" height="240"',
    );
    expect(renderQrSvgString('token-123', { pixelSize: Number.NaN })).toContain(
      'width="240" height="240"',
    );

    const subOneCanvas = renderQrToCanvas(canvasWithCtx, 'token-canvas', {
      pixelSize: 0.5,
      quietZone: 1,
    });
    expect(canvasWithCtx.width).toBe(subOneCanvas.size + 2);
    expect(canvasWithCtx.height).toBe(subOneCanvas.size + 2);

    const infCanvas = renderQrToCanvas(canvasNoCtx, 'token-inf', {
      pixelSize: Number.POSITIVE_INFINITY,
    });
    expect(canvasNoCtx.width).toBe((infCanvas.size + 8) * 4);

    const nanCanvas = renderQrToCanvas(canvasNoCtx, 'token-nan', { pixelSize: Number.NaN });
    expect(canvasNoCtx.width).toBe((nanCanvas.size + 8) * 4);
  });
});
