import { Component, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Api, QueueItem, ReviewAction } from '../api';
import { Reviewer } from '../reviewer';
import { ConfidenceMeter, StatusBadge, humanize } from '../shared/ui';

@Component({
  selector: 'app-review-queue',
  imports: [RouterLink, ConfidenceMeter, StatusBadge],
  template: `
    <div class="row between">
      <h1>Review queue</h1>
      <div class="row">
        <label
          ><input
            type="checkbox"
            [checked]="onlyHallucinations()"
            (change)="onlyHallucinations.set(!onlyHallucinations()); load()"
          />
          Unsupported values only</label
        >
      </div>
    </div>
    <p class="muted">
      Fields below the confidence threshold, without evidence in the document, or failing
      validation. Lowest confidence first.
    </p>
    @if (!reviewer.name()) {
      <p class="notice">Enter your name in the top bar to review fields.</p>
    }
    <section class="card">
      <table class="fields-table">
        <thead>
          <tr>
            <th>Document</th>
            <th>Field</th>
            <th>Value</th>
            <th>Evidence</th>
            <th>Confidence</th>
            <th>Grounding</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          @for (q of items(); track q.field.id) {
            <tr>
              <td>
                <a [routerLink]="['/documents', q.document_id]">{{ q.filename }}</a>
              </td>
              <td>{{ label(q.field.name) }}</td>
              <td>
                {{ q.field.value ?? '–' }}
                @for (err of q.field.validation_errors ?? []; track err) {
                  <div class="error small">{{ err }}</div>
                }
              </td>
              <td class="quote">{{ q.field.source_quotes?.join(' … ') ?? '–' }}</td>
              <td><app-confidence [value]="q.field.confidence" /></td>
              <td><app-status [value]="q.field.grounding" /></td>
              <td class="row tight">
                <button
                  title="Accept"
                  aria-label="Accept"
                  (click)="review(q, 'accept')"
                  [disabled]="!reviewer.name()"
                >
                  ✓
                </button>
                <button
                  title="Reject"
                  aria-label="Reject"
                  (click)="review(q, 'reject')"
                  [disabled]="!reviewer.name()"
                >
                  ✕
                </button>
                <a
                  class="button"
                  [routerLink]="['/documents', q.document_id]"
                  title="Open to correct"
                  >✎</a
                >
              </td>
            </tr>
          } @empty {
            <tr>
              <td colspan="7" class="muted">Nothing to review</td>
            </tr>
          }
        </tbody>
      </table>
    </section>
  `,
})
export class ReviewQueue {
  private api = inject(Api);
  protected reviewer = inject(Reviewer);
  protected readonly items = signal<QueueItem[]>([]);
  protected readonly onlyHallucinations = signal(false);
  protected label = humanize;

  constructor() {
    this.load();
  }

  load() {
    this.api
      .queue({ hallucinations_only: this.onlyHallucinations() })
      .subscribe((q) => this.items.set(q));
  }

  review(q: QueueItem, action: ReviewAction) {
    this.api.review(q.field.id, action, this.reviewer.name()).subscribe(() => {
      this.items.update((items) => items.filter((i) => i.field.id !== q.field.id));
    });
  }
}
