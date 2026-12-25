import assert from 'node:assert/strict';
import fs from 'node:fs';
import ts from 'typescript';

const source = fs.readFileSync(new URL('../src/admin/combobox.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText;
const moduleExports = {};
new Function('exports', 'require', compiled)(moduleExports, () => {
  throw new Error('Unexpected runtime import');
});

const {
  normalizeComboboxText,
  filterComboboxOptions,
  findExactComboboxOption,
  findNearComboboxOption,
  serviceComboboxOptions,
} = moduleExports;

const services = serviceComboboxOptions([
  { id: '1', name: 'Business Permit (New Application)', short_name: 'Business permit' },
  { id: '2', name: 'Barangay Clearance', short_name: 'Barangay clearance' },
]);

assert.equal(normalizeComboboxText('  Negosyo  '), 'negosyo');
assert.equal(normalizeComboboxText('Permiso sa Kahinlo'), 'permiso sa kahinlo');
assert.deepEqual(filterComboboxOptions(services, '').map((option) => option.value), ['1', '2']);
assert.deepEqual(filterComboboxOptions(services, 'CLEARance').map((option) => option.value), ['2']);
assert.deepEqual(filterComboboxOptions(services, 'busines').map((option) => option.value), ['1']);
assert.equal(findExactComboboxOption(services, '  BUSINESS   PERMIT ').value, '1');
assert.equal(findNearComboboxOption(services, 'Bussiness permit').value, '1');
assert.equal(findNearComboboxOption(services, 'Barangay permits'), null);

console.log('admin combobox helper checks passed');
