import { useEffect, useState } from 'react';
import { formatDate } from '../documents/data';
import { matchesSearch, sortByDate } from '../domain/interventions';
import { STATUS_LABELS, type Intervention, type Status } from '../domain/types';
import { errorText, type Store } from '../storage/store';
import { Link, useRouter } from './router';

export function InterventionList({ store }: { store: Store }) {
  const [items, setItems] = useState<Intervention[]>();
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState<Status | 'all'>('all');
  const [error, setError] = useState('');
  const [creating, setCreating] = useState(false);
  const { navigate } = useRouter();

  useEffect(() => {
    store.listInterventions().then(
      (loaded) => setItems(sortByDate(loaded)),
      (reason) => setError(errorText(reason, 'De interventies konden niet geladen worden. Herlaad de pagina.')),
    );
  }, [store]);

  async function create() {
    setCreating(true);
    setError('');
    try {
      const item = await store.createIntervention();
      navigate(`/interventie/${item.id}`);
    } catch (reason) {
      setError(errorText(reason, 'De interventie kon niet aangemaakt worden. Controleer of er nog schijfruimte vrij is.'));
      setCreating(false);
    }
  }

  const found = (items ?? []).filter((item) => matchesSearch(item, query));
  const visible = found.filter((item) => status === 'all' || item.status === status);
  const filters: [Status | 'all', string, number][] = [
    ['all', 'Alle', found.length],
    ...(Object.keys(STATUS_LABELS) as Status[]).map((key): [Status, string, number] => [
      key,
      STATUS_LABELS[key],
      found.filter((item) => item.status === key).length,
    ]),
  ];

  return (
    <div className="page">
      <div className="page-head">
        <h1>Interventies</h1>
        <button className="primary" disabled={creating} onClick={() => void create()}>
          Nieuwe interventie
        </button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}

      <div className="toolbar">
        <input
          type="search"
          aria-label="Zoeken"
          placeholder="Zoek op referentie, klant, adres of uitvoerder"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <div className="filters" role="group" aria-label="Filter op status">
          {filters.map(([key, label, count]) => (
            <button key={key} aria-pressed={status === key} onClick={() => setStatus(key)}>
              {label} <span>{count}</span>
            </button>
          ))}
        </div>
      </div>

      {items && visible.length === 0 && (
        <p className="empty">
          {items.length === 0
            ? 'Er zijn nog geen interventies. Maak je eerste aan om er documenten van te genereren.'
            : 'Geen interventies gevonden. Pas je zoekterm of filter aan.'}
        </p>
      )}
      {visible.length > 0 && (
        <ul className="jobs">
          {visible.map((item) => (
            <li key={item.id}>
              <Link to={`/interventie/${item.id}`}>
                <span className="job-ref">{item.values.referentie || 'Zonder referentie'}</span>
                <span className="job-main">
                  <strong>{item.values.titel || 'Nog geen omschrijving'}</strong>
                  <span>{[item.values.klant, item.values.adres].filter(Boolean).join(', ') || 'Nog geen klant'}</span>
                </span>
                <span className="job-date">{formatDate(item.values.datum ?? '')}</span>
                <span className={`status status-${item.status}`}>{STATUS_LABELS[item.status]}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
