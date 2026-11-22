import { useEffect, useRef } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import BackButton from '../components/BackButton';
import SourcePreviewDialog from '../components/SourcePreviewDialog';
import VoiceQuestionDialog, {
  type VoiceQuestionDialogState,
} from '../components/VoiceQuestionDialog';
import { useI18n } from '../i18n/I18nProvider';
import type { Language, SourcePreview, VoiceQuestionError } from '../types';

const SAMPLE_PREVIEW: SourcePreview = {
  id: '00000000-0000-0000-0000-000000000001',
  title: 'Business Permit Applicant Guide',
  is_sample: true,
  language: 'en',
  language_fallback: false,
  office: { name: 'Licensing & Permits Division', location: 'Dapitan City' },
  service_title: 'New business permit',
  requirements: [
    'Completed application form',
    'Business registration certificate',
    'Barangay clearance',
    'Valid identification',
  ],
  fees: { amount: '₱500', note: 'Example only; not an official rate' },
  processing_time: '3 working days after complete submission',
  conditions: 'New sole proprietorship only; renewal excluded.',
  issue_date: '2026-11-17',
  valid_until: '2026-12-31',
};

function sourceState(value: string | null): 'default' | 'loading' | 'error' | 'not_found' {
  if (value === 'loading' || value === 'error' || value === 'not_found') {
    return value;
  }
  return 'default';
}

function voiceState(value: string | null): VoiceQuestionDialogState {
  if (
    value === 'listening' ||
    value === 'result' ||
    value === 'unsupported' ||
    value === 'error'
  ) {
    return value;
  }
  return 'idle';
}

export default function DevDialogPreview() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { language } = useI18n();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const dialog = searchParams.get('dialog') === 'voice' ? 'voice' : 'source';
  const source = sourceState(searchParams.get('state'));
  const voice = voiceState(searchParams.get('state'));

  useEffect(() => {
    document.title = 'Dialog preview | ConnectHub';
    headingRef.current?.focus();
    return () => {
      document.title = 'ConnectHub';
    };
  }, []);

  const noop = () => undefined;
  const previewError: VoiceQuestionError = 'error';

  return (
    <div className="space-y-8">
      <BackButton onClick={() => navigate('/')} />
      <h1
        ref={headingRef}
        tabIndex={-1}
        className="text-3xl font-bold text-navy focus:outline-none"
      >
        Dialog preview: {dialog}
      </h1>
      <div className="flex flex-wrap gap-3 text-sm font-semibold text-navy">
        {dialog === 'source' ? (
          <>
            {(['default', 'loading', 'error', 'not_found'] as const).map((state) => (
              <a key={state} className="control-outline px-3 py-2" href={`?dialog=source&state=${state}`}>
                {state}
              </a>
            ))}
          </>
        ) : (
          <>
            {(['idle', 'listening', 'result', 'unsupported', 'error'] as const).map((state) => (
              <a key={state} className="control-outline px-3 py-2" href={`?dialog=voice&state=${state}`}>
                {state}
              </a>
            ))}
          </>
        )}
      </div>

      {dialog === 'source' ? (
        <SourcePreviewDialog
          documentId={SAMPLE_PREVIEW.id}
          language={language as Language}
          onClose={noop}
          previewData={source === 'default' ? SAMPLE_PREVIEW : undefined}
          previewState={source}
        />
      ) : (
        <VoiceQuestionDialog
          isListening={voice === 'listening'}
          isSupported={voice !== 'unsupported'}
          transcript={voice === 'result' || voice === 'listening' ? SAMPLE_PREVIEW.service_title ?? '' : ''}
          error={voice === 'error' ? previewError : null}
          onStart={noop}
          onStop={noop}
          onUseQuestion={noop}
          onRetry={noop}
          onClose={noop}
          previewState={voice}
          previewTranscript={
            voice === 'result' || voice === 'listening' ? 'Unsa ang mga kinahanglanon sa bagong business permit?' : ''
          }
        />
      )}
    </div>
  );
}
