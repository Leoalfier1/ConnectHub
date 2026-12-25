import type { Language, UnsupportedNavigationState, UnsupportedReasonCode } from '../types';

export function readStorage<T>(
  key: string,
  fallback: T,
  isValid: (value: unknown) => value is T,
): T {
  try {
    const raw = window.localStorage.getItem(key);
    if (raw === null) {
      return fallback;
    }
    const parsed: unknown = JSON.parse(raw);
    return isValid(parsed) ? parsed : fallback;
  } catch {
    return fallback;
  }
}

export function writeStorage(key: string, value: unknown): void {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    return;
  }
}

const LAST_QUESTION_KEY = 'connecthub.lastQuestion';
const CLIENT_REQUEST_ID_KEY = 'connecthub.clientRequestId';
const RESULT_KEY_PREFIX = 'connecthub.result.';
const THREAD_ID_KEY = 'connecthub.threadId';
const THREAD_JOBS_KEY = 'connecthub.threadJobs';
const MAX_THREAD_JOBS = 20;

export function saveLastQuestion(question: string): void {
  try {
    window.sessionStorage.setItem(LAST_QUESTION_KEY, question);
  } catch {
    return;
  }
}

export function readLastQuestion(): string {
  try {
    return window.sessionStorage.getItem(LAST_QUESTION_KEY) ?? '';
  } catch {
    return '';
  }
}

export function clearLastQuestion(): void {
  try {
    window.sessionStorage.removeItem(LAST_QUESTION_KEY);
  } catch {
    return;
  }
}

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function randomUuid(): string {
  const bytes =
    typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function'
      ? crypto.getRandomValues(new Uint8Array(16))
      : Uint8Array.from({ length: 16 }, () => Math.floor(Math.random() * 256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export function createClientRequestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return randomUuid();
}

export function saveClientRequestId(value: string): void {
  try {
    window.sessionStorage.setItem(CLIENT_REQUEST_ID_KEY, value);
  } catch {
    return;
  }
}

export function readClientRequestId(): string {
  try {
    const value = window.sessionStorage.getItem(CLIENT_REQUEST_ID_KEY) ?? '';
    return UUID_PATTERN.test(value) ? value : '';
  } catch {
    return '';
  }
}

export function clearClientRequestId(): void {
  try {
    window.sessionStorage.removeItem(CLIENT_REQUEST_ID_KEY);
  } catch {
    return;
  }
}

export function resultStorageKey(jobId: string): string {
  return `${RESULT_KEY_PREFIX}${jobId}`;
}

export function saveResult<T>(jobId: string, value: T): void {
  try {
    window.sessionStorage.setItem(resultStorageKey(jobId), JSON.stringify(value));
  } catch {
    return;
  }
}

export function readResult<T>(jobId: string): T | null {
  try {
    const raw = window.sessionStorage.getItem(resultStorageKey(jobId));
    if (raw === null) {
      return null;
    }
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

export function questionStorageKey(jobId: string): string {
  return `connecthub.question.${jobId}`;
}

export function savePendingQuestion(jobId: string, question: string): void {
  try {
    window.sessionStorage.setItem(questionStorageKey(jobId), question);
  } catch {
    return;
  }
}

export function readPendingQuestion(jobId: string): string {
  try {
    return window.sessionStorage.getItem(questionStorageKey(jobId)) ?? '';
  } catch {
    return '';
  }
}

export function clearPendingQuestion(jobId: string): void {
  try {
    window.sessionStorage.removeItem(questionStorageKey(jobId));
  } catch {
    return;
  }
}

export function saveThreadId(threadId: string): void {
  try {
    window.sessionStorage.setItem(THREAD_ID_KEY, threadId);
  } catch {
    return;
  }
}

export function readThreadId(): string {
  try {
    return window.sessionStorage.getItem(THREAD_ID_KEY) ?? '';
  } catch {
    return '';
  }
}

export function clearThreadId(): void {
  try {
    window.sessionStorage.removeItem(THREAD_ID_KEY);
  } catch {
    return;
  }
}

function readThreadJobIds(): string[] {
  try {
    const raw = window.sessionStorage.getItem(THREAD_JOBS_KEY);
    if (raw === null) {
      return [];
    }
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return [];
    }
    return parsed.filter((value): value is string => typeof value === 'string');
  } catch {
    return [];
  }
}

export function saveThreadJobId(jobId: string): void {
  const ids = readThreadJobIds();
  if (ids.includes(jobId)) {
    return;
  }
  try {
    window.sessionStorage.setItem(
      THREAD_JOBS_KEY,
      JSON.stringify([...ids, jobId].slice(-MAX_THREAD_JOBS)),
    );
  } catch {
    return;
  }
}

export function clearThreadJobIds(): void {
  try {
    window.sessionStorage.removeItem(THREAD_JOBS_KEY);
  } catch {
    return;
  }
}

const UNSUPPORTED_STATE_KEY = 'connecthub.unsupported';
const UNSUPPORTED_REASONS: UnsupportedReasonCode[] = [
  'medical',
  'legal',
  'personal',
  'off_topic',
  'manipulation',
];
const LANGUAGES: Language[] = ['en', 'fil', 'ceb'];

function isUnsupportedState(value: unknown): value is UnsupportedNavigationState {
  if (!value || typeof value !== 'object') {
    return false;
  }
  const record = value as Record<string, unknown>;
  return (
    typeof record.question === 'string' &&
    record.question.length > 0 &&
    typeof record.reason_code === 'string' &&
    UNSUPPORTED_REASONS.includes(record.reason_code as UnsupportedReasonCode) &&
    typeof record.detected_language === 'string' &&
    LANGUAGES.includes(record.detected_language as Language)
  );
}

export function saveUnsupportedState(state: UnsupportedNavigationState): void {
  try {
    window.sessionStorage.setItem(UNSUPPORTED_STATE_KEY, JSON.stringify(state));
  } catch {
    return;
  }
}

export function readUnsupportedState(): UnsupportedNavigationState | null {
  try {
    const raw = window.sessionStorage.getItem(UNSUPPORTED_STATE_KEY);
    if (raw === null) {
      return null;
    }
    const parsed: unknown = JSON.parse(raw);
    return isUnsupportedState(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function clearUnsupportedState(): void {
  try {
    window.sessionStorage.removeItem(UNSUPPORTED_STATE_KEY);
  } catch {
    return;
  }
}
