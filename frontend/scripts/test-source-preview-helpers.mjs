import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';

const source = fs.readFileSync(new URL('../src/utils/sourcePreview.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText;
const moduleExports = {};
new Function('exports', 'require', compiled)(moduleExports, () => {
  throw new Error('Unexpected runtime import');
});

const { lowerFirst, inlineList } = moduleExports;

assert.equal(lowerFirst('Completed application form'), 'completed application form');
assert.equal(lowerFirst('PWD ID card'), 'PWD ID card');
assert.equal(lowerFirst('3 working days after complete submission'), '3 working days after complete submission');
assert.equal(lowerFirst('New sole proprietorship only; renewal excluded.'), 'new sole proprietorship only; renewal excluded');
assert.equal(
  inlineList([
    'Completed application form',
    'Business registration certificate',
    'Barangay clearance',
    'Valid identification',
  ]),
  'completed application form; business registration certificate; barangay clearance; valid identification.',
);

console.log('source preview helper checks passed');
