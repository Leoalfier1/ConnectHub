import assert from 'node:assert/strict';
import fs from 'node:fs';

const read = (relativePath) => fs.readFileSync(new URL(relativePath, import.meta.url), 'utf8');

const app = read('../src/App.tsx');
const checking = read('../src/pages/CheckingPage.tsx');
const conversation = read('../src/pages/ConversationPage.tsx');
const preview = read('../src/pages/DevChatPreviewPage.tsx');
const answerPage = read('../src/pages/AnswerPage.tsx');
const turnView = read('../src/components/ConversationTurnView.tsx');
const referralCard = read('../src/components/ReferralCard.tsx');
const shortAnswerCard = read('../src/components/ShortAnswerCard.tsx');
const answerCard = read('../src/components/AnswerCard.tsx');
const sourceLinkButton = read('../src/components/SourceLinkButton.tsx');
const sourcesRow = read('../src/components/SourcesRow.tsx');
const portalCard = read('../src/components/PortalCard.tsx');
const client = read('../src/api/client.ts');
const home = read('../src/pages/HomePage.tsx');
const jobStatus = read('../src/hooks/useJobStatus.ts');
const retryConnection = read('../src/hooks/useRetryConnection.ts');
const storage = read('../src/utils/storage.ts');
const types = read('../src/types/index.ts');
const styles = read('../src/index.css');
const en = read('../src/i18n/translations/en.ts');
const fil = read('../src/i18n/translations/fil.ts');
const ceb = read('../src/i18n/translations/ceb.ts');

const keys = [
  'conversationBack',
  'conversationGreeting',
  'conversationLogLabel',
  'conversationYouAskedLabel',
  'conversationAnsweredLabel',
  'conversationTitle',
  'conversationSubtitle',
  'conversationYouLabel',
  'conversationDetectedLabel',
  'conversationVerifiedLabel',
  'conversationLimitationLabel',
  'conversationFocusLabel',
  'conversationWhatElse',
  'conversationSuggestionFee',
  'conversationSuggestionTime',
  'conversationSuggestionOffice',
  'conversationSuggestionConditions',
  'conversationFollowUpLabel',
  'conversationPlaceholder',
  'conversationSend',
  'conversationPrivacy',
  'conversationFollowUpDisclaimer',
  'conversationTryServiceTopic',
  'conversationNoServiceMatchPrompt',
  'conversationOpenOfficial',
  'opensInNewTab',
  'conversationListenAnswer',
  'conversationCopyPrint',
  'conversationCopyConversation',
  'conversationCopiedNotice',
  'conversationAnswerReady',
  'conversationExpiredTitle',
  'conversationExpiredBody',
  'conversationStartNew',
  'conversationLongBody',
  'conversationNewConversation',
  'conversationShowDetails',
  'conversationBrandLabel',
  'conversationShowFullDetails',
  'conversationHideFullDetails',
  'conversationSourceLine',
  'conversationCopyAnswer',
  'shortNoticeFees',
  'shortNoticeProcessingTime',
  'shortNoticeOffice',
  'shortNoticeRequirements',
  'shortNoticeConditions',
  'conversationCancel',
  'errorServerUnreachable',
  'errorServerSide',
];

for (const [language, source] of [
  ['en', en],
  ['fil', fil],
  ['ceb', ceb],
]) {
  for (const key of keys) {
    assert.match(source, new RegExp(`${key}:`), `${language} is missing ${key}`);
  }
}

for (const value of [
  '← Ask another question',
  "Hi! Ask me about Dapitan City government services, and I'll use approved official sources to answer.",
  'Try asking about:',
  "I couldn't match a service yet. Try one of these:",
  'Your conversation',
  'Ask a follow-up without starting over. Your question stays in context.',
  'YOU · {{language}}',
  'Detected: {{language}}',
  'Answer based on official sources',
  "We couldn't fully verify this information.",
  'You asked about this',
  'What else would you like to know?',
  'How much is it?',
  'How long does it take?',
  'Where do I go?',
  'Who can apply?',
  'Your follow-up',
  'Ask a follow-up...',
  'Send',
  'Continue in Cebuano, Filipino or English. Avoid sharing personal information.',
  'Follow-up answers are checked against approved official sources.',
  'Open official source ↗',
  '(opens in a new tab)',
  'Listen to answer',
  'Copy / Print',
  'Copy conversation',
  'Answer ready',
  'This conversation has expired.',
  'Start a new conversation',
  'This conversation is long. Start a new conversation to continue.',
  'New conversation',
  'Show details',
  'Show full details',
  'Hide full details',
  'Source: {{title}}',
  'Copy this answer',
  'We could not confirm the fee for {{service}} from approved sources.',
  'We could not confirm the processing time for {{service}} from approved sources.',
  'We could not confirm the office for {{service}} from approved sources.',
  'We could not confirm the requirements for {{service}} from approved sources.',
  'We could not confirm the conditions for {{service}} from approved sources.',
  'Cancel',
  'Magkano po?',
  'Gaano katagal?',
  'Saan pupunta?',
  'Pila ang bayad?',
  'Unsa kadugay?',
  'Asa ko moadto?',
  'We couldn’t reach the server. Please try again.',
  'Something went wrong on our side. Please try again.',
]) {
  assert.ok(
    en.includes(value) || fil.includes(value) || ceb.includes(value),
    `missing expected conversation text: ${value}`,
  );
}

