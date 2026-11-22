import type { Language } from '../types';

const DATE_LOCALES: Record<Language, string> = {
  en: 'en-GB',
  fil: 'fil-PH',
  ceb: 'en-GB',
};

export function lowerFirst(value: string): string {
  const text = value.trim().replace(/\.$/, '');
  if (text.length < 2) {
    return text;
  }
  return /[a-z]/.test(text[1]) ? `${text[0].toLowerCase()}${text.slice(1)}` : text;
}

export function inlineList(items: string[]): string {
  const cleaned = items.map(lowerFirst).filter(Boolean);
  return cleaned.length > 0 ? `${cleaned.join('; ')}.` : '';
}

export function formatSourceDate(language: Language, value: string): string {
  const date = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return new Intl.DateTimeFormat(DATE_LOCALES[language], {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(date);
}
