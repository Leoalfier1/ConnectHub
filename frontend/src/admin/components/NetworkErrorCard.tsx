import { adminStrings } from '../strings';

const S = adminStrings.wizard;

interface NetworkErrorCardProps {
  onRetry?: () => void;
}

export default function NetworkErrorCard({ onRetry }: NetworkErrorCardProps) {
  return (
    <div className="rounded-lg border border-[#F5C6C6] bg-[#FDECEC] p-5" role="alert">
      <h2 className="text-lg font-bold text-[#B42318]">{S.networkError}</h2>
      {onRetry && (
        <button type="button" className="control-outline mt-4 px-4 py-2 font-semibold" onClick={onRetry}>
          {S.tryAgain}
        </button>
      )}
    </div>
  );
}
