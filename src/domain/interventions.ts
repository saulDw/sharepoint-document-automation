import type { Intervention } from './types';

/** crypto.randomUUID needs a secure context, which file:// is not in every browser. */
export function newId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

export function toIsoDate(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function nextReference(existing: Intervention[], year: number): string {
  const pattern = new RegExp(`^INT-${year}-(\\d+)$`);
  const highest = existing.reduce((max, item) => {
    const match = pattern.exec((item.values.referentie ?? '').trim());
    return match ? Math.max(max, Number(match[1])) : max;
  }, 0);
  return `INT-${year}-${String(highest + 1).padStart(3, '0')}`;
}

export function createIntervention(existing: Intervention[], now = new Date()): Intervention {
  return {
    id: newId(),
    status: 'open',
    values: { referentie: nextReference(existing, now.getFullYear()), datum: toIsoDate(now) },
    tables: {},
    createdAt: now.toISOString(),
    updatedAt: now.toISOString(),
  };
}

export function matchesSearch(item: Intervention, query: string): boolean {
  const haystack = ['referentie', 'titel', 'klant', 'adres', 'uitvoerder']
    .map((key) => item.values[key] ?? '')
    .join(' ')
    .toLowerCase();
  return query
    .toLowerCase()
    .split(/\s+/)
    .every((word) => haystack.includes(word));
}

/** Newest date first; interventions without a date come last. */
export function sortByDate(items: Intervention[]): Intervention[] {
  const sortKey = (item: Intervention) => `${item.values.datum ?? ''} ${item.createdAt}`;
  return [...items].sort((a, b) => sortKey(b).localeCompare(sortKey(a)));
}
