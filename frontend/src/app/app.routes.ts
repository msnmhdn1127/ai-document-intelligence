import { Routes } from '@angular/router';

export const routes: Routes = [
  {
    path: '',
    loadComponent: () => import('./pages/overview').then((m) => m.Overview),
    title: 'Overview',
  },
  {
    path: 'documents',
    loadComponent: () => import('./pages/documents').then((m) => m.Documents),
    title: 'Documents',
  },
  {
    path: 'documents/:id',
    loadComponent: () => import('./pages/document-detail').then((m) => m.DocumentDetail),
    title: 'Document',
  },
  {
    path: 'review',
    loadComponent: () => import('./pages/review-queue').then((m) => m.ReviewQueue),
    title: 'Review',
  },
  {
    path: 'batches',
    loadComponent: () => import('./pages/batches').then((m) => m.Batches),
    title: 'Batches',
  },
  { path: '**', redirectTo: '' },
];
