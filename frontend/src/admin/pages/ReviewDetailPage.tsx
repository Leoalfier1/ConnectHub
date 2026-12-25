import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { AdminApiError, adminApi, reviewPageUrl } from '../api';
import Dialog from '../components/Dialog';
import NetworkErrorCard from '../components/NetworkErrorCard';
import { formatActivityWhen, formatAdminDate, formatNumber, formatTemplate } from '../format';
import { approvedReviewFlash, setReviewFlash } from '../reviewFlash';
import { adminStrings } from '../strings';
import type {
  DecisionAction,
  DecisionFieldPayload,
  FieldSuggestion,
  ReviewDetail,
  ReviewField,
  ReviewPassageResponse,
  SubmissionCheck,
} from '../types';
import { useAdminHead } from '../useAdminHead';

const S = adminStrings.reviewDetailPage;
const PAGE_SIZE = 20;
const NOTE_MAX = 2000;

interface FieldForm {
  requirements: string;
  officeName: string;
  officeLocation: string;
  feesAmount: string;
  feesNote: string;
  processing_time: string;
  conditions: string;
}

const EMPTY_FORM: FieldForm = {
  requirements: '',
  officeName: '',
  officeLocation: '',
  feesAmount: '',
  feesNote: '',
  processing_time: '',
  conditions: '',
};

function textValue(value: unknown): string {
  if (typeof value === 'string') {
    return value;
  }
  if (typeof value === 'number') {
    return String(value);
  }
  return '';
}

function buildForm(fields: ReviewField[]): FieldForm {
  const form = { ...EMPTY_FORM };
  fields.forEach((field) => {
    if (field.key === 'requirements') {
      form.requirements = Array.isArray(field.value)
        ? field.value.filter((item): item is string => typeof item === 'string').join('\n')
        : textValue(field.value);
    } else if (field.key === 'office') {
      const value = (field.value ?? {}) as Record<string, unknown>;
      form.officeName = textValue(value.name);
      form.officeLocation = textValue(value.location);
    } else if (field.key === 'fees') {
      const value = (field.value ?? {}) as Record<string, unknown>;
      form.feesAmount = textValue(value.amount);
      form.feesNote = textValue(value.note);
    } else if (field.key === 'processing_time') {
      form.processing_time = textValue(field.value);
    } else if (field.key === 'conditions') {
      form.conditions = textValue(field.value);
    }
  });
  return form;
}

function checkStyle(status: SubmissionCheck['status']): string {
  if (status === 'error') {
    return 'border-[#E3A6A6] bg-[#FDF2F2] text-[#8C2A2A]';
  }
  if (status === 'warning') {
    return 'border-[#E7C46A] bg-[#FFF8E5] text-[#6B4E00]';
  }
  return 'border-[#9FD3B4] bg-[#F0FAF4] text-[#1E6B3A]';
}

function checkLabel(status: SubmissionCheck['status']): string {
  if (status === 'error') {
    return adminStrings.wizard.submit.checkError;
  }
  if (status === 'warning') {
    return adminStrings.wizard.submit.checkWarning;
  }
  return adminStrings.wizard.submit.checkOk;
}

function historyLabel(action: string): string {
  if (action === 'submitted') {
    return S.statusSubmitted;
  }
  if (action === 'approved') {
    return S.statusApproved;
  }
  if (action === 'changes_requested') {
    return S.statusChangesRequested;
  }
  if (action === 'rejected') {
    return S.statusRejected;
  }
  return S.statusUnknown;
}

