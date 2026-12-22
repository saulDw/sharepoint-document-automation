# Interventions: Word documents from one form

Record an intervention once, then generate the report, interim report or
handover document from ordinary Word templates.

This is phase 1: it runs entirely in the browser. **Data lives only in the
browser it was entered in** (IndexedDB); clearing site data deletes it, and
colleagues cannot see it. Do not use it as the only copy of real records.

## Run

```sh
npm install
npm run dev      # development server
npm test         # document engine tests
npm run build    # dist/index.html, one file that opens with a double click
```

## Templates

Templates are `.docx` files with placeholders in single braces. The Templates
page lists them all and reports unknown ones.

| In Word | Result |
| --- | --- |
| `{klant}` | The value, or `[in te vullen]` when empty |
| `{#materiaal}{artikel}` ... `{eenheid}{/materiaal}` | In the first and last cell of a table row: repeats the row |
| `{#advies}` ... `{/advies}` | Only shown when the field has a value |
| `{^materiaal}` ... `{/materiaal}` | Only shown when it is empty |

`npm run build:templates` regenerates the three sample templates. Samples are
added only when the browser database is first created.

## Structure

- `src/config/schema.ts`: all fields and tables. Change this to change the
  form and the placeholders.
- `src/documents/`: reading and filling templates, independent of the UI.
- `src/storage/store.ts`: the storage interface; `browserStore.ts` implements it.
- `src/ui/`: React screens.

## Next: SharePoint and Teams

Phase 2 packages this as a SharePoint Framework web part, with a store backed
by a SharePoint list and two document libraries. React 18.3.1 and TypeScript
5.8 are pinned because SPFx 1.24 requires them. Deploying needs approval from a
SharePoint administrator.
