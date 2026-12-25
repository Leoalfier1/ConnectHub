import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ApiError, api, classifyRequestError } from '../api/client';
import ConversationTurnView from '../components/ConversationTurnView';
import NoticePill from '../components/NoticePill';
import ProgressBar from '../components/ProgressBar';
import ProgressSteps from '../components/ProgressSteps';
import QuestionCard from '../components/QuestionCard';
import SourcePreviewDialog from '../components/SourcePreviewDialog';
import UserBubble from '../components/UserBubble';
import VoiceQuestionDialog from '../components/VoiceQuestionDialog';
import { useI18n } from '../i18n/I18nProvider';
import { useJobStatus, type JobStatusError } from '../hooks/useJobStatus';
import { useVoiceQuestion } from '../hooks/useVoiceQuestion';
import type { AskResultResponse, JobStep, Language, ServiceTopic, Thread } from '../types';
import { languageLabelKey } from '../utils/answer';
import { getConnectionKind } from '../utils/connection';
import { resolveAnswerLanguage, resolveLimitationText } from '../utils/limitation';
import {
  clearClientRequestId,
  clearLastQuestion,
  clearPendingQuestion,
  clearThreadId,
  clearThreadJobIds,
  createClientRequestId,
  readResult,
  saveClientRequestId,
  saveLastQuestion,
  savePendingQuestion,
  saveResult,
  saveThreadId,
  saveThreadJobId,
} from '../utils/storage';

const MAX_THREAD_TURNS = 10;
const MAX_QUESTION_LENGTH = 500;
const HAS_LETTER = /[^\W\d_]/u;
const CHECKING_STEPS: JobStep[] = [
  { key: 'understanding', status: 'in_progress' },
  { key: 'finding_service', status: 'pending' },
  { key: 'checking_evidence', status: 'pending' },
  { key: 'preparing_answer', status: 'pending' },
];

type ThreadLoadState = 'loading' | 'ready' | 'expired' | 'error';
type InlineTone = 'amber' | 'red';

interface InlineError {
  tone: InlineTone;
  message: string;
  retry?: () => void;
}

interface PendingState {
  jobId: string;
  question: string;
  clientRequestId: string;
}

type ResultMap = Record<string, AskResultResponse>;
type TopicKey = 'requirements' | 'office' | 'fees' | 'processing_time' | 'conditions';

const TOPIC_CHIPS: Array<{
  key: TopicKey;
  labelKey:
    | 'conversationSuggestionFee'
    | 'conversationSuggestionTime'
    | 'conversationSuggestionOffice'
    | 'conversationSuggestionConditions'
    | 'requirementsLabel';
}> = [
  { key: 'requirements', labelKey: 'requirementsLabel' },
  { key: 'office', labelKey: 'conversationSuggestionOffice' },
  { key: 'fees', labelKey: 'conversationSuggestionFee' },
  { key: 'processing_time', labelKey: 'conversationSuggestionTime' },
  { key: 'conditions', labelKey: 'conversationSuggestionConditions' },
];
const TOPIC_KEYS = new Set<string>(TOPIC_CHIPS.map((chip) => chip.key));

function answeredTopics(result: AskResultResponse): Set<string> {
  if (result.status !== 'sufficient') {
    return new Set<string>();
  }
  const fields = result.focus_fields?.length
    ? result.focus_fields
    : result.short_answer?.fields?.length
      ? result.short_answer.fields
      : result.short_answer?.field
        ? [result.short_answer.field]
        : [];
  return new Set(fields.map((field) => field.toLowerCase()).filter((field) => TOPIC_KEYS.has(field)));
}

interface PendingTurnProps {
  jobId: string;
  question: string;
  language: Language;
  onComplete: (jobId: string, result: AskResultResponse) => void;
  onError: (jobId: string, error: JobStatusError) => void;
}

