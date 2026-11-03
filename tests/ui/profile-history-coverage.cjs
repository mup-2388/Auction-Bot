const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {JSDOM} = require('jsdom');
const root = path.resolve(__dirname, '../..');
const html = fs.readFileSync(path.join(root, 'static/index.html'), 'utf8').replace(/<script[^>]+><\/script>/g, '');
const styles = fs.readFileSync(path.join(root, 'static/style.css'), 'utf8');
assert.match(styles, /\.profile-history-summary>div\.partial\{/, 'incomplete coverage has a visual distinction');
assert.match(styles, /\.profile-history-summary \.profile-history-asterisk\{/, 'coverage marker is styled');
const dom = new JSDOM(html, {url: 'http://localhost:8000/', runScripts: 'dangerously'});
const w = dom.window;
w.fetch = async () => { throw new Error('unexpected request'); };
w.scrollTo = () => {};
let source = fs.readFileSync(path.join(root, 'static/app.js'), 'utf8');
source = source.slice(0, source.indexOf('(async()=>{try{[me,window.formations'));
const script = w.document.createElement('script');
script.textContent = source;
w.document.body.appendChild(script);

const render = history => {
  w.eval(`state={version:1,managers:{a:{id:'a',club:'Zulu'},b:{id:'b',club:'Alpha'}},fixtures:[],sold:[],unsold:[],queue:[],match:null};
    me={user:null,is_admin:false};profileHistoryStatus='ready';profileSelectedMatch=null;profileHistory=${JSON.stringify(history)};`);
  const el = w.document.createElement('div');
  el.innerHTML = w.eval('profileMatchHistory()');
  return el;
};
const summaryValues = el => [...el.querySelectorAll('.profile-history-summary strong')].map(x => x.textContent);

const complete = (count, knownZero = count === 0) => ({count, status: 'complete', source: 'performance', known_zero: knownZero});
const recorded = count => ({count, status: 'recorded', source: 'events', known_zero: false});
const unavailable = () => ({count: 0, status: 'unavailable', source: null, known_zero: false});

const mixed = [
  {fixture_id: 'f3', home: 'a', away: 'b', team: 'b', score: [1, 1], round: 3, stage: 'League', rating: null, starter: false,
    performance_model: null, recorded: {goals: complete(0), assists: recorded(1)}},
  {fixture_id: 'f2', home: 'a', away: 'b', team: 'a', score: [2, 0], round: 2, stage: 'League',
    rating: {starter: true, rating: 8.2, events: {starter: true, goals: 1}}, performance_model: 2,
    recorded: {goals: complete(1), assists: complete(0)}},
  {fixture_id: 'f1', home: 'b', away: 'a', team: 'a', score: [0, 0], round: 1, stage: 'League', rating: null, starter: null,
    performance_model: null, recorded: {goals: recorded(1), assists: unavailable()}},
];
let el = render(mixed);
assert.deepEqual(summaryValues(el), ['3', '2*', '1*', '8.2']);
assert(el.textContent.includes('KNOWN GOALS') && el.textContent.includes('KNOWN ASSISTS'));
assert(el.textContent.includes('goals 3/3 appearances (2 complete), assists 2/3 (1 complete)'));
assert(el.textContent.includes('Known recorded totals only, not definitive career totals'));
assert(el.querySelector('[aria-label*="incomplete coverage"]'), 'summary cells expose coverage to assistive technology');
const rows = [...el.querySelectorAll('.profile-match-row')];
assert.equal(rows.length, 3);
assert(rows[0].textContent.includes('AWAY') && rows[0].textContent.includes('SUB'));
assert(rows[0].textContent.includes('1 A*') && rows[0].textContent.includes('RECORD INCOMPLETE'));
assert(rows[1].textContent.includes('1 G') && !rows[1].textContent.includes('RECORD INCOMPLETE'));
assert(rows[2].textContent.includes('1 G*') && rows[2].textContent.includes('RECORD INCOMPLETE'));

// Opening an old appearance with no rating row shows reconstructed data without
// inventing a rating, a starter role, minutes, or zero-valued untracked stats.
w.eval("profileSelectedMatch='f1'");
el = render(mixed);
w.eval("profileSelectedMatch='f1'");
el.innerHTML = w.eval('profileMatchHistory()');
const detail = el.querySelector('.profile-match-detail');
assert(detail && detail.textContent.includes('RATING UNAVAILABLE'));
assert(detail.textContent.includes('Goals come from persisted goal events'));
assert(detail.textContent.includes('Goals (recorded)') && detail.textContent.includes('1*'));
assert(detail.textContent.includes('Unrecorded values are not zero'));
assert(!detail.textContent.includes('Shots') && !detail.textContent.includes('RATING 0.0'));

// No usable records remain a dash, not a career zero.
const none = [1, 2].map(i => ({fixture_id: 'n' + i, home: 'a', away: 'b', team: 'a', score: [0, 0], rating: null,
  recorded: {goals: unavailable(), assists: unavailable()}}));
el = render(none);
assert.deepEqual(summaryValues(el), ['2', '—', '—', '—']);
assert(el.textContent.includes('0/2 RECORDED') && el.textContent.includes('goals 0/2 appearances'));
assert(!el.querySelector('.profile-history-asterisk'));

// Complete sparse ledgers can show a true zero without a partial-coverage marker.
const zeros = [1, 2].map(i => ({fixture_id: 'z' + i, home: 'a', away: 'b', team: 'a', score: [0, 0],
  rating: {starter: true, rating: 7, events: {}}, performance_model: 2,
  recorded: {goals: complete(0), assists: complete(0)}}));
el = render(zeros);
assert.deepEqual(summaryValues(el), ['2', '0', '0', '7.0']);
assert(el.textContent.includes('2/2 COMPLETE') && el.textContent.includes('All listed appearances have complete goal and assist records'));
assert(!el.querySelector('.profile-history-asterisk'));

// Older API payloads without coverage metadata still work: model 2 is complete,
// sparse older counters are recorded-only, and absent keys are unavailable.
el = render([
  {fixture_id: 'legacy-api-2', home: 'a', away: 'b', team: 'a', score: [2, 0], rating: {rating: 7.2, events: {goals: 1}}, performance_model: 2},
  {fixture_id: 'legacy-api-1', home: 'a', away: 'b', team: 'a', score: [1, 0], rating: {rating: 6.4, events: {goals: 2}}, performance_model: 1},
]);
assert.deepEqual(summaryValues(el), ['2', '3*', '0*', '6.8']);
assert(el.textContent.includes('2/2 RECORDED') && el.textContent.includes('1/2 RECORDED'));

console.log('Profile history DOM: mixed old/new coverage, known zeroes, unavailable records and legacy API fallback passed.');
w.close();
