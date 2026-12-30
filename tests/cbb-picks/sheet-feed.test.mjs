import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {decodeSheetFeed, sheetFeedUrl} from '../../docs/cbb-picks/sheet-feed.mjs';
import {validate} from '../../docs/cbb-picks/picks.mjs';
const fixture=JSON.parse(readFileSync(new URL('./synthetic-slate.json',import.meta.url)));
const csv = text => '"' + text.replaceAll('"','""') + '"';
test('URL pins the Google host and a single cell and rejects an embedded path or query', () => {
  assert.equal(sheetFeedUrl(''), null);
  const url = new URL(sheetFeedUrl('test_id-000'));
  assert.equal(url.origin,'https://docs.google.com');
  assert.equal(url.pathname,'/spreadsheets/d/test_id-000/gviz/tq');
  assert.deepEqual([...url.searchParams], [['sheet','Feed'],['range','A1'],['headers','0'],['tqx','out:csv']]);
  assert.throws(() => sheetFeedUrl('test_id-000&range=B2'));
});
test('lossless JSON for commas, quotes, brackets, and Unicode in the sole CSV cell', () => {
  const payload=structuredClone(fixture);
  payload.picks[0].away=payload.picks[0].side='École, "Example" [State]';
  const raw=csv(JSON.stringify(payload));
  for (const result of [raw, raw+'\n','\uFEFF'+raw+'\r\n']) {
    assert.deepEqual(decodeSheetFeed(result),payload);
    assert.equal(validate(decodeSheetFeed(result),new Date('2027-01-08T07:12:00-05:00')),true);
  }
});
test('rejects redirects expressed as HTML, JSONP, extra cells, blank response, malformed JSON and excess length', () => {
  const good=csv(JSON.stringify(fixture));
  for (const input of ['<html>sign in</html>', 'callback({})', good+',"extra"', good+'\n"extra"',good+'\n\n',
                      '', '"{bad}"', good+'\t', csv(JSON.stringify('a'.repeat(48001)))]) {
    assert.throws(() => decodeSheetFeed(input));
  }
});
