export interface ComboboxOption {
  value: string;
  label: string;
  description?: string;
  aliases?: string[];
}

interface LookupService {
  id: string;
  name: string;
  short_name: string;
}

interface LookupOffice {
  code: string;
  name: string;
}

export function serviceComboboxOptions(rows: LookupService[]): ComboboxOption[] {
  return rows.map((row) => ({
    value: row.id,
    label: row.name,
    description: row.short_name && row.short_name !== row.name ? row.short_name : undefined,
    aliases: [row.name, row.short_name],
  }));
}

export function officeComboboxOptions(rows: LookupOffice[]): ComboboxOption[] {
  return rows.map((row) => ({
    value: row.code,
    label: `${row.code} · ${row.name}`,
    description: row.name,
    aliases: [row.code, row.name],
  }));
}

export function normalizeComboboxText(value: string): string {
  return value
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[\u00a0\s]+/g, ' ')
    .trim()
    .toLowerCase();
}

export function comboboxEditDistance(left: string, right: string): number {
  if (left === right) {
    return 0;
  }
  if (Math.abs(left.length - right.length) > 2) {
    return 3;
  }
  let previous = Array.from({ length: right.length + 1 }, (_, index) => index);
  for (let row = 1; row <= left.length; row += 1) {
    const current = [row];
    for (let column = 1; column <= right.length; column += 1) {
      const substitution = previous[column - 1] + (left[row - 1] === right[column - 1] ? 0 : 1);
      current.push(Math.min(current[column - 1] + 1, previous[column] + 1, substitution));
    }
    if (Math.min(...current) > 2) {
      return 3;
    }
    previous = current;
  }
  return previous[right.length];
}

export function comboboxSameWords(left: string, right: string): boolean {
  const leftWords = normalizeComboboxText(left).split(' ').filter(Boolean).sort();
  const rightWords = normalizeComboboxText(right).split(' ').filter(Boolean).sort();
  return leftWords.length > 0 && leftWords.join(' ') === rightWords.join(' ');
}

export function filterComboboxOptions(options: ComboboxOption[], query: string): ComboboxOption[] {
  const needle = normalizeComboboxText(query);
  if (!needle) {
    return options;
  }
  const scored = options
    .map((option, index) => {
      const texts = [option.label, option.description ?? '', ...(option.aliases ?? [])]
        .map(normalizeComboboxText)
        .filter(Boolean);
      const positions = texts
        .map((text) => text.indexOf(needle))
        .filter((position) => position >= 0);
      if (positions.length === 0) {
        return null;
      }
      const position = Math.min(...positions);
      const startsWord = texts.some((text) => text.startsWith(`${needle} `) || text === needle);
      return { option, index, score: position + (startsWord ? -100 : 0) };
    })
    .filter((entry): entry is { option: ComboboxOption; index: number; score: number } => entry !== null);
  scored.sort((left, right) => (
    left.score - right.score
    || left.option.label.length - right.option.label.length
    || left.index - right.index
  ));
  return scored.map((entry) => entry.option);
}

export function findExactComboboxOption(options: ComboboxOption[], query: string): ComboboxOption | null {
  const needle = normalizeComboboxText(query);
  if (!needle) {
    return null;
  }
  return options.find((option) => (
    [option.label, option.description ?? '', ...(option.aliases ?? [])]
      .map(normalizeComboboxText)
      .some((text) => text === needle)
  )) ?? null;
}

export function findNearComboboxOption(options: ComboboxOption[], query: string): ComboboxOption | null {
  const needle = normalizeComboboxText(query);
  if (!needle) {
    return null;
  }
  return options.find((option) => (
    [option.description ?? '', ...(option.aliases ?? [])]
      .filter(Boolean)
      .map(normalizeComboboxText)
      .some((text) => (
        text !== needle
        && (comboboxEditDistance(needle, text) <= 2 || comboboxSameWords(needle, text))
      ))
  )) ?? null;
}
