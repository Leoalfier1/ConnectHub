import { useState, type RefObject } from 'react';
import AnswerActions from './AnswerActions';
import AnswerCard from './AnswerCard';
import LimitationCard from './LimitationCard';
import ReferralCard from './ReferralCard';
import ShortAnswerCard from './ShortAnswerCard';
import SourcesRow from './SourcesRow';
import UserBubble from './UserBubble';
import { useI18n } from '../i18n/I18nProvider';
import type { AskResultResponse, ThreadTurn } from '../types';
import { resolveAnswerLanguage, resolveLimitationText, resolveReferral } from '../utils/limitation';

interface ConversationTurnViewProps {
  turn: ThreadTurn;
  result: AskResultResponse;
  expanded: boolean;
  onPreviewSource: (documentId: string) => void;
  onToggle?: () => void;
  headingRef?: RefObject<HTMLHeadingElement>;
}

export default function ConversationTurnView({
  turn,
  result,
  expanded,
  onPreviewSource,
  onToggle,
  headingRef,
}: ConversationTurnViewProps) {
  const { t, language: uiLanguage } = useI18n();
  const [detailsOpen, setDetailsOpen] = useState(false);
  const isSufficient = result.status === 'sufficient';
  const answerLanguage = isSufficient
    ? result.answer_language
    : resolveAnswerLanguage(result.answer_language, result.detected_language);
  const fallbackText = {
    headline: t('limitationFallbackHeadline'),
    explanation: t('limitationFallbackExplanation'),
    summary: t('limitationFallbackSummary'),
  };
  const limitationText = isSufficient
    ? null
    : resolveLimitationText(result, answerLanguage, fallbackText);
  const referral = isSufficient
    ? null
    : resolveReferral(result, answerLanguage, {
        officeName: t('limitationDefaultOffice'),
        location: t('limitationDefaultLocation'),
        guidance: t('limitationDefaultGuidance'),
      });
  const panelId = `conversation-panel-${turn.turn_id}`;
  const detailsId = `conversation-details-${turn.turn_id}`;
  const shortAnswer = isSufficient ? result.short_answer : null;
  const shortNotice = isSufficient ? null : result.short_notice;
  const answerCopy = isSufficient
    ? [
        result.service.title,
        result.answer.intro,
        `${t('requirementsLabel')}: ${result.answer.requirements.join(' · ')}`,
        `${t('officeLabel')}: ${[result.answer.office.name, result.answer.office.location].filter(Boolean).join(' — ')}`,
        `${t('feesLabel')}: ${[result.answer.fees.amount, result.answer.fees.note].filter(Boolean).join(' — ')}`,
        `${t('processingTimeLabel')}: ${result.answer.processing_time}`,
        `${t('conditionsLabel')}: ${result.answer.conditions}`,
        `${t('sourcesLabel')}: ${result.sources.map((source) => `${source.title} — ${source.office}`).join(' · ')}`,
        t('footerNote'),
      ]
        .filter(Boolean)
        .join('\n')
    : [
        limitationText?.headline ?? t('conversationLimitationLabel'),
        limitationText?.explanation ?? '',
        referral ? `${t('limitationOfficeLabel')}: ${referral.office_name}` : '',
        referral?.location ? `${t('limitationLocationLabel')}: ${referral.location}` : '',
        t('footerNote'),
      ]
        .filter(Boolean)
        .join('\n');

  return (
    <div className="conversation-turn">
      <UserBubble question={turn.question} language={turn.language} />
      {!expanded && onToggle && (
        <div className="conversation-collapsed-row">
          <button
            type="button"
            className="conversation-collapsed"
            aria-expanded={false}
            aria-controls={panelId}
            onClick={onToggle}
          >
            <span className="conversation-collapsed-title">
              {result.service?.title ?? t('conversationBrandLabel')}
            </span>
            <span className="conversation-collapsed-summary">
              {shortAnswer?.text ??
                (isSufficient
                  ? result.answer.intro
                  : shortNotice ?? limitationText?.headline ?? t('conversationLimitationLabel'))}
            </span>
            <span className="conversation-decision-badge">
              {t(isSufficient ? 'conversationVerifiedLabel' : 'conversationLimitationLabel')}
            </span>
            <span className="conversation-show-details">{t('conversationShowDetails')}</span>
          </button>
        </div>
      )}
      <div id={panelId} hidden={!expanded}>
        <section className="conversation-answer" aria-label={t('conversationAnsweredLabel')}>
          <h2
            ref={headingRef}
            tabIndex={-1}
            className={shortAnswer || shortNotice ? 'sr-only' : 'conversation-answer-label focus:outline-none'}
          >
            {t(isSufficient ? 'conversationAnsweredLabel' : 'conversationLimitationLabel')}
          </h2>

          {!isSufficient && result.context_carried && (
            <p className="conversation-context-notice">{t('conversationFocusLabel')}</p>
          )}

          {isSufficient ? (
            shortAnswer ? (
              <>
                <ShortAnswerCard
                  result={result}
                  idPrefix={turn.turn_id}
                  onPreviewSource={onPreviewSource}
                />
                <button
                  type="button"
                  className="conversation-chip control-outline conversation-details-toggle"
                  aria-expanded={detailsOpen}
                  aria-controls={detailsId}
                  onClick={() => setDetailsOpen((previous) => !previous)}
                >
                  {detailsOpen
                    ? t('conversationHideFullDetails')
                    : t('conversationShowFullDetails')}
                </button>
                <div id={detailsId} hidden={!detailsOpen}>
                  <AnswerCard
                    result={result}
                    idPrefix={turn.turn_id}
                    focusField={result.focus_field}
                    mode="conversation"
                    showBadge={false}
                    onPreviewSource={onPreviewSource}
                  />
                  <SourcesRow
                    sources={result.sources}
                    portal={result.official_portal}
                    onSelect={onPreviewSource}
                    idPrefix={`${turn.turn_id}-details`}
                  />
                </div>
              </>
            ) : (
              <>
                <AnswerCard
                  result={result}
                  idPrefix={turn.turn_id}
                  focusField={result.focus_field}
                  mode="conversation"
                  onPreviewSource={onPreviewSource}
                />
                <SourcesRow
                  sources={result.sources}
                  portal={result.official_portal}
                  onSelect={onPreviewSource}
                  idPrefix={turn.turn_id}
                />
              </>
            )
          ) : (
            <>
              <LimitationCard
                question={turn.question}
                detectedLanguage={result.detected_language}
                answerLanguage={answerLanguage}
                uiLanguage={uiLanguage}
                service={result.service}
                text={limitationText ?? fallbackText}
                uiSummary={resolveLimitationText(result, uiLanguage, fallbackText).summary}
                headingLevel="h2"
                idPrefix={turn.turn_id}
                compact
                shortNotice={shortNotice}
              />
              {referral && (
                <ReferralCard
                  referral={referral}
                  language={answerLanguage}
                  fallbackGuidance={t('limitationDefaultGuidance')}
                  idPrefix={turn.turn_id}
                  compactReferral={!isSufficient ? result.compact_referral : null}
                />
              )}
              {!shortNotice && (
                <AnswerActions text={answerCopy} language={answerLanguage} sources={[]} mode="conversation" />
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
