import assert from 'node:assert/strict';
import fs from 'node:fs';

const source = fs.readFileSync(
  new URL('../src/utils/reasonLabels.ts', import.meta.url),
  'utf8',
);
const match = source.match(/function reasonLabelKey\(code: string\): TranslateKey \{[\s\S]*?\n\}/);
assert.ok(match, 'reasonLabelKey helper should exist');

const helperSource = match[0]
  .replace('export function', 'function')
  .replace('code: string', 'code')
  .replace(': TranslateKey', '');
const reasonLabelKey = new Function(`${helperSource}; return reasonLabelKey;`)();

const expected = {
  no_service_match: 'insufficientReasonNoServiceMatch',
  no_approved_documents: 'insufficientReasonNoApprovedDocuments',
  not_approved: 'insufficientReasonNotApproved',
  not_published: 'insufficientReasonNotPublished',
  missing_fields: 'insufficientReasonMissingFields',
  expired_source: 'insufficientReasonExpiredSource',
  retrieval_unavailable: 'insufficientReasonMissingFields',
};

for (const [code, key] of Object.entries(expected)) {
  assert.equal(reasonLabelKey(code), key, code);
}

for (const language of ['en', 'fil', 'ceb']) {
  const messages = fs.readFileSync(
    new URL(`../src/i18n/translations/${language}.ts`, import.meta.url),
    'utf8',
  );
  for (const key of new Set(Object.values(expected))) {
    assert.match(messages, new RegExp(`${key}:`), `${language} is missing ${key}`);
  }
}

console.log('reason code mapping checks passed');
