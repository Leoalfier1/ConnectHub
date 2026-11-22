export type Language = 'en' | 'fil' | 'ceb';
export type TextSize = 'small' | 'normal' | 'large';

export interface TranslationMessages {
  skipToMain: string;
  brand: string;
  pilot: string;
  languageLabel: string;
  languageCebuano: string;
  languageFilipino: string;
  languageEnglish: string;
  textSizeLabel: string;
  textSizeDecrease: string;
  textSizeDefault: string;
  textSizeIncrease: string;
  highContrast: string;
  eyebrow: string;
  heroTitle: string;
  heroSubtitle: string;
  questionLabel: string;
  questionPlaceholder: string;
  ask: string;
  checking: string;
  voiceInput: string;
  stopListening: string;
  listening: string;
  voiceUnsupported: string;
  privacyHelper: string;
  errorRequired: string;
  emptyQuestionMessage: string;
  questionErrorPrefix: string;
  errorTooLong: string;
  errorPrivacy: string;
  errorRateLimit: string;
  errorGeneric: string;
  characterCount: string;
  tryQuestion: string;
  fallbackQuestions: string[];
  infoTitle: string;
  infoBody: string;
  step1Number: string;
  step1Title: string;
  step1Body: string;
  step2Number: string;
  step2Title: string;
  step2Body: string;
  step3Number: string;
  step3Title: string;
  step3Body: string;
  backToQuestion: string;
  backToQuestionShort: string;
  checkingTitle: string;
  checkingSubtitle: string;
  yourQuestionLabel: string;
  checkingStepUnderstanding: string;
  checkingStepFindingService: string;
  checkingStepCheckingEvidence: string;
  checkingStepPreparingAnswer: string;
  stepDescription1: string;
  stepDescription2: string;
  stepDescription3: string;
  stepDescription4: string;
  stepOfFour: string;
  progressLabel: string;
  progressAnnouncement: string;
  reassurance: string;
  reconnecting: string;
  errorTitle: string;
  errorMessage: string;
  tryAgain: string;
  stepCompleted: string;
  stepInProgress: string;
  stepPending: string;
  completionAnnouncement: string;
  answerLoading: string;
  footerBrand: string;
  footerNote: string;
  adminSignIn: string;
  answerTitle: string;
  answerQuestionLabel: string;
  answerLanguageLabel: string;
  answerMessageLabel: string;
  answerServiceLabel: string;
  askAnother: string;
  adminTitle: string;
  notFoundTitle: string;
  notFoundBody: string;
  goHome: string;
  verifiedAnswerEyebrow: string;
  verifiedAnswerTitle: string;
  verifiedAnswerSubtitle: string;
  backToHome: string;
  newQuestion: string;
  verifiedBadge: string;
  sampleNotice: string;
  requirementsLabel: string;
  officeLabel: string;
  feesLabel: string;
  processingTimeLabel: string;
  conditionsLabel: string;
  sourcesLabel: string;
  sourceCount: string;
  viewSource: string;
  closePreview: string;
  previewLoading: string;
  previewError: string;
  officialPortalLabel: string;
  officialPortalNote: string;
  howCheckedLabel: string;
  howCheckedMapping: string;
  howCheckedRetrieval: string;
  howCheckedAssessment: string;
  howCheckedSelective: string;
  howCheckedDecision: string;
  matchedKeywords: string;
  score: string;
  approvedPassages: string;
  supported: string;
  missing: string;
  needed: string;
  notNeeded: string;
  statusSufficient: string;
  statusInsufficient: string;
  copyAnswer: string;
  copied: string;
  copyFailed: string;
  printAnswer: string;
  moreActions: string;
  listen: string;
  stopListeningAnswer: string;
  voiceUnsupportedAnswer: string;
  insufficientTitle: string;
  insufficientBody: string;
  insufficientMissing: string;
  insufficientReasonNoServiceMatch: string;
  insufficientReasonNoApprovedDocuments: string;
  insufficientReasonMissingFields: string;
  insufficientReasonExpiredSource: string;
  insufficientFallback: string;
  insufficientService: string;
  generatedAt: string;
  answerLanguageNote: string;
  languageFallbackNote: string;
  sourceStatusApproved: string;
  sourceIssued: string;
  sourceValidUntil: string;
  referencedFields: string;
  sourceSection: string;
  sourcePreviewTitle: string;
  previewSampleSourceAction: string;
  previewSourceAction: string;
  sourcePreviewHeadingSample: string;
  sourcePreviewHeading: string;
  sourcePreviewSubtitleSample: string;
  sourcePreviewSubtitle: string;
  sourcePreviewNotice: string;
  sourcePreviewRequirements: string;
  sourcePreviewOfficeLine: string;
  sourcePreviewFeeSample: string;
  sourcePreviewFee: string;
  sourcePreviewFeeWithNote: string;
  sourcePreviewProcessingSample: string;
  sourcePreviewProcessing: string;
  sourcePreviewConditions: string;
  sourcePreviewIssueSample: string;
  sourcePreviewIssue: string;
  sourcePreviewValiditySample: string;
  sourcePreviewValidity: string;
  sourcePreviewFallbackNote: string;
  sourcePreviewClose: string;
  sourcePreviewLoadError: string;
  sourcePreviewNotFound: string;
  sourcePreviewTryAgain: string;
  voiceDialogTitle: string;
  voiceDialogSubtitle: string;
  voiceDialogPrivacy: string;
  voiceDialogStart: string;
  voiceDialogStop: string;
  voiceDialogListening: string;
  voiceDialogResultLabel: string;
  voiceDialogUseQuestion: string;
  voiceDialogTryAgain: string;
  voiceDialogClose: string;
  voiceDialogUnsupported: string;
  voiceDialogOffline: string;
  voiceDialogTimeout: string;
  voiceDialogNoSpeech: string;
  voiceDialogPermission: string;
  voiceDialogError: string;
  voiceDialogNetwork: string;
  limitationBadge: string;
  limitationAnnouncement: string;
  limitationFallbackHeadline: string;
  limitationFallbackExplanation: string;
  limitationFallbackSummary: string;
  limitationQuestionLabel: string;
  limitationDetectedLanguage: string;
  limitationAnswerLanguage: string;
  limitationLanguageNote: string;
  limitationReferralTitle: string;
  limitationOfficeLabel: string;
  limitationLocationLabel: string;
  limitationGuidanceLabel: string;
  limitationDirectoryLink: string;
  limitationContactLink: string;
  limitationDefaultReferral: string;
  limitationDefaultOffice: string;
  limitationDefaultLocation: string;
  limitationDefaultGuidance: string;
  limitationPrint: string;
  limitationGeneratedAt: string;
  limitationDisclaimer: string;
  offlinePill: string;
  serverPill: string;
  offlineH1: string;
  serverH1: string;
  offlineH2: string;
  serverH2: string;
  offlineParagraph: string;
  serverParagraph: string;
  offlineHelper: string;
  serverHelper: string;
  backToAsk: string;
  checkingConnection: string;
  askAnotherQuestion: string;
  yourQuestion: string;
  noticePrefix: string;
  offlineStill: string;
  serverStill: string;
  connectionRestored: string;
  offlineNow: string;
  offlineAnnouncement: string;
  serverAnnouncement: string;
  restoredAnnouncement: string;
  offlineNowAnnouncement: string;
  offlineDocTitle: string;
  serverDocTitle: string;
  unsupportedPill: string;
  unsupportedH1: string;
  unsupportedH2: string;
  unsupportedParagraph: string;
  unsupportedTryLabel: string;
  unsupportedExample: string;
  unsupportedAnnouncement: string;
  unsupportedDocTitle: string;
}

