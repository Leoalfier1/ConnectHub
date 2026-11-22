import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import ProgressBar from '../../components/ProgressBar';
import { AdminApiError, adminApi } from '../api';
import { formatActivityWhen, formatNumber, formatTemplate } from '../format';
import { adminStrings } from '../strings';
import type { IndexState, SourceSummary } from '../types';
import NetworkErrorCard from './NetworkErrorCard';

const S = adminStrings.wizard.indexing;

interface IndexingStepProps {
  draft: SourceSummary;
}

const PHASE_LABELS: Record<string, string> = S.phaseLabels;

export default function IndexingStep({ draft }: IndexingStepProps) {
  const navigate = useNavigate();
  const [state, setState] = useState<IndexState | null>(null);
  const [loading, setLoading] = useState(true);
  const [networkError, setNetworkError] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState<'start' | 'cancel' | null>(null);
  const requestRef = useRef<AbortController | null>(null);

  const load = useCallback(
    async (showLoading = false) => {
      requestRef.current?.abort();
      const controller = new AbortController();
      requestRef.current = controller;
      if (showLoading) {
        setLoading(true);
      }
      try {
        const data = await adminApi.getIndex(draft.id, controller.signal);
        setState(data);
        setNetworkError(false);
      } catch (error) {
        if (controller.signal.aborted) {
          return;
        }
        setNetworkError(!(error instanceof AdminApiError));
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [draft.id],
  );

  useEffect(() => {
    void load(true);
    return () => requestRef.current?.abort();
  }, [load]);

  const running = state?.status === 'running';

  useEffect(() => {
    if (!running) {
      return;
    }
    const timer = window.setTimeout(() => {
      void load();
    }, 1500);
    return () => window.clearTimeout(timer);
  }, [running, state?.run?.done, state?.run?.phase, load]);

  const start = async () => {
    setBusy('start');
    setActionError(null);
    try {
      const data = await adminApi.startIndex(draft.id);
      setState(data);
    } catch (error) {
      if (error instanceof AdminApiError) {
        setActionError(error.message || S.startError);
      } else {
        setNetworkError(true);
      }
    } finally {
      setBusy(null);
    }
  };

  const cancel = async () => {
    setBusy('cancel');
    setActionError(null);
    try {
      const data = await adminApi.cancelIndex(draft.id);
      setState(data);
    } catch (error) {
      if (error instanceof AdminApiError) {
        setActionError(error.message || S.cancelError);
      } else {
        setNetworkError(true);
      }
    } finally {
      setBusy(null);
    }
  };

  if (networkError && !state) {
    return <NetworkErrorCard onRetry={() => void load(true)} />;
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
  const percent = run?.percent ?? 0;
  const phaseLabel = run?.phase ? PHASE_LABELS[run.phase] ?? run.phase : '';

  return (
    <div>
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

      {state.status === 'completed' && (
        <p className="mt-5 rounded-lg border border-[#9FD3B4] bg-[#F0FAF4] px-4 py-3 text-sm font-semibold text-[#1E6B3A]">
          {S.ready}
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
            <div className="flex flex-wrap items-center justify-between gap-2 text-sm font-semibold text-body">
              <span>{phaseLabel}</span>
              <span>{formatTemplate(S.runProgress, { done: formatNumber(run.done), total: formatNumber(run.total) })}</span>
            </div>
            <ProgressBar progress={percent} label={statusLabel} />
            <p className="mt-2 text-xs text-slate-500">{percent}%</p>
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
        <button type="button" className="control-outline px-5 font-semibold" onClick={() => void load()}>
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
          disabled={state.status !== 'completed'}
          onClick={() => navigate(`/admin/upload/${draft.id}/submit`)}
        >
          {S.continue}
        </button>
      </div>
    </div>
  );
}
