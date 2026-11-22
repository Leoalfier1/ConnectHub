import { AdminApiError, NetworkError } from './api';
import { adminStrings } from './strings';

const FLASH_KEY = 'connecthub_admin_flash';
const S = adminStrings.wizard;

export function sourceErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof NetworkError) {
    return S.networkError;
  }
  if (error instanceof AdminApiError) {
    const code = error.code ?? '';
    const map: Record<string, string> = {
      file_too_large: adminStrings.wizard.source.fileTooLarge,
      not_pdf: adminStrings.wizard.source.notPdf,
      no_selectable_text: adminStrings.wizard.source.noText,
      encrypted_pdf: adminStrings.wizard.source.encrypted,
      too_many_pages: adminStrings.wizard.source.tooManyPages,
      url_blocked: adminStrings.wizard.source.blockedDomain,
    };
    if (map[code]) {
      return map[code]
        .replace('{size}', String(20))
        .replace('{pages}', String(200));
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
