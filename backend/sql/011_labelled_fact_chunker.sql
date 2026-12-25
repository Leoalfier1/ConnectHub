update public.documents d
set metadata = coalesce(d.metadata, '{}'::jsonb) || jsonb_build_object(
  'needs_reindex', true,
  'chunker_version', 'legacy'
)
where exists (
  select 1
  from public.chunks c
  where c.document_id = d.id
)
  and coalesce(d.metadata->>'chunker_version', 'legacy') <> 'labelled-fact-v5';
