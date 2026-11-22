import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { AdminApiError, adminApi, NetworkError } from '../api';
import Dialog from '../components/Dialog';
import FlashNotice from '../components/FlashNotice';
import NetworkErrorCard from '../components/NetworkErrorCard';
import { formatAdminDate, formatNumber, formatTemplate } from '../format';
import { adminStrings } from '../strings';
import type {
  RepositoryBlockerCode,
  RepositoryHistoryItem,
  RepositoryOverviewResponse,
  RepositoryPlan,
  RepositoryVersionDetail,
} from '../types';
import { useAdminHead } from '../useAdminHead';

const S = adminStrings.knowledgeBasePage;
const HISTORY_PAGE_SIZE = 5;

function countPhrase(count: number, one: string, many: string): string {
  return formatTemplate(count === 1 ? one : many, { count: formatNumber(count) });
}

function planBanner(plan: RepositoryPlan): string {
  const replacements = plan.items.filter((item) => item.kind === 'replacement').length;
  const newSources = plan.items.filter((item) => item.kind === 'new').length;
  if (replacements === 1 && newSources === 0) {
    return S.bannerReplacementOne;
  }
  if (replacements > 1 && newSources === 0) {
    return formatTemplate(S.bannerReplacementMany, { count: formatNumber(replacements) });
  }
  if (replacements === 0) {
    return countPhrase(plan.ready_count, S.bannerSourceOne, S.bannerSourceMany);
  }
  return formatTemplate(S.bannerMixed, { count: formatNumber(plan.ready_count) });
}

function planBody(plan: RepositoryPlan): string {
  const replacements = plan.items.filter((item) => item.kind === 'replacement').length;
  const newPhrase = countPhrase(plan.new_passages, S.newPassagesOne, S.newPassagesMany);
  const retiredPhrase = countPhrase(plan.retired_passages, S.olderPassagesOne, S.olderPassagesMany);
  if (plan.ready_count === 1 && replacements > 0) {
    return formatTemplate(S.bodyReplacementOne, { new: newPhrase, retired: retiredPhrase });
  }
  if (replacements > 0) {
    return formatTemplate(S.bodyReplacementMany, { new: newPhrase, retired: retiredPhrase });
  }
  return formatTemplate(S.bodyNew, {
    new: newPhrase,
    source: plan.ready_count === 1 ? S.thisSource : S.theseSources,
  });
}

function summaryLine(plan: RepositoryPlan): string {
  const kind = plan.replacements > 0 ? S.itemReplacement : S.itemNew;
  const changes = formatTemplate(S.changeSummary, {
    new: formatNumber(plan.new_passages),
    retired: formatNumber(plan.retired_passages),
  });
  return formatTemplate(S.summaryLine, { kind, changes });
}

function totalsLine(next: { passages: number; sources: number } | null): string {
  if (!next) {
    return '';
  }
  return formatTemplate(S.totalsLine, {
    sources: countPhrase(next.sources, S.sourceOne, S.sourceMany),
    passages: countPhrase(next.passages, S.passageOne, S.passageMany),
  });
}

function signed(value: number | null): string {
  if (value === null) {
    return formatNumber(0);
  }
  return `${value > 0 ? '+' : ''}${formatNumber(value)}`;
}