export interface SuggestedQuestion {
  id: string;
  text: string;
}

export interface HomeContent {
  suggested_questions: SuggestedQuestion[];
  max_question_length: number;
}

export interface AskRequest {
  question: string;
  ui_language: Language;
  client_request_id?: string;
}

export type JobStatusValue = 'running' | 'completed' | 'failed' | 'cancelled';
export type StepKey = 'understanding' | 'finding_service' | 'checking_evidence' | 'preparing_answer';
export type StepState = 'pending' | 'in_progress' | 'done';

export type ApiErrorCode = 'empty_question' | 'question_too_long' | 'invalid_request';

export type UnsupportedReasonCode =
  | 'medical'
  | 'legal'
  | 'personal'
  | 'off_topic'
  | 'manipulation';

export interface AskAcceptedResponse {
  job_id: string;
  status: 'running';
}

export interface AskUnsupportedResponse {
  status: 'unsupported';
  reason_code: UnsupportedReasonCode;
  question: string;
  detected_language: Language;
  suggested_question_key: 'business_permit_requirements';
}

export type AskResponse = AskAcceptedResponse | AskUnsupportedResponse;

export type NoticeTone = 'amber' | 'red' | 'green';

export interface ServiceSummary {
  id: string;
  name: string;
  title: string;
}

