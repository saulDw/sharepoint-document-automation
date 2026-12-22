import { useCallback, useEffect, useMemo, useState } from 'react';
import { COMPUTED, SECTIONS } from '../config/schema';
import { inspectTemplate, TemplateError } from '../documents/engine';
import type { Template } from '../domain/types';
import { errorText, type Store } from '../storage/store';
import { useConfirm } from './confirm';
import { WordLink } from './DocumentPanel';
import { downloadDocx } from './download';

function TemplateRow({ template, onDelete }: { template: Template; onDelete(): void }) {
  const result = useMemo(() => {
    try {
      return { info: inspectTemplate(template.data) };
    } catch (error) {
      return { error: (error as Error).message };
    }
  }, [template]);

  return (
    <li>
      <div>
        <h3>{template.name}</h3>
        {result.error && <p className="error">{result.error}</p>}
        {result.info && (
          <p>
            {result.info.slots.length === 0
              ? 'Geen placeholders gevonden. Dit document wordt niet ingevuld.'
              : `Vult in: ${result.info.slots.map((slot) => slot.label.toLowerCase()).join(', ')}.`}
          </p>
        )}
        {result.info && result.info.unknown.length > 0 && (
          <p className="warning">
            Onbekend: {result.info.unknown.map((tag) => `{${tag}}`).join(', ')}. Controleer de schrijfwijze in de lijst met
            placeholders.
          </p>
        )}
      </div>
      <div className="template-actions">
        {template.url ? (
          <WordLink url={template.url}>
            Openen in Word<span className="visually-hidden">: {template.name}</span>
          </WordLink>
        ) : (
          <button className="secondary" onClick={() => downloadDocx(`${template.name}.docx`, template.data)}>
            Downloaden<span className="visually-hidden">: {template.name}</span>
          </button>
        )}
        <button className="danger" onClick={onDelete}>
          Verwijderen<span className="visually-hidden">: {template.name}</span>
        </button>
      </div>
    </li>
  );
}

function Tag({ tag, label }: { tag: string; label: string }) {
  return (
    <tr>
      <th scope="row">{label}</th>
      <td><code>{`{${tag}}`}</code></td>
    </tr>
  );
}

export function TemplatesPage({ store }: { store: Store }) {
  const [templates, setTemplates] = useState<Template[]>();
  const [errors, setErrors] = useState<string[]>([]);
  const confirm = useConfirm();

  const reload = useCallback(async () => {
    try {
      setTemplates(await store.listTemplates());
    } catch (error) {
      setErrors([errorText(error, 'De templates konden niet geladen worden. Herlaad de pagina.')]);
    }
  }, [store]);
  useEffect(() => void reload(), [reload]);

  async function add(files: File[]) {
    const problems: string[] = [];
    for (const file of files) {
      try {
        const data = await file.arrayBuffer();
        inspectTemplate(data);
        const name = file.name.replace(/\.docx$/i, '');
        const current = (await store.listTemplates()).find((t) => t.name.toLowerCase() === name.toLowerCase());
        if (current) {
          const text = `Er is al een template "${current.name}". Vervangen door dit bestand?`;
          if (!(await confirm({ text, action: 'Vervangen' }))) continue;
        }
        await store.saveTemplate(name, data);
      } catch (error) {
        const reason = error instanceof TemplateError ? error.message : errorText(error, 'Het bestand kon niet bewaard worden.');
        problems.push(`${file.name} is niet toegevoegd. ${reason}`);
      }
    }
    setErrors(problems);
    await reload();
  }

  async function remove(template: Template) {
    const text = `Template "${template.name}" verwijderen? Gemaakte documenten blijven bestaan.`;
    if (!(await confirm({ text, action: 'Verwijderen' }))) return;
    try {
      await store.deleteTemplate(template.id);
      setErrors([]);
      await reload();
    } catch (error) {
      setErrors([errorText(error, 'De template kon niet verwijderd worden.')]);
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <h1>Templates</h1>
        <label className="primary upload">
          Word-bestand toevoegen
          <input
            type="file"
            accept=".docx"
            multiple
            onChange={(e) => {
              const files = Array.from(e.target.files ?? []);
              e.target.value = '';
              void add(files);
            }}
          />
        </label>
      </div>
      {errors.map((error) => <p className="error" role="alert" key={error}>{error}</p>)}

      <div className="template-layout">
        <div>
          {templates?.length === 0 && (
            <p className="empty">Er zijn nog geen templates. Voeg een Word-bestand met placeholders toe.</p>
          )}
          <ul className="templates">
            {templates?.map((t) => <TemplateRow key={t.id} template={t} onDelete={() => void remove(t)} />)}
          </ul>
        </div>

        <section className="reference">
          <h2>Placeholders</h2>
          <p>Zet deze codes in je Word-bestand, op de plaats waar de gegevens moeten komen.</p>
          {SECTIONS.map((section) => (
            <div key={section.title}>
              {section.fields && (
                <table>
                  <caption>{section.title}</caption>
                  <tbody>{section.fields.map((f) => <Tag key={f.key} tag={f.key} label={f.label} />)}</tbody>
                </table>
              )}
              {section.tables?.map((table) => (
                <table key={table.key}>
                  <caption>{table.label}, in één tabelrij</caption>
                  <tbody>
                    {table.columns.map((col, i) => {
                      const start = i === 0 ? `{#${table.key}}` : '';
                      const end = i === table.columns.length - 1 ? `{/${table.key}}` : '';
                      return (
                        <tr key={col.key}>
                          <th scope="row">{col.label}</th>
                          <td><code>{`${start}{${col.key}}${end}`}</code></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              ))}
            </div>
          ))}
          <table>
            <caption>Automatisch berekend</caption>
            <tbody>{COMPUTED.map((c) => <Tag key={c.key} tag={c.key} label={c.label} />)}</tbody>
          </table>
          <p>
            Een stuk dat alleen mag verschijnen als een veld ingevuld is, zet je tussen <code>{'{#advies}'}</code> en{' '}
            <code>{'{/advies}'}</code>.
          </p>
        </section>
      </div>
    </div>
  );
}
