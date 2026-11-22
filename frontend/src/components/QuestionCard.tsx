import { type FormEvent, type KeyboardEvent, type RefObject } from 'react';
import { useI18n } from '../i18n/I18nProvider';
import QuestionErrorBlock from './QuestionErrorBlock';

interface QuestionCardProps {
  question: string;
  onQuestionChange: (value: string) => void;
  onSubmit: () => void;
  isSubmitting: boolean;
  error: string | null;
  errorHelper?: string | null;
  textareaRef: RefObject<HTMLTextAreaElement>;
  onVoiceInput: () => void;
}

const MAX_QUESTION_LENGTH = 500;
const COUNTER_THRESHOLD = 450;

export default function QuestionCard({
  question,
  onQuestionChange,
  onSubmit,
  isSubmitting,
  error,
  errorHelper,
  textareaRef,
  onVoiceInput,
}: QuestionCardProps) {
  const { t } = useI18n();

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onSubmit();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
      event.preventDefault();
      onSubmit();
    }
  };

  return (
    <section className="card-surface p-6 md:p-8" aria-labelledby="question-label">
      <form onSubmit={handleSubmit} noValidate>
        <label id="question-label" htmlFor="question" className="block text-lg font-bold text-navy">
          {t('questionLabel')}
        </label>
        <textarea
          ref={textareaRef}
          id="question"
          name="question"
          rows={3}
          maxLength={MAX_QUESTION_LENGTH}
          value={question}
          onChange={(event) => onQuestionChange(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={error ? undefined : t('questionPlaceholder')}
          aria-invalid={Boolean(error)}
          aria-describedby={`privacy-helper${error ? ' question-error' : ''}`}
          className={`question-textarea main-copy mt-3 ${error ? 'question-textarea--invalid' : ''}`}
        />

        <div className="mt-2 flex min-h-[1.5rem] items-center justify-between gap-4">
          <p id="privacy-helper" className="text-sm text-muted">
            {t('privacyHelper')}
          </p>
          {question.length >= COUNTER_THRESHOLD && (
            <p className="shrink-0 text-sm font-medium text-muted" aria-live="polite">
              {t('characterCount', { count: question.length })}
            </p>
          )}
        </div>

        {error && <QuestionErrorBlock message={error} helper={errorHelper ?? undefined} />}

        <div className="mt-5 flex flex-wrap items-center gap-3">
          <button type="submit" disabled={isSubmitting} className="primary-button px-6 font-bold">
            <span aria-live="polite">{isSubmitting ? t('checking') : t('ask')}</span>
          </button>
          <button
            type="button"
            onClick={onVoiceInput}
            disabled={isSubmitting}
            className="control-outline px-5 font-semibold"
          >
            {t('voiceInput')}
          </button>
        </div>
      </form>
    </section>
  );
}
