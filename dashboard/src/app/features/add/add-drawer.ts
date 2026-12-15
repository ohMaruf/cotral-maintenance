import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { toObservable, toSignal } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { LucideFileUp, LucideLoaderCircle, LucidePlus, LucideX } from '@lucide/angular';
import { catchError, debounceTime, distinctUntilChanged, of, switchMap } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { AddReport, StopHit } from '../../core/api.types';
import { DashboardStore } from '../../core/dashboard.store';
import { parseIdPreview } from '../../core/format';
import { UiService } from '../../core/ui.service';

interface ReportGroup {
  key: keyof AddReport;
  label: string;
  tone: string;
}

const GROUPS: ReportGroup[] = [
  { key: 'queued', label: 'Queued', tone: 'queued' },
  { key: 'already_queued', label: 'Already queued', tone: '' },
  { key: 'explored', label: 'Already explored, not queued', tone: 'not_found' },
  { key: 'unknown', label: 'Unknown stop ids', tone: 'error' },
  { key: 'not_ingested', label: 'Not ingested, no start position', tone: 'error' },
];

@Component({
  selector: 'app-add-drawer',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, LucideFileUp, LucideLoaderCircle, LucidePlus, LucideX],
  host: { '(document:keydown.escape)': 'close()' },
  templateUrl: './add-drawer.html',
  styleUrl: './add-drawer.scss',
})
export class AddDrawer {
  private readonly api = inject(ApiService);
  private readonly store = inject(DashboardStore);
  protected readonly ui = inject(UiService);
  private readonly textarea = viewChild<ElementRef<HTMLTextAreaElement>>('area');

  protected readonly text = signal('');
  protected readonly again = signal(false);
  protected readonly busy = signal(false);
  protected readonly dragging = signal(false);
  protected readonly report = signal<AddReport | null>(null);
  protected readonly query = signal('');
  protected readonly groups = GROUPS;
  protected readonly names = computed(() => {
    const known = new Map<string, string>();
    for (const e of this.store.explorations()) known.set(e.stop_id, e.name);
    for (const q of this.store.queue()) known.set(q.stop_id, q.name);
    for (const h of this.hits()) known.set(h.stop_id, h.name);
    return known;
  });

  protected readonly preview = computed(() => parseIdPreview(this.text()));
  protected readonly hits = toSignal(
    toObservable(this.query).pipe(
      debounceTime(200),
      distinctUntilChanged(),
      switchMap((q) =>
        q.trim().length < 2
          ? of([] as StopHit[])
          : this.api.searchStops(q.trim()).pipe(catchError(() => of([] as StopHit[]))),
      ),
    ),
    { initialValue: [] as StopHit[] },
  );

  constructor() {
    effect(() => {
      if (this.ui.addOpen()) queueMicrotask(() => this.textarea()?.nativeElement.focus());
    });
  }

  protected nameOf(id: string): string {
    return this.names().get(id) ?? '';
  }

  protected close(): void {
    this.ui.closeAdd();
  }

  protected addHit(hit: StopHit): void {
    if (this.preview().ids.includes(hit.stop_id)) return;
    const current = this.text();
    this.text.set(
      current && !current.endsWith('\n')
        ? `${current}\n${hit.stop_id}`
        : `${current}${hit.stop_id}`,
    );
  }

  protected async pickFile(event: Event): Promise<void> {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (file) await this.readFile(file);
    input.value = '';
  }

  protected async onDrop(event: DragEvent): Promise<void> {
    event.preventDefault();
    this.dragging.set(false);
    const file = event.dataTransfer?.files[0];
    if (file) await this.readFile(file);
  }

  protected onDragOver(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(true);
  }

  private async readFile(file: File): Promise<void> {
    const content = await file.text();
    const current = this.text();
    this.text.set(current ? `${current.replace(/\n+$/, '')}\n${content}` : content);
  }

  protected async submit(): Promise<void> {
    if (this.busy() || this.text().trim() === '') return;
    this.busy.set(true);
    const report = await this.store.add(this.text(), this.again());
    this.busy.set(false);
    if (report) {
      this.report.set(report);
      this.text.set('');
    }
  }

  protected more(): void {
    this.report.set(null);
    queueMicrotask(() => this.textarea()?.nativeElement.focus());
  }

  protected total(report: AddReport): number {
    return GROUPS.reduce((n, g) => n + report[g.key].length, 0);
  }
}
