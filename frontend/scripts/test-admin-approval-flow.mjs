import assert from 'node:assert/strict';
import fs from 'node:fs';

function source(path) {
  return fs.readFileSync(new URL(`../src/admin/${path}`, import.meta.url), 'utf8');
}

const documents = source('pages/DocumentsPage.tsx');
const api = source('api.ts');
const types = source('types.ts');
const dashboard = source('pages/DashboardPage.tsx');
const reviewDetail = source('pages/ReviewDetailPage.tsx');
const knowledgeBase = source('pages/KnowledgeBasePage.tsx');
const reviewFlash = source('reviewFlash.ts');
const strings = source('strings.ts');

assert.ok(!documents.includes("params.get('status')"), 'Documents should not read a status URL filter');
assert.match(documents, /next\.delete\('status'\)/, 'Documents should strip legacy status filters');
assert.match(documents, /availabilityLabel\(detail\)/, 'Document details should show an availability row');
assert.match(documents, /colSpan=\{7\}/, 'Document table should have seven columns');

const query = types.match(/export interface AdminDocumentQuery \{[\s\S]*?\n\}/);
assert.ok(query, 'AdminDocumentQuery should exist');
assert.ok(!query[0].includes('status:'), 'AdminDocumentQuery should not include status');

const queryString = api.match(/function queryString\(query: AdminDocumentQuery\): string \{[\s\S]*?\n\}/);
assert.ok(queryString, 'queryString should exist');
assert.ok(!queryString[0].includes('status'), 'Document queries should not send status');
assert.match(api, /Array\.isArray\(detail\)/, 'API error parsing should handle FastAPI validation arrays');

assert.match(dashboard, /to: '\/admin\/review'/, 'Pending card should link to review');
assert.match(dashboard, /to: '\/admin\/documents'/, 'Approved card should link to documents');
assert.ok(!dashboard.includes('approved_not_published'), 'Dashboard should not show the old unpublished note');

assert.match(reviewDetail, /S\.approve/, 'Review detail should use the approve label');
assert.match(reviewDetail, /approvedReviewFlash\(\)/, 'Approval should set the published flash');
assert.match(reviewDetail, /role="alert"/, 'Decision blockers should be announced');
assert.match(reviewDetail, /decisionReasons\.map/, 'Decision blockers should list plain reasons');
assert.match(reviewDetail, /detail\.approval_blockers/, 'Review detail should use publication blockers');
assert.match(reviewDetail, /approvalBlockers\.length > 0 \|\| !detail\.self_approval\.allowed/, 'Approve should be disabled by publication blockers');
assert.match(reviewDetail, /adminApi\.reindexReview\(documentId\)/, 'Review detail should re-run indexing');
assert.match(reviewDetail, /item\.code === 'embeddings_missing'/, 'Re-run indexing should appear for missing-vector blockers');
assert.match(api, /reindexReview\(/, 'API should expose review re-indexing');
assert.match(types, /approval_blockers\?:/, 'ReviewDetail should expose publication blockers');
assert.match(types, /can_reindex:/, 'IndexState should expose re-index availability');

assert.match(knowledgeBase, /void publish\(\)/, 'Publish button should publish immediately');
assert.ok(!knowledgeBase.match(/confirmPublish|publishConfirm|confirmDialog/), 'Knowledge base should not confirm publication');
assert.match(reviewFlash, /linkTo: '\/admin\/knowledge-base'/, 'Approval flash should link to publication');
assert.match(knowledgeBase, /publishRequestRef/, 'Publish retries should reuse a request id');
assert.match(knowledgeBase, /client_request_id: requestId/, 'Publish should send the stable request id');

for (const expected of [
  "approved: 'Approved sources'",
  "availableIndex: 'Used for public answers'",
  "availabilityLabel: 'Availability'",
  "availabilityLive: 'Live for the public since {version} on {date}'",
  "availabilityWaitingReview: 'Waiting for review'",
  "availabilityDraft: 'Draft, registration not finished'",
  "availabilityArchived: 'Archived'",
  "availabilityWaitingPublication: 'Waiting for publication'",
  "flashApproved: 'Source approved. Publish it from the Knowledge Base to make it live.'",
  "flashApprovedLink: 'Publish in Knowledge Base'",
  "decisionHelp: 'Approval records the decision. Publish the source from the Knowledge Base to make it live.'",
  "approve: 'Approve'",
  "confirmApproveTitle: 'Approve this source?'",
  "confirmApproveBody: 'Approval records your decision. The source stays hidden from the public until you publish it from the Knowledge Base.'",
  "confirmApprove: 'Approve'",
  "beforeApproving: 'Before approving'",
  "planTitle: 'Sources waiting for publication'",
  "publish: 'Publish waiting sources'",
  "reindex: 'Re-run indexing'",
  "reindexStarted: 'Indexing started. This source is still in review.'",
]) {
  assert.ok(strings.includes(expected), `Missing admin string: ${expected}`);
}

assert.ok(!strings.includes('approvedNotYetPublished'), 'Old approved-unpublished copy should be removed');
assert.ok(!strings.includes('statusFilter'), 'Document status filter copy should be removed');

console.log('admin approval flow checks passed');
