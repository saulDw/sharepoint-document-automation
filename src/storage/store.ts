import type { GeneratedDocument, Intervention, Template } from '../domain/types';

/**
 * Everything the app needs from its storage. The browser version uses
 * IndexedDB; the SharePoint version implements the same interface with a list
 * and two document libraries.
 */
export interface Store {
  listInterventions(): Promise<Intervention[]>;
  getIntervention(id: string): Promise<Intervention | undefined>;
  saveIntervention(item: Intervention): Promise<void>;
  /** Also deletes the documents generated for the intervention. */
  deleteIntervention(id: string): Promise<void>;

  listTemplates(): Promise<Template[]>;
  saveTemplate(template: Template): Promise<void>;
  deleteTemplate(id: string): Promise<void>;

  listDocuments(interventionId: string): Promise<GeneratedDocument[]>;
  saveDocument(document: GeneratedDocument): Promise<void>;
  deleteDocument(id: string): Promise<void>;
}
