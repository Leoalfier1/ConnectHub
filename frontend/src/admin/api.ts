import { adminStrings } from './strings';
import type {
  AdminDocumentDetail,
  AdminDocumentListResponse,
  AdminDocumentQuery,
  AdminDocumentUpdate,
  AdminDocumentUpdateResponse,
  AdminDashboardResponse,
  AdminLookups,
  AdminUser,
  DecisionPayload,
  DecisionResponse,
  ExtractionConfirmResponse,
  ExtractionEditOperation,
  ExtractionEditResponse,
  ExtractionRevision,
  ExtractionRevertResponse,
  IndexChunkResponse,
  IndexState,
  ReviewDetail,
  ReviewPassageResponse,
  ReviewQueueResponse,
  RepositoryHistoryResponse,
  RepositoryOverviewResponse,
  RepositoryPublishRequest,
  RepositoryPublishResponse,
  RepositoryVersionDetail,
  SourceAdvanceResponse,
  SourceExtraction,
  SourceExtractionStateResponse,
  SourceLookups,
  SourceMetadataPayload,
  SourceMetadataResponse,
  SourceSummary,
  SourceUrlValidation,
  SubmissionState,
  SubmitPayload,
} from './types';

const API_URL = (import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '');
const ADMIN_CSRF_VALUE = 'ConnectHub-Admin';
const ADMIN_CSRF_METHODS = new Set(['POST', 'PATCH', 'DELETE']);
const DEFAULT_TIMEOUT_MS = 15_000;

if (import.meta.env.DEV) {
  try {
    const apiHost = new URL(API_URL).hostname;
    if (window.location.hostname !== apiHost) {
      console.warn(adminStrings.cookieHostWarning);
    }
  } catch {
    console.warn(adminStrings.cookieHostWarning);
  }
}

export class AdminApiError extends Error {
  readonly status: number;
  readonly code: string | null;
  readonly fields: Record<string, string>;