const sourceFiles = [];
function collectSourceFiles(directory) {
  for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
    const path = new URL(entry.name + (entry.isDirectory() ? '/' : ''), directory);
    if (entry.isDirectory()) {
      collectSourceFiles(path);
    } else if (entry.name.endsWith('.ts') || entry.name.endsWith('.tsx')) {
      sourceFiles.push(path);
    }
  }
}
collectSourceFiles(new URL('../src/', import.meta.url));
const sourceText = sourceFiles.map((path) => fs.readFileSync(path, 'utf8')).join('\n');

for (const removed of [
  'HowCheckedPanel',
  'conversationHowCheckedOpen',
  'conversationUnderstoodAs',
  'How this answer was checked +',
  'Understood as:',
  'Verified answer',
  'Here is what the approved sources say.',
  'Every line below is taken from evidence that passed the official-source check.',
  '← Back to home',
  'SourcesSidebar',
  'SourceCard',
  'conversationSourcesTitle',
  'conversationSourcesSubtitle',
  'conversationSourcesForLastAnswer',
  'conversationShowSources',
  'conversationApprovedSample',
  'previewSourceAction',
  'previewSampleSourceAction',
  'sourceStatusApproved',
]) {
  assert.ok(!sourceText.includes(removed), `removed string is still present: ${removed}`);
}

for (const expected of [
  'path="/chat/:threadId"',
  'path="/dev/chat-preview"',
  'DevChatPreview',
]) {
  assert.ok(app.includes(expected), `App.tsx is missing ${expected}`);
}

for (const expected of [
  '.getThread(threadId)',
  '.getHomeContent(uiLanguage)',
  'serviceTopics',
  'topicChips',
  "thread?.greeting_key === 'conversation.greeting'",
  'conversationNoServiceMatchPrompt',
  'MAX_THREAD_TURNS = 10',
  'role="log"',
  'aria-live="polite"',
  'useJobStatus(jobId)',
  'handlePendingComplete',
  'handlePendingError',
  'copyConversation',
  'conversationLongBody',
  'unsupportedAnnouncement',
  'conversation-suggestions-label',
  "t('conversationFollowUpDisclaimer')",
  'ConversationTurnView',
]) {
  assert.ok(conversation.includes(expected), `ConversationPage.tsx is missing ${expected}`);
}

for (const expected of [
  "stateParam === 'short-answer'",
  "stateParam === 'short-notice'",
  "stateParam === 'pending'",
  "stateParam === 'no-service-match'",
  "stateParam === 'limitation'",
  "stateParam === 'long'",
  "stateParam === 'expired'",
  'DevChatPreviewPage',
]) {
  assert.ok(preview.includes(expected), `DevChatPreviewPage.tsx is missing ${expected}`);
}

