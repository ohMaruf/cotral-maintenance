import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import {
  LucideAccessibility,
  LucideArmchair,
  LucideGrid2x2,
  LucideLampFloor,
  LucideUmbrella,
} from '@lucide/angular';
import { StopScore } from '../../core/api.types';
import { levelTone } from '../../core/outcome-text';
import { ScoreInfo } from '../../shared/score-info';

type PartState = 'rated' | 'missing' | 'unrated' | 'present';

interface Part {
  key: string;
  label: string;
  state: PartState;
  grade: number;
  binary?: boolean;
  word: string;
  tone: 'bad' | 'mid' | 'good' | 'none';
}

const LAMP = 'Street lamp';

@Component({
  selector: 'app-condition-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    ScoreInfo,
    LucideAccessibility,
    LucideArmchair,
    LucideGrid2x2,
    LucideLampFloor,
    LucideUmbrella,
  ],
  templateUrl: './condition-card.html',
  styleUrl: './condition-card.scss',
})
export class ConditionCard {
  readonly score = input.required<StopScore>();

  protected readonly tone = computed(() => levelTone(this.score().level));

  protected readonly parts = computed<Part[]>(() => {
    const s = this.score();
    const rows: Part[] = s.elements.map((e) => {
      if (e.absent)
        return {
          key: e.key,
          label: e.label,
          state: 'missing',
          grade: 0,
          word: 'Missing',
          tone: 'bad',
        };
      if (e.points === null || e.level === null)
        return {
          key: e.key,
          label: e.label,
          state: 'unrated',
          grade: 0,
          word: 'Not rated',
          tone: 'none',
        };
      return {
        key: e.key,
        label: e.label,
        state: 'rated',
        grade: Math.round(e.points / 25),
        word: e.level,
        tone: levelTone(e.level),
      };
    });
    const lampMissing = s.missing.includes(LAMP);
    rows.push({
      key: 'lamp',
      label: LAMP,
      state: lampMissing ? 'missing' : 'present',
      grade: 0,
      word: lampMissing ? 'Missing' : 'Present',
      tone: lampMissing ? 'bad' : 'good',
      binary: true,
    });
    return rows;
  });

  protected readonly basis = computed(() => {
    const parts = this.parts();
    const unrated = parts.filter((p) => p.state === 'unrated');
    const counted = parts.length - unrated.length;
    const base = `Average of ${counted} parts`;
    if (unrated.length === 0) return base;
    const names = unrated.map((p) => p.label.toLowerCase()).join(' and ');
    return `${base}, ${names} not rated`;
  });
}
