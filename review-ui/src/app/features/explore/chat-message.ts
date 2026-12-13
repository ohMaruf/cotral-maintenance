import { ChangeDetectionStrategy, Component, computed, input, output, signal } from '@angular/core';
import { ChatItem, collapseText, formatClock } from './explore-chat';
import { ToolCallChip } from './tool-call-chip';
import { budgetLabel, prettyJson } from '../../shared/lib/explore-format';
import { ChatMessageContext } from './chat-context';
import { Badge } from '../../shared/badge/badge';
import { imageLabel } from './explore-view';

export interface ChatThumb {
  key: string;
  url: string;
  label: string;
}

export interface ThumbPick {
  seq: number | null;
  key: string;
}

@Component({
  selector: 'app-chat-message',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ToolCallChip, Badge],
  templateUrl: './chat-message.html',
  styleUrl: './chat-message.scss',
})
export class ChatMessage {
  readonly item = input.required<ChatItem>();
  readonly context = input.required<ChatMessageContext>();
  readonly focused = input(false);

  readonly activate = output<number>();
  readonly pick = output<ThumbPick>();
  readonly hover = output<number[] | null>();

  protected readonly expanded = signal(false);
  protected readonly rawOpen = signal(false);

  protected readonly clock = computed(() => formatClock(this.item().at));
  protected readonly budget = computed(() => {
    const used = this.item().budgetUsed;
    return used === null
      ? ''
      : budgetLabel(used, this.context().budgetMax, this.context().budgetUnit);
  });
  protected readonly collapsed = computed(() => collapseText(this.item().text));
  protected readonly shown = computed(() =>
    this.expanded() ? this.item().text : this.collapsed().head,
  );
  protected readonly outcomeIcon = computed(() => {
    const t = this.item().tone;
    return t === 'ok' ? 'found' : t === 'warn' ? 'missing' : t === 'bad' ? 'alert' : null;
  });
  protected readonly thumbs = computed<ChatThumb[]>(() => {
    const it = this.item();
    if (it.kind !== 'result' && it.kind !== 'outcome') return [];
    const urls = this.context().photoUrls;
    return [
      ...it.photos
        .filter((i) => urls.has(i))
        .map((i) => ({ key: `photo-${i}`, url: urls.get(i)!, label: `Photo ${i}` })),
      ...it.images.map((url) => ({ key: `image-${url}`, url, label: imageLabel(url) })),
    ];
  });
  protected readonly rawJson = computed(() => {
    const raw = this.item().raw;
    return this.rawOpen() && raw ? prettyJson(raw) : '';
  });

  protected select(): void {
    const seq = this.item().seq;
    if (seq !== null) this.activate.emit(seq);
  }

  protected enter(): void {
    this.hover.emit(this.item().photos);
  }

  protected leave(): void {
    this.hover.emit(null);
  }

  protected pickThumb(key: string): void {
    this.pick.emit({ seq: this.item().seq, key });
  }
}
