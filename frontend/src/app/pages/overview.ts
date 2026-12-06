import { Component, computed, inject, signal } from '@angular/core';
import { CurrencyPipe, DecimalPipe, PercentPipe } from '@angular/common';
import { Router } from '@angular/router';
import { Api, Stats, Strategy } from '../api';
import { BarList, StatTile } from '../shared/ui';

@Component({
  selector: 'app-overview',
  imports: [StatTile, BarList, CurrencyPipe, DecimalPipe, PercentPipe],
  template: `
    <h1>Overview</h1>

    <section class="card upload" (dragover)="$event.preventDefault()" (drop)="onDrop($event)">
      <div>
        <strong>Upload documents</strong>
        <p class="muted">PDF, scanned PDF or images. Several files create a batch.</p>
      </div>
      <div class="row">
        <label
          >Extraction
          <select [value]="strategy()" (change)="strategy.set($any($event.target).value)">
            <option value="hybrid">Hybrid (text + images)</option>
            <option value="ocr">OCR text only</option>
            <option value="multimodal">Images only (multimodal)</option>
          </select>
        </label>
        <label class="button primary">
          Choose files
          <input type="file" multiple hidden accept=".pdf,image/*" (change)="onPick($event)" />
        </label>
      </div>
      @if (uploadMessage()) {
        <p class="muted">{{ uploadMessage() }}</p>
      }
    </section>

    @if (stats(); as s) {
      <section class="tiles">
        <app-stat label="Documents" [value]="s.documents" />
        <app-stat label="Waiting for review" [value]="s.review_queue" hint="fields" />
        <app-stat
          label="Mean confidence"
          [value]="s.avg_confidence === null ? null : (s.avg_confidence | percent: '1.0-0')"
        />
        <app-stat
          label="Hallucination rate"
          [value]="s.hallucination_rate === null ? null : (s.hallucination_rate | percent: '1.1-1')"
          hint="values not found in the document"
        />
        <app-stat
          label="Cost per document"
          [value]="
            s.avg_cost_per_document_usd === null
              ? null
              : (s.avg_cost_per_document_usd | currency: 'USD' : 'symbol' : '1.3-3')
          "
          [hint]="'total ' + (s.total_cost_usd | currency: 'USD' : 'symbol' : '1.2-2')"
        />
        <app-stat
          label="Latency per document"
          [value]="
            s.avg_latency_ms === null ? null : (s.avg_latency_ms / 1000 | number: '1.1-1') + ' s'
          "
        />
      </section>

      <section class="grid2">
        <div class="card"><app-bars title="Documents by status" [data]="statusBars()" /></div>
        <div class="card"><app-bars title="Documents by type" [data]="typeBars()" /></div>
      </section>

      <section class="card">
        <h2>Extraction strategies</h2>
        <table>
          <thead>
            <tr>
              <th>Strategy</th>
              <th class="num">Runs</th>
              <th class="num">Mean confidence</th>
              <th class="num">Cost / doc</th>
              <th class="num">Latency / doc</th>
            </tr>
          </thead>
          <tbody>
            @for (r of s.by_strategy; track r.strategy) {
              <tr>
                <td>{{ r.strategy }}</td>
                <td class="num">{{ r.extractions }}</td>
                <td class="num">{{ r.avg_confidence | percent: '1.0-0' }}</td>
                <td class="num">{{ r.avg_cost_usd | currency: 'USD' : 'symbol' : '1.4-4' }}</td>
                <td class="num">{{ (r.avg_latency_ms ?? 0) / 1000 | number: '1.1-1' }} s</td>
              </tr>
            } @empty {
              <tr>
                <td colspan="5" class="muted">No extractions yet</td>
              </tr>
            }
          </tbody>
        </table>
      </section>
    }
  `,
})
export class Overview {
  private api = inject(Api);
  private router = inject(Router);
  protected readonly stats = signal<Stats | null>(null);
  protected readonly strategy = signal<Strategy>('hybrid');
  protected readonly uploadMessage = signal('');

  protected readonly statusBars = computed(() =>
    Object.entries(this.stats()?.by_status ?? {}).map(([label, value]) => ({
      label: label.replace('_', ' '),
      value,
    })),
  );
  protected readonly typeBars = computed(() =>
    Object.entries(this.stats()?.by_doc_type ?? {}).map(([label, value]) => ({
      label: label.replace('_', ' '),
      value,
    })),
  );

  constructor() {
    this.api.stats().subscribe((s) => this.stats.set(s));
  }

  protected onPick(event: Event) {
    const input = event.target as HTMLInputElement;
    this.upload(Array.from(input.files ?? []));
    input.value = '';
  }

  protected onDrop(event: DragEvent) {
    event.preventDefault();
    this.upload(Array.from(event.dataTransfer?.files ?? []));
  }

  private upload(files: File[]) {
    if (!files.length) return;
    this.uploadMessage.set(`Uploading ${files.length} file(s)…`);
    const fail = (e: { error?: { detail?: string } }) =>
      this.uploadMessage.set(`Upload failed: ${e.error?.detail ?? 'unknown error'}`);
    if (files.length === 1) {
      this.api.upload(files[0], this.strategy()).subscribe({
        next: (d) => this.router.navigate(['/documents', d.id]),
        error: fail,
      });
    } else {
      const name = `Upload ${new Date().toLocaleString()}`;
      this.api.uploadBatch(files, name, this.strategy()).subscribe({
        next: () => this.router.navigate(['/batches']),
        error: fail,
      });
    }
  }
}
