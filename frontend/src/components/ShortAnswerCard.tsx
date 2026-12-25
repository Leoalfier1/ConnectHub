import { useI18n } from '../i18n/I18nProvider';
import type { SufficientResult } from '../types';
import AnswerActions from './AnswerActions';
import SourceBadge from './SourceBadge';
import SourceLinkButton from './SourceLinkButton';

interface ShortAnswerCardProps {
  result: SufficientResult;
  idPrefix?: string;
  onPreviewSource: (documentId: string) => void;
}

export default function ShortAnswerCard({ result, idPrefix, onPreviewSource }: ShortAnswerCardProps) {
  const { t } = useI18n();
  const short = result.short_answer;
  if (!short) {
    return null;
  }
  const titleId = idPrefix ? `short-answer-title-${idPrefix}` : 'short-answer-title';
  const sourceTitle = short.source_title || result.sources[0]?.title || '';
  const source =
    result.sources.find((item) => item.title === sourceTitle) ?? result.sources[0] ?? null;
  const sourceLine = sourceTitle ? t('conversationSourceLine', { title: sourceTitle }) : '';
  const copyText = [short.text, sourceLine].filter(Boolean).join('\n');

  return (
    <article className="card-surface p-5 md:p-6" aria-labelledby={titleId}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p id={titleId} className="text-xs font-bold uppercase tracking-[0.16em] text-navy">
          {t('conversationBrandLabel')}
        </p>
        <SourceBadge label={t('conversationVerifiedLabel')} />
      </div>
      <p className="conversation-short-answer-text mt-4 font-semibold leading-relaxed text-navy">
        {short.text}
      </p>
      {source && (
        <div className="mt-3 text-sm text-muted">
          <SourceLinkButton
            documentId={source.id}
            title={source.title}
            onSelect={onPreviewSource}
          />
        </div>
      )}
      <AnswerActions
        text={short.text}
        copyText={copyText}
        language={result.answer_language}
        sources={[]}
        mode="short"
      />
    </article>
  );
}
