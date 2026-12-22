import { SECTIONS, type FieldDef, type TableDef } from '../config/schema';
import { STATUS_LABELS, type Row, type Status } from '../domain/types';
import { errorText, type Store } from '../storage/store';
import { useState } from 'react';
import { useConfirm } from './confirm';
import { DocumentPanel } from './DocumentPanel';
import { Link, useRouter } from './router';
import { useIntervention, type SaveState } from './useIntervention';

const SAVE_LABELS: Record<SaveState, string> = {
  saved: 'Opgeslagen',
  saving: 'Bezig met opslaan',
  failed: 'Niet opgeslagen',
};

export const inputId = (key: string) => `veld-${key}`;

function Field({ def, value, onChange }: { def: FieldDef; value: string; onChange(value: string): void }) {
  const common = {
    id: inputId(def.key),
    value,
    onChange: (e: { target: { value: string } }) => onChange(e.target.value),
  };
  return (
    <div className={def.wide ? 'field wide' : 'field'}>
      <label htmlFor={common.id}>{def.label}</label>
      {def.type === 'multiline' ? (
        <textarea rows={Math.max(3, value.split('\n').length + 1)} {...common} />
      ) : def.type === 'select' ? (
        <select {...common}>
          <option value="">Kies</option>
          {def.options?.map((option) => <option key={option}>{option}</option>)}
        </select>
      ) : (
        <input type={def.type} {...common} />
      )}
    </div>
  );
}

function RowsEditor({ def, rows, onChange }: { def: TableDef; rows: Row[]; onChange(rows: Row[]): void }) {
  const grid = { gridTemplateColumns: `${def.columns.map((c) => `minmax(0, ${c.width ?? 1}fr)`).join(' ')} 2.75rem` };
  return (
    <div className="rows wide" role="group" aria-label={def.label}>
      <h3>{def.label}</h3>
      {rows.length > 0 && (
        <div className="row row-head" style={grid} aria-hidden="true">
          {def.columns.map((col) => <span key={col.key}>{col.label}</span>)}
        </div>
      )}
      {rows.map((row, index) => (
        <div className="row" style={grid} key={index}>
          {def.columns.map((col) => (
            <input
              key={col.key}
              aria-label={`${col.label}, rij ${index + 1}`}
              placeholder={col.label}
              type={col.type === 'date' ? 'date' : 'text'}
              inputMode={col.type === 'number' ? 'decimal' : undefined}
              value={row[col.key] ?? ''}
              onChange={(e) => onChange(rows.map((r, i) => (i === index ? { ...r, [col.key]: e.target.value } : r)))}
            />
          ))}
          <button
            className="icon"
            aria-label={`Rij ${index + 1} verwijderen`}
            title="Rij verwijderen"
            onClick={() => onChange(rows.filter((_, i) => i !== index))}
          >
            <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" /></svg>
          </button>
        </div>
      ))}
      <button id={inputId(def.key)} className="add" onClick={() => onChange([...rows, {}])}>
        {def.addLabel}
      </button>
    </div>
  );
}

export function InterventionPage({ store, id }: { store: Store; id: string }) {
  const { item, saveState, error, notice, change, flush, stopSaving, resumeSaving } = useIntervention(store, id);
  const [deleteError, setDeleteError] = useState('');
  const { navigate } = useRouter();
  const confirm = useConfirm();

  if (item === undefined) return null;
  if (item === null) {
    return (
      <div className="page">
        <h1>{error ? 'Interventie niet geladen' : 'Interventie niet gevonden'}</h1>
        <p>
          {error || (store.kind === 'browser' ? 'Ze is verwijderd of staat in een andere browser.' : 'Ze is verwijderd.')}{' '}
          <Link to="/">Bekijk alle interventies</Link>
        </p>
      </div>
    );
  }

  async function remove() {
    const consequence =
      store.kind === 'sharepoint'
        ? 'Je vindt alles terug in de prullenbak van SharePoint.'
        : 'Dit kan niet ongedaan gemaakt worden.';
    const text = `Deze interventie en haar documenten verwijderen? ${consequence}`;
    if (!(await confirm({ text, action: 'Verwijderen' }))) return;
    setDeleteError('');
    await stopSaving();
    try {
      await store.deleteIntervention(id);
      navigate('/');
    } catch (reason) {
      setDeleteError(errorText(reason, 'De interventie kon niet verwijderd worden.'));
      resumeSaving();
    }
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <p className="job-ref">{item.values.referentie || 'Zonder referentie'}</p>
          <h1>{item.values.titel || 'Nieuwe interventie'}</h1>
        </div>
        <div className="head-actions">
          <span className={saveState === 'failed' ? 'save-state failed' : 'save-state'} role="status">
            {SAVE_LABELS[saveState]}
          </span>
          <select
            aria-label="Status"
            className={`status status-${item.status}`}
            value={item.status}
            onChange={(e) => change((current) => ({ ...current, status: e.target.value as Status }))}
          >
            {Object.entries(STATUS_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </div>
      </div>

      {saveState === 'failed' && (
        <p className="error banner" role="alert">
          Je laatste wijzigingen zijn niet opgeslagen. {error}{' '}
          <button className="link" onClick={() => void flush()}>Opnieuw proberen</button>
        </p>
      )}
      {notice && <p className="warning banner" role="status">{notice}</p>}

      <div className="workspace">
        <div className="form">
          {SECTIONS.map((section) => (
            <section key={section.title}>
              <h2>{section.title}</h2>
              <div className="fields">
                {section.fields?.map((def) => (
                  <Field
                    key={def.key}
                    def={def}
                    value={item.values[def.key] ?? ''}
                    onChange={(value) =>
                      change((current) => ({ ...current, values: { ...current.values, [def.key]: value } }))
                    }
                  />
                ))}
                {section.tables?.map((def) => (
                  <RowsEditor
                    key={def.key}
                    def={def}
                    rows={item.tables[def.key] ?? []}
                    onChange={(rows) =>
                      change((current) => ({ ...current, tables: { ...current.tables, [def.key]: rows } }))
                    }
                  />
                ))}
              </div>
            </section>
          ))}
          <button className="danger" onClick={() => void remove()}>Interventie verwijderen</button>
          {deleteError && <p className="error" role="alert">{deleteError}</p>}
        </div>
        <DocumentPanel store={store} item={item} flush={flush} />
      </div>
    </div>
  );
}
