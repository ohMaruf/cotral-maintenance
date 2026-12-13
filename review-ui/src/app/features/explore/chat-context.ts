import { BudgetUnit } from '../../core/api/api.types';

export interface ChatMessageContext {
  photoUrls: ReadonlyMap<number, string>;
  budgetMax: number;
  budgetUnit: BudgetUnit;
  author: string;
}
