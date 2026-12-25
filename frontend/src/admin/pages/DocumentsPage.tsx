import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { adminApi, AdminApiError } from '../api';
import { officeComboboxOptions, serviceComboboxOptions } from '../combobox';
import Combobox from '../components/Combobox';
import Dialog from '../components/Dialog';
import FilterMenu from '../components/FilterMenu';
import FlashNotice from '../components/FlashNotice';
import { formatAdminDate, formatTemplate } from '../format';
import { consumeDraftSavedFlash } from '../sourceErrors';
import { adminStrings } from '../strings';
import type {
  AdminDocumentDetail,
  AdminDocumentItem,
  AdminDocumentListResponse,
  AdminDocumentUpdate,
  AdminLookups,
} from '../types';
import { useAdminHead } from '../useAdminHead';

const PAGE_SIZE = 6;
const S = adminStrings.documentsPage;

interface FormState {
  title: string;
  service_id: string;
  service_text: string;
  office_code: string;
  office_text: string;
  effective_date: string;
  validity_until: string;
  source_url: string;
  description: string;
}

function emptyForm(): FormState {
  return {
    title: '',
    service_id: '',
    service_text: '',
    office_code: '',
    office_text: '',
    effective_date: '',
    validity_until: '',
    source_url: '',
    description: '',
  };
}

function safeHttpUrl(value: string): string | null {
  return /^https?:\/\//i.test(value) ? value : null;
}

function paginationWindow(current: number, total: number): (number | '…')[] {
  if (total <= 7) {
    return Array.from({ length: total }, (_, index) => index + 1);
  }
  const pages: (number | '…')[] = [1];
  if (current > 4) {
    pages.push('…');
  }
  const start = Math.max(2, current - 1);
  const end = Math.min(total - 1, current + 1);
  for (let page = start; page <= end; page += 1) {
    pages.push(page);
  }
  if (current < total - 3) {
    pages.push('…');
  }
  pages.push(total);
  return pages;
}

function availabilityLabel(detail: AdminDocumentDetail): string {
  if (detail.status === 'archived') {
    return S.availabilityArchived;
  }
  if (detail.status === 'pending') {
    return S.availabilityWaitingReview;
  }
  if (detail.status === 'draft') {
    return S.availabilityDraft;
  }
  if (detail.publication?.published_at && detail.publication.version_label) {
    return formatTemplate(S.availabilityLive, {
      version: detail.publication.version_label,
      date: formatAdminDate(detail.publication.published_at),
    });
  }
  return S.availabilityWaitingPublication;
}

