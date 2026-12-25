import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { adminApi, AdminApiError } from '../api';
import {
  filterComboboxOptions,
  findExactComboboxOption,
  findNearComboboxOption,
  officeComboboxOptions,
  serviceComboboxOptions,
  type ComboboxOption,
} from '../combobox';
import Combobox from '../components/Combobox';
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
  service_text: string;
  doc_category: string;
  category_text: string;
  office_code: string;
  office_text: string;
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

interface DuplicateState {
  field: 'service' | 'office';
  message: string;
  existing: string;
}

interface CategoryRow {
  code: string;
  name: string;
}

const FORM_FIELD: Record<string, string> = {
  service_id: 'service',
  doc_category: 'document_category',
  office_code: 'issuing_office',
  document_date: 'document_date',
  fees: 'fees',
  processing_time: 'processing_time',
  valid_from: 'valid_from',
  valid_until: 'valid_until',
  source_url: 'source_link',
  requirements: 'requirements',
  conditions: 'conditions',
};

const LEGACY_KEY: Record<string, string> = {
  service: 'service_id',
  document_category: 'doc_category',
  issuing_office: 'office_code',
  document_date: 'document_date',
  fees: 'fees',
  processing_time: 'processing_time',
  valid_from: 'valid_from',
  valid_until: 'valid_until',
  source_link: 'source_url',
  requirements: 'requirements',
  conditions: 'conditions',
};

