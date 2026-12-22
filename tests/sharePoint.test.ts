import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { changedParts, mergeInterventions } from '../src/domain/merge';
import { createIntervention } from '../src/domain/interventions';
import type { Intervention } from '../src/domain/types';
import { createSharePointStore, isSiteReady, setUpSite } from '../src/storage/sharePointStore';
import { ConflictError, type Store } from '../src/storage/store';
import { createFakeSharePoint, reply, type FakeSharePoint } from './fakeSharePoint';

vi.mock('../src/storage/samples', () => ({
  sampleTemplates: () => [{ name: 'Verslag', data: new Uint8Array([1, 2]).buffer }],
}));

const year = new Date().getFullYear();
const document = (interventionId: string, reference = 'INT-1') => ({
  interventionId, reference, templateName: 'Verslag', data: new Uint8Array([7]).buffer,
});
const edit = (item: Intervention, values: Record<string, string>): Intervention => ({
  ...item, values: { ...item.values, ...values },
});

let site: FakeSharePoint;
let store: Store;
beforeEach(async () => {
  vi.spyOn(console, 'error').mockImplementation(() => undefined);
  site = createFakeSharePoint();
  await setUpSite(site);
  store = createSharePointStore(site);
});
afterEach(() => vi.restoreAllMocks());

describe('site setup', () => {
  it('creates everything once and adds sample templates', async () => {
    expect(await isSiteReady(createFakeSharePoint())).toBe(false);
    expect(await isSiteReady(site)).toBe(true);
    expect((await store.listTemplates()).map((t) => t.name)).toEqual(['Verslag']);
    const writes = site.requests.filter((r) => r.method === 'POST').length;
    await setUpSite(site);
    expect(site.requests.filter((r) => r.method === 'POST')).toHaveLength(writes);
  });

  it('finishes a setup that stopped halfway', async () => {
    const fresh = createFakeSharePoint();
    fresh.intercept = (r) => (r.url.includes('CreateFieldAsXml') ? reply(403, {}) : undefined);
    await expect(setUpSite(fresh)).rejects.toThrow('geen rechten');
    fresh.intercept = undefined;
    await setUpSite(fresh);
    expect(await isSiteReady(fresh)).toBe(true);
  });

  it('works on the root site', async () => {
    const root = createFakeSharePoint('https://contoso.sharepoint.com');
    await setUpSite(root);
    expect(await isSiteReady(root)).toBe(true);
  });
});

describe('interventions', () => {
  it('stores and reads back all data across pages', async () => {
    const created = await store.createIntervention();
    const values = { klant: "D'Hondt & <Zn>", datum: '2026-12-22' };
    await store.saveIntervention({ ...edit(created, values), status: 'done', tables: { uren: [{ aantal_uren: '2,5' }] } });
    for (let i = 0; i < 4; i += 1) await store.createIntervention();
    const all = await store.listInterventions();
    expect(all.map((i) => i.values.referentie)).toEqual([5, 4, 3, 2, 1].map((n) => `INT-${year}-00${n}`));
    expect(all[4]).toMatchObject({ status: 'done', values, tables: { uren: [{ aantal_uren: '2,5' }] } });
    expect([...site.lists.values()][0].rows[0]).toMatchObject({ Klant: values.klant, InterventieDatum: '2026-12-22T12:00:00Z' });
  });

  it('refuses to overwrite a newer version', async () => {
    const item = await store.createIntervention();
    await store.saveIntervention(edit(item, { klant: 'A' }));
    await expect(store.saveIntervention(edit(item, { klant: 'B' }))).rejects.toBeInstanceOf(ConflictError);
  });

  it('renumbers when a colleague took the reference first', async () => {
    let raced = false;
    site.intercept = async (request) => {
      if (raced || !request.url.endsWith('/items') || request.method !== 'POST') return undefined;
      raced = true;
      await createSharePointStore(site).createIntervention();
      return undefined;
    };
    const mine = await store.createIntervention();
    expect(mine.values.referentie).toBe(`INT-${year}-002`);
  });

  it('shows damaged records in the list and explains them when opened', async () => {
    const item = await store.createIntervention();
    [...site.lists.values()][0].rows[0].Gegevens = '{kapot';
    expect(await store.listInterventions()).toHaveLength(1);
    await expect(store.getIntervention(item.id)).rejects.toThrow('versiegeschiedenis');
  });

  it('rejects text that does not fit instead of losing it', async () => {
    const item = await store.createIntervention();
    await expect(store.saveIntervention(edit(item, { advies: 'x'.repeat(70_000) }))).rejects.toThrow('te veel tekst');
  });

  it('retries when SharePoint asks to slow down', async () => {
    vi.useFakeTimers();
    let refused = 0;
    site.intercept = () => (refused++ < 2 ? reply(429, {}, { 'Retry-After': '1' }) : undefined);
    const result = store.listInterventions();
    await vi.runAllTimersAsync();
    expect(await result).toEqual([]);
    vi.useRealTimers();
  });
});