assert.ok(
  checking.includes('/chat/${encodeURIComponent(threadId)}'),
  'checking page is missing threaded completion navigation',
);
assert.ok(checking.includes("navigate(`/answer/${jobId}`"), 'legacy answer fallback is missing');
assert.ok(
  answerPage.includes('/chat/${encodeURIComponent(threadId)}'),
  'answer page is missing threaded redirect',
);
assert.ok(answerPage.includes('{ replace: true }'), 'threaded redirect must replace history');
assert.ok(answerPage.includes('ConversationTurnView'), 'answer page is missing conversation layout');
assert.ok(client.includes('getThread(threadId: string'), 'API client is missing getThread');
assert.ok(storage.includes('export function saveThreadId'), 'storage is missing saveThreadId');
assert.ok(storage.includes('export function readThreadId'), 'storage is missing readThreadId');
assert.ok(storage.includes('export function saveThreadJobId'), 'storage is missing saveThreadJobId');
assert.ok(types.includes('export interface Thread {'), 'types are missing Thread');
assert.ok(types.includes('focus_field?: string | null;'), 'types are missing focus_field');
assert.ok(types.includes('short_answer?: ShortAnswer | null;'), 'types are missing short_answer');
assert.ok(types.includes('short_notice?: string | null;'), 'types are missing short_notice');
assert.ok(
  turnView.includes('aria-controls={detailsId}'),
  'turn view is missing the full details toggle control',
);
assert.ok(turnView.includes('showBadge={false}'), 'turn view still duplicates the answer badge');
assert.ok(
  turnView.includes('!expanded && onToggle') && !turnView.includes('conversationShowSources'),
  'collapsed turn row still exposes the removed show-sources button',
);
assert.ok(turnView.includes('onPreviewSource={onPreviewSource}'), 'turn view is missing source preview wiring');
assert.ok(turnView.includes('<SourcesRow'), 'turn view is missing the inline sources row');
assert.ok(
  turnView.includes('conversation-collapsed-summary') &&
    turnView.includes('conversation-decision-badge'),
  'collapsed turn row is missing the summary and decision badge',
);
assert.ok(turnView.includes('result.context_carried'), 'turn view is missing carried-context notice');
assert.ok(
  turnView.includes('compactReferral={!isSufficient ? result.compact_referral : null}'),
  'threaded turn view is not using compact referral',
);
assert.ok(referralCard.includes('compactReferral'), 'referral card is missing compact referral support');
assert.ok(answerCard.includes('SourceLinkButton'), 'full answer is missing the source preview link');
assert.ok(shortAnswerCard.includes('SourceLinkButton'), 'short answer is missing the source preview link');
assert.ok(sourceLinkButton.includes('aria-haspopup="dialog"'), 'source link is missing dialog semantics');
assert.ok(sourcesRow.includes('<PortalCard portal={portal} compact />'), 'sources row is missing the compact portal');
assert.ok(
  portalCard.includes('target="_blank"') &&
    portalCard.includes('rel="noopener noreferrer"') &&
    portalCard.includes('opensInNewTab'),
  'portal button is missing safe new-tab behavior',
);
assert.ok(shortAnswerCard.includes("t('conversationBrandLabel')"), 'short card is missing ConnectHub label');
assert.ok(shortAnswerCard.includes('mode="short"'), 'short card is missing short answer actions');
assert.ok(
  conversation.includes('result.short_answer.text'),
  'conversation page is not announcing/copying the short answer',
);
assert.ok(styles.includes('.conversation-layout {'), 'CSS is missing conversation layout');
assert.ok(styles.includes('@media (max-width: 900px)'), 'CSS is missing responsive breakpoint');
assert.ok(styles.includes('.conversation-focus-block'), 'CSS is missing focus highlight');
assert.ok(styles.includes('.conversation-details-toggle'), 'CSS is missing full details toggle styles');
assert.ok(styles.includes('.conversation-greeting-bubble'), 'CSS is missing greeting bubble styles');
assert.ok(styles.includes('.conversation-collapsed-summary'), 'CSS is missing collapsed row summary styles');
assert.ok(styles.includes('max-width: 760px'), 'CSS is missing the single-column conversation width');
assert.ok(
  !styles.includes('.conversation-layout > div:last-child') &&
    !styles.includes('grid-template-columns: minmax(0, 2fr) minmax(0, 1fr)'),
  'CSS still contains sidebar layout rules',
);
assert.ok(styles.includes('.source-link-button'), 'CSS is missing source link touch target styles');

assert.ok(
  client.includes('export async function classifyRequestError'),
  'API client is missing request failure classification',
);
assert.ok(
  client.includes("error.status >= 500 ? 'server_error' : 'api_error'"),
  'HTTP 500 responses must classify as server errors, never offline',
);
assert.ok(
  client.includes("return (await checkPing()) ? 'server_unreachable' : 'offline'"),
  'no-response failures must be confirmed with ping before showing offline text',
);
assert.ok(
  conversation.includes('await classifyRequestError(reason)') &&
    conversation.includes("t('errorServerSide')") &&
    conversation.includes("t('errorServerUnreachable')"),
  'conversation inline notice is not using classified errors',
);
assert.ok(
  conversation.includes('submitQuestion(trimmed, clientRequestId)'),
  'conversation retry must reuse the same client_request_id',
);
assert.ok(
  !conversation.includes('reason instanceof NetworkError'),
  'conversation still treats all network errors as offline',
);
assert.ok(
  home.includes('classifyRequestError(reason)') && !home.includes('kind: \'server_unreachable\''),
  'home submit still sends pingable failures to the offline page',
);
assert.ok(
  jobStatus.includes('server_unreachable') && jobStatus.includes('server_error'),
  'job status hook is missing classified error states',
);
assert.ok(
  retryConnection.includes("reason.status >= 500") &&
    retryConnection.includes("setStatusKey('serverErrorRetry')") &&
    retryConnection.includes("if (!readClientRequestId())"),
  'retry hook must handle server errors and preserve client_request_id',
);

console.log('conversation screen checks passed');
