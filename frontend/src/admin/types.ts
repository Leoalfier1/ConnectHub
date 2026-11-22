export type AdminStatus = 'draft' | 'pending' | 'approved' | 'archived';

export interface AdminUser {
  id: string;
  full_name: string;
  email: string;
  role: string;
}

export interface AdminStats {
  total_documents: number;
  services_with_documents: number;
  pending: number;
  approved: number;
  recently_updated: number;
  recent_days: number;
}

export interface AdminCoverage {
  answered: number;
  limitations: number;
  total: number;
  grounded_percent: number;
  days: number;
  unsupported_excluded: number;
}

export interface AdminActivity {
  id: string;
  document_title: string;
  action: string;
  action_label: string;
  admin_name: string;
  created_at: string;
}

export interface AdminDashboardResponse {
  stats: AdminStats;
  coverage: AdminCoverage;
  has_sample_data: boolean;
  recent_activity: AdminActivity[];
}

export interface AdminServiceRef {
  id: string;
  name: string;
  short_name: string;
}

export interface AdminOfficeRef {
  code: string;
  name: string;
}

export interface AdminDocumentItem {
  id: string;
  title: string;
  doc_type: 'pdf' | 'webpage' | string;
  service: AdminServiceRef;
  office: AdminOfficeRef;
  source_type: 'upload' | 'city_site' | 'other' | string;
  status: AdminStatus;
  is_sample: boolean;
  updated_at: string;
}

export interface AdminDocumentListResponse {
  items: AdminDocumentItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  sample_count: number;
}

export interface AdminLookups {
  statuses: AdminStatus[];
  services: AdminServiceRef[];
  offices: AdminOfficeRef[];
}

export interface AdminHistoryEntry {
  id: string;
  action: string;
  admin_name: string;
  created_at: string;
  summary?: string | null;
}

export interface AdminDocumentDetail extends AdminDocumentItem {
  description: string;
  source_url: string;
  effective_date: string | null;
  validity_until: string | null;
  created_at: string;
  passages_count: number;
  history: AdminHistoryEntry[];
  wizard_step?: number | null;
  publication?: AdminDocumentPublication | null;
}

export interface AdminDocumentPublication {
  published_at: string | null;
  version_label: string;
}

export interface SourceLimits {
  max_upload_mb: number;
  max_pdf_pages: number;
  max_html_mb: number;
}

export interface SourceServiceRef extends AdminServiceRef {
  is_demo: boolean;
}

export interface SourceCategory {
  code: string;
  name: string;
}

export interface SourceLookups {
  limits: SourceLimits;
  services: SourceServiceRef[];
  offices: AdminOfficeRef[];
  categories: SourceCategory[];
}

export type SourceExtractionBlock =
  | { type: 'heading' | 'paragraph' | 'list_item'; page: number; text: string }
  | { type: 'table'; page: number; header: string[]; rows: string[][] };

export interface SourceSummary {
  id: string;
  title: string;
  source_kind: 'pdf' | 'webpage' | string;
  original_filename: string | null;
  file_size_bytes: number | null;
  page_count: number | null;
  source_url: string | null;
  is_sample: boolean;
  wizard_step: number;
  max_step: number;
  created_at: string;
  updated_at: string;
}

export interface SourceExtraction {
  document_id: string;
  title: string;
  method: 'pdf_text' | 'html' | string;
  page_count: number;
  char_count: number;
  blocks: SourceExtractionBlock[];
  warnings: { code: string; message: string; page?: number }[];
  truncated: boolean;
  extracted_at: string;
}

export interface SourceUrlValidation {
  ok: boolean;
  final_url: string;
  host: string;
  page_title: string;
  content_type: string;
  duplicate_of: { id: string; title: string } | null;
}

