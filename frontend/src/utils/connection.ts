import type { ConnectionKind } from '../types';

export function getConnectionKind(): ConnectionKind {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) {
    return 'offline';
  }
  return 'server_unreachable';
}
