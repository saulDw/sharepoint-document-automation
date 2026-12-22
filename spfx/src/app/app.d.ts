/** Matches `src/embed.tsx` and `SharePointConnection` in the main project. */
export interface ISharePointConnection {
  webUrl: string;
  send(request: {
    method: 'GET' | 'POST';
    url: string;
    headers: Record<string, string>;
    body?: string | ArrayBuffer;
  }): Promise<{
    ok: boolean;
    status: number;
    headers: { get(name: string): string | null };
    json(): Promise<unknown>;
    text(): Promise<string>;
    arrayBuffer(): Promise<ArrayBuffer>;
  }>;
}

export function mount(host: HTMLElement, connection: ISharePointConnection): () => void;
