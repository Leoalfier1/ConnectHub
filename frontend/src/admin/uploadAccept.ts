const EXTENSION_ALIASES: Record<string, string[]> = {
  jpeg: ['.jpg', '.jpeg'],
  jpg: ['.jpg', '.jpeg'],
  tif: ['.tif', '.tiff'],
  tiff: ['.tif', '.tiff'],
};

export function normalizeAcceptExtensions(extensions: string[] | undefined): string[] {
  const patterns: string[] = [];
  const seen = new Set<string>();
  for (const value of extensions ?? []) {
    const key = String(value ?? '').trim().toLowerCase().replace(/^\.+/, '');
    if (!key) {
      continue;
    }
    const candidates = EXTENSION_ALIASES[key] ?? [`.${key}`];
    for (const pattern of candidates) {
      if (!seen.has(pattern)) {
        seen.add(pattern);
        patterns.push(pattern);
      }
    }
  }
  return patterns;
}
