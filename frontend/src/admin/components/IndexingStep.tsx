import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import ProgressBar from '../../components/ProgressBar';
import { adminApi, AdminApiError } from '../api';
import { formatActivityWhen, formatNumber, formatTemplate } from '../format';
import { useAnimatedNumber } from '../hooks/useAnimatedNumber';
import { useIndexRun } from '../hooks/useIndexRun';
import { adminStrings } from '../strings';
import type { IndexChunkResponse, IndexIntegrity, SourceSummary } from '../types';
import NetworkErrorCard from './NetworkErrorCard';

const S = adminStrings.wizard.indexing;

interface IndexingStepProps {
  draft: SourceSummary;
}

const PHASE_LABELS: Record<string, string> = S.phaseLabels;
const INDEX_STEP_KEYS = ['preparing', 'chunking', 'embedding', 'saving'] as const;
const MILESTONES = [25, 50, 75, 100];

type IndexStepKey = (typeof INDEX_STEP_KEYS)[number];
type StepState = 'done' | 'active' | 'pending';

function stepState(key: IndexStepKey, state: ReturnType<typeof useIndexRun>['state']): StepState {
  const run = state?.run;
  if (!run) {
    return 'pending';
  }
  if (run.status === 'completed') {
    return 'done';
  }
  if (key === 'preparing' || key === 'chunking') {
    return 'done';
  }
  if (key === 'saving') {
    return run.phase === 'saving' || (run.status === 'running' && run.done >= run.total) ? 'active' : 'pending';
  }
  if (run.status === 'running' && run.phase !== 'saving' && run.done < run.total) {
    return 'active';
  }
  return run.done >= run.total ? 'done' : 'pending';
}

function stepClass(state: StepState): string {
  if (state === 'done') {
    return 'index-step-row index-step-row-done';
  }
  if (state === 'active') {
    return 'index-step-row index-step-row-active';
  }
  return 'index-step-row index-step-row-pending';
}

function formatSeconds(value: number | null): string {
  if (value === null) {
    return '—';
  }
  return value < 10 ? `${value.toFixed(1)}s` : `${Math.round(value)}s`;
}

function reasonLabel(reason: string | undefined): string | null {
  if (!reason || reason === 'ready') {
    return null;
  }
  const labels = S.reasonLabels as Record<string, string>;
  return labels[reason] ?? null;
}

function integrityTone(status: string): string {
  if (status === 'fail') {
    return 'bg-[#FCE8E8] text-[#8C2A2A]';
  }
  if (status === 'warning') {
    return 'bg-[#FFF8E5] text-[#6B4E00]';
  }
  return 'bg-[#E6F4EC] text-[#1E6B3A]';
}

