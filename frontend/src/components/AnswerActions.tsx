import { useState } from 'react';
import { useI18n } from '../i18n/I18nProvider';
import { useSpeech } from '../hooks/useSpeech';
import type { Language, SourceSummary } from '../types';

interface AnswerActionsProps {
  text: string;
  copyText?: string;
  language: Language;
  sources: SourceSummary[];
  mode?: 'default' | 'conversation' | 'short';
}

export default function AnswerActions({ text, copyText, language, sources, mode = 'default' }: AnswerActionsProps) {
  const { t } = useI18n();
  const { isSpeaking, isSupported, speak, stop } = useSpeech();
  const [copyState, setCopyState] = useState<'idle' | 'copied' | 'failed'>('idle');

  const copy = async (value: string, print = false) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopyState('copied');
      if (print) {
        window.print();
      }
    } catch {
      setCopyState('failed');
    }
  };

  const sourceList = sources
    .map((source) => `${source.title} — ${source.office}`)
    .join('\n');

  return (
    <section className="verified-answer-actions mt-6 border-t border-chip-border pt-5" aria-label={t('moreActions')}>
      <div className="conversation-actions flex flex-wrap items-center gap-3">
        <button
          type="button"
          className="control-outline px-5 font-semibold"
          onClick={() => void copy(copyText ?? text, mode === 'conversation')}
        >
          {mode === 'short'
            ? t('conversationCopyAnswer')
            : mode === 'conversation'
              ? t('conversationCopyPrint')
              : t('copyAnswer')}
        </button>
        <button
          type="button"
          className="control-outline px-5 font-semibold"
          onClick={() => isSpeaking ? stop() : speak(text, language)}
          disabled={!isSupported || !text}
        >
          {isSpeaking
            ? t('stopListeningAnswer')
            : mode === 'conversation'
              ? t('conversationListenAnswer')
              : t('listen')}
        </button>
        {mode === 'default' && (
          <details className="verified-answer-menu">
            <summary className="control-outline inline-flex min-h-[44px] cursor-pointer items-center px-5 font-semibold">
              {t('moreActions')}
            </summary>
            <div className="card-surface mt-2 w-56 p-2 shadow-lg">
              <button
                type="button"
                className="block w-full px-3 py-2 text-left font-semibold text-navy hover:bg-page"
                onClick={() => window.print()}
              >
                {t('printAnswer')}
              </button>
              <button
                type="button"
                className="block w-full px-3 py-2 text-left font-semibold text-navy hover:bg-page"
                onClick={() => void copy(sourceList)}
                disabled={!sourceList}
              >
                {t('sourcesLabel')}
              </button>
            </div>
          </details>
        )}
      </div>
      <p className="mt-2 min-h-[1.5rem] text-sm font-semibold text-navy" aria-live="polite">
        {copyState === 'copied' ? t('copied') : copyState === 'failed' ? t('copyFailed') : ''}
      </p>
      {!isSupported && <p className="text-sm text-muted">{t('voiceUnsupportedAnswer')}</p>}
    </section>
  );
}
