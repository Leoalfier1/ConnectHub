import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { AdminApiError, adminApi } from '../api';
import { formatActivityWhen, formatNumber, formatTemplate } from '../format';
import { consumeReviewFlash } from '../reviewFlash';
import { adminStrings } from '../strings';
import type { ReviewQueueResponse } from '../types';
import { useAdminHead } from '../useAdminHead';
import FlashNotice from '../components/FlashNotice';
import NetworkErrorCard from '../components/NetworkErrorCard';

const S = adminStrings.reviewQueuePage;
const PAGE_SIZE = 8;

export default function ReviewQueuePage() {
  useAdminHead(S.title);
  const [params, setParams] = useSearchParams();
  const q = params.get('q') ?? '';
  const page = Math.max(1, Number(params.get('page') ?? '1') || 1);
  const [search, setSearch] = useState(q);
  const [data, setData] = useState<ReviewQueueResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [networkError, setNetworkError] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [flash, setFlash] = useState(() => consumeReviewFlash());
  const requestRef = useRef<AbortController | null>(null);

  useEffect(() => {
    setSearch(q);
  }, [q]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (search === q) {
        return;
      }
      const next = new URLSearchParams(params);
      if (search) {
        next.set('q', search);
      } else {
        next.delete('q');
      }
      next.set('page', '1');
      setParams(next, { replace: true });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [search, q, params, setParams]);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      requestRef.current?.abort();
      const controller = new AbortController();
      requestRef.current = controller;
      if (signal) {
        signal.addEventListener('abort', () => controller.abort(), { once: true });
      }
      setLoading(true);
      try {
        const response = await adminApi.reviewQueue({ q, page, page_size: PAGE_SIZE }, controller.signal);
        setData(response);
        setError(null);
        setNetworkError(false);
      } catch (caught) {
        if (controller.signal.aborted) {
          return;
        }
        if (caught instanceof AdminApiError) {
          setError(caught.message);
        } else {
          setNetworkError(true);
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [page, q],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => {
      controller.abort();
      requestRef.current?.abort();
    };
  }, [load]);

  const from = data && data.total > 0 ? (data.page - 1) * data.page_size + 1 : 0;
  const to = data ? Math.min(data.page * data.page_size, data.total) : 0;

  const goPage = (nextPage: number) => {
    const next = new URLSearchParams(params);
    next.set('page', String(nextPage));
    setParams(next);
  };

  return (
    <div>
      <p className="text-xs font-bold uppercase tracking-[0.16em] text-slate-500">{S.breadcrumb}</p>
      <h1 className="mt-2 text-3xl font-bold text-navy">{S.heading}</h1>
      <p className="main-copy mt-2 max-w-2xl text-sm">{S.subtitle}</p>

      {flash && (
        <FlashNotice
          message={flash.message}
          linkTo={flash.linkTo}
          linkLabel={flash.linkLabel}
          onDismiss={() => setFlash(null)}
        />
      )}

      <div className="admin-toolbar mt-5 items-end justify-between">
        <div className="admin-toolbar-input">
          <label htmlFor="review-search" className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">
            {S.searchLabel}
          </label>
          <input
            id="review-search"
            type="search"
            className="control-input mt-1 w-full"
            placeholder={S.searchPlaceholder}
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
        {data && (
          <p className="admin-nowrap text-sm font-semibold text-body" aria-live="polite">
            {formatTemplate(S.countLine, { total: formatNumber(data.total) })}
            {data.items.some((item) => item.is_sample) && <span className="text-slate-500">{S.sampleRecords}</span>}
          </p>
        )}
      </div>

      {networkError ? (
        <div className="mt-6">
          <NetworkErrorCard onRetry={() => void load()} />
        </div>
      ) : error ? (
        <div className="mt-6 rounded-xl border border-[#E3A6A6] bg-[#FDF2F2] px-4 py-3 text-sm font-semibold text-[#8C2A2A]">
          <p>{error || S.loadError}</p>
          <button type="button" className="control-outline mt-3 px-4 font-semibold" onClick={() => void load()}>
            {S.tryAgain}
          </button>
        </div>
      ) : loading && !data ? (
        <p className="main-copy mt-6 text-sm" aria-live="polite">
          {S.loading}
        </p>
      ) : data && data.items.length === 0 ? (
        <div className="card-surface mt-6 rounded-xl p-8 text-center">
          <p className="text-lg font-bold text-navy">{q ? S.emptyFiltered : S.empty}</p>
          {q && (
            <button type="button" className="control-outline mt-4 px-4 font-semibold" onClick={() => setSearch('')}>
              {S.clearSearch}
            </button>
          )}
        </div>
      ) : (
        data && (
          <div className="card-surface mt-6 overflow-hidden rounded-xl">
            <div className="admin-table-scroll">
              <table className="admin-table text-left">
                <caption className="sr-only">{S.tableCaption}</caption>
                <thead>
                  <tr className="border-b border-[#EDF1F7] bg-[#F8FAFD] text-xs font-bold uppercase tracking-[0.1em] text-slate-500">
                    <th scope="col" className="px-4 py-3">{S.documentTitle}</th>
                    <th scope="col" className="px-4 py-3">{S.service}</th>
                    <th scope="col" className="px-4 py-3">{S.office}</th>
                    <th scope="col" className="px-4 py-3">{S.submitted}</th>
                    <th scope="col" className="px-4 py-3">{S.waiting}</th>
                    <th scope="col" className="px-4 py-3">{S.action}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((item) => (
                    <tr key={item.id} className="border-b border-[#EDF1F7] align-top last:border-0">
                      <td className="admin-cell-wrap px-4 py-4">
                        <Link
                          to={`/admin/review/${item.id}`}
                          className="font-semibold text-navy underline-offset-4 hover:underline"
                        >
                          {item.title}
                        </Link>
                        {item.is_sample && (
                          <span className="admin-nowrap ml-2 inline-block rounded-full bg-[#F1F5FA] px-2 py-1 text-xs font-bold uppercase tracking-[0.08em] text-slate-500">
                            {adminStrings.documentsPage.sampleBadge}
                          </span>
                        )}
                      </td>
                      <td className="admin-cell-wrap px-4 py-4 text-sm text-body">{item.service_name || adminStrings.documentsPage.notAvailable}</td>
                      <td className="admin-cell-wrap px-4 py-4 text-sm text-body">{item.office_name || adminStrings.documentsPage.notAvailable}</td>
                      <td className="admin-nowrap px-4 py-4 text-sm text-body">{formatActivityWhen(item.submitted_at)}</td>
                      <td className="admin-nowrap px-4 py-4 text-sm text-body">
                        {item.waiting_days === null
                          ? S.waitingToday
                          : item.waiting_days === 0
                            ? S.waitingToday
                            : formatTemplate(S.waitingDays, { count: item.waiting_days })}
                      </td>
                      <td className="admin-action-cell px-4 py-4">
                        <Link
                          to={`/admin/review/${item.id}`}
                          className="admin-action-button control-outline px-4 text-sm font-semibold"
                          aria-label={formatTemplate(S.openReviewAria, { title: item.title })}
                        >
                          {S.openReview}
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )
      )}

      {data && data.total_pages > 1 && (
        <nav className="mt-4 flex flex-wrap items-center justify-between gap-3" aria-label={S.paginationLabel}>
          <p className="text-sm text-slate-500">{formatTemplate(S.showing, { from, to, total: data.total })}</p>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="control-outline px-3 py-2 text-sm font-semibold"
              disabled={page <= 1}
              onClick={() => goPage(page - 1)}
            >
              {S.previous}
            </button>
            {Array.from({ length: data.total_pages }, (_, index) => index + 1).map((pageNumber) => (
              <button
                key={pageNumber}
                type="button"
                aria-label={formatTemplate(S.pageAria, { page: pageNumber })}
                aria-current={pageNumber === data.page ? 'page' : undefined}
                className={`px-3 py-2 text-sm font-semibold ${
                  pageNumber === data.page
                    ? 'rounded-md border border-navy bg-navy text-white'
                    : 'control-outline'
                }`}
                onClick={() => goPage(pageNumber)}
              >
                {pageNumber}
              </button>
            ))}
            <button
              type="button"
              className="control-outline px-3 py-2 text-sm font-semibold"
              disabled={page >= data.total_pages}
              onClick={() => goPage(page + 1)}
            >
              {S.next}
            </button>
          </div>
        </nav>
      )}
    </div>
  );
}
