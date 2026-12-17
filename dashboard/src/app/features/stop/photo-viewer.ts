import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  afterNextRender,
  computed,
  effect,
  inject,
  input,
  model,
  signal,
  output,
} from '@angular/core';
import { DOCUMENT, DecimalPipe } from '@angular/common';
import {
  LucideChevronLeft,
  LucideChevronRight,
  LucideLoaderCircle,
  LucideX,
} from '@lucide/angular';
import { Photo } from '../../core/api.types';

@Component({
  selector: 'app-photo-viewer',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DecimalPipe, LucideChevronLeft, LucideChevronRight, LucideLoaderCircle, LucideX],
  templateUrl: './photo-viewer.html',
  styleUrl: './photo-viewer.scss',
})
export class PhotoViewer {
  readonly photos = input.required<Photo[]>();
  readonly current = model.required<number>();
  readonly closed = output<void>();

  private readonly root = inject<ElementRef<HTMLElement>>(ElementRef);

  protected readonly position = computed(() =>
    this.photos().findIndex((p) => p.index === this.current()),
  );
  protected readonly photo = computed(() => this.photos()[this.position()] ?? null);
  protected readonly hasPrev = computed(() => this.position() > 0);
  protected readonly hasNext = computed(
    () => this.position() >= 0 && this.position() < this.photos().length - 1,
  );

  private readonly loaded = signal<string | null>(null);
  private readonly failed = signal<string | null>(null);
  protected readonly loading = computed(() => {
    const url = this.photo()?.url;
    return url !== undefined && this.loaded() !== url && this.failed() !== url;
  });
  protected readonly broken = computed(() => {
    const url = this.photo()?.url;
    return url !== undefined && this.failed() === url;
  });

  protected shown(event: Event, url: string): void {
    this.loaded.set(url);
    this.center(event);
  }

  protected missing(url: string): void {
    this.failed.set(url);
  }

  constructor() {
    const document = inject(DOCUMENT);
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      switch (event.key) {
        case 'ArrowLeft':
          this.step(-1);
          break;
        case 'ArrowRight':
          this.step(1);
          break;
        case 'Home':
          this.go(0);
          break;
        case 'End':
          this.go(this.photos().length - 1);
          break;
        case 'Escape':
          this.closed.emit();
          break;
        default:
          return;
      }
      event.preventDefault();
      event.stopPropagation();
    };
    document.addEventListener('keydown', onKey, true);
    inject(DestroyRef).onDestroy(() => document.removeEventListener('keydown', onKey, true));
    afterNextRender(() => this.root.nativeElement.querySelector<HTMLElement>('.viewer')?.focus());
    effect(() => {
      this.current();
      const active = this.root.nativeElement.querySelector<HTMLElement>('.film .on');
      active?.scrollIntoView?.({ block: 'nearest', inline: 'center' });
    });
  }

  protected center(event: Event): void {
    const scroller = (event.target as HTMLElement).parentElement;
    if (!scroller) return;
    scroller.scrollTop = (scroller.scrollHeight - scroller.clientHeight) / 2;
    scroller.scrollLeft = (scroller.scrollWidth - scroller.clientWidth) / 2;
  }

  step(delta: number): void {
    this.go(this.position() + delta);
  }

  protected go(position: number): void {
    const list = this.photos();
    const target = list[Math.max(0, Math.min(list.length - 1, position))];
    if (target) this.current.set(target.index);
  }
}
