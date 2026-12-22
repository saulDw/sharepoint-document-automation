// Generates the sample Word templates. They are ordinary .docx files: users
// replace them with their own from the Templates page.
import { mkdirSync, writeFileSync } from 'node:fs';
import {
  AlignmentType, BorderStyle, Document, Footer, Header, HeadingLevel, Packer, PageNumber,
  Paragraph, ShadingType, Table, TableCell, TableRow, TabStopType, TextRun, WidthType,
} from 'docx';

const OUT = new URL('../src/assets/templates/', import.meta.url);
const INK = '15323D';
const LINE = 'C5D0D4';
const WIDTH = 9638; // A4 minus 2 cm margins, in twips

const text = (value, options = {}) =>
  new Paragraph({ spacing: { after: 100 }, ...options, children: [new TextRun(value)] });
const heading = (value) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(value)] });

const line = { style: BorderStyle.SINGLE, size: 4, color: LINE };
const none = { style: BorderStyle.NONE, size: 0, color: 'FFFFFF' };
const borders = { top: line, bottom: line, left: none, right: none, insideHorizontal: line, insideVertical: none };

const cell = (value, width, { bold = false, fill } = {}) =>
  new TableCell({
    width: { size: width, type: WidthType.DXA },
    margins: { top: 70, bottom: 70, left: 100, right: 100 },
    shading: fill && { type: ShadingType.CLEAR, color: 'auto', fill },
    children: [new Paragraph({ children: [new TextRun({ text: value, bold })] })],
  });

const table = (widths, rows) =>
  new Table({ width: { size: WIDTH, type: WidthType.DXA }, columnWidths: widths, borders, rows });

const details = (rows) =>
  table([2800, WIDTH - 2800], rows.map(([label, value]) =>
    new TableRow({ children: [cell(label, 2800, { bold: true }), cell(value, WIDTH - 2800)] })));

/** A header row plus one row that repeats for every record of `key`. */
const repeating = (key, columns) => {
  const last = columns.length - 1;
  return table(columns.map((c) => c[2]), [
    new TableRow({ tableHeader: true, children: columns.map(([label, , w]) => cell(label, w, { bold: true, fill: 'E8EEF0' })) }),
    new TableRow({
      children: columns.map(([, tag, w], i) =>
        cell(`${i === 0 ? `{#${key}}` : ''}{${tag}}${i === last ? `{/${key}}` : ''}`, w)),
    }),
  ]);
};
const whenEmpty = (key, message) => text(`{^${key}}${message}{/${key}}`, { spacing: { before: 80 } });

const optionalBlock = (key, title) => [text(`{#${key}}`), heading(title), text(`{${key}}`), text(`{/${key}}`)];

const signatures = (left, right) =>
  table([WIDTH / 2, WIDTH / 2], [
    new TableRow({ children: [cell(left, WIDTH / 2, { bold: true }), cell(right, WIDTH / 2, { bold: true })] }),
    new TableRow({ height: { value: 1300, rule: 'atLeast' }, children: [cell('Handtekening:', WIDTH / 2), cell('Handtekening:', WIDTH / 2)] }),
  ]);

const MATERIAL = [['Artikel', 'artikel', 6238], ['Aantal', 'aantal', 1700], ['Eenheid', 'eenheid', 1700]];
const HOURS = [['Medewerker', 'medewerker', 5238], ['Datum', 'werkdatum', 2700], ['Uren', 'aantal_uren', 1700]];
const ACTIONS = [['Wat', 'actie', 5038], ['Wie', 'verantwoordelijke', 2600], ['Tegen', 'deadline', 2000]];

const templates = {
  'Voorlopig verslag': [
    details([
      ['Klant', '{klant}'], ['Adres', '{adres}'], ['Datum', '{datum}'],
      ['Type', '{type_interventie}'], ['Uitvoerder', '{uitvoerder}'],
    ]),
    heading('Melding'), text('{melding}'),
    heading('Eerste vaststelling'), text('{vaststelling}'),
    heading('Openstaande punten'), repeating('actiepunten', ACTIONS),
    whenEmpty('actiepunten', 'Er zijn op dit moment geen openstaande punten.'),
    text('Dit verslag is voorlopig. Het definitieve verslag volgt na afronding van de interventie.', { spacing: { before: 400 } }),
  ],
  Verslag: [
    details([
      ['Klant', '{klant}'], ['Contactpersoon', '{contactpersoon}'], ['Adres', '{adres}'],
      ['Datum', '{datum}, van {startuur} tot {einduur}'], ['Type', '{type_interventie}'], ['Uitvoerder', '{uitvoerder}'],
    ]),
    heading('Melding'), text('{melding}'),
    heading('Vaststelling'), text('{vaststelling}'),
    heading('Uitgevoerde werken'), text('{uitgevoerde_werken}'),
    ...optionalBlock('advies', 'Advies'),
    heading('Gebruikt materiaal'), repeating('materiaal', MATERIAL), whenEmpty('materiaal', 'Er werd geen materiaal gebruikt.'),
    heading('Gewerkte uren'), repeating('uren', HOURS), text('Totaal: {totaal_uren} uur', { spacing: { before: 100 } }),
  ],
  Overgavedocument: [
    details([
      ['Klant', '{klant}'], ['Adres', '{adres}'], ['Uitgevoerd door', '{uitvoerder}'],
      ['Overgedragen aan', '{overgedragen_aan}'], ['Overgavedatum', '{overgavedatum}'],
    ]),
    heading('Uitgevoerde werken'), text('{uitgevoerde_werken}'),
    heading('Openstaande punten'), repeating('actiepunten', ACTIONS),
    whenEmpty('actiepunten', 'Er zijn geen openstaande punten.'),
    heading('Voor akkoord'), signatures('{uitvoerder}', '{overgedragen_aan}'),
  ],
};

mkdirSync(OUT, { recursive: true });
for (const [name, body] of Object.entries(templates)) {
  const doc = new Document({
    styles: {
      default: {
        document: { run: { font: 'Calibri', size: 22, color: INK } },
        title: { run: { font: 'Calibri', size: 44, bold: true, color: INK }, paragraph: { spacing: { after: 40 } } },
        heading2: { run: { font: 'Calibri', size: 26, bold: true, color: INK }, paragraph: { spacing: { before: 320, after: 100 }, keepNext: true } },
      },
    },
    sections: [{
      properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1300, bottom: 1134, left: 1134, right: 1134 } } },
      headers: { default: new Header({ children: [new Paragraph({
        tabStops: [{ type: TabStopType.RIGHT, position: WIDTH }],
        children: [new TextRun({ text: 'Uw bedrijfsnaam of logo', bold: true }), new TextRun('\t{referentie}')],
      })] }) },
      footers: { default: new Footer({ children: [new Paragraph({
        alignment: AlignmentType.RIGHT,
        children: [new TextRun({ size: 18, children: ['Opgemaakt op {vandaag}, pagina ', PageNumber.CURRENT, ' van ', PageNumber.TOTAL_PAGES] })],
      })] }) },
      children: [
        new Paragraph({ heading: HeadingLevel.TITLE, children: [new TextRun(name)] }),
        text('{titel}', { spacing: { after: 300 } }),
        ...body,
      ],
    }],
  });
  writeFileSync(new URL(`${encodeURIComponent(name)}.docx`, OUT), await Packer.toBuffer(doc));
}
