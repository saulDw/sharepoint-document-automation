import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { buildTemplateData, type TemplateData } from '../documents/data';
import {
  inspectTemplate,
  isFilled,
  missingSlots,
  renderDocument,
  TemplateError,
  type TemplateInfo,
} from '../documents/engine';
import type { GeneratedDocument, Intervention, Template } from '../domain/types';
import { errorText, type Store } from '../storage/store';
import { useConfirm } from './confirm';
import { downloadDocx } from './download';
import { inputId } from './InterventionPage';
import { Link } from './router';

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

export function WordLink({ url, children }: { url: string; children: ReactNode }) {
  return (
    <a href={url} target="_blank" rel="noreferrer" data-interception="off">
      {children}
    </a>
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
          <p className="error">Deze template bevat een fout. <Link to="/templates">Bekijk de templates</Link></p>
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
                    onClick={(event) => {
                      // The form can be in a shadow root, out of reach of `document`.
                      const root = event.currentTarget.getRootNode() as Document | ShadowRoot;
                      const target = root.getElementById(inputId(slot.key));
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
  const [message, setMessage] = useState<{ text: ReactNode; failed?: boolean }>();
  const confirm = useConfirm();
  const data = useMemo(() => buildTemplateData(item), [item]);

  const fail = (reason: unknown, fallback: string) => setMessage({ text: errorText(reason, fallback), failed: true });

  useEffect(() => {
    Promise.all([store.listTemplates(), store.listDocuments(item.id)]).then(
      ([loadedTemplates, loadedDocuments]) => {
        setTemplates(loadedTemplates);
        setDocuments(loadedDocuments);
      },
      (reason) => fail(reason, 'De templates konden niet geladen worden. Herlaad de pagina.'),
    );
  }, [store, item.id]);

  async function generate(template: Template) {
    setBusy(true);
    setMessage(undefined);
    try {
      await flush();
      const content = renderDocument(template.data, data);
      const result = await store.addDocument({
        interventionId: item.id,
        reference: item.values.referentie ?? '',
        templateName: template.name,
        data: content,
      });
      if (result.url) {
        setMessage({
          text: (
            <>
              {result.fileName} staat in SharePoint. <WordLink url={result.url}>Openen in Word</WordLink>
            </>
          ),
        });
      } else {
        downloadDocx(result.fileName, content);
        setMessage({ text: `${result.fileName} is gemaakt en gedownload.` });
      }
      setDocuments(await store.listDocuments(item.id));
    } catch (error) {
      if (error instanceof TemplateError) setMessage({ text: error.message, failed: true });
      else fail(error, 'Het document kon niet bewaard worden.');
    } finally {
      setBusy(false);
    }
  }

  async function download(document: GeneratedDocument) {
    try {
      downloadDocx(document.fileName, await store.readDocument(document.id));
    } catch (error) {
      fail(error, 'Het document kon niet geopend worden.');
    }
  }

  async function remove(document: GeneratedDocument) {
    if (!(await confirm({ text: `${document.fileName} verwijderen?`, action: 'Verwijderen' }))) return;
    try {
      await store.deleteDocument(document.id);
      setMessage(undefined);
      setDocuments(await store.listDocuments(item.id));
    } catch (error) {
      fail(error, 'Het document kon niet verwijderd worden.');
    }
  }

  return (
    <aside className="documents" aria-label="Documenten">
      <h2>Documenten</h2>
      <p className="hint">Lege velden krijgen in het document de tekst [in te vullen].</p>
      {templates?.length === 0 && (
        <p className="empty">Er zijn nog geen templates. <Link to="/templates">Voeg een Word-bestand toe</Link></p>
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
                {document.url ? (
                  <WordLink url={document.url}>{document.fileName}</WordLink>
                ) : (
                  <button className="link" onClick={() => void download(document)}>
                    {document.fileName}
                  </button>
                )}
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
