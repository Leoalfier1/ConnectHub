import PublicDialog from './PublicDialog';
import { useI18n } from '../i18n/I18nProvider';
import type { TranslateKey } from '../i18n/translations';
import type { VoiceQuestionError } from '../types';

export type VoiceQuestionDialogState =
  | 'idle'
  | 'listening'
  | 'result'
  | 'unsupported'
  | 'error';

interface VoiceQuestionDialogProps {
  isListening: boolean;
  isSupported: boolean;
  transcript: string;
  error: VoiceQuestionError | null;
  onStart: () => void;
  onStop: () => void;
  onUseQuestion: () => void;
  onRetry: () => void;
  onClose: () => void;
  previewState?: VoiceQuestionDialogState;
  previewTranscript?: string;
}

const ERROR_KEYS: Record<VoiceQuestionError, TranslateKey> = {
  offline: 'voiceDialogOffline',
  timeout: 'voiceDialogTimeout',
  'no-speech': 'voiceDialogNoSpeech',
  permission: 'voiceDialogPermission',
  network: 'voiceDialogNetwork',
  error: 'voiceDialogError',
};

export default function VoiceQuestionDialog({
  isListening,
  isSupported,
  transcript,
  error,
  onStart,
  onStop,
  onUseQuestion,
  onRetry,
  onClose,
  previewState,
  previewTranscript,
}: VoiceQuestionDialogProps) {
  const { t } = useI18n();
  const unsupported = previewState === 'unsupported' || !isSupported;
  const listening = previewState === 'listening' || (previewState === undefined && isListening);
  const resultText = previewTranscript ?? transcript;
  const hasResult = previewState === 'result' || (previewState === undefined && Boolean(resultText.trim()));
  const previewError: VoiceQuestionError | null =
    previewState === 'error' ? 'error' : previewState === 'idle' ? null : error;

  return (
    <PublicDialog title={t('voiceDialogTitle')} describedBy="voice-dialog-help" onClose={onClose}>
      <div className="space-y-4">
        <p id="voice-dialog-help" className="main-copy text-muted">
          {t('voiceDialogSubtitle')}
        </p>
        <p className="text-sm text-muted">{t('voiceDialogPrivacy')}</p>

        {unsupported ? (
          <p role="alert" className="main-copy font-semibold text-[#B42318]">
            {t('voiceDialogUnsupported')}
          </p>
        ) : previewState === 'error' || error ? (
          <div role="alert" className="space-y-3">
            <p className="main-copy font-semibold text-[#B42318]">{t(ERROR_KEYS[previewError ?? 'error'])}</p>
            <button
              type="button"
              className="control-outline px-4 py-2 text-sm font-semibold"
              onClick={onRetry}
            >
              {t('voiceDialogTryAgain')}
            </button>
          </div>
        ) : listening ? (
          <div role="status" aria-live="polite" className="space-y-3">
            <div className="flex items-center gap-3">
              <span className="h-3 w-3 animate-pulse rounded-full bg-[#B42318] motion-reduce:animate-none" />
              <span className="font-bold text-navy">{t('voiceDialogListening')}</span>
            </div>
            <p className="main-copy min-h-[3rem] rounded-xl border border-border p-4 text-muted">
              {resultText || '…'}
            </p>
            <button
              type="button"
              className="control-outline px-4 py-2 text-sm font-semibold"
              onClick={onStop}
            >
              {t('voiceDialogStop')}
            </button>
          </div>
        ) : hasResult ? (
          <div className="space-y-3">
            <p className="text-sm font-bold text-navy">{t('voiceDialogResultLabel')}</p>
            <p className="main-copy rounded-xl border border-border p-4 text-navy">{resultText}</p>
            <div className="flex flex-wrap gap-3">
              <button type="button" className="primary-button px-4 py-2 text-sm font-bold" onClick={onUseQuestion}>
                {t('voiceDialogUseQuestion')}
              </button>
              <button
                type="button"
                className="control-outline px-4 py-2 text-sm font-semibold"
                onClick={onRetry}
              >
                {t('voiceDialogTryAgain')}
              </button>
            </div>
          </div>
        ) : (
          <button type="button" className="primary-button px-4 py-2 text-sm font-bold" onClick={onStart}>
            {t('voiceDialogStart')}
          </button>
        )}

        <button
          type="button"
          className="control-outline px-4 py-2 text-sm font-semibold"
          onClick={onClose}
        >
          {t('voiceDialogClose')}
        </button>
      </div>
    </PublicDialog>
  );
}
