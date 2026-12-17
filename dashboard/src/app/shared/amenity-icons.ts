import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { LucideArmchair, LucideLampFloor, LucideUmbrella } from '@lucide/angular';
import { AMENITIES, AmenityState, amenityLabel } from '../core/results-view';

@Component({
  selector: 'app-amenity-icons',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [LucideArmchair, LucideLampFloor, LucideUmbrella],
  template: `
    <ul class="amenities" [class.labelled]="labelled()">
      @for (a of items(); track a.key) {
        <li [class]="'amenity ' + a.state" [attr.title]="labelled() ? null : a.label">
          <span
            class="icon"
            role="img"
            [attr.aria-label]="labelled() ? null : a.label"
            [attr.aria-hidden]="labelled() ? 'true' : null"
          >
            @switch (a.key) {
              @case ('shelter') {
                <svg lucideUmbrella [size]="labelled() ? 20 : 16" aria-hidden="true"></svg>
              }
              @case ('seating') {
                <svg lucideArmchair [size]="labelled() ? 20 : 16" aria-hidden="true"></svg>
              }
              @case ('lamp') {
                <svg lucideLampFloor [size]="labelled() ? 20 : 16" aria-hidden="true"></svg>
              }
            }
          </span>
          @if (labelled()) {
            <span class="text">
              <span class="name">{{ a.name }}</span>
              <span class="word">{{ a.word }}</span>
            </span>
          }
        </li>
      }
    </ul>
  `,
  styles: `
    .amenities {
      display: inline-flex;
      gap: 6px;
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .amenities.labelled {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
    }
    .amenity {
      display: inline-flex;
      align-items: center;
      gap: 10px;
    }
    .labelled .amenity {
      padding: 8px 14px 8px 8px;
      border: 1px solid var(--line);
      border-radius: 10px;
      background: var(--surface-2);
    }
    .icon {
      position: relative;
      display: inline-grid;
      place-items: center;
      width: 24px;
      height: 24px;
      border-radius: 6px;
    }
    .labelled .icon {
      width: 34px;
      height: 34px;
      border-radius: 8px;
    }
    .text {
      display: grid;
      line-height: 1.25;
    }
    .name {
      font-weight: 600;
    }
    .word {
      font-size: 12px;
      color: var(--ink-3);
    }
    .present .icon {
      color: var(--ink-3);
      opacity: 0.6;
    }
    .labelled .present .icon {
      color: var(--found);
      opacity: 1;
      background: color-mix(in srgb, var(--found) 14%, transparent);
    }
    .missing .icon {
      color: var(--error);
      background: color-mix(in srgb, var(--error) 14%, transparent);
    }
    .missing .icon::after {
      content: '';
      position: absolute;
      left: 3px;
      right: 3px;
      top: 50%;
      height: 2px;
      border-radius: 1px;
      background: currentColor;
      transform: rotate(-45deg);
      box-shadow: 0 0 0 1.5px var(--surface);
    }
    .labelled .missing {
      border-color: color-mix(in srgb, var(--error) 45%, var(--line));
    }
    .labelled .missing .word {
      color: var(--error);
      font-weight: 600;
    }
    .unknown .icon {
      color: var(--ink-3);
      opacity: 0.4;
      outline: 1.5px dashed var(--line-strong);
      outline-offset: -2px;
    }
  `,
})
export class AmenityIcons {
  readonly missing = input.required<string[]>();
  readonly known = input(true);
  readonly labelled = input(false);
  protected readonly items = computed(() =>
    AMENITIES.map((a) => {
      const state: AmenityState = !this.known()
        ? 'unknown'
        : this.missing().includes(a.name)
          ? 'missing'
          : 'present';
      const word =
        state === 'missing' ? 'Missing' : state === 'present' ? 'Present' : 'Not known yet';
      return { ...a, state, word, label: amenityLabel(state, a) };
    }),
  );
}
