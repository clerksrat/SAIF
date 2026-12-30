import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {etDate,slateState,validate} from '../../docs/cbb-picks/picks.mjs';
const fixture = JSON.parse(readFileSync(new URL('./synthetic-slate.json',import.meta.url)));
const now = new Date('2027-01-08T07:12:00-05:00');
const clone = () => structuredClone(fixture);
for (const status of ['PICKS','PASS','NO_SLATE','RUN_FAILURE']) test(`accepts ${status} with the right provenance`,() => {
  const feed = clone();
  feed.status = status;
  if (status !== 'PICKS') feed.picks = [];
  if (status === 'NO_SLATE' || status === 'RUN_FAILURE') feed.archiveAt = null;
  assert.equal(validate(feed,now),true);
  assert.equal(slateState(feed,now),status);
});
test('stale, unavailable and out-of-window are distinct from PASS',() => {
  assert.equal(slateState(fixture,new Date('2027-01-09T00:00:00-05:00')),'awaiting');
  assert.equal(slateState(fixture,new Date('2027-01-09T07:12:00-05:00')),'missing');
  assert.equal(slateState(null,new Date('2027-01-01T02:00:00Z')),'prelaunch');
  assert.equal(slateState(fixture,new Date('2027-02-01T04:59:00Z')),'missing');
  assert.equal(slateState(fixture,new Date('2027-02-01T05:00:00Z')),'closed');
  assert.equal(etDate(new Date('2027-01-08T04:59:59Z')),'2027-01-07');
  assert.equal(validate(fixture,new Date('2027-01-09T10:00:00-05:00')),true);
});
for (const [name, edit] of [
  ['foreign model',f => f.modelVersion = 'different'],
  ['private field',f => f.privateSource = 'not allowed'],
  ['private ticket field',f => f.picks[0].sourceId = 'not allowed'],
  ['backfilled picks',f => f.publishedAt = '2027-01-09T07:00:00-05:00'],
  ['late archive (1 millisecond)',f => f.archiveAt = '2027-01-08T07:00:00.001-05:00'],
  ['late archive (1 second)',f => f.archiveAt = '2027-01-08T07:00:01-05:00'],
  ['bad date',f => f.record.throughDate = '2027-01-00'],
  ['post-tip publication',f => f.picks[0].tipAt = f.publishedAt],
  ['future publication',f => f.publishedAt = '2027-01-08T07:12:01-05:00'],
  ['book outside rule',f => f.picks[0].book = 'Incorrect'],
  ['decimal price',f => f.picks[0].price = 1.91],
  ['duplicate matchup',f => f.picks.push({...f.picks[0],away:f.picks[0].home,home:f.picks[0].away})],
  ['nonexistent team',f => f.picks[0].side = 'Other'],
  ['PASS with picks',f => f.status = 'PASS'],
  ['PASS without an archive',f => {f.status = 'PASS'; f.archiveAt = null; f.picks = [];}],
  ['zero picks mislabeled PICKS',f => f.picks = []],
  ['mirrored CLV count',f => f.record.clv.covered = 20],
  ['false zero CLV',f => {f.record.clv.covered = 0; f.record.clv.meanPp = 0;}],
  ['December record',f => f.record.throughDate = '2026-12-22']
]) test(`rejects ${name}`,() => {const feed = clone(); edit(feed); assert.equal(validate(feed,now),false);});
test('reports a distinct verified zero-pick record and absent CLV',() => {
  const f = clone();
  f.record = {throughDate:null,wins:0,losses:0,pushes:0,units:0,clv:{covered:0,meanPp:null}};
  assert.equal(validate(f,now),true);
});
test('keeps a qualifying after-midnight tip on its morning slate',() => {
  const f = clone();
  f.picks[0].tipAt = '2027-01-09T00:15:00-05:00';
  assert.equal(validate(f,now),true);
});
test('accepts the February grade-only closeout without reopening picks',() => {
  const f = clone();
  f.slateDate = '2027-02-01';
  f.status = 'EVALUATION_CLOSED';
  f.archiveAt = null;
  f.picks = [];
  f.publishedAt = '2027-02-01T08:00:00-05:00';
  f.record.throughDate = '2027-01-31';
  const check = new Date('2027-02-01T09:00:00-05:00');
  assert.equal(validate(f,check),true);
  assert.equal(slateState(f,check),'closed');
});

for (const archiveAt of ['2027-01-08T07:00:00-05:00','2027-01-08T12:00:00.000Z','2027-01-08T06:59:59.999-05:00']) {
  test(`accepts verified archive ${archiveAt} as PICKS and PASS`,() => {
    const f = clone();
    f.archiveAt = archiveAt;
    assert.equal(validate(f,now),true);
    f.status = 'PASS';
    f.picks = [];
    assert.equal(validate(f,now),true);
  });
}
