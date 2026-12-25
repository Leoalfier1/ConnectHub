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
  idPrefix?: string;
  label?: string;
  placeholder?: string;
  submitLabel?: string;
  privacyText?: string;
  voiceLabel?: string;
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
  idPrefix,
  label,
  placeholder,
  submitLabel,
  privacyText,
  voiceLabel,
}: QuestionCardProps) {
  const { t } = useI18n();
  const questionId = idPrefix ? `question-${idPrefix}` : 'question';
  const labelId = idPrefix ? `question-label-${idPrefix}` : 'question-label';
  const privacyId = idPrefix ? `privacy-helper-${idPrefix}` : 'privacy-helper';
  const errorId = idPrefix ? `question-error-${idPrefix}` : 'question-error';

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
    <section className="card-surface p-6 md:p-8" aria-labelledby={labelId}>
      <form onSubmit={handleSubmit} noValidate>
        <label id={labelId} htmlFor={questionId} className="block text-lg font-bold text-navy">
          {label ?? t('questionLabel')}
        </label>
        <textarea
          ref={textareaRef}
          id={questionId}
          name="question"
          rows={3}
          maxLength={MAX_QUESTION_LENGTH}
          value={question}
          onChange={(event) => onQuestionChange(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={error ? undefined : placeholder ?? t('questionPlaceholder')}
          aria-invalid={Boolean(error)}
          aria-describedby={`${privacyId}${error ? ` ${errorId}` : ''}`}
          className={`question-textarea main-copy mt-3 ${error ? 'question-textarea--invalid' : ''}`}
        />

        <div className="mt-2 flex min-h-[1.5rem] items-center justify-between gap-4">
          <p id={privacyId} className="text-sm text-muted">
            {privacyText ?? t('privacyHelper')}
          </p>
          {question.length >= COUNTER_THRESHOLD && (
            <p className="shrink-0 text-sm font-medium text-muted" aria-live="polite">
              {t('characterCount', { count: question.length })}
            </p>
          )}
        </div>

        {error && (
          <QuestionErrorBlock
            id={errorId}
            message={error}
            helper={errorHelper ?? undefined}
          />
        )}

        <div className="mt-5 flex flex-wrap items-center gap-3">
          <button type="submit" disabled={isSubmitting} className="primary-button px-6 font-bold">
            <span aria-live="polite">{isSubmitting ? t('checking') : submitLabel ?? t('ask')}</span>
          </button>
          <button
            type="button"
            onClick={onVoiceInput}
            disabled={isSubmitting}
            className="control-outline px-5 font-semibold"
          >
            {voiceLabel ?? t('voiceInput')}
          </button>
        </div>
      </form>
    </section>
  );
}
