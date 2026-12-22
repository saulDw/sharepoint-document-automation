import { createRoot } from 'react-dom/client';
import { openBrowserStore } from './storage/browserStore';
import { App } from './ui/App';
import { HashRouter } from './ui/router';
import './ui/font.css';
import './ui/styles.css';

const root = createRoot(document.getElementById('root')!);

openBrowserStore().then(
  (store) =>
    root.render(
      <HashRouter>
        <App store={store} />
      </HashRouter>,
    ),
  (error) => {
    console.error(error);
    root.render(
      <p className="fatal" role="alert">
        De opslag van deze browser is niet beschikbaar. Open de app in een gewoon venster van Edge of Chrome, niet in
        een privévenster.
      </p>,
    );
  },
);
