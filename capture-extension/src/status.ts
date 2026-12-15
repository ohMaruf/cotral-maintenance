export interface Status {
  connected: boolean;
  busy: number;
  done: number;
  last_error: string | null;
}
