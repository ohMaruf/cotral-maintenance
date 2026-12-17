import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { StopScore } from '../../core/api.types';
import { levelTone } from '../../core/outcome-text';
import { ScoreInfo } from '../../shared/score-info';

interface Part {
  key: string;
  label: string;
  missing: boolean;
  fill: number;
  word: string;
  tone: 'bad' | 'mid' | 'good';
}

const LAMP = 'Street lamp';

@Component({
  selector: 'app-condition-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ScoreInfo],
  templateUrl: './condition-card.html',
  styleUrl: './condition-card.scss',
})
export class ConditionCard {
  readonly score = input.required<StopScore>();

  protected readonly tone = computed(() => levelTone(this.score().level));

  protected readonly parts = computed<Part[]>(() => {
    const s = this.score();
    const parts: Part[] = [];
    for (const e of s.elements) {
      if (e.absent) parts.push(missingPart(e.key, e.label));
      else if (e.points !== null && e.level !== null) {
        const grade = Math.round(e.points / 25);
        parts.push({
          key: e.key,
          label: e.label,
          missing: false,
          fill: e.points / 100,
          word: `${e.level} · ${grade} of 4`,
          tone: levelTone(e.level),
        });
      }
    }
    parts.push(
      s.missing.includes(LAMP)
        ? missingPart('lamp', LAMP)
        : { key: 'lamp', label: LAMP, missing: false, fill: 1, word: 'Present', tone: 'good' },
    );
    return parts;
  });

  protected readonly worth = computed(() => Math.round(100 / this.parts().length));

  protected readonly unrated = computed(() => {
    const names = this.score()
      .elements.filter((e) => !e.absent && (e.points === null || e.level === null))
      .map((e) => e.label);
    if (names.length === 0) return null;
    return names.length === 1
      ? `${names[0]} was not rated, so it does not count.`
      : `${names.join(' and ')} were not rated, so they do not count.`;
  });
}

function missingPart(key: string, label: string): Part {
  return { key, label, missing: true, fill: 0, word: 'Missing', tone: 'bad' };
}
