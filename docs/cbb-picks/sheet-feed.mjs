// Dedicated public snapshot Sheet (picks and record only). Only configure the dedicated shared feed Sheet, never a ledger or source workbook.
export const FEED_SHEET_ID = '1zsxl0nI7bI9UA_4TRdYbwPjUs_MMxmPwPt-7v8yumyk';
const CELL_LIMIT = 48000;

export function sheetFeedUrl(id) {
  if (!id) return null;
  if (!/^[A-Za-z0-9_-]{10,120}$/u.test(id)) throw new Error('Invalid feed sheet ID');
  const url = new URL(`https://docs.google.com/spreadsheets/d/${id}/gviz/tq`);
  url.search = new URLSearchParams({sheet:'Feed', range:'A1', headers:'0', tqx:'out:csv'}).toString();
  return url.href;
}

// GViz CSV returns a quoted string cell. Only accept exactly one cell; never execute script,
// interpret links, or pull extra columns if the publication surface changed.
export function decodeSheetFeed(source) {
  if (typeof source !== 'string' || source.length > CELL_LIMIT * 2 + 5) throw new Error('Invalid feed length');
  const cell = /^\uFEFF?"((?:[^"\r\n]|"")*)"(?:\r?\n)?$(?![\s\S])/u.exec(source);
  if (!cell) throw new Error('Expected one CSV cell');
  const json = cell[1].replaceAll('""','"');
  if (json.length > CELL_LIMIT) throw new Error('Feed cell too large');
  return JSON.parse(json);
}
