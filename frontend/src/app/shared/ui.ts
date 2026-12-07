import { Component, computed, input } from '@angular/core';
import { DecimalPipe, PercentPipe } from '@angular/common';

const STATUS_LABEL: Record<string, string> = {
  uploaded: 'Uploaded',
  ingesting: 'Reading',
  ingested: 'Read',
  extracting: 'Extracting',
  needs_review: 'Needs review',
  completed: 'Completed',
  failed: 'Failed',
  pending: 'Pending',
  auto_accepted: 'Auto-accepted',
  accepted: 'Accepted',
  corrected: 'Corrected',
  rejected: 'Rejected',
  grounded: 'Grounded',
  partial: 'Partial match',
  ungrounded: 'Not in document',
  unsupported: 'No evidence',
  empty: 'Not stated',
};

const STATUS_TONE: Record<string, string> = {
  completed: 'good',
  accepted: 'good',
  auto_accepted: 'good',
  corrected: 'good',
  grounded: 'good',
  needs_review: 'warning',
  pending: 'warning',
  partial: 'warning',
  failed: 'critical',
  rejected: 'critical',
  ungrounded: 'critical',
  unsupported: 'critical',
};

const TONE_ICON: Record<string, string> = { good: '✓', warning: '!', critical: '✕', neutral: '•' };

/** Status pill: colour is always paired with an icon and a text label. */
@Component({
  selector: 'app-status',
  template: `<span class="pill" [class]="'pill ' + tone()"
    ><span aria-hidden="true">{{ icon() }}</span> {{ label() }}</span
  >`,
})
export class StatusBadge {
  readonly value = input.required<string>();
  protected readonly tone = computed(() => STATUS_TONE[this.value()] ?? 'neutral');
  protected readonly icon = computed(() => TONE_ICON[this.tone()]);
  protected readonly label = computed(() => STATUS_LABEL[this.value()] ?? this.value());
}

/** Confidence as a thin meter plus the number; the number carries the meaning. */
@Component({
  selector: 'app-confidence',
  imports: [PercentPipe],
  template: `<span class="meter" [title]="'Confidence ' + (value() | percent: '1.0-0')">
    <span class="track"
      ><span class="fill" [class.low]="value() < threshold()" [style.width.%]="value() * 100"></span
    ></span>
    <span class="num">{{ value() | percent: '1.0-0' }}</span>
  </span>`,
})
export class ConfidenceMeter {
  readonly value = input.required<number>();
  readonly threshold = input(0.75);
}

/** Single-figure stat tile. */
@Component({
  selector: 'app-stat',
  template: `<div class="stat">
    <div class="stat-label">{{ label() }}</div>
    <div class="stat-value">{{ value() ?? '–' }}</div>
    @if (hint()) {
      <div class="stat-hint">{{ hint() }}</div>
    }
  </div>`,
})
export class StatTile {
  readonly label = input.required<string>();
  readonly value = input<string | number | null>();
  readonly hint = input<string>();
}

export interface BarDatum {
  label: string;
  value: number;
}

/** Horizontal bar list (one series: the title names it, so no legend). */
@Component({
  selector: 'app-bars',
  imports: [DecimalPipe],
  template: `<div class="bars" role="table" [attr.aria-label]="title()">
    <div class="bars-title">{{ title() }}</div>
    @for (d of data(); track d.label) {
      <div class="bar-row" role="row" [title]="d.label + ': ' + d.value">
        <span class="bar-label" role="cell">{{ d.label }}</span>
        <span class="bar-track"
          ><span class="bar" [style.width.%]="(d.value / max()) * 100"></span
        ></span>
        <span class="bar-value" role="cell">{{ d.value | number }}</span>
      </div>
    } @empty {
      <div class="muted">No data yet</div>
    }
  </div>`,
})
export class BarList {
  readonly title = input.required<string>();
  readonly data = input.required<BarDatum[]>();
  protected readonly max = computed(() => Math.max(1, ...this.data().map((d) => d.value)));
}

export function humanize(name: string): string {
  const item = /^line_items\[(\d+)\]$/.exec(name);
  if (item) return `Line item ${Number(item[1]) + 1}`;
  return name
    .replace(/^clause:/, '')
    .replace(/^kv:/, '')
    .replace(/_/g, ' ')
    .replace(/^\w/, (c) => c.toUpperCase());
}