function PendingTurn({ jobId, question, language, onComplete, onError }: PendingTurnProps) {
  const { t } = useI18n();
  const { status, error } = useJobStatus(jobId);
  const completedRef = useRef(false);
  const errorRef = useRef(false);

  useEffect(() => {
    if (status?.status !== 'completed' || completedRef.current) {
      return;
    }
    completedRef.current = true;
    let active = true;
    void api
      .getJobResult(jobId)
      .then((result) => {
        if (active) {
          onComplete(jobId, result);
        }
      })
      .catch(() => {
        if (active) {
          onError(jobId, 'retries');
        }
      });
    return () => {
      active = false;
    };
  }, [jobId, onComplete, onError, status?.status]);

  useEffect(() => {
    if (error && !errorRef.current) {
      errorRef.current = true;
      onError(jobId, error);
    }
  }, [error, jobId, onError]);

  const steps = status?.steps ?? CHECKING_STEPS;
  const currentStep = status?.current_step ?? 1;
  const progress = status?.progress ?? 0;

  return (
    <div className="conversation-turn">
      <UserBubble question={question} language={language} />
      <section className="conversation-status" role="status" aria-live="polite">
        <p className="text-sm font-bold uppercase tracking-[0.16em] text-navy">
          {t('checkingTitle')}
        </p>
        <ProgressBar progress={progress} label={t('progressLabel')} indeterminate={!status} />
        <div className="mt-4">
          <ProgressSteps steps={steps} currentStep={currentStep} />
        </div>
      </section>
    </div>
  );
}

