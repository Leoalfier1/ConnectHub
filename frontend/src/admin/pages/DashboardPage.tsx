import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAdmin } from '../AdminAuthProvider';
import { adminApi } from '../api';
import { formatActivityWhen, formatNumber, formatTemplate } from '../format';
import { adminStrings } from '../strings';
import type { AdminDashboardResponse } from '../types';
import { useAdminHead } from '../useAdminHead';

export default function DashboardPage() {
  useAdminHead(adminStrings.dashboardPage.title);
  const { user } = useAdmin();
  const [data, setData] = useState<AdminDashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const lastLoadedRef = useRef(0);

  const load = useCallback(async (showLoading: boolean) => {
    if (showLoading) {
      setLoading(true);
    }
    setError(false);
    try {
      const response = await adminApi.dashboard();
      setData(response);
      lastLoadedRef.current = Date.now();
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(true);
  }, [load]);

  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === 'visible' && Date.now() - lastLoadedRef.current >= 60_000) {
        void load(false);
      }
    };
    document.addEventListener('visibilitychange', onVisibility);
    return () => document.removeEventListener('visibilitychange', onVisibility);
  }, [load]);

  const hour = new Date().getHours();
  const greetingTemplate =
    hour < 12
      ? adminStrings.dashboardPage.greetingMorning
      : hour < 18
        ? adminStrings.dashboardPage.greetingAfternoon
        : adminStrings.dashboardPage.greetingEvening;
  const firstName = (user?.full_name ?? '').split(/\s+/)[0] ?? '';
  const stats = data?.stats;
  const coverage = data?.coverage;
  const percent = coverage?.grounded_percent ?? 0;

  if (error) {
    return (
      <section className="card-surface p-6" role="alert" aria-busy={loading}>
        <h1 className="text-3xl font-bold text-navy">{adminStrings.dashboardPage.headingError}</h1>
        <p className="main-copy mt-3 text-sm">{adminStrings.dashboardPage.loadError}</p>
        <button type="button" className="primary-button mt-5 px-5 font-semibold" onClick={() => void load(true)}>
          {adminStrings.dashboardPage.tryAgain}
        </button>
      </section>
    );
  }

  if (loading || !data || !stats || !coverage) {
    return (
      <div aria-busy="true">
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-slate-500">{adminStrings.dashboardPage.overview}</p>
        <div className="mt-3 h-10 w-96 max-w-full animate-pulse rounded bg-[#DCE3EE]" />
        <div className="mt-8 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[0, 1, 2, 3].map((item) => (
            <div key={item} className="card-surface h-32 animate-pulse p-5" />
          ))}
        </div>
        <div className="mt-6 grid gap-4 lg:grid-cols-[1.7fr_1fr]">
          <div className="card-surface h-48 animate-pulse p-5" />
          <div className="h-48 animate-pulse rounded-xl border border-[#C9D8F0] bg-[#EAF1FB] p-5" />
        </div>
      </div>
    );
  }

  const cards = [
    {
      label: adminStrings.dashboardPage.totalDocuments,
      value: stats.total_documents,
      caption: formatTemplate(adminStrings.dashboardPage.acrossServices, { count: stats.services_with_documents }),
      to: '/admin/documents',
    },
    {
      label: adminStrings.dashboardPage.pendingReview,
      value: stats.pending,
      caption: adminStrings.dashboardPage.readyDecision,
      to: '/admin/documents?status=pending',
    },
    {
      label: adminStrings.dashboardPage.approved,
      value: stats.approved,
      caption: adminStrings.dashboardPage.availableIndex,
      to: '/admin/documents?status=approved',
    },
    {
      label: adminStrings.dashboardPage.recentlyUpdated,
      value: stats.recently_updated,
      caption: adminStrings.dashboardPage.lastThirtyDays,
      to: '/admin/documents',
    },
  ];

  return (
    <div>
      <p className="text-xs font-bold uppercase tracking-[0.16em] text-slate-500">
        {adminStrings.dashboardPage.overview}
        {data.has_sample_data ? adminStrings.dashboardPage.sampleData : ''}
      </p>
      <h1 className="mt-2 text-3xl font-bold text-navy">{formatTemplate(greetingTemplate, { name: firstName })}</h1>
      <p className="main-copy mt-2 text-sm">{adminStrings.dashboardPage.subtitle}</p>

      <div className="mt-8 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {cards.map((card) => (
          <Link
            key={card.label}
            to={card.to}
            className="card-surface block rounded-xl p-5 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-navy"
          >
            <p className="text-sm font-semibold text-slate-500">{card.label}</p>
            <p className="mt-3 text-4xl font-bold text-navy">{formatNumber(card.value)}</p>
            <p className="mt-2 text-xs text-slate-500">{card.caption}</p>
          </Link>
        ))}
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-[1.7fr_1fr]">
        <section className="card-surface rounded-xl p-6" aria-labelledby="coverage-heading">
          <h2 id="coverage-heading" className="text-lg font-bold text-navy">
            {adminStrings.dashboardPage.evidenceCoverage}
          </h2>
          {coverage.total === 0 ? (
            <>
              <p className="main-copy mt-5 text-sm">{adminStrings.dashboardPage.noQuestions}</p>
              <div className="mt-4 h-3 rounded-full bg-[#FFF4D6]" role="img" aria-label={adminStrings.dashboardPage.noQuestions} />
            </>
          ) : (
            <>
              <div className="mt-5 flex items-baseline justify-between gap-4">
                <p className="text-3xl font-bold text-[#1E6B3C]">
                  {formatTemplate(adminStrings.dashboardPage.answered, { count: formatNumber(coverage.answered) })}
                </p>
                <p className="text-3xl font-bold text-[#A15C00]">
                  {formatTemplate(adminStrings.dashboardPage.limitations, { count: formatNumber(coverage.limitations) })}
                </p>
              </div>
              <div
                className="mt-4 h-3 overflow-hidden rounded-full bg-[#FFF4D6]"
                role="img"
                aria-label={formatTemplate(adminStrings.dashboardPage.coverageAria, {
                  answered: formatNumber(coverage.answered),
                  limitations: formatNumber(coverage.limitations),
                  total: formatNumber(coverage.total),
                  percent: percent,
                })}
              >
                <div className="h-full rounded-full bg-[#1E6B3C]" style={{ width: `${Math.min(100, Math.max(0, percent))}%` }} />
              </div>
              <p className="mt-3 text-xs text-slate-500">
                {formatTemplate(adminStrings.dashboardPage.questionsLine, {
                  total: formatNumber(coverage.total),
                  percent,
                })}
              </p>
            </>
          )}
          {coverage.unsupported_excluded > 0 && (
            <p className="mt-2 text-xs text-slate-500">
              {formatTemplate(adminStrings.dashboardPage.unsupportedNote, { count: formatNumber(coverage.unsupported_excluded) })}
            </p>
          )}
        </section>

        <section className="rounded-xl border border-[#C9D8F0] bg-[#EAF1FB] p-6" aria-labelledby="current-heading">
          <h2 id="current-heading" className="text-lg font-bold text-navy">
            {adminStrings.dashboardPage.keepCurrent}
          </h2>
          <p className="main-copy mt-3 text-sm">{adminStrings.dashboardPage.keepCurrentBody}</p>
          <Link to="/admin/upload" className="primary-button mt-5 inline-flex items-center px-5 font-semibold">
            {adminStrings.dashboardPage.uploadNew}
          </Link>
        </section>
      </div>

      <section className="card-surface mt-6 rounded-xl p-6" aria-labelledby="activity-heading">
        <h2 id="activity-heading" className="text-lg font-bold text-navy">
          {adminStrings.dashboardPage.recentActivity}
        </h2>
        {data.recent_activity.length === 0 ? (
          <p className="main-copy mt-4 text-sm">{adminStrings.dashboardPage.emptyActivity}</p>
        ) : (
          <div className="admin-table-scroll mt-4">
            <table className="admin-table text-left text-sm">
              <thead>
                <tr className="border-b border-[#EDF1F7] text-xs uppercase tracking-wide text-slate-500">
                  <th scope="col" className="py-3 pr-4">{adminStrings.dashboardPage.documentAction}</th>
                  <th scope="col" className="py-3 pr-4">{adminStrings.dashboardPage.administrator}</th>
                  <th scope="col" className="py-3">{adminStrings.dashboardPage.when}</th>
                </tr>
              </thead>
              <tbody>
                {data.recent_activity.map((item) => (
                  <tr key={item.id} className="border-b border-[#EDF1F7] last:border-b-0">
                    <td className="admin-cell-wrap py-4 pr-4 font-semibold text-navy">
                      {item.document_title} · {item.action_label}
                    </td>
                    <td className="admin-cell-wrap py-4 pr-4 text-sm">{item.admin_name}</td>
                    <td className="admin-nowrap py-4 text-sm">{formatActivityWhen(item.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Link to="/admin/documents" className="control-outline mt-5 inline-flex min-h-[44px] items-center px-5 text-sm font-semibold">
          {adminStrings.dashboardPage.viewAllDocuments}
        </Link>
      </section>
    </div>
  );
}
