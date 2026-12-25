import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from 'react';
import { adminStrings } from '../strings';
import { filterComboboxOptions, type ComboboxOption } from '../combobox';

interface ComboboxProps {
  id: string;
  label: string;
  value: string;
  text: string;
  options: ComboboxOption[];
  onChange: (value: string, text: string, selected: boolean) => void;
  required?: boolean;
  error?: string;
  hint?: ReactNode;
  note?: string;
  placeholder?: string;
  disabled?: boolean;
  maxLength?: number;
  noOptionsText?: string;
}

export default function Combobox({
  id,
  label,
  value,
  text,
  options,
  onChange,
  required = false,
  error,
  hint,
  note,
  placeholder,
  disabled = false,
  maxLength,
  noOptionsText = adminStrings.wizard.metadata.noOptions,
}: ComboboxProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const filtered = useMemo(() => filterComboboxOptions(options, text), [options, text]);
  const listboxId = `${id}-listbox`;
  const errorId = `${id}-error`;
  const hintId = `${id}-hint`;
  const noteId = `${id}-note`;
  const describedBy = [
    error ? errorId : '',
    hint ? hintId : '',
    note ? noteId : '',
  ].filter(Boolean).join(' ') || undefined;

  useEffect(() => {
    setActive(-1);
  }, [text]);

  useEffect(() => {
    const onMouseDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onMouseDown);
    return () => document.removeEventListener('mousedown', onMouseDown);
  }, []);

  const select = (option: ComboboxOption) => {
    onChange(option.value, option.label, true);
    setOpen(false);
    setActive(-1);
  };

  const onKeyDown = (event: ReactKeyboardEvent<HTMLInputElement>) => {
    if (disabled) {
      return;
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      if (!open) {
        setOpen(true);
        setActive(filtered.length > 0 ? 0 : -1);
      } else if (filtered.length > 0) {
        setActive((current) => (current + 1) % filtered.length);
      }
      return;
    }
    if (event.key === 'ArrowUp') {
      event.preventDefault();
      if (!open) {
        setOpen(true);
        setActive(filtered.length > 0 ? filtered.length - 1 : -1);
      } else if (filtered.length > 0) {
        setActive((current) => (current <= 0 ? filtered.length - 1 : current - 1));
      }
      return;
    }
    if (event.key === 'Home' && open && filtered.length > 0) {
      event.preventDefault();
      setActive(0);
      return;
    }
    if (event.key === 'End' && open && filtered.length > 0) {
      event.preventDefault();
      setActive(filtered.length - 1);
      return;
    }
    if (event.key === 'Enter' && open && active >= 0 && filtered[active]) {
      event.preventDefault();
      select(filtered[active]);
      return;
    }
    if (event.key === 'Escape') {
      setOpen(false);
      setActive(-1);
    }
  };

  return (
    <div ref={rootRef} className="relative">
      <label htmlFor={id} className="block text-sm font-bold text-navy">
        {label}
        {required && <span className="ml-1 text-[#B42318]">*</span>}
      </label>
      <input
        id={id}
        type="text"
        role="combobox"
        className="control-outline mt-2 min-h-12 w-full px-3 py-3 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#1D4ED8]"
        value={text}
        placeholder={placeholder}
        disabled={disabled}
        maxLength={maxLength}
        autoComplete="off"
        aria-expanded={open}
        aria-controls={listboxId}
        aria-autocomplete="list"
        aria-activedescendant={open && active >= 0 ? `${id}-option-${active}` : undefined}
        aria-invalid={Boolean(error)}
        aria-describedby={describedBy}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
        onChange={(event) => {
          onChange(event.target.value, event.target.value, false);
          setOpen(true);
        }}
      />
      {note && (
        <p id={noteId} className="mt-1 text-xs text-slate-500">
          {note}
        </p>
      )}
      {hint && (
        <div id={hintId} className="mt-1 text-xs text-[#8A5A00]">
          {hint}
        </div>
      )}
      {error && (
        <p id={errorId} className="mt-1 text-sm font-semibold text-[#B42318]" role="alert">
          {adminStrings.wizard.metadata.errorPrefix} {error}
        </p>
      )}
      {open && (
        <ul
          id={listboxId}
          role="listbox"
          className="absolute z-20 mt-1 max-h-60 w-full overflow-auto rounded-lg border border-[#C9D8F0] bg-white p-1 shadow-lg"
        >
          {filtered.length === 0 ? (
            <li className="px-3 py-2 text-sm text-slate-500" role="presentation">
              {noOptionsText}
            </li>
          ) : filtered.map((option, index) => (
            <li
              key={`${option.value}-${index}`}
              id={`${id}-option-${index}`}
              role="option"
              aria-selected={option.value === value}
              className={`min-h-12 cursor-pointer rounded-md px-3 py-2 text-sm ${
                index === active ? 'bg-[#EAF1FB] text-navy' : 'text-body'
              }`}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => select(option)}
            >
              <span className="font-semibold">{option.label}</span>
              {option.description && option.description !== option.label && (
                <span className="block text-xs text-slate-500">{option.description}</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
