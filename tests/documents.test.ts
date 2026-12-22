import { readFileSync } from 'node:fs';
import { AlignmentType, Document, Packer, Paragraph, Table, TableCell, TableRow, TextRun } from 'docx';
import PizZip from 'pizzip';
import { describe, expect, it } from 'vitest';
import { COMPUTED, FIELDS, TABLES } from '../src/config/schema';
import { buildTemplateData } from '../src/documents/data';
import { documentFileName } from '../src/documents/fileName';
import { EMPTY_MARKER, inspectTemplate, missingSlots, renderDocument } from '../src/documents/engine';
import { createIntervention, nextReference } from '../src/domain/interventions';
import type { Intervention } from '../src/domain/types';

const NOW = new Date(2026, 11, 22);

function intervention(values: Record<string, string> = {}, tables: Intervention['tables'] = {}): Intervention {
  const base = createIntervention([], NOW);
  return { ...base, values: { ...base.values, ...values }, tables };
}

const sample = (name: string): ArrayBuffer =>
  new Uint8Array(readFileSync(new URL(`../src/assets/templates/${encodeURIComponent(name)}.docx`, import.meta.url))).buffer;

async function docx(...children: (Paragraph | Table)[]): Promise<ArrayBuffer> {
  return new Uint8Array(await Packer.toBuffer(new Document({ sections: [{ children }] }))).buffer;
}

function textOf(data: ArrayBuffer, part = 'word/document.xml'): string {
  return new PizZip(data).file(part)!.asText().replace(/<\/w:p>|<w:br\/>/g, '\n').replace(/<[^>]+>/g, '');
}

describe('schema', () => {
  it('has unique placeholder keys', () => {
    const keys = [...FIELDS, ...TABLES, ...COMPUTED].map((d) => d.key);
    expect(new Set(keys).size).toBe(keys.length);
  });
});

describe('sample templates', () => {
  it.each(['Voorlopig verslag', 'Verslag', 'Overgavedocument'])('%s uses only known placeholders and renders', (name) => {
    expect(inspectTemplate(sample(name)).unknown).toEqual([]);
    expect(textOf(renderDocument(sample(name), buildTemplateData(intervention(), NOW)))).not.toMatch(/[{}]|undefined/);
  });

  it('fills fields, repeating rows, totals and headers', () => {
    const item = intervention(
      { klant: 'Jansen & Co <BV>', vaststelling: 'Regel 1\nRegel 2' },
      {
        materiaal: [{ artikel: 'Pomp', aantal: '1' }, { artikel: 'Ring', aantal: '2' }, { artikel: ' ' }],
        uren: [{ aantal_uren: '2,75' }, { aantal_uren: '1.5' }],
      },
    );
    const result = renderDocument(sample('Verslag'), buildTemplateData(item, NOW));
    const text = textOf(result);
    expect(text).toContain('Jansen &amp; Co &lt;BV&gt;');
    expect(text).toContain('Regel 1\nRegel 2');
    expect(text).toContain('22/12/2026');
    expect(text).toContain('Pomp');
    expect(text).toContain('Ring');
    expect(text).toContain('Totaal: 4,25 uur');
    expect(text).not.toContain('geen materiaal');
    const headers = Object.keys(new PizZip(result).files).filter((f) => /header\d/.test(f) && f.endsWith('.xml'));
    expect(headers.map((h) => textOf(result, h)).join()).toContain('INT-2026-001');
  });
});

describe('templates', () => {
  it('reads placeholders that Word split up, in any case', async () => {
    const template = await docx(new Paragraph({ children: [new TextRun('{ Kl'), new TextRun({ text: 'ant', bold: true }), new TextRun(' }')] }));
    expect(inspectTemplate(template).slots.map((s) => s.key)).toEqual(['klant']);
    expect(textOf(renderDocument(template, buildTemplateData(intervention({ klant: 'Acme' }))))).toContain('Acme');
  });

  it('reports unknown placeholders and missing fields, but not optional ones', async () => {
    const template = await docx(
      new Paragraph('{klnt} {klant} {datum}'),
      new Paragraph('{#advies}{advies}{/advies}'),
    );
    const info = inspectTemplate(template);
    expect(info.unknown).toEqual(['klnt']);
    expect(missingSlots(info, buildTemplateData(intervention())).map((s) => s.key)).toEqual(['klant']);
  });

  it('marks empty fields but leaves empty table cells blank', async () => {
    const cells = ['{#materiaal}{artikel}', '{aantal}{/materiaal}'];
    const template = await docx(
      new Paragraph({ alignment: AlignmentType.LEFT, text: '{klant}' }),
      new Table({ rows: [new TableRow({ children: cells.map((c) => new TableCell({ children: [new Paragraph(c)] })) })] }),
    );
    const text = textOf(renderDocument(template, buildTemplateData(intervention({}, { materiaal: [{ artikel: 'Pomp' }] }))));
    expect(text.split(EMPTY_MARKER)).toHaveLength(2);
    expect(text).toContain('Pomp');
  });

  it('explains broken templates', async () => {
    const unclosed = await docx(new Paragraph('{#materiaal}{artikel}'));
    expect(() => inspectTemplate(unclosed)).toThrow('{#materiaal} wordt nergens afgesloten');
    expect(() => inspectTemplate(new TextEncoder().encode('no docx').buffer as ArrayBuffer)).toThrow('Word-document');
  });

  it('explains double braces', async () => {
    const template = await docx(new Paragraph('{{klant}}'));
    expect(() => inspectTemplate(template)).toThrow('enkele accolades');
  });
});

describe('names', () => {
  it('numbers references per year', () => {
    expect(nextReference([intervention({ referentie: 'INT-2026-009' }), intervention({ referentie: 'X' })], 2026)).toBe('INT-2026-010');
    expect(nextReference([intervention({ referentie: 'INT-2026-009' })], 2027)).toBe('INT-2027-001');
  });

  it('builds safe, unique file names', () => {
    expect(documentFileName('A/1', 'Verslag', [])).toBe('A 1 - Verslag.docx');
    expect(documentFileName('A', 'Verslag', ['a - verslag.docx'])).toBe('A - Verslag (2).docx');
  });
});