export default function ReviewDetailPage() {
  useAdminHead(S.title);
  const { documentId = '' } = useParams<{ documentId: string }>();
  const navigate = useNavigate();
  const [detail, setDetail] = useState<ReviewDetail | null>(null);
  const [form, setForm] = useState<FieldForm>(EMPTY_FORM);
  const [loading, setLoading] = useState(true);
  const [networkError, setNetworkError] = useState(false);
  const [loadError, setLoadError] = useState<AdminApiError | null>(null);
  const [pageNumber, setPageNumber] = useState(1);
  const [previewError, setPreviewError] = useState(false);
  const [passages, setPassages] = useState<ReviewPassageResponse | null>(null);
  const [passageQuery, setPassageQuery] = useState('');
  const [passagePage, setPassagePage] = useState(1);
  const [passagesLoading, setPassagesLoading] = useState(false);
  const [pendingAction, setPendingAction] = useState<DecisionAction | null>(null);
  const [note, setNote] = useState('');
  const [noteError, setNoteError] = useState<string | null>(null);
  const [decisionError, setDecisionError] = useState<AdminApiError | null>(null);
  const [deciding, setDeciding] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const [reindexError, setReindexError] = useState<string | null>(null);
  const detailRequest = useRef<AbortController | null>(null);
  const passageRequest = useRef<AbortController | null>(null);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      detailRequest.current?.abort();
      const controller = new AbortController();
      detailRequest.current = controller;
      if (signal) {
        signal.addEventListener('abort', () => controller.abort(), { once: true });
      }
      setLoading(true);
      try {
        const data = await adminApi.getReview(documentId, controller.signal);
        setDetail(data);
        setForm(buildForm(data.fields));
        setLoadError(null);
        setNetworkError(false);
      } catch (caught) {
        if (controller.signal.aborted) {
          return;
        }
        if (caught instanceof AdminApiError) {
          setLoadError(caught);
        } else {
          setNetworkError(true);
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [documentId],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => {
      controller.abort();
      detailRequest.current?.abort();
    };
  }, [load]);

  useEffect(() => {
    if (!documentId || loadError) {
      return;
    }
    const timer = window.setTimeout(() => {
      passageRequest.current?.abort();
      const controller = new AbortController();
      passageRequest.current = controller;
      setPassagesLoading(true);
      adminApi
        .getReviewPassages(
          documentId,
          { q: passageQuery.trim(), page: passagePage, page_size: PAGE_SIZE },
          controller.signal,
        )
        .then((data) => {
          setPassages(data);
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            setPassages(null);
          }
        })
        .finally(() => {
          if (!controller.signal.aborted) {
            setPassagesLoading(false);
          }
        });
    }, 250);
    return () => {
      window.clearTimeout(timer);
      passageRequest.current?.abort();
    };
  }, [documentId, passageQuery, passagePage, loadError]);

  const fieldByKey = useMemo(() => {
    const map = new Map<string, ReviewField>();
    detail?.fields.forEach((field) => map.set(field.key, field));
    return map;
  }, [detail]);

  const closeDecision = useCallback(() => {
    if (!deciding) {
      setPendingAction(null);
    }
  }, [deciding]);

  if (networkError) {
    return <NetworkErrorCard onRetry={() => void load()} />;
  }

  if (loading && !detail) {
    return <p className="main-copy text-body" aria-live="polite">{S.loading}</p>;
  }

  if (loadError) {
    return (
      <div>
        <Link to="/admin/review" className="text-body font-semibold text-navy underline-offset-4 hover:underline">
          {S.back}
        </Link>
        <div className="card-surface mt-4 rounded-xl p-6">
          <h1 className="text-3xl font-bold text-navy">
            {loadError.code === 'not_pending' ? S.notFoundTitle : S.loadError}
          </h1>
          <p className="main-copy mt-2 text-body">
            {loadError.code === 'not_pending' ? S.notFoundBody : loadError.message}
          </p>
          {loadError.code !== 'not_pending' && (
            <button type="button" className="control-outline mt-4 px-4 font-semibold" onClick={() => void load()}>
              {S.tryAgain}
            </button>
          )}
        </div>
      </div>
    );
  }

  if (!detail) {
    return null;
  }

  const doc = detail.document;
  const pageCount = doc.page_count ?? 0;
  const blockingChecks = detail.checks.filter((item) => item.status === 'error');
  const approvalBlockers = detail.approval_blockers ?? [];
  const decisionReasons = decisionError
    ? Object.keys(decisionError.fields).length > 0
      ? Object.values(decisionError.fields)
      : [decisionError.message || S.decideError]
    : Array.from(
        new Set([
          ...approvalBlockers.map((item) => item.message),
          ...blockingChecks.map((item) => item.message),
        ]),
      );

  const openDecision = (action: DecisionAction) => {
    setPendingAction(action);
    setNote('');
    setNoteError(null);
    setDecisionError(null);
  };

  const fieldPayload = (): DecisionFieldPayload[] => {
    const fields: DecisionFieldPayload[] = [];
    const evidence = (key: string) => fieldByKey.get(key)?.evidence_chunk_id ?? null;
    const requirements = form.requirements
      .split(/\r?\n|;/)
      .map((item) => item.trim())
      .filter(Boolean);
    if (requirements.length > 0) {
      fields.push({
        field_key: 'requirements',
        value: requirements,
        evidence_chunk_id: evidence('requirements'),
      });
    }
    if (form.officeName.trim()) {
      fields.push({
        field_key: 'office',
        value: { name: form.officeName.trim(), location: form.officeLocation.trim() },
        evidence_chunk_id: evidence('office'),
      });
    }
    if (form.feesAmount.trim()) {
      fields.push({
        field_key: 'fees',
        value: { amount: form.feesAmount.trim(), note: form.feesNote.trim() },
        evidence_chunk_id: evidence('fees'),
      });
    }
    if (form.processing_time.trim()) {
      fields.push({
        field_key: 'processing_time',
        value: form.processing_time.trim(),
        evidence_chunk_id: evidence('processing_time'),
      });
    }
    if (form.conditions.trim()) {
      fields.push({
        field_key: 'conditions',
        value: form.conditions.trim(),
        evidence_chunk_id: evidence('conditions'),
      });
    }
    return fields;
  };

  const decide = async () => {
    if (!pendingAction) {
      return;
    }
    const trimmed = note.trim();
    if (pendingAction !== 'approved' && trimmed.length < 5) {
      setNoteError(S.noteRequired);
      return;
    }
    setDeciding(true);
    setDecisionError(null);
    try {
      const response = await adminApi.decideReview(documentId, {
        action: pendingAction,
        note: trimmed ? trimmed : null,
        expected_updated_at: doc.updated_at,
        fields: fieldPayload(),
      });
      const flash =
        pendingAction === 'approved'
          ? approvedReviewFlash()
          : {
              message:
                pendingAction === 'changes_requested'
                  ? adminStrings.reviewQueuePage.flashChanges
                  : adminStrings.reviewQueuePage.flashRejected,
            };
      setReviewFlash(flash.message || response.message, flash.linkTo, flash.linkLabel);
      navigate('/admin/review');
    } catch (caught) {
      if (caught instanceof AdminApiError) {
        setDecisionError(caught);
      } else {
        setNetworkError(true);
      }
    } finally {
      setDeciding(false);
    }
  };

  const reindex = async () => {
    setReindexing(true);
    setReindexError(null);
    try {
      await adminApi.reindexReview(documentId);
      setReviewFlash(S.reindexStarted);
      navigate('/admin/review');
    } catch (caught) {
      if (caught instanceof AdminApiError) {
        setReindexError(caught.message || S.reindexError);
      } else {
        setNetworkError(true);
      }
    } finally {
      setReindexing(false);
    }
  };

  const actionCopy =
    pendingAction === 'approved'
      ? { title: S.confirmApproveTitle, body: S.confirmApproveBody, help: S.approveNoteHelp, confirm: S.confirmApprove }
      : pendingAction === 'changes_requested'
        ? { title: S.confirmChangesTitle, body: S.confirmChangesBody, help: S.changesNoteHelp, confirm: S.confirm }
        : { title: S.confirmRejectTitle, body: S.confirmRejectBody, help: S.rejectNoteHelp, confirm: S.confirm };

  const from = passages && passages.total > 0 ? (passages.page - 1) * passages.page_size + 1 : 0;
  const to = passages ? Math.min(passages.page * passages.page_size, passages.total) : 0;

  return (
    <div>
      <Link to="/admin/review" className="text-body font-semibold text-navy underline-offset-4 hover:underline">
        {S.back}
      </Link>

      <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-slate-500">{S.breadcrumb}</p>
          <h1 className="mt-2 text-3xl font-bold text-navy">{doc.title}</h1>
          <p className="main-copy mt-2 text-body">{S.subtitle}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {doc.is_sample && (
            <span className="rounded-full bg-[#F1F5FA] px-4 py-2 text-xs font-bold uppercase tracking-[0.08em] text-slate-500">
              {S.sampleBadge}
            </span>
          )}
          <span className="rounded-full bg-[#EAF1FB] px-4 py-2 text-xs font-bold text-navy">{doc.status}</span>
        </div>
      </div>

      <section className="card-surface mt-6 rounded-xl p-5">
        <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.service}</dt>
            <dd className="mt-1 text-body font-semibold text-navy">{doc.service_name || adminStrings.documentsPage.notAvailable}</dd>
          </div>
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.office}</dt>
            <dd className="mt-1 text-body font-semibold text-navy">{doc.office_name || adminStrings.documentsPage.notAvailable}</dd>
          </div>
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.category}</dt>
            <dd className="mt-1 text-sm text-body">{doc.doc_category || adminStrings.documentsPage.notAvailable}</dd>
          </div>
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.dates}</dt>
            <dd className="mt-1 text-sm text-body">
              {S.effectiveDate} {doc.effective_date ? formatAdminDate(doc.effective_date) : S.noDate}
              {' · '}
              {S.validUntil} {doc.validity_until ? formatAdminDate(doc.validity_until) : S.noDate}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.source}</dt>
            <dd className="mt-1 text-sm text-body">
              {doc.source_url ? (
                <a href={doc.source_url} target="_blank" rel="noreferrer" className="font-semibold text-navy underline-offset-4 hover:underline">
                  {S.openSource}
                </a>
              ) : (
                S.fileSource
              )}
            </dd>
          </div>
          <div className="sm:col-span-2">
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.submittedBy}</dt>
            <dd className="mt-1 text-sm text-body">
              {detail.submission?.actor_name
                ? formatTemplate(S.submittedByName, { name: detail.submission.actor_name })
                : adminStrings.documentsPage.notAvailable}
              {detail.submission?.submitted_at
                ? ` ${formatTemplate(S.submittedAt, { when: formatActivityWhen(detail.submission.submitted_at) })}`
                : ''}
            </dd>
          </div>
        </dl>
        {detail.submission?.note && (
          <div className="mt-4 rounded-lg border border-[#EDF1F7] bg-[#F1F5FA] px-4 py-3">
            <h2 className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.submissionNote}</h2>
            <p className="mt-1 whitespace-pre-wrap text-sm text-body">{detail.submission.note}</p>
          </div>
        )}
        <dl className="mt-4 grid gap-4 sm:grid-cols-3">
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.passages}</dt>
            <dd className="mt-1 text-lg font-bold text-navy">{formatNumber(detail.passages_total)}</dd>
          </div>
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.pages}</dt>
            <dd className="mt-1 text-lg font-bold text-navy">{pageCount || adminStrings.documentsPage.notAvailable}</dd>
          </div>
          <div>
            <dt className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.warnings}</dt>
            <dd className="mt-1 text-lg font-bold text-navy">{formatNumber(detail.warnings)}</dd>
          </div>
        </dl>
        {(doc.source_format || doc.ocr?.used) && (
          <div className="mt-4 flex flex-wrap gap-2">
            {doc.source_format && (
              <span className="notice-pill notice-pill--blue inline-block px-3 py-1 text-xs font-bold">
                {formatTemplate(S.sourceFormat, { format: doc.source_format })}
              </span>
            )}
            {doc.ocr?.used && (
              <span className="notice-pill notice-pill--amber inline-block px-3 py-1 text-xs font-bold">
                {S.ocrTag}
              </span>
            )}
            {doc.ocr?.used && (
              <span
                className={`notice-pill inline-block px-3 py-1 text-xs font-bold ${
                  doc.ocr.verified ? 'notice-pill--green' : 'notice-pill--amber'
                }`}
              >
                {doc.ocr.verified ? S.ocrVerifiedTag : S.ocrUnverifiedTag}
              </span>
            )}
          </div>
        )}
        {detail.index?.is_stub && (
          <p className="mt-4 rounded-lg border border-[#E7C46A] bg-[#FFF8E5] px-4 py-3 text-body font-semibold text-[#6B4E00]">
            {S.stubNote}
          </p>
        )}
        {detail.integrity && detail.integrity.checks?.length > 0 && (
          <div
            className={`mt-4 rounded-lg border px-4 py-3 ${
              detail.integrity.ok
                ? 'border-[#9FD3B4] bg-[#F0FAF4]'
                : 'border-[#E3A6A6] bg-[#FDF2F2]'
            }`}
          >
            <h2 className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">
              {S.indexIntegrityTitle}
            </h2>
            {detail.chunker_version && (
              <p className="mt-1 text-xs text-slate-500">
                {formatTemplate(S.indexChunker, { version: detail.chunker_version })}
              </p>
            )}
            <p className={`mt-1 text-sm font-semibold ${detail.integrity.ok ? 'text-[#1E6B3A]' : 'text-[#8C2A2A]'}`}>
              {detail.integrity.ok
                ? detail.integrity.warnings?.length
                  ? formatTemplate(S.indexIntegrityWarning, {
                      checks: detail.integrity.warnings.join(', '),
                    })
                  : S.indexIntegrityOk
                : formatTemplate(S.indexIntegrityFailed, {
                    checks: (detail.integrity.failed ?? []).join(', ') || 'unknown',
                  })}
            </p>
            {typeof detail.integrity.coverage === 'number' && (
              <p className="mt-1 text-xs text-slate-500">
                {adminStrings.wizard.indexing.integrityCoverage}:{' '}
                {(detail.integrity.coverage * 100).toFixed(1)}%
              </p>
            )}
          </div>
        )}
        {doc.extraction && (
          <div className="mt-4 rounded-lg border border-[#EDF1F7] bg-[#F8FAFD] px-4 py-3">
            <h2 className="text-xs font-bold uppercase tracking-[0.12em] text-slate-500">{S.extractionTitle}</h2>
            <p className="mt-1 text-sm text-body">
              {formatTemplate(S.extractionRevision, { revision: doc.extraction.revision })}
              {' · '}
              {doc.extraction.edited && doc.extraction.edited_by
                ? formatTemplate(S.extractionEdited, {
                    name: doc.extraction.edited_by,
                    when: formatActivityWhen(doc.extraction.edited_at || doc.updated_at),
                  })
                : S.extractionNotEdited}
            </p>
            <p className="mt-1 text-sm text-body">
              {doc.extraction.confirmed_at && doc.extraction.confirmed_by_name
                ? formatTemplate(S.extractionConfirmed, {
                    name: doc.extraction.confirmed_by_name,
                    when: formatActivityWhen(doc.extraction.confirmed_at),
                  })
                : S.extractionNotConfirmed}
            </p>
            {doc.extraction.issues.length > 0 && (
              <p className="mt-1 text-sm">
                {formatTemplate(S.extractionIssues, { count: doc.extraction.issues.length })}
              </p>
            )}
            {detail.checks.some((item) => item.code === 'index_stale') && (
              <div className="mt-2">
                <p className="text-body font-semibold text-[#8C2A2A]">{S.extractionStale}</p>
                <button
                  type="button"
                  className="control-outline mt-2 px-3 py-1 text-xs font-semibold"
                  disabled={reindexing}
                  onClick={() => void reindex()}
                >
                  {reindexing ? S.reindexing : S.reindex}
                </button>
                {reindexError && <p className="mt-1 text-xs">{reindexError}</p>}
              </div>
            )}
          </div>
        )}
      </section>

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)]">
        <div>
          <section className="card-surface rounded-xl p-5">
            <h2 className="text-xl font-bold text-navy">{S.fieldsTitle}</h2>
            <p className="mt-1 text-body text-slate-500">{S.fieldsHelp}</p>
            {detail.suggestions_stale && (
              <p className="mt-3 rounded-lg border border-[#E7C46A] bg-[#FFF8E5] p-3 text-sm font-semibold text-[#6B4E00]">
                {S.staleSuggestions}
              </p>
            )}

            <div className="mt-5 space-y-5">
              <div>
                <label htmlFor="field-requirements" className="text-body font-bold text-navy">
                  {adminStrings.wizard.metadata.requirements}
                </label>
                <p className="mt-1 text-xs text-slate-500">{S.requirementsHelp}</p>
                <textarea
                  id="field-requirements"
                  className="control-input mt-2 min-h-[110px] w-full"
                  value={form.requirements}
                  onChange={(event) => setForm({ ...form, requirements: event.target.value })}
                />
                <Evidence field={fieldByKey.get('requirements')} />
                <Provenance suggestion={detail.field_suggestions?.requirements} />
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="field-office-name" className="text-body font-bold text-navy">{S.officeName}</label>
                  <input
                    id="field-office-name"
                    className="control-input mt-2 w-full"
                    value={form.officeName}
                    onChange={(event) => setForm({ ...form, officeName: event.target.value })}
                  />
                </div>
                <div>
                  <label htmlFor="field-office-location" className="text-body font-bold text-navy">{S.officeLocation}</label>
                  <input
                    id="field-office-location"
                    className="control-input mt-2 w-full"
                    value={form.officeLocation}
                    onChange={(event) => setForm({ ...form, officeLocation: event.target.value })}
                  />
                </div>
              </div>
              <Evidence field={fieldByKey.get('office')} />
              <Provenance suggestion={detail.field_suggestions?.issuing_office} />

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="field-fees-amount" className="text-body font-bold text-navy">{S.feesAmount}</label>
                  <input
                    id="field-fees-amount"
                    className="control-input mt-2 w-full"
                    value={form.feesAmount}
                    onChange={(event) => setForm({ ...form, feesAmount: event.target.value })}
                  />
                </div>
                <div>
                  <label htmlFor="field-fees-note" className="text-body font-bold text-navy">{S.feesNote}</label>
                  <input
                    id="field-fees-note"
                    className="control-input mt-2 w-full"
                    value={form.feesNote}
                    onChange={(event) => setForm({ ...form, feesNote: event.target.value })}
                  />
                </div>
              </div>
              <Evidence field={fieldByKey.get('fees')} />
              <Provenance suggestion={detail.field_suggestions?.fees} />

              <div>
                <label htmlFor="field-processing" className="text-body font-bold text-navy">{S.processingTime}</label>
                <textarea
                  id="field-processing"
                  className="control-input mt-2 min-h-[80px] w-full"
                  value={form.processing_time}
                  onChange={(event) => setForm({ ...form, processing_time: event.target.value })}
                />
                <Evidence field={fieldByKey.get('processing_time')} />
                <Provenance suggestion={detail.field_suggestions?.processing_time} />
              </div>

              <div>
                <label htmlFor="field-conditions" className="text-body font-bold text-navy">{S.conditions}</label>
                <textarea
                  id="field-conditions"
                  className="control-input mt-2 min-h-[80px] w-full"
                  value={form.conditions}
                  onChange={(event) => setForm({ ...form, conditions: event.target.value })}
                />
                <Evidence field={fieldByKey.get('conditions')} />
                <Provenance suggestion={detail.field_suggestions?.conditions} />
              </div>
            </div>
          </section>

          <section className="card-surface mt-6 rounded-xl p-5">
            <div className="admin-toolbar items-end justify-between">
              <div className="admin-cell-wrap">
                <h2 className="text-xl font-bold text-navy">{S.passagesTitle}</h2>
                <p className="mt-1 text-body text-slate-500">
                  {passages
                    ? formatTemplate(S.passagesShowing, { from, to, total: passages.total })
                    : adminStrings.wizard.submit.checksLoading}
                </p>
              </div>
              <div className="admin-toolbar-input">
                <label htmlFor="passage-search" className="sr-only">{S.passagesSearch}</label>
                <input
                  id="passage-search"
                  type="search"
                  className="control-input w-full"
                  placeholder={S.passagesPlaceholder}
                  value={passageQuery}
                  onChange={(event) => {
                    setPassageQuery(event.target.value);
                    setPassagePage(1);
                  }}
                />
              </div>
            </div>

            {passagesLoading && !passages ? (
              <p className="mt-4 text-body text-slate-500">{adminStrings.wizard.submit.checksLoading}</p>
            ) : passages && passages.items.length === 0 ? (
              <p className="mt-4 text-body text-slate-500">{S.passageEmpty}</p>
            ) : (
              passages && (
                <ul className="mt-4 space-y-3">
                  {passages.items.map((passage) => (
                    <li key={passage.id} id={`passage-${passage.id}`} className="rounded-lg border border-[#EDF1F7] bg-[#F1F5FA] p-4">
                      <p className="text-xs font-bold uppercase tracking-[0.1em] text-slate-500">
                        {formatTemplate(S.passagePage, { page: passage.page_number })}
                        {passage.section ? ` · ${formatTemplate(S.passageSection, { section: passage.section })}` : ''}
                        {passage.kind ? ` · ${formatTemplate(S.passageKind, { kind: passage.kind })}` : ''}
                        {passage.chunker_version
                          ? ` · ${formatTemplate(S.passageChunker, { version: passage.chunker_version })}`
                          : ''}
                      </p>
                      <p className="mt-2 whitespace-pre-wrap text-sm text-body">{passage.content}</p>
                      {passage.field_keys && passage.field_keys.length > 0 && (
                        <p className="mt-2 text-xs text-slate-500">
                          {formatTemplate(S.passageFields, { fields: passage.field_keys.join(', ') })}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              )
            )}

            {passages && passages.total_pages > 1 && (
              <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  className="control-outline px-3 py-2 text-body font-semibold"
                  disabled={passages.page <= 1}
                  onClick={() => setPassagePage(passages.page - 1)}
                >
                  {S.previous}
                </button>
                <span className="text-body text-slate-500">
                  {passages.page} / {passages.total_pages}
                </span>
                <button
                  type="button"
                  className="control-outline px-3 py-2 text-body font-semibold"
                  disabled={passages.page >= passages.total_pages}
                  onClick={() => setPassagePage(passages.page + 1)}
                >
                  {S.next}
                </button>
              </div>
            )}
          </section>
        </div>

        <div>
          <section className="card-surface rounded-xl p-5">
            <h2 className="text-xl font-bold text-navy">{S.previewTitle}</h2>
            {doc.has_original_file && pageCount > 0 ? (
              <div className="mt-4">
                {previewError ? (
                  <p className="rounded-lg border border-[#EDF1F7] bg-[#F8FAFD] px-4 py-6 text-sm text-slate-500">
                    {S.previewUnavailable}
                  </p>
                ) : (
                  <img
                    key={`${doc.id}-${pageNumber}`}
                    src={reviewPageUrl(doc.id, pageNumber)}
                    alt={formatTemplate(S.previewPageOf, { page: pageNumber, total: pageCount })}
                    className="w-full rounded-lg border border-[#EDF1F7] bg-white"
                    onError={() => setPreviewError(true)}
                  />
                )}
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                  <button
                    type="button"
                    className="control-outline px-3 py-2 text-body font-semibold"
                    disabled={pageNumber <= 1}
                    onClick={() => {
                      setPreviewError(false);
                      setPageNumber((value) => Math.max(1, value - 1));
                    }}
                  >
                    {S.previewPrevious}
                  </button>
                  <span className="text-body text-slate-500">
                    {formatTemplate(S.previewPageOf, { page: pageNumber, total: pageCount })}
                  </span>
                  <button
                    type="button"
                    className="control-outline px-3 py-2 text-body font-semibold"
                    disabled={pageNumber >= pageCount}
                    onClick={() => {
                      setPreviewError(false);
                      setPageNumber((value) => Math.min(pageCount, value + 1));
                    }}
                  >
                    {S.previewNext}
                  </button>
                </div>
              </div>
            ) : (
              <p className="mt-4 rounded-lg border border-[#EDF1F7] bg-[#F8FAFD] px-4 py-6 text-sm text-slate-500">
                {S.previewUnavailable}
              </p>
            )}
          </section>

          <section className="card-surface mt-6 rounded-xl p-5">
            <h2 className="text-xl font-bold text-navy">{S.checksTitle}</h2>
            {detail.checks.length === 0 ? (
              <p className="mt-2 text-sm text-body">{S.checksPassed}</p>
            ) : (
              <ul className="mt-3 space-y-2">
                {detail.checks.map((item) => (
                  <li key={`${item.code}-${item.message}`} className={`rounded-lg border px-3 py-2 text-body ${checkStyle(item.status)}`}>
                    <span className="mr-2 text-xs font-bold uppercase tracking-[0.08em]">{checkLabel(item.status)}</span>
                    {item.message}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="card-surface mt-6 rounded-xl p-5">
            <h2 className="text-xl font-bold text-navy">{S.decisionTitle}</h2>
            <p className="mt-1 text-body text-slate-500">{S.decisionHelp}</p>
            {detail.self_approval.same_actor && (
              <p className="mt-3 rounded-lg border border-[#E7C46A] bg-[#FFF8E5] px-3 py-2 text-body font-semibold text-[#6B4E00]">
                {detail.self_approval.allowed ? S.selfApprovalAllowed : S.selfApproval}
              </p>
            )}
            {(detail.blocking || approvalBlockers.length > 0 || decisionError) && (
              <div role="alert" className="mt-3 rounded-lg border border-[#E3A6A6] bg-[#FDF2F2] px-3 py-2 text-body font-semibold text-[#8C2A2A]">
                <p>{S.beforeApproving}</p>
                <ul className="mt-2 list-disc space-y-1 pl-5">
                  {decisionReasons.map((reason, index) => (
                    <li key={`${reason}-${index}`}>{reason}</li>
                  ))}
                </ul>
                {decisionError?.code === 'stale_document' && (
                  <button type="button" className="control-outline mt-2 px-3 py-1 text-xs font-semibold" onClick={() => void load()}>
                    {S.reload}
                  </button>
                )}
                {approvalBlockers.some(
                  (item) => item.code === 'embeddings_missing' || item.code === 'index_not_fresh',
                ) && (
                  <button
                    type="button"
                    className="control-outline mt-2 px-3 py-1 text-xs font-semibold"
                    disabled={reindexing}
                    aria-busy={reindexing}
                    onClick={() => void reindex()}
                  >
                    {reindexing ? S.reindexing : S.reindex}
                  </button>
                )}
                {reindexError && <p className="mt-2 text-xs">{reindexError}</p>}
              </div>
            )}
            <div className="mt-4 flex flex-col gap-2">
              <button
                type="button"
                className="primary-button px-4 font-semibold"
                disabled={detail.blocking || approvalBlockers.length > 0 || !detail.self_approval.allowed}
                onClick={() => openDecision('approved')}
              >
                {S.approve}
              </button>
              <button
                type="button"
                className="control-outline px-4 font-semibold"
                onClick={() => openDecision('changes_requested')}
              >
                {S.requestChanges}
              </button>
              <button
                type="button"
                className="control-outline px-4 font-semibold text-[#8C2A2A]"
                onClick={() => openDecision('rejected')}
              >
                {S.reject}
              </button>
            </div>
            {blockingChecks.length > 0 && (
              <p className="mt-3 text-xs font-semibold text-[#8C2A2A]">
                {formatTemplate(S.blockingCount, { count: blockingChecks.length })}
              </p>
            )}
          </section>

          <section className="card-surface mt-6 rounded-xl p-5">
            <h2 className="text-xl font-bold text-navy">{S.historyTitle}</h2>
            {detail.history.length === 0 ? (
              <p className="mt-2 text-sm text-body">{S.historyEmpty}</p>
            ) : (
              <ol className="mt-3 space-y-3">
                {detail.history.map((item) => (
                  <li key={item.id} className="border-l-2 border-[#EDF1F7] pl-3">
                    <p className="text-body font-semibold text-navy">
                      {formatTemplate(S.historyNo, { number: item.submission_no })} · {historyLabel(item.action)}
                    </p>
                    <p className="mt-1 text-xs text-slate-500">
                      {item.actor_name} · {formatActivityWhen(item.created_at)}
                    </p>
                    <p className="mt-1 whitespace-pre-wrap text-sm text-body">{item.note || S.noNote}</p>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>
      </div>

      {pendingAction && (
        <Dialog
          title={actionCopy.title}
          onClose={closeDecision}
          footer={
            <>
              <button
                type="button"
                className="control-outline px-4 font-semibold"
                disabled={deciding}
                onClick={closeDecision}
              >
                {S.cancel}
              </button>
              <button
                type="button"
                className="primary-button px-4 font-semibold"
                disabled={deciding}
                aria-busy={deciding}
                onClick={() => void decide()}
              >
                {deciding ? S.deciding : actionCopy.confirm}
              </button>
            </>
          }
        >
          <p className="text-sm text-body">{actionCopy.body}</p>
          <label htmlFor="decision-note" className="mt-4 block text-body font-bold text-navy">
            {S.decisionNote}
          </label>
          <p className="mt-1 text-xs text-slate-500">{actionCopy.help}</p>
          <textarea
            id="decision-note"
            className="control-input mt-2 min-h-[110px] w-full"
            maxLength={NOTE_MAX}
            placeholder={S.notePlaceholder}
            value={note}
            onChange={(event) => {
              setNote(event.target.value);
              setNoteError(null);
            }}
          />
          <p className="mt-1 text-right text-xs text-slate-500">
            {formatTemplate(adminStrings.reviewDetailPage.noteCount, { count: note.length, max: NOTE_MAX })}
          </p>
          {noteError && <p className="mt-2 text-body font-semibold text-[#8C2A2A]">{noteError}</p>}
          {decisionError && (
            <p className="mt-2 text-body font-semibold text-[#8C2A2A]">{decisionError.message || S.decideError}</p>
          )}
        </Dialog>
      )}
    </div>
  );
}

function Provenance({ suggestion }: { suggestion: FieldSuggestion | undefined }) {
  if (!suggestion) {
    return null;
  }
  if (suggestion.confirmed_absent) {
    return <p className="mt-1 text-xs font-semibold text-slate-500">{S.confirmedAbsent}</p>;
  }
  if (suggestion.admin_set) {
    return <p className="mt-1 text-xs font-semibold text-slate-500">{S.adminSet}</p>;
  }
  if (suggestion.status === 'not_found') {
    return null;
  }
  return (
    <p className="mt-1 text-xs text-slate-500">
      {formatTemplate(S.provenance, {
        method: suggestion.method,
        confidence: Math.round(suggestion.confidence * 100),
      })}
    </p>
  );
}

function Evidence({ field }: { field: ReviewField | undefined }) {
  if (!field) {
    return null;
  }
  if (!field.citation) {
    return <p className="mt-2 text-xs text-slate-500">{S.noEvidence}</p>;
  }
  return (
    <p className="mt-2 rounded-lg bg-[#F1F5FA] px-3 py-2 text-xs text-body">
      {formatTemplate(S.evidence, { section: field.citation.section ?? '—', page: field.citation.page_number })}
      {field.status === 'missing' ? ` · ${S.noEvidence}` : ''}
    </p>
  );
}
