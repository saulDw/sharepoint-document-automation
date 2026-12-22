import { useEffect, useMemo, useState } from 'react';
import { buildTemplateData, type TemplateData } from '../documents/data';
import {
  documentFileName,
  inspectTemplate,
  isFilled,
  missingSlots,
  renderDocument,
  TemplateError,
  type TemplateInfo,
} from '../documents/engine';
import { newId } from '../domain/interventions';
import type { GeneratedDocument, Intervention, Template } from '../domain/types';
import type { Store } from '../storage/store';
import { downloadDocx } from './download';
import { inputId } from './InterventionPage';

/** A miniature page: one line per placeholder, inked once it has a value. */
function Sheet({ info, data }: { info: TemplateInfo; data: TemplateData }) {
  return (
    <span className="sheet" aria-hidden="true">
      {info.slots.slice(0, 14).map((slot, index) => (
        <i
          key={slot.key}
          className={isFilled(slot, data) ? 'on' : slot.optional ? 'optional' : ''}
          style={{ width: `${55 + ((index * 37) % 45)}%` }}
        />
      ))}
    </span>
  );
}

interface CardProps {
  template: Template;
  data: TemplateData;
  busy: boolean;
  onGenerate(): void;
}

function TemplateCard({ template, data, busy, onGenerate }: CardProps) {
  const info = useMemo(() => {
    try {
      return inspectTemplate(template.data);
    } catch {
      return null;
    }
  }, [template]);

  if (!info) {
    return (
      <li className="doc">
        <div>
          <h3>{template.name}</h3>
          <p className="error">Deze template bevat een fout. <a href="#/templates">Bekijk de templates</a></p>
        </div>
      </li>
    );
  }

  const missing = missingSlots(info, data);
  return (
    <li className="doc">
      <Sheet info={info} data={data} />
      <div>
        <h3>{template.name}</h3>
        {missing.length === 0 ? (
          <p>Alles is ingevuld.</p>
        ) : (
          <details>
            <summary>{missing.length === 1 ? 'Nog 1 veld leeg' : `Nog ${missing.length} velden leeg`}</summary>
            <ul>
              {missing.map((slot) => (
                <li key={slot.key}>
                  <button
                    className="link"
                    onClick={() => {
                      const target = document.getElementById(inputId(slot.key));
                      target?.scrollIntoView({ block: 'center' });
                      target?.focus({ preventScroll: true });
                    }}
                  >
                    {slot.label}
                  </button>
                </li>
              ))}
            </ul>
          </details>
        )}
        <button className={missing.length ? 'secondary' : 'primary'} disabled={busy} onClick={onGenerate}>
          Maak document<span className="visually-hidden">: {template.name}</span>
        </button>
      </div>
    </li>
  );
}

interface PanelProps {
  store: Store;
  item: Intervention;
  flush(): Promise<boolean>;
}

export function DocumentPanel({ store, item, flush }: PanelProps) {
  const [templates, setTemplates] = useState<Template[]>();
  const [documents, setDocuments] = useState<GeneratedDocument[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ text: string; failed?: boolean }>();
  const data = useMemo(() => buildTemplateData(item), [item]);

  useEffect(() => {
    Promise.all([store.listTemplates(), store.listDocuments(item.id)]).then(
      ([loadedTemplates, loadedDocuments]) => {
        setTemplates(loadedTemplates);
        setDocuments(loadedDocuments);
      },
      () => setMessage({ text: 'De templates konden niet geladen worden. Herlaad de pagina.', failed: true }),
    );
  }, [store, item.id]);

  async function generate(template: Template) {
    setBusy(true);
    setMessage(undefined);
    try {
      await flush();
      const existing = await store.listDocuments(item.id);
      const result: GeneratedDocument = {
        id: newId(),
        interventionId: item.id,
        fileName: documentFileName(item.values.referentie ?? '', template.name, existing.map((d) => d.fileName)),
        data: renderDocument(template.data, data),
        createdAt: new Date().toISOString(),
      };
      await store.saveDocument(result);
      downloadDocx(result.fileName, result.data);
      setDocuments(await store.listDocuments(item.id));
      setMessage({ text: `${result.fileName} is gemaakt en gedownload.` });
    } catch (error) {
      const text = error instanceof TemplateError ? error.message : 'Het document kon niet bewaard worden.';
      setMessage({ text, failed: true });
    } finally {
      setBusy(false);
    }
  }

  async function remove(document: GeneratedDocument) {
    if (!window.confirm(`${document.fileName} verwijderen?`)) return;
    await store.deleteDocument(document.id);
    setDocuments(await store.listDocuments(item.id));
  }

  return (
    <aside className="documents" aria-label="Documenten">
      <h2>Documenten</h2>
      <p className="hint">Lege velden krijgen in het document de tekst [in te vullen].</p>
      {templates?.length === 0 && (
        <p className="empty">Er zijn nog geen templates. <a href="#/templates">Voeg een Word-bestand toe</a></p>
      )}
      <ul className="doc-list">
        {templates?.map((template) => (
          <TemplateCard key={template.id} template={template} data={data} busy={busy} onGenerate={() => void generate(template)} />
        ))}
      </ul>
      <p className={message?.failed ? 'error' : 'success'} role="status">{message?.text}</p>
      {documents.length > 0 && (
        <>
          <h3>Eerder gemaakt</h3>
          <ul className="files">
            {documents.map((document) => (
              <li key={document.id}>
                <button className="link" onClick={() => downloadDocx(document.fileName, document.data)}>
                  {document.fileName}
                </button>
                <span>
                  {new Date(document.createdAt).toLocaleString('nl-BE', { dateStyle: 'short', timeStyle: 'short' })}
                </span>
                <button className="link" onClick={() => void remove(document)}>
                  Verwijderen<span className="visually-hidden">: {document.fileName}</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </aside>
  );
}
