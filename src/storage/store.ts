import type { GeneratedDocument, Intervention, Template } from '../domain/types';

/** An error whose message can be shown to the user as is. */
export class StoreError extends Error {}

/** The intervention was saved by someone else since it was loaded. */
export class ConflictError extends StoreError {}

export function errorText(error: unknown, fallback: string): string {
  return error instanceof StoreError ? error.message : fallback;
}

export interface NewDocument {
  interventionId: string;
  reference: string;
  templateName: string;
  data: ArrayBuffer;
}

/** Everything the app needs from its storage. */
export interface Store {
  /** `sharepoint` is shared with colleagues, `browser` is this browser only. */
  readonly kind: 'browser' | 'sharepoint';
  /** How long to wait after the last edit before saving. */
  readonly saveDelay: number;

  listInterventions(): Promise<Intervention[]>;
  getIntervention(id: string): Promise<Intervention | undefined>;
  /** Creates an intervention with the next free reference. */
  createIntervention(): Promise<Intervention>;
  /** Returns the stored result. Throws ConflictError when `version` is outdated. */
  saveIntervention(item: Intervention): Promise<Intervention>;
  /** Also deletes the documents generated for the intervention. */
  deleteIntervention(id: string): Promise<void>;

  listTemplates(): Promise<Template[]>;
  /** Adds a template, or replaces the one with the same name. */
  saveTemplate(name: string, data: ArrayBuffer): Promise<void>;
  deleteTemplate(id: string): Promise<void>;

  /** Newest first. */
  listDocuments(interventionId: string): Promise<GeneratedDocument[]>;
  /** Stores the document under a file name that is not taken yet. */
  addDocument(document: NewDocument): Promise<GeneratedDocument>;
  readDocument(id: string): Promise<ArrayBuffer>;
  deleteDocument(id: string): Promise<void>;
}
