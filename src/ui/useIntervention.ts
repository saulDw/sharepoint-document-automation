import { useCallback, useEffect, useRef, useState } from 'react';
import type { Intervention } from '../domain/types';
import type { Store } from '../storage/store';

export type SaveState = 'saved' | 'saving' | 'failed';

/** Loads an intervention and saves changes shortly after the last edit. */
export function useIntervention(store: Store, id: string) {
  const [item, setItem] = useState<Intervention | null>();
  const [saveState, setSaveState] = useState<SaveState>('saved');
  const latest = useRef<Intervention | null>(null);
  const dirty = useRef(false);
  const timer = useRef<number>();

  useEffect(() => {
    let active = true;
    store.getIntervention(id).then(
      (loaded) => {
        if (!active) return;
        latest.current = loaded ?? null;
        setItem(loaded ?? null);
      },
      () => active && setItem(null),
    );
    return () => {
      active = false;
    };
  }, [store, id]);

  /** Returns false when the latest changes could not be stored. */
  const flush = useCallback(async (): Promise<boolean> => {
    window.clearTimeout(timer.current);
    if (!dirty.current || !latest.current) return true;
    dirty.current = false;
    try {
      await store.saveIntervention(latest.current);
      if (!dirty.current) setSaveState('saved');
      return true;
    } catch {
      dirty.current = true;
      setSaveState('failed');
      return false;
    }
  }, [store]);

  const change = useCallback(
    (update: (current: Intervention) => Intervention) => {
      if (!latest.current) return;
      latest.current = { ...update(latest.current), updatedAt: new Date().toISOString() };
      dirty.current = true;
      setItem(latest.current);
      setSaveState('saving');
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => void flush(), 400);
    },
    [flush],
  );

  /** Drops pending changes, so that a deleted intervention is not saved again. */
  const discard = useCallback(() => {
    window.clearTimeout(timer.current);
    dirty.current = false;
  }, []);

  useEffect(() => {
    const onHide = () => {
      if (document.visibilityState === 'hidden') void flush();
    };
    document.addEventListener('visibilitychange', onHide);
    return () => {
      document.removeEventListener('visibilitychange', onHide);
      void flush();
    };
  }, [flush]);

  return { item, saveState, change, flush, discard };
}
