# Interventions: Word documents from one form

Record an intervention once, then generate the report, interim report or
handover document from ordinary Word templates.

It comes in two versions with the same screens:

- **SharePoint and Teams** (`npm run build:sharepoint`): a web part that keeps
  everything on the SharePoint site it is placed on. Tested against a simulated
  SharePoint only; try it on a test site before real use.
- **Browser** (`npm run build`): one HTML file for trying things out. **Its data
  lives only in the browser it was entered in**, so do not keep real records in it.

## Run

```sh
npm install
npm run dev      # development server
npm test         # unit tests
npm run build    # dist/index.html, one file that opens with a double click

npm --prefix spfx install   # once, about 1.2 GB
npm run build:sharepoint    # spfx/sharepoint/solution/interventies.sppkg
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
- `src/domain/merge.ts`: combines edits that colleagues make at the same time.
- `src/storage/store.ts`: the storage interface, implemented by
  `browserStore.ts` and `sharePointStore.ts`.
- `src/ui/`: React screens, shared by both versions.
- `src/embed.tsx`: mounts the app in SharePoint, inside a shadow root.
- `spfx/`: SharePoint Framework project; a thin host around the bundled app.

React 18.3.1 and TypeScript 5.8 are pinned because SPFx 1.24 requires them.

## Install in SharePoint

1. An administrator uploads `interventies.sppkg` to the app catalog. For a
   trial, a site collection app catalog limits it to one site. The package asks
   for no API permissions and calls no servers outside SharePoint.
2. A site owner adds the Interventies web part to a page, or adds it as a tab
   in a Teams channel. For Teams, the administrator first selects the package in
   the app catalog and chooses "Sync to Teams" (or "Add to Teams").
3. The site owner opens it and selects "Lijsten aanmaken" once.

For an update, raise `solution.version` in `spfx/config/package-solution.json`
and `version` in `spfx/package.json`, then upload the new package.

### What is stored where

| On the site | Contents |
| --- | --- |
| List `Interventies` | One item per intervention. `Gegevens` holds the full record; the other columns are copies for viewing and filtering, and edits to them are overwritten by the app |
| Library `Interventietemplates` | The Word templates; they can also be edited or added here directly |
| Library `Interventiedocumenten` | Generated documents, one folder per reference |

The app works with the rights of the signed-in user: colleagues need to be able
to edit the site to change interventions. Deleted items go to the recycle bin.
