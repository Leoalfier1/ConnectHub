import { Link } from 'react-router-dom';
import { adminStrings } from '../strings';

interface FlashNoticeProps {
  message: string;
  onDismiss: () => void;
  linkTo?: string;
  linkLabel?: string;
}

export default function FlashNotice({ message, onDismiss, linkTo, linkLabel }: FlashNoticeProps) {
  return (
    <div className="mt-4 flex flex-wrap items-center justify-between gap-4 rounded-lg border border-[#B7D9C4] bg-[#EEF8F2] p-4" role="status">
      <p className="text-sm font-bold text-[#17653C]">{message}</p>
      <div className="flex items-center gap-4">
        {linkTo && linkLabel && (
          <Link to={linkTo} className="text-sm font-semibold text-navy underline">
            {linkLabel}
          </Link>
        )}
        <button type="button" className="text-sm font-semibold text-navy underline" onClick={onDismiss}>
          {adminStrings.documentsPage.close}
        </button>
      </div>
    </div>
  );
}
