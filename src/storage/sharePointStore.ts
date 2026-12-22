import { documentFileName, safeName } from '../documents/fileName';
import { createIntervention, nextReference } from '../domain/interventions';
import { STATUS_LABELS, type GeneratedDocument, type Intervention, type Status, type Template } from '../domain/types';
import { sampleTemplates } from './samples';
import { ConflictError, StoreError, type Store } from './store';

export interface SharePointRequest {
  method: 'GET' | 'POST';
  url: string;
  headers: Record<string, string>;
  body?: string | ArrayBuffer;
}

export type SharePointResponse = Pick<Response, 'ok' | 'status' | 'json' | 'text' | 'arrayBuffer'> & {
  headers: Pick<Headers, 'get'>;
};

export interface SharePointConnection {
  /** Address of the site, such as https://contoso.sharepoint.com/sites/service */
  webUrl: string;
  /** Sends a request as the signed-in user, using OData version 3. */
  send(request: SharePointRequest): Promise<SharePointResponse>;
}

interface FieldSpec {
  name: string;
  xml: string;
  inView?: boolean;
}

interface ListSpec {
  title: string;
  path: string;
  template: 100 | 101;
  description: string;
  fields: FieldSpec[];
}

const field = (name: string, label: string, attributes: string, inView = true): FieldSpec => ({
  name,
  xml: `<Field Name="${name}" StaticName="${name}" DisplayName="${label}" ${attributes} />`,
  inView,
});

/**
 * `Gegevens` holds the full record as JSON, so fields can be added to the
 * schema without changing the list. The other columns are copies that make
 * the list readable in SharePoint; the app never reads them back.
 */
const LISTS = {
  interventions: {
    title: 'Interventies',
    path: 'Lists/Interventies',
    template: 100,
    description: 'Wordt beheerd door de app Interventies. Wijzig de gegevens in de app, niet hier.',
    fields: [
      field('Omschrijving', 'Omschrijving', 'Type="Text" MaxLength="255"'),
      field('Klant', 'Klant', 'Type="Text" MaxLength="255"'),
      field('InterventieDatum', 'Datum', 'Type="DateTime" Format="DateOnly"'),
      field('InterventieStatus', 'Status', 'Type="Text" MaxLength="255"'),
      field('Gegevens', 'Gegevens', 'Type="Note" NumLines="6" RichText="FALSE"', false),
    ],
  },
  templates: {
    title: 'Interventietemplates',
    path: 'Interventietemplates',
    template: 101,
    description: 'Word-bestanden met placeholders voor de app Interventies.',
    fields: [],
  },
  documents: {
    title: 'Interventiedocumenten',
    path: 'Interventiedocumenten',
    template: 101,
    description: 'Documenten die met de app Interventies gemaakt zijn.',
    fields: [field('InterventieId', 'Interventie-id', 'Type="Number" Decimals="0" Indexed="TRUE"', false)],
  },
} satisfies Record<string, ListSpec>;

const ALL_LISTS: ListSpec[] = Object.values(LISTS);

/** Plain text columns in a list hold at most this many characters. */
const MAX_NOTE = 63_000;

interface Item {
  Id: number;
  Title: string | null;
  Gegevens: string | null;
  Created: string;
  Modified: string;
  'odata.etag'?: string;
}

interface DocumentItem {
  Id: number;
  FileLeafRef: string;
  FileRef: string;
  Created: string;
  InterventieId: number;
}

interface FileInfo {
  Name: string;
  UniqueId: string;
  TimeLastModified: string;
  ServerRelativeUrl: string;
}

interface Page<T> {
  value: T[];
  'odata.nextLink'?: string;
}

class HttpError extends StoreError {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** Quotes a value for use inside a REST address. */
const quote = (value: string) => `'${encodeURIComponent(value.replace(/'/g, "''"))}'`;

class Client {
  readonly origin: string;
  readonly webPath: string;

  constructor(private readonly connection: SharePointConnection) {
    const url = new URL(connection.webUrl);
    this.origin = url.origin;
    this.webPath = decodeURIComponent(url.pathname).replace(/\/$/, '');
  }

  path(relative: string): string {
    return `${this.webPath}/${relative}`;
  }

  list(spec: ListSpec): string {
    return `web/GetList(${quote(this.path(spec.path))})`;
  }

  folder(path: string): string {
    return `web/GetFolderByServerRelativePath(decodedurl=${quote(path)})`;
  }

  /** Address that opens a Word file in the browser instead of downloading it. */
  openUrl(serverPath: string): string {
    return `${this.origin}${serverPath.split('/').map(encodeURIComponent).join('/')}?web=1`;
  }

