import { Component, DestroyRef, inject, signal } from '@angular/core';
import { DatePipe, PercentPipe } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { interval } from 'rxjs';
import { ACTIVE_STATUSES, Api, DocumentSummary } from '../api';
import { StatusBadge } from '../shared/ui';

@Component({
  selector: 'app-documents',
  imports: [RouterLink, StatusBadge, DatePipe, PercentPipe],
  template: `
    <div class="row between">
      <h1>Documents</h1>
      <div class="row">
        <select
          [value]="status()"
          (change)="status.set($any($event.target).value); load()"
          aria-label="Status"
        >
          <option value="">All statuses</option>
          <option value="needs_review">Needs review</option>
          <option value="completed">Completed</option>
          <option value="extracting">Extracting</option>
          <option value="failed">Failed</option>
        </select>
        <select
          [value]="docType()"
          (change)="docType.set($any($event.target).value); load()"
          aria-label="Type"
        >
          <option value="">All types</option>
          <option value="contract">Contracts</option>
          <option value="invoice">Invoices</option>
          <option value="insurance_form">Insurance forms</option>
          <option value="other">Other</option>
        </select>
        <a class="button" [href]="api.exportUrl('xlsx')">Export Excel</a>
        <a class="button" [href]="api.exportUrl('csv')">CSV</a>
        <a class="button" [href]="api.exportUrl('json')">JSON</a>
      </div>
    </div>
    <section class="card">
      <table>
        <thead>
          <tr>
            <th>File</th>
            <th>Type</th>
            <th>Status</th>
            <th class="num">Pages</th>
            <th>Source</th>
            <th>Uploaded</th>
          </tr>
        </thead>
        <tbody>
          @for (d of docs(); track d.id) {
            <tr>
              <td>
                <a [routerLink]="['/documents', d.id]">{{ d.filename }}</a>
              </td>
              <td>
                {{ d.doc_type ?? '–' }}
                @if (d.classification_confidence !== null) {
                  <span class="muted">({{ d.classification_confidence | percent: '1.0-0' }})</span>
                }
              </td>
              <td><app-status [value]="d.status" /></td>
              <td class="num">{{ d.page_count }}</td>
              <td>
                {{ d.is_scanned === null ? '–' : d.is_scanned ? 'Scanned (OCR)' : 'Digital' }}
              </td>
              <td>{{ d.created_at | date: 'short' }}</td>
            </tr>
          } @empty {
            <tr>
              <td colspan="6" class="muted">No documents</td>
            </tr>
          }
        </tbody>
      </table>
      <p class="muted">{{ total() }} document(s)</p>
    </section>
  `,
})
export class Documents {
  protected api = inject(Api);
  private route = inject(ActivatedRoute);
  protected readonly docs = signal<DocumentSummary[]>([]);
  protected readonly total = signal(0);
  protected readonly status = signal(this.route.snapshot.queryParamMap.get('status') ?? '');
  protected readonly docType = signal('');
  protected readonly batchId = signal(this.route.snapshot.queryParamMap.get('batch') ?? '');

  constructor() {
    this.load();
    // Refresh while anything is still processing.
    const sub = interval(4000).subscribe(() => {
      if (this.docs().some((d) => ACTIVE_STATUSES.includes(d.status))) this.load();
    });
    inject(DestroyRef).onDestroy(() => sub.unsubscribe());
  }

  load() {
    this.api
      .documents({ status: this.status(), doc_type: this.docType(), batch_id: this.batchId() })
      .subscribe((r) => {
        this.docs.set(r.items);
        this.total.set(r.total);
      });
  }
}
