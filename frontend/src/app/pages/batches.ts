import { Component, DestroyRef, inject, signal } from '@angular/core';
import { CurrencyPipe, DatePipe, PercentPipe } from '@angular/common';
import { RouterLink } from '@angular/router';
import { interval } from 'rxjs';
import { Api, Batch } from '../api';

@Component({
  selector: 'app-batches',
  imports: [CurrencyPipe, DatePipe, PercentPipe, RouterLink],
  template: `
    <h1>Batches</h1>
    <section class="card">
      <table>
        <thead>
          <tr>
            <th>Name</th>
            <th>Strategy</th>
            <th class="num">Documents</th>
            <th>Progress</th>
            <th>Status</th>
            <th class="num">Cost</th>
            <th>Created</th>
            <th>Export</th>
          </tr>
        </thead>
        <tbody>
          @for (b of batches(); track b.id) {
            <tr>
              <td>
                <a [routerLink]="['/documents']" [queryParams]="{ batch: b.id }">{{ b.name }}</a>
              </td>
              <td>{{ b.strategy ?? 'default' }}</td>
              <td class="num">{{ b.document_count }}</td>
              <td>
                <span class="meter"
                  ><span class="track"
                    ><span class="fill" [style.width.%]="b.progress * 100"></span
                  ></span>
                  <span class="num">{{ b.progress | percent: '1.0-0' }}</span></span
                >
              </td>
              <td class="small">
                @for (s of entries(b.status_counts); track s[0]) {
                  <div>{{ s[0].replace('_', ' ') }}: {{ s[1] }}</div>
                }
              </td>
              <td class="num">{{ b.total_cost_usd | currency: 'USD' : 'symbol' : '1.2-4' }}</td>
              <td>{{ b.created_at | date: 'short' }}</td>
              <td class="row tight">
                <a class="button" [href]="api.exportUrl('xlsx', { batchId: b.id })">Excel</a>
                <a class="button" [href]="api.exportUrl('csv', { batchId: b.id })">CSV</a>
              </td>
            </tr>
          } @empty {
            <tr>
              <td colspan="8" class="muted">
                No batches. Upload several files on the Overview page.
              </td>
            </tr>
          }
        </tbody>
      </table>
    </section>
  `,
})
export class Batches {
  protected api = inject(Api);
  protected readonly batches = signal<Batch[]>([]);
  protected entries = (o: Record<string, number>) => Object.entries(o);

  constructor() {
    this.load();
    const sub = interval(4000).subscribe(() => {
      if (this.batches().some((b) => !b.finished)) this.load();
    });
    inject(DestroyRef).onDestroy(() => sub.unsubscribe());
  }

  load() {
    this.api.batches().subscribe((b) => this.batches.set(b));
  }
}
