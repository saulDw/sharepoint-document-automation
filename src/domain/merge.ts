import type { Intervention } from './types';

type Content = Pick<Intervention, 'status' | 'values' | 'tables'>;

/** Every editable part of an intervention as "part key" to comparable text. */
function parts(item: Content): Map<string, string> {
  const result = new Map<string, string>([['status', item.status]]);
  for (const [key, value] of Object.entries(item.values)) if (value) result.set(`values.${key}`, value);
  for (const [key, rows] of Object.entries(item.tables)) if (rows.length) result.set(`tables.${key}`, JSON.stringify(rows));
  return result;
}

/** The parts that differ, such as `status`, `values.klant` or `tables.uren`. */
export function changedParts(a: Content, b: Content): string[] {
  const [left, right] = [parts(a), parts(b)];
  return [...new Set([...left.keys(), ...right.keys()])].filter((key) => left.get(key) !== right.get(key));
}

/**
 * Three-way merge per field and table. `theirs` is what the store holds now;
 * parts changed in `mine` since `base` are put on top of it. `overwritten`
 * lists the field and table keys that both sides changed.
 */
export function mergeInterventions(
  base: Intervention,
  mine: Intervention,
  theirs: Intervention,
): { merged: Intervention; overwritten: string[] } {
  const merged: Intervention = { ...theirs, values: { ...theirs.values }, tables: { ...theirs.tables } };
  const theirChanges = new Set(changedParts(base, theirs));
  const differs = new Set(changedParts(mine, theirs));
  const overwritten: string[] = [];
  for (const part of changedParts(base, mine)) {
    const [kind, key] = part.split('.');
    if (kind === 'status') merged.status = mine.status;
    else if (kind === 'values') merged.values[key] = mine.values[key] ?? '';
    else merged.tables[key] = mine.tables[key] ?? [];
    if (theirChanges.has(part) && differs.has(part)) overwritten.push(key ?? kind);
  }
  return { merged, overwritten };
}