export interface SourceMetadataResponse {
  document_id: string;
  wizard_step: number;
  values: Record<string, unknown>;
  suggestions: Record<string, unknown>;
  suggested_keys: string[];
  source_url_locked: boolean;
  version_note: { replaces: { id: string; title: string } } | null;
  lookups: Pick<SourceLookups, 'services' | 'offices' | 'categories'>;
  updated_at: string;
  warnings?: { code: string; message: string }[];
}

export interface SourceAdvanceResponse {
  wizard_step: number;
  max_step: number;
  updated_at: string | null;
}

export interface SourceMetadataPayload {
  values: Record<string, unknown>;
  mode: 'draft' | 'continue';
  expected_updated_at: string;
}

export interface AdminDocumentUpdate {
  title: string;
  service_id: string;
  office_code: string;
  effective_date: string | null;
  validity_until: string | null;
  source_url: string | null;
  description: string;
  expected_updated_at: string;
}

export interface AdminDocumentUpdateResponse extends AdminDocumentDetail {
  returned_to_review: boolean;
}

export interface AdminDocumentQuery {
  q: string;
  status: string;
  service: string;
  office: string;
  page: number;
  page_size: number;
}

export type IndexRunStatus = 'idle' | 'running' | 'completed' | 'failed' | 'cancelled';