function emptyForm(): FormState {
  return {
    service_id: '',
    service_text: '',
    doc_category: '',
    category_text: '',
    office_code: '',
    office_text: '',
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

function serviceOptionsFrom(rows: SourceMetadataResponse['lookups']['services']): ComboboxOption[] {
  return serviceComboboxOptions(rows);
}

function officeOptionsFrom(rows: SourceMetadataResponse['lookups']['offices']): ComboboxOption[] {
  return officeComboboxOptions(rows);
}

function categoryOptionsFrom(rows: CategoryRow[], sourceKind: string): ComboboxOption[] {
  const typeLabel = sourceKind === 'webpage' ? M.webType : M.pdfType;
  return rows.map((row) => ({
    value: row.code,
    label: `${typeLabel} · ${row.name}`,
    aliases: [row.name, `${typeLabel} ${row.name}`],
  }));
}

function optionLabel(options: ComboboxOption[], value: string): string {
  return options.find((option) => option.value === value)?.label ?? value;
}

function validTypedLookup(value: string): boolean {
  if (!value.trim() || value.length > 120) {
    return false;
  }
  return !Array.from(value).some((character) => {
    const code = character.charCodeAt(0);
    return code <= 31 || code === 127;
  });
}

interface MetadataStepProps {
  draft: SourceSummary;
  onSaved: (wizardStep: number) => void;
  onNotice: (message: string) => void;
}

export default function MetadataStep({ draft, onSaved, onNotice }: MetadataStepProps) {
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
  const [duplicate, setDuplicate] = useState<DuplicateState | null>(null);
  const [absent, setAbsent] = useState<Record<string, boolean>>({});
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
        const structured = response.field_suggestions ?? {};
        const suggested: Record<string, unknown> = { ...(response.suggestions as Record<string, unknown>) };
        const absentState: Record<string, boolean> = {};
        for (const [field, suggestion] of Object.entries(structured)) {
          const legacyKey = LEGACY_KEY[field];
          if (!legacyKey) {
            continue;
          }
          absentState[field] = Boolean(suggestion.confirmed_absent);
          if (
            !absentState[field]
            && suggestion.value != null
            && suggestion.status !== 'not_found'
            && suggested[legacyKey] == null
          ) {
            suggested[legacyKey] = suggestion.value;
          }
        }
        const isAbsent = (key: string) => Boolean(absentState[FORM_FIELD[key]]);
        const value = (key: string) => (isAbsent(key) ? '' : asText(saved[key] ?? suggested[key]));
        const services = serviceOptionsFrom(response.lookups.services);
        const offices = officeOptionsFrom(response.lookups.offices);
        const categories = categoryOptionsFrom(response.lookups.categories, draft.source_kind);

        const savedServiceId = asText(saved.service_id);
        const suggestedServiceId = asText(suggested.service_id);
        const savedServiceText = asText(saved.service_name_text);
        let serviceId = '';
        let serviceText = '';
        if (isAbsent('service_id')) {
          serviceId = '';
        } else if (savedServiceId) {
          serviceId = savedServiceId;
          serviceText = optionLabel(services, savedServiceId);
        } else if (savedServiceText) {
          serviceId = savedServiceText;
          serviceText = savedServiceText;
        } else if (suggestedServiceId) {
          serviceId = suggestedServiceId;
          serviceText = optionLabel(services, suggestedServiceId);
        }

        const savedOfficeCode = asText(saved.office_code);
        const suggestedOfficeCode = asText(suggested.office_code);
        const savedOfficeText = asText(saved.office_name_text);
        let officeCode = '';
        let officeText = '';
        if (isAbsent('office_code')) {
          officeCode = '';
        } else if (savedOfficeCode) {
          officeCode = savedOfficeCode;
          officeText = optionLabel(offices, savedOfficeCode);
        } else if (savedOfficeText) {
          officeCode = savedOfficeText;
          officeText = savedOfficeText;
        } else if (suggestedOfficeCode) {
          officeCode = suggestedOfficeCode;
          officeText = optionLabel(offices, suggestedOfficeCode);
        }

        const categoryValue = value('doc_category');
        const next: FormState = {
          service_id: serviceId,
          service_text: isAbsent('service_id') ? '' : serviceText,
          doc_category: categoryValue,
          category_text: isAbsent('doc_category') ? '' : optionLabel(categories, categoryValue),
          office_code: officeCode,
          office_text: isAbsent('office_code') ? '' : officeText,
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
        setAbsent(absentState);
        initialForm.current = JSON.stringify(next);
        setErrors({});
        setStale(false);
        setDuplicate(null);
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
    [draft.id, draft.source_kind, draft.source_url],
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
    const errorKey = key === 'service_id' ? 'service' : key === 'office_code' ? 'office' : key;
    setForm((current) => ({ ...current, [key]: value }));
    setErrors((current) => ({ ...current, [errorKey]: '', server: '' }));
    setStale(false);
    if (key === 'service_id' || key === 'office_code' || key === 'doc_category') {
      setDuplicate((current) => {
        const field = key === 'service_id' ? 'service' : key === 'office_code' ? 'office' : null;
        return current && current.field === field ? null : current;
      });
    }
  };

  const updatePair = (
    valueKey: keyof FormState,
    textKey: keyof FormState,
    value: string,
    text: string,
  ) => {
    const errorKey = valueKey === 'service_id' ? 'service' : valueKey === 'office_code' ? 'office' : valueKey;
    setForm((current) => ({ ...current, [valueKey]: value, [textKey]: text }));
    setErrors((current) => ({ ...current, [errorKey]: '', server: '' }));
    setStale(false);
    setDuplicate((current) => {
      const field = valueKey === 'service_id' ? 'service' : valueKey === 'office_code' ? 'office' : null;
      return current && current.field === field ? null : current;
    });
  };

  const toggleAbsent = (key: keyof FormState, fieldName: string, checked: boolean) => {
    setAbsent((current) => ({ ...current, [fieldName]: checked }));
    if (!checked) {
      return;
    }
    if (key === 'service_id') {
      updatePair('service_id', 'service_text', '', '');
    } else if (key === 'office_code') {
      updatePair('office_code', 'office_text', '', '');
    } else if (key === 'doc_category') {
      updatePair('doc_category', 'category_text', '', '');
    } else {
      update(key, '');
    }
  };

  const absentToggle = (key: keyof FormState, fieldName: string) => (
    <label className="mt-2 flex items-start gap-2 text-xs text-slate-600">
      <input
        type="checkbox"
        className="mt-0.5"
        checked={Boolean(absent[fieldName])}
        onChange={(event) => toggleAbsent(key, fieldName, event.target.checked)}
      />
      <span>
        {M.notInDocument}
        {absent[fieldName] && <span className="ml-1 text-slate-500">({M.emptyValue})</span>}
      </span>
    </label>
  );

  const validate = (): Record<string, string> => {
    const next: Record<string, string> = {};
    const absentFor = (key: string) => Boolean(absent[FORM_FIELD[key]]);
    const serviceSelected = serviceOptions.some((option) => option.value === form.service_id);
    const officeSelected = officeOptions.some((option) => option.value === form.office_code);
    if (!absentFor('service_id')) {
      if (!form.service_id.trim()) {
        next.service = M.required;
      } else if (!serviceSelected && !validTypedLookup(form.service_text)) {
        next.service = M.invalidName;
      }
    }
    if (!absentFor('doc_category')) {
      if (!form.doc_category.trim()) {
        next.doc_category = M.required;
      } else if (!categoryOptions.some((option) => option.value === form.doc_category)) {
        next.doc_category = M.invalidCategory;
      }
    }
    if (!absentFor('office_code')) {
      if (!form.office_code.trim()) {
        next.office = M.required;
      } else if (!officeSelected && !validTypedLookup(form.office_text)) {
        next.office = M.invalidName;
      }
    }

    const required: (keyof FormState)[] = [
      'document_date',
      'fees',
      'processing_time',
      'valid_from',
      'valid_until',
      'source_url',
      'requirements',
      'conditions',
    ];
    required.forEach((key) => {
      if (!absentFor(key) && !form[key].trim()) {
        next[key] = M.required;
      }
    });
    if (!absentFor('document_date') && form.document_date && Number.isNaN(Date.parse(form.document_date))) {
      next.document_date = M.invalidDate;
    }
    if (!absentFor('valid_from') && form.valid_from && Number.isNaN(Date.parse(form.valid_from))) {
      next.valid_from = M.invalidDate;
    }
    if (!absentFor('valid_until') && form.valid_until && Number.isNaN(Date.parse(form.valid_until))) {
      next.valid_until = M.invalidDate;
    }
    if (
      !absentFor('valid_from')
      && !absentFor('valid_until')
      && form.valid_from
      && form.valid_until
      && form.valid_until < form.valid_from
    ) {
      next.valid_until = M.dateOrder;
    }
    if (
      !absentFor('source_url')
      && !metadata?.source_url_locked
      && form.source_url
      && !allowedHttpsUrl(form.source_url)
    ) {
      next.source_url = M.invalidUrl;
    }
    if (!absentFor('fees') && form.fees.length > 200) {
      next.fees = formatTemplate(M.fieldLength, { count: 200 });
    }
    if (!absentFor('processing_time') && form.processing_time.length > 200) {
      next.processing_time = formatTemplate(M.fieldLength, { count: 200 });
    }
    if (!absentFor('conditions') && form.conditions.length > 1000) {
      next.conditions = formatTemplate(M.fieldLength, { count: 1000 });
    }
    const requirements = form.requirements
      .split(/[;\n]/)
      .map((item) => item.trim().replace(/;$/, ''))
      .filter(Boolean);
    if (!absentFor('requirements') && (requirements.length < 1 || requirements.length > 30)) {
      next.requirements = M.requirementCount;
    }
    return next;
  };

  const absentFieldNames = () => Object.entries(absent).filter(([, value]) => value).map(([field]) => field);

  const buildValues = (mode: 'draft' | 'continue'): Record<string, unknown> => {
    const requirements = form.requirements
      .split(/[;\n]/)
      .map((item) => item.trim().replace(/;$/, ''))
      .filter(Boolean);
    const serviceSelected = serviceOptions.find((option) => option.value === form.service_id);
    const officeSelected = officeOptions.find((option) => option.value === form.office_code);
    const all: Record<string, unknown> = {
      [serviceSelected ? 'service_id' : 'service_name_text']: serviceSelected ? form.service_id : form.service_text,
      doc_category: form.doc_category,
      [officeSelected ? 'office_code' : 'office_name_text']: officeSelected ? form.office_code : form.office_text,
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
    const absentLegacy = new Set(absentFieldNames().map((field) => LEGACY_KEY[field]).filter(Boolean));
    for (const key of Object.keys(all)) {
      if (absentLegacy.has(key)) {
        delete all[key];
      }
    }
    if (absentLegacy.has('service_id')) {
      delete all.service_name_text;
    }
    if (absentLegacy.has('office_code')) {
      delete all.office_name_text;
    }
    if (mode === 'continue') {
      return Object.fromEntries(Object.entries(all).filter(([, value]) => value !== undefined));
    }
    return Object.fromEntries(
      Object.entries(all).filter(([, value]) => value !== undefined && value !== '' && !(Array.isArray(value) && value.length === 0)),
    );
  };

  const save = async (mode: 'draft' | 'continue', confirmService = false, confirmOffice = false) => {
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
      const confirmedAbsent = absentFieldNames();
      const response = await adminApi.saveMetadata(draft.id, {
        values: buildValues(mode),
        mode,
        expected_updated_at: metadata.updated_at,
        confirm_new_service: confirmService,
        confirm_new_office: confirmOffice,
        confirm_absent: Object.fromEntries(confirmedAbsent.map((field) => [field, true])),
      });
      setMetadata(response);
      const nextAbsent: Record<string, boolean> = {};
      for (const [field, status] of Object.entries(response.field_status ?? {})) {
        if (status === 'admin_confirmed_absent') {
          nextAbsent[field] = true;
        }
      }
      setAbsent(nextAbsent);
      initialForm.current = JSON.stringify(form);
      setDuplicate(null);
      const notes: string[] = [];
      if (response.service_created) {
        notes.push(M.serviceCreatedNote);
      }
      if (response.office_created) {
        notes.push(M.officeCreatedNote);
      }
      if (notes.length > 0) {
        onNotice(notes.join(' '));
      }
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
      if (caught instanceof AdminApiError && caught.code === 'possible_duplicate') {
        const fields = sourceErrorFields(caught);
        const field = fields.service ? 'service' : 'office';
        const message = fields[field] || caught.message;
        setErrors(fields);
        setDuplicate({
          field,
          message,
          existing: message.replace(/^Similar to existing:\s*/i, ''),
        });
      } else {
        setErrors(sourceErrorFields(caught));
      }
      setServerError(sourceErrorMessage(caught, M.saveError));
    } finally {
      setSavingMode(null);
    }
  };

  const suggested = (key: string) => metadata?.suggested_keys.includes(key) ?? false;
  const serviceOptions = metadata?.lookups.services ? serviceOptionsFrom(metadata.lookups.services) : [];
  const officeOptions = metadata?.lookups.offices ? officeOptionsFrom(metadata.lookups.offices) : [];
  const categoryOptions = metadata?.lookups.categories
    ? categoryOptionsFrom(metadata.lookups.categories, draft.source_kind)
    : [];
  const serviceExact = findExactComboboxOption(serviceOptions, form.service_text);
  const serviceNear = findNearComboboxOption(serviceOptions, form.service_text);
  const officeExact = findExactComboboxOption(officeOptions, form.office_text);
  const officeNear = findNearComboboxOption(officeOptions, form.office_text);
  const serviceHint = !serviceExact && serviceNear ? (
    <button
      type="button"
      className="underline"
      onClick={() => updatePair('service_id', 'service_text', serviceNear.value, serviceNear.label)}
    >
      {formatTemplate(M.useExistingHint, { name: serviceNear.label })}
    </button>
  ) : !serviceExact && form.service_text.trim() && validTypedLookup(form.service_text) ? (
    formatTemplate(M.newServiceHint, { name: form.service_text.trim() })
  ) : null;
  const officeHint = !officeExact && officeNear ? (
    <button
      type="button"
      className="underline"
      onClick={() => updatePair('office_code', 'office_text', officeNear.value, officeNear.label)}
    >
      {formatTemplate(M.useExistingHint, { name: officeNear.description ?? officeNear.label })}
    </button>
  ) : !officeExact && form.office_text.trim() && validTypedLookup(form.office_text) ? (
    formatTemplate(M.newOfficeHint, { name: form.office_text.trim() })
  ) : null;

  const field = (
    key: keyof FormState,
    label: string,
    control: ReactNode,
    required = false,
    absentField?: string,
  ) => {
    const isAbsent = absentField ? Boolean(absent[absentField]) : false;
    return (
      <div>
        <label htmlFor={`metadata-${key}`} className="block text-sm font-bold text-navy">
          {label}
          {required && !isAbsent && <span className="ml-1 text-[#B42318]">*</span>}
        </label>
        <div className="mt-2">{control}</div>
        {isAbsent && <p className="mt-1 text-xs font-semibold text-slate-500">{M.fieldAbsent}</p>}
        {absentField && absentToggle(key, absentField)}
        {suggested(key) && !isAbsent && <p className="mt-1 text-xs text-slate-500">{M.suggested}</p>}
        {errors[key] && (
          <p className="mt-1 text-sm font-semibold text-[#B42318]" role="alert">
            {errors[key]}
          </p>
        )}
      </div>
    );
  };

  const duplicatePanel = duplicate && (
    <div className="mb-5 rounded-lg border border-[#E3C77A] bg-[#FFF8E6] p-4 text-sm" role="alert">
      <p className="font-bold text-body">{duplicate.message}</p>
      <div className="mt-3 flex flex-wrap gap-3">
        <button
          type="button"
          className="control-outline px-4 py-2 font-semibold"
          onClick={() => {
            const options = duplicate.field === 'service' ? serviceOptions : officeOptions;
            const match = filterComboboxOptions(options, duplicate.existing)[0] ?? options.find((option) => (
              option.label === duplicate.existing || option.description === duplicate.existing
            ));
            if (match) {
              if (duplicate.field === 'service') {
                updatePair('service_id', 'service_text', match.value, match.label);
              } else {
                updatePair('office_code', 'office_text', match.value, match.label);
              }
            }
          }}
        >
          {M.duplicateUseExisting}
        </button>
        <button
          type="button"
          className="primary-button px-4 py-2 font-semibold"
          onClick={() => void save(
            'continue',
            duplicate.field === 'service',
            duplicate.field === 'office',
          )}
        >
          {M.duplicateCreateAnyway}
        </button>
      </div>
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
          {duplicatePanel}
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

          {metadata.prefilled && (
            <p className="mb-4 rounded-lg border border-[#BFD3F2] bg-[#EDF4FF] p-3 text-sm font-semibold text-body">
              {M.prefilled}
            </p>
          )}

          <div className="grid gap-5 md:grid-cols-2">
            <div>
              <Combobox
                id="metadata-service_id"
                label={M.service}
                required
                value={form.service_id}
                text={form.service_text}
                options={serviceOptions}
                onChange={(value, text) => updatePair('service_id', 'service_text', value, text)}
                error={errors.service}
                hint={absent.service ? undefined : serviceHint}
                note={suggested('service_id') && !absent.service ? M.suggested : undefined}
                maxLength={120}
                disabled={Boolean(absent.service)}
              />
              {absent.service && <p className="mt-1 text-xs font-semibold text-slate-500">{M.fieldAbsent}</p>}
              {absentToggle('service_id', 'service')}
            </div>
            <div>
              <Combobox
                id="metadata-doc_category"
                label={M.category}
                required
                value={form.doc_category}
                text={form.category_text}
                options={categoryOptions}
                onChange={(value, text) => updatePair('doc_category', 'category_text', value, text)}
                error={errors.doc_category}
                note={suggested('doc_category') && !absent.document_category ? M.suggested : undefined}
                disabled={Boolean(absent.document_category)}
              />
              {absent.document_category && <p className="mt-1 text-xs font-semibold text-slate-500">{M.fieldAbsent}</p>}
              {absentToggle('doc_category', 'document_category')}
            </div>
            <div>
              <Combobox
                id="metadata-office_code"
                label={M.office}
                required
                value={form.office_code}
                text={form.office_text}
                options={officeOptions}
                onChange={(value, text) => updatePair('office_code', 'office_text', value, text)}
                error={errors.office}
                hint={absent.issuing_office ? undefined : officeHint}
                note={suggested('office_code') && !absent.issuing_office ? M.suggested : undefined}
                maxLength={120}
                disabled={Boolean(absent.issuing_office)}
              />
              {absent.issuing_office && <p className="mt-1 text-xs font-semibold text-slate-500">{M.fieldAbsent}</p>}
              {absentToggle('office_code', 'issuing_office')}
            </div>
            {field('document_date', M.issueDate, (
              <input
                id="metadata-document_date"
                type="date"
                className="control-outline w-full px-3 py-2 text-sm"
                value={form.document_date}
                disabled={Boolean(absent.document_date)}
                onChange={(event) => update('document_date', event.target.value)}
              />
            ), true, 'document_date')}
            {field('fees', M.fees, (
              <input
                id="metadata-fees"
                className="control-outline w-full px-3 py-2 text-sm"
                maxLength={200}
                value={form.fees}
                disabled={Boolean(absent.fees)}
                onChange={(event) => update('fees', event.target.value)}
              />
            ), true, 'fees')}
            {field('processing_time', M.processingTime, (
              <input
                id="metadata-processing_time"
                className="control-outline w-full px-3 py-2 text-sm"
                maxLength={200}
                value={form.processing_time}
                disabled={Boolean(absent.processing_time)}
                onChange={(event) => update('processing_time', event.target.value)}
              />
            ), true, 'processing_time')}
            {field('valid_from', M.validFrom, (
              <input
                id="metadata-valid_from"
                type="date"
                className="control-outline w-full px-3 py-2 text-sm"
                value={form.valid_from}
                disabled={Boolean(absent.valid_from)}
                onChange={(event) => update('valid_from', event.target.value)}
              />
            ), true, 'valid_from')}
            {field('valid_until', M.validUntil, (
              <input
                id="metadata-valid_until"
                type="date"
                className="control-outline w-full px-3 py-2 text-sm"
                value={form.valid_until}
                disabled={Boolean(absent.valid_until)}
                onChange={(event) => update('valid_until', event.target.value)}
              />
            ), true, 'valid_until')}
            <div className="md:col-span-2">
              {field('source_url', M.sourceUrl, (
                <input
                  id="metadata-source_url"
                  type="url"
                  className="control-outline w-full px-3 py-2 text-sm"
                  value={form.source_url}
                  disabled={metadata.source_url_locked || Boolean(absent.source_link)}
                  onChange={(event) => update('source_url', event.target.value)}
                />
              ), true, 'source_link')}
            </div>
            <div className="md:col-span-2">
              {field('requirements', M.requirements, (
                <textarea
                  id="metadata-requirements"
                  rows={5}
                  className="control-outline w-full px-3 py-2 text-sm"
                  value={form.requirements}
                  disabled={Boolean(absent.requirements)}
                  onChange={(event) => update('requirements', event.target.value)}
                />
              ), true, 'requirements')}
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
                  disabled={Boolean(absent.conditions)}
                  onChange={(event) => update('conditions', event.target.value)}
                />
              ), true, 'conditions')}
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
