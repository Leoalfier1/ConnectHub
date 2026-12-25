import type { TranslateKey } from '../i18n/translations';

export function reasonLabelKey(code: string): TranslateKey {
  if (code === 'no_service_match') {
    return 'insufficientReasonNoServiceMatch';
  }
  if (code === 'no_approved_documents') {
    return 'insufficientReasonNoApprovedDocuments';
  }
  if (code === 'not_approved') {
    return 'insufficientReasonNotApproved';
  }
  if (code === 'not_published') {
    return 'insufficientReasonNotPublished';
  }
  if (code === 'expired_source') {
    return 'insufficientReasonExpiredSource';
  }
  if (code === 'topic_not_covered') {
    return 'insufficientReasonTopicNotCovered';
  }
  return 'insufficientReasonMissingFields';
}
