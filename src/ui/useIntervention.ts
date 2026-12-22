import { useCallback, useEffect, useRef, useState } from 'react';
import { FIELDS, TABLES } from '../config/schema';
import { changedParts, mergeInterventions } from '../domain/merge';
import type { Intervention } from '../domain/types';
import { ConflictError, errorText, StoreError, type Store } from '../storage/store';

export type SaveState = 'saved' | 'saving' | 'failed';

const LABELS = new Map([['status', 'Status'], ...[...FIELDS, ...TABLES].map((d): [string, string] => [d.key, d.label])]);

/**
 * Loads an intervention and saves changes shortly after the last edit.
 * Changes that colleagues save in the meantime are merged in per field.
 */
export function useIntervention(store: Store, id: string) {
  const [item, setItem] = useState<Intervention | null>();
  const [saveState, setSaveState] = useState<SaveState>('saved');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  /** What the store holds, as far as we know. */
  const synced = useRef<Intervention | null>(null);
  /** What the user sees. */
  const latest = useRef<Intervention | null>(null);
  const running = useRef<Promise<boolean>>();
  const timer = useRef<number>();
  const closed = useRef(false);

  const isDirty = () =>
    Boolean(!closed.current && latest.current && synced.current && changedParts(synced.current, latest.current).length);

  /** Takes over a newer stored version, keeping edits made since `base`. */
  const accept = (base: Intervention, stored: Intervention) => {
    const { merged, overwritten } = mergeInterventions(base, latest.current ?? base, stored);
    synced.current = stored;
    latest.current = merged;
    setItem(merged);
    if (overwritten.length) {
      const names = overwritten.map((key) => LABELS.get(key) ?? key).join(', ');
      setNotice(`Een collega wijzigde tegelijk: ${names}. Jouw versie wordt bewaard.`);
    }
  };

  useEffect(() => {
    let active = true;
    closed.current = false;
    store.getIntervention(id).then(
      (loaded) => {
        if (!active) return;
        synced.current = latest.current = loaded ?? null;
        setItem(loaded ?? null);
      },
      (reason) => {
        if (!active) return;
        setError(errorText(reason, 'De interventie kon niet geladen worden. Herlaad de pagina.'));
        setItem(null);
      },
    );
    return () => {
      active = false;
    };
  }, [store, id]);

  /** Returns false when the latest changes could not be stored. */
  const flush = useCallback((): Promise<boolean> => {
    window.clearTimeout(timer.current);

    async function save(): Promise<boolean> {
      let conflicts = 0;
      while (isDirty()) {
        const sent = { ...latest.current!, version: synced.current!.version };
        try {
          accept(sent, await store.saveIntervention(sent));
        } catch (reason) {
          try {
            conflicts += 1;
            if (!(reason instanceof ConflictError) || conflicts > 5) throw reason;
            const stored = await store.getIntervention(id);
            if (!stored) throw new StoreError('Deze interventie is intussen verwijderd.');
            accept(synced.current!, stored);
          } catch (final) {
            setError(errorText(final, 'Controleer of er nog schijfruimte vrij is.'));
            setSaveState('failed');
            return false;
          }
        }
      }
      setError('');
      setSaveState('saved');
      return true;
    }

    running.current ??= save().finally(() => {
      running.current = undefined;
    });
    return running.current;
  }, [store, id]);

  const change = useCallback(
    (update: (current: Intervention) => Intervention) => {
      if (!latest.current) return;
      latest.current = update(latest.current);
      setItem(latest.current);
      setSaveState('saving');
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => void flush(), store.saveDelay);
    },
    [flush, store],
  );

  /** Stops saving, so that a deleted intervention is not saved again. */
  const stopSaving = useCallback(async () => {
    window.clearTimeout(timer.current);
    closed.current = true;
    await running.current;
  }, []);
  const resumeSaving = useCallback(() => {
    closed.current = false;
    void flush();
  }, [flush]);

  useEffect(() => {
    const onVisibility = async () => {
      if (document.visibilityState === 'hidden') {
        void flush();
      } else if (synced.current && !isDirty() && !running.current) {
        // Back on this page: show what colleagues changed in the meantime.
        const stored = await store.getIntervention(id).catch(() => undefined);
        if (stored && synced.current && !running.current) accept(synced.current, stored);
      }
    };
    const onUnload = (event: BeforeUnloadEvent) => {
      if (isDirty()) event.preventDefault();
    };
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('beforeunload', onUnload);
    return () => {
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('beforeunload', onUnload);
      void flush();
    };
  }, [flush, store, id]);

  return { item, saveState, error, notice, change, flush, stopSaving, resumeSaving };
}
