import type { Store } from '../storage/store';
import { ConfirmProvider } from './confirm';
import { InterventionList } from './InterventionList';
import { InterventionPage } from './InterventionPage';
import { Link, useRouter } from './router';
import { TemplatesPage } from './TemplatesPage';

export function App({ store }: { store: Store }) {
  const { path } = useRouter();
  const interventionId = /^\/interventie\/(.+)$/.exec(path)?.[1];
  const onTemplates = path === '/templates';

  return (
    <ConfirmProvider>
      <header className="bar">
        <nav aria-label="Interventies">
          <Link to="/" current={!onTemplates}>
            Interventies
          </Link>
          <Link to="/templates" current={onTemplates}>
            Templates
          </Link>
        </nav>
        {store.kind === 'browser' && <p>Testversie: gegevens staan alleen in deze browser</p>}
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
    </ConfirmProvider>
  );
}
