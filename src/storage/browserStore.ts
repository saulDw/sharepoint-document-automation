import { openDB, type DBSchema } from 'idb';
import type { GeneratedDocument, Intervention, Template } from '../domain/types';
import { loadSampleTemplates, sampleIntervention } from './samples';
import type { Store } from './store';

interface Schema extends DBSchema {
  interventions: { key: string; value: Intervention };
  templates: { key: string; value: Template };
  documents: { key: string; value: GeneratedDocument; indexes: { byIntervention: string } };
}

/** Opens the database and fills it with examples the first time only. */
export async function openBrowserStore(): Promise<Store> {
  // Loaded up front: an IndexedDB upgrade cannot wait for other async work.
  const samples = await loadSampleTemplates();
  const db = await openDB<Schema>('interventions', 1, {
    upgrade(database, _oldVersion, _newVersion, tx) {
      database.createObjectStore('interventions', { keyPath: 'id' });
      database.createObjectStore('templates', { keyPath: 'id' });
      database.createObjectStore('documents', { keyPath: 'id' }).createIndex('byIntervention', 'interventionId');
      samples.forEach((template) => void tx.objectStore('templates').put(template));
      void tx.objectStore('interventions').put(sampleIntervention());
    },
  });

  return {
    listInterventions: async () =>
      (await db.getAll('interventions')).sort((a, b) =>
        `${b.values.datum ?? ''}${b.createdAt}`.localeCompare(`${a.values.datum ?? ''}${a.createdAt}`),
      ),
    getIntervention: (id) => db.get('interventions', id),
    saveIntervention: async (item) => void (await db.put('interventions', item)),
    deleteIntervention: async (id) => {
      const tx = db.transaction(['interventions', 'documents'], 'readwrite');
      const documentIds = await tx.objectStore('documents').index('byIntervention').getAllKeys(id);
      await Promise.all([
        tx.objectStore('interventions').delete(id),
        ...documentIds.map((key) => tx.objectStore('documents').delete(key)),
        tx.done,
      ]);
    },
    listTemplates: async () => (await db.getAll('templates')).sort((a, b) => a.name.localeCompare(b.name, 'nl')),
    saveTemplate: async (template) => void (await db.put('templates', template)),
    deleteTemplate: (id) => db.delete('templates', id),
    listDocuments: async (id) =>
      (await db.getAllFromIndex('documents', 'byIntervention', id)).sort((a, b) =>
        b.createdAt.localeCompare(a.createdAt),
      ),
    saveDocument: async (document) => void (await db.put('documents', document)),
    deleteDocument: (id) => db.delete('documents', id),
  };
}