function IntegrityPanel({ integrity }: { integrity: IndexIntegrity | null | undefined }) {
  if (!integrity || !integrity.checks?.length) {
    return null;
  }
  const heading = integrity.ok
    ? integrity.warnings?.length
      ? S.integrityWarning
      : S.integrityOk
    : S.integrityFailed;
  return (
    <div className="mt-5 rounded-xl border border-[#EDF1F7] bg-white p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-bold text-navy">{S.integrityTitle}</h3>
        <span className={`rounded-full px-3 py-1 text-xs font-bold ${integrityTone(integrity.ok ? 'ok' : 'fail')}`}>
          {heading}
        </span>
      </div>
      {typeof integrity.coverage === 'number' && (
        <p className="mt-2 text-sm text-slate-500">
          {S.integrityCoverage}:{' '}
          <span className="font-semibold text-navy">
            {formatTemplate(S.coverageValue, { value: (integrity.coverage * 100).toFixed(1) })}
          </span>
        </p>
      )}
      <ul className="mt-3 grid gap-2 sm:grid-cols-2">
        {integrity.checks.map((check) => {
          const labels = S.integrityCheckLabels as Record<string, string>;
          const statuses = S.integrityCheckStatus as Record<string, string>;
          return (
            <li
              key={check.key}
              className="flex items-start justify-between gap-3 rounded-lg border border-[#EDF1F7] px-3 py-2"
            >
              <div>
                <p className="text-sm font-semibold text-navy">{labels[check.key] ?? check.key}</p>
                {check.message && <p className="mt-1 text-xs text-slate-500">{check.message}</p>}
              </div>
              <span className={`shrink-0 rounded-full px-2 py-1 text-[11px] font-bold ${integrityTone(check.status)}`}>
                {statuses[check.status] ?? check.status}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function PassageInspector({ documentId }: { documentId: string }) {
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState<IndexChunkResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);

  useEffect(() => {
    setPage(1);
  }, [query]);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timer = window.setTimeout(() => {
      setLoading(true);
      setError(false);
      adminApi
        .getIndexChunks(documentId, { q: query.trim(), page, page_size: 10 }, controller.signal)
        .then((next) => {
          if (active) {
            setData(next);
          }
        })
        .catch((caught) => {
          if (active && !(caught instanceof DOMException && caught.name === 'AbortError')) {
            setError(true);
          }
        })
        .finally(() => {
          if (active) {
            setLoading(false);
          }
        });
    }, 250);
    return () => {
      active = false;
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [documentId, page, query]);

  const from = data && data.total > 0 ? (data.page - 1) * data.page_size + 1 : 0;
  const to = data ? Math.min(data.total, data.page * data.page_size) : 0;

  return (
    <div className="mt-5 rounded-xl border border-[#EDF1F7] bg-white p-5">
      <h3 className="text-sm font-bold text-navy">{S.passagesTitle}</h3>
      <p className="mt-1 text-sm text-slate-500">{S.passagesHelp}</p>
      <label className="mt-3 block text-xs font-bold uppercase tracking-[0.12em] text-slate-500" htmlFor="index-passage-search">
        {S.passagesSearch}
      </label>
      <input
        id="index-passage-search"
        type="search"
        className="mt-1 w-full rounded-lg border border-[#D7DEE9] px-3 py-2 text-sm"
        placeholder={S.passagesPlaceholder}
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />
      {loading && !data && <p className="mt-3 text-sm text-slate-500">{S.passagesLoading}</p>}
      {error && <p className="mt-3 text-sm font-semibold text-[#8C2A2A]">{S.passagesError}</p>}
      {!loading && !error && data && data.items.length === 0 && (
        <p className="mt-3 text-sm text-slate-500">{S.passagesEmpty}</p>
      )}
      {data && data.items.length > 0 && (
        <>
          <ul className="mt-3 space-y-3">
            {data.items.map((chunk) => (
              <li key={chunk.id} className="rounded-lg border border-[#EDF1F7] bg-[#F8FAFD] px-3 py-2">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
                  <span className="font-bold text-navy">#{chunk.position + 1}</span>
                  <span>{formatTemplate(S.passagePage, { page: chunk.page_number })}</span>
                  {chunk.section && <span>{formatTemplate(S.passageSection, { section: chunk.section })}</span>}
                  {chunk.kind && <span>{formatTemplate(S.passageKind, { kind: chunk.kind })}</span>}
                  {!chunk.has_embedding && (
                    <span className="font-semibold text-[#8C2A2A]">{S.passageNoVector}</span>
                  )}
                </div>
                <p className="mt-2 whitespace-pre-wrap text-sm text-body">{chunk.content}</p>
                <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-slate-500">
                  {chunk.field_keys.length > 0 && (
                    <span>{formatTemplate(S.passageFields, { fields: chunk.field_keys.join(', ') })}</span>
                  )}
                  {chunk.char_start != null && chunk.char_end != null && (
                    <span>
                      {formatTemplate(S.passageChars, {
                        start: formatNumber(chunk.char_start),
                        end: formatNumber(chunk.char_end),
                      })}
                    </span>
                  )}
                </div>
              </li>
            ))}
          </ul>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-sm">
            <span className="text-slate-500">
              {formatTemplate(S.passagesShowing, {
                from: formatNumber(from),
                to: formatNumber(to),
                total: formatNumber(data.total),
              })}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                className="control-outline px-3 font-semibold"
                disabled={page <= 1 || loading}
                onClick={() => setPage((value) => Math.max(1, value - 1))}
              >
                {S.previous}
              </button>
              <button
                type="button"
                className="control-outline px-3 font-semibold"
                disabled={page >= data.total_pages || loading}
                onClick={() => setPage((value) => value + 1)}
              >
                {S.next}
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

export default function IndexingStep({ draft }: IndexingStepProps) {
  const navigate = useNavigate();
  const { state, loading, networkError, start: startRun, cancel: cancelRun, refresh } = useIndexRun(draft.id);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState<'start' | 'cancel' | 'continue' | null>(null);
  const [announcement, setAnnouncement] = useState('');
  const announcedRef = useRef<Set<string>>(new Set());

  const running = state?.status === 'running';
  const percent = state?.run?.percent ?? 0;
  const animatedPercent = useAnimatedNumber(percent);
  const animatedDone = useAnimatedNumber(state?.run?.done ?? 0);

  useEffect(() => {
    const run = state?.run;
    if (!run) {
      announcedRef.current.clear();
      setAnnouncement('');
      return;
    }
    const phaseKey = `phase:${run.phase ?? ''}`;
    if (!announcedRef.current.has(phaseKey)) {
      announcedRef.current.add(phaseKey);
      const label = run.phase ? PHASE_LABELS[run.phase] ?? run.phase : '';
      if (label) {
        setAnnouncement(label);
      }
    }
    for (const milestone of MILESTONES) {
      const key = `percent:${milestone}`;
      if (run.percent >= milestone && !announcedRef.current.has(key)) {
        announcedRef.current.add(key);
        setAnnouncement(`${milestone}%`);
      }
    }
    if (run.status === 'completed') {
      setAnnouncement(S.readyAnnouncement);
    }
  }, [state?.run, state?.run?.phase, state?.run?.percent, state?.run?.status]);

  const start = async () => {
    setBusy('start');
    setActionError(null);
    try {
      await startRun();
    } catch (error) {
      if (error instanceof AdminApiError) {
        setActionError(error.message || S.startError);
      } else {
        setActionError(S.startError);
      }
    } finally {
      setBusy(null);
    }
  };

  const cancel = async () => {
    setBusy('cancel');
    setActionError(null);
    try {
      await cancelRun();
    } catch (error) {
      if (error instanceof AdminApiError) {
        setActionError(error.message || S.cancelError);
      } else {
        setActionError(S.cancelError);
      }
    } finally {
      setBusy(null);
    }
  };

  const continueToSubmit = async () => {
    setBusy('continue');
    setActionError(null);
    try {
      await adminApi.advanceSource(draft.id, 4);
      navigate(`/admin/upload/${draft.id}/submit`);
    } catch (error) {
      if (error instanceof AdminApiError) {
        setActionError(error.message || S.continueError);
      } else {
        setActionError(S.continueError);
      }
    } finally {
      setBusy(null);
    }
  };

  if (networkError) {
    return <NetworkErrorCard onRetry={refresh} />;
  }

  if (loading && !state) {
    return <p className="main-copy text-body">{S.statusLabel}: {S.statusIdle}…</p>;
  }

  if (!state) {
    return null;
  }

  const statusLabel = {
    idle: S.statusIdle,
    running: S.statusRunning,
    completed: S.statusCompleted,
    failed: S.statusFailed,
    cancelled: S.statusCancelled,
  }[state.status];

  const statusStyle =
    state.status === 'completed'
      ? 'bg-[#E6F4EC] text-[#1E6B3A]'
      : state.status === 'failed'
        ? 'bg-[#FCE8E8] text-[#8C2A2A]'
        : state.status === 'running'
          ? 'bg-[#EAF1FB] text-navy'
          : 'bg-[#F1F5FA] text-slate-500';

  const run = state.run;
  const integrity = state.integrity ?? run?.integrity ?? null;
  const blocker = reasonLabel(state.reason_code);
  const continueEnabled = state.continue_allowed ?? state.status === 'completed';
  const phaseLabel = run?.phase ? PHASE_LABELS[run.phase] ?? run.phase : '';
  const detailText =
    running && run
      ? run.phase_detail === 'loading_model'
        ? S.loadingModel
        : [
            formatTemplate(S.elapsed, { value: formatSeconds(run.elapsed_seconds) }),
            run.passages_per_second !== null
              ? formatTemplate(S.speed, { value: run.passages_per_second.toFixed(1) })
              : null,
            run.eta_seconds !== null
              ? formatTemplate(S.eta, { value: formatSeconds(run.eta_seconds) })
              : null,
          ]
            .filter((part): part is string => Boolean(part))
            .join(' · ')
      : '';

  return (
    <div>
      <div className="sr-only" aria-live="polite" aria-atomic="true">
        {announcement}
      </div>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-navy">{S.title}</h2>
          <p className="main-copy mt-2 max-w-2xl text-sm">{S.help}</p>
        </div>
        <span className={`rounded-full px-4 py-2 text-xs font-bold ${statusStyle}`}>{statusLabel}</span>
      </div>

      {!state.extraction_available && (
        <p className="mt-5 rounded-lg border border-[#E7C46A] bg-[#FFF8E5] px-4 py-3 text-sm font-semibold text-[#6B4E00]">
          {S.noExtraction}
        </p>
      )}

      {actionError && (
        <p role="alert" className="mt-5 rounded-lg border border-[#E3A6A6] bg-[#FDF2F2] px-4 py-3 text-sm font-semibold text-[#8C2A2A]">
          {actionError}
        </p>
      )}

      {state.status === 'completed' && continueEnabled && (
        <p className="mt-5 rounded-lg border border-[#9FD3B4] bg-[#F0FAF4] px-4 py-3 text-sm font-semibold text-[#1E6B3A]">
          {S.ready}
        </p>
      )}

      {(state.stale || state.clean_text_stale) && (
        <div className="mt-5 rounded-lg border border-[#E7C46A] bg-[#FFF8E5] px-4 py-3 text-sm text-[#6B4E00]">
          <p className="font-semibold">{state.clean_text_stale ? S.cleanTextStaleBanner : S.staleBanner}</p>
          <p className="mt-1">{S.staleHelp}</p>
        </div>
      )}

      {state.status === 'completed' && !continueEnabled && (
        <p className="mt-5 rounded-lg border border-[#E3A6A6] bg-[#FDF2F2] px-4 py-3 text-sm font-semibold text-[#8C2A2A]">
          {blocker ?? S.notReady}
        </p>
      )}

      <div className="mt-5 rounded-xl border border-[#EDF1F7] bg-[#F8FAFD] p-5">
        <dl className="grid gap-4 sm:grid-cols-2">
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.passages}</dt>
            <dd className="mt-1 text-lg font-bold text-navy">
              {formatTemplate(S.passagesValue, {
                count: formatNumber(run?.chunk_count ?? state.passages_total),
                max: formatNumber(state.max_passages),
              })}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.model}</dt>
            <dd className="mt-1 text-sm font-semibold text-navy">
              {run?.embedding_model ?? adminStrings.documentsPage.notAvailable}
              {run?.embedding_dim ? ` · ${formatTemplate(S.dimensions, { count: run.embedding_dim })}` : ''}
            </dd>
          </div>
          {run?.finished_at && (
            <div className="sm:col-span-2">
              <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.statusLabel}</dt>
              <dd className="mt-1 text-sm">
                {formatTemplate(S.updated, { when: formatActivityWhen(run.finished_at) })}
              </dd>
            </div>
          )}
        </dl>

        {state.status !== 'idle' && run && (
          <div className="mt-4">
            <ul className="mb-4 grid gap-2 sm:grid-cols-2">
              {INDEX_STEP_KEYS.map((key, index) => {
                const current = stepState(key, state);
                return (
                  <li
                    key={key}
                    className={stepClass(current)}
                    aria-current={current === 'active' ? 'step' : undefined}
                  >
                    <span aria-hidden="true" className="index-step-number">
                      {current === 'done' ? '✓' : index + 1}
                    </span>
                    <span>{PHASE_LABELS[key]}</span>
                  </li>
                );
              })}
            </ul>
            <div className="flex flex-wrap items-center justify-between gap-2 text-sm font-semibold text-body">
              <span>{phaseLabel}</span>
              <span className="index-tabular">
                {formatTemplate(S.runProgress, {
                  done: formatNumber(Math.min(run.total, Math.round(animatedDone))),
                  total: formatNumber(run.total),
                })}
              </span>
            </div>
            <ProgressBar
              progress={percent}
              label={statusLabel}
              indeterminate={run.phase_detail === 'loading_model' && run.done === 0}
            />
            <p className="mt-2 text-xs text-slate-500 index-tabular">{Math.round(animatedPercent)}%</p>
            <div className="index-progress-details index-tabular">{detailText || '\u00a0'}</div>
          </div>
        )}

        {state.status === 'idle' && <p className="mt-4 text-sm text-slate-500">{S.empty}</p>}
        {state.is_stub && (
          <p className="mt-4 rounded-lg border border-[#E7C46A] bg-[#FFF8E5] px-4 py-3 text-sm font-semibold text-[#6B4E00]">
            {S.stubNote}
          </p>
        )}
        {running && <p className="mt-3 text-xs text-slate-500">{S.cancelNote}</p>}
      </div>

      {state.warnings.length > 0 && (
        <div className="mt-5 rounded-xl border border-[#E7C46A] bg-[#FFF8E5] px-4 py-3">
          <h3 className="text-sm font-bold text-[#6B4E00]">{S.warningTitle}</h3>
          <ul className="mt-2 space-y-1 text-sm text-[#6B4E00]">
            {state.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </div>
      )}

      <IntegrityPanel integrity={integrity} />

      {state.status === 'completed' && <PassageInspector documentId={state.document_id} />}

      {run?.resumed_from ? (
        <p className="mt-3 text-xs text-slate-500">
          {formatTemplate(S.resumedNote, { count: formatNumber(run.resumed_from) })}
        </p>
      ) : null}

      {!state.can_start && state.status !== 'completed' && !running && (
        <p className="mt-5 text-body font-semibold text-[#6B4E00]">{S.unfinished}</p>
      )}

      <div className="mt-6 flex flex-wrap gap-3">
        <button
          type="button"
          className="primary-button px-5 font-semibold"
          disabled={!state.can_start || busy !== null || running}
          aria-busy={busy === 'start'}
          onClick={() => void start()}
        >
          {busy === 'start'
            ? S.starting
            : state.status === 'completed' || state.status === 'failed' || state.status === 'cancelled'
              ? S.reindex
              : S.start}
        </button>
        {running && state.can_cancel && (
          <button
            type="button"
            className="control-outline px-5 font-semibold"
            disabled={busy !== null}
            aria-busy={busy === 'cancel'}
            onClick={() => void cancel()}
          >
            {busy === 'cancel' ? S.cancelling : S.cancel}
          </button>
        )}
        <button type="button" className="control-outline px-5 font-semibold" onClick={refresh}>
          {S.reload}
        </button>
      </div>

      <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-[#EDF1F7] pt-5">
        <button
          type="button"
          className="control-outline px-5 font-semibold"
          onClick={() => navigate(`/admin/upload/${draft.id}/metadata`)}
        >
          {S.back}
        </button>
        <button
          type="button"
          className="primary-button px-5 font-semibold"
          disabled={!continueEnabled || busy !== null}
          aria-busy={busy === 'continue'}
          title={!continueEnabled ? blocker ?? S.notReady : undefined}
          onClick={() => void continueToSubmit()}
        >
          {busy === 'continue' ? S.continuing : S.continue}
        </button>
      </div>
    </div>
  );
}
