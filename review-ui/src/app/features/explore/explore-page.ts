import { rxResource } from '@angular/core/rxjs-interop';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { Router } from '@angular/router';
import { ApiError, toApiError } from '../../core/api/api-error';
import { ApiService } from '../../core/api/api.service';
import { ShortcutService } from '../../core/services/shortcut.service';
import { toViewerPhoto, versionLabel } from '../../shared/lib/explore-format';
import { StateMessage } from '../../shared/state-message/state-message';
import { PhotoViewerService } from '../photo-viewer/photo-viewer.service';
import { ChatMessageContext } from './chat-context';
import { ChatPanel, ScrollRequest } from './chat-panel';
import { ThumbPick } from './chat-message';
import { buildChat } from './explore-chat';
import {
  EventStep,
  MediaItem,
  adjacentRun,
  currentEvent,
  eventMedia,
  eventOfPhoto,
  groupRuns,
  mediaFor,
  orderedEvents,
  parseSeq,
  photoCaption,
  stepPhotoSeq,
  stepSeq,
  visibleRuns,
} from './explore-view';
import { MapPanel } from './map-panel';
import { MediaPanel, StripPhoto } from './media-panel';
import { RunHeader } from './run-header';
import { RunPicker } from './run-picker';

const POLL_MS = 3000;
const WIDTH_KEY = 'explore.chatWidth';
const WIDTH_MIN = 320;
const WIDTH_MAX = 760;
const WIDTH_DEFAULT = 420;
const WIDTH_STEP = 24;

function loadWidth(): number {
  try {
    const n = Number(localStorage.getItem(WIDTH_KEY));
    return n >= WIDTH_MIN && n <= WIDTH_MAX ? n : WIDTH_DEFAULT;
  } catch {
    return WIDTH_DEFAULT;
  }
}

function saveWidth(width: number): void {
  try {
    localStorage.setItem(WIDTH_KEY, String(width));
  } catch {
    return;
  }
}

@Component({
  selector: 'app-explore-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ChatPanel, MapPanel, MediaPanel, RunHeader, RunPicker, StateMessage],
  templateUrl: './explore-page.html',
  styleUrl: './explore-page.scss',
})
export class ExplorePage {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  private readonly viewer = inject(PhotoViewerService);

  readonly runId = input<string | undefined>();
  readonly event = input<string | undefined>();
  readonly harness = input<string | undefined>();

  protected readonly runs = rxResource({ stream: () => this.api.explorations() });
  protected readonly run = rxResource({
    params: () => this.runId(),
    stream: ({ params }) => this.api.exploration(params),
  });

  protected readonly runsError = computed<ApiError | null>(() =>
    this.runs.error() ? toApiError(this.runs.error()) : null,
  );
  protected readonly runError = computed<ApiError | null>(() =>
    this.run.error() ? toApiError(this.run.error()) : null,
  );
  protected readonly allRuns = computed(() => this.runs.value() ?? []);
  protected readonly runList = computed(() => visibleRuns(this.allRuns(), this.harness() || null));
  protected readonly versionOptions = computed(() => {
    const groups = groupRuns(this.allRuns());
    const options = groups.map((g) => ({
      version: g.version,
      label: versionLabel(g.version),
      runs: g.runs.length,
    }));
    const wanted = this.harness();
    return wanted && !groups.some((g) => g.version === wanted)
      ? [...options, { version: wanted, label: versionLabel(wanted), runs: 0 }]
      : options;
  });
  protected readonly loadedRun = computed(() => (this.run.hasValue() ? this.run.value() : null));

  protected readonly events = computed(() => {
    const run = this.loadedRun();
    return run ? orderedEvents(run) : [];
  });
  protected readonly live = computed(() => this.loadedRun()?.live === true);
  protected readonly following = computed(() => this.live() && parseSeq(this.event()) === null);
  protected readonly current = computed(() =>
    currentEvent(this.events(), parseSeq(this.event()), this.live()),
  );
  protected readonly photosUsed = computed(() => this.current()?.photos_used ?? 0);

