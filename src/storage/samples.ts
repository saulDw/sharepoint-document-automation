import handover from '../assets/templates/Overgavedocument.docx?inline';
import report from '../assets/templates/Verslag.docx?inline';
import interimReport from '../assets/templates/Voorlopig verslag.docx?inline';
import { createIntervention, newId } from '../domain/interventions';
import type { Intervention, Template } from '../domain/types';

const SAMPLES: [string, string][] = [
  ['Voorlopig verslag', interimReport],
  ['Verslag', report],
  ['Overgavedocument', handover],
];

function decodeDataUrl(url: string): ArrayBuffer {
  const binary = atob(url.slice(url.indexOf(',') + 1));
  return Uint8Array.from(binary, (c) => c.charCodeAt(0)).buffer;
}

export async function loadSampleTemplates(): Promise<Template[]> {
  const updatedAt = new Date().toISOString();
  return SAMPLES.map(([name, url]) => ({ id: newId(), name, data: decodeDataUrl(url), updatedAt }));
}

export function sampleIntervention(): Intervention {
  const base = createIntervention([]);
  const today = base.values.datum;
  return {
    ...base,
    status: 'busy',
    values: {
      ...base.values,
      titel: 'Voorbeeld: circulatiepomp valt uit',
      type_interventie: 'Storing',
      uitvoerder: 'Voorbeeld Technieker',
      startuur: '08:30',
      einduur: '11:15',
      klant: 'Voorbeeldklant NV',
      contactpersoon: 'Voorbeeld Contact',
      adres: 'Voorbeeldstraat 1, 9000 Gent',
      melding: 'Geen verwarming op de eerste verdieping sinds deze ochtend.',
      vaststelling: 'De circulatiepomp slaat aan maar valt na enkele minuten uit.\nDe lagers zijn versleten.',
    },
    tables: {
      materiaal: [
        { artikel: 'Circulatiepomp 25-60', aantal: '1', eenheid: 'st' },
        { artikel: 'Dichtingsring 1½"', aantal: '2', eenheid: 'st' },
      ],
      uren: [{ medewerker: 'Voorbeeld Technieker', werkdatum: today, aantal_uren: '2,75' }],
    },
  };
}