  constructor(
    status: number,
    message: string,
    code: string | null = null,
    fields: Record<string, string> = {},
  ) {
    super(message);
    this.name = 'AdminApiError';
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

export class NetworkError extends Error {
  constructor(message = 'Network request failed.') {
    super(message);
    this.name = 'NetworkError';
  }
}

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

function extractError(payload: unknown): {
  code: string | null;
  message: string | null;
  fields: Record<string, string>;
} {
  if (!payload || typeof payload !== 'object') {
    return { code: null, message: null, fields: {} };
  }
  const detail = (payload as Record<string, unknown>).detail;
  if (Array.isArray(detail)) {
    const messages = detail.map((entry) => {
      if (!entry || typeof entry !== 'object') {
        return String(entry);
      }
      const record = entry as Record<string, unknown>;
      const location = Array.isArray(record.loc)
        ? record.loc.filter((part) => part !== 'body').join('.')
        : '';
      const message = typeof record.msg === 'string' ? record.msg : 'Invalid request.';
      return location ? `${location}: ${message}` : message;
    });
    return { code: 'validation_failed', message: messages.join('; '), fields: {} };
  }
  if (!detail || typeof detail !== 'object') {
    return { code: null, message: typeof detail === 'string' ? detail : null, fields: {} };
  }
  const record = detail as Record<string, unknown>;
  const rawFields = record.fields;
  const fields: Record<string, string> = {};
  if (rawFields && typeof rawFields === 'object') {
    Object.entries(rawFields as Record<string, unknown>).forEach(([key, value]) => {
      if (typeof value === 'string') {
        fields[key] = value;
      }
    });
  }
  return {
    code: typeof record.code === 'string' ? record.code : null,
    message: typeof record.message === 'string' ? record.message : null,
    fields,
  };
}

interface AdminRequestOptions extends RequestInit {
  timeoutMs?: number;
  skipUnauthorized?: boolean;
}

async function adminRequest<T>(path: string, options: AdminRequestOptions = {}): Promise<T> {
  const controller = new AbortController();
  const externalSignal = options.signal;
  const abortFromExternal = () => controller.abort();
  if (externalSignal?.aborted) {
    abortFromExternal();
  } else {
    externalSignal?.addEventListener('abort', abortFromExternal, { once: true });
  }
  const timer = window.setTimeout(() => controller.abort(), options.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  const isFormData = typeof FormData !== 'undefined' && options.body instanceof FormData;
  const method = (options.method ?? 'GET').toUpperCase();
  const requestInit: RequestInit = {
    ...options,
    credentials: 'include',
    signal: controller.signal,
    headers: {
      ...(options.body && !isFormData ? { 'Content-Type': 'application/json' } : {}),
      ...(ADMIN_CSRF_METHODS.has(method) ? { 'X-Requested-With': ADMIN_CSRF_VALUE } : {}),
      ...(options.headers ?? {}),
    },
  };
  delete (requestInit as AdminRequestOptions).timeoutMs;
  delete (requestInit as AdminRequestOptions).skipUnauthorized;

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, requestInit);
  } catch (error) {
    if (externalSignal?.aborted) {
      throw error;
    }
    throw new NetworkError();
  } finally {
    window.clearTimeout(timer);
    externalSignal?.removeEventListener('abort', abortFromExternal);
  }

  if (!response.ok) {
    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    const { code, message, fields } = extractError(payload);
    if (
      response.status === 401
      && path !== '/api/admin/auth/login'
      && !options.skipUnauthorized
      && unauthorizedHandler
    ) {
      unauthorizedHandler();
    }
    throw new AdminApiError(response.status, message ?? 'Request failed.', code, fields);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

function queryString(query: AdminDocumentQuery): string {
  const params = new URLSearchParams();
  if (query.q) {
    params.set('q', query.q);
  }
  if (query.service) {
    params.set('service', query.service);
  }
  if (query.office) {
    params.set('office', query.office);
  }
  params.set('page', String(query.page));
  params.set('page_size', String(query.page_size));
  return params.toString();
}

export const adminApi = {
  login(email: string, password: string): Promise<AdminUser> {
    return adminRequest<AdminUser>('/api/admin/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
  },
  logout(): Promise<void> {
    return adminRequest<void>('/api/admin/auth/logout', { method: 'POST' });
  },
  me(): Promise<AdminUser> {
    return adminRequest<AdminUser>('/api/admin/me');
  },
  verifyMe(): Promise<AdminUser> {
    return adminRequest<AdminUser>('/api/admin/me', { skipUnauthorized: true });
  },
  dashboard(): Promise<AdminDashboardResponse> {
    return adminRequest<AdminDashboardResponse>('/api/admin/dashboard');
  },
  documents(query: AdminDocumentQuery, signal?: AbortSignal): Promise<AdminDocumentListResponse> {
    return adminRequest<AdminDocumentListResponse>(`/api/admin/documents?${queryString(query)}`, { signal });
  },
  lookups(signal?: AbortSignal): Promise<AdminLookups> {
    return adminRequest<AdminLookups>('/api/admin/documents/lookups', { signal });
  },
  document(documentId: string, signal?: AbortSignal): Promise<AdminDocumentDetail> {
    return adminRequest<AdminDocumentDetail>(`/api/admin/documents/${encodeURIComponent(documentId)}`, { signal });
  },
  updateDocument(documentId: string, payload: AdminDocumentUpdate): Promise<AdminDocumentUpdateResponse> {
    return adminRequest<AdminDocumentUpdateResponse>(`/api/admin/documents/${encodeURIComponent(documentId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },
  archiveDocument(documentId: string): Promise<AdminDocumentDetail> {
    return adminRequest<AdminDocumentDetail>(`/api/admin/documents/${encodeURIComponent(documentId)}/archive`, {
      method: 'POST',
    });
  },
  restoreDocument(documentId: string): Promise<AdminDocumentDetail> {
    return adminRequest<AdminDocumentDetail>(`/api/admin/documents/${encodeURIComponent(documentId)}/restore`, {
      method: 'POST',
    });
  },
  sourceLookups(signal?: AbortSignal): Promise<SourceLookups> {
    return adminRequest<SourceLookups>('/api/admin/sources/lookups', { signal });
  },
  uploadSources(files: File[], signal?: AbortSignal): Promise<SourceSummary> {
    const body = new FormData();
    if (files.length === 1) {
      body.append('file', files[0]);
    } else {
      files.forEach((file) => body.append('files', file));
    }
    return adminRequest<SourceSummary>('/api/admin/sources/upload', {
      method: 'POST',
      body,
      signal,
      timeoutMs: 60_000,
    });
  },
  uploadSourcePdf(file: File, signal?: AbortSignal): Promise<SourceSummary> {
    return this.uploadSources([file], signal);
  },
  getExtractionStatus(documentId: string, signal?: AbortSignal): Promise<SourceExtractionStateResponse> {
    return adminRequest<SourceExtractionStateResponse>(`/api/admin/sources/${encodeURIComponent(documentId)}/extraction-status`, {
      signal,
    });
  },
  retryExtraction(documentId: string): Promise<SourceExtractionStateResponse> {
    return adminRequest<SourceExtractionStateResponse>(`/api/admin/sources/${encodeURIComponent(documentId)}/extraction/retry`, {
      method: 'POST',
    });
  },
  verifyOcr(documentId: string, acknowledgedIssueCodes: string[] = []): Promise<ExtractionConfirmResponse> {
    return adminRequest<ExtractionConfirmResponse>(`/api/admin/sources/${encodeURIComponent(documentId)}/ocr-verify`, {
      method: 'POST',
      body: JSON.stringify({ confirmed: true, acknowledged_issue_codes: acknowledgedIssueCodes }),
    });
  },
  validateSourceUrl(url: string): Promise<SourceUrlValidation> {
    return adminRequest<SourceUrlValidation>('/api/admin/sources/validate-url', {
      method: 'POST',
      body: JSON.stringify({ url }),
      timeoutMs: 30_000,
    });
  },
  registerSourceUrl(url: string): Promise<SourceSummary> {
    return adminRequest<SourceSummary>('/api/admin/sources/register-url', {
      method: 'POST',
      body: JSON.stringify({ url }),
      timeoutMs: 30_000,
    });
  },
  getSource(documentId: string, signal?: AbortSignal): Promise<SourceSummary> {
    return adminRequest<SourceSummary>(`/api/admin/sources/${encodeURIComponent(documentId)}`, { signal });
  },
  discardSource(documentId: string): Promise<void> {
    return adminRequest<void>(`/api/admin/sources/${encodeURIComponent(documentId)}`, {
      method: 'DELETE',
    });
  },
  getExtraction(
    documentId: string,
    signal?: AbortSignal,
    page?: number,
    perPage?: number,
  ): Promise<SourceExtraction> {
    const params = new URLSearchParams();
    if (page !== undefined) {
      params.set('page', String(page));
    }
    if (perPage !== undefined) {
      params.set('per_page', String(perPage));
    }
    const query = params.toString();
    return adminRequest<SourceExtraction>(
      `/api/admin/sources/${encodeURIComponent(documentId)}/extraction${query ? `?${query}` : ''}`,
      { signal },
    );
  },
  sourceBlockSourceUrl(documentId: string, blockId: string): string {
    return `${API_URL}/api/admin/sources/${encodeURIComponent(documentId)}/extraction/blocks/${encodeURIComponent(blockId)}/source`;
  },
  editExtractionBlocks(
    documentId: string,
    expectedRevision: number,
    operations: ExtractionEditOperation[],
  ): Promise<ExtractionEditResponse> {
    return adminRequest<ExtractionEditResponse>(
      `/api/admin/sources/${encodeURIComponent(documentId)}/extraction/blocks`,
      {
        method: 'PATCH',
        body: JSON.stringify({ expected_revision: expectedRevision, operations }),
        timeoutMs: 30_000,
      },
    );
  },
  getExtractionRevisions(documentId: string, signal?: AbortSignal): Promise<{ revisions: ExtractionRevision[] }> {
    return adminRequest<{ revisions: ExtractionRevision[] }>(
      `/api/admin/sources/${encodeURIComponent(documentId)}/extraction/revisions`,
      { signal },
    );
  },
  revertExtraction(documentId: string, revision: number): Promise<ExtractionRevertResponse> {
    return adminRequest<ExtractionRevertResponse>(
      `/api/admin/sources/${encodeURIComponent(documentId)}/extraction/revert`,
      {
        method: 'POST',
        body: JSON.stringify({ revision }),
        timeoutMs: 30_000,
      },
    );
  },
  confirmExtraction(
    documentId: string,
    acknowledgedIssueCodes: string[] = [],
  ): Promise<ExtractionConfirmResponse> {
    return adminRequest<ExtractionConfirmResponse>(
      `/api/admin/sources/${encodeURIComponent(documentId)}/extraction/confirm`,
      {
        method: 'POST',
        body: JSON.stringify({ confirmed: true, acknowledged_issue_codes: acknowledgedIssueCodes }),
      },
    );
  },
  advanceSource(documentId: string, fromStep: 1 | 2 | 4): Promise<SourceAdvanceResponse> {
    return adminRequest<SourceAdvanceResponse>(`/api/admin/sources/${encodeURIComponent(documentId)}/advance`, {
      method: 'POST',
      body: JSON.stringify({ from_step: fromStep }),
    });
  },
  getMetadata(documentId: string, signal?: AbortSignal): Promise<SourceMetadataResponse> {
    return adminRequest<SourceMetadataResponse>(`/api/admin/sources/${encodeURIComponent(documentId)}/metadata`, {
      signal,
    });
  },
  saveMetadata(documentId: string, payload: SourceMetadataPayload): Promise<SourceMetadataResponse> {
    return adminRequest<SourceMetadataResponse>(`/api/admin/sources/${encodeURIComponent(documentId)}/metadata`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
      timeoutMs: 30_000,
    });
  },
  getIndex(documentId: string, signal?: AbortSignal): Promise<IndexState> {
    return adminRequest<IndexState>(`/api/admin/documents/${encodeURIComponent(documentId)}/index`, { signal });
  },
  getIndexChunks(
    documentId: string,
    query: { q: string; page: number; page_size: number },
    signal?: AbortSignal,
  ): Promise<IndexChunkResponse> {
    const params = new URLSearchParams();
    if (query.q) {
      params.set('q', query.q);
    }
    params.set('page', String(query.page));
    params.set('page_size', String(query.page_size));
    return adminRequest<IndexChunkResponse>(
      `/api/admin/documents/${encodeURIComponent(documentId)}/chunks?${params.toString()}`,
      { signal },
    );
  },
  indexStreamUrl(documentId: string): string {
    return `${API_URL}/api/admin/sources/${encodeURIComponent(documentId)}/index/stream`;
  },
  startIndex(documentId: string): Promise<IndexState> {
    return adminRequest<IndexState>(`/api/admin/documents/${encodeURIComponent(documentId)}/index`, {
      method: 'POST',
      timeoutMs: 30_000,
    });
  },
  reindexReview(documentId: string): Promise<IndexState> {
    return adminRequest<IndexState>(`/api/admin/review/${encodeURIComponent(documentId)}/reindex`, {
      method: 'POST',
      timeoutMs: 30_000,
    });
  },
  cancelIndex(documentId: string): Promise<IndexState> {
    return adminRequest<IndexState>(`/api/admin/documents/${encodeURIComponent(documentId)}/index/cancel`, {
      method: 'POST',
    });
  },
  getSubmission(documentId: string, signal?: AbortSignal): Promise<SubmissionState> {
    return adminRequest<SubmissionState>(`/api/admin/documents/${encodeURIComponent(documentId)}/submission`, {
      signal,
    });
  },
  submitForReview(documentId: string, payload: SubmitPayload): Promise<SubmissionState> {
    return adminRequest<SubmissionState>(`/api/admin/documents/${encodeURIComponent(documentId)}/submit`, {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: 30_000,
    });
  },
  reviewQueue(query: { q: string; page: number; page_size: number }, signal?: AbortSignal): Promise<ReviewQueueResponse> {
    const params = new URLSearchParams();
    if (query.q) {
      params.set('q', query.q);
    }
    params.set('page', String(query.page));
    params.set('page_size', String(query.page_size));
    return adminRequest<ReviewQueueResponse>(`/api/admin/review/queue?${params.toString()}`, { signal });
  },
  getReview(documentId: string, signal?: AbortSignal): Promise<ReviewDetail> {
    return adminRequest<ReviewDetail>(`/api/admin/review/${encodeURIComponent(documentId)}`, { signal });
  },
  getReviewPassages(
    documentId: string,
    query: { q: string; page: number; page_size: number },
    signal?: AbortSignal,
  ): Promise<ReviewPassageResponse> {
    const params = new URLSearchParams();
    if (query.q) {
      params.set('q', query.q);
    }
    params.set('page', String(query.page));
    params.set('page_size', String(query.page_size));
    return adminRequest<ReviewPassageResponse>(
      `/api/admin/review/${encodeURIComponent(documentId)}/passages?${params.toString()}`,
      { signal },
    );
  },
  decideReview(documentId: string, payload: DecisionPayload): Promise<DecisionResponse> {
    return adminRequest<DecisionResponse>(`/api/admin/review/${encodeURIComponent(documentId)}/decide`, {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: 30_000,
    });
  },
  repositoryOverview(signal?: AbortSignal): Promise<RepositoryOverviewResponse> {
    return adminRequest<RepositoryOverviewResponse>('/api/admin/repository', { signal });
  },
  repositoryHistory(offset: number, limit: number, signal?: AbortSignal): Promise<RepositoryHistoryResponse> {
    const params = new URLSearchParams();
    params.set('offset', String(offset));
    params.set('limit', String(limit));
    return adminRequest<RepositoryHistoryResponse>(`/api/admin/repository/history?${params.toString()}`, { signal });
  },
  repositoryVersion(versionId: string, signal?: AbortSignal): Promise<RepositoryVersionDetail> {
    return adminRequest<RepositoryVersionDetail>(`/api/admin/repository/versions/${encodeURIComponent(versionId)}`, {
      signal,
    });
  },
  publishRepository(payload: RepositoryPublishRequest): Promise<RepositoryPublishResponse> {
    return adminRequest<RepositoryPublishResponse>('/api/admin/repository/publish', {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: 30_000,
    });
  },
};

export function sourceOriginalUrl(documentId: string): string {
  return `${API_URL}/api/admin/sources/${encodeURIComponent(documentId)}/original`;
}

export function sourcePageUrl(documentId: string, pageNumber: number): string {
  return `${API_URL}/api/admin/sources/${encodeURIComponent(documentId)}/page/${pageNumber}.png`;
}

export function reviewPageUrl(documentId: string, pageNumber: number): string {
  return `${API_URL}/api/admin/review/${encodeURIComponent(documentId)}/page/${pageNumber}`;
}