  protected readonly chat = computed(() => {
    const run = this.loadedRun();
    return run ? buildChat(run) : [];
  });
  protected readonly context = computed<ChatMessageContext>(() => {
    const run = this.loadedRun();
    return {
      photoUrls: new Map((run?.photo_list ?? []).map((p) => [p.index, p.url])),
      budgetMax: run?.budget_max ?? 0,
      budgetUnit: run?.budget_unit ?? 'images',
      author: run?.model ?? 'AI',
    };
  });

  private readonly selection = signal<{ seq: number; key: string } | null>(null);
  protected readonly hovered = signal<number[] | null>(null);
  protected readonly scrollRequest = signal<ScrollRequest | null>(null);
  protected readonly chatWidth = signal(loadWidth());

  protected readonly mediaItems = computed<MediaItem[]>(() => {
    const run = this.loadedRun();
    return run ? mediaFor(run, this.events(), this.current()) : [];
  });
  protected readonly inherited = computed(() => {
    const run = this.loadedRun();
    const current = this.current();
    return run && current
      ? eventMedia(run, current).length === 0 && this.mediaItems().length > 0
      : false;
  });
  protected readonly selectedMedia = computed<MediaItem | null>(() => {
    const items = this.mediaItems();
    const sel = this.selection();
    const wanted = sel && sel.seq === this.current()?.seq ? sel.key : null;
    return items.find((i) => i.key === wanted) ?? items[0] ?? null;
  });
  protected readonly highlight = computed(() => {
    const hovered = this.hovered();
    if (hovered) return hovered;
    const photo = this.selectedMedia()?.photo;
    return photo !== null && photo !== undefined ? [photo] : (this.current()?.photos ?? []);
  });
  protected readonly strip = computed<StripPhoto[]>(() => {
    const run = this.loadedRun();
    if (!run) return [];
    const inFocus = new Set(this.mediaItems().map((i) => i.photo));
    const used = this.photosUsed();
    return [...run.photo_list]
      .sort((a, b) => a.index - b.index)
      .map((p) => ({
        index: p.index,
        url: p.url,
        caption: photoCaption(p, run.photo_list),
        later: p.index > used,
        inFocus: inFocus.has(p.index),
      }));
  });

  private readonly body = viewChild<ElementRef<HTMLElement>>('body');
  private scrollNonce = 0;

  constructor() {
    inject(ShortcutService).listen({
      arrowleft: () => this.step('prev'),
      arrowright: () => this.step('next'),
      home: () => this.step('first'),
      end: () => this.step('last'),
      ',': () => this.stepPhoto('previous'),
      '.': () => this.stepPhoto('next'),
      '[': () => this.stepRun(-1),
      ']': () => this.stepRun(1),
    });

    effect(() => {
      const first = this.runList()[0];
      if (first && !this.runId()) {
        void this.router.navigate(['/explore', first.run_id], {
          ...this.harnessQuery(),
          replaceUrl: true,
        });
      }
    });

    effect(() => {
      const id = this.loadedRun()?.run_id;
      untracked(() => {
        const seq = parseSeq(this.event());
        this.hovered.set(null);
        this.scrollRequest.set(id && seq !== null ? this.nextRequest(seq) : null);
      });
    });

    effect((onCleanup) => {
      if (!this.polling()) return;
      const timer = setInterval(() => this.refresh(), POLL_MS);
      onCleanup(() => clearInterval(timer));
    });
  }

  private readonly polling = computed(() => this.live() || this.allRuns().some((r) => r.live));

  private nextRequest(seq: number): ScrollRequest {
    return { seq, nonce: ++this.scrollNonce };
  }

  private refresh(): void {
    this.runs.reload();
    if (this.live() || this.allRuns().some((r) => r.live && r.run_id === this.runId())) {
      this.run.reload();
    }
  }

  protected follow(): void {
    const id = this.runId();
    if (!id) return;
    void this.router.navigate(['/explore', id], {
      queryParams: { event: null, ...this.harnessParam() },
      replaceUrl: true,
    });
  }

