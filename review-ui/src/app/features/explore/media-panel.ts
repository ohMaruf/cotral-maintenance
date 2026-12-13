import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  input,
  output,
  untracked,
  viewChildren,
} from '@angular/core';
import { MediaItem } from './explore-view';

export interface StripPhoto {
  index: number;
  url: string;
  caption: string;
  later: boolean;
  inFocus: boolean;
}

@Component({
  selector: 'app-media-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './media-panel.html',
  styleUrl: './media-panel.scss',
})
export class MediaPanel {
  readonly items = input.required<MediaItem[]>();
  readonly selected = input<MediaItem | null>(null);
  readonly strip = input.required<StripPhoto[]>();
  readonly inherited = input(false);

  readonly choose = output<string>();
  readonly stripPick = output<number>();
  readonly open = output<MediaItem>();

  private readonly thumbEls = viewChildren<ElementRef<HTMLElement>>('thumb');
  protected readonly selectedPhoto = computed(() => this.selected()?.photo ?? null);

  constructor() {
    effect(() => {
      const index = this.selectedPhoto();
      const el = untracked(() => this.thumbEls()).find(
        (t) => t.nativeElement.dataset['photo'] === String(index),
      );
      el?.nativeElement.scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
    });
  }
}