  async send(
    method: 'GET' | 'POST',
    api: string,
    options: { body?: object | ArrayBuffer; headers?: Record<string, string> } = {},
  ): Promise<SharePointResponse> {
    const { body } = options;
    const request: SharePointRequest = {
      method,
      url: api.startsWith('https://') ? api : `${this.origin}${this.webPath}/_api/${api}`,
      headers: {
        Accept: 'application/json;odata=minimalmetadata',
        ...(body && {
          'Content-Type':
            body instanceof ArrayBuffer ? 'application/octet-stream' : 'application/json;odata=nometadata',
        }),
        ...options.headers,
      },
      body: body instanceof ArrayBuffer ? body : body && JSON.stringify(body),
    };

    for (let attempt = 1; ; attempt += 1) {
      let response: SharePointResponse;
      try {
        response = await this.connection.send(request);
      } catch {
        throw new StoreError('SharePoint is niet bereikbaar. Controleer je internetverbinding.');
      }
      if (response.ok) return response;
      // SharePoint asks clients to slow down; the request was not carried out.
      if ((response.status === 429 || response.status === 503) && attempt < 4) {
        const seconds = Math.min(Number(response.headers.get('Retry-After')) || 2 * attempt, 30);
        await new Promise((resolve) => setTimeout(resolve, seconds * 1000));
        continue;
      }
      throw await this.toError(response);
    }
  }

  private async toError(response: SharePointResponse): Promise<StoreError> {
    const detail = await response.text().catch(() => '');
    console.error(`SharePoint ${response.status}`, detail);
    switch (response.status) {
      case 401:
        return new HttpError('Je bent niet meer aangemeld. Herlaad de pagina.', 401);
      case 403:
        return new HttpError('Je hebt op deze site geen rechten om dit te doen. Vraag ze aan de site-eigenaar.', 403);
      case 404:
        return new HttpError('Dit bestaat niet meer in SharePoint.', 404);
      case 412:
        return new ConflictError('Een collega heeft dit intussen gewijzigd.');
      case 423:
        return new HttpError('Dit bestand is in gebruik. Sluit het in Word en probeer opnieuw.', 423);
      default:
        return new HttpError(`SharePoint gaf een fout (code ${response.status}). Probeer het opnieuw.`, response.status);
    }
  }

  async get<T>(api: string): Promise<T> {
    return (await (await this.send('GET', api)).json()) as T;
  }

  async getAll<T>(api: string): Promise<T[]> {
    const result: T[] = [];
    for (let next: string | undefined = api; next; ) {
      const page: Page<T> = await this.get<Page<T>>(next);
      result.push(...page.value);
      next = page['odata.nextLink'];
    }
    return result;
  }

  /** Changes only the given columns; fails with ConflictError on another etag. */
  async merge(api: string, body: object, etag = '*'): Promise<void> {
    await this.send('POST', api, { body, headers: { 'X-HTTP-Method': 'MERGE', 'If-Match': etag } });
  }

  async addFile(folder: string, name: string, data: ArrayBuffer, overwrite: boolean): Promise<FileInfo> {
    const api = `${this.folder(folder)}/Files/AddUsingPath(decodedurl=${quote(name)},overwrite=${overwrite})`;
    return (await (await this.send('POST', api, { body: data })).json()) as FileInfo;
  }

