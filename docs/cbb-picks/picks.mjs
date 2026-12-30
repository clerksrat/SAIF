import {decodeSheetFeed, FEED_SHEET_ID, sheetFeedUrl} from './sheet-feed.mjs';

const FEED = sheetFeedUrl(FEED_SHEET_ID);
const START = '2027-01-01';
const END = '2027-01-31';
const CLOSEOUT = '2027-02-01';
const ZONE = 'America/New_York';
const MODEL = 'shot-quality-ats-v1';
const BOOKS = new Set(['DraftKings', 'FanDuel', 'BetRivers']);
const STATUSES = new Set(['PICKS', 'PASS', 'NO_SLATE', 'RUN_FAILURE', 'EVALUATION_CLOSED']);
const usDate = new Intl.DateTimeFormat('en-US', {timeZone: ZONE, year:'numeric', month:'2-digit', day:'2-digit'});
const usClock = new Intl.DateTimeFormat('en-GB', {timeZone: ZONE, hour:'2-digit', minute:'2-digit', hourCycle:'h23'});
const archiveClock = new Intl.DateTimeFormat('en-GB', {timeZone: ZONE, hour:'2-digit', minute:'2-digit', second:'2-digit', fractionalSecondDigits:3, hourCycle:'h23'});
const captionDate = new Intl.DateTimeFormat('en-US', {timeZone:ZONE, month:'short', day:'numeric', year:'numeric'});
const captionTime = new Intl.DateTimeFormat('en-US', {timeZone:ZONE, hour:'numeric', minute:'2-digit', second:'2-digit'});
const tipTime = new Intl.DateTimeFormat('en-US', {timeZone:ZONE, hour:'numeric', minute:'2-digit', timeZoneName:'short'});

