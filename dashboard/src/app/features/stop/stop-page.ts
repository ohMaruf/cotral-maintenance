import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  computed,
  effect,
  inject,
  input,
  signal,
} from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { RouterLink } from '@angular/router';
import {
  LucideArrowLeft,
  LucideChevronRight,
  LucideEye,
  LucideLoaderCircle,
  LucideMapPin,
  LucideRotateCw,
} from '@lucide/angular';
import { ApiService, errorMessage } from '../../core/api.service';
import { ElementScore, Photo, StopDetail } from '../../core/api.types';
import { Clock } from '../../core/clock.service';
import { DashboardStore } from '../../core/dashboard.store';
import { elapsed, meters, haversine } from '../../core/format';
import {
  elementPhrase,
  levelTone,
  monthYear,
  outcomeWords,
  proofCaption,
} from '../../core/outcome-text';
import { ToastService } from '../../core/toast.service';
import { UiService } from '../../core/ui.service';
import { StatusBadge } from '../../shared/status-badge';
import { PhotoViewer } from './photo-viewer';
import { Timeline } from './timeline';

import { AmenityIcons } from '../../shared/amenity-icons';
import { ScoreInfo } from '../../shared/score-info';
@Component({
  selector: 'app-stop-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    DecimalPipe,
    RouterLink,
    StatusBadge,
    AmenityIcons,
    ScoreInfo,
    PhotoViewer,
    Timeline,
    LucideArrowLeft,
    LucideChevronRight,
    LucideEye,
    LucideLoaderCircle,
    LucideMapPin,
    LucideRotateCw,
  ],
  host: { '(keydown.escape)': "cancelStep.set('idle')" },
  templateUrl: './stop-page.html',
  styleUrl: './stop-page.scss',
})
export class StopPage {
  private readonly api = inject(ApiService);
  private readonly toasts = inject(ToastService);
  private readonly clock = inject(Clock);
  private readonly ui = inject(UiService);
  protected readonly store = inject(DashboardStore);

  readonly id = input.required<string>();

  protected readonly back =
    (history.state as { back?: { queryParams: Record<string, string> } } | null)?.back ?? null;

  protected readonly detail = signal<StopDetail | null>(null);
  protected readonly notFound = signal(false);
  protected readonly viewing = signal<number | null>(null);
  protected readonly cancelStep = signal<'idle' | 'choose' | 'confirm'>('idle');
  protected readonly requeue = signal(false);
  protected readonly busy = signal(false);
  protected readonly techOpen = signal(false);
  protected readonly copied = signal(false);

  protected grade(points: number | null): number {
    return points === null ? 0 : Math.round(points / 25);
  }

  protected copy(text: string): void {
    void navigator.clipboard?.writeText(text).then(() => {
      this.copied.set(true);
      setTimeout(() => this.copied.set(false), 1500);
    });
  }

  private loadedId: string | null = null;
  private inFlight = false;
  private dirty = false;

  protected readonly photos = computed<Photo[]>(() => this.detail()?.photos ?? []);
  protected readonly running = computed(() => this.detail()?.queue?.state === 'running');
  protected readonly cancelling = computed(() => this.detail()?.queue?.cancelling === true);
  protected readonly queueState = computed(() => this.detail()?.queue?.state ?? null);
  protected readonly time = computed(() => {
    const d = this.detail();
    return d?.live && d.queue ? elapsed(d.queue.started_at, this.clock.now()) : null;
  });
  protected readonly offset = computed(() => {
    const d = this.detail();
    const o = d?.outcome;
    if (!d || !o || o.lat === null || o.lon === null) return null;
    return meters(haversine(d.gtfs_lat, d.gtfs_lon, o.lat, o.lon));
  });
  protected readonly canRetry = computed(() => {
    const s = this.queueState();
    return this.store.controllable() && (s === 'failed' || s === 'cancelled');
  });
  protected readonly canReexplore = computed(() => {
    const d = this.detail();
    return this.store.controllable() && !!d && d.result !== null && d.queue === null;
  });
  protected readonly stopPhotoList = computed(() => [
    ...this.photos().filter((p) => p.stop_photo),
    ...this.photos().filter((p) => p.sky_photo),
  ]);
  protected readonly caption = proofCaption;
  protected readonly words = computed(() => {
    const d = this.detail();
    const o = d?.outcome;
    return outcomeWords(
      o?.status ?? null,
      o?.reason ?? null,
      o?.evidence ?? null,
      d?.live ?? false,
    );
  });
  protected readonly scanDate = computed(() =>
    monthYear(this.detail()?.summary?.scan_date ?? null),
  );
  protected readonly tone = levelTone;
  protected readonly phrase = (e: ElementScore): string => elementPhrase(e);

  constructor() {
    effect(() => {
      const id = this.id();
      if (id !== this.loadedId) {
        this.loadedId = id;
        this.detail.set(null);
        this.notFound.set(false);
        this.viewing.set(null);
        this.cancelStep.set('idle');
        this.fetch();
      }
    });
    effect(() => this.ui.viewerOpen.set(this.viewing() !== null));
    const sub = this.store.stopChanged.subscribe((changed) => {
      if (changed === this.id() || changed === '*') this.fetch();
    });
    inject(DestroyRef).onDestroy(() => {
      sub.unsubscribe();
      this.ui.viewerOpen.set(false);
    });
  }

  private fetch(): void {
    if (this.inFlight) {
      this.dirty = true;
      return;
    }
    this.inFlight = true;
    const requested = this.id();
    this.api.stop(requested).subscribe({
      next: (detail) => {
        this.inFlight = false;
        if (requested === this.id()) {
          if (this.detail() === null) this.techOpen.set(detail.live || !detail.outcome);
          this.detail.set(detail);
        }
        this.again();
      },
      error: (error) => {
        this.inFlight = false;
        if (error?.status === 404) this.notFound.set(true);
        else this.toasts.error(errorMessage(error));
        this.again();
      },
    });
  }

  private again(): void {
    if (this.dirty) {
      this.dirty = false;
      this.fetch();
    }
  }

  protected startSource(source: 'osm' | 'places' | 'gtfs'): string {
    return { osm: 'OpenStreetMap', places: 'Google Places', gtfs: 'the timetable position' }[
      source
    ];
  }

  protected open(index: number): void {
    if (this.photos().some((p) => p.index === index)) this.viewing.set(index);
  }

  protected async confirmCancel(): Promise<void> {
    this.busy.set(true);
    await this.store.cancel(this.id(), this.requeue());
    this.busy.set(false);
    this.cancelStep.set('idle');
    this.fetch();
  }

  protected async retry(): Promise<void> {
    this.busy.set(true);
    await this.store.retry([this.id()]);
    this.busy.set(false);
    this.fetch();
  }

  protected async reexplore(): Promise<void> {
    this.busy.set(true);
    const report = await this.store.add(this.id(), true);
    this.busy.set(false);
    if (report?.queued.length) this.toasts.info('Queued for another exploration');
    this.fetch();
  }
}
