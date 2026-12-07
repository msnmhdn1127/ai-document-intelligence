import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

export type DocumentStatus =
  'uploaded' | 'ingesting' | 'ingested' | 'extracting' | 'needs_review' | 'completed' | 'failed';
export type Strategy = 'ocr' | 'multimodal' | 'hybrid';
export type ExportFormat = 'json' | 'csv' | 'xlsx';

export interface DocumentSummary {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  status: DocumentStatus;
  doc_type: string | null;
  page_count: number;
  is_scanned: boolean | null;
  batch_id: string | null;
  error: string | null;
  ingest_ms: number | null;
  classification_confidence: number | null;
  current_extraction_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface Page {
  number: number;
  text: string;
  text_source: 'native' | 'ocr' | 'none';
  ocr_engine: string | null;
  ocr_confidence: number | null;
  width: number;
  height: number;
}

export interface DocumentDetail extends DocumentSummary {
  pages: Page[];
}

export interface Field {
  id: number;
  name: string;
  group: string;
  value: string | null;
  final_value: string | null;
  source_quotes: string[] | null;
  page: number | null;
  model_confidence: number;
  grounding: 'grounded' | 'partial' | 'ungrounded' | 'unsupported' | 'empty';
  grounding_score: number;
  validation_errors: string[] | null;
  confidence: number;
  is_hallucination: boolean;
  needs_review: boolean;
  review_status: 'pending' | 'auto_accepted' | 'accepted' | 'corrected' | 'rejected';
  corrected_value: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_comment: string | null;
}

export interface ExtractionSummary {
  id: string;
  document_id: string;
  strategy: Strategy;
  model: string;
  doc_type: string;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  latency_ms: number;
  field_count: number;
  review_count: number;
  hallucination_count: number;
  mean_confidence: number | null;
  error: string | null;
  created_at: string;
}

export interface ExtractionDetail extends ExtractionSummary {
  classification: {
    doc_type: string;
    subtype: string | null;
    confidence: number;
    rationale: string;
  } | null;
  result: Record<string, unknown> | null;
  document_errors: string[] | null;
  fields: Field[];
}

export interface QueueItem {
  document_id: string;
  filename: string;
  doc_type: string | null;
  extraction_id: string;
  field: Field;
}

export interface Batch {
  id: string;
  name: string;
  strategy: Strategy | null;
  document_count: number;
  status_counts: Record<string, number>;
  progress: number;
  finished: boolean;
  total_cost_usd: number;
  created_at: string;
  finished_at: string | null;
}

export interface StrategyStats {
  strategy: Strategy;
  extractions: number;
  avg_cost_usd: number | null;
  avg_latency_ms: number | null;
  avg_confidence: number | null;
}

export interface Stats {
  documents: number;
  by_status: Record<string, number>;
  by_doc_type: Record<string, number>;
  extractions: number;
  total_cost_usd: number;
  avg_cost_per_document_usd: number | null;
  avg_latency_ms: number | null;
  avg_confidence: number | null;
  fields_extracted: number;
  hallucination_rate: number | null;
  review: Record<string, number>;
  review_queue: number;
  by_strategy: StrategyStats[];
}

export type ReviewAction = 'accept' | 'correct' | 'reject';

@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  private base = '/api';

  stats(): Observable<Stats> {
    return this.http.get<Stats>(`${this.base}/stats`);
  }

  documents(filters: { status?: string; doc_type?: string; batch_id?: string } = {}) {
    let params = new HttpParams().set('limit', 200);
    for (const [k, v] of Object.entries(filters)) if (v) params = params.set(k, v);
    return this.http.get<{ items: DocumentSummary[]; total: number }>(`${this.base}/documents`, {
      params,
    });
  }

  document(id: string) {
    return this.http.get<DocumentDetail>(`${this.base}/documents/${id}`);
  }

  upload(file: File, strategy?: Strategy) {
    const form = new FormData();
    form.append('file', file);
    const params = strategy ? new HttpParams().set('strategy', strategy) : undefined;
    return this.http.post<DocumentSummary>(`${this.base}/documents`, form, { params });
  }

  uploadBatch(files: File[], name: string, strategy?: Strategy) {
    const form = new FormData();
    files.forEach((f) => form.append('files', f));
    if (name) form.append('name', name);
    if (strategy) form.append('strategy', strategy);
    return this.http.post<Batch>(`${this.base}/batches`, form);
  }

  deleteDocument(id: string) {
    return this.http.delete<void>(`${this.base}/documents/${id}`);
  }

  extract(id: string, strategy?: Strategy, docType?: string) {
    let params = new HttpParams();
    if (strategy) params = params.set('strategy', strategy);
    if (docType) params = params.set('doc_type', docType);
    return this.http.post(`${this.base}/documents/${id}/extract`, null, { params });
  }

  extractions(documentId: string) {
    return this.http.get<ExtractionSummary[]>(`${this.base}/documents/${documentId}/extractions`);
  }

  extraction(id: string) {
    return this.http.get<ExtractionDetail>(`${this.base}/extractions/${id}`);
  }

  queue(filters: { doc_type?: string; hallucinations_only?: boolean } = {}) {
    let params = new HttpParams();
    if (filters.doc_type) params = params.set('doc_type', filters.doc_type);
    if (filters.hallucinations_only) params = params.set('hallucinations_only', true);
    return this.http.get<QueueItem[]>(`${this.base}/reviews/queue`, { params });
  }

  review(fieldId: number, action: ReviewAction, reviewer: string, correctedValue?: string) {
    return this.http.post<Field>(`${this.base}/fields/${fieldId}/review`, {
      action,
      reviewer,
      corrected_value: correctedValue ?? null,
    });
  }

  acceptAll(documentId: string, reviewer: string) {
    return this.http.post<{ accepted: number; status: DocumentStatus }>(
      `${this.base}/documents/${documentId}/review/accept-all`,
      { reviewer },
    );
  }

  batches() {
    return this.http.get<Batch[]>(`${this.base}/batches`);
  }

  pageImageUrl(documentId: string, page: number) {
    return `${this.base}/documents/${documentId}/pages/${page}/image`;
  }

  exportUrl(format: ExportFormat, opts: { documentId?: string; batchId?: string } = {}) {
    if (opts.documentId) return `${this.base}/documents/${opts.documentId}/export?format=${format}`;
    const q = opts.batchId ? `&batch_id=${opts.batchId}` : '';
    return `${this.base}/exports?format=${format}${q}`;
  }
}

export const ACTIVE_STATUSES: DocumentStatus[] = [
  'uploaded',
  'ingesting',
  'ingested',
  'extracting',
];
