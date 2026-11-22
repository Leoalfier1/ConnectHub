import { adminStrings } from '../strings';
import type { SourceExtractionBlock } from '../types';

const S = adminStrings.wizard.extraction;

function isTableBlock(block: SourceExtractionBlock): block is Extract<SourceExtractionBlock, { type: 'table' }> {
  return block.type === 'table';
}

function renderBlock(block: SourceExtractionBlock, index: number) {
  if (isTableBlock(block)) {
    return (
      <div key={index} className="admin-table-scroll mt-3">
        <table className="admin-table text-left text-body">
          <thead>
            <tr>
              {block.header.map((cell, cellIndex) => (
                <th key={cellIndex} scope="col" className="border border-[#EDF1F7] bg-[#F1F5FA] px-3 py-2 font-bold text-navy">
                  {cell}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {block.rows.map((row, rowIndex) => (
              <tr key={rowIndex}>
                {row.map((cell, cellIndex) => (
                  <td key={cellIndex} className="admin-cell-wrap border border-[#EDF1F7] px-3 py-2 text-body">
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  if (block.type === 'heading') {
    return (
      <h3 key={index} className="mt-4 text-base font-bold text-navy">
        {block.text}
      </h3>
    );
  }
  if (block.type === 'list_item') {
    return (
      <li key={index} className="ml-5 mt-2 list-disc text-sm">
        {block.text}
      </li>
    );
  }
  return (
    <p key={index} className="mt-3 text-sm leading-relaxed text-body">
      {block.text}
    </p>
  );
}

export default function ExtractionPreview({ blocks }: { blocks: SourceExtractionBlock[] }) {
  if (blocks.length === 0) {
    return <p className="main-copy text-body">{S.empty}</p>;
  }

  const groups = blocks.reduce<Record<number, SourceExtractionBlock[]>>((result, block) => {
    (result[block.page] ??= []).push(block);
    return result;
  }, {});

  return (
    <div className="max-h-[420px] overflow-y-auto rounded-lg border border-[#EDF1F7] bg-white p-5">
      {Object.entries(groups).map(([page, pageBlocks]) => (
        <section key={page} className="mb-6 last:mb-0">
          <h4 className="text-xs font-bold uppercase tracking-wide text-slate-500">
            {S.pageLabel.replace('{page}', page)}
          </h4>
          <div>{pageBlocks.map((block, index) => renderBlock(block, index))}</div>
        </section>
      ))}
    </div>
  );
}
