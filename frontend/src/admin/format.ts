import { adminStrings } from './strings';

export function formatTemplate(template: string, values: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (_match, key: string) => String(values[key] ?? ''));
}

export function formatNumber(value: number): string {
  return value.toLocaleString('en-US');
}

const manilaDateKey = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Manila',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
});

const manilaTime = new Intl.DateTimeFormat('en-US', {
  timeZone: 'Asia/Manila',
  hour: 'numeric',
  minute: '2-digit',
});

const manilaDate = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Manila',
  day: '2-digit',
  month: 'short',
  year: 'numeric',
});

function dateKey(value: Date): string {
  return manilaDateKey.format(value);
}

export function formatAdminDate(value: string | null | undefined): string {
  if (!value) {
    return adminStrings.documentsPage.notAvailable;
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return adminStrings.documentsPage.notAvailable;
  }
  return manilaDate.format(parsed);
}

export function formatActivityWhen(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return adminStrings.documentsPage.notAvailable;
  }
  const now = new Date();
  const yesterday = new Date(now);
  yesterday.setDate(yesterday.getDate() - 1);
  if (dateKey(parsed) === dateKey(now)) {
    return formatTemplate(adminStrings.dashboardPage.today, { time: manilaTime.format(parsed) });
  }
  if (dateKey(parsed) === dateKey(yesterday)) {
    return adminStrings.dashboardPage.yesterday;
  }
  return manilaDate.format(parsed);
}
