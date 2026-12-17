import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import {
  LucideArrowDown,
  LucideArrowLeft,
  LucideArrowUp,
  LucideFileSpreadsheet,
  LucideLoaderCircle,
  LucideSearch,
  LucideArmchair,
  LucideLampFloor,
  LucideUmbrella,
} from '@lucide/angular';
import { ApiService, errorMessage } from '../../core/api.service';
import { ResultRow } from '../../core/api.types';
import { DashboardStore } from '../../core/dashboard.store';
import { ExportService } from '../../core/export.service';
import { meters, minutes } from '../../core/format';
import { levelTone } from '../../core/outcome-text';
import {
  DEFAULT_VIEW,
  AMENITIES,
  ResultsView,
  amenityLabel,
  amenityState,
  SortKey,
  STATUSES,
  filterResults,
  isFiltered,
  nextSort,
  resultsStats,
  sortResults,
  statusWords,
  viewFromQuery,
  viewToQuery,
} from '../../core/results-view';
import { Stat, StatCards } from '../../shared/stat-cards';

@Component({
  selector: 'app-results-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    RouterLink,
    StatCards,
    LucideArmchair,
    LucideArrowDown,
    LucideArrowLeft,
    LucideArrowUp,
    LucideFileSpreadsheet,
    LucideLampFloor,
    LucideLoaderCircle,
    LucideSearch,
    LucideUmbrella,
  ],
  templateUrl: './results-page.html',
  styleUrl: './results-page.scss',
})
export class ResultsPage {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly store = inject(DashboardStore);
  protected readonly exporter = inject(ExportService);

  protected readonly rows = signal<ResultRow[] | null>(null);
  protected readonly error = signal<string | null>(null);
  protected readonly statuses = STATUSES;
  protected readonly statusWords = statusWords;
  protected readonly meters = meters;
  protected readonly tone = levelTone;

  private readonly query = toSignal(this.route.queryParamMap, {
    initialValue: this.route.snapshot.queryParamMap,
  });
  protected readonly view = computed(() => viewFromQuery((k) => this.query().get(k)));
  protected readonly filtered = computed(() => isFiltered(this.view()));
  protected readonly shown = computed(() => {
    const rows = this.rows();
    return rows ? sortResults(filterResults(rows, this.view()), this.view()) : [];
  });
  protected readonly stats = computed<Stat[]>(() => {
    const s = resultsStats(this.rows() ?? []);
    const queued = this.store.state()?.counts.queued ?? 0;
    return [
      { label: 'Found', value: String(s.found), tone: 'found' },
      { label: 'Not found', value: String(s.notFound) },
      { label: 'In queue', value: String(queued) },
      {
        label: 'Average search time',
        value: s.averageSeconds === null ? 'None yet' : minutes(s.averageSeconds),
      },
    ];
  });

  constructor() {
    this.load();
  }

  protected load(): void {
    this.error.set(null);
    this.api.results().subscribe({
      next: (rows) => this.rows.set(rows),
      error: (e) => this.error.set(errorMessage(e)),
    });
  }

  protected update(change: Partial<ResultsView>): void {
    void this.router.navigate([], {
      queryParams: viewToQuery({ ...this.view(), ...change }),
      replaceUrl: true,
    });
  }

  protected readonly amenities = AMENITIES;
  protected readonly amenityState = amenityState;
  protected readonly amenityLabel = amenityLabel;

  protected setMissing(value: string): void {
    this.update({ missing: AMENITIES.find((a) => a.key === value)?.key ?? null });
  }

  protected setStatus(value: string): void {
    this.update({ status: STATUSES.find((s) => s === value) ?? null });
  }

  protected sortBy(key: SortKey): void {
    this.update(nextSort(this.view(), key));
  }

  protected clear(): void {
    this.update({ ...DEFAULT_VIEW, sort: this.view().sort, dir: this.view().dir });
  }

  protected ariaSort(key: SortKey): 'ascending' | 'descending' | 'none' {
    const v = this.view();
    return v.sort !== key ? 'none' : v.dir === 'asc' ? 'ascending' : 'descending';
  }

  protected open(row: ResultRow): void {
    void this.router.navigate(['/stops', row.stop_id], {
      state: { back: { queryParams: viewToQuery(this.view()) } },
    });
  }

  protected backState(): object {
    return { back: { queryParams: viewToQuery(this.view()) } };
  }

  protected date(iso: string | null): string {
    return iso
      ? new Date(iso).toLocaleDateString('en-GB', {
          day: 'numeric',
          month: 'short',
          year: 'numeric',
        })
      : '';
  }
}