export interface OfficeInfo {
  name: string;
  location: string;
}

export interface FeeInfo {
  amount: string;
  note: string;
}

export interface AnswerContent {
  intro: string;
  requirements: string[];
  office: OfficeInfo;
  fees: FeeInfo;
  processing_time: string;
  conditions: string;
}

export interface SourceSummary {
  id: string;
  title: string;
  office: string;
  status: 'approved';
  is_sample: boolean;
  issue_date: string | null;
  valid_until: string | null;
  referenced_fields: string[];
  description: string | null;
}

export interface PortalInfo {
  name: string;
  description: string;
  url: string;
  display_url: string;
}

export interface CheckingSummary {
  mapping: {
    service_title?: string;
    required_fields?: string[];
    matched_keywords?: string[];
    score?: number;
  };
  retrieval: { approved_passages?: number };
  assessment: Array<{
    field: string;
    status: string;
    source_title?: string | null;
    section?: string | null;
  }>;
  selective_retrieval: { needed?: boolean; missing_fields?: string[] };
  decision: {
    status?: string;
    reason_code?: string | null;
    all_fields_supported?: boolean;
  };
}

export interface SufficientResult {
  status: 'sufficient';
  question: string;
  detected_language: Language;
  answer_language: Language;
  language_fallback: boolean;
  service: ServiceSummary;
  answer: AnswerContent;
  is_sample: boolean;
  sources: SourceSummary[];
  official_portal: PortalInfo | null;
  checking_summary: CheckingSummary;
  generated_at: string;
}

export interface LocalizedLimitationText {
  headline: string;
  explanation: string;
  summary: string;
}

export interface LimitationPayload {
  texts: Partial<Record<Language, LocalizedLimitationText>>;
}

export interface ReferralLink {
  key: 'directory' | 'contact';
  url: string;
}

export interface Referral {
  office_name: string;
  location: string | null;
  guidance: Partial<Record<Language, string>>;
  links: ReferralLink[];
  is_default: boolean;
}

export interface InsufficientResult {
  status: 'insufficient';
  reason_code: string;
  missing_fields: string[];
  question: string;
  detected_language: Language;
  answer_language?: Language;
  service: ServiceSummary | null;
  requested_topics?: string[];
  limitation?: LimitationPayload;
  referral?: Partial<Referral>;
  official_portal: PortalInfo | null;
  checking_summary: CheckingSummary;
  generated_at?: string;
}

export type AskResultResponse = SufficientResult | InsufficientResult;

export interface SourcePreviewOffice {
  name: string;
  location: string | null;
}

export interface SourcePreviewFees {
  amount: string;
  note: string;
}

export interface SourcePreview {
  id: string;
  title: string;
  is_sample: boolean;
  language: Language;
  language_fallback: boolean;
  office: SourcePreviewOffice | null;
  service_title: string | null;
  requirements: string[] | null;
  fees: SourcePreviewFees | null;
  processing_time: string | null;
  conditions: string | null;
  issue_date: string | null;
  valid_until: string | null;
}

export interface JobStep {
  key: StepKey;
  status: StepState;
}

export interface JobStatus {
  job_id: string;
  status: JobStatusValue;
  question: string;
  ui_language: Language;
  detected_language: Language | null;
  current_step: number;
  steps: JobStep[];
  progress: number;
  error: string | null;
}

export interface CancelResponse {
  status: 'cancelled';
}

export type ConnectionKind = 'offline' | 'server_unreachable';

export interface OfflineNavigationState {
  question?: string;
  kind?: ConnectionKind;
  returnTo?: string;
  jobId?: string;
  clientRequestId?: string;
}

export interface CheckingNavigationState {
  question: string;
  prefill?: string;
  focusInput?: boolean;
  notice?: string;
  clientRequestId?: string;
}

export interface UnsupportedNavigationState {
  question: string;
  reason_code: UnsupportedReasonCode;
  detected_language: Language;
}

export type VoiceEventType =
  | 'started'
  | 'offline'
  | 'timeout'
  | 'error'
  | 'submitted'
  | 'cancelled';

export interface VoiceEventRequest {
  event_type: VoiceEventType;
  language: Language;
  error_code?: string | null;
  duration_ms?: number | null;
}

export type VoiceQuestionError =
  | 'offline'
  | 'timeout'
  | 'no-speech'
  | 'permission'
  | 'network'
  | 'error';
