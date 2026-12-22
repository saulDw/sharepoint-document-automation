/**
 * The single place that defines what is recorded for an intervention.
 *
 * Every `key` is also the placeholder used in Word templates: the field
 * `klant` fills `{klant}`. Keys are lower case and must be unique across
 * fields, tables and computed values.
 */
export type FieldType = 'text' | 'date' | 'time' | 'tel' | 'multiline' | 'select';

export interface FieldDef {
  key: string;
  label: string;
  type: FieldType;
  options?: string[];
  wide?: boolean;
}

export interface ColumnDef {
  key: string;
  label: string;
  type: 'text' | 'number' | 'date';
  /** Relative column width in the form. */
  width?: number;
}

export interface TableDef {
  key: string;
  label: string;
  addLabel: string;
  columns: ColumnDef[];
}

export interface SectionDef {
  title: string;
  fields?: FieldDef[];
  tables?: TableDef[];
}

export const SECTIONS: SectionDef[] = [
  {
    title: 'Interventie',
    fields: [
      { key: 'referentie', label: 'Referentie', type: 'text' },
      { key: 'type_interventie', label: 'Type', type: 'select', options: ['Storing', 'Herstelling', 'Onderhoud', 'Installatie', 'Inspectie'] },
      { key: 'titel', label: 'Korte omschrijving', type: 'text', wide: true },
      { key: 'datum', label: 'Datum', type: 'date' },
      { key: 'uitvoerder', label: 'Uitvoerder', type: 'text' },
      { key: 'startuur', label: 'Startuur', type: 'time' },
      { key: 'einduur', label: 'Einduur', type: 'time' },
    ],
  },
  {
    title: 'Klant en locatie',
    fields: [
      { key: 'klant', label: 'Klant', type: 'text' },
      { key: 'contactpersoon', label: 'Contactpersoon', type: 'text' },
      { key: 'adres', label: 'Adres', type: 'text' },
      { key: 'telefoon', label: 'Telefoon', type: 'tel' },
    ],
  },
  {
    title: 'Werkzaamheden',
    fields: [
      { key: 'melding', label: 'Melding', type: 'multiline', wide: true },
      { key: 'vaststelling', label: 'Vaststelling', type: 'multiline', wide: true },
      { key: 'uitgevoerde_werken', label: 'Uitgevoerde werken', type: 'multiline', wide: true },
      { key: 'advies', label: 'Advies', type: 'multiline', wide: true },
    ],
  },
  {
    title: 'Materiaal en uren',
    tables: [
      {
        key: 'materiaal',
        label: 'Gebruikt materiaal',
        addLabel: 'Materiaal toevoegen',
        columns: [
          { key: 'artikel', label: 'Artikel', type: 'text', width: 4 },
          { key: 'aantal', label: 'Aantal', type: 'number', width: 1 },
          { key: 'eenheid', label: 'Eenheid', type: 'text', width: 1 },
        ],
      },
      {
        key: 'uren',
        label: 'Gewerkte uren',
        addLabel: 'Uren toevoegen',
        columns: [
          { key: 'medewerker', label: 'Medewerker', type: 'text', width: 3 },
          { key: 'werkdatum', label: 'Datum', type: 'date', width: 2 },
          { key: 'aantal_uren', label: 'Uren', type: 'number', width: 1 },
        ],
      },
    ],
  },
  {
    title: 'Overgave',
    fields: [
      { key: 'overgedragen_aan', label: 'Overgedragen aan', type: 'text' },
      { key: 'overgavedatum', label: 'Overgavedatum', type: 'date' },
    ],
    tables: [
      {
        key: 'actiepunten',
        label: 'Openstaande punten',
        addLabel: 'Punt toevoegen',
        columns: [
          { key: 'actie', label: 'Wat', type: 'text', width: 4 },
          { key: 'verantwoordelijke', label: 'Wie', type: 'text', width: 2 },
          { key: 'deadline', label: 'Tegen', type: 'date', width: 2 },
        ],
      },
    ],
  },
];

/** Values the app calculates; they can be used in templates but not typed in. */
export const COMPUTED: { key: string; label: string }[] = [
  { key: 'vandaag', label: 'Datum van vandaag' },
  { key: 'totaal_uren', label: 'Totaal gewerkte uren' },
];

export const FIELDS: FieldDef[] = SECTIONS.flatMap((s) => s.fields ?? []);
export const TABLES: TableDef[] = SECTIONS.flatMap((s) => s.tables ?? []);
