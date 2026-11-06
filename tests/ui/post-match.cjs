const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {JSDOM} = require('jsdom');
const root = path.resolve(__dirname, '../..');
const styles=fs.readFileSync(path.join(root,'static/style.css'),'utf8');
assert.match(styles,/\.post-club\.away\{justify-content:flex-end;flex-direction:row-reverse\}/,'away team is aligned toward the score');
for(const [file,id] of [['soccer-ball-77569.svg','77569/soccer-ball'],['soccer-shoe-134061.svg','134061/soccer-shoe']]){assert(fs.existsSync(path.join(root,'static/assets/icons',file)));assert(fs.readFileSync(path.join(root,'static/assets/icons',file),'utf8').includes('svgrepo.com/svg/'+id));assert(fs.readFileSync(path.join(root,'static/assets/icons/NOTICE.md'),'utf8').includes('svgrepo.com/svg/'+id))}
assert.match(styles,/\.assist-boot,\.report-event-icon \.assist-boot\{[^}]*width:23px[^}]*background:transparent/);
const html = fs.readFileSync(path.join(root, 'static/index.html'), 'utf8').replace(/<script[^>]+><\/script>/g, '');
const dom = new JSDOM(html, {url:'http://localhost:8000/', runScripts:'dangerously'});
const w = dom.window;
w.scrollTo=()=>{};w.fetch=async()=>{throw new Error('unexpected request')};
w.WebSocket=class{};w.requestAnimationFrame=()=>0;w.cancelAnimationFrame=()=>{};
let source=fs.readFileSync(path.join(root,'static/app.js'),'utf8');
// The test supplies its own state instead of starting network/bootstrap loops.
source=source.slice(0,source.indexOf('(async()=>{try{[me,window.formations'));
const rework=w.document.createElement('script');rework.textContent=fs.readFileSync(path.join(root,'static/rework.js'),'utf8');w.document.body.appendChild(rework);
const script=w.document.createElement('script');script.textContent=source;w.document.body.appendChild(script);
(async()=>{
  w.eval(`state={version:1,managers:{a:{id:'a',club:'Zulu',players:[]},b:{id:'b',club:'Alpha',players:[]}},fixtures:[{id:'fixture',winner:'b'}],sold:[],unsold:[],queue:[],match:null};
  me={user:{id:'a'},is_admin:false};
  cache.set('p1',{id:'p1',name:'Scorer',position:'CF'});cache.set('p2',{id:'p2',name:'Creator',position:'CM'});
  window.report={id:'m',fixture_id:'fixture',home:'a',away:'b',score:[1,2],engine_version:'spatial-9',stats:{a:{shots:3,goals:1},b:{shots:4,goals:2}},events:[{type:'goal',team:'a',player:'p1',assist:'p2',minute:20}],ratings:{a:[{player:'p1',starter:true,rating:7.1}],b:[{player:'p2',starter:false,rating:5.7}]}}`);
  // Exact shot outcomes carry minutes; legacy aggregate counts do not invent them.
  w.eval(`window.penaltyReport={events:[
   {type:'shot',team:'a',player:'p1',set_piece:'penalty',outcome:'saved',minute:21},
   {type:'shot',team:'a',player:'p1',set_piece:'penalty',outcome:'goal',minute:30},
   {type:'shot',team:'a',player:'p1',set_piece:'penalty',outcome:null,minute:31},
   {type:'shot',team:'a',player:'p1',set_piece:null,outcome:'off_target',minute:32},
   {type:'goal',team:'a',player:'p1',set_piece:'penalty',minute:30},
   {type:'save',team:'a',player:'p2',set_piece:'penalty',minute:42}],
   ratings:{a:[{player:'p1',events:{missed_penalties:2}},{player:'p2',events:{missed_penalties:1}}]}}`);
  const p1=w.eval("reportPlayerEvents(window.penaltyReport,'a','p1')");
  assert.equal(p1.filter(x=>x.kind==='missed_penalty').length,2);
  assert.equal(p1.find(x=>x.kind==='missed_penalty').minute,'21′');
  assert.equal(p1.filter(x=>x.kind==='missed_penalty')[1].minute,'');
  assert.equal(w.eval("reportPlayerEvents(window.penaltyReport,'a','p2').filter(x=>x.kind==='missed_penalty').length"),1,'legacy save is not double counted');
  assert.equal(w.eval("reportPlayerEvents({events:[{type:'shot',team:'a',player:'p1',set_piece:'penalty',outcome:null}]},'a','p1').length"),0,'unresolved shots are not misses');
  for(const pitch of [true,false]){
    const node=w.document.createElement('div');node.innerHTML=w.eval(`reportPlayerButton(window.penaltyReport,'a','p1','CF',${pitch})`);
    assert.equal(node.querySelectorAll('.report-face-events.misses .report-event-icon.missed_penalty').length,2);
    assert.equal(node.querySelectorAll('.report-face-events.goals .report-event-icon.missed_penalty').length,0);
    assert.equal(node.querySelectorAll('.report-face-events.goals .report-event-icon.goal').length,1);
    assert.equal(node.querySelector('.report-missed-ball').getAttribute('src'),'/assets/icons/missed-penalty.svg?v=goalpost-1');
    assert(node.querySelector('button').getAttribute('aria-label').includes('Missed penalty 21′'));
  }
  const goalWithAssist=w.eval(`matchPresentation({presentation:{kind:'goal',player:'p1',assist:'p2',team:'a',score:[1,0]},home:'a',away:'b'})`);
  assert(goalWithAssist.includes('assist-boot') && goalWithAssist.includes('Creator') && !goalWithAssist.includes('ASSIST ·'));
  assert(goalWithAssist.includes('/assets/icons/soccer-shoe-134061.svg') && goalWithAssist.includes('alt="Assist"'),'locally hosted boot remains accessible');
  const soloGoal=w.eval(`matchPresentation({presentation:{kind:'goal',player:'p1',team:'a',score:[1,0]},home:'a',away:'b'})`);
  assert(!soloGoal.includes('goal-assist'));
  w.eval(`cache.set('p2',{id:'p2',name:'<img src=x>',position:'CM'})`);
  const escaped=w.eval(`matchPresentation({presentation:{kind:'goal',player:'p1',assist:'p2',team:'a',score:[1,0]},home:'a',away:'b'})`);
  assert(escaped.includes('&lt;img src=x&gt;') && !escaped.includes('<img src=x>'));
  w.eval(`cache.set('p2',{id:'p2',name:'Creator',position:'CM'});state.match={events:[{player:'p1',assist:'eventAssist'}],presentation:{assist:'popupAssist'}}`);
  let requested='';w.fetch=async url=>{requested=decodeURIComponent(url);return {ok:true,json:async()=>[{id:'eventAssist',name:'Event assister'},{id:'popupAssist',name:'Popup assister'}]}};
  await w.eval('hydrate()');assert(requested.includes('eventAssist')&&requested.includes('popupAssist'));
  assert.equal(w.eval("player('popupAssist').name"),'Popup assister');w.eval('state.match=null');
  w.eval(`
   window.formations={'4-3-3':{rows:[{y:.83,slots:[{pos:'GK',x:.5}]},{y:.67,slots:[.12,.36,.64,.88].map(x=>({pos:'CB',x}))},{y:.36,slots:[.25,.5,.75].map(x=>({pos:'CM',x}))},{y:.04,slots:[.14,.5,.86].map(x=>({pos:'CF',x}))}]}};
   const home=['p1','p2',...Array.from({length:9},(_,i)=>'a'+i)],away=Array.from({length:11},(_,i)=>'b'+i),bench=['sub1','sub2','sub3'];
   [...home,...away,...bench].forEach(id=>{if(!cache.has(id))cache.set(id,{id,name:id,position:'CM'})});
   window.report={id:'m',fixture_id:'fixture',home:'a',away:'b',score:[1,0],engine_version:'spatial-12',formations:{a:'4-3-3',b:'4-3-3'},starting_lineups:{a:home,b:away},starting_bench:{a:bench,b:[]},lineups:{a:home,b:away},stats:{a:{shots:3},b:{shots:4}},performance_model:2,
    events:[{type:'goal',team:'a',player:'p1',assist:'p2',minute:20,set_piece:'penalty'}, {type:'yellow_card',team:'a',player:'p1',minute:35},{type:'red_card',team:'a',player:'p2',minute:44},{type:'substitution',team:'a',player:'sub1',players_in:['sub1','sub2'],players_out:['p1','a0'],minute:90,minute_label:'90+2',text:'Two substitutions'}],
    ratings:{a:[...home.map((id,i)=>({player:id,starter:true,rating:i?5.7:7.1,events:{goals:i?0:1,shots:2,xg:.4,passes:3,completed_passes:2}})),...bench.slice(0,2).map(id=>({player:id,starter:false,rating:6.5,events:{}}))],b:away.map(player=>({player,starter:true,rating:6.4,events:{}}))}};
  `);
  w.eval(`window.report.lineups.a=[...window.report.starting_lineups.a];window.report.lineups.a[0]='sub1';window.report.lineups.a[2]='sub2';[window.report.lineups.a[4],window.report.lineups.a[5]]=[window.report.lineups.a[5],window.report.lineups.a[4]];window.report.events.unshift({type:'yellow_card',team:'a',player:'a1',minute:2},{type:'goal',team:'a',player:'p1',assist:'p2',minute:7},{type:'goal',team:'a',player:'sub2',minute:73},{type:'goal',team:'a',player:'sub2',minute:78},{type:'goal',team:'b',player:'b0',minute:82},{type:'manager_red',team:'b',minute:85})`);
  await w.eval('showFullTime(window.report,true)');
  let box=w.document.querySelector('#fulltime-notice');
  assert(box.classList.contains('visible'));assert.equal(w.sessionStorage.getItem('postMatchFixture'),'fixture');
  assert.equal(box.querySelector('[role="tab"][aria-selected="true"]').dataset.reportSection,'lineups');
  assert.equal(box.querySelectorAll('.report-pitch-player').length,22);
  assert.equal(box.querySelectorAll('.report-pitch-team img').length,2,'both pitch heading crests');
  assert(box.querySelector('.report-team-average .post-rating').getAttribute('aria-label').includes('13 recorded player ratings'));assert.match(box.querySelector('.report-team-average').textContent,/^\d+\.\d$/);
  assert.equal(w.eval("reportPitchName('Erling Haaland')"),'Haaland');assert.equal(w.eval("reportPitchName('Pelé')"),'Pelé');assert.equal(w.eval("reportPitchName('Steven Gerrard')"),'Gerrard');
  assert.equal(box.querySelector('.report-pitch [data-post-player="p1"] .report-pitch-name').textContent,'Scorer');
  assert(box.querySelector('.report-pitch [data-post-player="p1"]').getAttribute('aria-label').includes('Scorer'));
  const teamHeading=ratings=>{const wrap=w.document.createElement('div');w.eval(`window.headingRatings=${JSON.stringify(ratings)}`);wrap.innerHTML=w.eval("reportTeamHeading({ratings:{a:window.headingRatings},formations:{}},'a','home')");return wrap};
  const mixed=teamHeading([{rating:7},{rating:null},{rating:''}]);assert.equal(mixed.querySelector('.report-team-average').textContent,'7.0');assert(mixed.querySelector('.post-rating').getAttribute('aria-label').includes('1 recorded player rating'),'average excludes missing ratings');
  for(const [value,grade] of [[5.9,'low'],[6,''],[7.9,''],[8,'excellent']]){const badge=teamHeading([{rating:value}]).querySelector('.report-team-average .post-rating');assert.equal(badge.textContent,value.toFixed(1));assert.equal(badge.classList.contains('low'),grade==='low');assert.equal(badge.classList.contains('excellent'),grade==='excellent')}
  const missing=teamHeading([]).querySelector('.report-team-average .post-rating');assert.equal(missing.textContent,'—');assert(missing.classList.contains('unavailable'));assert(missing.getAttribute('aria-label').includes('unavailable'));
  assert(!w.eval("reportTeamHeading({preview:true,ratings:{a:[{rating:7}]},formations:{}},'a','home')").includes('report-team-average'),'previews do not show invented averages');
  assert(box.querySelector('[data-post-player="p1"] .report-pitch-avatar .report-face-events.goals'));
  assert(box.querySelector('[data-post-player="p2"] .report-pitch-avatar .report-face-events.assists'));
  assert.equal(box.querySelectorAll('[data-post-player="p1"] .report-face-events.goals .report-event-icon').length,2);
  assert.equal(box.querySelectorAll('[data-post-player="p2"] .report-face-events.assists .report-event-icon').length,2);
  assert.equal(box.querySelectorAll('[data-post-player="sub2"] .report-roster-avatar .report-face-events.goals .report-event-icon').length,2,'substitute goal indicators also attach to the face');
  assert.equal(box.querySelectorAll('.report-coach').length,2);
  assert.equal(box.querySelector('.report-coach-avatar').getAttribute('src'),'/api/managers/a/avatar');
  assert(box.textContent.includes('Scorer (P)')&&box.textContent.includes('Creator')&&box.textContent.includes('35′')&&box.textContent.includes('44′'));
  assert(!box.querySelector('.post-goals .assist-boot')&&![...box.querySelectorAll('.post-goal')].some(x=>x.textContent.includes('Creator')),'scoreboard omits assist names');
  const goals=box.querySelector('.post-goals'),bookings=box.querySelector('.post-bookings');assert(goals&&bookings);assert(!goals.querySelector('.post-card-event')&&!bookings.querySelector('.post-goal'));
  assert(goals.compareDocumentPosition(bookings)&w.Node.DOCUMENT_POSITION_FOLLOWING,'all bookings follow both teams’ goals');
  assert.equal(goals.querySelectorAll('.post-goal').length,5);assert.equal(bookings.querySelectorAll('.post-card-event').length,4);
  assert.equal(bookings.querySelectorAll('.report-card-icon.yellow').length,2);assert.equal(bookings.querySelectorAll('.report-card-icon.red').length,2);
  assert(bookings.querySelector('[aria-label="Alpha bookings"]').textContent.includes('Manager'),'manager bookings remain on the correct side');
  assert.equal(w.eval("postMatchScoreDetails({home:'a',away:'b',score:[0,0],events:[]})").includes('post-bookings'),false,'omit empty booking section');
  const missingScorers=w.eval("postMatchScoreDetails({home:'a',away:'b',score:[1,0],events:[{type:'yellow_card',team:'b',player:'b0',minute:22}]})");assert(missingScorers.includes('Scorer details unavailable')&&missingScorers.includes('post-bookings'),'cards still follow unavailable scorer details');
  assert.equal(box.querySelector('.report-pitch [data-post-player="p1"]').parentElement.style.left,'6.50%','starter remains in original slot after a substitution and swap');
  assert(box.querySelector('.report-pitch [data-post-player="p1"] .sub_out .report-sub-arrow.off'));assert(!box.querySelector('.report-pitch [data-post-player="sub1"]'));assert(box.querySelector('.report-roster-player[data-post-player="sub1"]'));assert(!box.textContent.includes('EARLIER STARTERS'));
  assert.equal(box.querySelector('.report-ball').getAttribute('src'),'/assets/icons/soccer-ball-77569.svg');
  assert(box.querySelector('[data-post-player="p1"]').getAttribute('aria-label').includes('Substituted off 90+2′'));
  assert(box.querySelector('[data-post-player="sub2"]').getAttribute('aria-label').includes('Substituted on 90+2′'));
  assert(box.querySelector('.post-rating.low'));assert(box.textContent.includes('Unused'));
  w.eval(`window.report.rating_model=3;drawPostMatch()`);assert(box.querySelector('.report-lineups .post-rating-note').textContent.includes('winning team receive a small result bonus'));w.eval(`delete window.report.rating_model;drawPostMatch()`);
  assert.deepEqual([...box.querySelectorAll('.report-subs-head + .report-roster-columns section h4')].map(x=>x.textContent),['Zulu','Alpha'],'bench follows home/away pitch order');
  const card=box.querySelector('.post-match-card');card.scrollTop=300;
  const origin=box.querySelector('[data-post-player="p1"]');origin.focus();origin.click();
  assert.equal(card.scrollTop,300);assert.equal(w.document.activeElement.hasAttribute('data-post-player-done'),true);
  assert(box.querySelector('.report-player-dialog').textContent.includes('Shots on target'));
  assert(box.querySelector('.report-player-dialog').textContent.includes('0.40'));
  box.querySelector('[data-post-player-nav="next"]').click();assert(box.querySelector('#report-player-title').textContent.includes('Creator'));
  box.querySelector('[data-post-player-done]').click();assert.equal(w.document.activeElement,origin);assert.equal(card.scrollTop,300);
  origin.click();box.querySelector('.report-player-overlay').click();assert(!box.querySelector('.report-player-dialog'));assert.equal(w.document.activeElement,origin);
  origin.click();w.document.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));assert(!box.querySelector('.report-player-dialog'));assert.equal(w.document.activeElement,origin);
  box.querySelector('[data-report-section="stats"]').click();assert.equal(card.scrollTop,300);assert(box.textContent.includes('MATCH STATS'));
  assert(box.querySelector('.report-team-stats').textContent.includes('—'),'missing team stats are not invented');
  box.querySelector('[data-report-section="commentary"]').click();assert.equal(card.scrollTop,300);assert(box.textContent.includes('Two substitutions'));
  box.querySelector('[data-report-section="lineups"]').click();assert.equal(card.scrollTop,300);
  w.eval("me.user={id:'b'};drawPostMatch()");assert.deepEqual([...box.querySelectorAll('.report-subs-head + .report-roster-columns section h4')].map(x=>x.textContent),['Zulu','Alpha'],'away manager sees home/away bench order');
  w.eval('me.user=null;drawPostMatch()');assert.deepEqual([...box.querySelectorAll('.report-subs-head + .report-roster-columns section h4')].map(x=>x.textContent),['Zulu','Alpha'],'spectator sees home/away bench order');
  w.eval("state.fixtures[0].winner=null;window.report.score=[1,1];drawPostMatch()");assert.deepEqual([...box.querySelectorAll('.report-subs-head + .report-roster-columns section h4')].map(x=>x.textContent),['Zulu','Alpha'],'draw keeps home/away bench order');
  box.querySelector('#post-match-next').click();assert(!box.classList.contains('visible'));assert.equal(w.eval('page'),'fixtures');assert.equal(w.sessionStorage.getItem('postMatchFixture'),null);
  w.eval(`delete window.report.starting_lineups;delete window.report.starting_bench;window.report.lineups.a=[...window.report.lineups.a];window.report.lineups.a[0]='sub1';window.report.events=[{type:'shot',team:'a',player:'p1',assist:'p2',minute:20},{type:'goal',team:'a',player:'p1',minute:20},{type:'substitution',team:'a',player:'sub1',minute:70}]`);
  await w.eval('showFullTime(window.report,true)');
  assert(!box.querySelector('.post-goals .assist-boot')&&box.querySelector('[data-post-player="p2"] .report-face-events.assists'),'older recorded shot assist is reused on player, not scoreboard');
  assert(!box.querySelector('.report-pitch')&&box.textContent.includes('Pitch positions are unavailable'));
  assert(!box.textContent.includes('EARLIER STARTERS')&&!box.textContent.includes('LAST RECORDED LINEUPS'));
  assert(!box.querySelector('[data-post-player="p1"]').getAttribute('aria-label').includes('Substituted off'),'legacy outgoing time is not fabricated');
  assert(box.querySelector('[data-post-player="sub1"]').getAttribute('aria-label').includes('Substituted on 70′'));
  // A report with verified backend-recovered starter slots and old sub identities
  // must show the original XI, not the final XI, on both sides of the pitch.
  w.eval(`window.report.starting_lineups={a:window.report.ratings.a.filter(r=>r.starter).map(r=>r.player),b:window.report.ratings.b.filter(r=>r.starter).map(r=>r.player)};window.report.events[2].players_in=['sub1'];window.report.events[2].players_out=['p1'];drawPostMatch()`);
  assert.equal(box.querySelectorAll('.report-pitch-player').length,22);assert(box.querySelector('.report-pitch [data-post-player="p1"] .sub_out .report-sub-arrow.off'));assert(box.querySelector('.report-pitch [data-post-player="p1"]').getAttribute('aria-label').includes('Substituted off 70′'));assert(!box.querySelector('.report-pitch [data-post-player="sub1"]'));assert(box.querySelector('.report-roster-player[data-post-player="sub1"]'));
  w.eval(`delete window.report.starting_lineups;delete window.report.events[2].players_in;delete window.report.events[2].players_out;drawPostMatch()`);
  w.eval(`window.report.events.splice(1,0,{type:'interception',minute:20})`);w.eval('drawPostMatch()');
  assert(!box.querySelector('[data-post-player="p2"] .report-face-events.assists'),'interrupted play does not inherit an old assist');
  assert(box.classList.contains('visible'),'report remains open without a timer');
  w.eval(`window.report.lineups.a[0]='p1';window.report.events=[{type:'kickoff'}, {type:'fulltime'}];window.report.score=[0,0];window.report.ratings.a=window.report.ratings.a.filter(r=>r.starter);drawPostMatch()`);
  assert(box.querySelector('.report-pitch'),'a complete unchanged legacy XI can safely use its saved final slots');
  w.eval(`window.report.events.splice(1,0,{type:'substitution',team:'a',player:'sub1',minute:70});drawPostMatch()`);
  assert.equal(box.querySelectorAll('.report-pitch-player').length,11,'the unchanged away XI remains on the pitch when home starter slots are unknown');assert(!box.querySelector('.report-pitch [data-post-player="sub1"]'));assert(box.textContent.includes('Starting positions unavailable for Zulu'));
  w.eval(`window.report.events.splice(1,1);drawPostMatch()`);
  w.eval(`window.report.events.pop();drawPostMatch()`);assert(!box.querySelector('.report-pitch')&&box.textContent.includes('Pitch positions are unavailable'),'a truncated legacy log must not claim final positions are starters');
  w.eval(`window.report.events=[{type:'kickoff'},{type:'fulltime'}];window.report.score=[1,0];drawPostMatch()`);
  assert(!box.querySelector('.report-pitch')&&box.textContent.includes('Scorer details unavailable'),'missing goals do not prove starting positions');
  const penalty=w.eval(`matchPresentation({presentation:{kind:'restart',restart:'penalty',team:'a'}})`);
  assert(penalty.includes('PENALTY!') && penalty.includes('Zulu'));
  const official=w.eval(`matchPresentation({presentation:{kind:'incident',notice:{type:'manager_yellow',team:'a'}}})`);
  assert(official.includes('MANAGER BOOKED') && official.includes('Dissent'));
  const history=w.eval(`profileHistoryStatus='ready';profileSelectedMatch='fixture';profileHistory=[{fixture_id:'fixture',home:'a',away:'b',score:[1,2],team:'a',rating:{starter:true,rating:7.1,events:{goals:1}},performance_model:2}];profileMatchHistory()`);
  assert(history.includes('MATCH BREAKDOWN') && history.includes('Goals') && history.includes('1.0')===false);
  assert(w.eval(`playerMatchBreakdown({starter:true,rating:6,events:{goals:1}},null)`).includes('other statistics are unavailable'));
  w.eval(`profileHistory=[
   {fixture_id:'a1',home:'a',away:'b',team:'a',score:[2,1],round:2,stage:'League',rating:{starter:true,rating:8.2,events:{goals:2,yellow_cards:1}},performance_model:2,appearance:{started:true,minutes:90}},
   {fixture_id:'a2',home:'b',away:'a',team:'a',score:[1,3],round:1,stage:'League',rating:{starter:false,rating:5.7,events:{assists:1,red_cards:1}},performance_model:2,appearance:{started:false,minutes:22}},
   {fixture_id:'a3',home:'b',away:'a',team:'a',score:[1,1],rating:null},
  ];profileSelectedMatch=null;`);
  let historyMarkup=w.eval('profileMatchHistory()');const historyEl=w.document.createElement('div');historyEl.innerHTML=historyMarkup;
  const hrows=historyEl.querySelectorAll('.profile-match-row');assert.equal(hrows.length,3);
  assert(hrows[0].textContent.includes('Alpha')&&hrows[0].textContent.includes('HOME')&&hrows[0].textContent.includes('2 – 1'));
  assert(hrows[1].textContent.includes('AWAY')&&hrows[1].textContent.includes('3 – 1')&&hrows[1].textContent.includes('22′'));
  assert(hrows[2].textContent.includes('1 – 1')&&hrows[2].querySelector('.profile-result.d'));
  assert.equal(hrows[2].querySelector('.profile-match-rating').textContent,'—');
  assert(historyEl.textContent.includes('6.95')&&historyEl.textContent.includes('2/3 complete'));
  assert(historyEl.textContent.includes('totals may be higher'));
  assert.deepEqual([...historyEl.querySelectorAll('.profile-history-summary strong')].map(el=>el.textContent),['2','1','1','3','112','6.95','1','1']);
  assert(historyEl.textContent.includes('2/3 complete'));
  assert(!hrows[2].textContent.includes('SUB'),'unknown appearance role must not be guessed');
  w.eval(`profileHistory=profileHistory.slice(0,2)`);historyEl.innerHTML=w.eval('profileMatchHistory()');
  assert.deepEqual([...historyEl.querySelectorAll('.profile-history-summary strong')].map(el=>el.textContent),['2','1','1','2','112','6.95','1','1']);
  assert(historyEl.querySelector('.profile-match-highlights').getAttribute('aria-label').includes('goals'));
  w.eval(`profileHistory=[
   {fixture_id:'new',home:'a',away:'b',team:'a',score:[1,0],rating:{rating:9.3,events:{goals:1,assists:2}},performance_model:2,contributions:{goals:{value:1,complete:true},assists:{value:2,complete:true}}},
   {fixture_id:'old',home:'a',away:'b',team:'a',score:[2,1],rating:null,contributions:{goals:{value:2,complete:false},assists:{value:null,complete:false}}}
  ];profileSelectedMatch='old'`);historyEl.innerHTML=w.eval('profileMatchHistory()');
  assert.deepEqual([...historyEl.querySelectorAll('.profile-history-summary strong')].map(el=>el.textContent),['3','2','—','2','—','9.30','0','0']);
  assert.equal(historyEl.querySelectorAll('.profile-history-summary>div')[0].textContent,'3Goals1/2 complete');
  assert(historyEl.querySelector('[data-profile-match="old"]').textContent.includes('2 G'));
  assert(historyEl.querySelector('.profile-recorded-contributions').textContent.includes('Goals · incomplete'));
  assert(historyEl.querySelector('.profile-recorded-contributions').textContent.includes('Assists · incomplete'));
  assert(historyEl.querySelector('.profile-history-footnote').textContent.includes('totals may be higher'));
  w.eval(`profileHistory=[{fixture_id:'unknown',home:'a',away:'b',team:'a',score:[1,0],rating:null,contributions:{goals:{value:null,complete:false},assists:{value:null,complete:false}}}]`);historyEl.innerHTML=w.eval('profileMatchHistory()');
  assert.deepEqual([...historyEl.querySelectorAll('.profile-history-summary strong')].map(el=>el.textContent),['—','—','—','1','—','—','—','—']);


  w.eval(`profileHistory=[{fixture_id:'n',home:'a',away:'b',team:'a',score:[0,0],rating:{rating:null,events:{}},performance_model:2}];`);
  historyMarkup=w.eval('profileMatchHistory()');assert(historyMarkup.includes('0/1 complete'));assert(!historyMarkup.includes('0.0'));
  assert(w.eval(`playerMatchBreakdown({events:{}},2)`).includes('RATING UNAVAILABLE'));
  w.eval(`profileHistory=[]`);assert(w.eval('profileMatchHistory()').includes('No recorded appearances yet'));

  w.eval(`state.match={home:'a',away:'b',status:'live',speed:1,score:[1,0],events:[],stats:{a:{},b:{}},formations:{},lineups:{a:[],b:[]},bench:{a:['a1','a2','a3','a4','a5'],b:['b1','b2','b3']},subs:{a:0,b:0},pending:{}};
    page='match';app.innerHTML=matchPage();`);
  const stadium=w.document.querySelector('.stadium'),canvas=w.document.querySelector('#pitch-canvas');
  assert(stadium.querySelector('.stadium-bowl'),'stadium bowl exists');
  const stands=[...stadium.querySelectorAll('.stadium-stand')];
  assert.equal(stands.length,4);assert.equal(stands.filter(s=>s.classList.contains('home')).length,3);assert.equal(stands.filter(s=>s.classList.contains('away')).length,1);
  assert(stadium.querySelector('.north.home')&&stadium.querySelector('.west.home')&&stadium.querySelector('.south.home')&&stadium.querySelector('.east.away'));
  assert.equal(stadium.querySelectorAll('.dugout').length,2);assert.equal(stadium.querySelectorAll('.touchline-manager').length,2);
  assert(stadium.querySelector('.technical-areas').getAttribute('aria-label').includes('manager'));
  const apron=stadium.querySelector('.technical-areas'),pitch=stadium.querySelector('.pitch'),south=stadium.querySelector('.south');
  assert.equal(apron.parentElement,pitch.parentElement,'touchline apron belongs next to the pitch');
  assert.equal(pitch.nextElementSibling,apron,'apron follows the field, not the south stand');
  assert(!south.contains(apron),'benches and managers are outside the stands');
  assert.equal(south.previousElementSibling.className,'stadium-middle','stands remain connected around the pitch and apron');
  assert.equal(stadium.querySelectorAll('.home-dugout .occupied').length,5);
  assert.equal(stadium.querySelectorAll('.away-dugout .occupied').length,3);
  assert.equal(stadium.querySelector('.home-dugout b'),null,'no HOME label on the bench');
  const homeBench=stadium.querySelector('.home-dugout'),awayBench=stadium.querySelector('.away-dugout'),coaches=[...stadium.querySelectorAll('.touchline-manager')];
  assert(homeBench.compareDocumentPosition(coaches[0]) & w.Node.DOCUMENT_POSITION_FOLLOWING);
  assert(coaches[1].compareDocumentPosition(awayBench) & w.Node.DOCUMENT_POSITION_FOLLOWING,'both managers are between the benches');
  assert.equal(new Set(w.eval('TOUCHLINE_CLUBS')).size,32);assert.equal(new Set(w.eval('TOUCHLINE_PERSONALITIES')).size,32);assert.equal(new Set(w.eval('TOUCHLINE_COATS')).size,32);
  const variants=w.eval(`(()=>{let old=state.managers;state.managers={};let out=TOUCHLINE_CLUBS.map((club,i)=>{state.managers['t'+i]={club};return touchlineProfile('t'+i)});state.managers=old;return out})()`);
  assert.equal(new Set(variants.map(v=>v.index)).size,32,'all draw clubs receive a unique persona');
  assert.equal(new Set(variants.map(v=>v.personality)).size,32);assert.equal(new Set(variants.map(v=>v.coat)).size,32);
  const stable=w.eval(`(()=>{let old=state.managers;state.managers={x:{club:TOUCHLINE_CLUBS[3]},y:{club:TOUCHLINE_CLUBS[3]}};let out=[touchlineProfile('x'),touchlineProfile('y')];state.managers=old;return out})()`);
  assert.equal(JSON.stringify(stable[0]),JSON.stringify(stable[1]),'persona belongs to club rather than user ID');
  assert.equal(stadium.querySelector('.technical-areas').querySelector('b'),null,'no HOME/AWAY text on the benches');
  assert.match(styles,/\.stadium-bowl\{[^}]*border-radius:2px/,'stadium remains rectangular');

  for(const [width,height] of [[282,176],[650,350],[100,400]]){const r=w.eval(`pitchBounds(${width},${height})`);assert(Math.abs(r.pw/r.ph-105/68)<1e-9);assert(r.l>=0&&r.top>=0&&r.r<=width&&r.bottom<=height)}
  assert.equal(stadium.querySelector('[data-coach="home"]').dataset.behavior,'seated');
  assert(['instructing','pacing','watching','crouching'].includes(stadium.querySelector('[data-coach="away"]').dataset.behavior),'trailing manager has a live reaction');
  w.eval(`state.match.manager_discipline={a:{yellows:1,sent_off:false}};state.match.presentation={kind:'incident_pending',queue:[{type:'manager_yellow',team:'a'}]};patchMatchPage()`);
  assert.equal(stadium.querySelector('[data-coach="home"]').dataset.behavior,'protesting');
  w.eval(`state.match.manager_discipline={a:{yellows:2,sent_off:true}};state.match.presentation={kind:'incident',notice:{type:'manager_red',team:'a'}};patchMatchPage()`);
  assert.equal(stadium.querySelector('[data-coach="home"]').dataset.behavior,'booked');
  w.eval(`state.match.presentation=null;patchMatchPage()`);assert.equal(stadium.querySelector('[data-coach="home"]').dataset.behavior,'dismissed');
  w.eval(`delete state.match.manager_discipline`);
  assert.equal(stadium.querySelector('.north').dataset.mood,'winning');
  assert.equal(stadium.querySelector('.east').dataset.mood,'trailing');
  w.eval(`state.match.score=[1,1];state.match.presentation={kind:'goal',team:'b',player:'p2',score:[1,1]};patchMatchPage()`);
  assert.equal(stadium.querySelector('.north').dataset.mood,'disappointed');
  assert.equal(stadium.querySelector('.south').dataset.mood,'disappointed');
  assert.equal(stadium.querySelector('.west').dataset.mood,'disappointed');
  assert.equal(stadium.querySelector('.east').dataset.mood,'celebrating');
  assert.equal(stadium.querySelector('[data-coach="away"]').dataset.mood,'celebrating');
  const managerNode=stadium.querySelector('[data-coach="home"]');
  w.eval(`state.match.bench.a.pop();patchMatchPage()`);
  assert.equal(stadium.querySelectorAll('.home-dugout .occupied').length,4,'bench follows available substitutes after a live patch');
  assert.equal(stadium.querySelector('[data-coach="home"]'),managerNode,'manager identity stays stable');
  w.eval(`state.match.bench.b=[];patchMatchPage()`);assert.equal(stadium.querySelectorAll('.away-dugout .occupied').length,0);
  w.eval(`delete state.match.bench;patchMatchPage()`);assert.equal(stadium.querySelectorAll('.dugout .occupied').length,0,'missing historical bench data must not invent players');
  assert.equal(w.document.querySelector('#pitch-canvas'),canvas,'live updates preserve the canvas');
  assert(w.document.querySelector('.goal-card'));
  w.eval(`state.match.presentation.team='a';patchMatchPage()`);for(const side of ['north','west','south'])assert.equal(stadium.querySelector('.'+side).dataset.mood,'celebrating');assert.equal(stadium.querySelector('.east').dataset.mood,'disappointed');
  const log=w.document.querySelector('.event-log');log.scrollTop=47;log.focus();w.eval(`state.match.events.push({id:1,text:'A new event',minute:1});patchMatchPage()`);
  assert.equal(w.document.querySelector('.event-log').scrollTop,47,'live feed retains its scroll position');assert.equal(w.document.activeElement,w.document.querySelector('.event-log'),'live feed retains keyboard focus');
  w.eval(`state.match.presentation=null;state.match.status='paused';patchMatchPage()`);
  assert.equal(stadium.dataset.paused,'true');assert.equal(stadium.querySelector('.north').dataset.mood,'level');
  assert(!w.document.querySelector('.goal-card'));
  w.eval(`me.user={id:'a'};me.is_admin=true;app.innerHTML=matchPage();state.match.status='live';state.match.pending.a=true;patchMatchPage()`);
  assert(w.document.querySelector('.match-controls #match-editor-open').disabled,'queued lineup remains disabled after a live patch');
  assert(w.document.querySelector('.match-controls [data-action="pause_match"]'),'organizer controls update inside the compact control row');
  assert.match(styles,/@media\(prefers-reduced-motion:reduce\)\{\.stadium \.crowd-fans i\{animation:none!important\}\}/);
  // Exercise the real renderer, including narrow canvases that used to hide numbers.
  const renderedCanvas=w.document.querySelector('#pitch-canvas');let width=220,nextFrame,draws=[],fonts=[],arcs=[],order=[];
  const context=new Proxy({}, {get:(_,key)=>key==='fillText'?(text)=>{draws.push(String(text));order.push('number')}:key==='arc'?(x,y,r)=>{arcs.push(r);order.push('arc:'+r)}:()=>{},set:(_,key,value)=>{if(key==='font')fonts.push(value);return true}});
  renderedCanvas.getContext=()=>context;renderedCanvas.getBoundingClientRect=()=>({width,height:width/1.9});
  w.requestAnimationFrame=cb=>{nextFrame=cb;return 0};w.matchMedia=()=>({matches:true});
  w.eval(`state.match.id='number-check';state.match.world={sequence:1,duration:1,frames:[{players:{a:Array.from({length:11},(_,i)=>[.2+i*.02,.4]),b:Array.from({length:11},(_,i)=>[.6+i*.02,.6])},ball:[.5,.9]}]};pitchLoop=false;startPitch()`);
  for(width of [220,420,700]){draws=[];fonts=[];arcs=[];nextFrame(100);assert.equal(draws.length,22,'every player is labelled at width '+width);for(let number=1;number<=11;number++)assert.equal(draws.filter(x=>x===String(number)).length,2,'both teams display slot '+number);assert(fonts.every(font=>font==='bold 8px sans-serif'),'original number font is retained');const field=w.eval(`pitchBounds(${width},${width/1.9})`),radius=Math.max(6,Math.min(10,field.pw/65));assert.equal(arcs.filter(r=>Math.abs(r-radius)<1e-9).length,22,'original compact marker size is retained')}
  w.eval(`state.match.world={sequence:2,duration:1,frames:[{players:{a:Array.from({length:11},(_,i)=>[.2+i*.02,.4]),b:Array.from({length:11},(_,i)=>[.6+i*.02,.6])},ball:[.2,.4]}]}`);draws=[];order=[];nextFrame(200);assert.equal(draws.length,22,'numbers are not redrawn over the ball');assert.equal(order.at(-1),'arc:4','the opaque ball is drawn last, as in the original renderer');
  assert.doesNotMatch(styles,/#pitch-canvas\{opacity:/,'canvas is not faded in reduced-motion mode');
  assert(w.document.querySelector('#visual-caption').textContent.includes('lineup slots'));
  assert.match(styles,/\.match-centre \.stadium \.pitch\{[^}]*aspect-ratio:1\.9/, 'stadium pitch container stays wide');
  // Layout-relevant controls remain in the same DOM after the finished snapshot,
  // but cannot submit actions. Spectators never acquire controls.
  for (const [user,admin] of [['a',false],[null,true],['a',true],[null,false]]) {
    w.eval(`me.user=${user ? "{id:'a'}" : 'null'};me.is_admin=${admin};state.match.status='live';state.match.pending={};app.innerHTML=matchPage()`);
    const liveChanges=!!w.document.querySelector('.match-changes'),liveSpeed=!!w.document.querySelector('.speed-controls');
    w.eval(`fulltimeMatchId=state.match.id;state.match.status='finished';app.innerHTML=matchPage()`);
    assert.equal(!!w.document.querySelector('.match-changes'),liveChanges);
    assert.equal(!!w.document.querySelector('.speed-controls'),liveSpeed);
    assert([...w.document.querySelectorAll('.match-controls button')].every(b=>b.disabled),'finished controls cannot be activated');
  }
  assert.match(styles,/\.match-centre \.page-top \.tag\{[^}]*min-width:100px/,'longer finished status cannot reflow the heading');
  console.log('Post-match DOM: lineups, events, sections, dialog, legacy fallback and Next Match passed.');
  w.close();
})().catch(e=>{console.error(e);w.close();process.exitCode=1});