export function etDate(date) {
  const parts = Object.fromEntries(usDate.formatToParts(date).map(p => [p.type,p.value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}

function isObject(value) {return value !== null && typeof value === 'object' && !Array.isArray(value);}
function exact(value, names) {return isObject(value) && Object.keys(value).length === names.length && names.every(n => Object.hasOwn(value,n));}
function dateKey(s) {return typeof s === 'string' && /^\d{4}-\d\d-\d\d$/u.test(s) && Number.isFinite(Date.parse(s)) && new Date(s).toISOString().slice(0,10) === s;}
function instant(s) {
  return typeof s === 'string' && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,3})?(?:Z|[+-]\d\d:\d\d)$/u.test(s) && dateKey(s.slice(0,10)) && Number.isFinite(Date.parse(s));
}
function team(s) {return typeof s === 'string' && s.length > 0 && s.length <= 100 && s.trim() === s && !/[\p{Cc}\p{Cf}]/u.test(s);}
function count(value) {return Number.isSafeInteger(value) && value >= 0 && value <= 10000;}
function validRecord(r, slateDate) {
  if (!exact(r,['throughDate','wins','losses','pushes','units','clv']) || !exact(r.clv,['covered','meanPp'])) return false;
  if (![r.wins,r.losses,r.pushes,r.clv.covered].every(count)) return false;
  const graded = r.wins + r.losses + r.pushes;
  if (!Number.isFinite(r.units) || Math.abs(r.units) > 10000 || r.clv.covered > graded) return false;
  if (r.clv.covered === 0 ? r.clv.meanPp !== null : !Number.isFinite(r.clv.meanPp) || Math.abs(r.clv.meanPp) > 100) return false;
  if (r.throughDate === null) return graded === 0 && r.units === 0;
  return dateKey(r.throughDate) && r.throughDate >= START && r.throughDate <= END && r.throughDate <= slateDate;
}
function validPick(p, slateDate, publishedAt) {
  return exact(p,['away','home','side','line','book','price','tipAt']) && team(p.away) && team(p.home) && p.away !== p.home &&
    (p.side === p.away || p.side === p.home) && Number.isFinite(p.line) && Math.abs(p.line) <= 100 && Number.isInteger(p.line * 2) &&
    BOOKS.has(p.book) && Number.isInteger(p.price) && Math.abs(p.price) >= 100 && Math.abs(p.price) <= 10000 &&
    instant(p.tipAt) && etDate(new Date(p.tipAt)) >= slateDate && Date.parse(p.tipAt) > Date.parse(publishedAt) && Date.parse(p.tipAt) - Date.parse(publishedAt) <= 24 * 3600000;
}
export function validate(data, now = new Date()) {
  if (!exact(data,['schemaVersion','modelVersion','slateDate','status','publishedAt','archiveAt','picks','record'])) return false;
  const {slateDate,status,publishedAt,archiveAt,picks,record} = data;
  if (data.schemaVersion !== 1 || data.modelVersion !== MODEL || !dateKey(slateDate) || slateDate < START || slateDate > etDate(now) || !STATUSES.has(status)) return false;
  if (status === 'EVALUATION_CLOSED' ? slateDate !== CLOSEOUT : slateDate > END) return false;
  if (!instant(publishedAt) || Date.parse(publishedAt) > Number(now) || etDate(new Date(publishedAt)) < slateDate) return false;
  if (status === 'PICKS' || status === 'PASS') {
    if (etDate(new Date(publishedAt)) !== slateDate || !instant(archiveAt) || etDate(new Date(archiveAt)) !== slateDate || archiveClock.format(new Date(archiveAt)) > '07:00:00.000' || Date.parse(archiveAt) > Date.parse(publishedAt)) return false;
  } else if (archiveAt !== null) return false;
  if (!Array.isArray(picks) || (status === 'PICKS' ? picks.length === 0 || picks.length > 250 : picks.length !== 0)) return false;
  if (slateDate > END && picks.length !== 0) return false;
  if (!picks.every(p => validPick(p,slateDate,publishedAt))) return false;
  if (new Set(picks.map(p => JSON.stringify([p.home,p.away].sort()))).size !== picks.length) return false;
  return validRecord(record,slateDate);
}
export function slateState(data, now = new Date()) {
  const today = etDate(now);
  if (today < START) return 'prelaunch';
  if (today > END) return 'closed';
  if (!data || data.slateDate !== today) return usClock.format(now) < '07:12' ? 'awaiting' : 'missing';
  return data.status;
}
const states = {
  prelaunch:"The evaluation opens Friday, January 1, 2027. No picks are shown before launch.",
  closed:"The January evaluation ended January 31. No new picks are shown here.",
  awaiting:"Today's feed hasn't arrived yet. Check back after the morning run.",
  missing:"No verified feed for today. Yesterday's picks will not be shown as today's.",
  PASS:"Pass. The slate was checked at the archived prices and no pick qualified.",
  NO_SLATE:"No slate. The schedule showed no games for this run.",
  RUN_FAILURE:"Today's run could not be verified. No picks were published. This is not a pass."
};
function signed(n,digits) {
  const rounded = Number(n.toFixed(digits));
  return `${rounded > 0 ? '+' : ''}${rounded.toFixed(digits)}`;
}
function get(id) {return document.getElementById(id);}
function el(tag,text,cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function pickNode(p) {
  const li = el('li',undefined,'pick');
  const game = el('div',undefined,'game');
  const tip = el('time',tipTime.format(new Date(p.tipAt)));
  tip.dateTime = p.tipAt;
  game.append(el('p',`${p.away} at ${p.home}`,'matchup'),tip);
  const spread = p.line === 0 ? 'PK' : signed(p.line,Number.isInteger(p.line) ? 0 : 1);
  const ticket = el('div',undefined,'ticket');
  ticket.append(el('p',signed(p.price,0),'price'),el('p',p.book,'book'));
  li.append(game,el('p',`${p.side} ${spread}`,'side'),ticket);
  return li;
}
function draw(data, now) {
  const state = slateState(data,now);
  const list = get('picks');
  get('slate-date').textContent = captionDate.format(now) + ' ET';
  const entry = data?.archiveAt && `Entry prices captured ${captionTime.format(new Date(data.archiveAt))} ET.`;
  if (state === 'PICKS') {
    get('slate-status').textContent = `${entry} These are recorded prices, not live quotes.`;
    list.replaceChildren(...[...data.picks].sort((a,b) => Date.parse(a.tipAt) - Date.parse(b.tipAt)).map(pickNode));
  } else {
    list.replaceChildren();
    get('slate-status').textContent = states[state] + (state === 'PASS' && entry ? ' ' + entry : '');
  }
  list.hidden = state !== 'PICKS';
  const record = data?.record;
  const graded = record ? record.wins + record.losses + record.pushes : 0;
  get('record-date').textContent = record?.throughDate ? `Graded through ${captionDate.format(new Date(`${record.throughDate}T12:00:00Z`))}` :
    record || state === 'prelaunch' ? 'No January grades yet' : 'Record unavailable';
  get('record-wlp').textContent = record ? `${record.wins}–${record.losses}–${record.pushes}` : '—';
  get('record-units').textContent = record ? `${signed(record.units,2)}u` : '—';
  get('record-clv').textContent = record?.clv.covered ? `${signed(record.clv.meanPp,2)} pp` : '—';
  get('record-coverage').textContent = record ? `${record.clv.covered} of ${graded} graded picks with two-book exact-spread closes` : 'Two-book exact-spread closes only';
  return etDate(now);
}
function setup() {
  let last = null, loading = false, renderedDay = '', lastRequest = 0;
  async function refresh() {
    const now = new Date();
    // Re-evaluate date before awaiting a network request, so overnight picks clear immediately.
    renderedDay = draw(last,now);
    if (loading || !FEED || etDate(now) < START) return;
    loading = true;
    lastRequest = Number(now);
    try {
      const response = await fetch(FEED,{cache:'no-store',credentials:'omit',redirect:'error',signal:AbortSignal.timeout(8000)});
      if (!response.ok || !/^text\/csv(?:;|$)/iu.test(response.headers.get('content-type') || '')) throw new Error('Feed unavailable');
      const next = decodeSheetFeed(await response.text());
      if (!validate(next)) throw new Error('Invalid feed');
      if (!last || Date.parse(next.publishedAt) >= Date.parse(last.publishedAt)) last = next;
    } catch {
      // If the connection fails after a previously valid refresh, keep the timestamped record,
      // but never keep picks live across a date rollover.
    } finally {
      loading = false;
      renderedDay = draw(last,new Date());
    }
  }
  refresh();
  const check = () => {
    if (document.hidden) return;
    const now = new Date();
    if (etDate(now) !== renderedDay || Number(now) - lastRequest >= 300000) refresh();
  };
  document.addEventListener('visibilitychange',check);
  setInterval(check,60000);
}
if (typeof document !== 'undefined') setup();
