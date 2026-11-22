import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AdminApiError, adminApi } from '../api';
import { formatActivityWhen, formatNumber, formatTemplate } from '../format';
import { adminStrings } from '../strings';
import type { SourceSummary, SubmissionCheck, SubmissionState } from '../types';
import NetworkErrorCard from './NetworkErrorCard';

const S = adminStrings.wizard.submit;
const DOC = adminStrings.documentsPage;

interface SubmitStepProps {
  draft: SourceSummary;
}

function CheckList({ items }: { items: SubmissionCheck[] }) {
  if (items.length === 0) {
    return null;
  }
  return (
    <ul className="space-y-2">
      {items.map((item) => {
        const style =
          item.status === 'error'
            ? 'border-[#E3A6A6] bg-[#FDF2F2] text-[#8C2A2A]'
            : item.status === 'warning'
              ? 'border-[#E7C46A] bg-[#FFF8E5] text-[#6B4E00]'
              : 'border-[#9FD3B4] bg-[#F0FAF4] text-[#1E6B3A]';
        const label = item.status === 'error' ? S.checkError : item.status === 'warning' ? S.checkWarning : S.checkOk;
        return (
          <li key={`${item.code}-${item.message}`} className={`rounded-lg border px-3 py-2 text-sm ${style}`}>
            <span className="mr-2 text-xs font-bold uppercase tracking-[0.08em]">{label}</span>
            {item.message}
          </li>
        );
      })}
    </ul>
  );
}

