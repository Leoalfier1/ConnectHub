import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { adminApi } from '../api';
import Dialog from '../components/Dialog';
import FileDropZone from '../components/FileDropZone';
import UrlRegister from '../components/UrlRegister';
import WizardFooterButtons from '../components/WizardFooterButtons';
import { formatTemplate } from '../format';
import { setDraftSavedFlash, sourceErrorMessage } from '../sourceErrors';
import { adminStrings } from '../strings';
import type { SourceLookups, SourceSummary, SourceUrlValidation } from '../types';

const S = adminStrings.wizard;
const SOURCE = S.source;

interface SourceStepProps {
  draft: SourceSummary | null;
  onDraft: (source: SourceSummary) => void;
}

export default function SourceStep({ draft, onDraft }: SourceStepProps) {
  const navigate = useNavigate();
  const [lookups, setLookups] = useState<SourceLookups | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [validated, setValidated] = useState<SourceUrlValidation | null>(null);
  const [pendingUrl, setPendingUrl] = useState<SourceUrlValidation | null>(null);
  const [busy, setBusy] = useState(false);
  const [urlBusy, setUrlBusy] = useState(false);
  const [error, setError] = useState('');
  const [urlError, setUrlError] = useState('');

  const maxMb = lookups?.limits.max_upload_mb ?? 20;
  const maxPages = lookups?.limits.max_pdf_pages ?? 200;
  const maxFiles = lookups?.limits.max_files_per_upload ?? 20;
  const errorLimits = { maxMb, maxPages, maxFiles };

  useEffect(() => {
    const controller = new AbortController();
    adminApi
      .sourceLookups(controller.signal)
      .then(setLookups)
      .catch((caught) => {
        if (!(caught instanceof DOMException && caught.name === 'AbortError')) {
          setError(sourceErrorMessage(caught, S.loadError));
        }
      });
    return () => controller.abort();
  }, []);

  const registerDraft = async (): Promise<SourceSummary> => {
    if (validated) {
      return adminApi.registerSourceUrl(validated.final_url);
    }
    if (files.length > 0) {
      return adminApi.uploadSources(files);
    }
    throw new Error(SOURCE.noSelection);
  };

  const handleValidate = async (url: string) => {
    setUrlBusy(true);
    setUrlError('');
    try {
      const response = await adminApi.validateSourceUrl(url);
      if (files.length > 0) {
        setPendingUrl(response);
      } else {
        setValidated(response);
      }
    } catch (caught) {
      setUrlError(sourceErrorMessage(caught, SOURCE.urlError));
    } finally {
      setUrlBusy(false);
    }
  };

  const confirmReplace = () => {
    if (pendingUrl) {
      setFiles([]);
      setValidated(pendingUrl);
      setPendingUrl(null);
      setUrlError('');
    }
  };

  const handleContinue = async () => {
    if (draft) {
      navigate(`/admin/upload/${draft.id}/extraction`);
      return;
    }
    if (files.length === 0 && !validated) {
      setError(SOURCE.noSelection);
      return;
    }
    setBusy(true);
    setError('');
    try {
      const created = await registerDraft();
      onDraft(created);
      await adminApi.advanceSource(created.id, 1);
      navigate(`/admin/upload/${created.id}/extraction`);
    } catch (caught) {
      setError(sourceErrorMessage(caught, SOURCE.uploadError, errorLimits));
    } finally {
      setBusy(false);
    }
  };

  const handleSaveExit = async () => {
    if (draft) {
      setDraftSavedFlash();
      navigate('/admin/documents');
      return;
    }
    if (files.length === 0 && !validated) {
      return;
    }
    setBusy(true);
    setError('');
    try {
      const created = await registerDraft();
      onDraft(created);
      setDraftSavedFlash();
      navigate('/admin/documents');
    } catch (caught) {
      setError(sourceErrorMessage(caught, SOURCE.uploadError, errorLimits));
    } finally {
      setBusy(false);
    }
  };

  const selectFiles = (next: File[]) => {
    setFiles(next);
    setValidated(null);
    setPendingUrl(null);
    setError('');
  };

  const firstFileName = files[0]?.name ?? draft?.original_filename ?? draft?.title ?? '';
  const selectedName = files.length > 1 ? formatTemplate(SOURCE.imageCount, { count: files.length }) : firstFileName;
  const canSave = Boolean(draft || files.length > 0 || validated);

  return (
    <div>
      {error && (
        <div className="mb-5 rounded-lg border border-[#F5C6C6] bg-[#FDECEC] p-4 text-sm font-semibold text-[#B42318]" role="alert">
          {error}
          {error === S.networkError && (
            <button
              type="button"
              className="control-outline ml-3 px-3 py-1"
              onClick={() => {
                setError('');
                window.location.reload();
              }}
            >
              {S.tryAgain}
            </button>
          )}
        </div>
      )}

      {draft ? (
        <div className="rounded-lg border border-[#B7D9C4] bg-[#EEF8F2] p-5">
          <p className="text-sm font-bold text-[#17653C]">
            {formatTemplate(SOURCE.pdfSelected, { name: selectedName })}
          </p>
          <p className="mt-2 text-sm">
            {draft.source_kind === 'webpage' ? SOURCE.urlHelp : SOURCE.pdfHelp}
          </p>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <section className="rounded-lg border border-[#EDF1F7] p-5">
            <h2 className="text-lg font-bold text-navy">{SOURCE.pdfTitle}</h2>
            <p className="main-copy mt-1 text-sm">{SOURCE.pdfHelp}</p>
            <div className="mt-4">
              <FileDropZone
                onFiles={selectFiles}
                disabled={busy || Boolean(validated)}
                maxMb={maxMb}
                maxPages={maxPages}
                maxFiles={maxFiles}
                extensions={lookups?.extensions}
              />
            </div>
            {files.length > 0 && (
              <div className="mt-4 rounded-lg bg-[#F1F5FA] p-3">
                <div className="flex items-center justify-between gap-3">
                  <p className="truncate text-sm font-semibold text-navy">{selectedName}</p>
                  <button type="button" className="text-sm font-semibold text-navy underline" onClick={() => setFiles([])}>
                    {SOURCE.removeAll}
                  </button>
                </div>
                {files.length > 1 && (
                  <ul className="mt-2 max-h-32 overflow-y-auto list-disc space-y-1 pl-5 text-xs text-slate-600">
                    {files.map((selected) => (
                      <li key={`${selected.name}-${selected.size}`} className="truncate">{selected.name}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}
            <p className="notice-pill notice-pill--amber mt-4 inline-block px-3 py-1 text-xs font-bold">
              {SOURCE.sampleNote}
            </p>
          </section>

          <section className="rounded-lg border border-[#EDF1F7] p-5">
            <h2 className="text-lg font-bold text-navy">{SOURCE.urlTitle}</h2>
            <p className="main-copy mt-1 text-sm">{SOURCE.urlHelp}</p>
            <div className="mt-4">
              <UrlRegister
                validated={validated}
                busy={urlBusy}
                error={urlError}
                onValidate={(url) => void handleValidate(url)}
                onClear={() => {
                  setValidated(null);
                  setUrlError('');
                }}
              />
            </div>
          </section>
        </div>
      )}

      <WizardFooterButtons
        backLabel={S.back}
        nextLabel={S.continue}
        saveLabel={S.saveExit}
        busyLabel={S.continueBusy}
        busy={busy}
        saveDisabled={!canSave}
        onBack={() => navigate('/admin/documents')}
        onNext={() => void handleContinue()}
        onSave={() => void handleSaveExit()}
      />

      {pendingUrl && (
        <Dialog
          title={SOURCE.confirmReplace}
          onClose={() => setPendingUrl(null)}
          footer={
            <>
              <button type="button" className="primary-button px-5 font-semibold" onClick={confirmReplace}>
                {SOURCE.replace}
              </button>
              <button type="button" className="control-outline px-5 font-semibold" onClick={() => setPendingUrl(null)}>
                {SOURCE.keepPdf}
              </button>
            </>
          }
        >
          <p className="main-copy text-body">{SOURCE.urlHelp}</p>
          <p className="mt-3 text-body font-semibold text-navy">{pendingUrl.final_url}</p>
        </Dialog>
      )}
    </div>
  );
}
