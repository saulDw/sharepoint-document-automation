export type Status = 'open' | 'busy' | 'done';

export const STATUS_LABELS: Record<Status, string> = {
  open: 'Open',
  busy: 'In uitvoering',
  done: 'Afgerond',
};

export type Row = Record<string, string>;

export interface Intervention {
  id: string;
  status: Status;
  /** Field key to raw value; dates are ISO (yyyy-mm-dd). */
  values: Record<string, string>;
  /** Table key to rows. */
  tables: Record<string, Row[]>;
  createdAt: string;
  updatedAt: string;
}

export interface Template {
  id: string;
  name: string;
  data: ArrayBuffer;
  updatedAt: string;
}

export interface GeneratedDocument {
  id: string;
  interventionId: string;
  fileName: string;
  data: ArrayBuffer;
  createdAt: string;
}
