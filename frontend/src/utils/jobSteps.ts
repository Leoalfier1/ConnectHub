import type { TranslateKey } from '../i18n/translations';
import type { StepKey } from '../types';

export const STEP_KEYS: StepKey[] = [
  'understanding',
  'finding_service',
  'checking_evidence',
  'preparing_answer',
];

export const STEP_LABEL_KEYS: Record<StepKey, TranslateKey> = {
  understanding: 'checkingStepUnderstanding',
  finding_service: 'checkingStepFindingService',
  checking_evidence: 'checkingStepCheckingEvidence',
  preparing_answer: 'checkingStepPreparingAnswer',
};

export const STEP_DESCRIPTION_KEYS: Record<number, TranslateKey> = {
  1: 'stepDescription1',
  2: 'stepDescription2',
  3: 'stepDescription3',
  4: 'stepDescription4',
};

export function descriptionKeyForStep(step: number): TranslateKey {
  return STEP_DESCRIPTION_KEYS[step] ?? STEP_DESCRIPTION_KEYS[1];
}
