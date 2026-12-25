interface ProgressBarProps {
  progress: number;
  label: string;
  indeterminate?: boolean;
}

export default function ProgressBar({ progress, label, indeterminate = false }: ProgressBarProps) {
  const clamped = Math.max(0, Math.min(100, Math.round(progress)));

  return (
    <div
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={clamped}
      aria-label={label}
      className="mt-4 h-2 w-full overflow-hidden rounded-full border-[length:var(--border-width)] border-border bg-progress-track"
    >
      <div
        className={`progress-fill h-full rounded-full bg-navy ${indeterminate ? 'progress-indeterminate' : ''}`}
        style={{ width: indeterminate ? '35%' : `${clamped}%` }}
      />
    </div>
  );
}
