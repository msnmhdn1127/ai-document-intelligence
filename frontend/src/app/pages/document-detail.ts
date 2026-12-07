import { Component, DestroyRef, computed, inject, input, signal } from '@angular/core';
import { CurrencyPipe, DecimalPipe, PercentPipe } from '@angular/common';
import { Router } from '@angular/router';
import { interval } from 'rxjs';
import {
  ACTIVE_STATUSES,
  Api,
  DocumentDetail as Doc,
  ExtractionDetail,
  ExtractionSummary,
  Field,
  ReviewAction,
  Strategy,
} from '../api';
import { Reviewer } from '../reviewer';
import { ConfidenceMeter, StatusBadge, humanize } from '../shared/ui';

interface Table {
  title: string | null;
  page: number | null;
  headers: string[];
  rows: (string | null)[][];
}

const GROUPS: { key: string; title: string }[] = [
  { key: 'field', title: 'Fields' },
  { key: 'line_item', title: 'Line items' },
  { key: 'clause', title: 'Clauses (CUAD categories)' },
  { key: 'key_value', title: 'Key facts' },
];

@Component({
  selector: 'app-document-detail',
  imports: [StatusBadge, ConfidenceMeter, PercentPipe, CurrencyPipe, DecimalPipe],
  template: `
    @if (doc(); as d) {
      <div class="row between">
        <div>
          <h1>{{ d.filename }}</h1>
          <div class="row">
            <app-status [value]="d.status" />
            <span class="muted"
              >{{ d.doc_type ?? 'unclassified' }} · {{ d.page_count }} page(s) ·
              {{ d.is_scanned ? 'scanned, OCR' : 'digital text' }}</span
            >
          </div>
          @if (d.error) {
            <p class="error">{{ d.error }}</p>
          }
        </div>
        <div class="row">
          <select
            [value]="strategy()"
            (change)="strategy.set($any($event.target).value)"
            aria-label="Strategy"
          >
            <option value="hybrid">Hybrid</option>
            <option value="ocr">OCR text</option>
            <option value="multimodal">Multimodal</option>
          </select>
          <button (click)="reextract()" [disabled]="busy()">Re-extract</button>
          @if (pendingCount()) {
            <button class="primary" (click)="acceptAll()" [disabled]="!reviewer.name()">
              Accept remaining {{ pendingCount() }}
            </button>
          }
          <a class="button" [href]="api.exportUrl('xlsx', { documentId: d.id })">Excel</a>
          <a class="button" [href]="api.exportUrl('json', { documentId: d.id })">JSON</a>
          <button class="danger" (click)="remove()">Delete</button>
        </div>
      </div>
      @if (!reviewer.name() && pendingCount()) {
        <p class="notice">Enter your name in the top bar to review fields.</p>
      }

      <div class="split">
        <section class="card viewer">
          <div class="row between">
            <div class="row">
              <button
                (click)="page.set(page() - 1)"
                [disabled]="page() <= 1"
                aria-label="Previous page"
              >
                ‹
              </button>
              <span>Page {{ page() }} / {{ d.page_count }}</span>
              <button
                (click)="page.set(page() + 1)"
                [disabled]="page() >= d.page_count"
                aria-label="Next page"
              >
                ›
              </button>
            </div>
            <div class="row">
              <label
                ><input
                  type="checkbox"
                  [checked]="showText()"
                  (change)="showText.set(!showText())"
                />
                Text</label
              >
              @if (currentPage(); as p) {
                <span class="muted"
                  >{{ p.text_source
                  }}{{
                    p.ocr_confidence !== null
                      ? ' · OCR ' + (p.ocr_confidence | percent: '1.0-0')
                      : ''
                  }}</span
                >
              }
            </div>
          </div>
          @if (evidence()) {
            <div class="evidence"><strong>Evidence:</strong> “{{ evidence() }}”</div>
          }
          @if (showText()) {
            <pre class="page-text">{{ currentPage()?.text }}</pre>
          } @else if (d.page_count) {
            <img [src]="api.pageImageUrl(d.id, page())" [alt]="'Page ' + page()" />
          }
        </section>

        <section class="fields">
          @if (extraction(); as e) {
            <div class="card meta">
              <div class="row between">
                <strong>{{ e.strategy }} · {{ e.model }}</strong>
                <span class="muted"
                  >{{ e.input_tokens | number }} in / {{ e.output_tokens | number }} out ·
                  {{ e.cost_usd | currency: 'USD' : 'symbol' : '1.4-4' }} ·
                  {{ e.latency_ms / 1000 | number: '1.1-1' }} s</span
                >
              </div>
              @if (e.classification; as c) {
                <p class="muted">
                  Classified as {{ c.doc_type }}{{ c.subtype ? ' (' + c.subtype + ')' : '' }},
                  {{ c.confidence | percent: '1.0-0' }}: {{ c.rationale }}
                </p>
              }
              @for (err of e.document_errors ?? []; track err) {
                <p class="error">⚠ {{ err }}</p>
              }
              @if (e.error) {
                <p class="error">{{ e.error }}</p>
              }
              @if (history().length > 1) {
                <label class="muted"
                  >Run
                  <select (change)="loadExtraction($any($event.target).value)">
                    @for (h of history(); track h.id) {
                      <option [value]="h.id" [selected]="h.id === e.id">
                        {{ h.strategy }} · {{ h.created_at.slice(0, 16) }}
                      </option>
                    }
                  </select>
                </label>
              }
            </div>

            @for (g of groups(); track g.key) {
              <div class="card">
                <h2>{{ g.title }}</h2>
                <table class="fields-table">
                  <thead>
                    <tr>
                      <th>Field</th>
                      <th>Value</th>
                      <th>Confidence</th>
                      <th>Evidence</th>
                      <th>Review</th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (f of g.fields; track f.id) {
                      <tr [class.pending]="f.review_status === 'pending'" (click)="focus(f)">
                        <td>{{ label(f.name) }}</td>
                        <td>
                          @if (editing() === f.id) {
                            <input
                              #v
                              [value]="f.final_value ?? ''"
                              (click)="$event.stopPropagation()"
                              (keydown.enter)="review(f, 'correct', v.value)"
                            />
                            <button
                              class="primary"
                              (click)="review(f, 'correct', v.value); $event.stopPropagation()"
                            >
                              Save
                            </button>
                          } @else {
                            <span [class.struck]="f.review_status === 'rejected'">{{
                              f.final_value ?? f.value ?? '–'
                            }}</span>
                            @if (f.review_status === 'corrected') {
                              <div class="muted small">was: {{ f.value ?? '–' }}</div>
                            }
                          }
                          @for (err of f.validation_errors ?? []; track err) {
                            <div class="error small">{{ err }}</div>
                          }
                        </td>
                        <td>
                          @if (f.value !== null) {
                            <app-confidence [value]="f.confidence" />
                          } @else {
                            <span class="muted">–</span>
                          }
                        </td>
                        <td><app-status [value]="f.grounding" /></td>
                        <td class="actions" (click)="$event.stopPropagation()">
                          <app-status [value]="f.review_status" />
                          @if (f.value !== null || f.review_status === 'pending') {
                            <span class="row tight">
                              <button
                                title="Accept"
                                aria-label="Accept"
                                (click)="review(f, 'accept')"
                                [disabled]="!reviewer.name()"
                              >
                                ✓
                              </button>
                              <button
                                title="Correct"
                                aria-label="Correct"
                                (click)="editing.set(f.id)"
                                [disabled]="!reviewer.name()"
                              >
                                ✎
                              </button>
                              <button
                                title="Reject"
                                aria-label="Reject"
                                (click)="review(f, 'reject')"
                                [disabled]="!reviewer.name()"
                              >
                                ✕
                              </button>
                            </span>
                          }
                        </td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            }

            @for (t of tables(); track $index) {
              <div class="card">
                <h2>
                  {{ t.title ?? 'Table' }} <span class="muted">page {{ t.page ?? '?' }}</span>
                </h2>
                <table>
                  <thead>
                    <tr>
                      @for (h of t.headers; track $index) {
                        <th>{{ h }}</th>
                      }
                    </tr>
                  </thead>
                  <tbody>
                    @for (r of t.rows; track $index) {
                      <tr>
                        @for (c of r; track $index) {
                          <td>{{ c }}</td>
                        }
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            }
          } @else {
            <div class="card muted">
              {{ busy() ? 'Processing…' : 'No extraction yet.' }}
            </div>
          }
        </section>
      </div>
    }
  `,
})
export class DocumentDetail {
  readonly id = input.required<string>();
  protected api = inject(Api);
  protected reviewer = inject(Reviewer);
  private router = inject(Router);

