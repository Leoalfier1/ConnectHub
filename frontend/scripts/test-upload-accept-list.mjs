import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';

const source = fs.readFileSync(new URL('../src/admin/uploadAccept.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText;
const moduleExports = {};
new Function('exports', 'require', compiled)(moduleExports, () => {
  throw new Error('Unexpected runtime import');
});

const { normalizeAcceptExtensions } = moduleExports;

assert.deepEqual(normalizeAcceptExtensions(['pdf', 'docx', 'xlsx', 'jpg', 'tiff']), [
  '.pdf',
  '.docx',
  '.xlsx',
  '.jpg',
  '.jpeg',
  '.tif',
  '.tiff',
]);
assert.deepEqual(normalizeAcceptExtensions(['.PDF', '', 'jpeg']), ['.pdf', '.jpg', '.jpeg']);
assert.deepEqual(normalizeAcceptExtensions(undefined), []);

console.log('upload accept list checks passed');
