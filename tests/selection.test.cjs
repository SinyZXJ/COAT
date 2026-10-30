const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const context = {};
vm.runInNewContext(
  fs.readFileSync(path.join(__dirname, '../coat/web/selection.js'), 'utf8').replace('export function', 'function'),
  context,
);
const sourceOffset = context.sourceOffset;

test('a browser range after CRLF and around an emoji shares exactly the intended text', () => {
  const source = 'PRIVATE\r\nA🌱B\r\nEND';
  const start = sourceOffset(source, 8);
  const end = sourceOffset(source, 12);
  assert.equal(start, 9);
  assert.equal(end, 12);
  assert.equal([...source].slice(start, end).join(''), 'A🌱B');
});

test('LF and standalone CR retain source positions while UTF-16 surrogate pairs count once', () => {
  for (const newline of ['\n', '\r']) {
    const source = '🌱' + newline + 'word';
    assert.equal(sourceOffset(source, 3), 2);
    assert.equal(sourceOffset(source, 7), 6);
  }
});

test('a BOM and a fully selected trailing CRLF remain part of the original scope', () => {
  const source = '\ufeffone\r\ntwo\r\n';
  assert.equal(sourceOffset(source, 0), 0);
  assert.equal(sourceOffset(source, 9), [...source].length);
});
