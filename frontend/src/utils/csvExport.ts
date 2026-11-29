// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

export interface CsvPreviewData {
  headers: string[];
  rows: string[][];
  totalDataRows: number;
  delimiter: ',' | ';';
}

export interface TempCredentialRow {
  identificador: string;
  estado: string;
  password_temporal_generada: string | null;
}

const CSV_FORMULA_PREFIXES = ['=', '+', '-', '@', '\t', '\r'];

export function escapeCsvCell(raw: string): string {
  const cleaned = String(raw ?? '')
    .replaceAll('\r', ' ')
    .replaceAll('\n', ' ');
  const neutralized = CSV_FORMULA_PREFIXES.some((prefix) => cleaned.startsWith(prefix))
    ? `'${cleaned}`
    : cleaned;
  if (neutralized.includes(',') || neutralized.includes('"') || neutralized.includes(';')) {
    return `"${neutralized.replaceAll('"', '""')}"`;
  }
  return neutralized;
}

function splitCsvLine(line: string, delimiter: ',' | ';'): string[] {
  const cells: string[] = [];
  let current = '';
  let inQuotes = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        current += '"';
        i += 1;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === delimiter && !inQuotes) {
      cells.push(current.trim());
      current = '';
    } else {
      current += ch;
    }
  }
  cells.push(current.trim());
  return cells;
}

export function parseCsvPreview(rawText: string, maxRows = 5): CsvPreviewData {
  const withoutBom = rawText.replace(/^\uFEFF/, '');
  const lines = withoutBom.split(/\r?\n/).filter((line) => line.trim().length > 0);
  if (lines.length === 0) {
    return { headers: [], rows: [], totalDataRows: 0, delimiter: ',' };
  }
  const headerLine = lines[0];
  const semiCount = (headerLine.match(/;/g) ?? []).length;
  const commaCount = (headerLine.match(/,/g) ?? []).length;
  const delimiter: ',' | ';' = semiCount > commaCount ? ';' : ',';
  const headers = splitCsvLine(headerLine, delimiter);
  const dataLines = lines.slice(1);
  const rows = dataLines
    .slice(0, Math.max(1, maxRows))
    .map((line) => splitCsvLine(line, delimiter));
  return {
    headers,
    rows,
    totalDataRows: dataLines.length,
    delimiter,
  };
}

export function buildTemporaryCredentialsCsv(results: TempCredentialRow[]): string {
  const header = 'identificador,password_temporal';
  const bodyLines = results
    .filter((row) => row.estado === 'CREADO' && Boolean(row.password_temporal_generada))
    .map(
      (row) =>
        `${escapeCsvCell(row.identificador)},${escapeCsvCell(row.password_temporal_generada ?? '')}`,
    );
  return `${[header, ...bodyLines].join('\n')}\n`;
}

export function triggerCsvDownload(filename: string, content: string): void {
  const blob = new Blob([content], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.rel = 'noopener';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
