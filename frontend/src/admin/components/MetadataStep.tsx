import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { adminApi, AdminApiError } from '../api';
import NetworkErrorCard from '../components/NetworkErrorCard';
import WizardFooterButtons from '../components/WizardFooterButtons';
import { formatTemplate } from '../format';
import { setDraftSavedFlash, sourceErrorFields, sourceErrorMessage } from '../sourceErrors';
import { adminStrings } from '../strings';
import type { SourceMetadataResponse, SourceSummary } from '../types';

const S = adminStrings.wizard;
const M = S.metadata;

interface FormState {
  service_id: string;
  doc_category: string;
  office_code: string;
  document_date: string;
  fees: string;
  processing_time: string;
  valid_from: string;
  valid_until: string;
  source_url: string;
  requirements: string;
  conditions: string;
  replaceVersion: string;
}

function emptyForm(): FormState {
  return {
    service_id: '',
    doc_category: '',
    office_code: '',
    document_date: '',
    fees: '',
    processing_time: '',
    valid_from: '',
    valid_until: '',
    source_url: '',
    requirements: '',
    conditions: '',
    replaceVersion: '',
  };
}

function asText(value: unknown): string {
  if (value == null) {
    return '';
  }
  if (Array.isArray(value)) {
    return value.map(asText).filter(Boolean).join('\n');
  }
  return String(value);
}

function allowedHttpsUrl(value: string): boolean {
  try {
    const url = new URL(value);
    const host = url.hostname.toLowerCase().replace(/\.$/, '');
    return url.protocol === 'https:' && (host === 'gov.ph' || host.endsWith('.gov.ph'));
  } catch {
    return false;
  }
}

interface MetadataStepProps {
  draft: SourceSummary;
  onSaved: (wizardStep: number) => void;
}

