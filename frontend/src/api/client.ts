import type {
  AskRequest,
  AskResponse,
  AskResultResponse,
  ApiErrorCode,
  CancelResponse,
  HomeContent,
  JobStatus,
  Language,
  SourcePreview,
  Thread,
  VoiceEventRequest,
} from '../types';

const API_URL = (import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000').replace(/\/$/, '');
const DEFAULT_TIMEOUT_MS = 15_000;
const PING_TIMEOUT_MS = 5_000;

interface RequestOptions extends RequestInit {
  timeoutMs?: number;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: ApiErrorCode | null;

  constructor(status: number, message: string, code: ApiErrorCode | null = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

export class NetworkError extends Error {
  constructor(message = 'Network request failed.') {
    super(message);
    this.name = 'NetworkError';
  }
}

export type RequestFailureKind = 'offline' | 'server_unreachable' | 'server_error' | 'api_error';

export async function classifyRequestError(
  error: unknown,
  checkPing: () => Promise<boolean> = pingServer,
): Promise<RequestFailureKind> {
  if (error instanceof ApiError) {
    return error.status >= 500 ? 'server_error' : 'api_error';
  }
  if (typeof navigator !== 'undefined' && navigator.onLine === false) {
    return 'offline';
  }
  if (error instanceof NetworkError || error instanceof TypeError) {
    return (await checkPing()) ? 'server_unreachable' : 'offline';
  }
  return 'api_error';
}

function extractDetail(payload: unknown): string | null {
  if (typeof payload === 'string') {
    return payload;
  }
  if (Array.isArray(payload)) {
    return payload
      .map((item) => extractDetail(item))
      .filter((item): item is string => Boolean(item))
      .join(' ');
  }
  if (payload && typeof payload === 'object') {
    const record = payload as Record<string, unknown>;
    if ('detail' in record) {
      return extractDetail(record.detail);
    }
    if ('msg' in record) {
      return extractDetail(record.msg);
    }
    if ('message' in record) {
      return extractDetail(record.message);
    }
  }
  return null;
}

function extractApiErrorCode(payload: unknown): ApiErrorCode | null {
  if (!payload || typeof payload !== 'object') {
    return null;
  }
  const record = payload as Record<string, unknown>;
  const detail = record.detail;
  if (!detail || typeof detail !== 'object') {
    return null;
  }
  const code = (detail as Record<string, unknown>).code;
  if (
    code === 'empty_question' ||
    code === 'question_too_long' ||
    code === 'invalid_request' ||
    code === 'internal_error'
  ) {
    return code;
  }
  return null;
}

function createRequestOptions(options: RequestOptions | undefined, timeoutMs: number) {
  const controller = new AbortController();
  const externalSignal = options?.signal;
  let timedOut = false;

  const abortFromExternal = () => controller.abort();
  if (externalSignal?.aborted) {
    abortFromExternal();
  } else {
    externalSignal?.addEventListener('abort', abortFromExternal, { once: true });
  }

  const timer = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const requestInit: RequestInit = { ...options, signal: controller.signal };
  delete (requestInit as RequestOptions).timeoutMs;

  return {
    requestInit,
    isExternalAbort: () => externalSignal?.aborted === true && !timedOut,
    cleanup: () => {
      window.clearTimeout(timer);
      externalSignal?.removeEventListener('abort', abortFromExternal);
    },
  };
}

async function request<T>(path: string, options?: RequestOptions): Promise<T> {
  const timeoutMs = options?.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const { requestInit, isExternalAbort, cleanup } = createRequestOptions(options, timeoutMs);
  let response: Response;

  try {
    response = await fetch(`${API_URL}${path}`, requestInit);
  } catch (error) {
    if (isExternalAbort()) {
      throw error;
    }
    throw new NetworkError();
  } finally {
    cleanup();
  }

  if (!response.ok) {
    let payload: unknown = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    throw new ApiError(
      response.status,
      extractDetail(payload) ?? 'Request failed.',
      extractApiErrorCode(payload),
    );
  }

  return (await response.json()) as T;
}

export async function pingServer(): Promise<boolean> {
  try {
    const response = await request<{ status: string }>('/api/ping', { timeoutMs: PING_TIMEOUT_MS });
    return response?.status === 'ok';
  } catch {
    return false;
  }
}

export const api = {
  getHomeContent(language: Language): Promise<HomeContent> {
    return request<HomeContent>(`/api/home-content?lang=${encodeURIComponent(language)}`);
  },
  createJob(payload: AskRequest): Promise<AskResponse> {
    return request<AskResponse>('/api/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  },
  getJobStatus(jobId: string, signal?: AbortSignal): Promise<JobStatus> {
    return request<JobStatus>(`/api/ask/${encodeURIComponent(jobId)}/status`, { signal });
  },
  getJobResult(jobId: string, signal?: AbortSignal): Promise<AskResultResponse> {
    return request<AskResultResponse>(`/api/ask/${encodeURIComponent(jobId)}/result`, { signal });
  },
  cancelJob(jobId: string): Promise<CancelResponse> {
    return request<CancelResponse>(`/api/ask/${encodeURIComponent(jobId)}/cancel`, {
      method: 'POST',
    });
  },
  getThread(threadId: string, signal?: AbortSignal): Promise<Thread> {
    return request<Thread>(`/api/threads/${encodeURIComponent(threadId)}`, { signal });
  },
  getSourcePreview(documentId: string, language: Language, signal?: AbortSignal): Promise<SourcePreview> {
    return request<SourcePreview>(
      `/api/sources/${encodeURIComponent(documentId)}/preview?lang=${encodeURIComponent(language)}`,
      { signal },
    );
  },
  async sendVoiceEvent(event: VoiceEventRequest): Promise<void> {
    try {
      await request('/api/voice-events', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(event),
        timeoutMs: 5_000,
      });
    } catch {
      return;
    }
  },
};
