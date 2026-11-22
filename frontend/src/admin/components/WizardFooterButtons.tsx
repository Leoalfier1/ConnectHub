interface WizardFooterButtonsProps {
  backLabel: string;
  nextLabel: string;
  saveLabel: string;
  onBack: () => void;
  onNext: () => void;
  onSave: () => void;
  busy?: boolean;
  saveBusy?: boolean;
  nextDisabled?: boolean;
  saveDisabled?: boolean;
  busyLabel?: string;
}

export default function WizardFooterButtons({
  backLabel,
  nextLabel,
  saveLabel,
  onBack,
  onNext,
  onSave,
  busy = false,
  saveBusy = false,
  nextDisabled = false,
  saveDisabled = false,
  busyLabel,
}: WizardFooterButtonsProps) {
  return (
    <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-[#EDF1F7] pt-5">
      <button type="button" className="control-outline px-5 font-semibold" onClick={onBack}>
        {backLabel}
      </button>
      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          className="control-outline px-5 font-semibold"
          disabled={saveDisabled || saveBusy}
          aria-busy={saveBusy}
          onClick={onSave}
        >
          {saveBusy ? busyLabel ?? saveLabel : saveLabel}
        </button>
        <button
          type="button"
          className="primary-button px-5 font-semibold"
          disabled={nextDisabled || busy}
          aria-busy={busy}
          onClick={onNext}
        >
          {busy ? busyLabel ?? nextLabel : nextLabel}
        </button>
      </div>
    </div>
  );
}
