import { useCallback, useEffect, useMemo, useState } from 'react';
import { adminApi, sourceOriginalUrl } from '../api';
import { formatTemplate } from '../format';
import { sourceErrorMessage } from '../sourceErrors';
import { adminStrings } from '../strings';
import type {
  ExtractionEditOperation,
  ExtractionIssue,
  ExtractionRevision,
  SourceExtraction,
  SourceExtractionBlock,
  SourceSummary,
} from '../types';

const S = adminStrings.wizard.extraction;

interface ExtractionReviewPanelProps {
  draft: SourceSummary;
  extraction: SourceExtraction;
  onExtractionChange: (extraction: SourceExtraction) => void;
  onConfirmed: () => void;
}

interface EditForm {
  op: string;
  block_id: string;
  with_id: string;
  text: string;
  position: string;
  type: string;
  level: string;
  parent_id: string;
  row: string;
  column: string;
  cells: string;
  to_index: string;
}

const EMPTY_FORM: EditForm = {
  op: 'edit_text',
  block_id: '',
  with_id: '',
  text: '',
  position: '',
  type: 'paragraph',
  level: '1',
  parent_id: '',
  row: '0',
  column: '0',
  cells: '',
  to_index: '0',
};

function blockId(block: SourceExtractionBlock): string {
  return String(block.id || '');
}

function isTableBlock(block: SourceExtractionBlock): block is Extract<SourceExtractionBlock, { type: 'table' }> {
  return block.type === 'table';
}

function buildOperation(form: EditForm): ExtractionEditOperation {
  const operation: ExtractionEditOperation = { op: form.op, block_id: form.block_id };
  const number = (value: string, fallback = 0) => {
    const parsed = Number.parseInt(value, 10);
    return Number.isFinite(parsed) ? parsed : fallback;
  };
  switch (form.op) {
    case 'edit_text':
    case 'edit_cell':
      return { ...operation, text: form.text };
    case 'merge':
      return { ...operation, with_id: form.with_id };
    case 'split':
      return { ...operation, position: number(form.position) };
    case 'set_type':
      return { ...operation, type: form.type };
    case 'set_heading_level':
    case 'set_list_level':
      return {
        ...operation,
        level: number(form.level, 1),
        ...(form.parent_id ? { parent_id: form.parent_id } : {}),
      };
    case 'set_table_header':
      return { ...operation, row_index: number(form.row) };
    case 'add_row':
    case 'add_column':
      return { ...operation, cells: form.cells.split(',').map((cell) => cell.trim()).filter(Boolean) };
    case 'delete_row':
      return { ...operation, row: number(form.row) };
    case 'delete_column':
      return { ...operation, column: number(form.column) };
    case 'move':
      return { ...operation, to_index: number(form.to_index) };
    default:
      return operation;
  }
}

function tableCells(block: Extract<SourceExtractionBlock, { type: 'table' }>): string[][] {
  if (block.cells && block.cells.length > 0) {
    return block.cells.map((row) => row.map((cell) => cell.text));
  }
  return [block.header, ...block.rows];
}

