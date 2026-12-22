import { createRoot } from 'react-dom/client';
import type { SharePointConnection } from './storage/sharePointStore';
import font from './ui/font.css?inline';
import { MemoryRouter } from './ui/router';
import { SharePointApp } from './ui/SiteSetup';
import styles from './ui/styles.css?inline';

const FONT_ID = 'interventies-font';

/**
 * Renders the app inside a SharePoint page and returns a function that
 * removes it. A shadow root keeps SharePoint's styles and ours apart.
 */
export function mount(host: HTMLElement, connection: SharePointConnection): () => void {
  // Browsers ignore @font-face inside a shadow root.
  if (!document.getElementById(FONT_ID)) {
    const element = document.createElement('style');
    element.id = FONT_ID;
    element.textContent = font;
    document.head.append(element);
  }

  // A separate element, because a shadow root cannot be removed again.
  const frame = document.createElement('div');
  host.replaceChildren(frame);
  const shadow = frame.attachShadow({ mode: 'open' });
  const style = document.createElement('style');
  style.textContent = styles;
  const container = document.createElement('div');
  container.className = 'app';
  shadow.append(style, container);

  // Outside the shadow root typing seems to happen on a plain element, so
  // page shortcuts would react to it.
  for (const type of ['keydown', 'keypress', 'keyup']) {
    frame.addEventListener(type, (event) => event.stopPropagation());
  }

  const root = createRoot(container);
  const showTop = () => {
    if (frame.getBoundingClientRect().top < 0) frame.scrollIntoView();
  };
  root.render(
    <MemoryRouter onNavigate={showTop}>
      <SharePointApp connection={connection} />
    </MemoryRouter>,
  );
  return () => {
    root.unmount();
    frame.remove();
  };
}
