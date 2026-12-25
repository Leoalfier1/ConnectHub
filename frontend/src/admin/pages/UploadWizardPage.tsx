import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import ExtractionStep from '../components/ExtractionStep';
import FlashNotice from '../components/FlashNotice';
import IndexingStep from '../components/IndexingStep';
import MetadataStep from '../components/MetadataStep';
import NetworkErrorCard from '../components/NetworkErrorCard';
import SourceStep from '../components/SourceStep';
import SubmitStep from '../components/SubmitStep';
import UploadWizardLayout from '../components/UploadWizardLayout';
import { useSourceDraft } from '../hooks/useSourceDraft';
import { adminStrings } from '../strings';
import { useAdminHead } from '../useAdminHead';

const S = adminStrings.wizard;
const ROUTES = ['source', 'extraction', 'metadata', 'indexing', 'submit'];
const STEP_BY_ROUTE: Record<string, number> = {
  source: 1,
  extraction: 2,
  metadata: 3,
  indexing: 4,
  submit: 5,
};

export default function UploadWizardPage() {
  useAdminHead(S.title);
  const params = useParams<{ draftId?: string; step?: string }>();
  const navigate = useNavigate();
  const draftId = params.draftId;
  const step = params.step ? STEP_BY_ROUTE[params.step] ?? 1 : 1;
  const { source, loading, notAvailable, networkError, setSource } = useSourceDraft(draftId);
  const [notice, setNotice] = useState('');

  useEffect(() => {
    if (!draftId && step !== 1) {
      navigate('/admin/upload', { replace: true });
      return;
    }
    if (!draftId || !source) {
      return;
    }
    const maxStep = Math.min(5, Math.max(1, source.wizard_step >= 4 ? 5 : source.wizard_step));
    if (!params.step || step > maxStep) {
      navigate(`/admin/upload/${draftId}/${ROUTES[maxStep - 1]}`, { replace: true });
    }
  }, [draftId, navigate, params.step, source, step]);

  if (!draftId) {
    return (
      <UploadWizardLayout currentStep={1} source={null}>
        <SourceStep draft={null} onDraft={(created) => setSource(created)} />
      </UploadWizardLayout>
    );
  }

  if (loading) {
    return <p className="main-copy text-body" aria-live="polite">{S.loadError}</p>;
  }

  if (networkError) {
    return <NetworkErrorCard onRetry={() => window.location.reload()} />;
  }

  if (notAvailable || !source) {
    return (
      <div className="card-surface rounded-xl p-6" role="alert">
        <h1 className="text-2xl font-bold text-navy">{S.notAvailableTitle}</h1>
        <p className="main-copy mt-2 text-body">{S.notAvailableBody}</p>
        <button
          type="button"
          className="primary-button mt-5 px-5 font-semibold"
          onClick={() => navigate('/admin/upload')}
        >
          {S.startNew}
        </button>
      </div>
    );
  }

  return (
    <UploadWizardLayout currentStep={step} draftId={draftId} source={source}>
      {notice && <FlashNotice message={notice} onDismiss={() => setNotice('')} />}
      {step === 1 && <SourceStep draft={source} onDraft={(created) => { setNotice(''); setSource(created); }} />}
      {step === 2 && <ExtractionStep draft={source} />}
      {step === 3 && (
        <MetadataStep
          draft={source}
          onSaved={(wizardStep) => setSource({ ...source, wizard_step: wizardStep })}
          onNotice={setNotice}
        />
      )}
      {step === 4 && <IndexingStep draft={source} />}
      {step === 5 && <SubmitStep draft={source} />}
    </UploadWizardLayout>
  );
}
