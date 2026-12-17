import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    pathMatch: 'full',
    loadComponent: () => import('./features/console/console-page').then((m) => m.ConsolePage),
    title: 'Console',
  },
  {
    path: 'results',
    loadComponent: () => import('./features/results/results-page').then((m) => m.ResultsPage),
    title: 'Results',
  },
  {
    path: 'stops/:id',
    loadComponent: () => import('./features/stop/stop-page').then((m) => m.StopPage),
  },
  { path: '**', redirectTo: '' },
];