export interface IndexRun {
  id: string;
  status: Exclude<IndexRunStatus, 'idle'>;
  phase: string | null;
  total: number;
  done: number;
  percent: number;
  chunk_count: number | null;
  embedding_model: string | null;
  embedding_dim: number | null;
  is_stub: boolean;
  error_code: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface IndexState {
  document_id: string;
  title: string;
  status: IndexRunStatus;
  can_start: boolean;
  can_cancel: boolean;
  document_status: string;
  document_updated_at: string;
  extraction_available: boolean;
  passages_total: number;
  run: IndexRun | null;
  is_stub: boolean;
  max_passages: number;
  warnings: string[];
}

export type CheckStatus = 'ok' | 'warning' | 'error';

export interface SubmissionCheck {
  code: string;
  status: CheckStatus;
  message: string;
  field?: string;
}

export interface SubmissionState {
  document_id: string;
  title: string;
  status: AdminStatus | string;
  wizard_step: number | null;
  updated_at: string;
  doc_type: string;
  doc_category: string | null;
  is_sample: boolean;
  passages: number;
  page_count: number | null;
  checks: SubmissionCheck[];
  blocking: boolean;
  errors: number;
  warnings: number;
  fingerprint: string;
  index: IndexRun | null;
  submitted: boolean;
  submitted_at: string | null;
  submission_no: number | null;
  can_submit: boolean;
  note_max_length: number;
}

export interface SubmitPayload {
  note: string | null;
  expected_updated_at: string;
}

export interface ReviewQueueItem {
  id: string;
  title: string;
  service_name: string;
  office_code: string;
  office_name: string;
  doc_category: string | null;
  is_sample: boolean;
  submitted_at: string;
  submission_no: number | null;
  waiting_days: number | null;
}

export interface ReviewQueueResponse {
  items: ReviewQueueItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ReviewPassage {
  id: string;
  position: number;
  section: string | null;
  page_number: number;
  content: string;
  char_count: number;
}

export interface ReviewPassageResponse {
  items: ReviewPassage[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ReviewCitation {
  chunk_id: string;
  section: string | null;
  page_number: number;
  preview: string;
}

export interface ReviewField {
  key: string;
  label: string;
  type: 'list' | 'office' | 'fees' | 'text';
  value: unknown;
  evidence_chunk_id: string | null;
  citation: ReviewCitation | null;
  status: 'supported' | 'missing';
}

export interface ReviewHistoryItem {
  id: string;
  action: string;
  submission_no: number;
  actor_name: string;
  note: string | null;
  created_at: string;
}

export interface ReviewDetail {
  document: {
    id: string;
    title: string;
    doc_type: string;
    status: string;
    service_id: string | null;
    service_name: string;
    office_code: string;
    office_name: string;
    doc_category: string | null;
    document_date: string | null;
    effective_date: string | null;
    validity_until: string | null;
    source_url: string | null;
    is_sample: boolean;
    page_count: number | null;
    has_original_file: boolean;
    created_by: string | null;
    created_at: string;
    updated_at: string;
  };
  submission: {
    submission_no: number | null;
    submitted_at: string | null;
    actor_name: string | null;
    note: string | null;
  } | null;
  index: IndexRun | null;
  checks: SubmissionCheck[];
  blocking: boolean;
  errors: number;
  warnings: number;
  fingerprint: string;
  fields: ReviewField[];
  passages_total: number;
  history: ReviewHistoryItem[];
  self_approval: { same_actor: boolean; allowed: boolean };
}

export type DecisionAction = 'approved' | 'changes_requested' | 'rejected';

export interface DecisionFieldPayload {
  field_key: string;
  value: unknown;
  evidence_chunk_id: string | null;
  service_id?: string | null;
}

export interface DecisionPayload {
  action: DecisionAction;
  note: string | null;
  expected_updated_at: string;
  fields?: DecisionFieldPayload[];
}

export interface DecisionResponse {
  status: string;
  submission_no: number;
  published_at: string | null;
  message: string;
}

export type RepositoryBlockerCode =
  | 'validity_ended'
  | 'no_passages'
  | 'embeddings_missing'
  | 'stub_embeddings'
  | 'index_not_fresh'
  | 'conflict_in_batch';

export interface RepositoryBlocker {
  code: RepositoryBlockerCode;
  message: string;
}

export interface RepositoryPlanItem {
  id: string;
  title: string;
  display_title: string;
  doc_category: string | null;
  service_id: string | null;
  replaces_document_id: string | null;
  kind: 'new' | 'replacement';
  new_passages: number;
  retired: Array<{ id: string; title: string; display_title: string; passages: number }>;
  retired_passages: number;
  ready: boolean;
  blockers: RepositoryBlocker[];
  updated_at: string;
}

export interface RepositoryPlan {
  items: RepositoryPlanItem[];
  ready_count: number;
  blocked_count: number;
  new_passages: number;
  retired_passages: number;
  replacements: number;
  new_sources: number;
  next: { label: string; passages: number; sources: number } | null;
  plan_token: string;
}

export interface RepositoryLiveVersion {
  id: string;
  label: string;
  published_at: string | null;
  published_by_name: string | null;
  passages: number;
  sources: number;
  is_demo: boolean;
}

export interface RepositoryHealthCheck {
  key: string;
  ok: boolean;
  message: string;
}

export interface RepositoryOverviewResponse {
  live: RepositoryLiveVersion | null;
  health: { status: 'healthy' | 'attention'; checks: RepositoryHealthCheck[] };
  drift: {
    changed: boolean;
    passages_delta: number | null;
    sources_delta: number | null;
  };
  plan: RepositoryPlan;
  history: RepositoryHistoryItem[];
  history_total: number;
  has_sample_data: boolean;
}

export interface RepositoryHistoryItem {
  id: string;
  label: string;
  published_at: string | null;
  passages: number;
  sources: number;
  summary: string | null;
  is_live: boolean;
}

export interface RepositoryHistoryResponse {
  items: RepositoryHistoryItem[];
  total: number;
}

export interface RepositoryVersionItem {
  title: string;
  display_title: string;
  action: 'added' | 'replaced' | 'retired';
  passages: number;
  doc_category: string | null;
}

export interface RepositoryVersionDetail {
  id: string;
  label: string;
  status: string;
  published_at: string | null;
  published_by_name: string | null;
  passages: number;
  sources: number;
  new_passages: number;
  retired_passages: number;
  summary: string | null;
  items: RepositoryVersionItem[];
}

export interface RepositoryPublishRequest {
  plan_token: string;
  client_request_id: string;
}

export interface RepositoryPublishResponse {
  version: RepositoryVersionDetail;
  already_applied: boolean;
}
