import type { FormEvent } from 'react';
import { adminStrings } from '../strings';
import type { SourceUrlValidation } from '../types';

const S = adminStrings.wizard.source;

interface UrlRegisterProps {
  validated: SourceUrlValidation | null;
  busy: boolean;
  error: string;
  onValidate: (url: string) => void;
  onClear: () => void;
}

export default function UrlRegister({ validated, busy, error, onValidate, onClear }: UrlRegisterProps) {
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = event.currentTarget;
    const input = form.elements.namedItem('source-url') as HTMLInputElement | null;
    if (input?.value.trim()) {
      onValidate(input.value.trim());
    }
  };

  return (
    <div>
      <form onSubmit={submit} className="space-y-3">
        <label htmlFor="source-url" className="block text-sm font-bold text-navy">
          {S.urlLabel}
        </label>
        <input
          id="source-url"
          name="source-url"
          type="url"
          required
          placeholder={S.urlPlaceholder}
          className="control-outline w-full px-3 py-2 text-sm"
          disabled={busy}
        />
        <button type="submit" className="control-outline px-4 py-2 font-semibold" disabled={busy} aria-busy={busy}>
          {busy ? S.validating : S.validateUrl}
        </button>
      </form>
      {error && (
        <p className="mt-3 text-sm font-semibold text-[#B42318]" role="alert">
          {error}
        </p>
      )}
      {validated && (
        <div className="mt-4 rounded-lg border border-[#B7D9C4] bg-[#EEF8F2] p-4">
          <p className="text-sm font-bold text-[#17653C]">{adminStrings.wizard.source.urlValid.replace('{host}', validated.host)}</p>
          {validated.duplicate_of && (
            <div className="mt-2 rounded-md border border-[#E3C77A] bg-[#FFF8E6] p-3 text-sm">
              <p className="font-bold text-navy">{S.duplicateTitle}</p>
              <p>{S.duplicateBody.replace('{title}', validated.duplicate_of.title)}</p>
            </div>
          )}
          <button type="button" className="mt-3 text-sm font-semibold text-navy underline" onClick={onClear}>
            {S.removeFile}
          </button>
        </div>
      )}
    </div>
  );
}
