import { FIELDS, TABLES, type ColumnDef, type FieldDef } from '../config/schema';
import type { Intervention, Row } from '../domain/types';

export function formatDate(iso: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return match ? `${match[3]}/${match[2]}/${match[1]}` : iso;
}

function formatNumber(value: number): string {
  return value.toLocaleString('nl-BE', { maximumFractionDigits: 2 });
}

/** Accepts both "2,5" and "2.5"; anything else counts as zero. */
export function parseNumber(value: string | undefined): number {
  const parsed = Number((value ?? '').trim().replace(',', '.'));
  return Number.isFinite(parsed) ? parsed : 0;
}

function formatValue(def: FieldDef | ColumnDef, raw: string | undefined): string {
  const value = (raw ?? '').trim();
  return def.type === 'date' ? formatDate(value) : value;
}

export function filledRows(rows: Row[] | undefined): Row[] {
  return (rows ?? []).filter((row) => Object.values(row).some((v) => v.trim() !== ''));
}

export type TemplateData = Record<string, string | Row[]>;

/** Turns an intervention into the values that placeholders are replaced with. */
export function buildTemplateData(item: Intervention, now = new Date()): TemplateData {
  const data: TemplateData = {};
  for (const field of FIELDS) data[field.key] = formatValue(field, item.values[field.key]);
  for (const table of TABLES) {
    data[table.key] = filledRows(item.tables[table.key]).map((row) =>
      Object.fromEntries(table.columns.map((col) => [col.key, formatValue(col, row[col.key])])),
    );
  }
  data.vandaag = [now.getDate(), now.getMonth() + 1].map((n) => String(n).padStart(2, '0')).join('/') + `/${now.getFullYear()}`;
  data.totaal_uren = formatNumber(
    filledRows(item.tables.uren).reduce((sum, row) => sum + parseNumber(row.aantal_uren), 0),
  );
  return data;
}
