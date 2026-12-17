import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Clock } from '../../core/clock.service';
import { DashboardStore } from '../../core/dashboard.store';
import { ago } from '../../core/format';
import { StatusBadge } from '../../shared/status-badge';

const RECENT_LIMIT = 40;

@Component({
  selector: 'app-finished-list',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, StatusBadge],
  template: `
    <section aria-label="Recently finished">
      <header>
        <h2>
          Recently finished <span class="count mono">{{ items().length }}</span>
        </h2>
        <a routerLink="/results">See all {{ explored() }} results</a>
      </header>
      <ul>
        @for (e of items(); track e.stop_id) {
          <li>
            <a class="row" [routerLink]="['/stops', e.stop_id]">
              <span class="thumb">
                @if (e.cover_url) {
                  <img [src]="e.cover_url" alt="" loading="lazy" />
                }
              </span>
              <span class="who">
                <span class="name">{{ e.name }}</span>
                <span class="meta muted">
                  <span class="mono">{{ e.stop_id }}</span>
                  {{ e.photos }} photos
                  @if (e.seconds !== null) {
                    {{ dur(e.seconds) }}
                  }
                  {{ when(e.finished_at) }}
                </span>
              </span>
              <app-status-badge [status]="e.status" />
            </a>
          </li>
        } @empty {
          <li class="empty muted">Nothing finished yet.</li>
        }
      </ul>
    </section>
  `,
  styles: `
    :host {
      display: block;
      min-height: 0;
    }
    section {
      display: flex;
      flex-direction: column;
      height: 100%;
      border: 1px solid var(--line);
      border-radius: var(--radius-lg);
      background: var(--surface);
      overflow: hidden;
    }
    header {
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      padding: 8px 12px;
      border-bottom: 1px solid var(--line);
    }
    h2 {
      font-size: 14px;
    }
    .count {
      margin-left: 4px;
      color: var(--ink-3);
      font-weight: 400;
    }
    ul {
      flex: 1;
      overflow-y: auto;
    }
    .empty {
      padding: 12px;
    }
    .row {
      display: flex;
      align-items: center;
      gap: 10px;
      padding: 5px 12px;
      color: inherit;
      text-decoration: none;
      border-bottom: 1px solid var(--line);
      content-visibility: auto;
      contain-intrinsic-size: auto 52px;

      &:hover {
        background: var(--surface-2);
      }
    }
    .thumb {
      flex: none;
      width: 56px;
      height: 42px;
      border-radius: 4px;
      overflow: hidden;
      background: var(--surface-3);

      img {
        width: 100%;
        height: 100%;
        object-fit: cover;
      }
    }
    .who {
      flex: 1;
      min-width: 0;
      display: flex;
      flex-direction: column;
    }
    .name {
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .meta {
      font-size: 12px;
      display: flex;
      gap: 8px;
      white-space: nowrap;
      overflow: hidden;
    }
  `,
})
export class FinishedList {
  private readonly store = inject(DashboardStore);
  private readonly clock = inject(Clock);
  protected readonly items = computed(() => this.store.explorations().slice(0, RECENT_LIMIT));
  protected readonly explored = computed(() => this.store.state()?.counts.explored ?? this.store.explorations().length);
  protected dur(seconds: number): string {
    return seconds < 90 ? `${Math.round(seconds)} s` : `${Math.round(seconds / 60)} min`;
  }

  protected when(iso: string | null): string {
    return ago(iso, this.clock.now());
  }
}
