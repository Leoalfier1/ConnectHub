import { adminStrings } from './strings';

const KEY = 'connecthub.review.flash';

export interface ReviewFlash {
  message: string;
  linkTo?: string;
  linkLabel?: string;
}

export function setReviewFlash(
  message: string,
  linkTo?: string,
  linkLabel?: string,
): void {
  const payload: ReviewFlash = { message, linkTo, linkLabel };
  try {
    sessionStorage.setItem(KEY, JSON.stringify(payload));
  } catch {
    return;
  }
}

export function consumeReviewFlash(): ReviewFlash | null {
  try {
    const raw = sessionStorage.getItem(KEY);
    if (!raw) {
      return null;
    }
    sessionStorage.removeItem(KEY);
    try {
      const parsed = JSON.parse(raw) as ReviewFlash;
      if (parsed && typeof parsed.message === 'string') {
        return parsed;
      }
    } catch {
      return { message: raw };
    }
    return null;
  } catch {
    return null;
  }
}

export function approvedReviewFlash(): ReviewFlash {
  return {
    message: adminStrings.reviewQueuePage.flashApproved,
    linkTo: '/admin/documents?status=approved',
    linkLabel: adminStrings.reviewQueuePage.flashApprovedLink,
  };
}
