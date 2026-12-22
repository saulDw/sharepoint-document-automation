import type { SharePointConnection, SharePointRequest, SharePointResponse } from '../src/storage/sharePointStore';

/**
 * An in-memory stand-in for the SharePoint REST calls the store makes. It
 * rejects any address it does not know, so a changed call fails loudly. It
 * reflects the documented behaviour; it does not replace a test on a real site.
 */
interface FakeFile { id: string; folder: string; name: string; data: ArrayBuffer; item: Row; modified: string }
type Row = Record<string, unknown> & { Id: number };
interface FakeList { path: string; title: string; library: boolean; fields: Set<string>; rows: Row[]; nextId: number }

export interface FakeSharePoint extends SharePointConnection {
  requests: SharePointRequest[];
  lists: Map<string, FakeList>;
  files: FakeFile[];
  recycled: string[];
  /** Runs before each request; return a response to replace the normal one. */
  intercept?: (request: SharePointRequest) => SharePointResponse | undefined | Promise<SharePointResponse | undefined>;
}

export const reply = (status: number, body?: unknown, headers: Record<string, string> = {}): SharePointResponse =>
  new Response(body === undefined ? null : body instanceof ArrayBuffer ? body : JSON.stringify(body), { status, headers });

export function createFakeSharePoint(webUrl = 'https://contoso.sharepoint.com/sites/service'): FakeSharePoint {
  const web = new URL(webUrl).pathname.replace(/\/$/, '');
  const lists = new Map<string, FakeList>();
  const folders = new Set<string>();
  let clock = Date.UTC(2026, 11, 22, 9);
  const now = () => new Date((clock += 1000)).toISOString().replace('.000', '');
  const etag = (row: Row) => `"guid,${row.version as number}"`;
  const unquote = (text: string) => decodeURIComponent(text).replace(/''/g, "'");
  const view = (row: Row) => ({ ...row, 'odata.etag': etag(row) });

  const fake: FakeSharePoint = {
    webUrl,
    requests: [],
    lists,
    files: [],
    recycled: [],
    async send(request) {
      fake.requests.push(request);
      const replaced = await fake.intercept?.(request);
      return replaced ?? handle(request);
    },
  };

  function addRow(list: FakeList, values: object): Row {
    for (const key of Object.keys(values)) {
      if (!list.fields.has(key)) throw new Error(`Column ${key} does not exist in ${list.title}`);
    }
    const at = now();
    const row: Row = { ...values, Id: list.nextId++, Created: at, Modified: at, version: 1 };
    list.rows.push(row);
    return row;
  }

  function mergeRow(list: FakeList, row: Row, request: SharePointRequest): SharePointResponse {
    const match = request.headers['If-Match'];
    if (match !== '*' && match !== etag(row)) return reply(412, {});
    const values = JSON.parse(request.body as string) as object;
    for (const key of Object.keys(values)) if (!list.fields.has(key)) return reply(400, { error: key });
    Object.assign(row, values, { Modified: now(), version: (row.version as number) + 1 });
    return reply(204);
  }

  const listOf = (path: string) => [...lists.values()].find((l) => path === l.path || path.startsWith(`${l.path}/`))!;
  const fileInfo = (f: FakeFile) => ({
    Name: f.name, UniqueId: f.id, TimeLastModified: f.modified, ServerRelativeUrl: `${f.folder}/${f.name}`,
  });
  const recycleFile = (file: FakeFile) => {
    fake.files.splice(fake.files.indexOf(file), 1);
    const list = listOf(file.folder);
    list.rows.splice(list.rows.indexOf(file.item), 1);
    fake.recycled.push(file.name);
    return reply(200, {});
  };

  function handle(request: SharePointRequest): SharePointResponse {
    const { method, url, body } = request;
    const merge = request.headers['X-HTTP-Method'] === 'MERGE';
    if (!url.startsWith(`${webUrl}/_api/`)) throw new Error(`Outside the site: ${url}`);
    const api = url.slice(`${webUrl}/_api/`.length);
    const [path, query = ''] = api.split('?');
    let m: RegExpExecArray | null;

    if (path === 'web/lists' && method === 'GET') {
      return reply(200, { value: [...lists.values()].map((l) => ({ RootFolder: { ServerRelativeUrl: l.path } })) });
    }
    if (path === 'web/lists') {
      const { Title, BaseTemplate } = JSON.parse(body as string) as { Title: string; BaseTemplate: number };
      const library = BaseTemplate === 101;
      const listPath = `${web}/${library ? '' : 'Lists/'}${Title}`;
      lists.set(listPath, { path: listPath, title: Title, library, fields: new Set(['Title']), rows: [], nextId: 1 });
      folders.add(listPath);
      return reply(201, {});
    }
    if ((m = /^web\/GetList\('(.+?)'\)\/(.+)$/.exec(path))) {
      const list = lists.get(unquote(m[1]));
      if (!list) return reply(404, {});
      const rest = m[2];
      if (rest === 'fields') return reply(200, { value: [...list.fields].map((InternalName) => ({ InternalName })) });
      if (rest === 'fields/CreateFieldAsXml') {
        const xml = (JSON.parse(body as string) as { parameters: { SchemaXml: string } }).parameters.SchemaXml;
        list.fields.add(/ Name="(.+?)"/.exec(xml)![1]);
        return reply(200, {});
      }
      if (rest === 'items' && method === 'POST') return reply(201, view(addRow(list, JSON.parse(body as string) as object)));
      if (rest === 'items') {
        // Pages of two rows, to exercise paging.
        const filter = /InterventieId eq (\d+)/.exec(query);
        const skip = Number(/skip=(\d+)/.exec(query)?.[1] ?? 0);
        const rows = list.rows.filter((r) => !filter || r.InterventieId === Number(filter[1]));
        if (query.includes('orderby=Id desc')) rows.sort((a, b) => b.Id - a.Id);
        const next = `${url.replace(/&skip=\d+/, '')}&skip=${skip + 2}`;
        return reply(200, { value: rows.slice(skip, skip + 2).map(view), ...(rows.length > skip + 2 && { 'odata.nextLink': next }) });
      }
      if ((m = /^items\((\d+)\)(\/.+)?$/.exec(rest))) {
        const row = list.rows.find((r) => r.Id === Number(m![1]));
        if (!row) return reply(404, {});
        if (m[2] === '/recycle()') {
          const file = fake.files.find((f) => f.item === row);
          if (file) return recycleFile(file);
          list.rows.splice(list.rows.indexOf(row), 1);
          fake.recycled.push(String(row.Title));
          return reply(200, {});
        }
        if (m[2] === '/File/$value') return reply(200, fake.files.find((f) => f.item === row)!.data);
        if (!m[2] && merge) return mergeRow(list, row, request);
        if (!m[2]) return reply(200, view(row));
      }
    }
    if ((m = /^web\/folders\/AddUsingPath\(decodedurl='(.+)'\)$/.exec(path)) && method === 'POST') {
      folders.add(unquote(m[1]));
      return reply(201, {});
    }
    if ((m = /^web\/GetFolderByServerRelativePath\(decodedurl='(.+?)'\)(?:\/(.+))?$/.exec(path))) {
      const folder = unquote(m[1]);
      if (!m[2]) return folders.has(folder) ? reply(200, { Exists: true }) : reply(404, {});
      if (!folders.has(folder)) return reply(404, {});
      const inFolder = fake.files.filter((f) => f.folder === folder);
      if (m[2] === 'Files') return reply(200, { value: inFolder.map(fileInfo) });
      const add = /^Files\/AddUsingPath\(decodedurl='(.+)',overwrite=(true|false)\)$/.exec(m[2]);
      if (add && body instanceof ArrayBuffer) {
        const name = unquote(add[1]);
        const existing = inFolder.find((f) => f.name.toLowerCase() === name.toLowerCase());
        if (existing && add[2] === 'false') return reply(400, { error: 'exists' });
        if (existing) return reply(200, fileInfo(Object.assign(existing, { data: body, modified: now() })));
        const item = addRow(listOf(folder), {});
        Object.assign(item, { FileLeafRef: name, FileRef: `${folder}/${name}` });
        const file: FakeFile = { id: `file-${fake.requests.length}`, folder, name, data: body, item, modified: now() };
        fake.files.push(file);
        return reply(200, fileInfo(file));
      }
    }
    if ((m = /^web\/GetFileById\('(.+?)'\)\/(.+)$/.exec(path))) {
      const file = fake.files.find((f) => f.id === m![1]);
      if (!file) return reply(404, {});
      if (m[2] === '$value') return reply(200, file.data);
      if (m[2] === 'recycle()') return recycleFile(file);
      if (m[2] === 'ListItemAllFields') return merge ? mergeRow(listOf(file.folder), file.item, request) : reply(200, view(file.item));
    }
    throw new Error(`Unknown request: ${method} ${api}`);
  }
  return fake;
}