describe('documents and templates', () => {
  it('files documents per intervention and never overwrites', async () => {
    const [a, b] = [await store.createIntervention(), await store.createIntervention()];
    await store.addDocument(document(a.id));
    const second = await store.addDocument(document(a.id));
    await store.addDocument(document(b.id));
    expect(second.fileName).toBe('INT-1 - Verslag (2).docx');
    expect(second.url).toBe(
      'https://contoso.sharepoint.com/sites/service/Interventiedocumenten/INT-1/INT-1%20-%20Verslag%20(2).docx?web=1',
    );
    expect((await store.listDocuments(a.id)).map((d) => d.fileName)).toEqual(['INT-1 - Verslag (2).docx', 'INT-1 - Verslag.docx']);
    expect(new Uint8Array(await store.readDocument(second.id))).toEqual(new Uint8Array([7]));

    await store.deleteIntervention(a.id);
    expect(site.recycled).toHaveLength(3);
    expect(await store.listDocuments(b.id)).toHaveLength(1);
    expect(await store.getIntervention(a.id)).toBeUndefined();
  });

  it('leaves no loose file behind when linking fails', async () => {
    const item = await store.createIntervention();
    site.intercept = (r) => (r.headers['X-HTTP-Method'] === 'MERGE' ? reply(500, {}) : undefined);
    await expect(store.addDocument(document(item.id))).rejects.toThrow('code 500');
    expect(site.files.map((f) => f.name)).toEqual(['Verslag.docx']);
  });

  it('downloads a template again only after it changed', async () => {
    const downloads = () => site.requests.filter((r) => r.url.endsWith('$value')).length;
    await store.listTemplates();
    await store.listTemplates();
    expect(downloads()).toBe(1);
    await store.saveTemplate('Verslag', new Uint8Array([9]).buffer);
    const [template] = await store.listTemplates();
    expect(new Uint8Array(template.data)).toEqual(new Uint8Array([9]));
  });
});

describe('merge', () => {
  const base = { ...createIntervention([]), id: '1', values: { klant: 'A', adres: 'B' }, tables: { uren: [{ x: '1' }] } };

  it('combines edits to different fields', () => {
    const theirs = { ...edit(base, { adres: 'theirs' }), version: '2' };
    const { merged, overwritten } = mergeInterventions(base, { ...edit(base, { klant: 'mine' }), status: 'done' }, theirs);
    expect(merged).toMatchObject({ status: 'done', values: { klant: 'mine', adres: 'theirs' }, version: '2' });
    expect(overwritten).toEqual([]);
  });

  it('keeps my edit and reports it when both changed one field', () => {
    const { merged, overwritten } = mergeInterventions(base, edit(base, { klant: 'mine' }), edit(base, { klant: 'theirs' }));
    expect(merged.values.klant).toBe('mine');
    expect(overwritten).toEqual(['klant']);
  });

  it('keeps cleared fields and removed rows', () => {
    const mine = { ...edit(base, { klant: '' }), tables: { uren: [] } };
    expect(changedParts(mergeInterventions(base, mine, base).merged, mine)).toEqual([]);
  });
});