  protected readonly doc = signal<Doc | null>(null);
  protected readonly extraction = signal<ExtractionDetail | null>(null);
  protected readonly history = signal<ExtractionSummary[]>([]);
  protected readonly page = signal(1);
  protected readonly showText = signal(false);
  protected readonly evidence = signal<string | null>(null);
  protected readonly editing = signal<number | null>(null);
  protected readonly strategy = signal<Strategy>('hybrid');

  protected readonly busy = computed(() => {
    const d = this.doc();
    return !!d && ACTIVE_STATUSES.includes(d.status);
  });
  protected readonly currentPage = computed(() =>
    this.doc()?.pages.find((p) => p.number === this.page()),
  );
  protected readonly pendingCount = computed(
    () => this.extraction()?.fields.filter((f) => f.review_status === 'pending').length ?? 0,
  );
  protected readonly groups = computed(() => {
    const fields = this.extraction()?.fields ?? [];
    return GROUPS.map((g) => ({ ...g, fields: fields.filter((f) => f.group === g.key) })).filter(
      (g) => g.fields.length,
    );
  });
  protected readonly tables = computed(
    () => ((this.extraction()?.result as { tables?: Table[] } | null)?.tables ?? []) as Table[],
  );

  constructor() {
    const sub = interval(3000).subscribe(() => {
      if (this.busy()) this.load();
    });
    inject(DestroyRef).onDestroy(() => sub.unsubscribe());
  }

