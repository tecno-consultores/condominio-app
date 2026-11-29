// SPDX-License-Identifier: MIT
// Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

import { describe, expect, it, vi } from 'vitest';
import {
  buildTemporaryCredentialsCsv,
  escapeCsvCell,
  parseCsvPreview,
  triggerCsvDownload,
} from './csvExport';

describe('csvExport.ts (Anti-CSV-Injection, Preview UTF-8/BOM y Descarga Única)', () => {
  it('neutraliza prefijos de fórmula y escapa comas/comillas según RFC 4180', () => {
    expect(escapeCsvCell('=SUM(A1:A2)')).toBe("'=SUM(A1:A2)");
    expect(escapeCsvCell('+584141234567')).toBe("'+584141234567");
    expect(escapeCsvCell('-10')).toBe("'-10");
    expect(escapeCsvCell('@cmd')).toBe("'@cmd");
    expect(escapeCsvCell('Ana, "Propietaria"')).toBe('"Ana, ""Propietaria"""');
    expect(escapeCsvCell('Solo;PuntoYComa')).toBe('"Solo;PuntoYComa"');
    expect(escapeCsvCell('Solo"Comilla')).toBe('"Solo""Comilla"');
    expect(escapeCsvCell('Texto\ncon\rretorno')).toBe('Texto con retorno');
    expect(escapeCsvCell('Torre Norte')).toBe('Torre Norte');
    expect(escapeCsvCell(null as unknown as string)).toBe('');
    expect(escapeCsvCell('\ttab')).toBe("'\ttab");
  });

  it('previsualiza CSV con BOM, punto y coma, comillas escapadas y vacío', () => {
    expect(parseCsvPreview('   \n  ')).toEqual({
      headers: [],
      rows: [],
      totalDataRows: 0,
      delimiter: ',',
    });

    const csv =
      '\uFEFF nombre ; correo ; rol \n "Ana; ""A""" ; ana@t.com ; PROPIETARIO \nLuis;luis@t.com;CONSERJE\n';
    const preview = parseCsvPreview(csv, 1);
    expect(preview.delimiter).toBe(';');
    expect(preview.headers).toEqual(['nombre', 'correo', 'rol']);
    expect(preview.totalDataRows).toBe(2);
    expect(preview.rows).toEqual([['Ana; "A"', 'ana@t.com', 'PROPIETARIO']]);

    const commaPreview = parseCsvPreview('a,b\n 1 , 2 \n3,4\n', 5);
    expect(commaPreview.delimiter).toBe(',');
    expect(commaPreview.rows).toEqual([
      ['1', '2'],
      ['3', '4'],
    ]);

    const tiePreview = parseCsvPreview('a,b;c\n1,2\n', 5);
    expect(tiePreview.delimiter).toBe(',');
  });

  it('genera CSV de credenciales temporales solo para filas CREADO y dispara descarga Blob', () => {
    const content = buildTemporaryCredentialsCsv([
      {
        identificador: '=ana@test.com',
        estado: 'CREADO',
        password_temporal_generada: 'ClaveTemp123!',
      },
      {
        identificador: 'sinpass@test.com',
        estado: 'CREADO',
        password_temporal_generada: null,
      },
      { identificador: 'err@test.com', estado: 'ERROR', password_temporal_generada: 'Ignored123!' },
    ]);
    expect(content).toBe("identificador,password_temporal\n'=ana@test.com,ClaveTemp123!\n");

    const appendSpy = vi.spyOn(document.body, 'appendChild');
    const removeSpy = vi.spyOn(HTMLAnchorElement.prototype, 'remove');
    const createUrlSpy = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:csv-1');
    const revokeUrlSpy = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined);
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => undefined);

    triggerCsvDownload('credenciales.csv', content);
    expect(createUrlSpy).toHaveBeenCalledTimes(1);
    const blobArg = createUrlSpy.mock.calls[0]?.[0] as Blob;
    expect(blobArg).toBeInstanceOf(Blob);
    expect(blobArg.type).toBe('text/csv;charset=utf-8');
    expect(blobArg.size).toBe(content.length);
    const createdAnchor = appendSpy.mock.calls[0]?.[0] as HTMLAnchorElement;
    expect(createdAnchor.download).toBe('credenciales.csv');
    expect(createdAnchor.rel).toBe('noopener');
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(removeSpy).toHaveBeenCalledTimes(1);
    expect(revokeUrlSpy).toHaveBeenCalledWith('blob:csv-1');
  });
});
