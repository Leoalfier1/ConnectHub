import type { ReactNode } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useAdmin } from './AdminAuthProvider';
import { adminStrings } from './strings';

export default function AdminGuard({ children }: { children?: ReactNode }) {
  const { status, authError, refresh } = useAdmin();
  const location = useLocation();

  if (status === 'checking') {
    return (
      <main className="flex min-h-screen items-center justify-center bg-[#F8FAFD] px-6" role="status">
        <p className="text-base font-semibold text-navy">{adminStrings.dashboardPage.loading}</p>
      </main>
    );
  }

  if (authError) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-[#F8FAFD] px-6">
        <section className="card-surface w-full max-w-md p-6" role="alert">
          <h1 className="text-xl font-bold text-navy">{adminStrings.networkCard.title}</h1>
          <button type="button" className="primary-button mt-5 px-5 font-semibold" onClick={() => void refresh()}>
            {adminStrings.networkCard.tryAgain}
          </button>
        </section>
      </main>
    );
  }

  if (status === 'anonymous') {
    const next = `${location.pathname}${location.search}`;
    return <Navigate to={`/admin/login?next=${encodeURIComponent(next)}`} replace />;
  }

  return children ?? <Outlet />;
}