export default function ExtractionReviewPanel({
  draft,
  extraction,
  onExtractionChange,
  onConfirmed,
}: ExtractionReviewPanelProps) {
  const [revisions, setRevisions] = useState<ExtractionRevision[]>([]);
  const [form, setForm] = useState<EditForm>(EMPTY_FORM);
  const [selectedCell, setSelectedCell] = useState<{ row: number; column: number } | null>(null);
  const [acknowledged, setAcknowledged] = useState<string[]>([]);
  const [confirmChecked, setConfirmChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const revision = extraction.revision ?? 1;
  const issues = extraction.issues ?? [];
  const confirmed = Boolean(extraction.confirmed_at);
  const currentPage = extraction.page ?? 1;
  const totalPages = extraction.total_pages ?? 1;

  const loadRevisions = useCallback(async () => {
    try {
      const response = await adminApi.getExtractionRevisions(draft.id);
      setRevisions(response.revisions);
    } catch {
      setRevisions([]);
    }
  }, [draft.id]);

  useEffect(() => {
    void loadRevisions();
  }, [loadRevisions, revision]);

  const setField = (key: keyof EditForm, value: string) => {
    setForm((current) => ({ ...current, [key]: value }));
  };

  const needs = useMemo(() => {
    const record = (extraction.quality ?? {}) as Record<string, unknown>;
    return Boolean(extraction.needs_confirmation || record.needs_confirmation);
  }, [extraction]);

  const blockingIssues = issues.filter((issue) => issue.severity === 'high');
  const canConfirm = confirmChecked && blockingIssues.every((issue) => acknowledged.includes(issue.code));

  const applyEdit = async () => {
    setBusy(true);
    setError('');
    try {
      const response = await adminApi.editExtractionBlocks(draft.id, revision, [buildOperation(form)]);
      onExtractionChange(response.extraction);
      setConfirmChecked(false);
      await loadRevisions();
      setSelectedCell(null);
    } catch (caught) {
      if ((caught as { code?: string | null }).code === 'revision_conflict') {
        onExtractionChange(await adminApi.getExtraction(draft.id));
      }
      setError(sourceErrorMessage(caught, S.editError));
    } finally {
      setBusy(false);
    }
  };

  const revert = async (target: number) => {
    setBusy(true);
    setError('');
    try {
      const response = await adminApi.revertExtraction(draft.id, target);
      onExtractionChange(response.extraction);
      await loadRevisions();
    } catch (caught) {
      setError(sourceErrorMessage(caught, S.historyError));
    } finally {
      setBusy(false);
    }
  };

  const confirm = async () => {
    if (!canConfirm) {
      setError(blockingIssues.length > 0 ? S.blockingIssues : S.confirmNotChecked);
      return;
    }
    setBusy(true);
    setError('');
    try {
      const result = extraction.ocr?.used
        ? await adminApi.verifyOcr(draft.id, acknowledged)
        : await adminApi.confirmExtraction(draft.id, acknowledged);
      onExtractionChange(result.extraction);
      onConfirmed();
    } catch (caught) {
      setError(sourceErrorMessage(caught, S.confirmError));
    } finally {
      setBusy(false);
    }
  };

  const toggleIssue = (issue: ExtractionIssue) => {
    setAcknowledged((current) =>
      current.includes(issue.code) ? current.filter((code) => code !== issue.code) : [...current, issue.code],
    );
  };

  const chooseOperation = (op: string, blockIdValue: string) => {
    setForm((current) => ({ ...current, op, block_id: blockIdValue }));
  };

  const renderTable = (block: Extract<SourceExtractionBlock, { type: 'table' }>) => {
    const rows = tableCells(block);
    return (
      <div className="admin-table-scroll mt-3">
        <table className="admin-table text-left text-body">
          <tbody>
            {rows.map((cells, rowIndex) => (
              <tr key={rowIndex}>
                {cells.map((cell, columnIndex) => {
                  const selected = selectedCell?.row === rowIndex && selectedCell?.column === columnIndex;
                  const highlighted = selectedCell && (selectedCell.row === rowIndex || selectedCell.column === columnIndex);
                  return (
                    <td
                      key={columnIndex}
                      className={`admin-cell-wrap border border-[#EDF1F7] px-3 py-2 text-body ${
                        selected ? 'bg-[#DCEEF5]' : highlighted ? 'bg-[#EEF8F2]' : ''
                      }`}
                      onClick={() => {
                        setSelectedCell({ row: rowIndex, column: columnIndex });
                        setForm((current) => ({
                          ...current,
                          block_id: blockId(block),
                          row: String(rowIndex),
                          column: String(columnIndex),
                        }));
                      }}
                    >
                      {cell}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
        {selectedCell && (
          <p className="mt-2 text-xs text-slate-500">
            {formatTemplate(S.selectedCell, selectedCell)}
          </p>
        )}
        {blockId(block) && (
          <div className="mt-2 flex flex-wrap gap-2">
            <button type="button" className="control-outline px-3 py-1 text-xs font-semibold" onClick={() => chooseOperation('set_table_header', blockId(block))}>
              {S.tableHeader}
            </button>
            <button type="button" className="control-outline px-3 py-1 text-xs font-semibold" onClick={() => chooseOperation('edit_cell', blockId(block))}>
              {S.tableEditCell}
            </button>
            <button type="button" className="control-outline px-3 py-1 text-xs font-semibold" onClick={() => chooseOperation('add_row', blockId(block))}>
              {S.tableAddRow}
            </button>
            <button type="button" className="control-outline px-3 py-1 text-xs font-semibold" onClick={() => chooseOperation('delete_row', blockId(block))}>
              {S.tableDeleteRow}
            </button>
            <button type="button" className="control-outline px-3 py-1 text-xs font-semibold" onClick={() => chooseOperation('add_column', blockId(block))}>
              {S.tableAddColumn}
            </button>
            <button type="button" className="control-outline px-3 py-1 text-xs font-semibold" onClick={() => chooseOperation('delete_column', blockId(block))}>
              {S.tableDeleteColumn}
            </button>
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="mt-5">
      <div className="rounded-lg border border-[#EDF1F7] bg-white p-4">
        <p className="text-body font-bold text-navy">{S.qualityTitle}</p>
        {extraction.quality_score !== null && extraction.quality_score !== undefined && (
          <p className="mt-1 text-sm">
            {formatTemplate(S.qualityScore, { score: Math.round(extraction.quality_score) })}
          </p>
        )}
        <p className="mt-1 text-sm text-slate-500">{formatTemplate(S.revisionLabel, { revision })}</p>
        {confirmed && extraction.confirmed_at && (
          <p className="mt-1 text-sm">
            {formatTemplate(S.confirmedBy, {
              name: String(
                (extraction.quality as Record<string, unknown> | undefined)?.confirmed_by_name
                  ?? extraction.confirmed_by
                  ?? '',
              ),
              when: extraction.confirmed_at,
            })}
          </p>
        )}
        {needs && !confirmed && <p className="mt-2 text-body font-semibold text-[#8C2A2A]">{S.needsConfirmation}</p>}
        {issues.length > 0 && (
          <div className="mt-3 rounded-lg border border-[#E7C46A] bg-[#FFF8E5] p-3">
            <p className="text-body font-bold text-navy">{S.issueAckTitle}</p>
            <p className="mt-1 text-xs text-slate-600">{S.issueAckHelp}</p>
            <ul className="mt-2 space-y-2">
              {issues.map((issue) => (
                <li key={issue.code} className="text-sm">
                  <label className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={acknowledged.includes(issue.code)}
                      onChange={() => toggleIssue(issue)}
                    />
                    <span>{issue.message}</span>
                  </label>
                </li>
              ))}
            </ul>
          </div>
        )}
        {!confirmed && (
          <div className="mt-3">
            <label className="flex items-start gap-2 text-sm font-semibold text-navy">
              <input
                type="checkbox"
                className="mt-1"
                checked={confirmChecked}
                disabled={busy}
                onChange={(event) => setConfirmChecked(event.target.checked)}
              />
              <span>{S.confirmLabel}</span>
            </label>
            <p className="mt-1 text-xs text-slate-600">{S.confirmHelp}</p>
            <button
              type="button"
              className="control-outline mt-3 px-4 font-semibold"
              disabled={busy || !canConfirm}
              onClick={() => void confirm()}
            >
              {busy ? S.confirmBusy : S.confirmButton}
            </button>
          </div>
        )}
      </div>

      {error && (
        <p className="mt-3 rounded-lg border border-[#F5C6C6] bg-[#FDECEC] p-3 text-body font-semibold text-[#B42318]" role="alert">
          {error}
        </p>
      )}

      <h3 className="mt-6 text-body font-bold uppercase tracking-wide text-slate-500">{S.editTitle}</h3>
      <p className="main-copy mt-1 text-sm text-body">{S.editHelp}</p>
      <div className="mt-3 grid gap-3 rounded-lg border border-[#EDF1F7] bg-white p-4 md:grid-cols-2">
        <label className="text-sm font-semibold text-navy">
          {S.editOperation}
          <select
            className="control-input mt-1 w-full"
            value={form.op}
            onChange={(event) => setField('op', event.target.value)}
          >
            {Object.entries(S.editOperations).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <label className="text-sm font-semibold text-navy">
          {S.editBlock}
          <select
            className="control-input mt-1 w-full"
            value={form.block_id}
            onChange={(event) => setField('block_id', event.target.value)}
          >
            <option value="">—</option>
            {extraction.blocks.map((block, index) => (
              <option key={blockId(block) || index} value={blockId(block)}>
                {block.type} · {block.page}
              </option>
            ))}
          </select>
        </label>
        {form.op === 'merge' && (
          <label className="text-sm font-semibold text-navy">
            {S.editTarget}
            <input className="control-input mt-1 w-full" value={form.with_id} onChange={(event) => setField('with_id', event.target.value)} />
          </label>
        )}
        {(form.op === 'edit_text' || form.op === 'edit_cell') && (
          <label className="text-sm font-semibold text-navy">
            {S.editText}
            <input className="control-input mt-1 w-full" value={form.text} onChange={(event) => setField('text', event.target.value)} />
          </label>
        )}
        {form.op === 'split' && (
          <label className="text-sm font-semibold text-navy">
            {S.editPosition}
            <input className="control-input mt-1 w-full" type="number" value={form.position} onChange={(event) => setField('position', event.target.value)} />
          </label>
        )}
        {form.op === 'set_type' && (
          <label className="text-sm font-semibold text-navy">
            {S.editType}
            <select className="control-input mt-1 w-full" value={form.type} onChange={(event) => setField('type', event.target.value)}>
              {['paragraph', 'heading', 'list_item', 'table', 'footnote', 'caption'].map((type) => (
                <option key={type} value={type}>{type}</option>
              ))}
            </select>
          </label>
        )}
        {(form.op === 'set_heading_level' || form.op === 'set_list_level') && (
          <label className="text-sm font-semibold text-navy">
            {S.editLevel}
            <input className="control-input mt-1 w-full" type="number" value={form.level} onChange={(event) => setField('level', event.target.value)} />
          </label>
        )}
        {form.op === 'set_list_level' && (
          <label className="text-sm font-semibold text-navy">
            {S.editParent}
            <input className="control-input mt-1 w-full" value={form.parent_id} onChange={(event) => setField('parent_id', event.target.value)} />
          </label>
        )}
        {(form.op === 'set_table_header' || form.op === 'delete_row') && (
          <label className="text-sm font-semibold text-navy">
            {S.editRow}
            <input className="control-input mt-1 w-full" type="number" value={form.row} onChange={(event) => setField('row', event.target.value)} />
          </label>
        )}
        {form.op === 'delete_column' && (
          <label className="text-sm font-semibold text-navy">
            {S.editColumn}
            <input className="control-input mt-1 w-full" type="number" value={form.column} onChange={(event) => setField('column', event.target.value)} />
          </label>
        )}
        {(form.op === 'add_row' || form.op === 'add_column') && (
          <label className="text-sm font-semibold text-navy">
            {S.editCells}
            <input className="control-input mt-1 w-full" value={form.cells} onChange={(event) => setField('cells', event.target.value)} />
          </label>
        )}
        {form.op === 'move' && (
          <label className="text-sm font-semibold text-navy">
            {S.editToIndex}
            <input className="control-input mt-1 w-full" type="number" value={form.to_index} onChange={(event) => setField('to_index', event.target.value)} />
          </label>
        )}
        <div className="md:col-span-2">
          <button
            type="button"
            className="primary-button px-4 font-semibold"
            disabled={busy || !form.block_id}
            onClick={() => void applyEdit()}
          >
            {busy ? S.applyingEdit : S.applyEdit}
          </button>
        </div>
      </div>

      <h3 className="mt-6 text-body font-bold uppercase tracking-wide text-slate-500">{S.previewTitle}</h3>
      {totalPages > 1 && (
        <div className="mt-2 flex items-center justify-between gap-2">
          <button
            type="button"
            className="control-outline px-3 py-1 text-xs font-semibold"
            disabled={currentPage <= 1}
            onClick={() => void adminApi.getExtraction(draft.id, undefined, currentPage - 1, 200).then(onExtractionChange)}
          >
            {S.previousPage}
          </button>
          <span className="text-xs text-slate-500">{formatTemplate(S.blockPage, { page: currentPage, total: totalPages })}</span>
          <button
            type="button"
            className="control-outline px-3 py-1 text-xs font-semibold"
            disabled={currentPage >= totalPages}
            onClick={() => void adminApi.getExtraction(draft.id, undefined, currentPage + 1, 200).then(onExtractionChange)}
          >
            {S.nextPage}
          </button>
        </div>
      )}
      <div className="max-h-[520px] overflow-y-auto rounded-lg border border-[#EDF1F7] bg-white p-5">
        {extraction.blocks.map((block, index) => (
          <section key={blockId(block) || index} className="mb-5 border-b border-[#EDF1F7] pb-4 last:border-0 last:pb-0">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs font-bold uppercase tracking-wide text-slate-500">{block.type} · {block.page}</p>
                {!isTableBlock(block) && <p className="mt-2 text-sm text-body">{block.text}</p>}
              </div>
              {block.source?.bbox && blockId(block) && (
                <a
                  href={adminApi.sourceBlockSourceUrl(draft.id, blockId(block))}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="shrink-0 text-xs font-semibold text-navy underline"
                >
                  {S.sourceFragment}
                </a>
              )}
            </div>
            {isTableBlock(block) && renderTable(block)}
          </section>
        ))}
      </div>

      <h3 className="mt-6 text-body font-bold uppercase tracking-wide text-slate-500">{S.historyTitle}</h3>
      {revisions.length === 0 ? (
        <p className="mt-2 text-sm text-slate-500">{S.historyEmpty}</p>
      ) : (
        <ul className="mt-2 space-y-2">
          {revisions.map((item) => (
            <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#EDF1F7] bg-white px-3 py-2 text-sm">
              <span>
                {formatTemplate(S.revisionLabel, { revision: item.revision })}
                {' · '}
                {formatTemplate(S.editedBy, { name: item.changed_by_name || '', when: item.created_at })}
              </span>
              <button
                type="button"
                className="control-outline px-3 py-1 text-xs font-semibold"
                disabled={busy}
                onClick={() => void revert(item.revision)}
              >
                {busy ? S.historyReverting : S.historyRevert}
              </button>
            </li>
          ))}
        </ul>
      )}
      {draft.source_kind !== 'webpage' && (
        <a href={sourceOriginalUrl(draft.id)} target="_blank" rel="noopener noreferrer" className="mt-4 inline-block text-body font-semibold text-navy underline">
          {S.openOriginal}
        </a>
      )}
    </div>
  );
}
