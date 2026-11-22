import { useEffect, useState } from 'react';
import { api } from '../api/client';
import { useI18n } from '../i18n/I18nProvider';
import type { SuggestedQuestion } from '../types';

interface SuggestedQuestionsProps {
  onSelect: (text: string) => void;
}

export default function SuggestedQuestions({ onSelect }: SuggestedQuestionsProps) {
  const { language } = useI18n();
  const { t, messages } = useI18n();
  const [questions, setQuestions] = useState<SuggestedQuestion[]>([]);

  useEffect(() => {
    let active = true;

    const fallback = messages.fallbackQuestions.map((text, index) => ({
      id: `fallback-${index}`,
      text,
    }));

    api
      .getHomeContent(language)
      .then((content) => {
        if (!active) {
          return;
        }
        setQuestions(content.suggested_questions.length > 0 ? content.suggested_questions : fallback);
      })
      .catch(() => {
        if (active) {
          setQuestions(fallback);
        }
      });

    return () => {
      active = false;
    };
  }, [language, messages]);

  return (
    <section aria-labelledby="try-question-label">
      <h2 id="try-question-label" className="text-sm font-bold text-navy">
        {t('tryQuestion')}
      </h2>
      <div className="mt-3 flex flex-wrap gap-2">
        {questions.map((question) => (
          <button
            key={question.id}
            type="button"
            onClick={() => onSelect(question.text)}
            className="control-outline px-4 font-medium"
          >
            {question.text}
          </button>
        ))}
      </div>
    </section>
  );
}