  protected reloadRuns(): void {
    this.runs.reload();
  }

  protected reloadRun(): void {
    this.run.reload();
  }

  protected goTo(seq: number, scroll = true): void {
    const id = this.runId();
    if (!id) return;
    if (scroll) this.scrollRequest.set(this.nextRequest(seq));
    void this.router.navigate(['/explore', id], {
      queryParams: { event: seq, ...this.harnessParam() },
      replaceUrl: true,
    });
  }

  protected activate(seq: number): void {
    this.goTo(seq, false);
  }

  protected step(step: EventStep): void {
    const seq = stepSeq(this.events(), this.current(), step);
    if (seq !== null) this.goTo(seq);
  }

  protected stepPhoto(direction: 'next' | 'previous'): void {
    const seq = stepPhotoSeq(this.events(), this.current(), direction);
    if (seq !== null) this.goTo(seq);
  }

  protected stepRun(delta: 1 | -1): void {
    const target = adjacentRun(this.runList(), this.runId() ?? null, delta);
    if (!target) return;
    const extras = this.harnessQuery();
    void (extras.queryParams
      ? this.router.navigate(['/explore', target.run_id], extras)
      : this.router.navigate(['/explore', target.run_id]));
  }

  protected setHarness(version: string): void {
    const id = this.runId();
    void this.router.navigate(id ? ['/explore', id] : ['/explore'], {
      queryParams: { harness: version || null },
      queryParamsHandling: 'merge',
    });
  }

  private harnessParam(): { harness?: string } {
    const harness = this.harness();
    return harness ? { harness } : {};
  }

  private harnessQuery(): { queryParams?: { harness: string } } {
    const harness = this.harness();
    return harness ? { queryParams: { harness } } : {};
  }

  protected pickPhoto(index: number): void {
    const e = eventOfPhoto(this.events(), index);
    if (!e) return;
    this.selection.set({ seq: e.seq, key: `photo-${index}` });
    this.goTo(e.seq);
  }

  protected pickThumb(pick: ThumbPick): void {
    if (pick.seq === null) return;
    this.selection.set({ seq: pick.seq, key: pick.key });
    this.goTo(pick.seq, false);
  }

  protected choose(key: string): void {
    const seq = this.current()?.seq;
    if (seq !== undefined) this.selection.set({ seq, key });
  }

  protected openMedia(item: MediaItem): void {
    const run = this.loadedRun();
    if (!run) return;
    if (item.photo === null) {
      window.open(item.url, '_blank', 'noopener');
      return;
    }
    const i = run.photo_list.findIndex((p) => p.index === item.photo);
    void this.viewer.open(run.photo_list.map(toViewerPhoto), Math.max(0, i), run.name);
  }

  protected startResize(event: PointerEvent): void {
    const body = this.body()?.nativeElement;
    if (!body) return;
    const target = event.currentTarget as HTMLElement;
    target.setPointerCapture(event.pointerId);
    const move = (e: PointerEvent) => this.setWidth(body.getBoundingClientRect().right - e.clientX);
    const stop = () => {
      target.removeEventListener('pointermove', move);
      target.removeEventListener('pointerup', stop);
      target.removeEventListener('pointercancel', stop);
      saveWidth(this.chatWidth());
    };
    target.addEventListener('pointermove', move);
    target.addEventListener('pointerup', stop);
    target.addEventListener('pointercancel', stop);
  }

  protected resizeKey(event: KeyboardEvent): void {
    const delta =
      event.key === 'ArrowLeft' ? WIDTH_STEP : event.key === 'ArrowRight' ? -WIDTH_STEP : 0;
    if (delta === 0) return;
    event.preventDefault();
    event.stopPropagation();
    this.setWidth(this.chatWidth() + delta);
    saveWidth(this.chatWidth());
  }

  private setWidth(width: number): void {
    this.chatWidth.set(Math.round(Math.min(WIDTH_MAX, Math.max(WIDTH_MIN, width))));
  }
}
