import { useEffect, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';
import ConversationTurnView from '../components/ConversationTurnView';
import NoticePill from '../components/NoticePill';
import ProgressBar from '../components/ProgressBar';
import ProgressSteps from '../components/ProgressSteps';
import QuestionCard from '../components/QuestionCard';
import UserBubble from '../components/UserBubble';
import { useI18n } from '../i18n/I18nProvider';
import type {
  InsufficientResult,
  JobStep,
  SufficientResult,
  ThreadTurn,
} from '../types';


type PreviewState =
  | 'answered'
  | 'short-answer'
  | 'short-notice'
  | 'pending'
  | 'no-service-match'
  | 'limitation'
  | 'long'
  | 'expired';

const STEPS: JobStep[] = [
  { key: 'understanding', status: 'done' },
  { key: 'finding_service', status: 'done' },
  { key: 'checking_evidence', status: 'in_progress' },
  { key: 'preparing_answer', status: 'pending' },
];

const GENERATED_AT = '2026-01-15T09:30:00.000Z';

const SUFFICIENT: SufficientResult = {
  status: 'sufficient',
  question: 'How much is the business permit?',
  detected_language: 'en',
  answer_language: 'en',
  language_fallback: false,
  service: { id: 'business-permit', name: 'business_permit', title: 'Business Permit' },
  answer: {
    intro: 'The approved guide lists the base fee and documentary requirements below.',
    requirements: ['Accomplished application form', 'Valid ID', 'Barangay clearance'],
    office: { name: 'Dapitan City Business Permit Office', location: 'Dapitan City Hall' },
    fees: { amount: '₱500', note: 'Sample base fee' },
    processing_time: '3 working days',
    conditions: 'Submit the complete set of documents before payment.',
  },
  is_sample: true,
  sources: [
    {
      id: 'preview-source',
      title: 'Business Permit Applicant Guide',
      office: 'Dapitan City eBOSS',
      status: 'approved',
      is_sample: true,
      issue_date: GENERATED_AT,
      valid_until: null,
      referenced_fields: ['fees', 'requirements', 'office', 'processing_time'],
      description: 'Illustrative approved source',
    },
  ],
  official_portal: {
    name: 'Dapitan City eBOSS',
    description: 'Official service portal preview.',
    url: '#',
    display_url: 'eboss.example.local',
  },
  checking_summary: {
    mode: 'full',
    mapping: { service_title: 'Business Permit', required_fields: ['fees'], score: 0.91 },
    retrieval: {},
    assessment: [],
    selective_retrieval: {},
    decision: { status: 'sufficient' },
  },
  generated_at: GENERATED_AT,
  thread_id: 'preview-thread',
  turn_number: 1,
  standalone_question: 'How much is a business permit in Dapitan City?',
  focus_field: 'fees',
};

const SHORT_ANSWER: SufficientResult = {
  ...SUFFICIENT,
  question: 'how much is it?',
  standalone_question: 'Sanitary Permit: and how much is it?',
  focus_field: 'fees',
  short_answer: {
    text: 'The Sanitary Permit fee is ₱500 (Processing fee).',
    field: 'fees',
    source_title: SUFFICIENT.sources[0].title,
  },
};

const INSUFFICIENT: InsufficientResult = {
  status: 'insufficient',
  reason_code: 'missing_fields',
  missing_fields: ['validity'],
  question: 'When does the permit expire?',
  detected_language: 'en',
  answer_language: 'en',
  service: SUFFICIENT.service,
  requested_topics: ['validity'],
  limitation: {
    texts: {
      en: {
        headline: "We couldn't fully verify this information.",
        explanation: 'The approved source does not state a validity period for this service.',
        summary: 'No answer is provided for the validity period.',
      },
    },
  },
  referral: {
    office_name: 'Dapitan City Business Permit Office',
    location: 'Dapitan City Hall',
    guidance: {
      en: 'Ask the office how long the permit remains valid and what to prepare.',
    },
    links: [],
    is_default: false,
  },
  compact_referral: {
    office_name: 'Dapitan City Business Permit Office',
    links: [],
  },
  official_portal: SUFFICIENT.official_portal,
  checking_summary: {
    mode: 'full',
    mapping: {},
    retrieval: {},
    assessment: [],
    selective_retrieval: {},
    decision: { status: 'insufficient', reason_code: 'missing_fields' },
  },
  generated_at: GENERATED_AT,
  thread_id: 'preview-thread',
  turn_number: 2,
  standalone_question: 'How long is a Dapitan City business permit valid?',
  focus_field: 'conditions',
};

const SHORT_NOTICE: InsufficientResult = {
  ...INSUFFICIENT,
  question: 'how much is it?',
  standalone_question: 'Sanitary Permit: and how much is it?',
  focus_field: 'fees',
  requested_topics: ['fees'],
  short_notice: 'We could not confirm the fee for Sanitary Permit from approved sources.',
  context_carried: true,
};

const NO_SERVICE_MATCH: InsufficientResult = {
  ...INSUFFICIENT,
  reason_code: 'no_service_match',
  question: 'Can you help with my tax return?',
  standalone_question: 'Can you help with my tax return?',
  service: null,
  requested_topics: [],
  focus_field: null,
};

const TURNS: ThreadTurn[] = [
  {
    turn_id: 'preview-turn-1',
    job_id: 'preview-job-1',
    question: SUFFICIENT.question,
    standalone_question: SUFFICIENT.standalone_question ?? SUFFICIENT.question,
    service_id: SUFFICIENT.service.id,
    service_title: SUFFICIENT.service.title,
    language: 'en',
    decision: 'sufficient',
    created_at: GENERATED_AT,
  },
  {
    turn_id: 'preview-turn-2',
    job_id: null,
    question: 'What about medical certificates?',
    standalone_question: 'What about medical certificates?',
    service_id: null,
    service_title: null,
    language: 'en',
    decision: 'unsupported',
    created_at: GENERATED_AT,
  },
];

export default function DevChatPreviewPage() {
  const [searchParams] = useSearchParams();
  const { t } = useI18n();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const stateParam = searchParams.get('state');
  const state: PreviewState =
    stateParam === 'short-answer' ||
    stateParam === 'short-notice' ||
    stateParam === 'pending' ||
    stateParam === 'no-service-match' ||
    stateParam === 'limitation' ||
    stateParam === 'long' ||
    stateParam === 'expired'
      ? stateParam
      : 'answered';

  useEffect(() => {
    document.title = `Chat preview (${state}) | ConnectHub`;
    headingRef.current?.focus();
    return () => {
      document.title = 'ConnectHub';
    };
  }, [state]);

  if (state === 'expired') {
    return (
      <div className="conversation-shell">
        <section className="card-surface mt-6 p-6 md:p-8" role="alert" aria-labelledby="preview-expired-title">
          <h1
            id="preview-expired-title"
            ref={headingRef}
            tabIndex={-1}
            className="text-3xl font-bold text-navy focus:outline-none"
          >
            {t('conversationExpiredTitle')}
          </h1>
          <p className="main-copy mt-3 text-body">{t('conversationExpiredBody')}</p>
          <button type="button" className="primary-button mt-6 px-6 font-bold">
            {t('conversationStartNew')}
          </button>
        </section>
      </div>
    );
  }

  return (
    <div className="conversation-shell">
      <div className="conversation-top-bar">
        <button type="button" className="control-outline min-h-[48px] px-5 font-semibold">
          {t('conversationBack')}
        </button>
        <div className="conversation-composer-actions">
          <button type="button" className="control-outline px-5 font-semibold">
            {t('conversationCopyConversation')}
          </button>
          <button type="button" className="control-outline px-5 font-semibold">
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
      </header>

      <div className="conversation-layout mt-8">
        <div>
          <div className="conversation-log" role="log" aria-live="polite" aria-label={t('conversationLogLabel')}>
            <div className="conversation-greeting">
              <p className="conversation-greeting-bubble">{t('conversationGreeting')}</p>
            </div>
            {state === 'answered' && (
              <>
                <ConversationTurnView
                  turn={TURNS[0]}
                  result={SUFFICIENT}
                  expanded
                  onPreviewSource={() => {}}
                />
                <div className="conversation-suggestions mt-4">
                  <p className="conversation-suggestions-label">{t('conversationWhatElse')}</p>
                  <button type="button" className="conversation-chip control-outline">
                    {t('conversationSuggestionTime')}
                  </button>
                  <button type="button" className="conversation-chip control-outline">
                    {t('conversationSuggestionOffice')}
                  </button>
                </div>
              </>
            )}

            {state === 'short-answer' && (
              <>
                <ConversationTurnView
                  turn={{
                    turn_id: 'preview-short-answer',
                    job_id: 'preview-short-answer-job',
                    question: SHORT_ANSWER.question,
                    standalone_question:
                      SHORT_ANSWER.standalone_question ?? SHORT_ANSWER.question,
                    service_id: SHORT_ANSWER.service.id,
                    service_title: SHORT_ANSWER.service.title,
                    language: 'en',
                    decision: 'sufficient',
                    created_at: GENERATED_AT,
                  }}
                  result={SHORT_ANSWER}
                  expanded
                  onPreviewSource={() => {}}
                />
                <div className="conversation-suggestions mt-4">
                  <p className="conversation-suggestions-label">{t('conversationWhatElse')}</p>
                  <button type="button" className="conversation-chip control-outline">
                    {t('conversationSuggestionTime')}
                  </button>
                  <button type="button" className="conversation-chip control-outline">
                    {t('conversationSuggestionOffice')}
                  </button>
                </div>
              </>
            )}

            {state === 'short-notice' && (
              <ConversationTurnView
                turn={{
                  turn_id: 'preview-short-notice',
                  job_id: 'preview-short-notice-job',
                  question: SHORT_NOTICE.question,
                  standalone_question:
                    SHORT_NOTICE.standalone_question ?? SHORT_NOTICE.question,
                  service_id: SHORT_NOTICE.service?.id ?? null,
                  service_title: SHORT_NOTICE.service?.title ?? null,
                  language: 'en',
                  decision: 'insufficient',
                  created_at: GENERATED_AT,
                }}
                result={SHORT_NOTICE}
                expanded
                onPreviewSource={() => {}}
              />
            )}

            {state === 'limitation' && (
              <ConversationTurnView
                turn={{
                  turn_id: 'preview-limitation',
                  job_id: 'preview-job-2',
                  question: INSUFFICIENT.question,
                  standalone_question:
                    INSUFFICIENT.standalone_question ?? INSUFFICIENT.question,
                  service_id: INSUFFICIENT.service?.id ?? null,
                  service_title: INSUFFICIENT.service?.title ?? null,
                  language: 'en',
                  decision: 'insufficient',
                  created_at: INSUFFICIENT.generated_at ?? GENERATED_AT,
                }}
                result={INSUFFICIENT}
                expanded
                onPreviewSource={() => {}}
              />
            )}

            {state === 'no-service-match' && (
              <>
                <ConversationTurnView
                  turn={{
                    turn_id: 'preview-no-service',
                    job_id: 'preview-no-service-job',
                    question: NO_SERVICE_MATCH.question,
                    standalone_question:
                      NO_SERVICE_MATCH.standalone_question ?? NO_SERVICE_MATCH.question,
                    service_id: null,
                    service_title: null,
                    language: 'en',
                    decision: 'insufficient',
                    created_at: GENERATED_AT,
                  }}
                  result={NO_SERVICE_MATCH}
                  expanded
                  onPreviewSource={() => {}}
                />
                <p className="conversation-no-service-prompt mt-4">
                  {t('conversationNoServiceMatchPrompt')}
                </p>
                <div className="conversation-suggestions mt-4">
                  <p className="conversation-suggestions-label">{t('conversationTryServiceTopic')}</p>
                  <button type="button" className="conversation-chip control-outline">
                    Sanitary permit
                  </button>
                  <button type="button" className="conversation-chip control-outline">
                    Business permit
                  </button>
                  <button type="button" className="conversation-chip control-outline">
                    PWD ID
                  </button>
                </div>
              </>
            )}

            {state === 'pending' && (
              <div className="conversation-turn">
                <UserBubble question="How long does it take?" language="en" />
                <section className="conversation-status" role="status" aria-live="polite">
                  <p className="text-sm font-bold uppercase tracking-[0.16em] text-navy">
                    {t('checkingTitle')}
                  </p>
                  <ProgressBar progress={68} label={t('progressLabel')} />
                  <div className="mt-4">
                    <ProgressSteps steps={STEPS} currentStep={3} />
                  </div>
                </section>
                <button type="button" className="conversation-chip mt-4">
                  {t('conversationCancel')}
                </button>
              </div>
            )}

            {state === 'long' && (
              <>
                <div className="conversation-turn">
                  <UserBubble question={TURNS[0].question} language="en" />
                  <button type="button" className="conversation-collapsed" aria-expanded={false}>
                    <span className="conversation-collapsed-title">{SUFFICIENT.service.title}</span>
                    <span className="conversation-collapsed-summary">{SUFFICIENT.answer.intro}</span>
                    <span className="conversation-decision-badge">{t('conversationVerifiedLabel')}</span>
                    <span className="conversation-show-details">{t('conversationShowDetails')}</span>
                  </button>
                </div>
                <section className="conversation-notice" role="status">
                  <NoticePill tone="amber" label={t('conversationLongBody')} />
                  <button type="button" className="primary-button mt-4 px-6 font-bold">
                    {t('conversationNewConversation')}
                  </button>
                </section>
              </>
            )}
          </div>

          {state !== 'long' && (
            <div className="mt-6">
              <QuestionCard
                idPrefix="preview"
                question=""
                onQuestionChange={() => {}}
                onSubmit={() => {}}
                isSubmitting={false}
                error={null}
                textareaRef={textareaRef}
                onVoiceInput={() => {}}
                label={t('conversationFollowUpLabel')}
                placeholder={t('conversationPlaceholder')}
                submitLabel={t('conversationSend')}
                  privacyText={t('conversationPrivacy')}
                />
                <p className="main-copy mt-3 text-sm text-muted">
                  {t('conversationFollowUpDisclaimer')}
                </p>
              </div>
            )}
        </div>
      </div>
    </div>
  );
}
