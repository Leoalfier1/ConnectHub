import { useRef, useState, type DragEvent } from 'react';
import { formatTemplate } from '../format';
import { adminStrings } from '../strings';
import { normalizeAcceptExtensions } from '../uploadAccept';

const S = adminStrings.wizard.source;
const DEFAULT_EXTENSIONS = [
  '.pdf',
  '.doc',
  '.docx',
  '.odt',
  '.rtf',
  '.xls',
  '.xlsx',
  '.csv',
  '.ods',
  '.ppt',
  '.pptx',
  '.odp',
  '.txt',
  '.md',
  '.html',
  '.htm',
  '.xml',
  '.jpg',
  '.jpeg',
  '.png',
  '.tif',
  '.tiff',
  '.bmp',
  '.webp',
  '.gif',
];

interface FileDropZoneProps {
  onFiles: (files: File[]) => void;
  disabled?: boolean;
  maxMb: number;
  maxPages: number;
  maxFiles?: number;
  extensions?: string[];
}

export default function FileDropZone({
  onFiles,
  disabled = false,
  maxMb,
  maxPages,
  maxFiles = 20,
  extensions = DEFAULT_EXTENSIONS,
}: FileDropZoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState('');

  const acceptPatterns = normalizeAcceptExtensions(extensions);

  const accept = (incoming: FileList | null) => {
    const files = Array.from(incoming ?? []);
    if (files.length === 0 || disabled) {
      return;
    }
    if (files.length > maxFiles) {
      setError(S.tooManyFiles);
      return;
    }
    if (files.some((file) => file.size === 0)) {
      setError(S.emptyFile);
      return;
    }
    if (files.some((file) => file.size > maxMb * 1024 * 1024)) {
      setError(formatTemplate(S.fileTooLarge, { size: maxMb }));
      return;
    }
    setError('');
    onFiles(files);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    accept(event.dataTransfer.files);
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
          id="source-file"
          type="file"
          accept={acceptPatterns.join(',')}
          className="sr-only"
          disabled={disabled}
          multiple
          onChange={(event) => {
            accept(event.target.files);
            event.target.value = '';
          }}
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
          {formatTemplate(S.fileHelp, { size: maxMb, pages: maxPages, files: maxFiles })}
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
