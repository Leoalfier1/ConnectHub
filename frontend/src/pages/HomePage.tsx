import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ApiError, api, classifyRequestError } from '../api/client';
import QuestionCard from '../components/QuestionCard';
import VoiceQuestionDialog from '../components/VoiceQuestionDialog';
import { useVoiceQuestion } from '../hooks/useVoiceQuestion';
import { useI18n } from '../i18n/I18nProvider';
import type { ApiErrorCode, CheckingNavigationState, UnsupportedNavigationState } from '../types';
import { getConnectionKind } from '../utils/connection';
import {
  createClientRequestId,
  readLastQuestion,
  saveClientRequestId,
  saveLastQuestion,
  savePendingQuestion,
  saveThreadId,
  saveThreadJobId,
  saveUnsupportedState,
} from '../utils/storage';

const MAX_QUESTION_LENGTH = 500;
const HAS_LETTER = /[^\W\d_]/u;

export default function HomePage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { t, language } = useI18n();
  const voice = useVoiceQuestion();
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const [question, setQuestion] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<ApiErrorCode | 'empty_question' | null>(null);
  const [notice, setNotice] = useState<string | null>(
    (location.state as CheckingNavigationState | null)?.notice ?? null,
  );
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    const state = location.state as CheckingNavigationState | null;
    const restored = state ? state.prefill ?? state.question : readLastQuestion();
    setQuestion(restored.slice(0, MAX_QUESTION_LENGTH));
    setError(null);
    setErrorCode(null);
    setNotice(state?.notice ?? null);
    if (state?.focusInput) {
      requestAnimationFrame(() => {
        const textarea = textareaRef.current;
        if (!textarea) {
          return;
        }
        textarea.focus();
        const end = textarea.value.length;
        textarea.setSelectionRange(end, end);
      });
    }
  }, [location.state]);

  const handleQuestionChange = (value: string) => {
    setQuestion(value.slice(0, MAX_QUESTION_LENGTH));
    if (value.trim()) {
      setError(null);
      setErrorCode(null);
    }
  };

  const resolveError = (reason: unknown): { code: ApiErrorCode; message: string } => {
    if (reason instanceof ApiError) {
      if (reason.status === 422 && reason.code === 'empty_question') {
        return { code: 'empty_question', message: t('errorRequired') };
      }
      if (reason.status === 422 && reason.code === 'question_too_long') {
        return { code: 'question_too_long', message: t('errorTooLong') };
      }
      if (reason.status === 400) {
        return { code: 'invalid_request', message: t('errorPrivacy') };
      }
      if (reason.status === 429) {
        return { code: 'invalid_request', message: t('errorRateLimit') };
      }
    }
    return { code: 'invalid_request', message: t('errorGeneric') };
  };

  const handleSubmit = async () => {
    const trimmed = question.trim();
    if (!trimmed || !HAS_LETTER.test(trimmed)) {
      setError(t('errorRequired'));
      setErrorCode('empty_question');
      textareaRef.current?.focus();
      return;
    }
    if (trimmed.length > MAX_QUESTION_LENGTH) {
      setError(t('errorTooLong'));
      setErrorCode('question_too_long');
      textareaRef.current?.focus();
      return;
    }

    setIsSubmitting(true);
    setError(null);
    setErrorCode(null);
    setNotice(null);

    const clientRequestId = createClientRequestId();
    saveLastQuestion(trimmed);
    saveClientRequestId(clientRequestId);

    if (getConnectionKind() === 'offline') {
      navigate('/offline', {
        replace: true,
        state: { question: trimmed, kind: 'offline', clientRequestId },
      });
      setIsSubmitting(false);
      return;
    }

    try {
      const response = await api.createJob({
        question: trimmed,
        ui_language: language,
        client_request_id: clientRequestId,
      });
      if (response.status === 'unsupported') {
        const unsupportedState: UnsupportedNavigationState = {
          question: response.question,
          reason_code: response.reason_code,
          detected_language: response.detected_language,
        };
        saveUnsupportedState(unsupportedState);
        navigate('/unsupported', { replace: true, state: unsupportedState });
        return;
      }

      if (response.thread_id) {
        saveThreadId(response.thread_id);
        saveThreadJobId(response.job_id);
      }
      const state: CheckingNavigationState = { question: trimmed, clientRequestId };
      savePendingQuestion(response.job_id, trimmed);
      navigate(`/checking/${response.job_id}`, { state });
    } catch (reason) {
      const failure = await classifyRequestError(reason);
      if (failure === 'offline') {
        navigate('/offline', {
          replace: true,
          state: {
            question: trimmed,
            kind: 'offline',
            clientRequestId,
          },
        });
        return;
      }
      if (failure === 'server_unreachable') {
        setError(t('errorServerUnreachable'));
        setErrorCode('invalid_request');
        return;
      }
      if (failure === 'server_error') {
        setError(t('errorServerSide'));
        setErrorCode('internal_error');
        return;
      }
      const resolved = resolveError(reason);
      setError(resolved.message);
      setErrorCode(resolved.code);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleVoiceQuestion = () => {
    const spoken = voice.useQuestion();
    if (!spoken) {
      return;
    }
    handleQuestionChange(spoken);
    setNotice(null);
    textareaRef.current?.focus();
  };

  const errorHelper = errorCode === 'empty_question' ? t('emptyQuestionMessage') : null;

  return (
    <div className="space-y-8 md:space-y-12">
      <section className="max-w-3xl">
        <p className="text-sm font-bold uppercase tracking-[0.18em] text-navy">{t('eyebrow')}</p>
        <h1 className="mt-4 text-4xl font-bold leading-tight tracking-tight text-navy md:text-5xl lg:text-[3.5rem]">
          {t('heroTitle')}
        </h1>
      </section>

      {notice && (
        <p className="main-copy card-surface p-4 font-semibold text-navy" role="alert">
          {notice}
        </p>
      )}

      <QuestionCard
        question={question}
        onQuestionChange={handleQuestionChange}
        onSubmit={handleSubmit}
        isSubmitting={isSubmitting}
        error={error}
        errorHelper={errorHelper}
        textareaRef={textareaRef}
        onVoiceInput={voice.open}
      />

      {voice.isOpen && (
        <VoiceQuestionDialog
          isListening={voice.isListening}
          isSupported={voice.isSupported}
          transcript={voice.transcript}
          error={voice.error}
          onStart={voice.startListening}
          onStop={voice.stopListening}
          onUseQuestion={handleVoiceQuestion}
          onRetry={voice.startListening}
          onClose={voice.close}
        />
      )}
    </div>
  );
}
