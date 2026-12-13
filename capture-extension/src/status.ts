export interface Status {
  connected: boolean;
  current: string | null;
  done: number;
  last_error: string | null;
}
