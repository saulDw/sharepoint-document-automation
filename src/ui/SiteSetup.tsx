import { useEffect, useMemo, useState } from 'react';
import { createSharePointStore, isSiteReady, setUpSite, type SharePointConnection } from '../storage/sharePointStore';
import { errorText } from '../storage/store';
import { App } from './App';

type State = 'checking' | 'missing' | 'creating' | 'ready' | 'failed';

/** Shows the app, after creating its lists the first time on a site. */
export function SharePointApp({ connection }: { connection: SharePointConnection }) {
  const [state, setState] = useState<State>('checking');
  const [error, setError] = useState('');
  const store = useMemo(() => createSharePointStore(connection), [connection]);

  useEffect(() => {
    let active = true;
    isSiteReady(connection).then(
      (ready) => active && setState(ready ? 'ready' : 'missing'),
      (reason) => {
        if (!active) return;
        setError(errorText(reason, 'De app kon niet starten. Herlaad de pagina.'));
        setState('failed');
      },
    );
    return () => {
      active = false;
    };
  }, [connection]);

  async function create() {
    setState('creating');
    setError('');
    try {
      await setUpSite(connection);
      setState('ready');
    } catch (reason) {
      setError(errorText(reason, 'De lijsten konden niet aangemaakt worden.'));
      setState('missing');
    }
  }

  if (state === 'ready') return <App store={store} />;
  if (state === 'checking') return null;
  return (
    <div className="page setup">
      <h1>Interventies</h1>
      {state !== 'failed' && (
        <>
          <p>
            Op deze site ontbreken nog lijsten of kolommen voor de app. De app maakt een lijst Interventies en de
            bibliotheken Interventietemplates en Interventiedocumenten aan. Daarvoor moet je eigenaar zijn van de site.
          </p>
          <button className="primary" disabled={state === 'creating'} onClick={() => void create()}>
            {state === 'creating' ? 'Bezig met aanmaken' : 'Lijsten aanmaken'}
          </button>
        </>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  );
}