export default function MetadataStep({ draft, onSaved }: MetadataStepProps) {
  const navigate = useNavigate();
  const [metadata, setMetadata] = useState<SourceMetadataResponse | null>(null);
  const [form, setForm] = useState<FormState>(emptyForm);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serverError, setServerError] = useState('');
  const [stale, setStale] = useState(false);
  const [networkError, setNetworkError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [savingMode, setSavingMode] = useState<'draft' | 'continue' | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const initialForm = useRef('');

  const load = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setNetworkError(false);
      setServerError('');
      try {
        const response = await adminApi.getMetadata(draft.id, signal);
        setMetadata(response);
        const saved = response.values as Record<string, unknown>;
        const suggested = response.suggestions as Record<string, unknown>;
        const value = (key: string) => asText(saved[key] ?? suggested[key]);
        const next: FormState = {
          service_id: value('service_id'),
          doc_category: value('doc_category'),
          office_code: value('office_code'),
          document_date: value('document_date').slice(0, 10),
          fees: value('fees'),
          processing_time: value('processing_time'),
          valid_from: value('valid_from').slice(0, 10),
          valid_until: value('valid_until').slice(0, 10),
          source_url: value('source_url') || draft.source_url || '',
          requirements: value('requirements'),
          conditions: value('conditions'),
          replaceVersion: '',
        };
        setForm(next);
        initialForm.current = JSON.stringify(next);
        setErrors({});
        setStale(false);
      } catch (caught) {
        if (caught instanceof DOMException && caught.name === 'AbortError') {
          return;
        }
        const message = sourceErrorMessage(caught, S.loadError);
        if (message === S.networkError) {
          setNetworkError(true);
        } else {
          setServerError(message);
        }
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [draft.id, draft.source_url],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load, reloadToken]);

  const dirty = JSON.stringify(form) !== initialForm.current;

  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => {
      if (!dirty) {
        return;
      }
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  const update = (key: keyof FormState, value: string) => {
    setForm((current) => ({ ...current, [key]: value }));
    setErrors((current) => ({ ...current, [key]: '', server: '' }));
    setStale(false);
  };

  const validate = (): Record<string, string> => {
    const next: Record<string, string> = {};
    const required: (keyof FormState)[] = [
      'service_id',
      'doc_category',
      'office_code',
      'document_date',
      'fees',
      'processing_time',
      'valid_from',
      'valid_until',
      'source_url',
      'requirements',
    ];
    required.forEach((key) => {
      if (!form[key].trim()) {
        next[key] = M.required;
      }
    });
    if (form.document_date && Number.isNaN(Date.parse(form.document_date))) {
      next.document_date = M.invalidDate;
    }
    if (form.valid_from && Number.isNaN(Date.parse(form.valid_from))) {
      next.valid_from = M.invalidDate;
    }
    if (form.valid_until && Number.isNaN(Date.parse(form.valid_until))) {
      next.valid_until = M.invalidDate;
    }
    if (form.valid_from && form.valid_until && form.valid_until < form.valid_from) {
      next.valid_until = M.dateOrder;
    }
    if (!metadata?.source_url_locked && form.source_url && !allowedHttpsUrl(form.source_url)) {
      next.source_url = M.invalidUrl;
    }
    if (form.fees.length > 200) {
      next.fees = formatTemplate(M.fieldLength, { count: 200 });
    }
    if (form.processing_time.length > 200) {
      next.processing_time = formatTemplate(M.fieldLength, { count: 200 });
    }
    if (form.conditions.length > 1000) {
      next.conditions = formatTemplate(M.fieldLength, { count: 1000 });
    }
    const requirements = form.requirements
      .split(/[;\n]/)
      .map((item) => item.trim().replace(/;$/, ''))
      .filter(Boolean);
    if (requirements.length < 1 || requirements.length > 30) {
      next.requirements = M.requirementCount;
    }
    return next;
  };

  const buildValues = (mode: 'draft' | 'continue'): Record<string, unknown> => {
    const requirements = form.requirements
      .split(/[;\n]/)
      .map((item) => item.trim().replace(/;$/, ''))
      .filter(Boolean);
    const all: Record<string, unknown> = {
      service_id: form.service_id,
      doc_category: form.doc_category,
      office_code: form.office_code,
      document_date: form.document_date,
      fees: form.fees,
      processing_time: form.processing_time,
      valid_from: form.valid_from,
      valid_until: form.valid_until,
      source_url: metadata?.source_url_locked ? undefined : form.source_url,
      requirements,
      conditions: form.conditions,
      replaces_document_id: form.replaceVersion || undefined,
    };
    if (mode === 'continue') {
      return Object.fromEntries(Object.entries(all).filter(([, value]) => value !== undefined));
    }
    return Object.fromEntries(
      Object.entries(all).filter(([, value]) => value !== undefined && value !== '' && !(Array.isArray(value) && value.length === 0)),
    );
  };

  const save = async (mode: 'draft' | 'continue') => {
    if (!metadata) {
      return;
    }
    setServerError('');
    setStale(false);
    if (mode === 'continue') {
      const nextErrors = validate();
      setErrors(nextErrors);
      if (Object.keys(nextErrors).length > 0) {
        setServerError(M.errorSummary);
        return;
      }
    } else {
      setErrors({});
    }
    setSavingMode(mode);
    try {
      const response = await adminApi.saveMetadata(draft.id, {
        values: buildValues(mode),
        mode,
        expected_updated_at: metadata.updated_at,
      });
      setMetadata(response);
      initialForm.current = JSON.stringify(form);
      if (mode === 'continue') {
        onSaved(response.wizard_step);
        navigate(`/admin/upload/${draft.id}/indexing`);
      } else {
        setDraftSavedFlash();
        navigate('/admin/documents');
      }
    } catch (caught) {
      if (caught instanceof AdminApiError && caught.code === 'stale_document') {
        setStale(true);
        return;
      }
      setErrors(sourceErrorFields(caught));
      setServerError(sourceErrorMessage(caught, M.saveError));
    } finally {
      setSavingMode(null);
    }
  };

  const suggested = (key: string) => metadata?.suggested_keys.includes(key) ?? false;
  const serviceOptions = metadata?.lookups.services ?? [];
  const officeOptions = metadata?.lookups.offices ?? [];
  const categoryOptions = metadata?.lookups.categories ?? [];

  const field = (key: keyof FormState, label: string, control: ReactNode, required = false) => (
    <div>
      <label htmlFor={`metadata-${key}`} className="block text-sm font-bold text-navy">
        {label}
        {required && <span className="ml-1 text-[#B42318]">*</span>}
      </label>
      <div className="mt-2">{control}</div>
      {suggested(key) && <p className="mt-1 text-xs text-slate-500">{M.suggested}</p>}
      {errors[key] && (
        <p className="mt-1 text-sm font-semibold text-[#B42318]" role="alert">
          {errors[key]}
        </p>
      )}
    </div>
  );

  return (
    <div>
      <h2 className="text-xl font-bold text-navy">{M.title}</h2>
      <p className="main-copy mt-1 text-sm">{M.help}</p>

      {networkError ? (
        <div className="mt-5">
          <NetworkErrorCard onRetry={() => setReloadToken((token) => token + 1)} />
        </div>
      ) : loading ? (
        <p className="main-copy mt-5 text-sm" aria-live="polite">{S.loadError}</p>
      ) : !metadata ? (
        <div className="mt-5 rounded-lg border border-[#F5C6C6] bg-[#FDECEC] p-4 text-sm font-semibold text-[#B42318]" role="alert">
          {serverError || S.loadError}
        </div>
      ) : (
        <div className="mt-6">
          {(serverError || Object.keys(errors).length > 0) && (
            <div className="mb-5 rounded-lg border border-[#F5C6C6] bg-[#FDECEC] p-4 text-sm font-semibold text-[#B42318]" role="alert">
              {serverError || M.errorSummary}
            </div>
          )}
          {stale && (
            <div className="mb-5 rounded-lg border border-[#F5C6C6] bg-[#FDECEC] p-4" role="alert">
              <p className="font-bold text-[#B42318]">{M.staleTitle}</p>
              <p className="mt-1 text-sm">{M.staleBody}</p>
              <button
                type="button"
                className="control-outline mt-3 px-4 py-2 font-semibold"
                onClick={() => setReloadToken((token) => token + 1)}
              >
                {M.reload}
              </button>
            </div>
          )}
          {metadata.version_note && (
            <label className="mb-5 flex items-start gap-3 rounded-lg border border-[#E3C77A] bg-[#FFF8E6] p-4 text-sm">
              <input
                type="checkbox"
                className="mt-1"
                checked={form.replaceVersion === metadata.version_note.replaces.id}
                onChange={(event) => update('replaceVersion', event.target.checked ? metadata.version_note?.replaces.id ?? '' : '')}
              />
              <span>{formatTemplate(M.replaces, { title: metadata.version_note.replaces.title })}</span>
            </label>
          )}
          {metadata.warnings?.map((warning) => (
            <p key={warning.code} className="mb-4 rounded-lg border border-[#E3C77A] bg-[#FFF8E6] p-3 text-sm font-semibold text-body">
              {warning.message}
            </p>
          ))}

          <div className="grid gap-5 md:grid-cols-2">
            {field('service_id', M.service, (
              <select
                id="metadata-service_id"
                className="control-outline w-full px-3 py-2 text-sm"
                value={form.service_id}
                onChange={(event) => update('service_id', event.target.value)}
              >
                <option value="">—</option>
                {serviceOptions.map((service) => (
                  <option key={service.id} value={service.id}>{service.name}</option>
                ))}
              </select>
            ), true)}
            {field('doc_category', M.category, (
              <select
                id="metadata-doc_category"
                className="control-outline w-full px-3 py-2 text-sm"
                value={form.doc_category}
                onChange={(event) => update('doc_category', event.target.value)}
              >
                <option value="">—</option>
                {categoryOptions.map((category) => (
                  <option key={category.code} value={category.code}>{category.name}</option>
                ))}
              </select>
            ), true)}
            {field('office_code', M.office, (
              <select
                id="metadata-office_code"
                className="control-outline w-full px-3 py-2 text-sm"
                value={form.office_code}
                onChange={(event) => update('office_code', event.target.value)}
              >
                <option value="">—</option>
                {officeOptions.map((office) => (
                  <option key={office.code} value={office.code}>{office.name}</option>
                ))}
              </select>
            ), true)}
            {field('document_date', M.issueDate, (
              <input
                id="metadata-document_date"
                type="date"
                className="control-outline w-full px-3 py-2 text-sm"
                value={form.document_date}
                onChange={(event) => update('document_date', event.target.value)}
              />
            ), true)}
            {field('fees', M.fees, (
              <input
                id="metadata-fees"
                className="control-outline w-full px-3 py-2 text-sm"
                maxLength={200}
                value={form.fees}
                onChange={(event) => update('fees', event.target.value)}
              />
            ), true)}
            {field('processing_time', M.processingTime, (
              <input
                id="metadata-processing_time"
                className="control-outline w-full px-3 py-2 text-sm"
                maxLength={200}
                value={form.processing_time}
                onChange={(event) => update('processing_time', event.target.value)}
              />
            ), true)}
            {field('valid_from', M.validFrom, (
              <input
                id="metadata-valid_from"
                type="date"
                className="control-outline w-full px-3 py-2 text-sm"
                value={form.valid_from}
                onChange={(event) => update('valid_from', event.target.value)}
              />
            ), true)}
            {field('valid_until', M.validUntil, (
              <input
                id="metadata-valid_until"
                type="date"
                className="control-outline w-full px-3 py-2 text-sm"
                value={form.valid_until}
                onChange={(event) => update('valid_until', event.target.value)}
              />
            ), true)}
            <div className="md:col-span-2">
              {field('source_url', M.sourceUrl, (
                <input
                  id="metadata-source_url"
                  type="url"
                  className="control-outline w-full px-3 py-2 text-sm"
                  value={form.source_url}
                  disabled={metadata.source_url_locked}
                  onChange={(event) => update('source_url', event.target.value)}
                />
              ), true)}
            </div>
            <div className="md:col-span-2">
              {field('requirements', M.requirements, (
                <textarea
                  id="metadata-requirements"
                  rows={5}
                  className="control-outline w-full px-3 py-2 text-sm"
                  value={form.requirements}
                  onChange={(event) => update('requirements', event.target.value)}
                />
              ), true)}
              <p className="mt-1 text-xs text-slate-500">{M.requirementsHelp}</p>
            </div>
            <div className="md:col-span-2">
              {field('conditions', M.conditions, (
                <textarea
                  id="metadata-conditions"
                  rows={3}
                  maxLength={1000}
                  className="control-outline w-full px-3 py-2 text-sm"
                  value={form.conditions}
                  onChange={(event) => update('conditions', event.target.value)}
                />
              ))}
            </div>
          </div>

          <WizardFooterButtons
            backLabel={S.back}
            nextLabel={S.continue}
            saveLabel={S.saveExit}
            busyLabel={S.saveExitBusy}
            busy={savingMode === 'continue'}
            saveBusy={savingMode === 'draft'}
            onBack={() => navigate(`/admin/upload/${draft.id}/extraction`)}
            onNext={() => void save('continue')}
            onSave={() => void save('draft')}
          />
        </div>
      )}
    </div>
  );
}
