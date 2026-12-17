import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { StopScore } from '../../core/api.types';
import { levelTone } from '../../core/outcome-text';
import { ScoreInfo } from '../../shared/score-info';

interface Part {
  key: string;
  label: string;
  missing: boolean;
  grade: number;
  word: string;
  tone: 'bad' | 'mid' | 'good';
}

const LAMP = 'Street lamp';
const TOP_GRADE = 4;
const TOP_SCORE = 20;

@Component({
  selector: 'app-condition-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ScoreInfo],
  templateUrl: './condition-card.html',
  styleUrl: './condition-card.scss',
})
export class ConditionCard {
  readonly score = input.required<StopScore>();

  protected readonly topGrade = TOP_GRADE;
  protected readonly topScore = TOP_SCORE;

  protected readonly tone = computed(() => levelTone(this.score().level));

  protected readonly parts = computed<Part[]>(() => {
    const s = this.score();
    const parts: Part[] = [];
    for (const e of s.elements) {
      if (e.absent) parts.push(missingPart(e.key, e.label));
      else if (e.points !== null && e.level !== null)
        parts.push({
          key: e.key,
          label: e.label,
          missing: false,
          grade: e.points,
          word: e.level,
          tone: levelTone(e.level),
        });
    }
    parts.push(
      s.missing.includes(LAMP)
        ? missingPart('lamp', LAMP)
        : {
            key: 'lamp',
            label: LAMP,
            missing: false,
            grade: TOP_GRADE,
            word: 'Present',
            tone: 'good',
          },
    );
    return parts;
  });

  protected readonly unrated = computed(() => {
    const names = this.score()
      .elements.filter((e) => !e.absent && (e.points === null || e.level === null))
      .map((e) => e.label);
    if (names.length === 0) return null;
    return names.length === 1
      ? `${names[0]} was not rated, so the score comes from the other parts.`
      : `${names.join(' and ')} were not rated, so the score comes from the other parts.`;
  });
}

function missingPart(key: string, label: string): Part {
  return { key, label, missing: true, grade: 0, word: 'Missing', tone: 'bad' };
}
