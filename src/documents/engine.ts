import Docxtemplater from 'docxtemplater';
import InspectModule from 'docxtemplater/js/inspect-module.js';
import PizZip from 'pizzip';
import { COMPUTED, FIELDS, TABLES } from '../config/schema';
import type { TemplateData } from './data';

export const EMPTY_MARKER = '[in te vullen]';

/** Placeholders are matched without regard to case or surrounding spaces. */
const normalize = (tag: string) => tag.trim().toLowerCase();

export interface TemplateSlot {
  key: string;
  label: string;
  /** Optional slots sit in a condition, so the document is complete without them. */
  optional: boolean;
}

export interface TemplateInfo {
  /** Fields and tables the template uses, in document order. */
  slots: TemplateSlot[];
  /** Placeholders the app has no data for, usually typing errors. */
  unknown: string[];
}

export class TemplateError extends Error {}

interface StructuredTag {
  value: string;
  module?: string;
  inverted?: boolean;
  subparsed?: StructuredTag[];
}

interface TagError {
  properties?: { id?: string; xtag?: string; errors?: TagError[] };
}

function describe(error: TagError): string {
  const tag = error.properties?.xtag ?? '';
  switch (error.properties?.id) {
    case 'unclosed_tag':
      return `Bij "{${tag}" ontbreekt de sluitende accolade.`;
    case 'unopened_tag':
      return `Bij "${tag}}" ontbreekt de openende accolade.`;
    case 'duplicate_open_tag':
    case 'duplicate_close_tag':
      return `Bij "${tag}" staat een dubbele accolade. Gebruik enkele accolades, zoals {klant}.`;
    case 'unclosed_loop':
      return `{#${tag}} wordt nergens afgesloten met {/${tag}}.`;
    case 'unopened_loop':
      return `{/${tag}} heeft geen begin {#${tag}}.`;
    case 'closing_tag_does_not_match_opening_tag':
      return 'Een {/...} hoort niet bij de {#...} die ervoor staat.';
    default:
      return tag ? `Er is een probleem met de placeholder "${tag}".` : 'Een placeholder kan niet gelezen worden.';
  }
}

function toTemplateError(error: unknown): TemplateError {
  if (error instanceof TemplateError) return error;
  const tagError = error as TagError;
  if (!tagError?.properties?.id) {
    return new TemplateError('Dit bestand kan niet als Word-document (.docx) gelezen worden.');
  }
  const all = tagError.properties.errors ?? [tagError];
  return new TemplateError([...new Set(all.map(describe))].join(' '));
}

function open(data: ArrayBuffer, inspector?: InstanceType<typeof InspectModule>): Docxtemplater {
  const zip = new PizZip(data);
  if (!zip.file('word/document.xml')) {
    throw new TemplateError('Dit bestand is geen Word-document (.docx).');
  }
  return new Docxtemplater(zip, {
    paragraphLoop: true,
    linebreaks: true,
    modules: inspector ? [inspector] : [],
    parser: (tag: string) => ({
      get: (scope: Record<string, unknown>) => {
        const value = scope[normalize(tag)];
        // At the top level an empty value becomes the marker, see nullGetter.
        return value === '' && !('__row' in scope) ? null : value;
      },
    }),
    nullGetter: (part: { module?: string }) => (part.module ? '' : EMPTY_MARKER),
  });
}

export function inspectTemplate(data: ArrayBuffer): TemplateInfo {
  try {
    const inspector = new InspectModule();
    open(data, inspector);
    const tags = (inspector as unknown as { getAllStructuredTags(): StructuredTag[] }).getAllStructuredTags();

    const fields = new Map(FIELDS.map((f) => [f.key, f.label]));
    const tables = new Map(TABLES.map((t) => [t.key, t]));
    const computed = new Set(COMPUTED.map((c) => c.key));
    const slots = new Map<string, TemplateSlot>();
    const unknown = new Set<string>();

    const add = (key: string, label: string, optional: boolean) => {
      const known = slots.get(key);
      slots.set(key, { key, label, optional: known ? known.optional && optional : optional });
    };

    // A table with a {^table} alternative is handled by the template when empty.
    const withFallback = new Set<string>();
    const findFallbacks = (list: StructuredTag[]) =>
      list.forEach((tag) => {
        if (tag.inverted) withFallback.add(normalize(tag.value));
        findFallbacks(tag.subparsed ?? []);
      });
    findFallbacks(tags);

    const walk = (list: StructuredTag[], columns: Set<string>, optional: boolean) => {
      for (const tag of list) {
        const key = normalize(tag.value);
        const children = tag.subparsed;
        const table = tables.get(key);
        if (columns.has(key)) {
          // Row values may be blank; the table itself is the slot.
        } else if (table && children) {
          add(key, table.label, optional || withFallback.has(key));
        } else if (fields.has(key)) {
          add(key, fields.get(key)!, optional || Boolean(children));
        } else if (!computed.has(key)) {
          unknown.add(tag.value.trim());
        }
        if (children) {
          const inner =
            table && !tag.inverted ? new Set([...columns, ...table.columns.map((c) => c.key)]) : columns;
          walk(children, inner, optional || !table || Boolean(tag.inverted));
        }
      }
    };
    walk(tags, new Set(), false);
    return { slots: [...slots.values()], unknown: [...unknown] };
  } catch (error) {
    throw toTemplateError(error);
  }
}

export function isFilled(slot: TemplateSlot, data: TemplateData): boolean {
  return (data[slot.key] ?? '').length > 0;
}

export function missingSlots(info: TemplateInfo, data: TemplateData): TemplateSlot[] {
  return info.slots.filter((slot) => !slot.optional && !isFilled(slot, data));
}

export function renderDocument(template: ArrayBuffer, data: TemplateData): ArrayBuffer {
  try {
    const doc = open(template);
    // Mark rows so that a blank cell stays blank instead of showing the marker
    // or picking up a top-level field with the same name.
    const marked = Object.fromEntries(
      Object.entries(data).map(([key, value]) => [
        key,
        Array.isArray(value) ? value.map((row) => ({ ...row, __row: '1' })) : value,
      ]),
    );
    doc.render(marked);
    return doc.getZip().generate({ type: 'arraybuffer', compression: 'DEFLATE' });
  } catch (error) {
    throw toTemplateError(error);
  }
}

/** Builds a file name that SharePoint and Windows accept and that is not taken yet. */
export function documentFileName(reference: string, templateName: string, taken: string[]): string {
  const base = [reference, templateName]
    .map((part) => part.replace(/["*:<>?/\\|#%\u0000-\u001f]/g, ' ').replace(/\s+/g, ' ').trim())
    .filter(Boolean)
    .join(' - ')
    .slice(0, 120);
  const used = new Set(taken.map((name) => name.toLowerCase()));
  let name = `${base}.docx`;
  for (let n = 2; used.has(name.toLowerCase()); n += 1) name = `${base} (${n}).docx`;
  return name;
}
