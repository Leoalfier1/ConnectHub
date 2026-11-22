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
  const [file, setFile] = useState<File | null>(null);
  const [validated, setValidated] = useState<SourceUrlValidation | null>(null);
  const [pendingUrl, setPendingUrl] = useState<SourceUrlValidation | null>(null);
  const [busy, setBusy] = useState(false);
  const [urlBusy, setUrlBusy] = useState(false);
  const [error, setError] = useState('');
  const [urlError, setUrlError] = useState('');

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
    if (file) {
      return adminApi.uploadSourcePdf(file);
    }
    throw new Error(SOURCE.noSelection);
  };

  const handleValidate = async (url: string) => {
    setUrlBusy(true);
    setUrlError('');
    try {
      const response = await adminApi.validateSourceUrl(url);
      if (file) {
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
      setFile(null);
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
    if (!file && !validated) {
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
      setError(sourceErrorMessage(caught, SOURCE.uploadError));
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
    if (!file && !validated) {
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
      setError(sourceErrorMessage(caught, SOURCE.uploadError));
    } finally {
      setBusy(false);
    }
  };

  const selectFile = (next: File) => {
    setFile(next);
    setValidated(null);
    setPendingUrl(null);
    setError('');
  };

  const maxMb = lookups?.limits.max_upload_mb ?? 20;
  const maxPages = lookups?.limits.max_pdf_pages ?? 200;
  const selectedName = file?.name ?? draft?.original_filename ?? draft?.title ?? '';
  const canSave = Boolean(draft || file || validated);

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
            {draft.source_kind === 'pdf' ? SOURCE.pdfHelp : SOURCE.urlHelp}
          </p>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <section className="rounded-lg border border-[#EDF1F7] p-5">
            <h2 className="text-lg font-bold text-navy">{SOURCE.pdfTitle}</h2>
            <p className="main-copy mt-1 text-sm">{SOURCE.pdfHelp}</p>
            <div className="mt-4">
              <FileDropZone onFile={selectFile} disabled={busy || Boolean(validated)} maxMb={maxMb} maxPages={maxPages} />
            </div>
            {file && (
              <div className="mt-4 flex items-center justify-between gap-3 rounded-lg bg-[#F1F5FA] p-3">
                <p className="truncate text-sm font-semibold text-navy">
                  {formatTemplate(SOURCE.pdfSelected, { name: file.name })}
                </p>
                <button type="button" className="text-sm font-semibold text-navy underline" onClick={() => setFile(null)}>
                  {SOURCE.removeFile}
                </button>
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
