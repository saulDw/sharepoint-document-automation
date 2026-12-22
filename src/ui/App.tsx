import { useEffect, useState } from 'react';
import type { Store } from '../storage/store';
import { InterventionList } from './InterventionList';
import { InterventionPage } from './InterventionPage';
import { TemplatesPage } from './TemplatesPage';

function useHash(): string {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const update = () => {
      setHash(window.location.hash);
      window.scrollTo(0, 0);
    };
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);
  return hash;
}

export function App({ store }: { store: Store }) {
  const hash = useHash();
  const interventionId = /^#\/interventie\/(.+)$/.exec(hash)?.[1];
  const onTemplates = hash === '#/templates';

  return (
    <>
      <header className="bar">
        <nav aria-label="Hoofdmenu">
          <a href="#/" aria-current={onTemplates ? undefined : 'page'}>
            Interventies
          </a>
          <a href="#/templates" aria-current={onTemplates ? 'page' : undefined}>
            Templates
          </a>
        </nav>
        <p>Testversie: gegevens staan alleen in deze browser</p>
      </header>
      <main>
        {onTemplates ? (
          <TemplatesPage store={store} />
        ) : interventionId ? (
          <InterventionPage key={interventionId} store={store} id={interventionId} />
        ) : (
          <InterventionList store={store} />
        )}
      </main>
    </>
  );
}
