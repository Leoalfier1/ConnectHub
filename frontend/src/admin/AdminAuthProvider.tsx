import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { adminApi, AdminApiError, setUnauthorizedHandler } from './api';
import type { AdminUser } from './types';

type AuthStatus = 'checking' | 'authenticated' | 'anonymous';

interface AdminAuthValue {
  user: AdminUser | null;
  status: AuthStatus;
  authError: boolean;
  sessionNotice: boolean;
  refresh: () => Promise<void>;
  completeLogin: (user: AdminUser) => void;
  clearSession: () => void;
  clearSessionNotice: () => void;
}

const AdminAuthContext = createContext<AdminAuthValue | null>(null);

export function AdminAuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AdminUser | null>(null);
  const [status, setStatus] = useState<AuthStatus>('checking');
  const [authError, setAuthError] = useState(false);
  const [sessionNotice, setSessionNotice] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const checkedRef = useRef(false);

  const expireSession = useCallback(() => {
    setUser(null);
    setStatus('anonymous');
    setAuthError(false);
    setSessionNotice(true);
    if (location.pathname.startsWith('/admin') && !location.pathname.startsWith('/admin/login')) {
      const next = `${location.pathname}${location.search}`;
      navigate(`/admin/login?next=${encodeURIComponent(next)}`);
    }
  }, [location.pathname, location.search, navigate]);

  const refresh = useCallback(async () => {
    setAuthError(false);
    setStatus('checking');
    try {
      const profile = await adminApi.me();
      setUser(profile);
      setStatus('authenticated');
    } catch (error) {
      setUser(null);
      if (error instanceof AdminApiError && error.status === 401) {
        setStatus('anonymous');
      } else {
        setAuthError(true);
        setStatus('anonymous');
      }
    }
  }, []);

  useEffect(() => {
    if (checkedRef.current || !location.pathname.startsWith('/admin')) {
      return;
    }
    checkedRef.current = true;
    void refresh();
  }, [location.pathname, refresh]);

  useEffect(() => {
    setUnauthorizedHandler(expireSession);
    return () => setUnauthorizedHandler(null);
  }, [expireSession]);

  const value = useMemo<AdminAuthValue>(
    () => ({
      user,
      status,
      authError,
      sessionNotice,
      refresh,
      completeLogin: (profile) => {
        setUser(profile);
        setStatus('authenticated');
        setAuthError(false);
        setSessionNotice(false);
      },
      clearSession: () => {
        setUser(null);
        setStatus('anonymous');
        setAuthError(false);
      },
      clearSessionNotice: () => setSessionNotice(false),
    }),
    [authError, refresh, sessionNotice, status, user],
  );

  return <AdminAuthContext.Provider value={value}>{children}</AdminAuthContext.Provider>;
}

export function useAdmin(): AdminAuthValue {
  const value = useContext(AdminAuthContext);
  if (value === null) {
    throw new Error('AdminAuthProvider is missing.');
  }
  return value;
}
