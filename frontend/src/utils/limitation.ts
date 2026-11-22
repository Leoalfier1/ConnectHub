import type { Language, LocalizedLimitationText, Referral } from '../types';

interface LimitationFallback {
  headline: string;
  explanation: string;
  summary: string;
}

interface ReferralFallback {
  officeName: string;
  location: string;
  guidance: string;
}

export function resolveAnswerLanguage(
  answerLanguage: Language | undefined,
  detectedLanguage: Language,
): Language {
  return answerLanguage ?? detectedLanguage ?? 'en';
}

export function resolveLimitationText(
  result: { limitation?: { texts: Partial<Record<Language, LocalizedLimitationText>> } },
  language: Language,
  fallback: LimitationFallback,
): LocalizedLimitationText {
  return result.limitation?.texts[language] ?? fallback;
}

export function resolveReferral(
  result: { referral?: Partial<Referral> },
  language: Language,
  fallback: ReferralFallback,
): Referral {
  return {
    office_name: result.referral?.office_name ?? fallback.officeName,
    location: result.referral?.location ?? fallback.location,
    guidance: result.referral?.guidance ?? { [language]: fallback.guidance },
    links: result.referral?.links ?? [],
    is_default: result.referral?.is_default ?? true,
  };
}