export default function ConversationPage() {
  const { threadId = '' } = useParams();
  const navigate = useNavigate();
  const { t, language: uiLanguage } = useI18n();
  const voice = useVoiceQuestion();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const answerHeadingRef = useRef<HTMLHeadingElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const resultsRef = useRef<ResultMap>({});
  const pendingRef = useRef<PendingState | null>(null);
  const submitQuestionRef = useRef<(text: string, clientRequestId?: string) => Promise<void>>(
    async () => {},
  );

  const [thread, setThread] = useState<Thread | null>(null);
  const [results, setResults] = useState<ResultMap>({});
  const [loadState, setLoadState] = useState<ThreadLoadState>('loading');
  const [question, setQuestion] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  const [inlineError, setInlineError] = useState<InlineError | null>(null);
  const [optimisticQuestion, setOptimisticQuestion] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingState | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [expandedTurns, setExpandedTurns] = useState<Record<string, boolean>>({});
  const [focusedTurnId, setFocusedTurnId] = useState<string | null>(null);
  const [previewId, setPreviewId] = useState<string | null>(null);
  const [copyState, setCopyState] = useState<'idle' | 'copied' | 'failed'>('idle');
  const [announcement, setAnnouncement] = useState('');
  const [serviceTopics, setServiceTopics] = useState<ServiceTopic[]>([]);

  const setResultForJob = useCallback((jobId: string, value: AskResultResponse) => {
    resultsRef.current[jobId] = value;
    setResults((previous) => ({ ...previous, [jobId]: value }));
    saveResult(jobId, value);
  }, []);

  const applyThread = useCallback(
    (response: Thread, focusLatest = false) => {
      setThread(response);
      saveThreadId(response.id);

      const cached: ResultMap = {};
      response.turns.forEach((turn) => {
        if (!turn.job_id) {
          return;
        }
        const stored = readResult<AskResultResponse>(turn.job_id);
        if (stored) {
          cached[turn.job_id] = stored;
        }
      });
      resultsRef.current = { ...cached, ...resultsRef.current };
      setResults({ ...resultsRef.current });

      const completed = response.turns.filter((turn) => turn.job_id);
      const latest = completed[completed.length - 1] ?? null;
      if (latest) {
        if (focusLatest) {
          setFocusedTurnId(latest.turn_id);
        }
        completed.forEach((turn) => {
          if (!turn.job_id || resultsRef.current[turn.job_id]) {
            return;
          }
          const jobId = turn.job_id;
          void api
            .getJobResult(jobId)
            .then((value) => setResultForJob(jobId, value))
            .catch(() => {});
        });
      }
    },
    [setResultForJob],
  );

  const refreshThread = useCallback(
    async (id: string, focusLatest = false) => {
      const response = await api.getThread(id);
      applyThread(response, focusLatest);
      setLoadState('ready');
      return response;
    },
    [applyThread],
  );

  useEffect(() => {
    document.title = 'Your conversation | ConnectHub';
    return () => {
      document.title = 'ConnectHub';
    };
  }, []);

  useEffect(() => {
    let active = true;
    api
      .getHomeContent(uiLanguage)
      .then((content) => {
        if (active) {
          setServiceTopics(content.service_topics ?? []);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [uiLanguage]);

  useEffect(() => {
    headingRef.current?.focus();
  }, [loadState]);

  useEffect(() => {
    let active = true;
    setThread(null);
    setResults({});
    resultsRef.current = {};
    setLoadState('loading');
    void api
      .getThread(threadId)
      .then((response) => {
        if (!active) {
          return;
        }
        applyThread(response);
        setLoadState('ready');
      })
      .catch((reason: unknown) => {
        if (!active) {
          return;
        }
        setLoadState(reason instanceof ApiError && reason.status === 404 ? 'expired' : 'error');
      });
    return () => {
      active = false;
    };
  }, [applyThread, threadId]);

  useEffect(() => {
    pendingRef.current = pending;
  }, [pending]);

  useEffect(() => {
    if (!focusedTurnId) {
      return;
    }
    const frame = window.requestAnimationFrame(() => {
      answerHeadingRef.current?.focus();
      setFocusedTurnId(null);
    });
    return () => window.cancelAnimationFrame(frame);
  }, [focusedTurnId, thread, results]);

  const startNewConversation = useCallback(() => {
    clearThreadId();
    clearThreadJobIds();
    clearClientRequestId();
    clearLastQuestion();
    setPending(null);
    setOptimisticQuestion(null);
    navigate('/', { replace: true, state: { prefill: '', focusInput: true } });
  }, [navigate]);

  const submitQuestion = async (raw: string, reuseClientRequestId?: string) => {
    const trimmed = raw.trim();
    if (!trimmed || !HAS_LETTER.test(trimmed)) {
      setFormError(t('errorRequired'));
      textareaRef.current?.focus();
      return;
    }
    if (trimmed.length > MAX_QUESTION_LENGTH) {
      setFormError(t('errorTooLong'));
      textareaRef.current?.focus();
      return;
    }
    if (pending || (thread?.turns.length ?? 0) >= MAX_THREAD_TURNS) {
      setInlineError({ tone: 'amber', message: t('conversationLongBody') });
      return;
    }

    const clientRequestId = reuseClientRequestId ?? createClientRequestId();
    setFormError(null);
    setInlineError(null);
    setOptimisticQuestion(trimmed);
    setIsSubmitting(true);
    saveLastQuestion(trimmed);
    saveClientRequestId(clientRequestId);
    saveThreadId(threadId);

    if (getConnectionKind() === 'offline') {
      setInlineError({
        tone: 'amber',
        message: t('offlineStill'),
        retry: () => void submitQuestion(trimmed, clientRequestId),
      });
      setIsSubmitting(false);
      return;
    }

    try {
      const response = await api.createJob({
        question: trimmed,
        ui_language: uiLanguage,
        thread_id: threadId,
        client_request_id: clientRequestId,
      });
      if (response.status === 'unsupported') {
        const turnId = `unsupported-${response.turn_number ?? Date.now()}`;
        setThread((previous) =>
          previous
            ? {
                ...previous,
                turns: [
                  ...previous.turns,
                  {
                    turn_id: turnId,
                    job_id: null,
                    question: trimmed,
                    standalone_question: trimmed,
                    service_id: null,
                    service_title: null,
                    language: response.detected_language,
                    decision: 'unsupported',
                    created_at: new Date().toISOString(),
                  },
                ],
              }
            : previous,
        );
        setOptimisticQuestion(null);
        setQuestion('');
        setInlineError({ tone: 'red', message: t('unsupportedAnnouncement') });
        return;
      }

      saveThreadJobId(response.job_id);
      savePendingQuestion(response.job_id, trimmed);
      const nextPending: PendingState = {
        jobId: response.job_id,
        question: trimmed,
        clientRequestId,
      };
      pendingRef.current = nextPending;
      setPending(nextPending);
      setQuestion('');
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 404) {
        setLoadState('expired');
        setOptimisticQuestion(null);
        return;
      }
      if (reason instanceof ApiError && reason.status === 409) {
        setOptimisticQuestion(null);
        setInlineError({ tone: 'amber', message: t('conversationLongBody') });
        return;
      }
      if (reason instanceof ApiError && reason.status === 400) {
        setInlineError({ tone: 'red', message: t('errorPrivacy') });
        return;
      }
      if (reason instanceof ApiError && reason.status === 429) {
        setInlineError({
          tone: 'amber',
          message: reason.message || t('errorRateLimit'),
          retry: () => void submitQuestion(trimmed, clientRequestId),
        });
        return;
      }
      const failure = await classifyRequestError(reason);
      if (failure === 'offline') {
        setInlineError({
          tone: 'amber',
          message: t('offlineStill'),
          retry: () => void submitQuestion(trimmed, clientRequestId),
        });
        return;
      }
      if (failure === 'server_unreachable') {
        setInlineError({
          tone: 'amber',
          message: t('errorServerUnreachable'),
          retry: () => void submitQuestion(trimmed, clientRequestId),
        });
        return;
      }
      if (failure === 'server_error') {
        setInlineError({
          tone: 'red',
          message: t('errorServerSide'),
          retry: () => void submitQuestion(trimmed, clientRequestId),
        });
        return;
      }
      setInlineError({
        tone: 'red',
        message: t('errorGeneric'),
        retry: () => void submitQuestion(trimmed, clientRequestId),
      });
    } finally {
      setIsSubmitting(false);
    }
  };
  submitQuestionRef.current = submitQuestion;

  const handlePendingComplete = useCallback(
    (jobId: string, result: AskResultResponse) => {
      setResultForJob(jobId, result);
      clearPendingQuestion(jobId);
      pendingRef.current = null;
      setPending(null);
      setOptimisticQuestion(null);
      setInlineError(null);
      setAnnouncement(
        result.status === 'sufficient' && result.short_answer
          ? result.short_answer.text
          : result.status === 'insufficient' && result.short_notice
            ? result.short_notice
            : t('conversationAnswerReady'),
      );
      void refreshThread(threadId, true).catch(() => {
        setInlineError({ tone: 'amber', message: t('errorGeneric') });
      });
    },
    [refreshThread, setResultForJob, t, threadId],
  );

  const handlePendingError = useCallback(
    (jobId: string, error: JobStatusError) => {
      const failed = pendingRef.current;
      pendingRef.current = null;
      setPending(null);
      clearPendingQuestion(jobId);
      const retry = failed
        ? () => void submitQuestionRef.current(failed.question, failed.clientRequestId)
        : undefined;
      const offline = error === 'network';
      const serverUnreachable = error === 'server_unreachable';
      const serverError = error === 'server_error';
      setInlineError({
        tone: offline || serverUnreachable ? 'amber' : 'red',
        message: offline
          ? t('offlineStill')
          : serverUnreachable
            ? t('errorServerUnreachable')
            : serverError
              ? t('errorServerSide')
              : t('errorMessage'),
        retry: error === 'not_found' ? undefined : retry,
      });
    },
    [t],
  );

  const handleCancelPending = async () => {
    if (!pending) {
      return;
    }
    const jobId = pending.jobId;
    try {
      await api.cancelJob(jobId);
      clearPendingQuestion(jobId);
      pendingRef.current = null;
      setPending(null);
      setOptimisticQuestion(null);
      setInlineError(null);
    } catch {
      setInlineError({ tone: 'red', message: t('errorGeneric') });
    }
  };

  const handleQuestionChange = (value: string) => {
    setQuestion(value.slice(0, MAX_QUESTION_LENGTH));
    if (value.trim()) {
      setFormError(null);
    }
  };

  const handleVoiceQuestion = () => {
    const spoken = voice.useQuestion();
    if (!spoken) {
      return;
    }
    handleQuestionChange(spoken);
    textareaRef.current?.focus();
  };

  const turns = thread?.turns ?? [];
  const completedTurns = turns.filter((turn) => turn.job_id && results[turn.job_id]);
  const lastSufficient = useMemo(() => {
    for (let index = completedTurns.length - 1; index >= 0; index -= 1) {
      const result = results[completedTurns[index].job_id ?? ''];
      if (result?.status === 'sufficient') {
        return result;
      }
    }
    return null;
  }, [completedTurns, results]);
  const isLimitReached = turns.length >= MAX_THREAD_TURNS || Boolean(pending);
  const latestTurn = turns.length > 0 ? turns[turns.length - 1] : null;
  const latestResult = latestTurn?.job_id ? results[latestTurn.job_id] ?? null : null;
  const latestUnsupported = Boolean(latestTurn && !latestTurn.job_id);
  const noServiceMatch =
    latestResult?.status === 'insufficient' && latestResult.reason_code === 'no_service_match';
  const activeService = latestResult?.service ?? lastSufficient?.service ?? null;
  const topicChips = useMemo(() => {
    if (latestUnsupported || pending || isSubmitting) {
      return [];
    }
    if (noServiceMatch) {
      return serviceTopics.map((topic) => ({
        key: `service-${topic.id}`,
        label: topic.title,
        question: `${topic.title} requirements`,
      }));
    }
    if (!activeService) {
      return [];
    }
    const answered = new Set<string>();
    completedTurns.forEach((turn) => {
      const result = turn.job_id ? results[turn.job_id] : null;
      if (result?.status === 'sufficient' && result.service?.id === activeService.id) {
        answeredTopics(result).forEach((topic) => answered.add(topic));
      }
    });
    const questions: Record<TopicKey, string> = {
      requirements: `${activeService.title} requirements`,
      office: `Where is the ${activeService.title} office?`,
      fees: `How much is the ${activeService.title}?`,
      processing_time: `How long does ${activeService.title} processing take?`,
      conditions: `Who can apply for ${activeService.title}?`,
    };
    return TOPIC_CHIPS.filter((chip) => !answered.has(chip.key)).map((chip) => ({
      key: chip.key,
      label: t(chip.labelKey),
      question: questions[chip.key],
    }));
  }, [activeService, completedTurns, isSubmitting, latestUnsupported, noServiceMatch, pending, results, serviceTopics, t]);

  const copyConversation = async () => {
    const lines = [t('conversationTitle')];
    turns.forEach((turn, index) => {
      lines.push(
        `${t('conversationYouLabel', { language: t(languageLabelKey(turn.language)) })}: ${turn.question}`,
      );
      const result = turn.job_id ? results[turn.job_id] : null;
      if (!result) {
        return;
      }
      const detailsExpanded = expandedTurns[turn.turn_id] ?? index === turns.length - 1;
      lines.push(
        result.status === 'sufficient'
          ? t('conversationVerifiedLabel')
          : t('conversationLimitationLabel'),
      );
      if (result.status === 'sufficient') {
        if (result.short_answer) {
          lines.push(result.short_answer.text);
          if (result.short_answer.source_title) {
            lines.push(t('conversationSourceLine', { title: result.short_answer.source_title }));
          }
        }
        if (!result.short_answer || detailsExpanded) {
          lines.push(
            result.service.title,
            result.answer.intro,
            `${t('requirementsLabel')}: ${result.answer.requirements.join(' · ')}`,
            `${t('officeLabel')}: ${[result.answer.office.name, result.answer.office.location].filter(Boolean).join(' — ')}`,
            `${t('feesLabel')}: ${[result.answer.fees.amount, result.answer.fees.note].filter(Boolean).join(' — ')}`,
            `${t('processingTimeLabel')}: ${result.answer.processing_time}`,
            `${t('conditionsLabel')}: ${result.answer.conditions}`,
          );
          result.sources.forEach((source) => {
            lines.push(t('conversationSourceLine', { title: source.title }));
          });
        }
      } else if (result.short_notice) {
        lines.push(result.short_notice);
      } else {
        const answerLanguage = resolveAnswerLanguage(result.answer_language, result.detected_language);
        const text = resolveLimitationText(result, answerLanguage, {
          headline: t('limitationFallbackHeadline'),
          explanation: t('limitationFallbackExplanation'),
          summary: t('limitationFallbackSummary'),
        });
        lines.push(text.headline, text.explanation);
      }
    });
    lines.push(t('footerNote'));
    try {
      await navigator.clipboard.writeText(lines.filter(Boolean).join('\n\n'));
      setCopyState('copied');
    } catch {
      setCopyState('failed');
    }
  };

  if (loadState === 'expired') {
    return (
      <div className="conversation-shell">
        <div className="conversation-top-bar">
          <Link
            to="/"
            state={{ prefill: '', focusInput: true }}
            onClick={() => {
              clearThreadId();
              clearThreadJobIds();
              clearLastQuestion();
            }}
            className="control-outline inline-flex min-h-[48px] items-center px-5 font-semibold no-underline"
          >
            {t('conversationBack')}
          </Link>
        </div>
        <section className="card-surface mt-6 p-6 md:p-8" role="alert" aria-labelledby="expired-title">
          <h1
            id="expired-title"
            ref={headingRef}
            tabIndex={-1}
            className="text-3xl font-bold text-navy focus:outline-none"
          >
            {t('conversationExpiredTitle')}
          </h1>
          <p className="main-copy mt-3 text-body">{t('conversationExpiredBody')}</p>
          <button
            type="button"
            className="primary-button mt-6 px-6 font-bold"
            onClick={startNewConversation}
          >
            {t('conversationStartNew')}
          </button>
        </section>
      </div>
    );
  }

  if (loadState === 'loading') {
    return (
      <div className="conversation-shell">
        <p className="main-copy text-muted" aria-live="polite">
          {t('answerLoading')}
        </p>
      </div>
    );
  }

  if (loadState === 'error') {
    return (
      <div className="conversation-shell">
        <div className="conversation-top-bar">
          <Link to="/" className="control-outline inline-flex min-h-[48px] items-center px-5 font-semibold no-underline">
            {t('conversationBack')}
          </Link>
        </div>
        <section className="card-surface mt-6 p-6" role="alert" aria-labelledby="thread-error-title">
          <h1 id="thread-error-title" ref={headingRef} tabIndex={-1} className="text-2xl font-bold text-navy focus:outline-none">
            {t('errorTitle')}
          </h1>
          <p className="main-copy mt-2 text-body">{t('errorMessage')}</p>
          <button
            type="button"
            className="control-outline mt-5 px-5 font-semibold"
            onClick={() => {
              setLoadState('loading');
              void refreshThread(threadId).catch(() => setLoadState('error'));
            }}
          >
            {t('tryAgain')}
          </button>
        </section>
      </div>
    );
  }

  return (
    <div className="conversation-shell">
      <div className="conversation-top-bar">
        <Link
          to="/"
          state={{ prefill: '', focusInput: true }}
          onClick={() => {
            clearThreadId();
            clearThreadJobIds();
            clearLastQuestion();
          }}
          className="control-outline inline-flex min-h-[48px] items-center px-5 font-semibold no-underline"
        >
          {t('conversationBack')}
        </Link>
        <div className="conversation-composer-actions">
          <button type="button" className="control-outline px-5 font-semibold" onClick={() => void copyConversation()}>
            {t('conversationCopyConversation')}
          </button>
          <button
            type="button"
            className="control-outline px-5 font-semibold"
            onClick={startNewConversation}
          >
            {t('conversationNewConversation')}
          </button>
        </div>
      </div>

      <header className="mt-6">
        <h1
          ref={headingRef}
          tabIndex={-1}
          className="text-4xl font-bold leading-tight tracking-tight text-navy focus:outline-none md:text-5xl"
        >
          {t('conversationTitle')}
        </h1>
        <p className="main-copy mt-3 text-lg text-muted">{t('conversationSubtitle')}</p>
        <p className="mt-2 min-h-[1.5rem] text-sm font-semibold text-navy" aria-live="polite">
          {copyState === 'copied'
            ? t('conversationCopiedNotice')
            : copyState === 'failed'
              ? t('copyFailed')
              : ''}
        </p>
      </header>

      <div className="conversation-layout mt-8">
        <div>
          <div className="conversation-log" role="log" aria-live="polite" aria-label={t('conversationLogLabel')}>
            {thread?.greeting_key === 'conversation.greeting' && (
              <div className="conversation-greeting">
                <p className="conversation-greeting-bubble">{t('conversationGreeting')}</p>
              </div>
            )}
            {turns.map((turn, index) => {
              if (!turn.job_id) {
                return (
                  <div className="conversation-turn" key={turn.turn_id}>
                    <UserBubble question={turn.question} language={turn.language} />
                    <section className="conversation-notice" role="status" aria-label={t('conversationAnsweredLabel')}>
                      <NoticePill tone="red" label={t('unsupportedAnnouncement')} />
                    </section>
                  </div>
                );
              }
              const result = results[turn.job_id];
              if (!result) {
                return null;
              }
              const expanded = expandedTurns[turn.turn_id] ?? index === turns.length - 1;
              return (
                <ConversationTurnView
                  key={turn.turn_id}
                  turn={turn}
                  result={result}
                  expanded={expanded}
                  onToggle={() =>
                    setExpandedTurns((previous) => ({
                      ...previous,
                      [turn.turn_id]: !expanded,
                    }))
                  }
                  onPreviewSource={setPreviewId}
                  headingRef={turn.turn_id === focusedTurnId ? answerHeadingRef : undefined}
                />
              );
            })}

            {optimisticQuestion && !pending && (
              <div className="conversation-turn">
                <UserBubble question={optimisticQuestion} language={uiLanguage} />
                {isSubmitting && (
                  <section className="conversation-status" role="status" aria-live="polite">
                    <p className="text-sm font-bold uppercase tracking-[0.16em] text-navy">
                      {t('checkingTitle')}
                    </p>
                    <ProgressBar progress={0} label={t('progressLabel')} indeterminate />
                    <div className="mt-4">
                      <ProgressSteps steps={CHECKING_STEPS} currentStep={1} />
                    </div>
                  </section>
                )}
              </div>
            )}

            {pending && (
              <PendingTurn
                jobId={pending.jobId}
                question={pending.question}
                language={uiLanguage}
                onComplete={handlePendingComplete}
                onError={handlePendingError}
              />
            )}

            {inlineError && (
              <section className="conversation-notice" role="alert">
                <NoticePill tone={inlineError.tone} label={inlineError.message} />
                {inlineError.retry && (
                  <button
                    type="button"
                    className="control-outline ml-3 px-5 font-semibold"
                    onClick={inlineError.retry}
                  >
                    {t('tryAgain')}
                  </button>
                )}
              </section>
            )}
          </div>

          {pending && (
            <button
              type="button"
              className="conversation-chip mt-4"
              onClick={() => void handleCancelPending()}
            >
              {t('conversationCancel')}
            </button>
          )}

          {isLimitReached ? (
            <section className="conversation-notice mt-6" role="status">
              <p className="main-copy font-semibold text-navy">{t('conversationLongBody')}</p>
              <button
                type="button"
                className="primary-button mt-4 px-6 font-bold"
                onClick={startNewConversation}
              >
                {t('conversationNewConversation')}
              </button>
            </section>
          ) : (
            <>
              {noServiceMatch && (
                <p className="conversation-no-service-prompt mt-6">
                  {t('conversationNoServiceMatchPrompt')}
                </p>
              )}
              {topicChips.length > 0 && (
                <div className="conversation-suggestions mt-6">
                  <p className="conversation-suggestions-label">
                    {t(noServiceMatch ? 'conversationTryServiceTopic' : 'conversationWhatElse')}
                  </p>
                  {topicChips.map((chip) => (
                    <button
                      key={chip.key}
                      type="button"
                      className="conversation-chip control-outline"
                      disabled={isSubmitting}
                      onClick={() => void submitQuestion(chip.question)}
                    >
                      {chip.label}
                    </button>
                  ))}
                </div>
              )}

              <div className="mt-6">
                <QuestionCard
                  idPrefix="conversation"
                  question={question}
                  onQuestionChange={handleQuestionChange}
                  onSubmit={() => void submitQuestion(question)}
                  isSubmitting={isSubmitting}
                  error={formError}
                  textareaRef={textareaRef}
                  onVoiceInput={voice.open}
                  label={t('conversationFollowUpLabel')}
                  placeholder={t('conversationPlaceholder')}
                  submitLabel={t('conversationSend')}
                  privacyText={t('conversationPrivacy')}
                />
                <p className="main-copy mt-3 text-sm text-muted">
                  {t('conversationFollowUpDisclaimer')}
                </p>
              </div>
            </>
          )}
        </div>
      </div>

      <p className="sr-only" aria-live="polite">
        {announcement}
      </p>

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

      {previewId && (
        <SourcePreviewDialog
          documentId={previewId}
          language={uiLanguage}
          onClose={() => setPreviewId(null)}
        />
      )}
    </div>
  );
}
