import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { adminApi } from '../admin/api';
import IndexingStep from '../admin/components/IndexingStep';
import { adminStrings } from '../admin/strings';
import type { IndexRun, IndexState, SourceSummary } from '../admin/types';

const S = adminStrings.wizard.indexing;
const DRAFT: SourceSummary = {
  id: '22222222-2222-2222-2222-222222222222',
  title: 'Indexing preview source',
  source_kind: 'pdf',
  original_filename: 'preview.pdf',
  file_size_bytes: 1024,
  page_count: 2,
  source_url: null,
  is_sample: false,
  wizard_step: 4,
  max_step: 5,
  created_at: '2026-11-18T09:00:00+00:00',
  updated_at: '2026-11-18T09:00:00+00:00',
};

function makeState(done: number, total: number, phase: string): IndexState {
  const status: IndexState['status'] = done >= total ? 'completed' : 'running';
  const run: IndexRun = {
    id: 'dev-run',
    status: status === 'completed' ? 'completed' : 'running',
    phase: status === 'completed' ? 'completed' : phase,
    total,
    done,
    percent: total ? Math.round((done / total) * 1000) / 10 : 0,
    chunk_count: null,
    embedding_model: 'stub',
    embedding_dim: 8,
    is_stub: true,
    error_code: null,
    started_at: new Date(Date.now() - 12_000).toISOString(),
    finished_at: status === 'completed' ? new Date().toISOString() : null,
    elapsed_seconds: 12,
    passages_per_second: done > 0 ? 4 : null,
    eta_seconds: status === 'completed' ? 0 : done > 0 ? Math.max(0, (total - done) / 4) : null,
    phase_detail: status === 'completed' ? null : done === 0 ? 'loading_model' : 'embedding',
  };
  return {
    document_id: DRAFT.id,
    title: DRAFT.title,
    status,
    can_start: false,
    can_reindex: false,
    can_cancel: status === 'running',
    document_status: 'draft',
    document_updated_at: DRAFT.updated_at,
    extraction_available: true,
    passages_total: total,
    run,
    is_stub: true,
    max_passages: 400,
    warnings: [],
  };
}

export default function DevIndexingPreview() {
  const [searchParams] = useSearchParams();
  const total = Math.max(1, Number(searchParams.get('total')) || 18);
  const [done, setDone] = useState(Math.max(0, Number(searchParams.get('done')) || 0));
  const [simulating, setSimulating] = useState(false);
  const phase = searchParams.get('phase') || 'embedding';
  const doneRef = useRef(done);

  useEffect(() => {
    doneRef.current = done;
  }, [done]);

  useEffect(() => {
    const originalGetIndex = adminApi.getIndex;
    const originalStreamUrl = adminApi.indexStreamUrl;
    adminApi.getIndex = async () => makeState(doneRef.current, total, phase);
    adminApi.indexStreamUrl = () => '/dev/no-index-stream';
    return () => {
      adminApi.getIndex = originalGetIndex;
      adminApi.indexStreamUrl = originalStreamUrl;
    };
  }, [phase, total]);

  useEffect(() => {
    if (!simulating) {
      return;
    }
    const timer = window.setInterval(() => {
      setDone((current) => {
        if (current >= total) {
          setSimulating(false);
          return current;
        }
        return Math.min(total, current + 2);
      });
    }, 600);
    return () => window.clearInterval(timer);
  }, [simulating, total]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-bold text-navy">{S.devPreview.title}</h1>
        <button
          type="button"
          className="control-outline px-4 py-2 font-semibold"
          onClick={() => {
            setDone(0);
            setSimulating(true);
          }}
        >
          {S.devPreview.simulate}
        </button>
      </div>
      <IndexingStep draft={DRAFT} />
    </div>
  );
}
