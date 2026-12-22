import { openDB, type DBSchema } from 'idb';
import { documentFileName } from '../documents/fileName';
import { createIntervention, newId } from '../domain/interventions';
import type { GeneratedDocument, Intervention, Template } from '../domain/types';
import { sampleIntervention, sampleTemplates } from './samples';
import { ConflictError, StoreError, type Store } from './store';

type StoredDocument = GeneratedDocument & { data: ArrayBuffer };

interface Schema extends DBSchema {
  interventions: { key: string; value: Intervention };
  templates: { key: string; value: Template };
  documents: { key: string; value: StoredDocument; indexes: { byIntervention: string } };
}

/** Opens the database and fills it with examples the first time only. */
export async function openBrowserStore(): Promise<Store> {
  const db = await openDB<Schema>('interventions', 1, {
    upgrade(database, _oldVersion, _newVersion, tx) {
      database.createObjectStore('interventions', { keyPath: 'id' });
      database.createObjectStore('templates', { keyPath: 'id' });
      database.createObjectStore('documents', { keyPath: 'id' }).createIndex('byIntervention', 'interventionId');
      const updatedAt = new Date().toISOString();
      for (const sample of sampleTemplates()) {
        void tx.objectStore('templates').put({ id: newId(), ...sample, updatedAt });
      }
      void tx.objectStore('interventions').put(sampleIntervention());
    },
  });

  return {
    kind: 'browser',
    saveDelay: 400,

    listInterventions: () => db.getAll('interventions'),
    getIntervention: (id) => db.get('interventions', id),
    async createIntervention() {
      const tx = db.transaction('interventions', 'readwrite');
      const item = { ...createIntervention(await tx.store.getAll()), version: newId() };
      await Promise.all([tx.store.put(item), tx.done]);
      return item;
    },
    async saveIntervention(item) {
      const tx = db.transaction('interventions', 'readwrite');
      const current = await tx.store.get(item.id);
      if (!current) throw new StoreError('Deze interventie is intussen verwijderd.');
      if (current.version !== item.version) throw new ConflictError('Deze interventie is intussen gewijzigd.');
      const saved = { ...item, version: newId(), updatedAt: new Date().toISOString() };
      await Promise.all([tx.store.put(saved), tx.done]);
      return saved;
    },
    async deleteIntervention(id) {
      const tx = db.transaction(['interventions', 'documents'], 'readwrite');
      const documentIds = await tx.objectStore('documents').index('byIntervention').getAllKeys(id);
      await Promise.all([
        tx.objectStore('interventions').delete(id),
        ...documentIds.map((key) => tx.objectStore('documents').delete(key)),
        tx.done,
      ]);
    },

    listTemplates: async () => (await db.getAll('templates')).sort((a, b) => a.name.localeCompare(b.name, 'nl')),
    async saveTemplate(name, data) {
      const current = (await db.getAll('templates')).find((t) => t.name.toLowerCase() === name.toLowerCase());
      await db.put('templates', { id: current?.id ?? newId(), name, data, updatedAt: new Date().toISOString() });
    },
    deleteTemplate: (id) => db.delete('templates', id),

    listDocuments: async (id) =>
      (await db.getAllFromIndex('documents', 'byIntervention', id)).sort((a, b) =>
        b.createdAt.localeCompare(a.createdAt),
      ),
    async addDocument({ interventionId, reference, templateName, data }) {
      const existing = await db.getAllFromIndex('documents', 'byIntervention', interventionId);
      const document: StoredDocument = {
        id: newId(),
        interventionId,
        fileName: documentFileName(reference, templateName, existing.map((d) => d.fileName)),
        createdAt: new Date().toISOString(),
        data,
      };
      await db.put('documents', document);
      return document;
    },
    async readDocument(id) {
      const document = await db.get('documents', id);
      if (!document) throw new StoreError('Dit document bestaat niet meer.');
      return document.data;
    },
    deleteDocument: (id) => db.delete('documents', id),
  };
}