  ngOnInit() {
    this.load();
  }

  protected label = humanize;

  load() {
    this.api.document(this.id()).subscribe((d) => {
      const finished = this.busy() && !ACTIVE_STATUSES.includes(d.status);
      this.doc.set(d);
      if (d.current_extraction_id && (finished || !this.extraction())) {
        this.loadExtraction(d.current_extraction_id);
        this.api.extractions(d.id).subscribe((h) => this.history.set(h));
      }
    });
  }

  loadExtraction(id: string) {
    this.api.extraction(id).subscribe((e) => this.extraction.set(e));
  }

  focus(f: Field) {
    if (f.page) this.page.set(f.page);
    this.evidence.set(f.source_quotes?.join(' … ') ?? null);
  }

  review(f: Field, action: ReviewAction, value?: string) {
    this.api.review(f.id, action, this.reviewer.name(), value).subscribe((updated) => {
      this.editing.set(null);
      this.extraction.update(
        (e) => e && { ...e, fields: e.fields.map((x) => (x.id === updated.id ? updated : x)) },
      );
      this.api.document(this.id()).subscribe((d) => this.doc.set(d));
    });
  }

  acceptAll() {
    this.api.acceptAll(this.id(), this.reviewer.name()).subscribe(() => {
      this.load();
      const id = this.doc()?.current_extraction_id;
      if (id) this.loadExtraction(id);
    });
  }

  reextract() {
    this.api.extract(this.id(), this.strategy()).subscribe(() => {
      this.extraction.set(null);
      this.load();
    });
  }

  remove() {
    if (!confirm('Delete this document and its extractions?')) return;
    this.api.deleteDocument(this.id()).subscribe(() => this.router.navigate(['/documents']));
  }
}
