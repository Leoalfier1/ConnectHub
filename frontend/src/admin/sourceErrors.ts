import { AdminApiError, NetworkError } from './api';
import { adminStrings } from './strings';

const FLASH_KEY = 'connecthub_admin_flash';
const S = adminStrings.wizard;

type ErrorLimits = {
  maxMb?: number;
  maxPages?: number;
  maxFiles?: number;
};

export function sourceErrorMessage(
  error: unknown,
  fallback: string,
  limits: ErrorLimits = {},
): string {
  if (error instanceof NetworkError) {
    return S.networkError;
  }
  if (error instanceof AdminApiError) {
    const code = error.code ?? '';
    const source = S.source;
    const map: Record<string, string> = {
      file_too_large: source.fileTooLarge,
      not_pdf: source.notPdf,
      unsupported_type: source.notPdf,
      no_selectable_text: source.noText,
      password_protected: source.encrypted,
      encrypted_file: source.encrypted,
      encrypted_pdf: source.encrypted,
      too_many_pages: source.tooManyPages,
      mixed_file_types: source.mixedTypes,
      too_many_files: source.tooManyFiles,
      empty_file: source.emptyFile,
      corrupt_file: source.corruptFile,
      executable_file: source.executableFile,
      archive_file: source.archiveFile,
      macro_enabled_file: source.macroFile,
      zip_bomb: source.zipBomb,
      image_too_large: source.imageTooLarge,
      ocr_unavailable: source.ocrUnavailable,
      libreoffice_missing: source.libreofficeMissing,
      duplicate_source: source.duplicateFile,
      url_blocked: source.blockedDomain,
      ocr_not_verified: S.extraction.ocrNotVerified,
    };
    if (map[code]) {
      return map[code]
        .replace('{size}', String(limits.maxMb ?? 20))
        .replace('{pages}', String(limits.maxPages ?? 200))
        .replace('{files}', String(limits.maxFiles ?? 20));
    }
    return error.message || fallback;
  }
  return fallback;
}

export function sourceErrorFields(error: unknown): Record<string, string> {
  return error instanceof AdminApiError ? error.fields : {};
}

export function setDraftSavedFlash(): void {
  try {
    sessionStorage.setItem(FLASH_KEY, S.metadata.saveSuccess);
  } catch {
    return;
  }
}

export function consumeDraftSavedFlash(): string | null {
  try {
    const value = sessionStorage.getItem(FLASH_KEY);
    if (value) {
      sessionStorage.removeItem(FLASH_KEY);
    }
    return value;
  } catch {
    return null;
  }
}