export default function KnowledgeBasePage() {
  useAdminHead(S.title);
  const [data, setData] = useState<RepositoryOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [networkError, setNetworkError] = useState(false);
  const [historyItems, setHistoryItems] = useState<RepositoryHistoryItem[]>([]);
  const [historyTotal, setHistoryTotal] = useState(0);
  const [historyOffset, setHistoryOffset] = useState(0);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [dialog, setDialog] = useState<'publish' | 'detail' | null>(null);
  const [selectedVersion, setSelectedVersion] = useState<RepositoryHistoryItem | null>(null);
  const [versionDetail, setVersionDetail] = useState<RepositoryVersionDetail | null>(null);
  const [versionLoading, setVersionLoading] = useState(false);
  const [versionError, setVersionError] = useState<string | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [publishError, setPublishError] = useState<string | null>(null);
  const [stale, setStale] = useState(false);
  const [notice, setNotice] = useState('');
  const overviewRef = useRef<AbortController | null>(null);

  const loadOverview = useCallback(async (signal?: AbortSignal) => {
    overviewRef.current?.abort();
    const controller = new AbortController();
    overviewRef.current = controller;
    if (signal) {
      signal.addEventListener('abort', () => controller.abort(), { once: true });
    }
    setLoading(true);
    setLoadError(null);
    setNetworkError(false);
    try {
      const response = await adminApi.repositoryOverview(controller.signal);
      setData(response);
      setHistoryItems(response.history);
      setHistoryTotal(response.history_total);
      setHistoryOffset(0);
    } catch (caught) {
      if (controller.signal.aborted) {
        return;
      }
      if (caught instanceof AdminApiError) {
        setLoadError(caught.message);
      } else if (caught instanceof NetworkError) {
        setNetworkError(true);
      } else if (!(caught instanceof DOMException && caught.name === 'AbortError')) {
        setNetworkError(true);
      }
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadOverview(controller.signal);
    return () => {
      controller.abort();
      overviewRef.current?.abort();
    };
  }, [loadOverview]);

  const loadHistory = useCallback(async (offset: number) => {
    setHistoryLoading(true);
    try {
      const response = await adminApi.repositoryHistory(offset, HISTORY_PAGE_SIZE);
      setHistoryItems(response.items);
      setHistoryTotal(response.total);
      setHistoryOffset(offset);
    } catch (caught) {
      if (caught instanceof AdminApiError) {
        setLoadError(caught.message);
      } else {
        setNetworkError(true);
      }
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  const openVersion = async (item: RepositoryHistoryItem) => {
    setSelectedVersion(item);
    setDialog('detail');
    setVersionDetail(null);
    setVersionError(null);
    setVersionLoading(true);
    try {
      const detail = await adminApi.repositoryVersion(item.id);
      setVersionDetail(detail);
    } catch (caught) {
      if (caught instanceof AdminApiError) {
        setVersionError(caught.message);
      } else {
        setNetworkError(true);
      }
    } finally {
      setVersionLoading(false);
    }
  };

  const publish = async () => {
    if (!data) {
      return;
    }
    setPublishing(true);
    setPublishError(null);
    try {
      const response = await adminApi.publishRepository({
        plan_token: data.plan.plan_token,
        client_request_id: crypto.randomUUID(),
      });
      setDialog(null);
      setStale(false);
      const message = formatTemplate(S.flashPublished, { label: response.version.label });
      setNotice(response.already_applied ? `${message} ${S.alreadyApplied}` : message);
      await loadOverview();
    } catch (caught) {
      if (caught instanceof AdminApiError) {
        if (
          caught.code === 'plan_changed'
          || caught.code === 'nothing_to_publish'
          || caught.code === 'not_publishable'
          || caught.code === 'conflict_in_batch'
        ) {
          setDialog(null);
          setStale(true);
          await loadOverview();
          return;
        }
        setPublishError(caught.code === 'rate_limited' ? S.rateLimited : caught.message || S.publishError);
      } else {
        setNetworkError(true);
      }
    } finally {
      setPublishing(false);
    }
  };

  if (networkError) {
    return (
      <div>
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-slate-500">{S.breadcrumb}</p>
        <h1 className="mt-2 text-3xl font-bold text-navy">{S.heading}</h1>
        <div className="mt-6">
          <NetworkErrorCard onRetry={() => void loadOverview()} />
        </div>
      </div>
    );
  }

  if (loadError) {
    return (
      <div>
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-slate-500">{S.breadcrumb}</p>
        <h1 className="mt-2 text-3xl font-bold text-navy">{S.heading}</h1>
        <section className="card-surface mt-6 p-6" role="alert">
          <h2 className="text-xl font-bold text-navy">{S.loadError}</h2>
          <p className="mt-2 text-sm text-body">{loadError}</p>
          <button
            type="button"
            className="primary-button mt-5 px-5 font-semibold"
            onClick={() => void loadOverview()}
          >
            {S.tryAgain}
          </button>
        </section>
      </div>
    );
  }

  if (loading || !data) {
    return (
      <div>
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-slate-500">{S.breadcrumb}</p>
        <h1 className="mt-2 text-3xl font-bold text-navy">{S.heading}</h1>
        <p className="main-copy mt-6 text-sm" aria-live="polite">{S.loading}</p>
      </div>
    );
  }

  const ready = data.plan.ready_count > 0;
  const canPublish = ready && data.health.status === 'healthy' && !data.drift.changed;
  const historyFrom = historyTotal === 0 ? 0 : historyOffset + 1;
  const historyTo = Math.min(historyOffset + HISTORY_PAGE_SIZE, historyTotal);

  return (
    <div>
      <p className="text-xs font-bold uppercase tracking-[0.16em] text-slate-500">{S.breadcrumb}</p>
      <h1 className="mt-2 text-3xl font-bold text-navy">{S.heading}</h1>
      <p className="main-copy mt-2 max-w-2xl text-sm">{S.subtitle}</p>

      {notice && <FlashNotice message={notice} onDismiss={() => setNotice('')} />}

      {stale && (
        <div className="mt-4 rounded-lg border border-[#F2C94C] bg-[#FFF9E6] p-4" role="status">
          <p className="text-sm font-bold text-navy">{S.staleTitle}</p>
          <p className="mt-1 text-sm text-body">{S.staleBody}</p>
          <button
            type="button"
            className="control-outline mt-3 px-4 py-2 text-sm font-semibold"
            onClick={() => {
              setStale(false);
              void loadOverview();
            }}
          >
            {S.reviewAgain}
          </button>
        </div>
      )}

      <div className="mt-6 grid gap-4 md:grid-cols-2">
        <section className="card-surface p-6" aria-labelledby="repository-live-title">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="repository-live-title" className="text-lg font-bold text-navy">{S.liveTitle}</h2>
            {data.live?.is_demo && (
              <span className="admin-nowrap notice-pill notice-pill--amber px-3 py-1 text-xs font-bold">{S.sampleBadge}</span>
            )}
          </div>
          {data.live ? (
            <>
              <p className="mt-4 text-3xl font-bold text-navy">{data.live.label}</p>
              <p className="mt-1 text-sm text-body">
                {formatTemplate(S.publishedOn, { date: formatAdminDate(data.live.published_at) })}
                {data.live.published_by_name
                  ? ` ${formatTemplate(S.publishedBy, { name: data.live.published_by_name })}`
                  : ''}
              </p>
              <div className="mt-4 flex flex-wrap gap-4 text-sm font-semibold text-body">
                <span>{formatTemplate(S.passageCount, { count: formatNumber(data.live.passages) })}</span>
                <span>{formatTemplate(S.sourceCount, { count: formatNumber(data.live.sources) })}</span>
              </div>
              {data.drift.changed && (
                <div className="mt-4 rounded-lg border border-[#F5C6C6] bg-[#FDECEC] p-4" role="alert">
                  <p className="text-sm font-bold text-[#B42318]">{S.driftTitle}</p>
                  <p className="mt-1 text-sm text-body">{S.driftBody}</p>
                  <p className="mt-1 text-sm font-semibold text-body">
                    {formatTemplate(S.driftDetail, {
                      passages: signed(data.drift.passages_delta),
                      sources: signed(data.drift.sources_delta),
                    })}
                  </p>
                </div>
              )}
            </>
          ) : (
            <p className="main-copy mt-4 text-sm">{S.noLive}</p>
          )}
        </section>

        <section className="card-surface p-6" aria-labelledby="repository-health-title">
          <h2 id="repository-health-title" className="text-lg font-bold text-navy">{S.healthTitle}</h2>
          <p className={`mt-2 text-sm font-semibold ${data.health.status === 'healthy' ? 'text-[#17653C]' : 'text-[#B42318]'}`}>
            {data.health.status === 'healthy' ? S.healthy : S.attention}
          </p>
          <ul className="mt-4 space-y-2">
            {data.health.checks.map((check) => {
              const label = S.checks[check.key as keyof typeof S.checks] ?? check.message;
              return (
                <li key={check.key} className="flex items-start justify-between gap-4 text-sm text-body">
                  <span className="admin-cell-wrap">{label}</span>
                  <span className={`admin-nowrap ${check.ok ? 'font-semibold text-[#17653C]' : 'font-semibold text-[#B42318]'}`}>
                    {check.ok ? S.checkPassed : S.checkFailed}
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      </div>

      <section className="card-surface mt-5 p-6" aria-labelledby="repository-plan-title">
        <h2 id="repository-plan-title" className="text-xl font-bold text-navy">{S.planTitle}</h2>
        <p className="main-copy mt-1 text-sm">{S.planSubtitle}</p>
        {ready ? (
          <>
            <div className="mt-5 rounded-lg border border-[#9FD3B4] bg-[#F0FAF4] p-5">
              <p className="text-lg font-bold text-navy">{planBanner(data.plan)}</p>
              <p className="mt-1 text-sm text-body">{planBody(data.plan)}</p>
            </div>
            <div className="admin-table-scroll mt-5">
              <table className="admin-table text-left text-sm">
                <thead>
                  <tr className="border-b border-[#D9E2EF] text-xs uppercase tracking-wide text-slate-500">
                    <th className="pb-2">{adminStrings.documentsPage.documentTitle}</th>
                    <th className="pb-2">{S.changes}</th>
                    <th className="pb-2">{S.passages}</th>
                    <th className="pb-2">{' '}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.plan.items.map((item) => (
                    <tr key={item.id} className="border-b border-[#EDF1F7] align-top">
                      <td className="admin-cell-wrap py-3 pr-4">
                        <p className="font-semibold text-navy">{item.display_title}</p>
                        <p className="mt-1 text-xs text-slate-500">{item.kind === 'replacement' ? S.itemReplacement : S.itemNew}</p>
                      </td>
                      <td className="admin-cell-wrap py-3 pr-4 text-sm">
                        {item.retired.length > 0
                          ? item.retired.map((retired) => (
                              <p key={retired.id} className="mt-1 first:mt-0">
                                {formatTemplate(S.itemRetires, {
                                  title: retired.display_title,
                                  count: formatNumber(retired.passages),
                                })}
                              </p>
                            ))
                          : '—'}
                      </td>
                      <td className="admin-nowrap py-3 pr-4 text-sm">
                        {formatTemplate(S.itemPassages, { count: formatNumber(item.new_passages) })}
                      </td>
                      <td className="admin-cell-wrap py-3 text-sm">
                        {item.ready ? (
                          <span className="admin-nowrap font-semibold text-[#17653C]">{S.ready}</span>
                        ) : (
                          <div>
                            <span className="admin-nowrap font-semibold text-[#B42318]">{S.blocked}</span>
                            {item.blockers.map((blocker) => (
                              <p key={blocker.code} className="mt-1 text-sm">
                                {S.blockers[blocker.code as RepositoryBlockerCode]}
                              </p>
                            ))}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-5 flex flex-wrap items-center justify-between gap-4">
              <Link to="/admin/review" className="text-sm font-semibold text-navy underline">
                {S.reviewQueueLink}
              </Link>
              <div className="flex flex-col items-end gap-2">
                <button
                  type="button"
                  className="primary-button px-5 py-2 font-semibold disabled:cursor-not-allowed"
                  disabled={!canPublish}
                  onClick={() => {
                    setPublishError(null);
                    setDialog('publish');
                  }}
                >
                  {S.publish}
                </button>
                {!canPublish && (
                  <p className="max-w-xs text-right text-xs text-muted">
                    {data.drift.changed ? S.driftBody : data.health.status !== 'healthy' ? S.attention : S.planSubtitle}
                  </p>
                )}
              </div>
            </div>
          </>
        ) : (
          <p className="main-copy mt-4 text-sm">{S.emptyPlan}</p>
        )}
      </section>

      <section className="card-surface mt-5 overflow-hidden" aria-labelledby="repository-history-title">
        <div className="p-6">
          <h2 id="repository-history-title" className="text-xl font-bold text-navy">{S.historyTitle}</h2>
          <p className="main-copy mt-1 text-sm">{S.historySubtitle}</p>
        </div>
        <div className="admin-table-scroll">
          <table className="admin-table text-left text-sm" aria-label={S.historyTableCaption}>
            <thead className="border-y border-[#D9E2EF] text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-6 py-3">{S.version}</th>
                <th className="px-6 py-3">{S.date}</th>
                <th className="px-6 py-3">{S.changes}</th>
                <th className="px-6 py-3">{S.sources}</th>
                <th className="px-6 py-3">{S.passages}</th>
                <th className="px-6 py-3">{S.actions}</th>
              </tr>
            </thead>
            <tbody>
              {historyItems.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-6 py-8 text-center text-sm">{S.historyEmpty}</td>
                </tr>
              ) : (
                historyItems.map((item) => (
                  <tr key={item.id} className="border-b border-[#EDF1F7]">
                    <td className="admin-cell-wrap px-6 py-3 font-semibold text-navy">
                      <span className="admin-nowrap">{item.label}</span>
                      {item.is_live && <span className="admin-nowrap ml-2 text-xs font-bold text-[#17653C]">{S.liveBadge}</span>}
                      {!item.is_live && <span className="admin-nowrap ml-2 text-xs text-slate-500">{S.previousBadge}</span>}
                    </td>
                    <td className="admin-nowrap px-6 py-3 text-sm">{formatAdminDate(item.published_at)}</td>
                    <td className="admin-cell-wrap px-6 py-3 text-sm">{item.summary ?? S.noSummary}</td>
                    <td className="admin-nowrap px-6 py-3 text-sm">{formatNumber(item.sources)}</td>
                    <td className="admin-nowrap px-6 py-3 text-sm">{formatNumber(item.passages)}</td>
                    <td className="admin-nowrap px-6 py-3">
                      <button
                        type="button"
                        className="text-sm font-semibold text-navy underline"
                        aria-label={formatTemplate(S.viewDetailsAria, { label: item.label })}
                        onClick={() => void openVersion(item)}
                      >
                        {S.viewDetails}
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        {historyTotal > HISTORY_PAGE_SIZE && (
          <div className="flex items-center justify-between gap-3 p-6" aria-label={adminStrings.reviewQueuePage.paginationLabel}>
            <p className="text-sm font-semibold text-body" aria-live="polite">
              {formatTemplate(adminStrings.reviewQueuePage.showing, {
                from: formatNumber(historyFrom),
                to: formatNumber(historyTo),
                total: formatNumber(historyTotal),
              })}
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                className="control-outline px-4 py-2 text-sm font-semibold"
                disabled={historyOffset === 0 || historyLoading}
                onClick={() => void loadHistory(Math.max(0, historyOffset - HISTORY_PAGE_SIZE))}
              >
                {adminStrings.reviewQueuePage.previous}
              </button>
              <button
                type="button"
                className="control-outline px-4 py-2 text-sm font-semibold"
                disabled={historyOffset + HISTORY_PAGE_SIZE >= historyTotal || historyLoading}
                onClick={() => void loadHistory(historyOffset + HISTORY_PAGE_SIZE)}
              >
                {adminStrings.reviewQueuePage.next}
              </button>
            </div>
          </div>
        )}
      </section>

      {dialog === 'publish' && (
        <Dialog
          title={formatTemplate(S.confirmTitle, { label: data.plan.next?.label ?? '' })}
          onClose={() => setDialog(null)}
          footer={
            <>
              <button
                type="button"
                className="primary-button px-5 py-2 font-semibold"
                disabled={publishing}
                onClick={() => void publish()}
              >
                {publishing ? S.publishing : S.confirm}
              </button>
              <button
                type="button"
                className="control-outline px-5 py-2 font-semibold"
                disabled={publishing}
                onClick={() => setDialog(null)}
              >
                {S.cancel}
              </button>
            </>
          }
        >
          <p className="main-copy text-sm">{S.confirmBody1}</p>
          <p className="main-copy mt-2 text-sm">{S.confirmBody2}</p>
          {data.plan.next && (
            <dl className="mt-5 space-y-3 rounded-lg border border-[#D9E2EF] bg-[#F7F9FC] p-4">
              <div>
                <dt className="text-xs font-bold uppercase tracking-wide text-slate-500">{S.confirmSummary}</dt>
                <dd className="mt-1 text-sm font-semibold text-navy">{summaryLine(data.plan)}</dd>
              </div>
              <div>
                <dt className="text-xs font-bold uppercase tracking-wide text-slate-500">{S.confirmTotals}</dt>
                <dd className="mt-1 text-sm font-semibold text-navy">{totalsLine(data.plan.next)}</dd>
              </div>
            </dl>
          )}
          {publishError && <p className="mt-4 text-sm font-semibold text-[#B42318]" role="alert">{publishError}</p>}
        </Dialog>
      )}

      {dialog === 'detail' && selectedVersion && (
        <Dialog
          title={formatTemplate(S.detailTitle, { label: selectedVersion.label })}
          onClose={() => setDialog(null)}
          footer={
            <button type="button" className="control-outline px-5 py-2 font-semibold" onClick={() => setDialog(null)}>
              {S.detailClose}
            </button>
          }
        >
          {versionLoading ? (
            <p className="main-copy text-sm" aria-live="polite">{S.loading}</p>
          ) : versionError || !versionDetail ? (
            <p className="main-copy text-sm" role="alert">{versionError ?? S.loadError}</p>
          ) : (
            <div className="space-y-5">
              <p className="text-sm text-body">
                {formatTemplate(S.detailPublished, {
                  date: formatAdminDate(versionDetail.published_at),
                  name: versionDetail.published_by_name ?? adminStrings.documentsPage.notAvailable,
                })}
              </p>
              <div className="flex flex-wrap gap-4 text-sm font-semibold text-body">
                <span>{formatTemplate(S.sourceCount, { count: formatNumber(versionDetail.sources) })}</span>
                <span>{formatTemplate(S.passageCount, { count: formatNumber(versionDetail.passages) })}</span>
              </div>
              <div>
                <h3 className="text-sm font-bold text-navy">{S.detailItemsTitle}</h3>
                {versionDetail.items.length === 0 ? (
                  <p className="mt-2 text-sm text-body">{S.detailNoItems}</p>
                ) : (
                  <ul className="mt-2 space-y-3">
                    {versionDetail.items.map((item, index) => (
                      <li key={`${item.title}-${item.action}-${index}`} className="rounded-lg border border-[#D9E2EF] p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-sm font-semibold text-navy">{item.display_title}</p>
                          <span className="text-xs font-bold uppercase tracking-wide text-slate-500">
                            {item.action === 'retired' ? S.detailRetired : S.detailAdded}
                          </span>
                        </div>
                        <p className="mt-1 text-sm text-body">
                          {formatTemplate(S.detailPassages, { count: formatNumber(item.passages) })}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
        </Dialog>
      )}
    </div>
  );
}
