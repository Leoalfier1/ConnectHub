interface RetryStatusProps {
  message: string;
}

export default function RetryStatus({ message }: RetryStatusProps) {
  return (
    <p className="retry-status main-copy mt-4 min-h-[1.5rem] text-sm font-semibold" role="status" aria-live="polite">
      {message}
    </p>
  );
}