export default function SubmitStep({ draft }: SubmitStepProps) {
  const navigate = useNavigate();
  const [state, setState] = useState<SubmissionState | null>(null);
  const [loading, setLoading] = useState(true);
  const [networkError, setNetworkError] = useState(false);
  const [note, setNote] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<AdminApiError | null>(null);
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
        const data = await adminApi.getSubmission(draft.id, controller.signal);
        setState(data);
        setNetworkError(false);
        setError(null);
      } catch (caught) {
        if (controller.signal.aborted) {
          return;
        }
        if (caught instanceof AdminApiError) {
          setError(caught);
        } else {
          setNetworkError(true);
        }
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

  const submit = async () => {
    if (!state) {
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const data = await adminApi.submitForReview(draft.id, {
        note: note.trim() ? note.trim() : null,
        expected_updated_at: state.updated_at,
      });
      setState(data);
    } catch (caught) {
      if (caught instanceof AdminApiError) {
        setError(caught);
        if (caught.code === 'stale_document' || caught.code === 'submission_blocked') {
          void load();
        }
      } else {
        setNetworkError(true);
      }
    } finally {
      setSubmitting(false);
    }
  };

  if (networkError) {
    return <NetworkErrorCard onRetry={() => void load(true)} />;
  }

  if (loading && !state) {
    return <p className="main-copy text-sm">{S.checksLoading}</p>;
  }

  if (!state) {
    return error ? (
      <div className="rounded-xl border border-[#E3A6A6] bg-[#FDF2F2] p-4 text-sm font-semibold text-[#8C2A2A]">
        <p>{error.message || S.submitError}</p>
        <button type="button" className="control-outline mt-3 px-4 font-semibold" onClick={() => void load(true)}>
          {S.reload}
        </button>
      </div>
    ) : null;
  }

  const blockingChecks = state.checks.filter((item) => item.status === 'error');
  const warningChecks = state.checks.filter((item) => item.status === 'warning');
  const indexProblem = state.checks.some((item) => item.status === 'error' && item.code.startsWith('index_'));

  if (state.submitted && state.status !== 'draft') {
    return (
      <div>
        <h2 className="text-xl font-bold text-navy">{S.successTitle}</h2>
        <div className="mt-5 rounded-xl border border-[#9FD3B4] bg-[#F0FAF4] px-5 py-4">
          <p className="text-sm font-semibold text-[#1E6B3A]">
            {state.submission_no
              ? formatTemplate(S.successBody, { number: formatNumber(state.submission_no) })
              : S.successNoNumber}
          </p>
          {state.submitted_at && (
            <p className="mt-1 text-sm text-[#1E6B3A]">{formatActivityWhen(state.submitted_at)}</p>
          )}
        </div>
        <p className="mt-4 text-sm">{S.alreadySubmitted}</p>
        <div className="mt-6 flex flex-wrap gap-3">
          <button type="button" className="primary-button px-5 font-semibold" onClick={() => navigate('/admin/review')}>
            {S.openReview}
          </button>
          <button type="button" className="control-outline px-5 font-semibold" onClick={() => navigate('/admin/documents')}>
            {S.backToDocuments}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-navy">{S.title}</h2>
          <p className="main-copy mt-2 max-w-2xl text-sm">{S.help}</p>
        </div>
        <span className="rounded-full bg-[#F1F5FA] px-4 py-2 text-xs font-bold text-slate-500">{state.status}</span>
      </div>

      {error && (
        <div role="alert" className="mt-5 rounded-lg border border-[#E3A6A6] bg-[#FDF2F2] px-4 py-3 text-sm font-semibold text-[#8C2A2A]">
          <p>{error.message || S.submitError}</p>
          {error.code === 'stale_document' && <p className="mt-1">{S.staleBody}</p>}
          <button type="button" className="control-outline mt-3 px-4 font-semibold" onClick={() => void load()}>
            {error.code === 'stale_document' ? S.staleReload : S.reload}
          </button>
        </div>
      )}

      {blockingChecks.length > 0 && (
        <div className="mt-5 rounded-xl border border-[#E3A6A6] bg-[#FDF2F2] px-4 py-3">
          <h3 className="text-sm font-bold text-[#8C2A2A]">{S.blockingTitle}</h3>
          <div className="mt-2">
            <CheckList items={blockingChecks} />
          </div>
          {indexProblem && (
            <button
              type="button"
              className="control-outline mt-3 px-4 font-semibold"
              onClick={() => navigate(`/admin/upload/${draft.id}/indexing`)}
            >
              {S.goToIndex}
            </button>
          )}
        </div>
      )}

      {warningChecks.length > 0 && (
        <div className="mt-5 rounded-xl border border-[#E7C46A] bg-[#FFF8E5] px-4 py-3">
          <h3 className="text-sm font-bold text-[#6B4E00]">{S.warningTitle}</h3>
          <div className="mt-2">
            <CheckList items={warningChecks} />
          </div>
        </div>
      )}

      <div className="mt-5 rounded-xl border border-[#EDF1F7] bg-[#F8FAFD] p-5">
        <h3 className="text-sm font-bold text-navy">{S.summaryTitle}</h3>
        <dl className="mt-4 grid gap-4 sm:grid-cols-3">
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.summaryPassages}</dt>
            <dd className="mt-1 text-lg font-bold text-navy">{formatNumber(state.passages)}</dd>
          </div>
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.summaryPages}</dt>
            <dd className="mt-1 text-lg font-bold text-navy">{state.page_count ?? DOC.notAvailable}</dd>
          </div>
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.summaryWarnings}</dt>
            <dd className="mt-1 text-lg font-bold text-navy">{formatNumber(state.warnings)}</dd>
          </div>
        </dl>
        {state.checks.length > 0 && state.checks.every((item) => item.status === 'ok') && (
          <p className="mt-4 text-sm font-semibold text-[#1E6B3A]">{S.checkOk}.</p>
        )}
        <div className="mt-4">
          <h4 className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.checksTitle}</h4>
          <div className="mt-2">
            <CheckList items={state.checks.filter((item) => item.status === 'ok')} />
          </div>
        </div>
      </div>

      <div className="mt-5">
        <label htmlFor="submit-note" className="text-sm font-bold text-navy">
          {S.noteLabel}
        </label>
        <p className="mt-1 text-xs text-slate-500">{formatTemplate(S.noteHelp, { count: state.note_max_length })}</p>
        <textarea
          id="submit-note"
          className="control-input mt-2 min-h-[110px] w-full"
          maxLength={state.note_max_length}
          placeholder={S.notePlaceholder}
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
        <p className="mt-1 text-right text-xs text-slate-500">
          {formatTemplate(adminStrings.reviewDetailPage.noteCount, { count: note.length, max: state.note_max_length })}
        </p>
      </div>

      {!state.can_submit && (
        <p className="mt-4 text-sm font-semibold text-[#6B4E00]">
          {indexProblem ? S.indexMissing : S.blockingTitle}
        </p>
      )}

      <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-[#EDF1F7] pt-5">
        <button
          type="button"
          className="control-outline px-5 font-semibold"
          onClick={() => navigate(`/admin/upload/${draft.id}/indexing`)}
        >
          {adminStrings.wizard.back}
        </button>
        <button
          type="button"
          className="primary-button px-5 font-semibold"
          disabled={!state.can_submit || submitting}
          aria-busy={submitting}
          onClick={() => void submit()}
        >
          {submitting ? S.submitting : S.submit}
        </button>
      </div>
    </div>
  );
}
