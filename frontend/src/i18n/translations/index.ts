import type { Language, TranslationMessages } from '../../types';
import { ceb } from './ceb';
import { en } from './en';
import { fil } from './fil';

export const translations: Record<Language, TranslationMessages> = { en, fil, ceb };

export type TranslateKey = {
  [K in keyof TranslationMessages]: TranslationMessages[K] extends string ? K : never;
}[keyof TranslationMessages];
