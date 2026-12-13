import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  afterRenderEffect,
  computed,
  input,
  output,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { LucideArrowDown } from '@lucide/angular';
import { ChatMessageContext } from './chat-context';
import { ChatItem } from './explore-chat';
import { ChatMessage, ThumbPick } from './chat-message';

export interface ScrollRequest {
  seq: number;
  nonce: number;
}

const BOTTOM_SLACK_PX = 48;

@Component({
  selector: 'app-chat-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ChatMessage, LucideArrowDown],
  templateUrl: './chat-panel.html',
  styleUrl: './chat-panel.scss',
})
export class ChatPanel {
  readonly runKey = input.required<string>();
  readonly items = input.required<ChatItem[]>();
  readonly context = input.required<ChatMessageContext>();
  readonly focusedSeq = input<number | null>(null);
  readonly live = input(false);
  readonly followLatest = input(false);
  readonly scrollRequest = input<ScrollRequest | null>(null);

  readonly activate = output<number>();
  readonly pick = output<ThumbPick>();
  readonly hover = output<number[] | null>();
  readonly follow = output<void>();

  private readonly scroller = viewChild.required<ElementRef<HTMLElement>>('scroller');
  protected readonly stuck = signal(false);
  protected readonly unseen = signal(0);
  protected readonly count = computed(() => this.items().filter((i) => i.kind !== 'helper').length);

  private lastKey: string | null = null;
  private lastCount = 0;
  private lastNonce = -1;

  constructor() {
    afterRenderEffect(() => {
      const key = this.runKey();
      const count = this.items().length;
      const request = this.scrollRequest();
      untracked(() => this.sync(key, count, request));
    });
  }

  private sync(key: string, count: number, request: ScrollRequest | null): void {
    const el = this.scroller().nativeElement;
    if (key !== this.lastKey) {
      this.lastKey = key;
      this.lastCount = count;
      this.lastNonce = -1;
      this.unseen.set(0);
      const bottom = this.live() && this.followLatest();
      this.stuck.set(bottom);
      el.scrollTop = bottom ? el.scrollHeight : 0;
    } else if (count !== this.lastCount) {
      const added = count - this.lastCount;
      this.lastCount = count;
      if (added > 0) {
        if (this.stuck()) el.scrollTop = el.scrollHeight;
        else this.unseen.update((n) => n + added);
      }
    }
    if (request && request.nonce !== this.lastNonce) {
      this.lastNonce = request.nonce;
      el.querySelector(`[data-seq="${request.seq}"]`)?.scrollIntoView({ block: 'center' });
    }
  }

  protected onScroll(): void {
    const el = this.scroller().nativeElement;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < BOTTOM_SLACK_PX;
    this.stuck.set(atBottom);
    if (atBottom) this.unseen.set(0);
  }

  protected toBottom(): void {
    const el = this.scroller().nativeElement;
    el.scrollTo({ top: el.scrollHeight });
    this.stuck.set(true);
    this.unseen.set(0);
  }
}