  async download(fileId: string): Promise<ArrayBuffer> {
    return (await this.send('GET', `web/GetFileById(${quote(fileId)})/$value`)).arrayBuffer();
  }
}

async function missingParts(client: Client): Promise<{ spec: ListSpec; exists: boolean; fields: FieldSpec[] }[]> {
  const lists = await client.getAll<{ RootFolder: { ServerRelativeUrl: string } }>(
    'web/lists?$select=Id,RootFolder/ServerRelativeUrl&$expand=RootFolder&$top=5000',
  );
  const paths = new Set(lists.map((list) => list.RootFolder.ServerRelativeUrl.toLowerCase()));
  const parts = await Promise.all(
    ALL_LISTS.map(async (spec) => {
      const exists = paths.has(client.path(spec.path).toLowerCase());
      if (!exists || spec.fields.length === 0) return { spec, exists, fields: exists ? [] : spec.fields };
      const present = await client.getAll<{ InternalName: string }>(`${client.list(spec)}/fields?$select=InternalName`);
      const names = new Set(present.map((f) => f.InternalName));
      return { spec, exists, fields: spec.fields.filter((f) => !names.has(f.name)) };
    }),
  );
  return parts.filter((part) => !part.exists || part.fields.length > 0);
}

/** Whether the site has every list, library and column the app needs. */
export async function isSiteReady(connection: SharePointConnection): Promise<boolean> {
  return (await missingParts(new Client(connection))).length === 0;
}

/** Creates what is missing. Safe to run again after a partial failure. */
export async function setUpSite(connection: SharePointConnection): Promise<void> {
  const client = new Client(connection);
  // One at a time: SharePoint rejects simultaneous schema changes.
  for (const { spec, exists, fields } of await missingParts(client)) {
    if (!exists) {
      await client.send('POST', 'web/lists', {
        body: {
          Title: spec.title,
          Description: spec.description,
          BaseTemplate: spec.template,
          EnableVersioning: true,
        },
      });
    }
    for (const { xml, inView } of fields) {
      // 8 keeps our internal name, 16 also shows the column in the default view.
      const Options = inView ? 24 : 8;
      await client.send('POST', `${client.list(spec)}/fields/CreateFieldAsXml`, {
        body: { parameters: { SchemaXml: xml, Options } },
      });
    }
    if (!exists && spec === LISTS.templates) {
      for (const { name, data } of sampleTemplates()) {
        await client.addFile(client.path(spec.path), `${name}.docx`, data, false);
      }
    }
  }
  if ((await missingParts(client)).length > 0) {
    throw new StoreError('Niet alle lijsten konden aangemaakt worden. Mogelijk bestaat er al een lijst met dezelfde naam.');
  }
}

function toIntervention(item: Item): Intervention {
  let content: Partial<Pick<Intervention, 'status' | 'values' | 'tables'>> = {};
  try {
    content = JSON.parse(item.Gegevens ?? '{}') as typeof content;
  } catch {
    throw new StoreError(
      `De gegevens van "${item.Title ?? item.Id}" zijn beschadigd. Zet een oudere versie terug via de versiegeschiedenis in de lijst Interventies.`,
    );
  }
  const status: Status = content.status && content.status in STATUS_LABELS ? content.status : 'open';
  return {
    id: String(item.Id),
    status,
    values: content.values ?? { referentie: item.Title ?? '' },
    tables: content.tables ?? {},
    createdAt: item.Created,
    updatedAt: item.Modified,
    version: item['odata.etag'],
  };
}

function toColumns({ status, values, tables }: Intervention): object {
  const Gegevens = JSON.stringify({ status, values, tables });
  if (Gegevens.length > MAX_NOTE) {
    throw new StoreError('Deze interventie bevat te veel tekst voor SharePoint. Kort een van de lange velden in.');
  }
  const short = (value = '') => value.slice(0, 255);
  return {
    Title: short(values.referentie),
    Omschrijving: short(values.titel),
    Klant: short(values.klant),
    InterventieStatus: STATUS_LABELS[status],
    // Noon UTC is the same calendar day in nearly every time zone.
    InterventieDatum: /^\d{4}-\d{2}-\d{2}$/.test(values.datum ?? '') ? `${values.datum}T12:00:00Z` : null,
    Gegevens,
  };
}

export function createSharePointStore(connection: SharePointConnection): Store {
  const client = new Client(connection);
  const items = client.list(LISTS.interventions);
  const documents = client.list(LISTS.documents);
  const itemFields = '$select=Id,Title,Gegevens,Created,Modified';
  const templateCache = new Map<string, Template>();

  const itemPath = (id: string) => `${items}/items(${Number(id)})`;
  const readItem = async (id: string) => toIntervention(await client.get<Item>(`${itemPath(id)}?${itemFields}`));
  const listItems = async (): Promise<Intervention[]> => {
    const rows = await client.getAll<Item>(`${items}/items?${itemFields}&$orderby=Id desc&$top=1000`);
    return rows.flatMap((row) => {
      try {
        return [toIntervention(row)];
      } catch (error) {
        // One damaged record must not hide all others.
        console.error(error);
        return [{ ...toIntervention({ ...row, Gegevens: null }) }];
      }
    });
  };

  const toDocument = (item: DocumentItem): GeneratedDocument => ({
    id: String(item.Id),
    interventionId: String(item.InterventieId),
    fileName: item.FileLeafRef,
    createdAt: item.Created,
    url: client.openUrl(item.FileRef),
  });
  const listDocuments = async (id: string) =>
    (
      await client.getAll<DocumentItem>(
        `${documents}/items?$select=Id,FileLeafRef,FileRef,Created,InterventieId&$filter=InterventieId eq ${Number(id)}&$top=1000`,
      )
    )
      .sort((a, b) => b.Id - a.Id)
      .map(toDocument);

  /** Moves to the SharePoint recycle bin; already gone counts as done. */
  const recycle = async (api: string) => {
    try {
      await client.send('POST', `${api}/recycle()`);
    } catch (error) {
      if (!(error instanceof HttpError && error.status === 404)) throw error;
    }
  };

  const fileNames = async (folder: string) =>
    (await client.getAll<{ Name: string }>(`${client.folder(folder)}/Files?$select=Name&$top=5000`)).map((f) => f.Name);

  const ensureFolder = async (path: string) => {
    try {
      if ((await client.get<{ Exists: boolean }>(`${client.folder(path)}?$select=Exists`)).Exists) return;
    } catch (error) {
      if (!(error instanceof HttpError && error.status === 404)) throw error;
    }
    await client.send('POST', `web/folders/AddUsingPath(decodedurl=${quote(path)})`);
  };

  return {
    kind: 'sharepoint',
    saveDelay: 1500,

    listInterventions: listItems,
    async getIntervention(id) {
      try {
        return await readItem(id);
      } catch (error) {
        if (error instanceof HttpError && error.status === 404) return undefined;
        throw error;
      }
    },
    async createIntervention() {
      const draft = createIntervention(await listItems());
      const response = await client.send('POST', `${items}/items`, { body: toColumns(draft) });
      const { Id } = (await response.json()) as Item;
      let created = await readItem(String(Id));
      // A colleague may have taken the same number at the same moment. The
      // record that was created first keeps it.
      const all = await listItems();
      const taken = all.some((other) => Number(other.id) < Id && other.values.referentie === created.values.referentie);
      if (taken) {
        const referentie = nextReference(all, new Date().getFullYear());
        created = await this.saveIntervention({ ...created, values: { ...created.values, referentie } });
      }
      return created;
    },
    async saveIntervention(item) {
      try {
        await client.merge(itemPath(item.id), toColumns(item), item.version);
      } catch (error) {
        if (error instanceof HttpError && error.status === 404) {
          throw new StoreError('Deze interventie is intussen verwijderd. Ze staat nog in de prullenbak van SharePoint.');
        }
        throw error;
      }
      return readItem(item.id);
    },
    async deleteIntervention(id) {
      for (const document of await listDocuments(id)) await recycle(`${documents}/items(${Number(document.id)})`);
      await recycle(itemPath(id));
    },

    async listTemplates() {
      const files = await client.getAll<FileInfo>(
        `${client.folder(client.path(LISTS.templates.path))}/Files?$select=Name,UniqueId,TimeLastModified,ServerRelativeUrl&$top=5000`,
      );
      const templates = await Promise.all(
        files
          .filter((file) => /\.docx$/i.test(file.Name) && !file.Name.startsWith('~$'))
          .map(async (file): Promise<Template> => {
            const cached = templateCache.get(file.UniqueId);
            const template: Template = {
              id: file.UniqueId,
              name: file.Name.replace(/\.docx$/i, ''),
              updatedAt: file.TimeLastModified,
              url: client.openUrl(file.ServerRelativeUrl),
              data: cached?.updatedAt === file.TimeLastModified ? cached.data : await client.download(file.UniqueId),
            };
            templateCache.set(file.UniqueId, template);
            return template;
          }),
      );
      return templates.sort((a, b) => a.name.localeCompare(b.name, 'nl'));
    },
    async saveTemplate(name, data) {
      const file = await client.addFile(client.path(LISTS.templates.path), `${name}.docx`, data, true);
      templateCache.delete(file.UniqueId);
    },
    deleteTemplate: (id) => recycle(`web/GetFileById(${quote(id)})`),

    listDocuments,
    async addDocument({ interventionId, reference, templateName, data }) {
      const folder = client.path(`${LISTS.documents.path}/${safeName(reference) || `Interventie ${interventionId}`}`);
      await ensureFolder(folder);
      for (let attempt = 1; ; attempt += 1) {
        const name = documentFileName(reference, templateName, await fileNames(folder));
        let file: FileInfo;
        try {
          file = await client.addFile(folder, name, data, false);
        } catch (error) {
          // Someone else may have taken this name a moment ago.
          if (attempt < 3 && (await fileNames(folder)).includes(name)) continue;
          throw error;
        }
        const listItem = `web/GetFileById(${quote(file.UniqueId)})/ListItemAllFields`;
        try {
          await client.merge(listItem, { InterventieId: Number(interventionId) });
        } catch (error) {
          // Without this link the app would not show the document.
          await recycle(`web/GetFileById(${quote(file.UniqueId)})`).catch(() => undefined);
          throw error;
        }
        return toDocument(await client.get<DocumentItem>(`${listItem}?$select=Id,FileLeafRef,FileRef,Created,InterventieId`));
      }
    },
    async readDocument(id) {
      return (await client.send('GET', `${documents}/items(${Number(id)})/File/$value`)).arrayBuffer();
    },
    deleteDocument: (id) => recycle(`${documents}/items(${Number(id)})`),
  };
}
