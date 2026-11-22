import { useRef, useState, type DragEvent } from 'react';
import { formatTemplate } from '../format';
import { adminStrings } from '../strings';

const S = adminStrings.wizard.source;

interface FileDropZoneProps {
  onFile: (file: File) => void;
  disabled?: boolean;
  maxMb: number;
  maxPages: number;
}

export default function FileDropZone({ onFile, disabled = false, maxMb, maxPages }: FileDropZoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState('');

  const accept = (file: File | undefined) => {
    if (!file) {
      return;
    }
    if (file.type && file.type !== 'application/pdf' && !file.name.toLowerCase().endsWith('.pdf')
) {
      setError(S.pdfError);
      return;
    }
    if (file.size > maxMb * 1024 * 1024) {
      setError(formatTemplate(S.fileTooLarge, { size: maxMb }));
      return;
    }
    setError('');
    onFile(file);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    if (!disabled) {
      accept(event.dataTransfer.files[0]);
    }
  };

  return (
    <div>
      <div
        className={`rounded-lg border-2 border-dashed p-6 text-center ${
          disabled
            ? 'border-chip-border bg-page text-muted'
            : dragging
              ? 'border-navy bg-[#EAF1FB]'
              : 'border-chip-border bg-white'
        }`}
        onDragOver={(event) => {
          event.preventDefault();
          if (!disabled) {
            setDragging(true);
          }
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        <input
          ref={inputRef}
          id="source-pdf"
          type="file"
          accept="application/pdf,.pdf"
          className="sr-only"
          disabled={disabled}
          onChange={(event) => accept(event.target.files?.[0])}
        />
        <button
          type="button"
          className="control-outline px-4 py-2 font-semibold"
          disabled={disabled}
          onClick={() => inputRef.current?.click()}
        >
          {S.chooseFile}
        </button>
        <p className="mt-3 text-body">{S.dropHere}</p>
        <p className="mt-1 text-xs text-slate-500">
          {formatTemplate(S.fileHelp, { size: maxMb, pages: maxPages })}
        </p>
      </div>
      {error && (
        <p className="mt-3 text-sm font-semibold text-[#B42318]" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