export default function DocumentsPage() {
  useAdminHead(S.title);
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const q = params.get('q') ?? '';
  const service = params.get('service') ?? '';
  const office = params.get('office') ?? '';
  const page = Math.max(1, Number(params.get('page') ?? '1') || 1);
  const paramsKey = params.toString();

  const [searchInput, setSearchInput] = useState(q);
  const [lookups, setLookups] = useState<AdminLookups | null>(null);
  const [data, setData] = useState<AdminDocumentListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [lookupsError, setLookupsError] = useState(false);
  const [announcement, setAnnouncement] = useState('');
  const [flash, setFlash] = useState('');
  const [dialog, setDialog] = useState<'view' | 'edit' | 'confirm' | null>(null);
  const [activeDocument, setActiveDocument] = useState<AdminDocumentItem | null>(null);
  const [detail, setDetail] = useState<AdminDocumentDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState(false);
  const [confirmAction, setConfirmAction] = useState<'archive' | 'restore' | null>(null);
  const [form, setForm] = useState<FormState>(emptyForm);
  const [formErrors, setFormErrors] = useState<Record<string, string>>({});
  const [stale, setStale] = useState(false);
  const [saving, setSaving] = useState(false);
  const loadLookupsToken = useRef(0);
  const loadedRef = useRef(false);

  const updateParams = useCallback(
    (updates: Record<string, string | number | null>) => {
      const next = new URLSearchParams(params);
      next.delete('status');
      Object.entries(updates).forEach(([key, value]) => {
        if (value === null || value === '') {
          next.delete(key);
        } else {
          next.set(key, String(value));
        }
      });
      navigate({ pathname: '/admin/documents', search: next.toString() });
    },
    [navigate, params],
  );

  useEffect(() => {
    const message = consumeDraftSavedFlash();
    if (message) {
      setFlash(message);
    }
  }, []);

  useEffect(() => {
    setSearchInput(q);
  }, [q]);

  useEffect(() => {
    if (!params.has('status')) {
      return;
    }
    const next = new URLSearchParams(params);
    next.delete('status');
    navigate({ pathname: '/admin/documents', search: next.toString() }, { replace: true });
  }, [navigate, params]);

  useEffect(() => {
    if (searchInput.trim() === q) {
      return;
    }
    const timer = window.setTimeout(() => {
      updateParams({ q: searchInput.trim(), page: 1 });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [q, searchInput, updateParams]);

  const loadDocuments = useCallback(
    async (showLoading: boolean, signal?: AbortSignal) => {
      if (showLoading) {
        setLoading(true);
      }
      setError(false);
      try {
        const response = await adminApi.documents(
          { q, service, office, page, page_size: PAGE_SIZE },
          signal,
        );
        setData(response);
        loadedRef.current = true;
      } catch (caught) {
        if (!(caught instanceof DOMException && caught.name === 'AbortError')) {
          setError(true);
        }
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [office, page, q, service],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadDocuments(!loadedRef.current, controller.signal);
    return () => controller.abort();
  }, [loadDocuments, paramsKey]);

  const loadLookups = useCallback(async () => {
    const token = (loadLookupsToken.current += 1);
    setLookupsError(false);
    try {
      const response = await adminApi.lookups();
      if (token === loadLookupsToken.current) {
        setLookups(response);
      }
    } catch {
      if (token === loadLookupsToken.current) {
        setLookupsError(true);
      }
    }
  }, []);

  useEffect(() => {
    void loadLookups();
  }, [loadLookups]);

  const fetchDetail = useCallback(async (documentId: string) => {
    setDetailLoading(true);
    setDetailError(false);
    try {
      const response = await adminApi.document(documentId);
      setDetail(response);
      return response;
    } catch {
      setDetailError(true);
      return null;
    } finally {
      setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    if (dialog !== 'edit' || detail === null) {
      return;
    }
    setForm({
      title: detail.title,
      service_id: detail.service.id,
      service_text: detail.service.name,
      office_code: detail.office.code,
      office_text: [detail.office.code, detail.office.name].filter(Boolean).join(' · '),
      effective_date: detail.effective_date ?? '',
      validity_until: detail.validity_until ?? '',
      source_url: detail.source_url,
      description: detail.description,
    });
    setFormErrors({});
    setStale(false);
  }, [detail, dialog]);

  const openDialog = async (item: AdminDocumentItem, mode: 'view' | 'edit' | 'confirm', action?: 'archive' | 'restore') => {
    setActiveDocument(item);
    setDialog(mode);
    setConfirmAction(action ?? null);
    setDetail(null);
    setAnnouncement('');
    await fetchDetail(item.id);
  };

  const closeDialog = () => {
    setDialog(null);
    setActiveDocument(null);
    setDetail(null);
    setDetailError(false);
    setFormErrors({});
    setStale(false);
  };

  const validateForm = (): Record<string, string> => {
    const errors: Record<string, string> = {};
    const title = form.title.trim();
    if (!title) {
      errors.title = S.titleRequired;
    } else if (title.length < 3 || title.length > 200) {
      errors.title = S.titleLength;
    }
    if (!form.service_id) {
      errors.service_id = S.serviceRequired;
    }
    if (!form.office_code) {
      errors.office_code = S.officeRequired;
    }
    if (form.effective_date && form.validity_until && form.validity_until < form.effective_date) {
      errors.validity_until = S.dateOrder;
    }
    if (detail?.doc_type === 'webpage' && form.source_url && !safeHttpUrl(form.source_url)) {
      errors.source_url = S.sourceUrlInvalid;
    }
    if (form.description.length > 500) {
      errors.description = S.descriptionLength;
    }
    return errors;
  };

  const saveDocument = async () => {
    if (detail === null) {
      return;
    }
    const errors = validateForm();
    setFormErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }
    setSaving(true);
    try {
      const payload: AdminDocumentUpdate = {
        title: form.title.trim(),
        service_id: form.service_id,
        office_code: form.office_code,
        effective_date: form.effective_date || null,
        validity_until: form.validity_until || null,
        source_url: detail.doc_type === 'webpage' ? form.source_url || null : null,
        description: form.description,
        expected_updated_at: detail.updated_at,
      };
      const response = await adminApi.updateDocument(detail.id, payload);
      setAnnouncement(
        response.returned_to_review ? S.updatedReviewAnnouncement : S.updatedAnnouncement,
      );
      closeDialog();
      await loadDocuments(false);
    } catch (caught) {
      if (caught instanceof AdminApiError && caught.code === 'stale_document') {
        setStale(true);
      } else if (caught instanceof AdminApiError) {
        setFormErrors({ server: caught.message || S.genericError });
      } else {
        setFormErrors({ server: S.genericError });
      }
    } finally {
      setSaving(false);
    }
  };

  const confirmChange = async () => {
    if (detail === null || confirmAction === null) {
      return;
    }
    setSaving(true);
    try {
      if (confirmAction === 'archive') {
        await adminApi.archiveDocument(detail.id);
        setAnnouncement(S.archivedAnnouncement);
      } else {
        await adminApi.restoreDocument(detail.id);
        setAnnouncement(S.restoredAnnouncement);
      }
      closeDialog();
      await loadDocuments(false);
    } catch {
      setDetailError(true);
    } finally {
      setSaving(false);
    }
  };

  const reloadDetail = async () => {
    if (detail === null) {
      return;
    }
    setStale(false);
    await fetchDetail(detail.id);
  };

  const onSearchKeyDown = (event: ReactKeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      updateParams({ q: searchInput.trim(), page: 1 });
    }
  };

  const handleFilterChange = (key: 'service' | 'office', value: string) => {
    updateParams({ [key]: value, page: 1 });
  };

  const counts = useMemo(() => {
    const total = data?.total ?? 0;
    return {
      from: total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1,
      to: Math.min(page * PAGE_SIZE, total),
    };
  }, [data, page]);

  const serviceOptions = [
    { value: '', label: S.all },
    ...(lookups?.services ?? []).map((item) => ({ value: item.id, label: item.short_name })),
  ];
  const officeOptions = [
    { value: '', label: S.all },
    ...(lookups?.offices ?? []).map((item) => ({ value: item.code, label: `${item.code} · ${item.name}` })),
  ];

  const currentServiceLabel = service
    ? formatTemplate(S.servicePrefix, {
        value: lookups?.services.find((item) => item.id === service)?.short_name ?? service,
      })
    : S.serviceAll;
  const currentOfficeLabel = office
    ? formatTemplate(S.officePrefix, { value: office })
    : S.officeAll;

  if (error || lookupsError) {
    return (
      <div>
        <p className="text-xs font-bold uppercase tracking-[0.16em] text-slate-500">{S.breadcrumb}</p>
        <h1 className="mt-2 text-3xl font-bold text-navy">{S.heading}</h1>
        <section className="card-surface mt-6 p-6" role="alert">
          <h2 className="text-xl font-bold text-navy">{S.loadError}</h2>
          <button
            type="button"
            className="primary-button mt-5 px-5 font-semibold"
            onClick={() => {
              void loadLookups();
              void loadDocuments(true);
            }}
          >
            {S.tryAgain}
          </button>
        </section>
      </div>
    );
  }

  return (
    <div>
      <p className="text-xs font-bold uppercase tracking-[0.16em] text-slate-500">{S.breadcrumb}</p>
      <h1 className="mt-2 text-3xl font-bold text-navy">{S.heading}</h1>
      <p className="main-copy mt-2 text-sm">{S.subtitle}</p>
      {flash && <FlashNotice message={flash} onDismiss={() => setFlash('')} />}

      <p className="sr-only" aria-live="polite">
        {announcement}
      </p>

      <div className="admin-toolbar mt-7">
        <label htmlFor="document-search" className="sr-only">
          {S.searchLabel}
        </label>
        <input
          id="document-search"
          type="search"
          maxLength={100}
          value={searchInput}
          placeholder={S.searchPlaceholder}
          onChange={(event) => setSearchInput(event.target.value)}
          onKeyDown={onSearchKeyDown}
          className="admin-toolbar-input control-outline px-3"
        />
        <Link to="/admin/upload" className="admin-toolbar-button primary-button inline-flex min-h-[44px] items-center justify-center px-5 font-semibold">
          {S.addDocument}
        </Link>
      </div>

      <div className="mt-4 flex flex-wrap gap-3">
        <FilterMenu id="filter-service" label={currentServiceLabel} value={service} options={serviceOptions} onChange={(value) => handleFilterChange('service', value)} />
        <FilterMenu id="filter-office" label={currentOfficeLabel} value={office} options={officeOptions} onChange={(value) => handleFilterChange('office', value)} />
      </div>

      <p className="mt-5 text-sm text-slate-500" aria-live="polite">
        {formatTemplate(S.countLine, { total: (data?.total ?? 0).toLocaleString('en-US') })}
        {(data?.sample_count ?? 0) > 0 ? S.sampleRecords : ''}
      </p>

      <section className={`card-surface mt-3 overflow-hidden rounded-xl ${loading ? 'bg-page' : ''}`} aria-busy={loading}>
        <div className="admin-table-scroll">
          <table className="admin-table text-left text-sm">
            <caption className="sr-only">{S.tableCaption}</caption>
            <thead>
              <tr className="border-b border-[#EDF1F7] text-xs uppercase tracking-wide text-slate-500">
                <th scope="col" className="px-4 py-3">{S.documentTitle}</th>
                <th scope="col" className="px-4 py-3">{S.type}</th>
                <th scope="col" className="px-4 py-3">{S.service}</th>
                <th scope="col" className="px-4 py-3">{S.office}</th>
                <th scope="col" className="px-4 py-3">{S.source}</th>
                <th scope="col" className="px-4 py-3">{S.updated}</th>
                <th scope="col" className="px-4 py-3">{S.actions}</th>
              </tr>
            </thead>
            <tbody>
              {data && data.items.length > 0 ? (
                data.items.map((item) => (
                  <tr key={item.id} className="border-b border-[#EDF1F7] last:border-b-0">
                    <th scope="row" className="admin-cell-wrap px-4 py-4 text-left font-bold text-navy">{item.title}</th>
                    <td className="admin-nowrap px-4 py-4 text-sm">{item.doc_type === 'pdf' ? S.pdf : S.web}</td>
                    <td className="admin-cell-wrap px-4 py-4 text-sm">{item.service.short_name || S.notAvailable}</td>
                    <td className="admin-nowrap px-4 py-4 text-sm">{item.office.code || S.notAvailable}</td>
                    <td className="admin-nowrap px-4 py-4 text-sm">{item.source_type === 'city_site' ? S.citySite : S.upload}</td>
                    <td className="admin-nowrap px-4 py-4 text-sm">{formatAdminDate(item.updated_at)}</td>
                    <td className="admin-action-cell admin-nowrap px-4 py-4 text-sm">
                      <button type="button" className="underline" aria-label={formatTemplate(S.viewAria, { title: item.title })} onClick={() => void openDialog(item, 'view')}>
                        {S.view}
                      </button>
                      {' · '}
                      {item.status === 'pending' ? (
                        <button
                          type="button"
                          className="underline"
                          aria-label={formatTemplate(S.openReviewAria, { title: item.title })}
                          onClick={() => navigate(`/admin/review/${item.id}`)}
                        >
                          {S.openReview}
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="underline"
                          aria-label={formatTemplate(S.editAria, { title: item.title })}
                          onClick={() => void openDialog(item, 'edit')}
                        >
                          {S.edit}
                        </button>
                      )}
                      {' · '}
                      <button
                        type="button"
                        className="underline"
                        aria-label={formatTemplate(item.status === 'archived' ? S.restoreAria : S.archiveAria, { title: item.title })}
                        onClick={() => void openDialog(item, 'confirm', item.status === 'archived' ? 'restore' : 'archive')}
                      >
                        {item.status === 'archived' ? S.restore : S.archive}
                      </button>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center">
                    <p className="main-copy text-sm">{S.empty}</p>
                    <button
                      type="button"
                      className="control-outline mt-4 px-4 font-semibold"
                      onClick={() => navigate('/admin/documents')}
                    >
                      {S.clearFilters}
                    </button>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <div className="mt-5 flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
        <p className="text-sm text-slate-500">
          {formatTemplate(S.showing, {
            from: counts.from,
            to: counts.to,
            total: (data?.total ?? 0).toLocaleString('en-US'),
          })}
        </p>
        <nav aria-label={S.paginationLabel} className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="control-outline px-3 py-2 text-sm font-semibold"
            disabled={page <= 1}
            onClick={() => updateParams({ page: page - 1 })}
          >
            {S.previous}
          </button>
          {paginationWindow(page, data?.total_pages ?? 1).map((item, index) =>
            item === '…' ? (
              <span key={`ellipsis-${index}`} className="px-2 text-slate-500">…</span>
            ) : (
              <button
                key={item}
                type="button"
                className={`h-10 min-w-10 rounded-md px-3 text-sm font-semibold ${
                  item === page ? 'bg-active text-active-ink' : 'border border-chip-border bg-white text-navy'
                }`}
                aria-current={item === page ? 'page' : undefined}
                aria-label={formatTemplate(S.pageAria, { page: item })}
                onClick={() => updateParams({ page: item })}
              >
                {item}
              </button>
            ),
          )}
          <button
            type="button"
            className="control-outline px-3 py-2 text-sm font-semibold"
            disabled={page >= (data?.total_pages ?? 1)}
            onClick={() => updateParams({ page: page + 1 })}
          >
            {S.next}
          </button>
        </nav>
      </div>

      <p className="mt-6 text-xs text-slate-500">{S.footnote}</p>

      {dialog === 'view' && activeDocument && (
        <Dialog
          title={detail?.title ?? S.viewDialogTitle}
          onClose={closeDialog}
          footer={
            <>
              {detail?.status === 'pending' ? (
                <button
                  type="button"
                  className="primary-button px-5 font-semibold"
                  onClick={() => navigate(`/admin/review/${detail.id}`)}
                >
                  {S.openReview}
                </button>
              ) : detail?.status === 'draft' && detail.wizard_step && detail.wizard_step >= 1 && detail.wizard_step <= 4 ? (
                <button
                  type="button"
                  className="primary-button px-5 font-semibold"
                  onClick={() => navigate(`/admin/upload/${detail.id}`)}
                >
                  {S.continueRegistration}
                </button>
              ) : (
                <button type="button" className="primary-button px-5 font-semibold" onClick={() => void openDialog(activeDocument, 'edit')}>
                  {S.edit}
                </button>
              )}
              <button type="button" className="control-outline px-5 font-semibold" onClick={closeDialog}>
                {S.close}
              </button>
            </>
          }
        >
          {detailLoading ? (
            <p className="main-copy text-sm" aria-live="polite">{S.loadingDetail}</p>
          ) : detailError || !detail ? (
            <p className="main-copy text-sm" role="alert">{S.loadError}</p>
          ) : (
            <ViewDocument detail={detail} />
          )}
        </Dialog>
      )}

      {dialog === 'edit' && activeDocument && (
        <Dialog
          title={S.editDialogTitle}
          onClose={closeDialog}
          footer={
            <>
              <button type="button" className="primary-button px-5 font-semibold" disabled={saving} aria-busy={saving} onClick={() => void saveDocument()}>
                {saving ? S.saving : S.saveChanges}
              </button>
              <button type="button" className="control-outline px-5 font-semibold" onClick={closeDialog}>
                {S.cancel}
              </button>
            </>
          }
        >
          {detailLoading ? (
            <p className="main-copy text-sm" aria-live="polite">{S.loadingDetail}</p>
          ) : detailError || !detail ? (
            <p className="main-copy text-sm" role="alert">{S.loadError}</p>
          ) : (
            <EditDocument
              detail={detail}
              form={form}
              errors={formErrors}
              stale={stale}
              lookups={lookups}
              onChange={(key, value) => {
                setForm((current) => ({ ...current, [key]: value }));
                setFormErrors((current) => ({ ...current, [key]: '', server: '' }));
              }}
              onPairChange={(valueKey, textKey, value, text, selected) => {
                setForm((current) => ({
                  ...current,
                  [valueKey]: selected ? value : '',
                  [textKey]: text,
                }));
                setFormErrors((current) => ({ ...current, [valueKey]: '', server: '' }));
              }}
              onReload={() => void reloadDetail()}
            />
          )}
        </Dialog>
      )}

      {dialog === 'confirm' && activeDocument && (
        <Dialog
          title={confirmAction === 'restore' ? S.restoreDialogTitle : S.archiveDialogTitle}
          onClose={closeDialog}
          footer={
            <>
              <button type="button" className="primary-button px-5 font-semibold" disabled={saving} onClick={() => void confirmChange()}>
                {confirmAction === 'restore' ? S.restoreConfirm : S.archiveConfirm}
              </button>
              <button type="button" className="control-outline px-5 font-semibold" onClick={closeDialog}>
                {S.cancel}
              </button>
            </>
          }
        >
          <p className="main-copy text-sm">
            {confirmAction === 'restore' ? S.restoreDialogBody : S.archiveDialogBody}
          </p>
          {detailError && <p className="mt-4 text-sm font-semibold text-[#B42318]" role="alert">{S.loadError}</p>}
        </Dialog>
      )}
    </div>
  );
}

function ViewDocument({ detail }: { detail: AdminDocumentDetail }) {
  const source = safeHttpUrl(detail.source_url);
  const rows = [
    [S.docType, detail.doc_type === 'pdf' ? S.pdf : S.web],
    [S.serviceLabel, detail.service.name || S.notAvailable],
    [S.officeLabel, detail.office.name || S.notAvailable],
    [S.sourceTypeLabel, detail.source_type === 'city_site' ? S.citySite : S.upload],
    [S.availabilityLabel, availabilityLabel(detail)],
    [S.effectiveDate, detail.effective_date ?? S.notAvailable],
    [S.validUntil, detail.validity_until ?? S.notAvailable],
    [S.created, formatAdminDate(detail.created_at)],
    [S.updated, formatAdminDate(detail.updated_at)],
  ];
  return (
    <div className="space-y-5">
      {detail.is_sample && (
        <p className="notice-pill notice-pill--amber inline-block px-3 py-1 text-xs font-bold">{S.sampleBadge}</p>
      )}
      <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
        {rows.map(([label, value]) => (
          <div key={label}>
            <dt className="text-xs font-bold uppercase tracking-wide text-slate-500">{label}</dt>
            <dd className="mt-1 text-sm text-body">{value}</dd>
          </div>
        ))}
      </dl>
      <div>
        <p className="text-xs font-bold uppercase tracking-wide text-slate-500">{S.description}</p>
        <p className="main-copy mt-1 whitespace-pre-wrap text-sm">{detail.description || S.notAvailable}</p>
      </div>
      <div>
        <p className="text-xs font-bold uppercase tracking-wide text-slate-500">{S.sourceLabel}</p>
        {source ? (
          <a href={source} target="_blank" rel="noopener noreferrer" className="mt-1 inline-block text-navy underline">
            {S.openSource}
          </a>
        ) : (
          <p className="mt-1 text-sm text-body">{S.notAvailable}</p>
        )}
      </div>
      <p className="text-sm font-semibold text-navy">{formatTemplate(S.passages, { count: detail.passages_count })}</p>
      <div>
        <p className="text-xs font-bold uppercase tracking-wide text-slate-500">{S.publicationStatus}</p>
        <p className="mt-1 text-sm text-body">
          {detail.publication?.published_at && detail.publication.version_label
            ? formatTemplate(S.publishedIn, {
                version: detail.publication.version_label,
                date: formatAdminDate(detail.publication.published_at),
              })
            : S.notPublished}
        </p>
      </div>
      <div>
        <h3 className="text-sm font-bold text-navy">{S.history}</h3>
        {detail.history.length === 0 ? (
          <p className="mt-2 text-sm text-slate-500">{S.notAvailable}</p>
        ) : (
          <ul className="mt-2 space-y-2">
            {detail.history.map((entry) => (
              <li key={entry.id} className="text-sm text-body">
                {entry.admin_name || S.notAvailable} · {entry.action} · {formatAdminDate(entry.created_at)}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

interface EditDocumentProps {
  detail: AdminDocumentDetail;
  form: FormState;
  errors: Record<string, string>;
  stale: boolean;
  lookups: AdminLookups | null;
  onChange: (key: keyof FormState, value: string) => void;
  onPairChange: (
    valueKey: 'service_id' | 'office_code',
    textKey: 'service_text' | 'office_text',
    value: string,
    text: string,
    selected: boolean,
  ) => void;
  onReload: () => void;
}

function EditDocument({ detail, form, errors, stale, lookups, onChange, onPairChange, onReload }: EditDocumentProps) {
  const services = serviceComboboxOptions(lookups?.services ?? []);
  const offices = officeComboboxOptions(lookups?.offices ?? []);
  return (
    <div className="space-y-4">
      {detail.status === 'approved' && (
        <p className="rounded-md border border-[#C9D8F0] bg-[#EAF1FB] p-3 text-sm font-semibold text-navy" role="note">
          {S.approvedNotice}
        </p>
      )}
      {(stale || errors.server) && (
        <div className="rounded-md border border-[#F5C6C6] bg-[#FDECEC] p-3 text-sm font-semibold text-[#B42318]" role="alert">
          <p>{stale ? S.staleMessage : errors.server}</p>
          {stale && (
            <button type="button" className="control-outline mt-3 px-4 font-semibold" onClick={onReload}>
              {S.reloadDocument}
            </button>
          )}
        </div>
      )}

      <Field label={S.titleLabel} error={errors.title} htmlFor="edit-title">
        <input
          id="edit-title"
          value={form.title}
          maxLength={200}
          onChange={(event) => onChange('title', event.target.value)}
          aria-invalid={Boolean(errors.title)}
          aria-describedby={errors.title ? 'edit-title-error' : undefined}
          className="control-outline w-full px-3"
        />
      </Field>

      <div className="grid gap-4 sm:grid-cols-2">
        <Combobox
          id="edit-service"
          label={S.serviceSelect}
          value={form.service_id}
          text={form.service_text}
          options={services}
          onChange={(value, text, selected) => onPairChange('service_id', 'service_text', value, text, selected)}
          error={errors.service_id}
          noOptionsText={S.comboNoOptions}
        />
        <Combobox
          id="edit-office"
          label={S.officeSelect}
          value={form.office_code}
          text={form.office_text}
          options={offices}
          onChange={(value, text, selected) => onPairChange('office_code', 'office_text', value, text, selected)}
          error={errors.office_code}
          noOptionsText={S.comboNoOptions}
        />
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={S.effectiveDate} htmlFor="edit-effective">
          <input
            id="edit-effective"
            type="date"
            value={form.effective_date}
            onChange={(event) => onChange('effective_date', event.target.value)}
            className="control-outline w-full px-3"
          />
        </Field>
        <Field label={S.validUntil} error={errors.validity_until} htmlFor="edit-valid">
          <input
            id="edit-valid"
            type="date"
            value={form.validity_until}
            onChange={(event) => onChange('validity_until', event.target.value)}
            aria-invalid={Boolean(errors.validity_until)}
            aria-describedby={errors.validity_until ? 'edit-valid-error' : undefined}
            className="control-outline w-full px-3"
          />
        </Field>
      </div>

      {detail.doc_type === 'webpage' && (
        <Field label={S.sourceUrl} error={errors.source_url} htmlFor="edit-source">
          <input
            id="edit-source"
            type="url"
            value={form.source_url}
            onChange={(event) => onChange('source_url', event.target.value)}
            aria-invalid={Boolean(errors.source_url)}
            aria-describedby={errors.source_url ? 'edit-source-error' : undefined}
            className="control-outline w-full px-3"
          />
        </Field>
      )}

      <Field label={S.description} error={errors.description} htmlFor="edit-description">
        <textarea
          id="edit-description"
          value={form.description}
          maxLength={500}
          rows={4}
          onChange={(event) => onChange('description', event.target.value)}
          aria-invalid={Boolean(errors.description)}
          aria-describedby="edit-description-count"
          className="control-outline w-full px-3 py-2"
        />
        <p id="edit-description-count" className="mt-1 text-xs text-slate-500">
          {formatTemplate(S.characters, { count: form.description.length })}
        </p>
      </Field>
    </div>
  );
}

interface FieldProps {
  label: string;
  htmlFor: string;
  error?: string;
  children: ReactNode;
}

function Field({ label, htmlFor, error, children }: FieldProps) {
  return (
    <div>
      <label htmlFor={htmlFor} className="text-sm font-bold text-navy">
        {label}
      </label>
      <div className="mt-2">{children}</div>
      {error && (
        <p id={`${htmlFor}-error`} className="mt-1 text-sm font-semibold text-[#B42318]">
          {error}
        </p>
      )}
    </div>
  );
}
