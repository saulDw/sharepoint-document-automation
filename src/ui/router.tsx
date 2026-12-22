import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

/** Paths: `/`, `/templates` and `/interventie/<id>`. */
interface Router {
  path: string;
  navigate(path: string): void;
  href(path: string): string;
}

const RouterContext = createContext<Router | null>(null);

export function useRouter(): Router {
  const router = useContext(RouterContext);
  if (!router) throw new Error('useRouter needs a router around it');
  return router;
}

/** Keeps the path in the address bar, so reload and back work. */
export function HashRouter({ children }: { children: ReactNode }) {
  const read = () => window.location.hash.slice(1) || '/';
  const [path, setPath] = useState(read);
  useEffect(() => {
    const update = () => {
      setPath(read());
      window.scrollTo(0, 0);
    };
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);
  const router = useMemo(
    () => ({
      path,
      navigate: (next: string) => {
        window.location.hash = next;
      },
      href: (next: string) => `#${next}`,
    }),
    [path],
  );
  return <RouterContext.Provider value={router}>{children}</RouterContext.Provider>;
}

/** Leaves the address bar alone: SharePoint and Teams own it. */
export function MemoryRouter({ children, onNavigate }: { children: ReactNode; onNavigate(): void }) {
  const [path, setPath] = useState('/');
  const router = useMemo(
    () => ({
      path,
      navigate: (next: string) => {
        setPath(next);
        onNavigate();
      },
      href: () => '#',
    }),
    [path, onNavigate],
  );
  return <RouterContext.Provider value={router}>{children}</RouterContext.Provider>;
}

interface LinkProps {
  to: string;
  current?: boolean;
  children: ReactNode;
}

export function Link({ to, current, children }: LinkProps) {
  const { href, navigate } = useRouter();
  const target = href(to);
  return (
    <a
      href={target}
      // Tells SharePoint not to treat this as a link to another page.
      data-interception="off"
      aria-current={current ? 'page' : undefined}
      onClick={(event) => {
        if (target !== '#') return;
        event.preventDefault();
        navigate(to);
      }}
    >
      {children}
    </a>
  );
}
