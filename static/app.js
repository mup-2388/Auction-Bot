const app=document.querySelector('#app');
const roomCode=new URLSearchParams(location.search).get('room')||'';
const legacyMode=new URLSearchParams(location.search).has('legacy');
const spectatorMode=new URLSearchParams(location.search).has('spectator');
let roomToken=roomCode?localStorage.getItem('auction-room:'+roomCode)||'':'';
let roomPoolInfo=null;
const postMatchStorageKey=roomCode?'postMatchFixture:'+roomCode:'postMatchFixture';

const floatingRoot=document.querySelector('#floating-auction');
let state=null, pitchLoop=false, me={user:null,is_admin:false}, page='auction', tab='team', players=[], total=0, offset=0, query='', era='', ws, retry, renderPending=false;
let selectedRound=null, manualRoundSelection=false, viewSquadId=null, scorerRows=[], watchIds=[], filters={position:'',nation:'',status:'',min_ovr:'',max_age:'',club:''}, nations=[], matchDraft=null, matchPick=null, matchReturnFocus=null;
let squadDraft=null, squadSelection=null, lineupSaving=false, squadReturnY=0, squadReturnPlayer=null, detailId=null, saleTimer=null, fulltimeDelayTimer=null, fulltimeMatchId=null, fillPreview=null, fillReturnFocus=null;
let postMatch=null, postMatchToken=0, postMatchPlayer=null, postMatchSection='lineups', postPlayerOrigin=null, postMatchMode='live', postMatchReturn=null;
let profileHistory=[], profileHistoryStatus='idle', profileSelectedMatch=null;
let quickSimPending=null, quickResultLoading=null;
let floatingDismissed=null, floatingBidLot=null, floatingPosition=null, floatingDrag=null;
let onlineManagers=null, demoPresenceExamples=true, presenceHeartbeatSocket=null;
let watchlistReady=false, watchlistRequest=0, watchBusy=false, dismissedWatchLot=null, watchAlertRendered=null, notificationWorker=null;
const sentWatchLots=new Set(), sendingWatchLots=new Set();
let competitionView=null, standingsSort={}, leaderboardMetric='goals', leaderboardData={metrics:{},partial:{}}, leaderboardLoading=false, leaderboardError='', leaderboardRequest=0, detailReturnPage='players', leaderboardReturnY=0, leaderboardReturnPlayer=null;
const cache=new Map();
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const M=x=>`${Number(x||0).toLocaleString()}M`;
const name=id=>state?.managers?.[id]?.club||state?.managers?.[id]?.name||'—';
const clubLogo=club=>{let aliases={'Real Madrid':'real-madrid-cf','Tottenham Hotspur':'tottenham','West Ham United':'west-ham','Dortmund':'borussia-dortmund'};return '/assets/logos/'+(aliases[club]||String(club||'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,''))+'.png'};
const own=()=>state?.managers?.[me.user?.id];
const player=id=>cache.get(id)||{id,name:'Loading player…',position:'—',ovr:'—',face:''};
const img=(src, cls='avatar', fallback='')=>`<img class="${cls}" src="${esc(src||'/assets/silhouette.png')}" data-face-fallback="${esc(fallback||'')}" alt="" onerror="if(this.dataset.faceFallback){this.src=this.dataset.faceFallback;this.dataset.faceFallback=''}else{this.onerror=null;this.src='/assets/silhouette.png'}">`;
const alertUser=(msg)=>{const el=document.querySelector('#toast');el.textContent=msg;el.classList.add('show');clearTimeout(el.t);el.t=setTimeout(()=>el.classList.remove('show'),4500)};
async function api(path,opts={}){if(roomCode){opts={...opts,headers:{...opts.headers,'X-Room-Code':roomCode,...(roomToken?{'X-Room-Token':roomToken}:{})}}}const r=await fetch(path,opts);let data=await r.json().catch(()=>({}));if(!r.ok)throw Error(data.error||data.detail||'Something went wrong.');return data}
async function action(a,data={}){try{const result=await api('/api/action/'+a,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':me.csrf||''},body:JSON.stringify(data)});if(a==='substitute')alertUser('Substitution requested for the next stoppage.');return result}catch(e){alertUser(e.message);return null}}
async function startQuickSim(payload){
 const target=payload.target||'fulltime',label=target==='goal'?'the next goal':target==='halftime'?'half-time':'full time';
 if(!confirm(`Simulate to ${label} in the background? No further match changes can be made while it runs.`))return;
 if(postMatch&&postMatchMode==='preview')closeFullTime(false);
 const returnPage=page;quickSimPending={...payload};quickResultLoading=null;page='match';
 if(matchDraft)closeMatchEditor();render();window.scrollTo(0,0);app.focus({preventScroll:true});
 const result=await action('quick_sim',payload);
 if(!result){quickSimPending=null;page=returnPage;render();return}
 try{
  const latest=await api('/api/state');await receive(latest);
  // The background job may finish before this client receives its live state.
  if(latest.match?.id===result.match_id&&latest.match.status==='finished'&&postMatch?.id!==result.match_id){
   quickSimPending=null;quickResultLoading=latest.match.id;fulltimeMatchId=latest.match.id;render();
   clearTimeout(fulltimeDelayTimer);await showFullTime(latest.match);
  }
 }catch(e){alertUser('The result is being calculated. Reconnecting to check the match status.')}
}
async function loadPlayers(ids){let missing=[...new Set(ids.filter(Boolean))].filter(id=>!cache.has(id));for(let i=0;i<missing.length;i+=100){try{let batch=await api('/api/players/batch?ids='+encodeURIComponent(missing.slice(i,i+100).join(',')));batch.forEach(p=>cache.set(p.id,p))}catch(e){console.error(e)}}}
async function hydrate(){if(!state)return;let ids=[state.lot?.player_id,...state.sold.map(x=>x.player_id),...state.unsold,...state.queue,...Object.values(state.managers).flatMap(m=>m.players),...(state.match?.events||[]).flatMap(e=>[e.player,e.assist,...(e.players_in||[]),...(e.players_out||[])]),...(state.match?.presentation?.changes||[]).flatMap(x=>[...(x.players_in||[]),...(x.players_out||[])]),state.match?.presentation?.assist];await loadPlayers(ids);}
// Keep the closing result visible only while another lot is scheduled or paused.
// The completed lot remains in server state for undo and queue/resume operations.
function auctionStageLot(s){
 const lot=s?.lot;if(!lot)return null;
 if(['live','paused'].includes(lot.status))return lot;
 const pending=!!s.next_at || !!(s.queue_paused&&(s.queue_remaining!=null||s.queue?.length));
 return ['sold','unsold'].includes(lot.status)&&pending?lot:null;
}
function scheduleRender(){if(document.activeElement && ['INPUT','SELECT','TEXTAREA'].includes(document.activeElement.tagName)){renderPending=true;return}render()}
document.addEventListener('focusout',()=>setTimeout(()=>{if(renderPending&&!['INPUT','SELECT','TEXTAREA'].includes(document.activeElement?.tagName)){renderPending=false;render()}},150));
async function receive(s){
  if(state && s.version<state.version)return;
  const hadState=Boolean(state),previous=state?.lot, previousStage=auctionStageLot(state), previousMatch=state?.match;
  const watchLotChanged=hadState&&s.type!=='match_patch'&&s.lot?.id&&s.lot.id!==previous?.id?s.lot.id:null;
  const outcome=s.type!=='match_patch' && previous && s.lot?.id===previous.id && ['live','paused'].includes(previous.status) && ['sold','unsold'].includes(s.lot.status) ? {...s.lot} : null;
  if(s.type==='match_patch' && state){state.match=s.match;state.version=s.version;state.server_time=s.server_time;state.receivedAt=Date.now()/1000}
  else{const poolChanged=hadState&&JSON.stringify(state.room_pool)!==JSON.stringify(s.room_pool);delete s.type;s.receivedAt=Date.now()/1000;state=s;if(poolChanged){cache.clear();if(page==='players')void search()}}
  const match=state.match,quickStatus=match?.quick_sim?.status;
  const pendingMatches=quickSimPending&&match&&(quickSimPending.match_id===match.id||quickSimPending.fixture_id===match.fixture_id);
  if(pendingMatches&&['running','complete','failed','interrupted','reached'].includes(quickStatus))quickSimPending=null;
  const finished=match?.status==='finished'&&((previousMatch?.id===match.id&&['live','paused'].includes(previousMatch.status))||(hadState&&quickStatus==='complete'&&previousMatch?.id!==match.id)) ? match : null;
  if(finished?.quick_sim?.status==='complete')quickResultLoading=finished.id;
  if(['failed','interrupted','reached'].includes(quickStatus))quickResultLoading=null;
  // Replace the live pitch immediately, before player hydration or report fetch.
  if(page==='match'&&(quickSimPending||quickStatus==='running'||quickResultLoading)){
   if(matchDraft)closeMatchEditor();render();
  }
  if(s.type==='match_patch'&&state){await loadPlayers([...(state.match?.events||[]).flatMap(e=>[e.player,e.assist,...(e.players_in||[]),...(e.players_out||[])]),...(state.match?.presentation?.changes||[]).flatMap(x=>[...(x.players_in||[]),...(x.players_out||[])]),state.match?.presentation?.assist])}else await hydrate();
  syncWatchAlert(Boolean(watchLotChanged&&state.lot?.id===watchLotChanged));
  syncFloatingAuction();
  if(finished&&matchDraft)closeMatchEditor();else if(matchDraft)refreshMatchEditorLive();
  if(finished)fulltimeMatchId=finished.id;
  // A finishing snapshot also updates the existing stadium in place, so its
  // canvas and crowd animations do not restart before the report appears.
  if((s.type==='match_patch'||finished)&&page==='match'&&document.querySelector('#pitch-canvas'))patchMatchPage();else if(!(s.type==='match_patch'&&['standings','bracket','scorers'].includes(page)&&!finished)){
   const stage=auctionStageLot(state),auctionTransition=hadState&&page==='auction'&&(previous?.id!==state.lot?.id||previous?.status!==state.lot?.status||Boolean(previousStage)!==Boolean(stage));
   if(auctionTransition){renderPending=false;render()}else scheduleRender();
  }
  if(finished&&page==='scorers')void loadScorers();
  if(outcome)showAuctionResult(outcome);
  if(finished){clearTimeout(fulltimeDelayTimer);const wait=page==='match'&&finished.quick_sim?.status!=='complete'?Math.max(0,Number(finished.world?.duration||0)*1000+150):0;fulltimeDelayTimer=setTimeout(()=>showFullTime(finished),wait)}
}
function showAuctionResult(lot){
  const p=player(lot.player_id),winner=lot.leader&&state.managers[lot.leader],el=document.querySelector('#sale-notice');
  const sold=lot.status==='sold' && winner;
  el.innerHTML=`<div class="sale-popup ${sold?'':'unsold-popup'}" role="status" aria-live="polite"><div class="firework fw-one" aria-hidden="true"></div><div class="firework fw-two" aria-hidden="true"></div><span class="sale-kicker">${sold?'THE HAMMER HAS FALLEN':'NO BIDS THIS ROUND'}</span><div class="sale-big">${sold?'SOLD!':'UNSOLD'}</div><div class="sale-content">${img(p.face,'sale-popup-face',p.face_fallback)}<div><strong>${esc(p.name)}</strong><span>${sold?`joins <b>${esc(winner.name)}</b> · ${esc(winner.club||'')}`:'Returns to the unsold pool'}</span></div>${sold&&winner.club?`<img class="sale-crest" src="${esc(clubLogo(winner.club))}" alt="" onerror="this.style.display='none'">`:''}</div>${sold?`<div class="sale-price-big">${M(lot.price)}</div>`:''}<p>${state.next_at?'Next player coming up shortly.':'Waiting for the organizer to nominate the next player.'}</p></div>`;
  el.classList.add('visible');clearTimeout(saleTimer);saleTimer=setTimeout(()=>el.classList.remove('visible'),1800);
}
// Locally hosted rendering of the requested SVG Repo CC0 boot; see icon notice.
const assistBoot=()=>`<img class="assist-boot" src="/assets/icons/soccer-shoe-134061.svg" alt="Assist">`;
const performanceFields=[['goals','Goals'],['penalty_goals','Penalty goals'],['assists','Assists'],['shots','Shots'],['shots_on_target','Shots on target'],['xg','xG'],['xa','xA'],['passes','Passes attempted'],['completed_passes','Passes completed'],['failed_passes','Out/intercepted passes'],['tackles','Challenges'],['tackles_won','Challenges won'],['interceptions','Interceptions'],['blocks','Blocks'],['saves','Saves'],['penalties_saved','Penalties saved'],['fouls','Fouls'],['offsides','Offsides'],['yellow_cards','Yellow cards'],['red_cards','Red cards'],['missed_shots','Shots wide/out'],['missed_penalties','Penalties missed']];
function playerMatchBreakdown(row,model,minutes=null,profile=false,keeper=false){
 if(!row?.events)return '<p class="post-unavailable">Detailed player statistics were not recorded for this match.</p>';
 const counts=row.events,keeperKeys=['saves','penalties_saved','passes','completed_passes','failed_passes','interceptions','blocks','fouls','yellow_cards','red_cards','goals','assists'];
 const allFields=keeper?keeperKeys.map(k=>performanceFields.find(([key])=>key===k)).filter(Boolean):performanceFields;
 const fields=allFields.filter(([k])=>k==='penalties_saved'?Object.hasOwn(counts,k):model===2||Object.hasOwn(counts,k));
 return `<div class="player-match-summary"><b>${profile?(Number.isInteger(minutes)?`${minutes}′ PLAYED`:'MINUTES UNAVAILABLE'):(row.starter===true?'STARTER':row.starter===false?'SUBSTITUTE':'APPEARANCE')}</b><b>${row.rating!=null&&Number.isFinite(Number(row.rating))?`RATING ${Number(row.rating).toFixed(1)}`:'RATING UNAVAILABLE'}</b></div><div class="player-match-stats">${fields.map(([k,label])=>`<div><span>${label}</span><b>${k==='xg'||k==='xa'?Number(counts[k]||0).toFixed(2):esc(counts[k]??0)}</b></div>`).join('')}</div><p class="post-rating-note">${model===2?`Recorded match events; xG and xA are game estimates. ${Number.isInteger(minutes)?`Played ${minutes}′ on the regulation clock. `:'Minutes are unavailable. '}Distance and other untracked metrics are unavailable.`:'Only previously recorded counters are shown; other statistics are unavailable.'}</p>`;
}
function profileMatchHistory(){
 if(profileHistoryStatus==='loading')return '<p class="profile-history-message">Loading match history…</p>';
 if(profileHistoryStatus==='error')return '<p class="profile-history-message">Match history could not be loaded.</p>';
 if(!profileHistory.length)return '<p class="profile-history-message">No recorded appearances yet. Older matches may not include complete appearance records.</p>';
 const rated=profileHistory.filter(x=>x.rating?.rating!=null&&Number.isFinite(Number(x.rating.rating)));
 const contribution=(x,key)=>{
  if(x.contributions?.[key])return x.contributions[key];
  const counts=x.rating?.events;if(!counts)return {value:null,complete:false};
  if(x.performance_model===2)return {value:counts[key]??0,complete:true};
  return {value:counts[key]??null,complete:false};
 };
 const total=key=>{
  const data=profileHistory.map(x=>contribution(x,key)),known=data.filter(x=>Number.isInteger(x.value)&&x.value>=0);
  return {value:known.length?known.reduce((sum,x)=>sum+x.value,0):'—',complete:data.filter(x=>x.complete&&Number.isInteger(x.value)).length};
 };
 const goals=total('goals'),assists=total('assists'),full=goals.complete===profileHistory.length&&assists.complete===profileHistory.length;
 const average=rated.length?(rated.reduce((sum,x)=>sum+Number(x.rating.rating),0)/rated.length).toFixed(2):'—';
 const metric=(get, predicate)=>{const values=profileHistory.map(get).filter(predicate);return {value:values.length?values.reduce((a,b)=>a+b,0):'—',complete:values.length}};
 const knownNumber=x=>Number.isInteger(x)&&x>=0;
 const starts=metric(x=>{const v=x.appearance?.started??x.rating?.starter;return typeof v==='boolean'?Number(v):null},knownNumber);
 const minutes=metric(x=>x.appearance?.minutes,knownNumber);
 const cards=key=>{const data=profileHistory.map(x=>{const ev=x.rating?.events;if(!ev)return {value:null,complete:false};const v=Object.hasOwn(ev,key)?ev[key]:x.performance_model===2?0:null;return {value:v,complete:x.performance_model===2&&knownNumber(v)}});const known=data.filter(x=>knownNumber(x.value));return {value:known.length?known.reduce((sum,x)=>sum+x.value,0):'—',complete:data.filter(x=>x.complete).length}};
 const yellows=cards('yellow_cards'),reds=cards('red_cards'),saves=cards('saves'),passes=cards('completed_passes'),isKeeper=player(detailId)?.position==='GK';
 const cell=(label,value,coverage,klass='')=>`<div><strong class="${klass}">${value}</strong><span>${label}</span>${coverage<profileHistory.length?`<small>${coverage}/${profileHistory.length} complete</small>`:''}</div>`;
 const ratingClass=average==='—'?'unavailable':Number(average)>=8?'excellent':Number(average)<6?'low':'normal';
 const summary=`<section class="profile-season-card" aria-label="Recorded player statistics"><div class="profile-season-heading"><span class="profile-season-mark" aria-hidden="true">✦</span><div><b>PLAYER STATISTICS</b><small>ALL RECORDED MATCHES</small></div></div><div class="profile-history-summary">${isKeeper?cell('Saves',saves.value,saves.complete)+cell('Passes completed',passes.value,passes.complete):cell('Goals',goals.value,goals.complete)+cell('Assists',assists.value,assists.complete)}${cell('Started',starts.value,starts.complete)}${cell('Matches',profileHistory.length,profileHistory.length)}${cell('Minutes played',minutes.value,minutes.complete)}${cell('Rating',average,rated.length,'profile-summary-rating '+ratingClass)}${cell('Yellow cards',yellows.value,yellows.complete,'profile-summary-yellow')}${cell('Red cards',reds.value,reds.complete,'profile-summary-red')}</div></section>`;
 const rows=profileHistory.map(x=>{
  const isHome=x.team===x.home,opponent=isHome?x.away:x.home,opponentName=name(opponent),own=x.score?.[isHome?0:1],other=x.score?.[isHome?1:0];
  const valid=Number.isFinite(own)&&Number.isFinite(other),result=valid?(own>other?'W':own<other?'L':'D'):'—';
  const score=valid?`${own} – ${other}`:'—',resultText={W:'Win',L:'Loss',D:'Draw at full time','—':'Result unavailable'}[result];
  const rating=x.rating?.rating!=null&&Number.isFinite(Number(x.rating.rating))?Number(x.rating.rating):null;
  const grade=rating===null?'unavailable':rating>=8?'excellent':rating<6?'low':'normal';
  const counts={goals:contribution(x,'goals').value,assists:contribution(x,'assists').value},highlights=[counts.goals?`${esc(counts.goals)} G`:null,counts.assists?`${esc(counts.assists)} A`:null].filter(Boolean).join(' · '),highlightLabel=[counts.goals?`${esc(counts.goals)} goals`:null,counts.assists?`${esc(counts.assists)} assists`:null].filter(Boolean).join(', ');
  const selected=x.fixture_id===profileSelectedMatch,historyDetailId=`profile-match-detail-${x.fixture_id}`;
  const legacyContributions=x.performance_model!==2||!x.rating?.events?`<div class="profile-recorded-contributions"><b>RECORDED GOAL CONTRIBUTIONS</b><div class="player-match-stats">${['goals','assists'].map(key=>{const item=contribution(x,key);return `<div><span>${key==='goals'?'Goals':'Assists'}${item.complete?'':' · incomplete'}</span><b>${item.value==null?'—':esc(item.value)}</b></div>`}).join('')}</div><small>Recorded match events and available counters; incomplete counts may be higher.</small></div>`:'';
  return `<div class="profile-match-entry"><button class="profile-match-row" data-profile-match="${esc(x.fixture_id)}" aria-expanded="${selected}" ${selected?`aria-controls="${esc(historyDetailId)}"`:""}><span class="profile-match-crest"><b aria-hidden="true">${esc(opponentName.slice(0,1).toUpperCase())}</b><img src="${esc(clubLogo(opponentName))}" alt="" onload="this.previousElementSibling.hidden=true" onerror="this.style.visibility='hidden'"></span><span class="profile-match-opponent"><strong>${esc(opponentName)}</strong><small>${esc(x.stage||'MATCH')}${x.round!=null?` · MD${esc(x.round)}`:''} · ${isHome?'HOME':'AWAY'}${Number.isInteger(x.appearance?.minutes)?` · ${x.appearance.minutes}′`:' · MINUTES UNAVAILABLE'}</small>${highlights?`<small class="profile-match-highlights" aria-label="${highlightLabel}">${highlights}</small>`:''}</span><span class="profile-match-result"><span class="profile-result ${result.toLowerCase()}" aria-label="${esc(resultText)}">${result}</span><b aria-label="${valid?`Team score ${own} to ${other}`:'Score unavailable'}">${score}</b></span><span class="profile-match-rating ${grade}" aria-label="${rating===null?'Rating unavailable':`Rating ${rating.toFixed(1)}`}">${rating===null?'—':rating.toFixed(1)}</span><span class="profile-match-chevron" aria-hidden="true">${selected?'−':'+'}</span></button>${selected?`<div class="profile-match-detail" id="${esc(historyDetailId)}"><div class="profile-match-detail-head"><div><span>PLAYER PERFORMANCE</span><h3>MATCH BREAKDOWN</h3></div><small>${esc(name(x.team))} vs ${esc(opponentName)}</small></div>${playerMatchBreakdown(x.rating,x.performance_model,x.appearance?.minutes,true,player(detailId)?.position==='GK')}${legacyContributions}</div>`:''}</div>`;
 }).join('');
 return `${summary}<div class="profile-history-caption"><span>RECENT MATCHES</span><small>Most recent first · Score shown from player's team</small></div><div class="profile-match-list" tabindex="0" role="region" aria-label="Match history">${rows}</div><p class="profile-history-footnote">Based on recorded appearances across all competitions. Minutes use the match clock (up to 120 with extra time), excluding added time; incomplete timelines are unavailable. Ratings are game estimates.${!full?' Goals and assists include known contributions from incomplete matches; totals may be higher.':''} Coverage is shown wherever records are incomplete; partial totals may be higher.</p>`;
}
function patchProfileMatchHistory(fixtureId){
 const content=document.querySelector('.profile-history-content');if(!content)return;
 const oldList=content.querySelector('.profile-match-list'),top=oldList?.scrollTop||0,scrollY=window.scrollY;
 content.innerHTML=profileMatchHistory();const list=content.querySelector('.profile-match-list');if(list)list.scrollTop=top;
 [...content.querySelectorAll('[data-profile-match]')].find(el=>el.dataset.profileMatch===fixtureId)?.focus({preventScroll:true});
 if(window.scrollY!==scrollY)window.scrollTo({left:window.scrollX,top:scrollY,behavior:'instant'});
}

// Goal details use the same conservative legacy assist fallback as player history.
function postGoalInfo(events,index,uid){
 const event=events[index];let assist=event.assist,penalty=event.set_piece==='penalty';
 if(!assist||!penalty){
  const interruptions=['goal','save','catch','pass','block','interception','tackle','ball_recovery','foul','offside','throw_in','corner','goal_kick','free_kick','penalty','kickoff','halftime','fulltime','substitution','lineup_change','penalties'];
  for(let i=index-1;i>=0;i--){const prev=events[i];if(prev.type==='shot'){if(prev.team===uid&&prev.player===event.player){assist=assist||prev.assist;penalty=penalty||prev.set_piece==='penalty'}break}if(interruptions.includes(prev.type))break}
 }
 return {assist:assist!==event.player?assist:null,penalty};
}
function reportMinute(event){return event.minute_label!=null?`${event.minute_label}′`:event.minute!=null?`${event.minute}′`:''}
function postMatchGoals(match,uid){
 const events=match.events||[],items=events.map((event,index)=>({event,index})).filter(({event:e})=>e.team===uid&&e.type==='goal');
 const goals=items.length,score=match.score?.[uid===match.home?0:1];
 const missing=Number.isFinite(score)?score>goals:!goals;
 return (missing?`<span class="post-no-goals">${goals?'Some scorer details unavailable':'Scorer details unavailable'}</span>`:goals?'':'<span class="post-no-goals">No goals</span>')+items.map(({event:e,index})=>{
  const {penalty}=postGoalInfo(events,index,uid),minute=reportMinute(e);
  return `<div class="post-goal"><strong>${esc(player(e.player).name)}${penalty?'<span aria-label="Penalty"> (P)</span>':''} <span>${esc(minute)}</span></strong></div>`;
 }).join('');
}
function postMatchBookings(match,uid){
 return (match.events||[]).filter(e=>e.team===uid&&['yellow_card','red_card','manager_yellow','manager_red'].includes(e.type)).map(e=>{
  const red=e.type==='red_card'||e.type==='manager_red',official=e.type.startsWith('manager_'),minute=reportMinute(e);
  const who=official?(state?.managers?.[uid]?.name||'Manager'):(e.player?player(e.player).name:'Unknown player');
  return `<div class="post-card-event"><span class="report-card-icon ${red?'red':'yellow'}" role="img" aria-label="${red?'Red':'Yellow'} card"></span><strong>${esc(who)} <span>${esc(minute)}</span></strong></div>`;
 }).join('');
}
function shootoutPanel(m){
 const so=m.shootout;if(!so)return '';
 const teams=[m.home,m.away],kicks=so.kicks||[],current=so.current;
 const row=(uid,index)=>{const taken=kicks.filter(k=>k.team===uid);return `<div class="shootout-row"><strong>${esc(name(uid))}</strong><span class="shootout-marks">${taken.map(k=>`<span class="shootout-mark ${k.outcome==='goal'?'scored':'missed'}" title="${esc(player(k.player).name)}: ${esc(k.outcome)}" aria-label="${esc(player(k.player).name+': '+k.outcome)}">${k.outcome==='goal'?'✓':'×'}</span>`).join('')}${Array.from({length:Math.max(0,5-taken.length)},()=>'<span class="shootout-mark pending" aria-hidden="true">·</span>').join('')}</span><b>${esc(so.score?.[index]??0)}</b></div>`};
 let message='Penalty shootout';
 if(so.status==='active'&&current){const kick=so.phase==='result'?kicks.at(-1):null;message=kick?`${player(kick.player).name} ${kick.outcome==='goal'?'scores':kick.outcome==='saved'?'is saved':'misses'}`:`${player(current.player).name} to take · ${name(current.team)}`}
 if(so.status==='complete'&&so.winner)message=`${name(so.winner)} win on penalties`;
 return `<section class="shootout-panel" aria-label="Penalty shootout"><div class="shootout-heading"><span>PENALTY SHOOTOUT</span><small>${esc(message)}</small></div>${teams.map(row).join('')}</section>`;
}
function shootoutReport(m){
 const so=m.shootout;if(!so)return '';
 const kicks=Array.isArray(so.kicks)?so.kicks:[],teams=[m.home,m.away];
 const kind=k=>k.outcome==='goal'?'scored':['saved','off_target','out','blocked'].includes(k.outcome)?'missed':'unknown';
 const outcome=k=>k.outcome==='goal'?'Scored':k.outcome==='saved'?'Saved':['off_target','out','blocked'].includes(k.outcome)?'Missed':'Result unavailable';
 const validScore=Array.isArray(so.score)&&so.score.length===2&&so.score.every(n=>Number.isInteger(n)&&n>=0);
 const coherent=validScore&&kicks.every(k=>teams.includes(k.team)&&kind(k)!=='unknown')&&teams.every((uid,i)=>kicks.filter(k=>k.team===uid&&kind(k)==='scored').length===so.score[i]);
 const markers=(uid,side)=>{
  const attempts=kicks.filter(k=>k.team===uid);
  const marks=Array.from({length:Math.max(5,attempts.length)},(_,i)=>{
   const kick=attempts[i];
   if(!kick)return `<span class="penalty-dot pending" role="img" aria-label="Kick ${i+1}: ${so.status==='complete'&&!m.reportIncomplete&&coherent?'not taken':'not recorded'}">${i+1}</span>`;
   return `<span class="penalty-dot ${kind(kick)}" role="img" aria-label="Kick ${i+1}: ${esc(outcome(kick))}" title="${esc(player(kick.player).name+': '+outcome(kick))}">${i+1}</span>`;
  }).join('');
  return `<div class="penalty-series-side ${side}"><span class="penalty-team-name">${esc(name(uid))}</span><div class="penalty-dots" role="group" aria-label="${esc(name(uid))} kicks">${marks}</div></div>`;
 };
 let running=[0,0],known=coherent;
 const timeline=kicks.map((kick,i)=>{
  const side=teams.indexOf(kick.team),status=kind(kick);if(side<0||status==='unknown')known=false;
  if(known&&status==='scored')running[side]++;
  const score=known?`<span class="penalty-running">(<b class="${side===0?status:''}">${running[0]}</b> – <b class="${side===1?status:''}">${running[1]}</b>)</span>`:'';
  const who=kick.player?player(kick.player).name:'Player unavailable';
  const icon=`<svg viewBox="0 0 24 24" aria-hidden="true"><path class="penalty-net" d="M3.5 18V6.5h17V18M6.5 6.5v3M17.5 6.5v3"/>${status==='scored'?'<path d="M8 13l2.5 2.5L16.5 10"/>':status==='missed'?'<path d="M8.5 10.5l7 7m0-7l-7 7"/>':'<text x="12" y="17" text-anchor="middle">?</text>'}</svg>`;
  return `<li class="penalty-kick ${side===0?'home':side===1?'away':'unknown-side'}" aria-label="${esc(`Kick ${i+1}: ${name(kick.team)}, ${who}, ${outcome(kick)}${known?`, shootout score ${running[0]}–${running[1]}`:''}`)}"><span class="penalty-kick-copy"><strong>${esc(who)}</strong> ${score}${status==='scored'?'':`<small>${esc(outcome(kick))}</small>`}</span><span class="penalty-kick-icon ${status}" aria-hidden="true">${icon}</span></li>`;
 }).join('');
 return `<section class="shootout-report" aria-label="Penalty shootout details"><h3>Penalty shootout</h3>${kicks.length?`<div class="penalty-series">${markers(m.home,'home')}${markers(m.away,'away')}</div><ol class="penalty-timeline" aria-label="Kicks in order">${timeline}</ol>${!coherent?'<p class="penalty-unavailable">Some kick details may be missing; running scores are unavailable.</p>':''}`:'<p class="penalty-unavailable">Kick details unavailable.</p>'}</section>`;
}

function postMatchScoreDetails(match){
 const homeCards=postMatchBookings(match,match.home),awayCards=postMatchBookings(match,match.away),hasCards=!!(homeCards||awayCards);
 return `<section class="post-goals${hasCards?' has-bookings':''}" aria-label="Goals"><div role="group" aria-label="${esc(name(match.home))} goals">${postMatchGoals(match,match.home)}</div><div role="group" aria-label="${esc(name(match.away))} goals">${postMatchGoals(match,match.away)}</div></section>${hasCards?`<section class="post-bookings" aria-label="Bookings"><div class="post-bookings-title" aria-hidden="true">BOOKINGS</div><div class="post-bookings-grid"><div role="group" aria-label="${esc(name(match.home))} bookings">${homeCards}</div><div role="group" aria-label="${esc(name(match.away))} bookings">${awayCards}</div></div></section>`:''}${shootoutReport(match)}`;
}
function reportStartingXI(m,uid){
 const original=m.starting_lineups?.[uid];if(Array.isArray(original)&&original.length===11&&original.every(Boolean)&&new Set(original).size===11)return original;
 // A complete older report with no lineup changes can safely use its final XI.
 const final=m.lineups?.[uid],events=m.events||[],changed=events.some(e=>e.team===uid&&['substitution','lineup_change'].includes(e.type));
 const rated=m.ratings?.[uid]||[];
 const complete=events.some(e=>e.type==='kickoff')&&events.some(e=>e.type==='fulltime')&&[m.home,m.away].every((team,i)=>Number.isFinite(m.score?.[i])&&events.filter(e=>e.type==='goal'&&e.team===team).length===m.score[i]);
 if(!m.reportIncomplete&&complete&&!changed&&Array.isArray(final)&&final.length===11&&!rated.some(r=>r.starter===false&&final.includes(r.player)))return final;
 return null;
}
function reportBench(m,uid){
 const original=m.starting_bench?.[uid];
 if(Array.isArray(original))return {players:original,complete:!m.reportIncomplete};
 return {players:(m.ratings?.[uid]||[]).filter(r=>r.starter===false).map(r=>r.player),complete:false};
}
function reportPlayerEvents(m,uid,pid){
 const out=[],events=m.events||[];
 events.forEach((e,i)=>{
  if(e.team!==uid)return;
  if(e.type==='goal'){
   const detail=m.liveIncidentSnapshot?{assist:e.assist,penalty:e.set_piece==='penalty'}:postGoalInfo(events,i,uid);
   if(e.player===pid)out.push({kind:'goal',label:detail.penalty?'Penalty goal':'Goal',minute:reportMinute(e)});
   if(detail.assist===pid)out.push({kind:'assist',label:'Assist',minute:reportMinute(e)});
  }else if(e.player===pid&&e.type==='save'&&(e.penalty_save===true||(!m.liveIncidentSnapshot&&m.engine_version?.startsWith('spatial-')&&events[i-1]?.type==='shot'&&events[i-1].set_piece==='penalty'&&events[i-1].outcome==='saved'&&events[i-1].team!==uid&&events[i-1].minute===e.minute)))out.push({kind:'penalty_save',label:'Penalty saved',minute:reportMinute(e)});
  else if(e.player===pid&&e.set_piece==='penalty'&&((e.type==='shot'&&['off_target','out','saved','blocked'].includes(e.outcome))||(['save','catch'].includes(e.type)&&!e.outcome)))out.push({kind:'missed_penalty',label:'Missed penalty',minute:reportMinute(e)});
  else if(e.player===pid&&['yellow_card','red_card'].includes(e.type))out.push({kind:e.type,label:e.type==='yellow_card'?'Yellow card':'Red card',minute:reportMinute(e)});
  else if(e.type==='substitution'){
   if(Array.isArray(e.players_in)?e.players_in.includes(pid):e.player===pid)out.push({kind:'sub_in',label:'Substituted on',minute:reportMinute(e)});
   if(Array.isArray(e.players_out)&&e.players_out.includes(pid))out.push({kind:'sub_out',label:'Substituted off',minute:reportMinute(e)});
  }
 });
 // Older spatial reports may have only a reliable aggregate, without minutes.
 const saved=Number(reportRating(m,uid,pid)?.events?.penalties_saved);
 if(Number.isSafeInteger(saved)&&saved>0){for(let n=out.filter(e=>e.kind==='penalty_save').length;n<saved;n++)out.push({kind:'penalty_save',label:'Penalty saved',minute:''})}
 const count=Number(reportRating(m,uid,pid)?.events?.missed_penalties);
 if(Number.isSafeInteger(count)&&count>0){for(let n=out.filter(e=>e.kind==='missed_penalty').length;n<count;n++)out.push({kind:'missed_penalty',label:'Missed penalty',minute:''})}
 return out;
}
function reportEventIcon(item){
 const title=`${item.label}${item.minute?' · '+item.minute:''}`;
 const graphic=item.kind==='assist'?assistBoot():item.kind==='goal'?'<img class="report-ball" src="/assets/icons/soccer-ball-77569.svg" alt="">':item.kind==='penalty_save'?'<img class="report-save-glove" src="/assets/icons/penalty-save.svg" alt="">':item.kind==='missed_penalty'?'<img class="report-missed-ball" src="/assets/icons/missed-penalty.svg?v=goalpost-1" alt="">':item.kind==='yellow_card'||item.kind==='red_card'?`<span class="report-card-icon ${item.kind==='red_card'?'red':'yellow'}" aria-hidden="true"></span>`:`<span class="report-sub-arrow ${item.kind==='sub_out'?'off':'on'}" aria-hidden="true">${item.kind==='sub_out'?'↗':'↙'}</span>`;
 return `<span class="report-event-icon ${esc(item.kind)}" role="img" aria-label="${esc(title)}" title="${esc(title)}">${graphic}${item.kind.startsWith('sub_')&&item.minute?`<b>${esc(item.minute)}</b>`:''}</span>`;
}
function reportRating(m,uid,pid){return (m.ratings?.[uid]||[]).find(r=>r.player===pid)}
function reportRatingBadge(row,label='Rating',detail=''){
 const n=row?.rating!=null&&Number.isFinite(Number(row.rating))?Number(row.rating):null;
 return `<span class="post-rating ${n===null?'unavailable':n>=8?'excellent':n<6?'low':''}" aria-label="${esc(n===null?`${label} unavailable`:`${label} ${n.toFixed(1)}${detail}`)}">${n===null?'—':n.toFixed(1)}</span>`;
}
// Shorten only the pitch label; accessible names and player details stay complete.
function reportPitchName(value){const words=String(value||'').trim().split(/\s+/);return words[words.length-1]||'—'}
function reportPlayerButton(m,uid,pid,position='',pitch=false){
 const p=player(pid),row=reportRating(m,uid,pid),events=reportPlayerEvents(m,uid,pid),preview=!!m.preview;
 const description=[p.name,position,!preview?(row?.rating!=null&&Number.isFinite(Number(row.rating))?`rating ${Number(row.rating).toFixed(1)}`:'rating unavailable'):null,...events.map(x=>`${x.label}${x.minute?' '+x.minute:''}`)].filter(Boolean).join(', ');
 const goals=events.filter(e=>e.kind==='goal').map(reportEventIcon).join(''),assists=events.filter(e=>e.kind==='assist').map(reportEventIcon).join(''),misses=events.filter(e=>e.kind==='missed_penalty').map(reportEventIcon).join(''),saves=events.filter(e=>e.kind==='penalty_save').map(reportEventIcon).join('');
 const others=events.filter(e=>e.kind!=='goal'&&e.kind!=='assist'&&e.kind!=='missed_penalty'&&e.kind!=='penalty_save').map(reportEventIcon).join('');
 const faceEvents=`${goals?`<span class="report-face-events goals" aria-hidden="true">${goals}</span>`:''}${assists?`<span class="report-face-events assists" aria-hidden="true">${assists}</span>`:''}${misses?`<span class="report-face-events misses" aria-hidden="true">${misses}</span>`:''}${saves?`<span class="report-face-events saves" aria-hidden="true">${saves}</span>`:''}`;
 if(pitch){
  return `<button class="report-pitch-player" data-post-player="${esc(pid)}" data-post-player-team="${esc(uid)}" aria-label="${esc(description)}" title="${esc(description)}"><span class="report-pitch-avatar">${img(p.face,'report-player-face',p.face_fallback)}${preview?'':reportRatingBadge(row)}${faceEvents}</span><span class="report-pitch-name">${esc(reportPitchName(p.name))}</span>${others?`<span class="report-player-icons" aria-hidden="true">${others}</span>`:''}</button>`;
 }
 return `<button class="post-player report-roster-player" data-post-player="${esc(pid)}" data-post-player-team="${esc(uid)}" aria-label="${esc(description)}"><span class="report-roster-avatar">${img(p.face,'post-player-face',p.face_fallback)}${faceEvents}</span><span class="report-roster-copy"><strong>${esc(p.name)}</strong><small>${esc(position||p.position||'Player')}</small></span><span class="report-roster-icons" aria-hidden="true">${others}</span>${preview?'':reportRatingBadge(row)}</button>`;
}
function reportFormationSlots(m,uid){
 if(typeof formationSlots!=='function')return [];
 const slots=formationSlots(m.formations?.[uid]);return slots.length===11?slots:[];
}
function reportParticipants(m){
 const result=[];
 for(const uid of [m.home,m.away]){
  const starters=reportStartingXI(m,uid)||(m.ratings?.[uid]||[]).filter(r=>r.starter===true).map(r=>r.player);
  const ids=[...starters,...(m.lineups?.[uid]||[]),...reportBench(m,uid).players,...(m.ratings?.[uid]||[]).map(r=>r.player)];
  for(const pid of ids)if(pid&&!result.some(x=>x.uid===uid&&x.pid===pid))result.push({uid,pid});
 }
 return result;
}
function reportCoaches(m){
 return `<div class="report-coaches" aria-label="Team coaches"><div class="report-coach home">${img(`/api/managers/${encodeURIComponent(m.home)}/avatar`,'report-coach-avatar')}<div><small>${esc(name(m.home))}</small><strong>${esc(state?.managers?.[m.home]?.name||'Manager unavailable')}</strong></div></div><span class="report-coaches-title">COACHES</span><div class="report-coach away">${img(`/api/managers/${encodeURIComponent(m.away)}/avatar`,'report-coach-avatar')}<div><small>${esc(name(m.away))}</small><strong>${esc(state?.managers?.[m.away]?.name||'Manager unavailable')}</strong></div></div></div>`;
}
function reportTeamHeading(m,uid,side){
 const rows=(m.ratings?.[uid]||[]).filter(r=>r?.rating!=null&&String(r.rating).trim()!==''&&Number.isFinite(Number(r.rating)));
 const avg=rows.length?rows.reduce((sum,r)=>sum+Number(r.rating),0)/rows.length:null;
 const rating=m.preview?'':`<small class="report-team-average" title="Average of ${rows.length} recorded player rating${rows.length===1?'':'s'}, including substitutes">${reportRatingBadge({rating:avg},'Team average rating',` from ${rows.length} recorded player rating${rows.length===1?'':'s'}`)}</small>`;
 return `<div class="report-pitch-team ${side}"><img src="${esc(clubLogo(name(uid)))}" alt="" onerror="this.style.display='none'"><div><strong>${esc(name(uid))}</strong><small>${esc(m.formations?.[uid]||'Formation unavailable')}</small>${rating}</div></div>`;
}
function reportLineups(m){
 const home=reportStartingXI(m,m.home),away=reportStartingXI(m,m.away),hSlots=reportFormationSlots(m,m.home),aSlots=reportFormationSlots(m,m.away);
 const valid=ids=>Array.isArray(ids)&&ids.length===11&&ids.every(Boolean)&&new Set(ids).size===11;
 // Never place a final XI on a starting-lineup pitch. Older reports often
 // lack substitution pairings and positional swaps, so positions cannot be recovered.
 const pitchHome=valid(home)&&hSlots.length===11?home:null,pitchAway=valid(away)&&aSlots.length===11?away:null;
 const full=pitchHome||pitchAway;
 let starters;
 if(full){
  const markers=[...[[m.home,pitchHome,hSlots,false],[m.away,pitchAway,aSlots,true]].filter(([,players])=>players).flatMap(([uid,players,slots,reverse])=>players.map((pid,i)=>{
   const slot=slots[i],rows=[...new Set(slots.map(s=>s.y))];const x=.065+.37*rows.indexOf(slot.y)/Math.max(1,rows.length-1),y=.08+slot.x*.84;
   const desktopX=reverse?1-x:x,desktopY=reverse?1-y:y,phoneX=reverse ? .05+slot.x*.90 : 1-(.05+slot.x*.90);
   return `<div class="report-pitch-position" style="left:${(desktopX*100).toFixed(2)}%;top:${(desktopY*100).toFixed(2)}%;--phone-x:${(phoneX*100).toFixed(2)}%;--phone-y:${(desktopX*100).toFixed(2)}%">${reportPlayerButton(m,uid,pid,slot.pos,true)}</div>`;
  }))].join('');
  const label=m.preview?'CURRENT SAVED LINEUPS':'STARTING LINEUPS';
  const missing=[!pitchHome?name(m.home):null,!pitchAway?name(m.away):null].filter(Boolean);
  const explanation=missing.length?`Starting positions unavailable for ${missing.join(' and ')}; only known lineups are shown.`:m.preview?'Current saved lineups can change before kick-off.':'Starting formations.';
  starters=`<div class="report-pitch-head">${reportTeamHeading(m,m.home,'home')}<b>${label}</b>${reportTeamHeading(m,m.away,'away')}</div><div class="report-pitch-scroll" tabindex="0" role="region" aria-label="${label}"><div class="report-pitch"><div class="report-pitch-line center"></div><div class="report-pitch-circle"></div><div class="report-pitch-box left"></div><div class="report-pitch-box right"></div>${markers}</div></div><p class="report-pitch-hint">${esc(explanation)}</p>${(!pitchHome||!pitchAway)?`<div class="report-roster-columns">${[!pitchHome?m.home:null,!pitchAway?m.away:null].filter(Boolean).map(uid=>{const ids=reportStartingXI(m,uid)||(m.preview?(m.lineups?.[uid]||[]).filter(Boolean):(m.ratings?.[uid]||[]).filter(r=>r.starter===true).map(r=>r.player));return `<section><h4>${esc(name(uid))} · ${m.preview?'SAVED LINEUP':'STARTERS'}</h4>${ids.length?ids.map(pid=>reportPlayerButton(m,uid,pid,m.preview?'Saved lineup':'Starter')).join(''):'<p class="post-unavailable">Starting players were not recorded.</p>'}</section>`}).join('')}</div>`:''}`;
 }else{
  starters=`<p class="post-unavailable report-legacy-note">${m.preview?'These saved lineups are incomplete or their formations are unavailable.':'Pitch positions are unavailable for this report.'} Showing recorded players without guessing their positions.</p><div class="report-roster-columns">${[m.home,m.away].map(uid=>{
   const ids=reportStartingXI(m,uid)||(m.preview?(m.lineups?.[uid]||[]).filter(Boolean):(m.ratings?.[uid]||[]).filter(r=>r.starter===true).map(r=>r.player));
   return `<section><h4>${esc(name(uid))} · ${m.preview?'SAVED LINEUP':'STARTERS'}</h4>${ids.length?ids.map(pid=>reportPlayerButton(m,uid,pid,m.preview?'Saved lineup':'Starter')).join(''):'<p class="post-unavailable">Starting players were not recorded.</p>'}</section>`;
  }).join('')}</div>`;
 }
 const teams=[m.home,m.away];
 const unknown=[m.home,m.away].map(uid=>({uid,rows:(m.ratings?.[uid]||[]).filter(r=>r.starter!==true&&r.starter!==false)})).filter(x=>x.rows.length);
 const other=unknown.length?`<div class="report-subs-head"><h3>OTHER RECORDED PLAYERS</h3><span>Starting status unavailable</span></div><div class="report-roster-columns">${unknown.map(({uid,rows})=>`<section><h4>${esc(name(uid))}</h4>${rows.map(r=>reportPlayerButton(m,uid,r.player,'Appearance')).join('')}</section>`).join('')}</div>`:'';
 const subs=`<div class="report-subs-head"><h3>SUBSTITUTES</h3><span>${m.preview?'Current saved squad':'Recorded matchday bench'}</span></div><div class="report-roster-columns">${teams.map(uid=>{
  const bench=reportBench(m,uid);return `<section><h4>${esc(name(uid))}</h4>${bench.players.length?bench.players.map(pid=>{
   const row=reportRating(m,uid,pid);return reportPlayerButton(m,uid,pid,m.preview?'Squad':row?'Substitute':bench.complete?'Unused':'Appearance unavailable');
  }).join(''):`<p class="post-unavailable">${bench.complete?'No substitutes recorded.':'Bench details unavailable in this older report.'}</p>`}${!bench.complete?'<p class="post-unavailable">Only recorded substitute appearances are shown; the full bench or substitution times may be unavailable.</p>':''}</section>`;
 }).join('')}</div>`;
 return `<section class="report-lineups"><div class="report-section-title"><div><span>${m.preview?'PRE-MATCH':'THE MATCHDAY XI'}</span><h3>LINEUPS</h3></div></div>${starters}${reportCoaches(m)}${subs}${other}${m.preview?'':`<p class="post-rating-note">Ratings are game estimates based on recorded events.${m.rating_model===3?' Participants on the winning team receive a small result bonus.':''} Substitution times and incidents are shown only when recorded.</p>`}</section>`;
}
function reportStats(m){
 const h=m.stats?.[m.home]||{},a=m.stats?.[m.away]||{};
 const value=(s,k,decimals=0)=>s[k]!=null&&Number.isFinite(Number(s[k]))?Number(s[k]).toFixed(decimals):'—';
 const total=Number(h.possession_ticks)+Number(a.possession_ticks);
 const possession=h.possession_ticks!=null&&a.possession_ticks!=null&&total>0?Math.round(Number(h.possession_ticks)*100/total):null;
 const pass=s=>s.completed_passes!=null&&s.passes!=null?`${value(s,'completed_passes')} / ${value(s,'passes')}`:'—';
 const rows=[['Possession',possession===null?'—':`${possession}%`,possession===null?'—':`${100-possession}%`],...[
  ['Shots','shots'],['On target','on_target'],['xG','xg',2],['xA','xa',2],['Tackles','tackles'],['Fouls','fouls'],['Offsides','offsides'],['Yellow cards','yellow_cards'],['Red cards','red_cards'],['Saves','saves'],['Corners','corners'],['Throw-ins','throw_ins']
 ].map(([label,key,precision])=>[label,value(h,key,precision),value(a,key,precision)])];
 rows.splice(5,0,['Passes completed',pass(h),pass(a)]);
 return `<div class="match-stats"><div class="report-stat-teams"><b>${esc(name(m.home))}</b><b>${esc(name(m.away))}</b></div>${rows.map(([label,x,y])=>`<div class="match-stat"><b>${esc(x)}</b><span>${label}</span><b>${esc(y)}</b></div>`).join('')}<p class="hint">Only recorded team statistics are shown. Possession measures time on the ball; xG and xA are game estimates, not real-world statistics. A dash means the statistic was unavailable.</p></div>`;
}
function reportSection(m,section){
 if(section==='stats')return `<section class="report-team-stats"><div class="report-section-title"><div><span>THE NUMBERS</span><h3>MATCH STATS</h3></div></div>${reportStats(m)}</section>`;
 if(section==='commentary')return `<section class="report-commentary"><div class="report-section-title"><div><span>THE MATCH</span><h3>COMMENTARY</h3></div><small>Recorded events</small></div><div class="report-commentary-list" tabindex="0" role="region" aria-label="Match commentary events">${(m.events||[]).map(e=>`<div class="post-timeline-event"><b>${esc(reportMinute(e))}</b><span>${esc(e.text||e.type||'Match event')}</span></div>`).join('')||'<p class="post-unavailable">No commentary events were recorded.</p>'}</div></section>`;
 return reportLineups(m);
}
function drawPostMatch(){
 if(!postMatch)return;
 const m=postMatch,el=document.querySelector('#fulltime-notice'),[home,away]=m.score,preview=postMatchMode==='preview',closable=postMatchMode!=='live';
 const fixture=state.fixtures.find(f=>f.id===m.fixture_id),winner=fixture?.winner||(home>away?m.home:away>home?m.away:null);
 const result=preview?'MATCH PREVIEW':winner?(home===away?(m.shootout?`${name(winner)} WIN ON PENALTIES`:`${name(winner)} ADVANCE · LEGACY RESULT`):`${name(winner)} WIN${m.extra_time?' AFTER EXTRA TIME':''}`):'MATCH DRAWN';
 const pens=Array.isArray(m.shootout?.score)&&m.shootout.score.length===2&&m.shootout.score.every(n=>Number.isInteger(n)&&n>=0)?m.shootout.score:null;
 const sections=[['lineups','LINEUPS'],['stats','STATS'],['commentary','COMMENTARY']];
 const busy=state.match&&['live','paused'].includes(state.match.status);
 const previewControls=preview&&me.is_admin?`<div class="preview-actions" aria-label="Start match"><button class="btn primary" data-preview-play="${esc(m.fixture_id)}" ${busy?'disabled':''}>PLAY <span aria-hidden="true">→</span></button><button class="btn quick-sim-button" data-preview-sim="fulltime" ${busy?'disabled':''}>SIM TO END</button><button class="btn" data-preview-sim="goal" ${busy?'disabled':''}>SIM TO GOAL</button><button class="btn" data-preview-sim="halftime" ${busy?'disabled':''}>SIM TO HALF-TIME</button>${busy?'<small>Finish the current match before starting another.</small>':''}</div>`:'';
 el.innerHTML=`<div class="post-match-card" tabindex="-1" role="dialog" aria-modal="true" aria-labelledby="post-match-heading"><header class="post-head"><div><div class="post-kicker">MATCHDAY / ${preview?'UPCOMING':'FULL TIME'}</div><h2 id="post-match-heading">${esc(result)}</h2></div>${closable?'<button type="button" class="report-close" data-report-close aria-label="Close and return to fixtures">×</button>':'<span class="post-final">FINAL RESULT</span>'}</header><section class="post-score"><div class="post-club"><img src="${esc(clubLogo(name(m.home)))}" alt="" onerror="this.style.display='none'"><strong>${esc(name(m.home))}</strong></div><div class="post-score-stack"><div class="post-score-number">${preview?'VS':`${esc(home)} <span>–</span> ${esc(away)}`}</div>${!preview&&pens?`<div class="post-penalty-score" aria-label="Penalty shootout ${pens[0]} to ${pens[1]}">Pen: ${pens[0]} – ${pens[1]}</div>`:''}</div><div class="post-club away"><img src="${esc(clubLogo(name(m.away)))}" alt="" onerror="this.style.display='none'"><strong>${esc(name(m.away))}</strong></div></section>${preview?previewControls+'<p class="report-preview-note">Current saved lineups · subject to change before kick-off</p>':postMatchScoreDetails(m)}${m.reportIncomplete?'<p class="post-warning">Full event details could not be loaded. Some events or lineup details may be missing.</p>':''}${preview?'':`<div class="report-tabs" role="tablist" aria-label="Match report sections">${sections.map(([id,label])=>`<button type="button" role="tab" id="report-tab-${id}" data-report-section="${id}" aria-selected="${id===postMatchSection}" aria-controls="report-section" tabindex="${id===postMatchSection?'0':'-1'}">${label}</button>`).join('')}</div>`}<div id="report-section" ${preview?'':'role="tabpanel" aria-labelledby="report-tab-'+postMatchSection+'"'}>${reportSection(m,postMatchSection)}</div>${closable?'':`<footer class="post-actions"><span>Result saved · Review any time from Fixtures</span><button class="btn primary" id="post-match-next">NEXT MATCH →</button></footer>`}</div>`;
 el.classList.add('visible');
}
function switchPostMatchSection(section){
 if(!postMatch||!['lineups','stats','commentary'].includes(section)||section===postMatchSection)return;
 const card=document.querySelector('.post-match-card'),top=card.scrollTop,body=card.querySelector('#report-section');
 postMatchSection=section;body.innerHTML=reportSection(postMatch,section);body.setAttribute('aria-labelledby',`report-tab-${section}`);
 card.querySelectorAll('[data-report-section]').forEach(btn=>{const selected=btn.dataset.reportSection===section;btn.setAttribute('aria-selected',String(selected));btn.tabIndex=selected?0:-1});
 card.querySelector(`[data-report-section="${section}"]`)?.focus({preventScroll:true});card.scrollTop=top;
}
function showPostMatchPlayer(uid,pid,origin=null){
 if(!postMatch)return;const people=reportParticipants(postMatch),index=people.findIndex(x=>x.uid===uid&&x.pid===pid);if(index<0)return;
 if(!postMatchPlayer)postPlayerOrigin=origin||document.activeElement;
 postMatchPlayer={uid,pid};const p=player(pid),row=reportRating(postMatch,uid,pid),overlay=document.querySelector('#fulltime-notice');
 let popup=overlay.querySelector('.report-player-overlay');if(!popup){popup=document.createElement('div');popup.className='report-player-overlay';popup.dataset.playerOverlay='';overlay.appendChild(popup)}
 popup.innerHTML=`<div class="report-player-dialog" role="dialog" aria-modal="true" aria-labelledby="report-player-title"><header class="report-player-head"><button class="report-player-nav" data-post-player-nav="prev" aria-label="Previous player" ${index===0?'disabled':''}>‹</button><div>${img(p.face,'report-player-large',p.face_fallback)}${reportRatingBadge(row)}<h3 id="report-player-title">${esc(p.name)}</h3><span>${esc(name(uid))} · ${esc(p.position||'Player')}</span></div><button class="report-player-nav" data-post-player-nav="next" aria-label="Next player" ${index===people.length-1?'disabled':''}>›</button></header><div class="report-player-details" tabindex="0" role="region" aria-label="Player match statistics">${postMatch.preview?'<p class="post-unavailable">Match statistics will be available after the match.</p>':playerMatchBreakdown(row,postMatch.performance_model,null,false,p.position==='GK')}</div><footer class="report-player-footer"><span>Recorded match statistics</span><button class="btn primary" data-post-player-done>DONE</button></footer></div>`;
 popup.querySelector('[data-post-player-done]').focus({preventScroll:true});
}
function closePostMatchPlayer(){
 const popup=document.querySelector('.report-player-overlay');if(!popup)return;
 popup.remove();postMatchPlayer=null;
 if(postPlayerOrigin?.isConnected)postPlayerOrigin.focus({preventScroll:true});else document.querySelector('.post-match-card')?.focus({preventScroll:true});
 postPlayerOrigin=null;
}

async function showFullTime(match,complete=false,mode='live',origin=null){
 const token=++postMatchToken;let report=match;
 if(!complete){try{report=await api('/api/matches/'+encodeURIComponent(match.fixture_id))}catch(e){report={...match,reportIncomplete:true}}}
 const ids=[...(report.shootout?.kicks||[]).map(k=>k.player),...(report.events||[]).flatMap(e=>[e.player,e.assist,...(e.players_in||[]),...(e.players_out||[])]),...Object.values(report.ratings||{}).flatMap(rows=>rows.map(r=>r.player)),...Object.values(report.starting_lineups||{}).flat(),...Object.values(report.starting_bench||{}).flat(),...Object.values(report.lineups||{}).flat()];
 await loadPlayers(ids);if(token!==postMatchToken)return;
 postMatch=report;postMatchMode=mode;postMatchReturn=origin?{element:origin,kind:mode==='preview'?'lineup':'report',id:match.fixture_id,scrollY:window.scrollY}:null;postMatchPlayer=null;postPlayerOrigin=null;postMatchSection='lineups';fulltimeMatchId=report.id;
 if(mode==='live')try{sessionStorage.setItem(postMatchStorageKey,report.fixture_id)}catch(e){}
 drawPostMatch();quickSimPending=null;quickResultLoading=null;document.body.classList.add('post-match-open');document.querySelector('#fulltime-notice').scrollTop=0;document.querySelector('.post-match-card')?.focus({preventScroll:true});
}
async function showFixtureLineup(fixture,origin){
 const teams=[fixture.home,fixture.away],lineups={},bench={},formations={};
 for(const uid of teams){const manager=state.managers[uid]||{},xi=(manager.lineup||[]).slice();lineups[uid]=xi;bench[uid]=(manager.players||[]).filter(id=>!xi.includes(id));formations[uid]=manager.formation}
 await showFullTime({id:'preview-'+fixture.id,fixture_id:fixture.id,home:fixture.home,away:fixture.away,score:[0,0],preview:true,starting_lineups:lineups,lineups,starting_bench:bench,formations,events:[],ratings:{},stats:{}},true,'preview',origin);
}
function closeFullTime(goFixtures=true){
 const mode=postMatchMode,origin=postMatchReturn;
 ++postMatchToken;clearTimeout(fulltimeDelayTimer);document.querySelector('#fulltime-notice').classList.remove('visible');document.body.classList.remove('post-match-open');
 postMatch=null;postMatchPlayer=null;postPlayerOrigin=null;postMatchSection='lineups';postMatchMode='live';postMatchReturn=null;document.querySelector('.report-player-overlay')?.remove();fulltimeMatchId=null;try{sessionStorage.removeItem(postMatchStorageKey)}catch(e){}
 if(mode!=='live'){
  const target=origin?.element?.isConnected?origin.element:[...document.querySelectorAll('[data-fixture],[data-report]')].find(el=>(el.dataset.fixture||el.dataset.report)===origin?.id);
  target?.focus({preventScroll:true});if(origin&&window.scrollY!==origin.scrollY)window.scrollTo({left:window.scrollX,top:origin.scrollY,behavior:'instant'});return;
 }
 if(goFixtures){page='fixtures';selectedRound=null;manualRoundSelection=false;render();window.scrollTo(0,0);app.focus()}
}
document.addEventListener('keydown',e=>{
 if(!postMatch)return;
 if(e.key==='Escape'&&postMatchPlayer){e.preventDefault();closePostMatchPlayer();return}
 if(e.key==='Escape'&&postMatchMode!=='live'){e.preventDefault();closeFullTime(false);return}
 if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
  const tab=document.activeElement?.closest('[data-report-section]');
  if(tab&&!postMatchPlayer){const names=['lineups','stats','commentary'],index=names.indexOf(tab.dataset.reportSection);e.preventDefault();switchPostMatchSection(names[(index+(e.key==='ArrowRight'?1:2))%3]);return}
 }
 if(e.key!=='Tab')return;
 const root=postMatchPlayer?document.querySelector('.report-player-dialog'):document.querySelector('.post-match-card');
 const controls=[...root.querySelectorAll('button:not([disabled]), input:not([disabled]), a[href], [tabindex="0"]')].filter(el=>!el.hasAttribute('data-report-section')||el.getAttribute('aria-selected')==='true');
 const i=controls.indexOf(document.activeElement);if(e.shiftKey&&i<=0){e.preventDefault();controls.at(-1)?.focus()}else if(!e.shiftKey&&(i===controls.length-1||i<0)){e.preventDefault();controls[0]?.focus()}
});

function showFillPreview(){
  fillReturnFocus=document.activeElement;
  const el=document.querySelector('#fill-dialog'), count=fillPreview.plan.reduce((n,x)=>n+x.players.length,0);
  el.innerHTML=`<div class="fill-modal" role="dialog" aria-modal="true" aria-labelledby="fill-heading"><div class="fill-head"><div><div class="eyebrow">ORGANIZER REVIEW</div><h2 id="fill-heading">SQUAD FILL PREVIEW</h2></div><button class="sale-close" id="fill-close" aria-label="Close preview">×</button></div><p class="hint">${count} players · 25M each · rated 70 or below. Review the exact assignments before confirming. A changed event requires a fresh preview.</p><div class="fill-items">${fillPreview.plan.map(item=>`<section><h3>${esc(name(item.manager_id))} <span>${item.players.length} players · ${M(item.cost)}</span></h3><div>${item.players.map(pid=>{const p=player(pid);return `<span>${esc(p.name)} <small>${esc(p.position)} · ${esc(p.ovr)}</small></span>`}).join('')}</div></section>`).join('')}</div><div class="fill-actions"><button class="btn" data-fill-close>CANCEL</button><button class="btn primary" id="fill-confirm">CONFIRM SQUAD FILL</button></div></div>`;
  el.classList.add('visible');el.querySelector('#fill-close').focus();
}
function closeFillPreview(){document.querySelector('#fill-dialog').classList.remove('visible');fillPreview=null;fillReturnFocus?.focus()}
document.addEventListener('keydown',e=>{const modal=document.querySelector('#fill-dialog');if(e.key==='Escape'){if(matchDraft)closeMatchEditor();else if(modal.classList.contains('visible'))closeFillPreview();else document.querySelector('#sale-notice').classList.remove('visible');return}if(e.key==='Tab'&&modal.classList.contains('visible')){const controls=[...modal.querySelectorAll('button:not([disabled]), input:not([disabled])')];const i=controls.indexOf(document.activeElement);if(e.shiftKey&&i<=0){e.preventDefault();controls.at(-1).focus()}else if(!e.shiftKey&&i===controls.length-1){e.preventDefault();controls[0].focus()}}});

async function sendPresenceHeartbeat(socket){
 if(!socket||socket.readyState!==WebSocket.OPEN||presenceHeartbeatSocket===socket)return;
 presenceHeartbeatSocket=socket;const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),10000);
 try{
  const current=await api('/api/presence/heartbeat',{signal:controller.signal});
  if(socket!==ws||socket.readyState!==WebSocket.OPEN)return;
  if((current.user_id||null)!==(me.user?.id||null)||(current.csrf||null)!==(me.csrf||null)){location.reload();return}
  socket.send(JSON.stringify({type:'presence-v1',ticket:current.ticket}));
 }catch(e){if(socket===ws&&socket.readyState===WebSocket.OPEN)socket.send('ping')}
 finally{clearTimeout(timeout);if(presenceHeartbeatSocket===socket)presenceHeartbeatSocket=null}
}
function connect(){clearTimeout(retry);const scheme=location.protocol==='https:'?'wss':'ws';ws=new WebSocket(`${scheme}://${location.host}/ws${roomCode?'?room='+encodeURIComponent(roomCode):''}`);ws.onopen=()=>{document.querySelector('#connection').textContent='LIVE CONNECTION';document.querySelector('#connection-dot').classList.add('online');ws.send('presence-v1');void sendPresenceHeartbeat(ws);syncFloatingAuction()};ws.onmessage=e=>{try{const data=JSON.parse(e.data);if(data.type==='presence'){onlineManagers=Array.isArray(data.online)?[...new Set(data.online.filter(id=>typeof id==='string'))]:[];patchAuctionPresence();return}receive(data)}catch(err){console.error(err)}};ws.onclose=()=>{document.querySelector('#connection').textContent='RECONNECTING';document.querySelector('#connection-dot').classList.remove('online');onlineManagers=null;patchAuctionPresence();syncFloatingAuction();retry=setTimeout(connect,2000)};ws.onerror=()=>ws.close()}
setInterval(()=>{void sendPresenceHeartbeat(ws)},25000);
setInterval(()=>{let n=document.querySelector('#next-countdown');if(n&&state?.next_at)n.textContent=Math.max(0,Math.ceil(state.next_at-(Date.now()/1000+(state.server_time-state.receivedAt||0))))+'s';let el=document.querySelector('#countdown');if(el&&state?.lot&&['live','paused'].includes(state.lot.status)){let l=state.lot;let t=l.status==='paused'?l.remaining:l.deadline?l.deadline-(Date.now()/1000+(state.server_time-state.receivedAt||0)):0;el.textContent=Math.max(0,Math.ceil(t))+'s'}updateFloatingTimer()},250);
function title(kicker,heading,sub,right=''){return `<div class="page-top"><div><div class="eyebrow">${kicker}</div><h1>${heading}</h1><p>${sub}</p></div>${right}</div>`}
function playerRow(pid,extra=''){const p=player(pid);return `<div class="row">${img(p.face,'avatar',p.face_fallback)}<div class="row-main"><strong>${esc(p.name)}</strong><small>${esc(p.position)} · ${esc(p.country||'')}</small></div>${extra||`<span class="amount">${esc(p.ovr)}</span>`}</div>`}
// A separate, non-modal auction surface. Its input and focus survive live
// snapshots; the backend remains the authority for every bid and deadline.
function floatingOnline(){return !!(ws&&ws.readyState===WebSocket.OPEN)}
function floatingDismissedLot(){try{return sessionStorage.getItem('floating-auction-dismissed')||floatingDismissed}catch(e){return floatingDismissed}}
function cancelFloatingDrag(){
 if(!floatingDrag)return;
 const {handle,pointer}=floatingDrag;floatingDrag=null;handle.classList.remove('dragging');
 if(handle.hasPointerCapture(pointer))handle.releasePointerCapture(pointer);
}
function clearFloatingAuction(){
 const el=floatingRoot;if(!el||!el.childElementCount)return;cancelFloatingDrag();
 const focused=el.contains(document.activeElement),dialog=el.closest('[role="dialog"]');
 el.replaceChildren();delete el.dataset.lot;
 if(focused){const target=dialog?.querySelector('button:not([disabled]), input:not([disabled]), [tabindex="0"]')||app;target.focus({preventScroll:true})}
}
function dismissFloatingAuction(){
 const lot=state?.lot;if(!lot)return;floatingDismissed=lot.id;
 try{sessionStorage.setItem('floating-auction-dismissed',lot.id)}catch(e){}
 clearFloatingAuction();
}
function updateFloatingTimer(){
 const el=floatingRoot?.querySelector('[data-floating-timer]'),lot=state?.lot;if(!el||!lot)return;
 const offset=(state.server_time-state.receivedAt)||0;
 const t=lot.status==='paused'?lot.remaining:lot.deadline?lot.deadline-(Date.now()/1000+offset):0;
 el.textContent=Math.max(0,Math.ceil(Number(t)||0))+'s';
}
// Keep the non-modal card reachable inside an active modal's focus boundary.
// The same element is moved, not recreated, so an entered bid survives.
function placeFloatingAuction(){
 if(!floatingRoot)return;
 const modal=page==='auction'?null:document.querySelector('#tactic-picker .tactic-picker-card')||
  document.querySelector('#fulltime-notice.visible .report-player-dialog')||
  document.querySelector('#match-editor.visible .match-modal')||
  document.querySelector('#fill-dialog.visible .fill-modal')||
  document.querySelector('#fulltime-notice.visible .post-match-card');
 const target=modal||document.body;if(floatingRoot.parentElement!==target){cancelFloatingDrag();target.appendChild(floatingRoot)}
}
new MutationObserver(()=>placeFloatingAuction()).observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['class']});
// The header is the drag handle; bid controls remain ordinary clickable controls.
function moveFloatingAuction(x,y){
 if(!floatingRoot||floatingRoot.hidden||!floatingRoot.childElementCount)return;
 const rect=floatingRoot.getBoundingClientRect(),margin=8;
 const topbar=document.querySelector('.topbar')?.getBoundingClientRect();
 const nav=document.querySelector('.mobile-nav'),navRect=nav?.getBoundingClientRect();
 const top=Math.max(margin,Math.min(innerHeight-margin,(topbar?.bottom||0)+margin));
 const bottom=navRect&&navRect.height?Math.min(innerHeight,navRect.top):innerHeight;
 const maxX=Math.max(margin,innerWidth-rect.width-margin),maxY=Math.max(top,bottom-rect.height-margin);
 floatingPosition={x:Math.max(margin,Math.min(maxX,x)),y:Math.max(top,Math.min(maxY,y))};
 floatingRoot.style.left=floatingPosition.x+'px';floatingRoot.style.top=floatingPosition.y+'px';floatingRoot.style.right='auto';
}
document.addEventListener('pointerdown',e=>{
 const handle=e.target.closest?.('[data-floating-drag]');
 if(!handle||e.button!==0||!e.isPrimary)return;
 const rect=floatingRoot.getBoundingClientRect();floatingDrag={pointer:e.pointerId,dx:e.clientX-rect.left,dy:e.clientY-rect.top,handle};
 handle.setPointerCapture(e.pointerId);handle.classList.add('dragging');e.preventDefault();
});
document.addEventListener('pointermove',e=>{if(floatingDrag?.pointer===e.pointerId){moveFloatingAuction(e.clientX-floatingDrag.dx,e.clientY-floatingDrag.dy);e.preventDefault()}});
function endFloatingDrag(e){if(floatingDrag?.pointer!==e.pointerId)return;floatingDrag.handle.classList.remove('dragging');floatingDrag=null}
document.addEventListener('pointerup',endFloatingDrag);document.addEventListener('pointercancel',endFloatingDrag);document.addEventListener('lostpointercapture',endFloatingDrag);
document.addEventListener('keydown',e=>{
 if(!e.target.matches?.('[data-floating-drag]'))return;
 const delta={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];if(!delta)return;
 const rect=floatingRoot.getBoundingClientRect(),step=e.shiftKey?40:10;moveFloatingAuction(rect.left+delta[0]*step,rect.top+delta[1]*step);e.preventDefault();
});
window.addEventListener('resize',()=>{if(floatingPosition&&!floatingRoot.hidden)moveFloatingAuction(floatingPosition.x,floatingPosition.y)});
function syncFloatingAuction(){
 const el=floatingRoot,lot=state?.lot;
 if(!el)return;placeFloatingAuction();
 const wasHidden=el.hidden;el.hidden=page==='auction';if(el.hidden&&!wasHidden)cancelFloatingDrag();
 if(wasHidden&&!el.hidden&&floatingPosition)requestAnimationFrame(()=>moveFloatingAuction(floatingPosition.x,floatingPosition.y));
 if(!lot||!['live','paused'].includes(lot.status)||floatingDismissedLot()===lot.id){
  clearFloatingAuction();return;
 }
 const p=player(lot.player_id),leader=lot.leader&&state.managers?.[lot.leader],manager=own(),live=lot.status==='live';
 if(el.dataset.lot!==lot.id){
  cancelFloatingDrag();el.dataset.lot=lot.id;
  el.innerHTML=`<section class="floating-auction-card" aria-label="Live auction"><div class="floating-auction-head"><button type="button" class="floating-auction-drag" data-floating-drag aria-label="Move auction card. Drag or use arrow keys" title="Drag to move · arrow keys to adjust"><span class="floating-auction-grip" aria-hidden="true">⠿</span><span class="floating-auction-kicker"><i></i><span data-floating-kicker>LIVE AUCTION</span></span></button><button type="button" class="floating-auction-close" data-floating-close aria-label="Close auction card for this player">×</button></div><div class="floating-auction-player"><span class="floating-auction-face">${img(p.face,'floating-auction-portrait',p.face_fallback)}</span><div class="floating-auction-identity"><strong data-floating-name></strong><span data-floating-player-meta></span></div><span class="floating-auction-rating" data-floating-ovr></span></div><div class="floating-auction-info"><div><span>CURRENT BID</span><strong data-floating-price aria-live="polite"></strong></div><div class="floating-auction-leader"><span>LEADING BIDDER</span><div class="floating-leader-line"><img data-floating-crest alt="" hidden><strong data-floating-leader aria-live="polite"></strong></div><small data-floating-club></small></div><div class="floating-auction-clock"><span data-floating-clock-label>TIME LEFT</span><strong data-floating-timer>—</strong></div></div><div class="floating-auction-quick"><button type="button" class="btn small" data-floating-quick="0"></button><button type="button" class="btn small" data-floating-quick="1"></button><button type="button" class="btn small" data-floating-quick="2"></button></div><form id="floating-bid-form" class="floating-auction-custom"><input class="input" type="number" min="25" step="1" name="amount" placeholder="Total bid (M)" aria-label="Custom bid in millions" required><button class="btn primary" type="submit">BID ↗</button></form><p class="floating-auction-hint" data-floating-hint></p></section>`;
 }
 const text=(sel,value)=>{const node=el.querySelector(sel);if(node&&node.textContent!==String(value))node.textContent=String(value)};
 text('[data-floating-name]',p.name);el.querySelector('[data-floating-name]').title=p.name;text('[data-floating-player-meta]',`${p.position||'—'} · ${p.era==='icon'?'ICON':p.country||'PLAYER'}`);text('[data-floating-ovr]',p.ovr??'—');
 const portrait=el.querySelector('.floating-auction-portrait');
 const faceKey=lot.player_id+':'+(p.face||'')+':'+(p.face_fallback||'');
 if(portrait&&portrait.dataset.faceKey!==faceKey){portrait.dataset.faceKey=faceKey;portrait.src=p.face||'/assets/silhouette.png';portrait.dataset.faceFallback=p.face_fallback||''}
 text('[data-floating-price]',M(lot.price));text('[data-floating-leader]',leader?.name||'No bids yet');text('[data-floating-club]',leader?(leader.club||'Awaiting club draw'):'Be the first to bid');el.querySelector('[data-floating-leader]').title=leader?.name||'No bids yet';el.querySelector('[data-floating-club]').title=leader?.club||'';
 const crest=el.querySelector('[data-floating-crest]'),crestUrl=leader?.club?clubLogo(leader.club):'';if(crest){if(crest.dataset.url!==crestUrl){crest.dataset.url=crestUrl;crest.hidden=!crestUrl;if(crestUrl)crest.src=crestUrl;crest.onerror=()=>{crest.hidden=true}}}
 text('[data-floating-clock-label]',live?'TIME LEFT':'PAUSED');updateFloatingTimer();
 const online=floatingOnline(),pending=floatingBidLot===lot.id,allowed=!!(online&&!pending&&live&&me.user&&manager?.club&&lot.leader!==me.user.id);
 const increments=lot.price>=80?[5,10,20]:[1,5,10],opening=!lot.leader;
 el.querySelector('.floating-auction-quick').classList.toggle('is-opening',opening);
 el.querySelectorAll('[data-floating-quick]').forEach((button,i)=>{const n=increments[i];button.hidden=opening&&i>0;button.textContent=opening&&i===0?`BID ${lot.price}M`:`+${n}M`;button.dataset.increment=n;button.disabled=!allowed;button.setAttribute('aria-label',opening&&i===0?`Bid ${lot.price} million`:`Bid ${n} million more`)});
 el.querySelectorAll('#floating-bid-form input,#floating-bid-form button').forEach(button=>button.disabled=!allowed);
 let hint=!online?'Reconnecting · bidding unavailable':pending?'Submitting bid…':!me.user?'Log in to bid':!manager?'Register to bid':!manager.club?'A club draw is required to bid':!live?'Auction paused':lot.leader===me.user.id?'You are the leading bidder':'Every accepted bid resets the clock';
 text('[data-floating-hint]',hint);text('[data-floating-kicker]',!online?'RECONNECTING':live?'LIVE AUCTION':'AUCTION PAUSED');el.querySelector('.floating-auction-kicker').classList.toggle('paused',!live||!online);
}
async function floatingBid(lotId,amount){
 const lot=state?.lot,manager=own();
 if(!lot||lot.id!==lotId||lot.status!=='live'||!floatingOnline()||!me.user||!manager?.club||lot.leader===me.user.id||floatingBidLot===lotId){alertUser('The auction changed. Check the current player before bidding.');syncFloatingAuction();return}
 floatingBidLot=lotId;syncFloatingAuction();
 try{
  const result=await action('bid',{amount,lot_id:lotId,key:crypto.randomUUID()});
  if(result){try{await receive(await api('/api/state'))}catch(e){alertUser('Bid submitted. Reconnecting to check the latest auction.')}}
 }finally{if(floatingBidLot===lotId)floatingBidLot=null;syncFloatingAuction()}
}
function auctionControls(){if(!me.is_admin)return '';const lot=state.lot,active=lot&&['live','paused'].includes(lot.status);const canPause=lot?.status==='live'||!!state.next_at,canResume=lot?.status==='paused'||(state.queue_paused&&(state.queue.length||state.settings?.auto_pool!==false))||(lot&&['sold','unsold'].includes(lot.status)&&!state.next_at&&state.settings?.auto_pool!==false);const icon=(path)=>`<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;const btn=(label,attrs,path,disabled=false)=>`<button class="auction-icon" ${attrs} title="${label}" aria-label="${label}" ${disabled?'disabled':''}>${icon(path)}</button>`;const last=state.sold.at(-1);return `<div class="auction-admin"><span class="auction-admin-label">AUCTION CONTROLS</span><div class="auction-icon-row">${btn('Pause auction','data-action="pause_auction"','<path d="M8 5v14M16 5v14"/>',!canPause)}${btn('Resume auction','data-action="resume_auction"','<path d="M8 5l11 7-11 7z"/>',!canResume)}${btn('Mark player unsold','data-action="unsold" data-confirm="Mark this player unsold?"','<path d="M5 5l14 14M19 5L5 19"/>',!active)}${btn('Start next queued player','data-action="queue_next"','<path d="M5 6l10 6-10 6zM19 6v12"/>',!state.queue.length||active)}${btn('Undo latest sale',`data-undo="${esc(last?.lot_id||'')}"`,'<path d="M9 14L4 9l5-5M4 9h10a6 6 0 010 12h-3"/>',!last)}${btn('Browse players to nominate','data-page="players"','<circle cx="11" cy="11" r="6"/><path d="M16 16l4 4"/>')}${btn('More event controls','data-page="admin"','<circle cx="12" cy="12" r="3"/><path d="M12 3v3m0 12v3M3 12h3m12 0h3M5.6 5.6l2.1 2.1m8.6 8.6l2.1 2.1m0-12.8l-2.1 2.1m-8.6 8.6l-2.1 2.1"/>')}</div></div>`}
function presenceManagerCard(m,example=false){
 const leader=!example&&state?.lot?.leader===m.id&&['live','paused'].includes(state.lot.status),club=m.club||'Awaiting club draw',isYou=!example&&m.id===me.user?.id;
 const demoInitials=m.name.match(/\d+$/)?.[0].slice(0,3)||m.name.split(/\s+/).filter(Boolean).slice(0,2).map(part=>Array.from(part)[0]).join('').toUpperCase();
 const portrait=me.demo?`<span class="presence-demo-initials" aria-hidden="true">${esc(demoInitials)}</span>`:img(`/api/managers/${encodeURIComponent(m.id)}/avatar`,'presence-photo');
 const status=example?'EXAMPLE':leader?`LEADING BID${isYou?' · YOU':''}`:isYou?'YOU':'';
 return `<button type="button" class="presence-card ${example?'is-example':''}" data-view-squad="${esc(m.id)}" aria-label="${esc(m.name)}, ${esc(club)}${example?', demo example':', online'}${leader?', leading bid':''}${isYou?', you':''}; view squad"><span class="presence-avatar">${portrait}${!example?'<i class="presence-avatar-online" aria-hidden="true"></i>':''}${m.club?`<img class="presence-crest" src="${esc(clubLogo(m.club))}" alt="" onerror="this.hidden=true">`:''}</span><span class="presence-card-copy"><strong title="${esc(m.name)}">${esc(m.name)}</strong><small title="${esc(club)}">${esc(club)}</small>${status?`<span class="presence-card-status">${status}</span>`:''}</span></button>`;
}
function auctionPresenceContent(){
 if(!state)return '';
 const managers=state.managers||{}, ids=(onlineManagers||[]).filter(id=>managers[id]);
 const ordered=ids.sort((a,b)=>a===me.user?.id?-1:b===me.user?.id?1:managers[a].name.localeCompare(managers[b].name));
 const examples=me.demo?Object.values(managers).filter(m=>!ids.includes(m.id)).slice(0,6):[];
 const count=onlineManagers===null?'Connecting':`${ids.length} online`;
 return `<div class="presence-heading"><div><h2>MANAGERS ONLINE</h2><p>Connected to the website · not necessarily bidding</p></div><span class="presence-count ${onlineManagers===null?'is-connecting':''}" aria-live="polite"><i aria-hidden="true"></i>${count}</span></div>${ordered.length?`<div class="presence-rail" role="region" aria-label="Online managers" tabindex="0">${ordered.map(id=>presenceManagerCard(managers[id])).join('')}</div>`:`<p class="presence-empty">${onlineManagers===null?'Connecting to the live room…':'No managers connected right now.'}</p>`}${me.demo&&examples.length?`<div class="presence-demo"><div class="presence-demo-head"><span><b>DEMO EXAMPLES</b><small>Not connected or included in the count</small></span><button type="button" data-presence-demo-toggle aria-expanded="${demoPresenceExamples}">${demoPresenceExamples?'Hide':'Show'} examples</button></div>${demoPresenceExamples?`<div class="presence-rail presence-example-rail" role="region" aria-label="Demo example manager cards" tabindex="0">${examples.map(m=>presenceManagerCard(m,true)).join('')}</div>`:''}</div>`:''}`;
}
function capturePresenceView(){
 const el=document.querySelector('#auction-presence');if(!el)return null;
 const rails=[...el.querySelectorAll('.presence-rail')],focus=el.contains(document.activeElement)?document.activeElement:null;
 const key=rail=>rail.classList.contains('presence-example-rail')?'examples':'online';
 return {scroll:Object.fromEntries(rails.map(x=>[key(x),x.scrollLeft])),focusedId:focus?.dataset?.viewSquad,example:focus?.classList.contains('is-example'),toggle:focus?.hasAttribute('data-presence-demo-toggle'),rail:rails.includes(focus)?key(focus):null};
}
function restorePresenceView(view){
 if(!view)return;const el=document.querySelector('#auction-presence');if(!el)return;
 const rails=[...el.querySelectorAll('.presence-rail')],key=rail=>rail.classList.contains('presence-example-rail')?'examples':'online';
 rails.forEach(x=>x.scrollLeft=view.scroll[key(x)]||0);
 let target=view.toggle?el.querySelector('[data-presence-demo-toggle]'):view.rail?rails.find(x=>key(x)===view.rail):null;
 if(view.focusedId)target=[...el.querySelectorAll('[data-view-squad]')].find(x=>x.dataset.viewSquad===view.focusedId&&x.classList.contains('is-example')===view.example);
 if(!target&&(view.focusedId||view.toggle||view.rail)){el.tabIndex=-1;target=el}
 target?.focus({preventScroll:true});
}
function patchAuctionPresence(){
 const el=document.querySelector('#auction-presence');if(!el)return;
 const view=capturePresenceView();el.innerHTML=auctionPresenceContent();restorePresenceView(view);
}
function auction(){let lot=auctionStageLot(state),p=lot?player(lot.player_id):null, m=own(), leader=lot?.leader?state.managers[lot.leader]:null, live=lot?.status==='live';let increments=lot?.price>=80?[5,10,20]:[1,5,10];let allow=!!(me.user&&m&&m.club&&live&&lot.leader!==me.user.id);
let body=p?`<div class="player-stage"><div class="player-info"><span class="position-chip">${esc(p.position)} &nbsp; / &nbsp; ${p.era==='icon'?'ICON':'PLAYER ON THE BLOCK'}</span><div class="player-name">${esc(p.name)}</div><div class="player-sub">${esc(p.country||'—')} <span>·</span> ${p.era==='icon'?'ICON':'AUCTION PLAYER'}</div><div class="rating"><strong>${esc(p.ovr)}</strong><span>OVERALL<br>RATING</span></div></div>${img(p.face,'face',p.face_fallback)}</div><div class="auction-bottom"><div class="bid-details"><div><div class="label">CURRENT BID</div><div class="money">${M(lot.price)}</div></div><div><div class="label">LEADING BIDDER</div><div class="leader-name">${leader&&leader.club?`<img class="leader-badge" src="${esc(clubLogo(leader.club))}" alt="" onerror="this.style.display='none'">`:''}${leader?esc(leader.name):'No bids yet'}<small>${leader?esc(leader.club||'Awaiting club draw'):'Be the first to bid'}</small></div></div><div><div class="label">${lot.status==='paused'?'PAUSED':live?'TIME LEFT':'RESULT'}</div><div class="timer" id="countdown">${lot.status==='live'||lot.status==='paused'?'—':esc(lot.status.toUpperCase())}</div></div></div><div class="bid-controls">${increments.map(n=>`<button class="btn" data-quick="${n}" ${allow?'':'disabled'}>+${n}M</button>`).join('')}<form id="bid-form" class="custom"><input class="input" type="number" min="25" step="1" name="amount" placeholder="Your total (M)" aria-label="Custom bid in millions" ${allow?'':'disabled'} required><button class="btn primary" ${allow?'':'disabled'}>PLACE BID ↗</button></form></div><div class="next-lot">${state.next_at?`NEXT PLAYER IN <strong id="next-countdown">—</strong>`:state.queue_paused?'NEXT PLAYER PAUSED':state.queue.length?`${state.queue.length} PLAYER${state.queue.length===1?'':'S'} IN QUEUE`:esc(state.auction_end_reason||'CATALOG AUTO-ADVANCE READY')}</div><p class="hint">${!me.user?roomCode?'Join this room to bid.':'Log in with Discord to bid.':!m?'You need to be registered by an organizer.':live&&lot.leader===me.user.id?'You are currently leading this bid.':live?'Every accepted bid resets the clock to 20 seconds.':state.next_at?'The next player is coming up.':state.queue_paused?'The queue is paused.':'Waiting for the organizer to nominate the next player.'}</p></div>`:`<div class="no-player"><img class="ball" src="/assets/icons/soccer-ball-77569.svg" alt="" aria-hidden="true"><h2>THE FLOOR IS QUIET</h2><p>${state.auction_end_reason?esc(state.auction_end_reason)+' · ' : ''}When the organizer nominates a player, the live auction will appear right here.</p></div>`;
let content=''; if(tab==='team') content=m?(m.players.length?m.players.map(id=>playerRow(id)).join(''):'<div class="empty">Your squad is waiting for its first signing.</div>'):'<div class="empty">Log in and join the event to see your squad.</div>'; if(tab==='top') content=state.sold.length?[...state.sold].sort((a,b)=>b.price-a.price).slice(0,12).map(x=>playerRow(x.player_id,`<span class="amount">${M(x.price)}</span>`)).join(''):'<div class="empty">The biggest signings will show up here.</div>';if(tab==='activity')content=state.activity.length?[...state.activity].reverse().slice(0,25).map(x=>`<div class="row"><div class="row-main"><strong>${esc(x.text)}</strong><small>${new Date(x.at*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})}</small></div></div>`).join(''):'<div class="empty">Auction updates will appear here.</div>';if(tab==='unsold') content=state.unsold.length?state.unsold.map(id=>playerRow(id,me.is_admin?`<button class="btn small" data-nominate="${esc(id)}">RE-AUCTION</button>`:'')).join(''):'<div class="empty">No unsold players yet.</div>';if(tab==='teams')content=Object.values(state.managers).length?Object.values(state.managers).map(x=>`<div class="row"><div class="row-main"><strong>${esc(x.club||'Awaiting draw')}</strong><small>${esc(x.name)} · ${x.players.length}/16 players</small></div><span class="amount">${M(x.budget)}</span></div>`).join(''):'<div class="empty">Managers will appear after registration.</div>';
return title('THE AUCTION ROOM','LIVE AUCTION','Every bid counts. Build a team worth watching.',`<span class="tag ${live?'':'muted'}">${live?'● LIVE AUCTION':lot?.status==='paused'?'Ⅱ PAUSED':'AWAITING NEXT PLAYER'}</span>`)+`<div class="auction-grid"><section class="panel"><div class="panel-head"><h2><span class="live-dot"></span> ON THE BLOCK</h2><small>${lot?'PLAYER AUCTION':'WAITING FOR ORGANIZER'}</small></div>${auctionControls()}${body}</section><div class="right-stack"><section class="panel"><div class="budget-card"><div><div class="label">YOUR REMAINING BUDGET</div><div class="money">${m?M(m.budget):'—'}</div></div><span class="budget-icon">◈</span></div><div class="budget-foot"><span>YOUR SQUAD</span><b>${m?m.players.length:0} / 16 PLAYERS</b></div></section><section class="panel"><div class="tabs">${[['team','My team'],['top','Top buys'],['teams','Teams'],['activity','Activity'],['unsold','Unsold']].map(([id,label])=>`<button data-tab="${id}" class="${tab===id?'active':''}">${label}</button>`).join('')}</div><div class="list">${content}</div></section></div></div><section class="panel auction-presence" id="auction-presence" aria-label="Online managers">${auctionPresenceContent()}</section><div class="section-grid"><div class="panel metric"><div><div class="label">MANAGERS</div><strong>${Object.keys(state.managers).length} ${roomCode?'':'<small style="color:var(--muted);font:12px Oswald">/ 32</small>'}</strong></div><span class="big-icon">♙</span></div><div class="panel metric"><div><div class="label">PLAYERS SOLD</div><strong>${state.sold.length}</strong></div><span class="big-icon">↗</span></div><div class="panel metric"><div><div class="label">UNSOLD PLAYERS</div><strong>${state.unsold.length}</strong></div><span class="big-icon">◇</span></div></div>`}
function playerOptions(ids,selected){return `<option value="">Select player</option>`+ids.map(id=>`<option value="${esc(id)}" ${id===selected?'selected':''}>${esc(player(id).name)} · ${esc(player(id).position)} · ${esc(player(id).ovr)}</option>`).join('')}
function roleNames(formation){return (window.formations?.[formation]?.rows||[]).slice().sort((a,b)=>b.y-a.y).flatMap(row=>row.slots.map(slot=>slot.pos))}
function squad(){return renderSquad()}
function playerPage(){
 const pageNo=Math.floor(offset/30)+1,pages=Math.max(1,Math.ceil(total/30));
 const opt=(value,label,current)=>`<option value="${esc(value)}" ${String(current)===String(value)?'selected':''}>${esc(label)}</option>`;
 const filter=`<form id="search-form" class="player-filters"><input class="filter-search" name="q" value="${esc(query)}" placeholder="Search name or club..." aria-label="Search name or club"><select class="filter-select" name="position" aria-label="Position">${[['','All Positions'],['GK','Goalkeepers'],['DEF','Defenders'],['MID','Midfielders'],['FWD','Forwards']].map(x=>opt(...x,filters.position)).join('')}</select><select class="filter-select" name="nation" aria-label="Nation">${opt('','All Nations',filters.nation)}${nations.map(n=>opt(n,n,filters.nation)).join('')}</select><select class="filter-select" name="status" aria-label="Availability">${[['','All Players'],['available','Available'],['sold','Sold'],['skipped','Skipped']].map(x=>opt(...x,filters.status)).join('')}</select><select class="filter-select" name="min_ovr" aria-label="Minimum rating">${[['','Any Rating'],['85','85+ OVR'],['80','80+ OVR'],['75','75+ OVR'],['70','70+ OVR']].map(x=>opt(...x,filters.min_ovr)).join('')}</select><select class="filter-select" name="max_age" aria-label="Maximum age">${[['','Any Age'],['21','21 or under'],['25','25 or under'],['30','30 or under'],['35','35 or under']].map(x=>opt(...x,filters.max_age)).join('')}</select><input class="filter-club" name="club" value="${esc(filters.club)}" placeholder="Club..." aria-label="Club"><select class="filter-select" name="era" aria-label="Player era">${[['','All Eras'],['current','Current'],['icon','Icons']].map(x=>opt(...x,era)).join('')}</select><button class="filter-btn">FILTER</button><button class="filter-clear" type="button" data-clear-filters>CLEAR</button></form>`;
 const cards=players.map(p=>{let sale=state.sold.find(x=>x.player_id===p.id),owner=sale&&state.managers[sale.manager_id],skipped=!sale&&state.unsold.includes(p.id);return `<article class="player-card-mini ${sale?'sold':skipped?'skipped':''}"><button class="player-card-main" data-player="${esc(p.id)}">${img(p.face,'player-mini-face',p.face_fallback)}<span class="player-mini-info"><strong class="player-mini-name">${esc(p.name)}</strong><small class="player-mini-meta ${owner?'owner':''}">${esc(p.position)} · ${esc(owner?(owner.club||owner.name):(p.roster_club||p.club||'—'))}</small></span></button>${me.user&&own()?`<button class="watch-toggle ${watchIds.includes(p.id)?'watching':''}" ${watchBusy||!watchlistReady?'disabled':''} data-watch="${esc(p.id)}" aria-label="${watchIds.includes(p.id)?'Remove from':'Add to'} watchlist" title="${watchIds.includes(p.id)?'Remove from':'Add to'} watchlist">${watchIds.includes(p.id)?'♥':'♡'}</button>`:''}<span class="player-mini-right"><b class="ovr-badge ${p.ovr>=90?'ovr-90':p.ovr>=80?'ovr-80':p.ovr>=70?'ovr-70':'ovr-low'}">${esc(p.ovr)}</b>${sale?'<span class="sold-tag">SOLD</span>':skipped?'<span class="skipped-tag">SKIPPED</span>':'<span class="value-tag">AVAILABLE</span>'}</span>${me.is_admin&&!sale?`<div class="player-mini-actions"><button class="btn small" data-nominate="${esc(p.id)}">NOMINATE</button><button class="btn small" data-queue="${esc(p.id)}">＋ QUEUE</button></div>`:''}</article>`}).join('');
 let nav=[];if(pageNo>1)nav.push(`<button class="page-btn" data-page-number="${pageNo-1}">« Prev</button>`);for(let i=1;i<=pages;i++){if(i===1||i===pages||Math.abs(i-pageNo)<=2)nav.push(`<button class="page-btn ${i===pageNo?'page-current':''}" data-page-number="${i}" ${i===pageNo?'aria-current="page"':''}>${i}</button>`);else if(Math.abs(i-pageNo)===3)nav.push('<span class="page-ellipsis">…</span>')}if(pageNo<pages)nav.push(`<button class="page-btn" data-page-number="${pageNo+1}">Next »</button>`);
 return title('THE DATABASE','PLAYERS',`${total.toLocaleString()} players${pages>1?' · page '+pageNo+' of '+pages:''}`,`<button class="btn" data-page="watchlist">♡ WATCHLIST</button>`)+filter+`<div class="players-grid">${cards||'<div class="empty">No players found. Try adjusting your filters.</div>'}</div>${pages>1?`<nav class="pagination" aria-label="Player pages">${nav.join('')}</nav>`:''}<p class="hint">Ratings and clubs may be out of date.</p>`;
}

function openMatchEditor(){
 const m=state.match,uid=me.user?.id;if(!m||![m.home,m.away].includes(uid)||m.status==='finished'||m.pending[uid])return;
 matchReturnFocus=document.activeElement;matchDraft={matchId:m.id,uid,formation:m.formations[uid],expected:[...m.lineups[uid]],slots:[...m.lineups[uid]],bench:[...m.bench[uid]]};matchPick=null;drawMatchEditor();document.querySelector('#match-editor-close').focus();
}
function matchEditorLive(pid){
 const m=state.match,d=matchDraft;if(!m||!d)return {overlay:'',rating:'',others:'',description:''};
 const view={...m,events:m.live_incidents||m.events||[],ratings:m.live_ratings||m.ratings||{},liveIncidentSnapshot:!!m.live_incidents};
 const row=reportRating(view,d.uid,pid),events=reportPlayerEvents(view,d.uid,pid);
 const stack=(kind,cls)=>{const icons=events.filter(e=>e.kind===kind).map(reportEventIcon).join('');return icons?`<span class="report-face-events ${cls}" aria-hidden="true">${icons}</span>`:''};
 const rating=row?reportRatingBadge(row,'Provisional live rating'):'';
 const overlay=`${stack('goal','goals')}${stack('assist','assists')}${stack('missed_penalty','misses')}${stack('penalty_save','saves')}`;
 const others=events.filter(e=>['yellow_card','red_card','sub_in','sub_out'].includes(e.kind)).map(reportEventIcon).join('');
 return {overlay,rating,others,description:[row?.rating!=null?`provisional live rating ${Number(row.rating).toFixed(1)}`:null,...events.map(e=>`${e.label}${e.minute?' '+e.minute:''}`)].filter(Boolean).join(', ')};
}
function refreshMatchEditorLive(){
 if(!matchDraft||state.match?.id!==matchDraft.matchId)return;
 document.querySelectorAll('#match-editor [data-live-pid]').forEach(el=>{
  const info=matchEditorLive(el.dataset.livePid),overlay=el.querySelector('.match-live-badges'),rating=el.querySelector('.match-live-rating'),others=el.querySelector('.match-live-other');
  const sentOff=(state.match?.dismissed?.[matchDraft.uid]||[]).includes(el.dataset.livePid);
  if(overlay)overlay.innerHTML=info.overlay;if(rating)rating.innerHTML=info.rating;if(others)others.innerHTML=info.others;
  if(sentOff&&!el.disabled){el.disabled=true;el.draggable=false;el.title='Sent off — cannot be replaced';const position=el.querySelector('.formation-position');if(position)position.textContent='SENT OFF 🟥';}
  el.setAttribute('aria-label',[el.dataset.liveBase,info.description,sentOff?'sent off':null].filter(Boolean).join(', '));
 });
}
function drawMatchEditor(){
 if(!matchDraft)return;const d=matchDraft,m=state.match,el=document.querySelector('#match-editor'),slots=formationSlots(d.formation),scroll=el.querySelector('.match-modal')?.scrollTop||0;
 const subCount=d.slots.filter(id=>!d.expected.includes(id)).length,remaining=3-(m?.subs?.[d.uid]||0),changed=d.slots.some((id,i)=>id!==d.expected[i]);
 const card=(pid,where,i,label='')=>{const p=player(pid),sentOff=(m?.dismissed?.[d.uid]||[]).includes(pid),selected=matchPick?.where===where&&matchPick.index===i,live=matchEditorLive(pid),base=`${p.name}, ${label||p.position}, ${p.ovr} overall`;return `<button type="button" draggable="${sentOff?'false':'true'}" class="${where==='slot'?'formation-player':'bench-player'} ${selected?'selected':''}" data-match-${where}="${i}" data-live-pid="${esc(pid)}" data-live-base="${esc(base)}" ${sentOff?'disabled title="Sent off — cannot be replaced"':''} aria-pressed="${selected}" aria-label="${esc([base,live.description].filter(Boolean).join(', '))}"><span class="match-editor-avatar report-pitch-avatar">${img(p.face,'formation-face',p.face_fallback).replace('<img ','<img draggable="false" ')}<span class="match-live-badges">${live.overlay}</span></span><span class="match-player-caption"><span class="match-live-rating">${live.rating}</span><span class="formation-name">${esc(p.name)}</span></span><span class="formation-position">${sentOff?'SENT OFF':esc(label||p.position)} <b>${sentOff?'🟥':esc(p.ovr)}</b></span><span class="match-live-other" aria-hidden="true">${live.others}</span></button>`};
 el.innerHTML=`<div class="match-modal" role="dialog" aria-modal="true" aria-labelledby="match-editor-title"><div class="match-modal-head"><div><div class="eyebrow">YOUR TEAM · MATCHDAY</div><h2 id="match-editor-title">XI & BENCH</h2><p>Drag or select two players to swap.</p></div><button class="match-modal-close" id="match-editor-close" aria-label="Close matchday editor">×</button></div><div class="match-editor-body"><section><div class="formation-label">${esc(d.formation)} MATCHDAY XI <span>${subCount} / ${remaining} AVAILABLE SUBS</span></div><div class="formation-pitch"><div class="pitch-markings" aria-hidden="true"><i></i><b></b><em></em></div>${slots.map((slot,i)=>`<div class="formation-node" style="left:${(slot.x*100).toFixed(1)}%;top:${(10+80*(formationPitchTop(slot,slots)-8)/84).toFixed(1)}%">${card(d.slots[i],'slot',i,slot.pos)}</div>`).join('')}</div></section><section class="match-bench"><h3>AVAILABLE BENCH <small>SWAPS FREE · NO RE-ENTRY</small></h3><p class="hint">Position swaps are free. Substituted-off players cannot return. Live ratings are provisional.</p><div class="bench-grid">${d.bench.map((pid,i)=>card(pid,'bench',i)).join('')||'<p class="bench-empty">No substitutes available.</p>'}</div></section></div><div class="match-modal-footer"><p>${matchPick?'Now choose a player to swap with.':changed?`${subCount} substitution${subCount===1?'':'s'} in this draft.`:'Drag or select two players.'}<br><small>Applies at the next stoppage.</small></p><button class="btn primary" id="match-editor-submit" ${!changed||subCount>remaining?'disabled':''}>QUEUE CHANGES</button></div></div>`;
 el.classList.add('visible');el.querySelector('.match-modal').scrollTop=scroll;
}
function closeMatchEditor(){document.querySelector('#match-editor').classList.remove('visible');matchDraft=null;matchPick=null;matchDrag=null;if(matchReturnFocus?.isConnected)matchReturnFocus.focus();else document.querySelector('#match-editor-open')?.focus()}
function swapMatch(first,where,index){
 const d=matchDraft;if(!d)return false;const arr=where==='slot'?d.slots:d.bench,other=first.where==='slot'?d.slots:d.bench,pid=arr[index],firstPid=other[first.index];
 if(!pid||!firstPid||first.where===where&&first.index===index)return false;
 if((state.match?.dismissed?.[d.uid]||[]).some(id=>id===pid||id===firstPid)){alertUser('A sent-off player cannot be moved or replaced.');return false}
 if((where==='slot'&&index===0&&player(firstPid).position!=='GK')||(first.where==='slot'&&first.index===0&&player(pid).position!=='GK')){alertUser('The goalkeeper slot needs a goalkeeper.');return false}
 other[first.index]=pid;arr[index]=firstPid;matchPick=null;drawMatchEditor();return true;
}
function pickMatch(where,index){
 const d=matchDraft;if(!d)return;const arr=where==='slot'?d.slots:d.bench,pid=arr[index];if(!pid)return;
 if(!matchPick){matchPick={where,index};drawMatchEditor();document.querySelector(`[data-match-${where}="${index}"]`)?.focus({preventScroll:true});return}
 const first=matchPick;if(first.where===where&&first.index===index){matchPick=null;drawMatchEditor();return}
 if(swapMatch(first,where,index))document.querySelector(`[data-match-${where}="${index}"]`)?.focus({preventScroll:true});
}
let matchDrag=null,ignoreMatchClick=false;
function matchDropTarget(el){const card=el?.closest?.('#match-editor [data-match-slot], #match-editor [data-match-bench]');if(!card||card.disabled)return null;return card.hasAttribute('data-match-slot')?{where:'slot',index:Number(card.dataset.matchSlot)}:{where:'bench',index:Number(card.dataset.matchBench)};}
document.addEventListener('dragstart',e=>{const target=matchDropTarget(e.target);if(!target)return;matchDrag=target;e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain','match-player');e.target.classList.add('match-dragging')});
document.addEventListener('dragover',e=>{if(matchDrag&&matchDropTarget(e.target)){e.preventDefault();e.dataTransfer.dropEffect='move'}});
document.addEventListener('drop',e=>{if(!matchDrag)return;const target=matchDropTarget(e.target),first=matchDrag;matchDrag=null;if(target){e.preventDefault();swapMatch(first,target.where,target.index)}});
document.addEventListener('dragend',()=>{matchDrag=null;document.querySelectorAll('.match-dragging').forEach(el=>el.classList.remove('match-dragging'))});
let matchTouch=null;
function markMatchDrop(x,y){
 document.querySelectorAll('.match-drop-target').forEach(el=>el.classList.remove('match-drop-target'));
 const card=document.elementFromPoint(x,y)?.closest?.('#match-editor [data-match-slot], #match-editor [data-match-bench]');if(card&&!card.disabled)card.classList.add('match-drop-target');
}
function matchTouchScroll(){
 const touch=matchTouch;if(!touch?.moved)return;
 const modal=document.querySelector('#match-editor .match-modal'),footer=modal?.querySelector('.match-modal-footer');
 if(modal){const r=modal.getBoundingClientRect(),bottom=Math.min(r.bottom,footer?.getBoundingClientRect().top||r.bottom),edge=45;
  if(touch.y<r.top+edge)modal.scrollTop-=12;else if(touch.y>bottom-edge)modal.scrollTop+=12;
  markMatchDrop(touch.x,touch.y);
 }
 requestAnimationFrame(matchTouchScroll);
}
document.addEventListener('pointerdown',e=>{if(e.pointerType!=='touch')return;const source=matchDropTarget(e.target);if(source)matchTouch={source,id:e.pointerId,startX:e.clientX,startY:e.clientY,x:e.clientX,y:e.clientY,moved:false}});
document.addEventListener('pointermove',e=>{if(!matchTouch||e.pointerId!==matchTouch.id)return;matchTouch.x=e.clientX;matchTouch.y=e.clientY;
 if(!matchTouch.moved&&Math.hypot(e.clientX-matchTouch.startX,e.clientY-matchTouch.startY)>8){matchTouch.moved=true;requestAnimationFrame(matchTouchScroll)}
 if(matchTouch.moved){e.preventDefault();markMatchDrop(e.clientX,e.clientY)}
},{passive:false});
document.addEventListener('pointerup',e=>{if(!matchTouch||e.pointerId!==matchTouch.id)return;const touch=matchTouch;matchTouch=null;document.querySelectorAll('.match-drop-target').forEach(x=>x.classList.remove('match-drop-target'));if(touch.moved){ignoreMatchClick=true;const target=matchDropTarget(document.elementFromPoint(e.clientX,e.clientY));if(target)swapMatch(touch.source,target.where,target.index);setTimeout(()=>{ignoreMatchClick=false},0)}});
document.addEventListener('pointercancel',()=>{matchTouch=null;document.querySelectorAll('.match-drop-target').forEach(x=>x.classList.remove('match-drop-target'))});
document.addEventListener('click',e=>{if(ignoreMatchClick&&e.target.closest('#match-editor [data-match-slot], #match-editor [data-match-bench]')){e.preventDefault();e.stopImmediatePropagation();ignoreMatchClick=false}},true);
// Only a gesture that starts and ends on the backdrop dismisses the editor.
// Releasing a dragged player outside the dialog must never discard the draft.
let matchBackdropDown=false,matchBackdropUp=false,matchBackdropStart=null;
const matchEditorBackdrop=document.querySelector('#match-editor');
matchEditorBackdrop.addEventListener('pointerdown',e=>{matchBackdropDown=e.target===matchEditorBackdrop;matchBackdropUp=false;matchBackdropStart={x:e.clientX,y:e.clientY}});
matchEditorBackdrop.addEventListener('pointerup',e=>{matchBackdropUp=document.elementFromPoint(e.clientX,e.clientY)===matchEditorBackdrop&&!!matchBackdropStart&&Math.hypot(e.clientX-matchBackdropStart.x,e.clientY-matchBackdropStart.y)<10});
matchEditorBackdrop.addEventListener('pointercancel',()=>{matchBackdropDown=false;matchBackdropUp=false;matchBackdropStart=null});
matchEditorBackdrop.addEventListener('touchend',e=>{
 if(matchBackdropDown&&matchBackdropUp&&matchDraft){e.preventDefault();matchBackdropDown=false;matchBackdropUp=false;matchBackdropStart=null;closeMatchEditor()}
},{passive:false});
matchEditorBackdrop.addEventListener('click',e=>{
 const dismiss=e.target===matchEditorBackdrop&&((matchBackdropDown&&matchBackdropUp)||e.detail===0);
 matchBackdropDown=false;matchBackdropUp=false;matchBackdropStart=null;
 if(dismiss&&matchDraft)closeMatchEditor();
});

// Desktop grab-to-scroll complements native touch and keyboard scrolling.
let standingsDrag=null,standingsSuppressClick=false;
document.addEventListener('pointerdown',e=>{const wrap=e.target.closest('.standings-scroll');if(e.pointerType!=='mouse'||e.button!==0||!wrap||e.target.closest('button')||wrap.scrollWidth<=wrap.clientWidth)return;standingsDrag={wrap,id:e.pointerId,x:e.clientX,left:wrap.scrollLeft,moved:false}});
document.addEventListener('pointermove',e=>{if(!standingsDrag||e.pointerId!==standingsDrag.id)return;const d=standingsDrag,delta=e.clientX-d.x;if(Math.abs(delta)>5&&!d.moved){d.moved=true;d.wrap.classList.add('is-dragging');d.wrap.setPointerCapture(e.pointerId)}if(d.moved){d.wrap.scrollLeft=d.left-delta;e.preventDefault()}});
document.addEventListener('pointerup',e=>{if(!standingsDrag||e.pointerId!==standingsDrag.id)return;standingsDrag.wrap.classList.remove('is-dragging');standingsSuppressClick=standingsDrag.moved;standingsDrag=null;if(standingsSuppressClick)setTimeout(()=>{standingsSuppressClick=false},0)});
document.addEventListener('pointercancel',()=>{standingsDrag?.wrap.classList.remove('is-dragging');standingsDrag=null});
document.addEventListener('click',e=>{if(standingsSuppressClick&&e.target.closest('.standings-scroll')){e.preventDefault();e.stopImmediatePropagation();standingsSuppressClick=false}},true);

async function submitMatchEditor(){if(!matchDraft)return;const d=matchDraft;if(state.match?.id!==d.matchId){alertUser('The match changed; reopen the editor.');closeMatchEditor();return}const result=await action('match_lineup',{lineup:d.slots,expected:d.expected});if(result){closeMatchEditor();alertUser('Changes queued for the next stoppage.')}}
document.addEventListener('keydown',e=>{if(!matchDraft||e.key!=='Tab')return;const controls=[...document.querySelectorAll('#match-editor button:not([disabled]), #match-editor input:not([disabled])')];const i=controls.indexOf(document.activeElement);if(e.shiftKey&&i<=0){e.preventDefault();controls.at(-1)?.focus()}else if(!e.shiftKey&&i===controls.length-1){e.preventDefault();controls[0]?.focus()}});
function matchStats(m,live=false){
 const h=m.stats[m.home]||{},a=m.stats[m.away]||{},total=(h.possession_ticks||0)+(a.possession_ticks||0);
 const hp=total?Math.round((h.possession_ticks||0)*100/total):50;
 const rows=[['Possession',`${hp}%`,`${100-hp}%`],['Shots',h.shots||0,a.shots||0],['On target',h.on_target||0,a.on_target||0],['xG',Number(h.xg||0).toFixed(2),Number(a.xg||0).toFixed(2)],['xA',Number(h.xa||0).toFixed(2),Number(a.xa||0).toFixed(2)],['Passes completed',`${h.completed_passes||0} / ${h.passes||0}`,`${a.completed_passes||0} / ${a.passes||0}`],['Tackles',h.tackles||0,a.tackles||0],['Fouls',h.fouls||0,a.fouls||0],['Offsides',h.offsides??'—',a.offsides??'—'],['Yellow cards',h.yellow_cards||0,a.yellow_cards||0],['Red cards',h.red_cards||0,a.red_cards||0],['Saves',h.saves||0,a.saves||0],['Corners',h.corners||0,a.corners||0],['Throw-ins',h.throw_ins||0,a.throw_ins||0]];
 return `<div class="match-stats" ${live?'tabindex="0" role="region" aria-label="Team statistics"':''}><h3>TEAM STATS</h3>${rows.map(([label,x,y])=>`<div class="match-stat"><b>${x}</b><span>${label}</span><b>${y}</b></div>`).join('')}<p class="hint">${m.engine_version?.startsWith('spatial-')?'Experimental model: possession counts time on the ball; xG uses shot position and defenders.':'Model estimates: possession counts action minutes; xG is the model’s shot probability.'} ${m.engine_version?.startsWith('spatial-')?'xA credits shot xG to a teammate’s completed pass within 12 simulated seconds, unless interrupted by a logged turnover or restart.':'xA credits shots immediately following a teammate’s pass.'} These are not real-world statistics.</p></div>`;
}
function matchPresentation(m){
 let p=m.presentation;if(p?.kind==='goal_pending'&&m.quick_sim?.status==='reached'&&m.quick_sim.target==='goal'){const goal=[...(m.events||[])].reverse().find(e=>e.type==='goal');p={...p,kind:'goal',assist:goal?.assist}}
 if(!p||['setup','goal_pending','restart_pending','incident_pending'].includes(p.kind))return '';
 if(p.kind==='restart'&&p.restart==='penalty')return `<div class="match-moment incident-moment penalty-moment" role="status" aria-live="polite"><div class="incident-card penalty-card"><div class="penalty-symbol" aria-hidden="true"><svg viewBox="0 0 64 64"><circle cx="32" cy="32" r="29" fill="#f4f1e6" stroke="#b7a773" stroke-width="2"/><path d="M32 20l10 7-4 12H26l-4-12zM30 3h4l4 6-6 4-6-4zm-26 22 7-2 5 7-3 7-9-1zm49-2 7 2v11l-9 1-3-7zM13 48l8-3 5 6-3 8-7-4zm38 0-3 7-7 4-3-8 5-6z" fill="#222a27"/><path d="M26 39l-5 6m17-6 5 6M22 27l-6 3m26-3 6 3M32 20v-7" fill="none" stroke="#222a27" stroke-width="2"/></svg></div><div class="incident-copy"><div class="moment-kicker">MATCHDAY · REFEREE</div><strong>PENALTY!</strong><span>${esc(name(p.team))}</span><small>Penalty kick awarded</small></div></div></div>`;
 if(p.kind==='restart'){const label={throw_in:'THROW-IN',goal_kick:'GOAL KICK',corner:'CORNER',free_kick:'FREE KICK',penalty:'PENALTY'}[p.restart]||'RESTART';return `<div class="restart-banner" role="status">${label} <span>· ${esc(name(p.team))}</span></div>`}
 if(p.kind==='substitution'){
  const entries=p.changes||[];
  const side=uid=>{const changes=entries.filter(x=>x.team===uid),ins=changes.flatMap(x=>x.players_in||[]),outs=changes.flatMap(x=>x.players_out||[]);
   const group=(ids,incoming)=>`<div class="sub-moment-list"><small>${incoming?'ON':'OFF'}</small>${ids.map(id=>{const pl=player(id);return `<div class="sub-moment-player" aria-label="${incoming?'On':'Off'}: ${esc(pl.name)}"><span class="sub-moment-arrow ${incoming?'in':'out'}" aria-hidden="true">${incoming?'↑':'↓'}</span>${img(pl.face,'sub-moment-face',pl.face_fallback)}<b title="${esc(pl.name)}">${esc(pl.name)}</b></div>`}).join('')||'<span class="sub-moment-none">—</span>'}</div>`;
   return `<section class="sub-moment-team" aria-label="${esc(name(uid))} substitutions"><header><img src="${esc(clubLogo(name(uid)))}" alt="" onerror="this.style.display='none'"><strong>${esc(name(uid))}</strong></header>${ins.length||outs.length?`<div class="sub-moment-lists">${group(ins,true)}${group(outs,false)}</div>`:'<small class="sub-moment-none">No changes</small>'}</section>`;
  };
  return `<div class="match-moment substitution-moment" role="status" aria-live="polite"><div class="sub-moment-card"><div class="moment-kicker">MATCHDAY · SUBSTITUTIONS</div><div class="sub-moment-teams">${side(m.home)}${side(m.away)}</div></div></div>`;
 }
 if(p.kind==='incident'){
  const info=p.notice||{};
  const official=info.type==='manager_yellow'||info.type==='manager_red',offside=info.type==='offside',red=info.type==='red_card'||info.type==='manager_red',label=offside?'OFFSIDE':official?(red?'MANAGER SENT OFF':'MANAGER BOOKED'):red?'RED CARD':'YELLOW CARD';
  const who=official?(state?.managers?.[info.team]?.name||'Manager'):player(info.player).name;
  return `<div class="match-moment incident-moment" role="status" aria-live="polite"><div class="incident-card"><div class="incident-symbol ${offside?'flag':red?'red':'yellow'}" aria-hidden="true">${offside?'⚑':''}</div><div class="incident-copy"><div class="moment-kicker">MATCHDAY · REFEREE</div><strong>${label}</strong><span>${esc(who)}</span><small>${offside?'Indirect free kick awarded':official?`${esc(name(info.team))} · Dissent`:esc(name(info.team))}</small></div></div></div>`
 }
 if(p.kind==='extra_time_break'||p.kind==='extra_time_halftime')return `<div class="match-moment halftime-moment" role="status" aria-live="polite"><div class="moment-kicker">MATCHDAY · BREAK</div><strong class="ht-mark">ET</strong><div class="moment-label">${p.kind==='extra_time_break'?'EXTRA TIME':'EXTRA-TIME INTERVAL'}</div><div class="moment-score">${esc(name(m.home))} <b>${m.score[0]} – ${m.score[1]}</b> ${esc(name(m.away))}</div></div>`;
 if(p.kind==='halftime')return `<div class="match-moment halftime-moment" role="status" aria-live="polite"><div class="moment-kicker">MATCHDAY · BREAK</div><strong class="ht-mark">HT</strong><div class="moment-label">HALF TIME</div><div class="moment-score">${esc(name(m.home))} <b>${m.score[0]} – ${m.score[1]}</b> ${esc(name(m.away))}</div></div>`;
 if(p.kind==='goal'){const scorer=player(p.player),score=p.score||m.score;return `<div class="match-moment goal-moment" role="status" aria-live="polite"><div class="goal-card"><div class="goal-copy"><div class="moment-kicker">MATCHDAY · GOAL</div><div class="goal-word">GOAL<span>!</span></div><strong class="goal-name">${esc(scorer.name)}</strong><div class="goal-team">${esc(name(p.team))}</div>${p.assist?`<div class="goal-assist">${assistBoot()} ${esc(player(p.assist).name)}</div>`:''}<div class="goal-score">${esc(name(m.home))} <b>${score[0]} – ${score[1]}</b> ${esc(name(m.away))}</div></div>${img(scorer.face,'goal-face',scorer.face_fallback)}</div></div>`}
 return '';
}
// Crowd is presentation only: the server score and buffered goal card drive its mood.
function crowdMood(m,uid){
 const p=m.presentation;
 if(p?.kind==='goal')return p.team===uid?'celebrating':'disappointed';
 const own=uid===m.home?m.score[0]:m.score[1],other=uid===m.home?m.score[1]:m.score[0];
 return own>other?'winning':own<other?'trailing':'level';
}
// Simplified dominant colours inspired by 2025/26 kits (Miami: 2025 MLS).
// Each entry is home, away, third; stripes/details are deliberately not replicas.
const CLUB_KITS={
 'Manchester City':['#83c9e9','#181a1e','#a2a7a6'],'Manchester United':['#c7011f','#f1eff2','#1a1a19'],
 'Arsenal':['#db0007','#292c6b','#ebe4d3'],'Liverpool':['#c8102e','#f4f2e8','#75b6a4'],
 'Chelsea':['#034694','#f5ebdd','#202025'],'Tottenham Hotspur':['#f5f6f7','#1b1b1d','#f0df5d'],
 'Brighton':['#1764ad','#56347a','#f6d22f'],'Aston Villa':['#741a38','#1c1c1d','#f0e8e3'],
 'Crystal Palace':['#1651a5','#d9ad43','#f2f2f1'],'Fulham':['#f7f7f5','#174c43','#1c1c1b'],
 'Newcastle United':['#242426','#31734a','#142b48'],'West Ham United':['#7b1939','#f2e5cc','#182844'],
 'Brentford':['#df1828','#785935','#86c5e5'],'Everton':['#003f9d','#ece2c8','#1a2025'],
 'Wolves':['#e6a31a','#55c3bc','#142b56'],'Real Madrid':['#f5f5f2','#17253d','#365dc2'],
 'Barcelona':['#771e45','#d7ae3e','#f28a24'],'Atletico Madrid':['#d52331','#18253f','#73bfe4'],
 'Inter Milan':['#164987','#f1f2f0','#999b9a'],'AC Milan':['#aa1c22','#f4f2eb','#ead746'],
 'Napoli':['#43a9df','#eee3d0','#65503f'],'Juventus':['#eeeeed','#8bc6e5','#1d1f1f'],
 'Atalanta':['#204987','#f1f1ed','#f27525'],'AS Roma':['#8a1a2b','#e98926','#f1f0e7'],
 'Bayern Munich':['#c71b2d','#f2f2ef','#181919'],'Dortmund':['#f4d020','#bfc1be','#1b1b1b'],
 'RB Leipzig':['#f0f0ec','#1d4584','#782738'],'Bayer Leverkusen':['#202022','#efe6dd','#088dc3'],
 'PSG':['#142b52','#f1f2f1','#d11f31'],'AS Monaco':['#d82935','#243d66','#f5d74b'],
 'Al Nassr':['#f2d42d','#12254b','#f2f0e4'],'Inter Miami':['#f5b6cd','#1c1c1d','#8dcde8']
};
const DEFAULT_KITS=['#f3f2ed','#20252b','#ad7d32'];
function kitLuminance(hex){const v=hex.slice(1).match(/../g).map(x=>parseInt(x,16)/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4);return .2126*v[0]+.7152*v[1]+.0722*v[2]}
function kitContrast(a,b){const x=kitLuminance(a),y=kitLuminance(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)}
function kitText(color){return kitContrast(color,'#ffffff')>=kitContrast(color,'#101010')?'#ffffff':'#101010'}
function matchKits(m){
 const h=CLUB_KITS[name(m.home)]||DEFAULT_KITS,a=CLUB_KITS[name(m.away)]||DEFAULT_KITS;
 let best=null;
 for(let hi=0;hi<3;hi++)for(let ai=0;ai<3;ai++){
  const ratio=kitContrast(h[hi],a[ai]),pair={home:{color:h[hi],text:kitText(h[hi]),index:hi},away:{color:a[ai],text:kitText(a[ai]),index:ai},contrast:ratio};
  if(!best||ratio>best.contrast)best=pair;
  if(ratio>=2.4)return pair;
 }
 return best;
}
function kitLabel(kit){return ['home','away','third'][kit.index]}
function crowdStand(m,side,place,count){
 const kit=matchKits(m)[side],alt=kit.text;
 const uid=side==='home'?m.home:m.away;
 return `<div class="stadium-stand ${place} ${side}" style="--support:${kit.color};--support-alt:${alt}" data-stand="${place}-${side}" data-mood="${crowdMood(m,uid)}" aria-hidden="true"><div class="crowd-seats"></div><div class="crowd-fans">${Array.from({length:count},(_,i)=>`<i style="--fan-delay:${(i%7)*-.13}s"></i>`).join('')}</div><span class="stand-rail"></span></div>`;
}
// Each of the 32 draw clubs receives one stable, illustrative touchline persona.
// These appearances and mannerisms are visual only, not real-world likenesses or AI tactics.
const TOUCHLINE_CLUBS=['Manchester City','Manchester United','Arsenal','Liverpool','Chelsea','Tottenham Hotspur','Brighton','Aston Villa','Crystal Palace','Fulham','Newcastle United','West Ham United','Brentford','Everton','Wolves','Real Madrid','Barcelona','Atletico Madrid','Inter Milan','AC Milan','Napoli','Juventus','Atalanta','AS Roma','Bayern Munich','Dortmund','RB Leipzig','Bayer Leverkusen','PSG','AS Monaco','Al Nassr','Inter Miami'];
const TOUCHLINE_PERSONALITIES=['Calm architect','Passionate motivator','Focused analyst','Animated director','Quiet strategist','Energetic organiser','Thoughtful teacher','Expressive leader','Composed planner','Vocal captain','Observant coach','Restless tactician','Measured mentor','Fiery competitor','Patient builder','Confident conductor','Reflective visionary','Lively inspirer','Steady organiser','Intense perfectionist','Creative thinker','Proud disciplinarian','Inventive guide','Determined marshal','Collected visionary','Bold motivator','Careful analyst','Dynamic leader','Precise planner','Spirited teacher','Unflappable guide','Flamboyant director'];
const TOUCHLINE_COATS=['#263d60','#873937','#625647','#253d37','#244e76','#52657c','#47645e','#734a55','#4f456d','#83715d','#383e47','#5f4345','#8b5540','#364e69','#686142','#273f55','#493c64','#704544','#384b62','#663f3d','#427080','#42474d','#3e5f64','#754e39','#744f51','#685d38','#64525a','#505f52','#3d4b6a','#856153','#5f6b49','#715363'];
function touchlineProfile(uid){
 const club=state?.managers?.[uid]?.club||'',found=TOUCHLINE_CLUBS.indexOf(club);
 // Unknown historical clubs get a stable fallback; the supported 32 are collision-free.
 const i=found<0?[...String(uid)].reduce((n,c)=>(n*31+c.charCodeAt(0))>>>0,0)%32:found;
 return {index:i,personality:TOUCHLINE_PERSONALITIES[i],coat:TOUCHLINE_COATS[i],skin:['#e6b79a','#c28d6e','#a96f50','#efc5a9','#82523d','#d6a582'][(i*5)%6],hair:['#342821','#1d2026','#5a4031','#a9a6a0','#242122','#7d5641'][(i*7+Math.floor(i/4))%6],attire:['formal','track','knit','overcoat'][i%4],pose:['calm','passionate','folded','animated','relaxed','pointing','tactical','hands-hips'][i%8],accessory:['none','glasses','cap','scarf'][(i>>3)%4]};
}
// Illustrative reactions are driven by the current score and recorded decisions;
// they do not instruct players or change the simulation.
function coachBehavior(m,uid){
 const p=m.presentation,notice=p?.notice;
 if(notice?.team===uid&&['manager_yellow','manager_red'].includes(notice.type))return 'booked';
 if(p?.queue?.some(x=>x.team===uid&&['manager_yellow','manager_red'].includes(x.type)))return 'protesting';
 if(m.manager_discipline?.[uid]?.sent_off){
  if(p?.kind==='incident_pending'||p?.queue?.some(x=>x.team===uid&&x.type==='manager_red'))return 'protesting';
  return 'dismissed';
 }
 if(p?.kind==='goal')return p.team===uid?'celebrating':'frustrated';
 if(p?.kind==='restart'&&p.restart==='penalty'&&p.team===uid)return 'instructing';
 const last=m.events?.at(-1);
 if(last?.team===uid&&['offside','foul'].includes(last.type))return 'frustrated';
 const own=uid===m.home?m.score[0]:m.score[1],other=uid===m.home?m.score[1]:m.score[0];
 const phase=Math.floor((m.minute||0)/6)%8, persona=touchlineProfile(uid).index;
 // Small, illustrative touchline actions change over the match. Incidents
 // above take priority, and no gesture is used to drive the simulation.
 if(own<other)return ['pacing','instructing','watching','crouching'][((phase+persona)%4)];
 if(phase===0||phase===2||phase===7)return 'seated';
 if(phase===1)return 'instructing';
 return ['watching','pacing','clapping','crouching'][(phase+persona)%4];
}
function touchlineManager(m,side){
 const uid=side==='home'?m.home:m.away,p=touchlineProfile(uid),manager=state?.managers?.[uid]?.name||name(uid),behavior=coachBehavior(m,uid);
 return `<span class="touchline-manager ${side} attire-${p.attire} pose-${p.pose} accessory-${p.accessory}" data-coach="${side}" data-profile="${p.index}" data-mood="${crowdMood(m,uid)}" data-behavior="${behavior}" aria-hidden="${behavior==='dismissed'}" style="--coach-coat:${p.coat};--coach-skin:${p.skin};--coach-hair:${p.hair}" role="img" aria-label="${esc(name(uid))} manager ${esc(manager)}, stylised ${esc(p.personality)}, ${esc(behavior)}" title="${esc(manager)} · ${esc(p.personality)} · ${esc(behavior)} (illustrative)"><i class="manager-head"></i><i class="manager-hair"></i><i class="manager-body"></i><i class="manager-arm left"></i><i class="manager-arm right"></i><i class="manager-legs"></i></span>`;
}
function teamDugout(m,side){
 const kit=matchKits(m)[side];
 const uid=side==='home'?m.home:m.away,bench=m.bench?.[uid],available=Array.isArray(bench)?Math.min(5,bench.length):0;
 const label=Array.isArray(bench)?`${name(uid)}: ${available} available substitute${available===1?'':'s'}`:`${name(uid)} substitute bench`;
 return `<span class="dugout ${side}-dugout" style="--bench-kit:${kit.color}" data-bench="${side}" role="img" aria-label="${esc(label)}" title="${esc(label)}"><span class="dugout-seats">${Array.from({length:5},(_,i)=>`<i class="dugout-seat ${i<available?'occupied':''}">${i<available?'<span class="bench-player-figure"></span>':''}</i>`).join('')}</span></span>`;
}
function matchStadium(m){
 const kits=matchKits(m);
 return `<div class="stadium" data-paused="${m.status==='paused'}"><div class="stadium-bowl"><div class="stadium-roof" aria-hidden="true"><span></span><span></span><span></span></div>${crowdStand(m,'home','north',32)}<div class="stadium-middle">${crowdStand(m,'home','west',12)}<div class="pitch-zone"><div class="pitch"><canvas id="pitch-canvas" aria-label="Animated match action. Player numbers are lineup slots, not shirt numbers. The commentary feed gives the authoritative events."></canvas>${matchPresentation(m)}</div><div class="technical-areas" role="group" aria-label="Illustrative team benches and managers beside the touchline">${teamDugout(m,'home')}<div class="technical-managers">${touchlineManager(m,'home')}${touchlineManager(m,'away')}</div>${teamDugout(m,'away')}</div></div>${crowdStand(m,'away','east',12)}</div>${crowdStand(m,'home','south',32)}</div><div class="stadium-key"><span><i class="home-key" style="background:${kits.home.color}"></i> ${esc(name(m.home))} · ${kitLabel(kits.home)} kit</span><span><i class="away-key" style="background:${kits.away.color}"></i> ${esc(name(m.away))} · ${kitLabel(kits.away)} kit</span></div></div>`;
}
function calculatingMatchPage(){
 const fixture=quickSimPending?.fixture_id&&state.fixtures.find(f=>f.id===quickSimPending.fixture_id);
 const target=quickSimPending?.target||state.match?.quick_sim?.target||'fulltime';
 const headline=target==='goal'?'SIMULATING TO NEXT GOAL':target==='halftime'?'SIMULATING TO HALF-TIME':'CALCULATING THE RESULT';
 const detail=target==='fulltime'?'The match is playing out in the background. The full report will open as soon as it’s ready.':`The match is playing out in the background. It will pause at ${target==='goal'?'the next goal':'half-time'}, or finish if the match ends first.`;
 const m=fixture||state.match,teams=m?`<div class="calculating-teams"><span><img src="${esc(clubLogo(name(m.home)))}" alt="" onerror="this.style.display='none'"><b>${esc(name(m.home))}</b></span><small>VS</small><span><img src="${esc(clubLogo(name(m.away)))}" alt="" onerror="this.style.display='none'"><b>${esc(name(m.away))}</b></span></div>`:'';
 return `<section class="calculating-screen" role="status" aria-live="polite" aria-busy="true"><div class="calculating-card"><span class="calculating-kicker">MATCHDAY · QUICK SIM</span>${teams}<div class="calculating-spinner" aria-hidden="true"><span>✦</span></div><h1>${esc(headline)}</h1><p>${esc(detail)}</p><span class="calculating-note">RUNNING THE MATCH</span></div></section>`;
}
function matchPage(){
 const m=state.match;if(quickSimPending||m?.quick_sim?.status==='running'||quickResultLoading===m?.id)return calculatingMatchPage();
 if(!m||(m.status==='finished'&&fulltimeMatchId!==m.id))return title('MATCHDAY','MATCH CENTRE','The pitch comes alive when the organizer starts a fixture.')+'<div class="panel content-panel empty">No match is being played. Browse fixtures for the schedule.</div>';
 const mine=me.user&&[m.home,m.away].includes(me.user.id),uid=me.user?.id,quickRunning=m.quick_sim?.status==='running',quickFailed=['failed','interrupted'].includes(m.quick_sim?.status),quickReached=m.quick_sim?.status==='reached';
 const halfPassed=m.clock?m.clock.half>1||m.presentation?.kind==='halftime'||m.events.some(e=>e.type==='halftime'):m.minute>=45;
 return title('MATCHDAY','MATCH CENTRE','Live action, one match at a time.',`<span class="tag">${quickRunning?'QUICK SIM':esc(m.status.toUpperCase())+' · '+m.speed+'×'}</span>`)+`<div class="match-layout"><section class="panel content-panel"><div class="match-score-shell"><div class="scoreboard"><div class="club home-club"><img src="${esc(clubLogo(name(m.home)))}" alt="" onerror="this.style.display='none'"><span>${esc(name(m.home))}</span></div><div class="score-middle"><span class="match-minute">${esc(m.clock_label??m.minute)}′</span><strong>${m.score[0]} <span style="color:var(--muted)">:</span> ${m.score[1]}</strong></div><div class="club away-club"><img src="${esc(clubLogo(name(m.away)))}" alt="" onerror="this.style.display='none'"><span>${esc(name(m.away))}</span></div></div>${shootoutPanel(m)}</div>${matchStadium(m)}<p class="hint" id="visual-caption">${m.world?'Spatial simulation · compressed match time. Pitch numbers are lineup slots, not shirt numbers.':'Legacy event-driven match overview; positions are approximate.'}</p><p class="quick-sim-status" role="status" ${quickRunning||quickFailed||quickReached?'':'hidden'}>${quickRunning?'Quick sim is running the match in the background.':quickReached?`Paused at ${m.quick_sim.target==='goal'?'the next goal':'half-time'}. The organizer can resume.`:'Quick sim was interrupted; the match is paused. The organizer can resume or retry.'}</p><div class="match-controls">${mine?`<div class="match-changes"><button class="btn primary" id="match-editor-open" ${m.status==='finished'||m.pending[uid]||quickRunning||m.shootout?'disabled':''}>EDIT MATCHDAY XI & BENCH</button><p class="hint">${m.subs[uid]} / 3 substitutions used · Position swaps and substitutions apply at the next stoppage.${m.pending[uid]?' A change is waiting.':''}</p></div>`:''}${me.is_admin?`<div class="speed-controls"><button class="btn" data-action="${m.status==='paused'?'resume_match':'pause_match'}" ${m.status==='finished'||quickRunning?'disabled':''}>${m.status==='paused'?'RESUME':'PAUSE'}</button><div class="jump-group"><button class="btn quick-sim-button" data-quick-sim-match="${esc(m.id)}" ${m.status==='finished'||quickRunning?'disabled':''}>${quickRunning?'SIMULATING…':'JUMP TO END'}</button><details class="jump-menu"><summary class="btn quick-sim-button" aria-label="More jump options" ${m.status==='finished'||quickRunning?'aria-disabled="true" tabindex="-1"':''}>▾</summary><div class="jump-menu-panel"><button class="btn" data-quick-target="goal" ${m.status==='finished'||quickRunning?'disabled':''}>TO NEXT GOAL</button><button class="btn" data-quick-target="halftime" ${m.status==='finished'||quickRunning||halfPassed?'disabled':''}>TO HALF-TIME</button></div></details></div><span class="label">SPEED</span>${[1,2,4].map(n=>`<button class="btn ${m.speed===n?'selected-speed':''}" data-speed="${n}" aria-pressed="${m.speed===n}" ${m.status==='finished'||quickRunning?'disabled':''}>${n}×</button>`).join('')}</div>`:''}</div></section><section class="panel match-aside"><div class="panel-head"><h2>MATCH FEED</h2><small>${esc(m.clock_label??m.minute)}′</small></div><div class="list event-log" tabindex="0" role="region" aria-label="Match commentary">${[...m.events].reverse().map(e=>`<div class="row" data-event-id="${e.id}"><span class="badge">${esc(e.minute_label??e.minute)}′</span><div class="row-main"><strong>${esc(e.text)}</strong></div></div>`).join('')}</div>${matchStats(m,true)}</section></div>`;
}
// Update only changing match panels. Recreating the canvas, nav and 32-manager
// selector on every socket message caused visible flicker and unnecessary layout work.
function patchMatchPage(){
 const tmp=document.createElement('div');tmp.innerHTML=matchPage();
 for(const selector of ['.match-score-shell','.match-aside','.match-changes','.speed-controls','.quick-sim-status','.page-top .tag']){
  const old=app.querySelector(selector),fresh=tmp.querySelector(selector);
  if(old&&fresh&&old.outerHTML!==fresh.outerHTML){
   // The two independently scrolling match panels should not jump or lose
   // keyboard focus whenever a live state update replaces the aside.
   const scrolling=selector==='.match-aside'?['.event-log','.match-stats'].map(s=>({selector:s,top:old.querySelector(s)?.scrollTop||0,focused:document.activeElement===old.querySelector(s)})):[];
   const menu=selector==='.speed-controls'&&old.querySelector('.jump-menu')?.open;
   const focusTarget=selector==='.speed-controls'&&old.contains(document.activeElement)?(document.activeElement.dataset.quickTarget||document.activeElement.tagName==='SUMMARY'&&'summary'):null;
   if(menu&&fresh.querySelector('.jump-menu'))fresh.querySelector('.jump-menu').open=true;
   old.replaceWith(fresh);if(focusTarget)fresh.querySelector(focusTarget==='summary'?'.jump-menu summary':`[data-quick-target="${focusTarget}"]`)?.focus({preventScroll:true});for(const item of scrolling){const el=fresh.querySelector(item.selector);if(el){el.scrollTop=item.top;if(item.focused)el.focus({preventScroll:true})}}
  }else if(old&&!fresh)old.remove();
 }
 const stadium=app.querySelector('.stadium'),nextStadium=tmp.querySelector('.stadium');
 if(stadium&&nextStadium){
  stadium.dataset.paused=nextStadium.dataset.paused;
  stadium.querySelectorAll('[data-stand]').forEach(stand=>{const next=nextStadium.querySelector(`[data-stand="${stand.dataset.stand}"]`);if(next)stand.dataset.mood=next.dataset.mood});
  stadium.querySelectorAll('[data-coach]').forEach(coach=>{const next=nextStadium.querySelector(`[data-coach="${coach.dataset.coach}"]`);if(next){coach.dataset.mood=next.dataset.mood;coach.dataset.behavior=next.dataset.behavior;coach.setAttribute('aria-hidden',next.getAttribute('aria-hidden'));coach.setAttribute('aria-label',next.getAttribute('aria-label'));coach.title=next.title}});
  stadium.querySelectorAll('[data-bench]').forEach(bench=>{const next=nextStadium.querySelector(`[data-bench="${bench.dataset.bench}"]`);if(next&&bench.outerHTML!==next.outerHTML)bench.replaceWith(next)});
 }
 const old=app.querySelector('.match-moment, .restart-banner'),fresh=tmp.querySelector('.match-moment, .restart-banner');
 if(old&&fresh){if(old.outerHTML!==fresh.outerHTML)old.replaceWith(fresh)}
 else if(old)old.remove();else if(fresh)app.querySelector('.pitch')?.append(fresh);
}
// Metres, matching app/vendor/betterball/pitch.py and IFAB Law 1.
const LIVE_PITCH={length:105,width:68,penaltyDepth:16.5,penaltyWidth:40.3,goalAreaDepth:5.5,goalAreaWidth:18.32,penaltyMark:11,centreRadius:9.15};
// Maintain the 105:68 field proportions as the surrounding stadium resizes.
function pitchBounds(w,h){
 const marginX=w<450?12:22,marginY=w<450?10:20,scale=Math.min(Math.max(1,w-2*marginX)/LIVE_PITCH.length,Math.max(1,h-2*marginY)/LIVE_PITCH.width),pw=scale*LIVE_PITCH.length,ph=scale*LIVE_PITCH.width,l=(w-pw)/2,top=(h-ph)/2;
 return {l,r:l+pw,top,bottom:top+ph,pw,ph};
}
function startPitch(){
 if(pitchLoop)return;pitchLoop=true;
 let matchId=null,seen=0,queue=[],current=null,players={},ball=[.5,.5],lastTime=0,worldPacket=null,worldStart=0,worldDuration=1000,worldQueue=[],lastWorldSequence=null,ballHeight=0;
 const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
 function frame(t){
  const canvas=document.querySelector('#pitch-canvas'),m=state?.match;
  if(!canvas||page!=='match'||!m){pitchLoop=false;return}
  if(m.world?.frames?.length){
    if(matchId!==m.id){matchId=m.id;worldPacket=null;worldQueue=[];lastWorldSequence=null;players={};ball=[.5,.5];ballHeight=0;lastTime=0}
    if(lastWorldSequence!==m.world.sequence){
      lastWorldSequence=m.world.sequence;worldQueue.push(m.world);
      // A sleeping/background tab must not replay an indefinitely stale match.
      if(worldQueue.length>3){worldQueue=[worldQueue.at(-1)];worldPacket=null}
    }
    if(m.status==='paused'&&lastTime)worldStart+=t-lastTime;
    if(!worldPacket){worldPacket=worldQueue.shift();worldStart=t+(reduced?0:120);worldDuration=Math.max(50,(worldPacket.duration||1)*1000)}
    if(m.status!=='paused')while(worldQueue.length&&t>=worldStart+worldDuration){
      const end=worldStart+worldDuration;worldPacket=worldQueue.shift();worldStart=Math.max(end,t-120);worldDuration=Math.max(50,(worldPacket.duration||1)*1000);
    }
    lastTime=t;
    const frames=worldPacket.frames, progress=reduced?1:Math.min(1,Math.max(0,(t-worldStart)/worldDuration));
    const stamp=(frame,index)=>Number.isFinite(frame.at)?frame.at:index/Math.max(1,frames.length-1);
    let i=0;while(i<frames.length-1&&stamp(frames[i+1],i+1)<=progress)i++;
    const one=frames[i],two=frames[Math.min(i+1,frames.length-1)],a=stamp(one,i),b=stamp(two,Math.min(i+1,frames.length-1));
    const f=b>a?Math.max(0,Math.min(1,(progress-a)/(b-a))):0;
    players={};for(const uid of [m.home,m.away])players[uid]=(one.players[uid]||[]).map((p,j)=>{const q=two.players[uid]?.[j];if(!p||!q)return q||null;return [p[0]+(q[0]-p[0])*f,p[1]+(q[1]-p[1])*f]});
    ball=[one.ball[0]+(two.ball[0]-one.ball[0])*f,one.ball[1]+(two.ball[1]-one.ball[1])*f];
    ballHeight=(Number(one.lob_height)||0)+((Number(two.lob_height)||0)-(Number(one.lob_height)||0))*f;
    const caption=document.querySelector('#visual-caption');if(caption)caption.textContent='Spatial simulation · numbers are lineup slots, not shirt numbers';
  }else{
  ballHeight=0;
  if(matchId!==m.id){matchId=m.id;const last=m.events.filter(e=>e.visual).at(-1);seen=m.events.at(-1)?.id||0;queue=last?[last]:[];current=null;players={};ball=[.5,.5]}
  for(const e of m.events){if(e.id>seen){seen=e.id;if(e.visual)queue.push(e)}}
  if(queue.length>3){const goal=[...queue].reverse().find(e=>e.type==='goal');const latest=queue.at(-1);queue=goal&&goal!==latest?[goal,latest]:[latest];current=null}
  if(m.status==='paused'&&queue.length){current=null;queue=[queue.at(-1)]}
  if(!current&&queue.length){let e=queue.shift();current={e,start:t,fromPlayers:players,fromBall:e.visual.from};}
  if(current&&m.status==='paused'&&lastTime)current.start+=t-lastTime;
  lastTime=t;
  let progress=current?(reduced||m.status==='paused'?1:Math.min(1,(t-current.start)/(1400/Math.max(1,m.speed)))):1;
  const ease=progress<.5?2*progress*progress:1-Math.pow(-2*progress+2,2)/2;
  if(current){const v=current.e.visual;const next={};for(const uid of [m.home,m.away]){next[uid]=(v.players[uid]||[]).map((p,i)=>{let prev=current.fromPlayers[uid]?.[i]||p;return [prev[0]+(p[0]-prev[0])*ease,prev[1]+(p[1]-prev[1])*ease]})}players=next;ball=[v.from[0]+(v.to[0]-v.from[0])*progress,v.from[1]+(v.to[1]-v.from[1])*progress];const caption=document.querySelector('#visual-caption');if(caption)caption.textContent=`${current.e.minute}′ · ${current.e.text}`;document.querySelectorAll('.event-log [data-event-id]').forEach(el=>el.classList.toggle('showing',Number(el.dataset.eventId)===current.e.id));if(progress>=1)current=null;}
  }
  const box=canvas.getBoundingClientRect(),ratio=Math.min(devicePixelRatio||1,2),w=Math.max(1,box.width),h=Math.max(1,box.height);
  if(canvas.width!==Math.round(w*ratio)||canvas.height!==Math.round(h*ratio)){canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio)}
  const c=canvas.getContext('2d');c.setTransform(ratio,0,0,ratio,0,0);c.clearRect(0,0,w,h);
  const {l,r,top,bottom,pw,ph}=pitchBounds(w,h),X=x=>l+x*pw,Y=y=>top+y*ph;
  c.fillStyle='#153a28';c.fillRect(l,top,pw,ph);for(let i=0;i<10;i+=2){c.fillStyle='rgba(255,255,255,.035)';c.fillRect(l+i*pw/10,top,pw/10,ph)}
  c.strokeStyle='rgba(224,244,225,.68)';c.lineWidth=1;c.strokeRect(l,top,pw,ph);c.beginPath();c.moveTo(X(.5),top);c.lineTo(X(.5),bottom);c.stroke();
  const field=LIVE_PITCH,metre=pw/field.length,penaltyDepth=field.penaltyDepth*metre,penaltyWidth=field.penaltyWidth*metre,goalAreaDepth=field.goalAreaDepth*metre,goalAreaWidth=field.goalAreaWidth*metre,cy=Y(.5);
  c.beginPath();c.arc(X(.5),cy,field.centreRadius*metre,0,Math.PI*2);c.stroke();
  c.strokeRect(l,cy-penaltyWidth/2,penaltyDepth,penaltyWidth);c.strokeRect(r-penaltyDepth,cy-penaltyWidth/2,penaltyDepth,penaltyWidth);
  c.strokeRect(l,cy-goalAreaWidth/2,goalAreaDepth,goalAreaWidth);c.strokeRect(r-goalAreaDepth,cy-goalAreaWidth/2,goalAreaDepth,goalAreaWidth);
  const mark=field.penaltyMark*metre,arcRadius=field.centreRadius*metre,arcAngle=Math.acos((field.penaltyDepth-field.penaltyMark)/field.centreRadius);
  for(const [x,a,b] of [[l+mark,-arcAngle,arcAngle],[r-mark,Math.PI-arcAngle,Math.PI+arcAngle]]){c.beginPath();c.arc(x,cy,arcRadius,a,b);c.stroke()}
  c.fillStyle='rgba(224,244,225,.68)';for(const x of [l+mark,X(.5),r-mark]){c.beginPath();c.arc(x,cy,1.5,0,Math.PI*2);c.fill()}
  // Goal frames and a light net beyond each end line.
  const goalTop=.5-7.32/68/2,goalBottom=.5+7.32/68/2;
  for(const x of [l-9,r]){c.strokeStyle='rgba(238,242,230,.8)';c.strokeRect(x,Y(goalTop),9,Y(goalBottom)-Y(goalTop));c.strokeStyle='rgba(238,242,230,.27)';for(let y=Y(goalTop)+5;y<Y(goalBottom);y+=6){c.beginPath();c.moveTo(x,y);c.lineTo(x+9,y);c.stroke()}c.beginPath();c.moveTo(x+4,Y(goalTop));c.lineTo(x+4,Y(goalBottom));c.stroke()}
  const kits=matchKits(m);
  for(const [side,uid] of [m.home,m.away].entries()){
   const kit=side?kits.away:kits.home;
   const positions=players[uid]||formationSlots(m.formations[uid]).map((slot,i)=>[i===0?(side ? .955 : .045):(side ? .955-(1-slot.y)*.42 : .045+(1-slot.y)*.42),.5+(slot.x-.5)*.84]);
   // The original compact markers and fixed-size numerals, now also shown on narrow pitches.
   positions.forEach((p,i)=>{if(!p)return;const radius=Math.max(6,Math.min(10,pw/65));c.beginPath();c.fillStyle=kit.color;c.strokeStyle=kit.text==='#ffffff'?'#f6f6f6':'#161616';c.lineWidth=1.2;c.arc(X(p[0]),Y(p[1]),radius,0,Math.PI*2);c.fill();c.stroke();c.fillStyle=kit.text;c.font='bold 8px sans-serif';c.textAlign='center';c.textBaseline='middle';c.fillText(String(i+1),X(p[0]),Y(p[1]))});
  }
  c.beginPath();c.fillStyle='#fff';c.strokeStyle='#111';c.lineWidth=1;c.arc(X(ball[0]),Y(ball[1]),4*(1+.2*Math.min(1,Math.max(0,ballHeight)/4)),0,Math.PI*2);c.fill();c.stroke();
  requestAnimationFrame(frame);
 }requestAnimationFrame(frame);
}
const standingColumns=[['played','P','Played'],['wins','W','Won'],['draws','D','Drawn'],['losses','L','Lost'],['gf','GF','Goals for'],['ga','GA','Goals against'],['gd','GD','Goal difference'],['points','PTS','Points']];
function competitionHasTable(){return state.format!=='knockout'}
function competitionHasBracket(){return ['knockout','groups','playoffs'].includes(state.format)}
function defaultCompetitionView(){
 if(!competitionHasTable())return 'bracket';
 if(!competitionHasBracket())return 'table';
 const initial=state.fixtures.filter(f=>f.stage===(state.format==='groups'?'Group':'League'));
 return initial.length&&initial.every(f=>f.status==='finished')?'bracket':'table';
}
function currentCompetitionView(){return competitionView||defaultCompetitionView()}
function competitionToolbar(view){
 const toggle=competitionHasTable()&&competitionHasBracket()?(view==='bracket'?'<button class="btn" data-comp-view="table">← BACK TO TABLE</button>':'<button class="btn" data-comp-view="bracket">KNOCKOUT BRACKET →</button>'):'';
 return `<div class="toolbar competition-toolbar">${toggle}<button class="btn" data-page="scorers">TOP SCORERS →</button></div>`;
}
function standingsTable(rows,key='league'){
 const sort=standingsSort[key]||null, value=(r,k)=>k==='gd'?r.gf-r.ga:r[k];
 const ordered=rows.map((r,i)=>({r,rank:i+1}));
 if(sort)ordered.sort((a,b)=>((value(a.r,sort.key)-value(b.r,sort.key))*(sort.direction==='asc'?1:-1))||a.rank-b.rank);
 const header=([k,label,full])=>`<th scope="col" class="numeric ${sort?.key===k?'sort-'+sort.direction:!sort&&k==='points'?'sort-desc':''}" aria-sort="${sort?.key===k?(sort.direction==='asc'?'ascending':'descending'):!sort&&k==='points'?'descending':'none'}"><button type="button" data-standings-sort="${k}" data-table-key="${esc(key)}" aria-label="Sort by ${full}">${label}<span class="sort-arrow" aria-hidden="true">${sort?.key===k?(sort.direction==='asc'?'↑':'↓'):!sort&&k==='points'?'↓':'↕'}</span></button></th>`;
 return `<div class="panel table-wrap standings-scroll" data-table-region="${esc(key)}" role="region" tabindex="0" aria-label="${esc(key==='league'?'League standings':'Group '+key+' standings')}"><table class="standings-table"><thead><tr><th scope="col">#</th><th scope="col">Club</th>${standingColumns.slice(0,7).map(header).join('')}<th scope="col">Form</th>${header(standingColumns[7])}</tr></thead><tbody>${ordered.map(({r,rank})=>`<tr class="${rank===1?'leader-row':rank<=4?'zone-up':''}"><td class="rank">${rank}</td><td><div class="team-cell"><img src="${esc(clubLogo(name(r.manager_id)))}" alt="" onerror="this.style.display='none'"><strong>${esc(name(r.manager_id))}</strong></div></td><td>${r.played}</td><td>${r.wins}</td><td>${r.draws}</td><td>${r.losses}</td><td>${r.gf}</td><td>${r.ga}</td><td>${r.gf-r.ga>=0?'+':''}${r.gf-r.ga}</td><td><div class="form-dots">${(r.form||[]).map(x=>`<span class="form-dot ${esc(x)}">${esc(x)}</span>`).join('')||'—'}</div></td><td class="points">${r.points}</td></tr>`).join('')}</tbody></table></div>`;
}
function standings(){
 if(currentCompetitionView()==='bracket')return bracket();
 const groups=Object.entries(state.group_tables||{});
 return title('THE COMPETITION','STANDINGS','Season table · points and goal difference.')+competitionToolbar('table')+'<p class="standings-hint">Select a statistic to sort · swipe or drag to see more</p>'+
 (groups.length?groups.map(([g,rows])=>`<h2 class="section-label">GROUP ${esc(g)}</h2>${standingsTable(rows,g)}`).join(''):state.standings.length?standingsTable(state.standings):'<div class="panel content-panel empty">No standings yet. Register clubs and start a season.</div>');
}

function fixtureCard(f){
 const home=name(f.home),away=name(f.away),finished=f.status==='finished',live=f.status==='live';
 const current=live&&state.match?.fixture_id===f.id?state.match:null;
 const score=finished?[f.home_goals,f.away_goals]:current?.score;
 const result=score?`${score[0]} – ${score[1]}`:'VS';
 const shootout=finished&&f.home_penalties!=null&&f.away_penalties!=null?`${f.home_penalties}–${f.away_penalties} pens`:null;
 const status=finished?(shootout?'FT · '+shootout:'FT'):live?(current?.quick_sim?.status==='running'?'CALCULATING':current?.status==='paused'?'PAUSED':'LIVE'):'UPCOMING';
 const label=finished?`${home} ${result} ${away}, full time${shootout?', '+shootout:''}. View report`:live?`${home} vs ${away}, ${status.toLowerCase()}. Open match centre`:`${home} vs ${away}, upcoming. View lineups`;
 const winner=finished?(f.winner||(f.home_goals>f.away_goals?f.home:f.away_goals>f.home_goals?f.away:null)):null;
 return `<button type="button" class="fixture-card ${finished?'is-finished':live?'is-live':'is-upcoming'}" data-fixture="${esc(f.id)}" aria-label="${esc(label)}"><span class="fixture-side home ${winner===f.home?'winner':''}"><img src="${esc(clubLogo(home))}" alt="" onerror="this.style.display='none'"><strong>${esc(home)}</strong></span><span class="fixture-score">${esc(result)}</span><span class="fixture-side away ${winner===f.away?'winner':''}"><strong>${esc(away)}</strong><img src="${esc(clubLogo(away))}" alt="" onerror="this.style.display='none'"></span><span class="fixture-footer"><span class="fixture-state">${esc(status)}</span><span class="fixture-meta">${esc(f.stage)}${f.group?' · GROUP '+esc(f.group):''}</span><span class="fixture-chevron" aria-hidden="true">›</span></span></button>`;
}
function fixtures(){
 const rounds=[...new Set(state.fixtures.map(f=>f.round))].sort((a,b)=>a-b);
 const groups=new Map(rounds.map(r=>[r,state.fixtures.filter(f=>f.round===r)]));
 // A matchday is current until every one of its fixtures is finished.
 // After the last scheduled fixture, show the latest completed day instead.
 const current=rounds.find(r=>groups.get(r).some(f=>f.status!=='finished'))??rounds.at(-1)??null;
 if((!manualRoundSelection&&!(postMatch&&postMatchMode!=='live'))||!rounds.includes(selectedRound))selectedRound=current;
 const list=groups.get(selectedRound)||[];
 return title('THE COMPETITION','FIXTURES','Follow the season, one matchday at a time.')+(rounds.length?`<div class="md-pills" role="group" aria-label="Select matchday">${rounds.map(r=>{
  const fs=groups.get(r),finished=fs.filter(f=>f.status==='finished').length,complete=finished===fs.length,isCurrent=r===current&&!complete;
  const label=`Matchday ${r}, ${complete?'completed':isCurrent?'current':'upcoming'}, ${finished} of ${fs.length} matches finished`;
  return `<button class="md-pill ${r===selectedRound?'active ':''}${complete?'completed ':''}${isCurrent?'current':''}" data-round="${esc(r)}" aria-pressed="${r===selectedRound}" aria-label="${esc(label)}" ${isCurrent?'aria-current="step"':''}><span>MD${esc(r)}</span><small>${finished}/${fs.length}</small>${complete?'<span class="md-status complete-status"><span aria-hidden="true">✓</span> COMPLETE</span>':isCurrent?'<span class="md-status current-status">CURRENT</span>':''}</button>`;
 }).join('')}</div><h2 class="section-label">MATCHDAY ${esc(selectedRound)}</h2><div class="fixture-list">${list.map(fixtureCard).join('')}</div>`:'<div class="panel content-panel empty">No fixtures yet. The organizer can generate the schedule.</div>');
}
function teams(){const managers=Object.values(state.managers),ownIndex=managers.findIndex(m=>m.id===me.user?.id);if(ownIndex>0)managers.unshift(managers.splice(ownIndex,1)[0]);return title('THE CLUBHOUSE','SQUADS','All managers and their rosters.')+`<div class="squads-list">${managers.map(m=>{let value=state.sold.filter(x=>x.manager_id===m.id).reduce((a,x)=>a+x.price,0);return `<button class="squad-list-card panel glow-card" data-view-squad="${esc(m.id)}"><img src="${esc(clubLogo(m.club))}" alt="" onerror="this.style.display='none'"><span><strong>${esc(m.club||'Awaiting draw')} ${m.id===me.user?.id?'<i>YOU</i>':''}</strong><small>${esc(m.name)} · ${m.players.length} players · squad value ${M(value)}</small></span><b>${M(m.budget)}<small>REMAINING</small></b></button>`}).join('')||'<div class="panel content-panel empty">No squads yet.</div>'}</div>`}
function demoTactics(m){
 if(!['full-32-tactics-v1','groups-32-tactics-v1'].includes(state.demo_seed)||!m.tactics)return '';
 const t=m.tactics,c=window.tacticsConfig,keys=[['Attacking style','attacking_style'],['Build-up','build_up'],['Attacking area','attacking_area'],['Positioning','positioning'],['Defensive style','defensive_style'],['Containment','containment_area'],['Pressuring','pressuring'],['Attack 1','adv_attack_1'],['Attack 2','adv_attack_2'],['Defence 1','adv_defence_1'],['Defence 2','adv_defence_2']];
 return `<section class="panel demo-tactics"><div class="panel-head"><h2>DEMO TACTICS</h2><small>Fictional preset</small></div><div class="demo-tactic-grid">${keys.map(([label,key])=>`<div><small>${esc(label)}</small><b>${esc(c.choices[key][t[key]]?.label||t[key])}</b></div>`).join('')}<div><small>Support range</small><b>${esc(t.support_range)}</b></div><div><small>Defensive line</small><b>${esc(t.defensive_line*10)}</b></div><div><small>Compactness</small><b>${esc(t.compactness)}</b></div></div></section>`;
}
function clubView(){
 const m=state.managers[viewSquadId];if(!m)return teams();
 const slots=formationSlots(m.formation),bench=m.players.filter(id=>!m.lineup.includes(id));
 const subs=bench.map(id=>{const p=player(id);return `<button class="club-sub" data-player="${esc(id)}" aria-label="View ${esc(p.name)}, ${esc(p.position)}"><span class="club-sub-face">${img(p.face,'',p.face_fallback)}</span><span class="club-sub-name">${esc(p.name)}</span><span class="club-sub-position">${esc(p.position)}</span></button>`}).join('');
 return `<div class="club-squad"><div class="toolbar"><button class="btn" data-page="teams">← ALL SQUADS</button>${m.id===me.user?.id?'<button class="btn primary" data-page="squad">EDIT MY LINEUP</button>':''}</div><div class="squad-heading"><img class="squad-crest" src="${esc(clubLogo(m.club))}" alt="" onerror="this.style.display='none'"><div><div class="eyebrow">${esc(m.name)} · ${m.players.length}/16 PLAYERS</div><h1 class="squad-title">${esc(m.club||'SQUAD')}</h1><p>${M(m.budget)} remaining</p></div></div><div class="formation-layout"><section class="club-pitch"><div class="formation-label">${esc(m.formation)} STARTING XI</div><div class="formation-pitch" aria-label="${esc(m.formation)} starting eleven"><div class="pitch-markings" aria-hidden="true"><i></i><b></b><em></em></div>${slots.map((slot,i)=>{let p=player(m.lineup[i]);return `<div class="formation-node" style="left:${(slot.x*100).toFixed(1)}%;top:${(10+80*(formationPitchTop(slot,slots)-8)/84).toFixed(1)}%">${m.lineup[i]?`<button class="formation-player" data-player="${esc(p.id)}" aria-label="View ${esc(p.name)}, ${esc(slot.pos)}">${img(p.face,'formation-face',p.face_fallback)}<span class="formation-name">${esc(p.name)}</span><span class="formation-position">${esc(slot.pos)} <b>${esc(p.ovr)}</b></span></button>`:`<div class="formation-empty"><b>${esc(slot.pos)}</b></div>`}</div>`}).join('')}</div></section><section class="club-bench" aria-labelledby="club-bench-title"><h2 id="club-bench-title">SUBSTITUTES</h2><div class="club-bench-list">${subs||'<p class="hint">No substitutes yet.</p>'}</div></section></div>${demoTactics(m)}</div>`
}

// The server pairs winners in fixture order in each subsequent knockout round.
// Validate existing rounds before showing a path; never invent participants.
function knockoutTree(fixtures){
 const rounds=[...new Set(fixtures.map(f=>f.round))].sort((a,b)=>a-b);
 if(!rounds.length)return null;
 const first=rounds[0],initial=fixtures.filter(f=>f.round===first),count=initial.length;
 if(!Number.isInteger(first)||!count||(count&(count-1)))return {valid:false,rounds};
 const levels=Math.log2(count)+1;
 if(rounds.length>levels)return {valid:false,rounds};
 const result=[];
 for(let level=0;level<levels;level++){
  const round=first+level, expected=count/(2**level),actual=fixtures.filter(f=>f.round===round);
  if(actual.length&&actual.length!==expected)return {valid:false,rounds};
  if(rounds[level]!==undefined&&rounds[level]!==round)return {valid:false,rounds};
  if(actual.length&&level){
   const previous=result[level-1];
   if(previous.some(f=>!f||f.status!=='finished'||!f.winner))return {valid:false,rounds};
   if(actual.some((f,i)=>f.home!==previous[2*i].winner||f.away!==previous[2*i+1].winner))return {valid:false,rounds};
  }
  if(actual.length)result.push(actual);
  else if(!level)result.push(Array(expected).fill(null));
  else {
   // A visual slot can show an already-recorded winner before the next
   // matchday is created. It is not a fixture and cannot be started yet.
   const previous=result[level-1],winner=f=>f?.status==='finished'&&[f.home,f.away].includes(f.winner)?f.winner:null;
   result.push(Array.from({length:expected},(_,i)=>({bracket_placeholder:true,home:winner(previous[2*i]),away:winner(previous[2*i+1])})));
  }
 }
 return {valid:true,levels:result};
}
function bracketRoundLabel(count){return ({16:'Round of 32',8:'Round of 16',4:'Quarter-finals',2:'Semi-finals',1:'Final'})[count]||`Round of ${count*2}`}
function bracketCard(f,side='left',final=false,position=''){
 const placeholder=!f||f.bracket_placeholder,finished=f?.status==='finished',live=f?.status==='live',score=(i)=>finished?(i?f.away_goals:f.home_goals):live&&state.match?.fixture_id===f.id?state.match.score?.[i]:null;
 const row=(uid,i)=>{
  const team=uid?name(uid):'TBD',won=!!uid&&finished&&f.winner===uid,value=score(i),hasScore=value!==null&&value!==undefined;
  return `<span class="bk-row ${side==='right'?'bk-row-right':''} ${won?'won':''}" title="${esc(team)}">${uid?`<img src="${esc(clubLogo(team))}" alt="" onerror="this.hidden=true;this.nextElementSibling.hidden=false"><span class="bk-fallback" hidden>${esc(team)}</span>`:'<span class="bk-tbd">TBD</span>'}<span class="bk-score ${won?'won':''}">${hasScore?esc(value):''}</span></span>`;
 };
 const home=f?.home?name(f.home):'TBD',away=f?.away?name(f.away):'TBD',hs=score(0),as=score(1);
 const penalties=finished&&f.home_penalties!=null&&f.away_penalties!=null?` Shootout ${f.home_penalties}–${f.away_penalties}.`:'';
 const result=finished?`Final score ${hs??'unavailable'}–${as??'unavailable'}.${penalties} ${f.winner?name(f.winner)+' advances. ':''}Open match report.`:live?'Match in progress. Open Match Centre.':'Scheduled. Open lineup preview.';
 const content=row(f?.home,0)+row(f?.away,1);
 return !placeholder?`<button type="button" class="bk-match ${finished?'played':''} ${final?'bk-final':''}" style="${position}" data-fixture="${esc(f.id)}" aria-label="${esc(home+' versus '+away+'. '+result)}" title="${esc(home+' vs '+away)}">${content}</button>`:`<div class="bk-match bk-placeholder ${final?'bk-final':''}" style="${position}" role="group" aria-label="${esc(home+' versus '+away+'. Qualified teams; next round not yet scheduled.')}" title="${esc(home+' vs '+away)}">${content}</div>`;
}
function bracket(){
 const fs=state.fixtures.filter(f=>f.stage==='Knockout'),tree=knockoutTree(fs);
 const heading=title('THE COMPETITION','KNOCKOUT BRACKET','The path to the final.')+competitionToolbar('bracket');
 if(!tree)return heading+'<div class="panel content-panel empty">No knockout bracket yet.</div>';
 if(!tree.valid){
  // Unexpected/imported sequences are shown as recorded, without guessed links.
  return heading+`<p class="bracket-hint">Bracket paths are unavailable for this fixture order. Recorded matches are shown below.</p><div class="bracket-scroll" tabindex="0" role="region" aria-label="Recorded knockout fixtures"><div class="bracket-fallback">${tree.rounds.map(r=>`<section><h2>ROUND ${esc(r)}</h2><div>${fs.filter(f=>f.round===r).map(f=>bracketCard(f)).join('')}</div></section>`).join('')}</div></div>`;
 }
 const levels=tree.levels,depth=levels.length-1,columns=depth*2+1,width=96,gap=22,step=100,top=27,sideMatches=depth?levels[0].length/2:1,height=top+sideMatches*step,treeWidth=columns*width+(columns-1)*gap;
 const coord=(column,index,level)=>({x:column*(width+gap),y:top+(index+.5)*step*(2**level)});
 let paths='';
 for(let level=0;level<depth;level++){
  const perSide=levels[level].length/2;
  for(const side of ['left','right'])for(let i=0;i<perSide;i++){
   const col=side==='left'?level:columns-1-level,parentCol=side==='left'?level+1:columns-2-level;
   const a=coord(col,i,level),b=level===depth-1?{x:parentCol*(width+gap),y:top+sideMatches*step/2}:coord(parentCol,Math.floor(i/2),level+1);
   const x1=side==='left'?a.x+width:a.x,x2=side==='left'?b.x:b.x+width,mid=(x1+x2)/2;
   paths+=`<path d="M ${x1} ${a.y} H ${mid} V ${b.y} H ${x2}" class="${level===depth-1?'bk-link-final':''}"/>`;
  }
 }
 const makeCol=(level,side)=>{
  const matches=levels[level],half=matches.length/2,slice=side==='left'?matches.slice(0,half):matches.slice(half);
  const label=bracketRoundLabel(matches.length);
  return `<section class="bk-col-wrap bk-${side}" aria-label="${esc(label)}"><h2 class="bk-label">${esc(label)}</h2>${slice.map((f,i)=>bracketCard(f,side,false,`top:${coord(0,i,level).y-39}px`)).join('')}</section>`;
 };
 const left=Array.from({length:depth},(_,i)=>makeCol(i,'left')).join('');
 const right=Array.from({length:depth},(_,i)=>makeCol(depth-1-i,'right')).join('');
 const final=levels.at(-1)[0],champion=final?.status==='finished'&&final.winner?name(final.winner):null;
 const finalColumn=`<section class="bk-col-wrap bk-final-col" aria-label="Final"><h2 class="bk-label bk-gold">Final</h2>${bracketCard(final,'left',true,`top:${top+sideMatches*step/2-39}px`)}</section>`;
 return heading+`<p class="bracket-hint">Winners fill the bracket automatically. The next round is scheduled when all matches in the current round finish. Select a match for its lineup or report; scroll sideways to see all rounds.</p><div class="bracket-scroll" tabindex="0" role="region" aria-label="Knockout bracket; scroll horizontally for all rounds"><div class="bracket-columns" style="width:${treeWidth}px;height:${height}px"><svg class="bracket-svg" width="${treeWidth}" height="${height}" aria-hidden="true">${paths}</svg>${left}${finalColumn}${right}</div></div>${champion?`<div class="bracket-champion"><img src="${esc(clubLogo(champion))}" alt="" onerror="this.hidden=true"><span>CHAMPION</span><strong>${esc(champion)}</strong></div>`:''}`;
}
// The goal and assist use lineup artwork; the requested Flaticon PNGs are
// stored locally. Original local artwork remains available as a fallback.
const leaderboardInfo={
 goals:{name:'Top scorers',unit:'Goals',description:'Goals from completed matches.',icon:'/assets/icons/soccer-ball-77569.svg'},
 assists:{name:'Top assists',unit:'Assists',description:'Recorded goal assists from completed matches.',icon:'/assets/icons/soccer-shoe-134061.svg'},
 tackles:{name:'Top tackles',unit:'Tackles',description:'Recorded tackles that win the ball or knock it loose in completed matches.',icon:'/assets/icons/flaticon-player-14241364.png',fallback:'/assets/icons/tackle.svg'},
 saves:{name:'Top saves',unit:'Saves',description:'Saves recorded in completed matches.',icon:'/assets/icons/flaticon-goalie-8011541.png',fallback:'/assets/icons/penalty-save.svg'}
};
function scorers(){
 const info=leaderboardInfo[leaderboardMetric],rows=leaderboardData.metrics[leaderboardMetric]||[],partial=leaderboardData.partial?.[leaderboardMetric];
 const controls=Object.entries(leaderboardInfo).map(([key,item])=>`<button class="leaderboard-filter ${key===leaderboardMetric?'active':''}" data-metric="${key}" aria-label="${item.name}" title="${item.name}" aria-pressed="${key===leaderboardMetric}"><span class="leaderboard-icon ${key}" aria-hidden="true"><img src="${item.icon}" alt="" draggable="false" ${item.fallback?`data-fallback="${item.fallback}" onerror="this.onerror=null;this.src=this.dataset.fallback"`:""}></span></button>`).join('');
 return title('THE COMPETITION',info.name.toUpperCase(),info.description)+`<div class="leaderboard-controls"><button class="btn" data-leaderboard-back>← BACK TO ${currentCompetitionView()==='bracket'?'BRACKET':'TABLE'}</button><div class="leaderboard-filters" role="group" aria-label="Leaderboard category">${controls}</div></div>`+
 (partial?'<p class="leaderboard-note">Some match records are incomplete; actual totals may be higher.</p>':'')+
 (leaderboardLoading?'<div class="panel content-panel empty">Loading leaderboard…</div>':leaderboardError?`<div class="panel content-panel empty">Leaderboard unavailable: ${esc(leaderboardError)}</div>`:rows.length?`<div class="panel table-wrap leaderboard-wrap"><table class="leaderboard-table"><thead><tr><th>#</th><th>Player</th><th>Club</th><th>${esc(info.unit)}</th></tr></thead><tbody>${rows.map((r,i)=>`<tr><td class="rank">${i+1}</td><td><button class="scorer-player" data-player="${esc(r.player_id)}">${img(player(r.player_id).face,'avatar',player(r.player_id).face_fallback)}<strong>${esc(player(r.player_id).name)}</strong></button></td><td><div class="team-cell"><img src="${esc(clubLogo(name(r.manager_id)))}" alt="" onerror="this.style.display='none'"><span>${esc(name(r.manager_id))}</span></div></td><td class="points">${r.value}</td></tr>`).join('')}</tbody></table></div>`:`<div class="panel content-panel empty">No ${esc(info.unit.toLowerCase())} recorded in completed matches yet.</div>`);
}
async function loadScorers(){
 const request=++leaderboardRequest;leaderboardLoading=true;leaderboardError='';if(page==='scorers')render();
 try{const data=await api('/api/leaderboards');await loadPlayers(Object.values(data.metrics).flat().map(r=>r.player_id));if(request!==leaderboardRequest)return;leaderboardData=data;leaderboardLoading=false;if(page==='scorers')render()}
 catch(e){if(request===leaderboardRequest){leaderboardLoading=false;leaderboardError=e.message;leaderboardData={metrics:{},partial:{}};if(page==='scorers')render();alertUser(e.message)}}
}

function watchPermission(){return typeof Notification==='undefined'?'unsupported':Notification.permission}
function watchPermissionText(){
 const status=watchPermission();
 if(status==='granted')return 'Browser alerts enabled on this device. Keep the site open to receive them.';
 if(status==='denied')return 'Browser alerts are blocked. Change this site’s notification permission in your browser settings; in-site alerts still work.';
 if(status==='unsupported')return 'Browser notifications are unavailable here. In-site alerts work while the site is open. On iPhone, add the site to your Home Screen and open it there.';
 return 'Enable browser alerts to be notified when a watchlisted player is nominated. Keep the site open.';
}
function watchlist(){return title('YOUR CLUB','WATCHLIST','Your private list of auction targets.')+(me.user&&own()?`<div class="panel content-panel"><div class="watch-alert-settings"><p>${esc(watchPermissionText())}</p>${watchPermission()==='default'?'<button class="btn small" data-watch-permission>ENABLE BROWSER ALERTS</button>':''}</div><div class="list">${!watchlistReady?'<div class="empty">Your watchlist is unavailable. Reconnect or refresh to try again.</div>':watchIds.map(id=>playerRow(id,`<button class="btn small" ${watchBusy?'disabled':''} data-watch="${esc(id)}">REMOVE</button>`)).join('')||'<div class="empty">Your watchlist is empty. Browse players and use the heart to track them.</div>'}</div></div>`:'<div class="panel content-panel empty">Log in as a registered manager to view your watchlist.</div>')}
async function loadWatchlist(silent=false){
 if(!me.user||!own()){watchlistReady=false;watchIds=[];syncWatchAlert();return false}
 const uid=me.user.id,request=++watchlistRequest;
 try{
  const response=await fetch('/api/my-watchlist',{cache:'no-store',headers:roomCode?{'X-Room-Code':roomCode,'X-Room-Token':roomToken}:{}});
  if(!response.ok||response.headers.get('X-Watchlist-Owner')!==uid)throw Error('Watchlist session changed. Refresh the page.');
  const ids=await response.json();if(request!==watchlistRequest||me.user?.id!==uid||!own())return false;
  if(!Array.isArray(ids))throw Error('Could not load your watchlist.');
  watchIds=ids;watchlistReady=true;await loadPlayers(ids);
  if(request!==watchlistRequest||me.user?.id!==uid)return false;
  syncWatchAlert();if(['watchlist','players','detail'].includes(page))scheduleRender();return true;
 }catch(e){if(request===watchlistRequest){watchlistReady=false;watchIds=[];syncWatchAlert();if(['watchlist','players','detail'].includes(page))scheduleRender()}if(!silent)alertUser('Could not load your watchlist. Please try again.');return false}
}
function askWatchPermission(){
 // Called directly from the user's add/enable click, before any asynchronous work.
 if(watchPermission()!=='default')return;
 try{Promise.resolve(Notification.requestPermission()).then(result=>{
  if(result==='granted')alertUser('Browser alerts enabled. Keep this site open during the auction.');
  else if(result==='denied')alertUser('Browser alerts blocked. In-site watchlist alerts still work.');
  if(page==='watchlist')scheduleRender();
 }).catch(()=>alertUser('Browser alerts unavailable. In-site watchlist alerts still work.'))}catch(e){alertUser('Browser alerts unavailable. In-site watchlist alerts still work.')}
}
function initNotificationWorker(){
 if(!('serviceWorker' in navigator)||!window.isSecureContext)return;
 notificationWorker=navigator.serviceWorker.register('/notification-worker.js').catch(()=>null);
 navigator.serviceWorker.addEventListener('message',e=>{if(e.data?.type==='open-auction'){page='auction';render();window.scrollTo(0,0)}});
}
function syncWatchAlert(notify=false){
 const el=document.querySelector('#watch-alert'),lot=state?.lot;
 const matched=watchlistReady&&me.user&&own()&&lot&&['live','paused'].includes(lot.status)&&watchIds.includes(lot.player_id);
 if(!matched){if(el)el.innerHTML='';watchAlertRendered=null;return}
 const p=player(lot.player_id),key=lot.id+':'+p.name+':'+lot.status;
 if(el&&dismissedWatchLot!==lot.id&&watchAlertRendered!==key){
  el.innerHTML=`<div class="watch-alert-card" role="status"><div><span class="eyebrow">YOUR WATCHLIST</span><strong>${esc(p.name)} is up for auction</strong><p>${lot.status==='paused'?'The auction is currently paused.':'One of your saved players has been nominated.'}</p></div><button class="watch-alert-close" data-watch-alert-close aria-label="Dismiss watchlist alert">×</button><button class="btn primary small" data-watch-alert-open>GO TO AUCTION</button></div>`;
  watchAlertRendered=key;
 }
 if(notify&&lot.status==='live')void notifyWatchLot(lot,p.name,me.user.id);
}
async function notifyWatchLot(lot,playerName,uid){
 if(watchPermission()!=='granted'||!lot?.id||sendingWatchLots.has(uid+':'+lot.id))return;
 const key='watch-alert-sent:'+uid,id=uid+':'+lot.id;
 sendingWatchLots.add(id);
 const send=async()=>{
  try{if(sentWatchLots.has(id)||localStorage.getItem(key)===lot.id)return}catch(e){if(sentWatchLots.has(id))return}
  // Avoid notifying a previous account after a session switch in another tab.
  try{const identity=await api('/api/me');if(identity.user?.id!==uid){watchIds=[];watchlistReady=false;syncWatchAlert();return}}catch(e){return}
  // Recheck after waiting for another tab's lock or worker registration.
  if(me.user?.id!==uid||state?.lot?.id!==lot.id||state.lot.status!=='live'||!watchIds.includes(lot.player_id))return;
  const options={body:`${playerName} is up for auction.`,tag:'watch-lot-'+lot.id,icon:'/assets/silhouette.png',data:{room:roomCode}};
  try{
   let registration=notificationWorker?await notificationWorker:null;
   if(registration&&!registration.active){
    registration=await Promise.race([navigator.serviceWorker.ready,new Promise(resolve=>setTimeout(()=>resolve(null),2000))]);
   }
   if(me.user?.id!==uid||state?.lot?.id!==lot.id||state.lot.status!=='live'||!watchIds.includes(lot.player_id))return;
   if(registration?.active)await registration.showNotification('Watchlist alert',options);
   else{const notice=new Notification('Watchlist alert',options);notice.onclick=()=>{window.focus();page='auction';render();window.scrollTo(0,0);notice.close()}}
   sentWatchLots.add(id);try{localStorage.setItem(key,lot.id)}catch(e){}
  }catch(e){console.warn('Browser watchlist alert unavailable:',e)}
 };
 try{if(navigator.locks?.request)await navigator.locks.request('watch-alert:'+uid,send);else await send()}finally{sendingWatchLots.delete(id)}
}
async function toggleWatch(pid){
 if(watchBusy)return;
 if(!watchlistReady){alertUser('Your watchlist is loading. Try again shortly.');await loadWatchlist(true);return}
 const enabling=!watchIds.includes(pid);
 if(enabling)askWatchPermission();
 watchBusy=true;document.querySelectorAll('[data-watch]').forEach(b=>b.disabled=true);
 try{
  const result=await action('watch',{player_id:pid,enabled:enabling});if(!result)return;
  watchIds=enabling?[...new Set([...watchIds,pid])]:watchIds.filter(x=>x!==pid);
  watchlistReady=true;syncWatchAlert();
  try{localStorage.setItem('watchlist-changed:'+me.user.id,String(Date.now())+Math.random())}catch(e){}
  await loadWatchlist(true);
  if(page==='detail')scheduleRender();
  alertUser(enabling?'Added to your watchlist.':'Removed from your watchlist.');
 }finally{watchBusy=false;document.querySelectorAll('[data-watch]').forEach(b=>b.disabled=!watchlistReady)}
}
window.addEventListener('storage',e=>{if(me.user&&e.key==='watchlist-changed:'+me.user.id)void loadWatchlist(true)});
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&me.user&&own())void loadWatchlist(true)});

function roomSetup(){
 const selection=roomPoolInfo?.selection||state.room_pool||{kind:'all_time'}, countries=roomPoolInfo?.countries||[], leagues=roomPoolInfo?.historical_leagues||[], squads=roomPoolInfo?.league_squads||[], coverage=roomPoolInfo?.coverage;
 const ready=roomPoolInfo?.readiness;
 return `<section class="panel admin-card"><h2>YOUR ROOM</h2><p class="hint">Share this link. Friends join with a name; at least two managers are needed to start the auction.</p><input class="input" id="room-link" readonly aria-label="Room invitation link" value="${esc(location.origin+'/?room='+roomCode)}"><div class="admin-actions"><button class="btn" id="copy-room">COPY ROOM LINK</button><button class="btn" data-draw="one">DRAW NEXT</button><button class="btn" data-draw="all">DRAW ALL</button></div><p class="hint">Club draw uses the bundled historical club list. Clubs are finite; crests are unavailable for some clubs.</p><h2>AUCTION PLAYER POOL</h2><form id="room-pool-form" class="admin-form"><select class="input" name="pool" aria-label="Player pool"><option value="all_time" ${selection.kind==='all_time'?'selected':''}>All-time · players and icons</option><option value="ucl" ${selection.kind==='ucl'?'selected':''}>UCL 2026/27 · selected starters & scorers</option><option value="ucl_extended" ${selection.kind==='ucl_extended'?'selected':''}>UCL 2026/27 · expanded partial squad evidence</option>${squads.map(l=>`<option value="squad:${esc(l)}" ${selection.kind==='league_squad'&&selection.league===l?'selected':''}>${esc(l)} · 2026/27 squad snapshot</option>`).join('')}${leagues.map(l=>`<option value="league:${esc(l)}" ${selection.kind==='historical_league'&&selection.league===l?'selected':''}>${esc(l)} · historical snapshot</option>`).join('')}${countries.map(c=>`<option value="country:${esc(c.name)}" ${selection.kind==='country'&&selection.country===c.name?'selected':''}>${esc(c.name)} · ${c.players} players</option>`).join('')}</select><button class="btn primary">SAVE POOL</button></form><p class="hint">${ready?`${ready.players} players, ${ready.goalkeepers} goalkeepers · ${ready.required_players} players and ${ready.required_goalkeepers} goalkeepers needed to fill ${Object.keys(state.managers).length} squads.${!ready.enough_players||!ready.enough_goalkeepers?' Not enough players or goalkeepers for full squads.':''}`:''} ${esc(ready?.source||'')} UCL pools are incomplete; historical league pools use 2025–26 club intersections. FL26 ratings and club labels may be outdated.</p>${coverage?.kind==='ucl_extended'?`<details><summary>UCL evidence coverage and excluded names</summary><p class="hint">Matching uses FootballSquads. Source of Material is <a href="https://www.footballsquads.co.uk/">http://www.footballsquads.com/</a>. Material: © FootballSquads.com, 1999 -, All Rights Reserved. <a href="https://www.footballsquads.co.uk/tou.htm">Terms</a>.</p><p class="hint">Matchday 3 substitutes (matched / named): ${Object.entries(coverage.bench_coverage).map(([club,c])=>`${esc(club)} ${c.matched}/${c.listed}`).join(' · ')}. These are matchday selections, not appearances.</p><p class="hint">Published squad lists (matched / named): ${Object.entries(coverage.published_squad_coverage).map(([club,c])=>`<a href="${esc(c.source_url)}">${esc(club)} ${c.matched}/${c.listed}</a>`).join(' · ')}. No complete lists were collected for the other clubs.</p><ul>${coverage.unmatched_players.map(p=>`<li>${esc(p.club)} · ${esc(p.name)} — ${esc(p.source)}: ${esc(p.reason)}</li>`).join('')}</ul></details>`:coverage?`<p class="hint">${coverage.matched} of ${coverage.listed} listed entries matched; ${coverage.unmatched} excluded. Source of Material is <a href="https://www.footballsquads.co.uk/">http://www.footballsquads.com/</a>. Material: © FootballSquads.com, 1999 -, All Rights Reserved. <a href="https://www.footballsquads.co.uk/tou.htm">Terms</a>.</p><details><summary>Squad coverage and excluded names</summary><p class="hint">${coverage.clubs.map(c=>`${esc(c.name)}: ${c.matched}/${c.listed}`).join(' · ')}</p><ul>${coverage.unmatched_players.map(p=>`<li>${esc(p.club)} · ${esc(p.name)} — ${esc(p.reason)}</li>`).join('')}</ul></details>`:''}</section>`;
}
function admin(){
 if(!me.is_admin)return title('ORGANIZER','EVENT CONTROL','Organizer access required.');
 return title('ORGANIZER','EVENT CONTROL','Registration, competition and event setup.')+`<div class="admin-grid">${roomCode?roomSetup():`<section class="panel admin-card"><h2>MANAGER REGISTRATION</h2><p class="hint">Register a Discord user ID. Managers must also belong to the event server.</p><form id="register-form" class="admin-form"><input class="input" name="user_id" placeholder="Discord user ID" aria-label="Discord user ID" required><input class="input" name="name" placeholder="Display name" aria-label="Display name" required><button class="btn primary">REGISTER</button></form><div class="admin-actions"><button class="btn" data-draw="one">DRAW NEXT</button><button class="btn" data-draw="all">DRAW ALL</button></div></section>`}<section class="panel admin-card"><h2>COMPETITION SETUP</h2><p class="hint">Fixtures run sequentially. Teams must save their lineups before playing.</p><form id="competition-form" class="admin-form"><select class="input" name="format" aria-label="Competition format"><option value="league">League</option><option value="double">League · home and away</option><option value="groups">Groups → knockout</option><option value="knockout">Knockout</option><option value="playoffs">League → playoffs</option></select><button class="btn primary">CREATE FIXTURES</button></form><div class="admin-actions">${state.fixtures.some(f=>f.stage==='Knockout')?'<p class="hint">Knockout winners advance automatically after each round.</p>':'<button class="btn" data-action="advance">ADVANCE KNOCKOUT ROUND</button>'}</div></section><section class="panel admin-card"><h2>AUCTION QUEUE</h2><p class="hint">${state.queue.length} queued players. Queued lots take priority, then eligible unoffered players follow automatically.</p><div class="admin-actions"><button class="btn" data-page="auction">AUCTION CONTROLS</button><button class="btn" data-page="players">BROWSE PLAYERS</button></div>${state.queue.length?`<div class="queue-list">${state.queue.map((pid,i)=>`<div class="queue-item"><span>${i+1}</span><b>${esc(player(pid).name)}</b><button class="btn small" data-queue-remove="${esc(pid)}" aria-label="Remove ${esc(player(pid).name)} from queue">REMOVE</button></div>`).join('')}</div>`:'<p class="hint">No players in the manual queue.</p>'}</section><section class="panel admin-card"><h2>COMPLETE SQUADS</h2><p class="hint">Preview missing slots before assigning low-rated players at 25M each. This can be undone before matches begin.</p><div class="admin-actions"><button class="btn" id="fill-preview">PREVIEW SQUAD FILL</button>${(state.fills||[]).filter(x=>!x.undone).map(x=>`<button class="btn danger" data-fill-undo="${esc(x.id)}">UNDO FILL ${esc(x.id.slice(0,6))}</button>`).join('')}</div></section><section class="panel admin-card"><h2>EVENT STATUS</h2><div class="admin-status"><div><span>Registered managers</span><b>${Object.keys(state.managers).length}${roomCode?'':'/32'}</b></div><div><span>Players sold</span><b>${state.sold.length}</b></div><div><span>Unsold</span><b>${state.unsold.length}</b></div><div><span>Trading · disabled by default</span><button class="btn small" data-trading="${!state.trades_enabled}">${state.trades_enabled?'DISABLE':'ENABLE'}</button></div></div></section><section class="panel admin-card"><h2>EVENT BACKUP</h2><p class="hint">Download a private snapshot before and after sessions. Keep it secure.</p><div class="admin-actions">${roomCode?'<button class="btn" id="room-export">EXPORT EVENT</button>':'<a class="btn" href="/api/admin/export" download>EXPORT EVENT</a>'}</div><p class="hint">Use a durable database for a real event. The default SQLite database is for local development only.</p></section></div>`;
}

function render(){if(!state)return;syncFloatingAuction();
 const presenceView=page==='auction'?capturePresenceView():null;
 const oldStrip=page==='fixtures'?app.querySelector('.md-pills'):null,oldStripScroll=oldStrip?.scrollLeft||0,oldSelected=oldStrip?.querySelector('[aria-pressed="true"]')?.dataset.round,focusedRound=oldStrip?.contains(document.activeElement)?document.activeElement?.dataset.round:null;
 const oldBracket=page==='standings'?app.querySelector('.bracket-scroll'):null,bracketScroll=oldBracket?.scrollLeft||0,bracketFocus=oldBracket?.contains(document.activeElement)?document.activeElement?.dataset.fixture:null,bracketRegionFocused=oldBracket&&document.activeElement===oldBracket;
 const tableScroll=page==='standings'?Object.fromEntries([...document.querySelectorAll('.standings-scroll')].map(el=>[el.dataset.tableRegion,el.scrollLeft])):{};const sortFocus=page==='standings'&&document.activeElement?.dataset?.standingsSort?{key:document.activeElement.dataset.tableKey,col:document.activeElement.dataset.standingsSort}:null;const previousHistory=page==='detail'?document.querySelector('.profile-history'):null;const preserveHistory=previousHistory?.dataset.historyPlayer===detailId;const historyScroll=preserveHistory?previousHistory.querySelector('.profile-match-list')?.scrollTop:0;const historyFocus=preserveHistory?document.activeElement?.dataset.profileMatch:null;const historyListFocused=preserveHistory&&document.activeElement===previousHistory.querySelector('.profile-match-list');const oldScrollY=window.scrollY;document.querySelector('main').classList.toggle('match-centre',page==='match');document.querySelector('main').classList.toggle('competition-page',['standings','bracket','scorers'].includes(page));const oldCanvas=page==='match'?document.querySelector('#pitch-canvas'):null;document.querySelectorAll('[data-page]').forEach(b=>b.classList.toggle('active',b.dataset.page===page||(b.dataset.page==='standings'&&['bracket','scorers'].includes(page))));document.querySelectorAll('[data-standings-label]').forEach(el=>{el.textContent=state.format==='knockout'?'Knockout bracket':el.dataset.standingsLabel;el.closest('button').classList.toggle('knockout-nav',state.format==='knockout')});document.querySelector('.mobile-admin').hidden=!me.is_admin;document.querySelector('#admin-nav').innerHTML=me.is_admin?'<div class="nav-label second">ORGANIZER</div><button data-page="admin"><span>⚙</span> Event control</button>':'';document.querySelector('#user-area').innerHTML=roomCode?`<a class="login" href="/">${esc(me.user?.name||'ROOM')} · ROOMS</a>`:me.demo&&!me.user?'<button class="login" id="demo-login">DEMO LOGIN</button>':me.user?(me.demo?`<div class="demo-user-switch"><select class="input" id="demo-manager" aria-label="Switch demo manager" title="Switch demo manager">${Object.values(state.managers).map(m=>`<option value="${esc(m.id)}" ${m.id===me.user.id?'selected':''}>Demo ${esc(m.id)} · ${esc(m.club||m.name)}</option>`).join('')}</select><button class="login" id="logout">LOG OUT</button></div>`:`<button class="login" id="logout">${esc(me.user.name)} · LOG OUT</button>`):'<a class="login" href="/auth/login">LOGIN WITH DISCORD ↗</a>';app.innerHTML=({auction,squad,players:playerPage,detail:playerDetails,match:matchPage,fixtures,standings,teams,bracket,scorers,watchlist,club:clubView,admin}[page]||auction)();restorePresenceView(presenceView);if(oldBracket&&app.querySelector('.bracket-scroll'))app.querySelector('.bracket-scroll').scrollLeft=bracketScroll;if(bracketRegionFocused)app.querySelector('.bracket-scroll')?.focus({preventScroll:true});if(bracketFocus)[...app.querySelectorAll('.bracket-scroll [data-fixture]')].find(el=>el.dataset.fixture===bracketFocus)?.focus({preventScroll:true});for(const region of document.querySelectorAll('.standings-scroll'))if(region.dataset.tableRegion in tableScroll)region.scrollLeft=tableScroll[region.dataset.tableRegion];if(sortFocus)[...document.querySelectorAll('[data-standings-sort]')].find(el=>el.dataset.tableKey===sortFocus.key&&el.dataset.standingsSort===sortFocus.col)?.focus({preventScroll:true});if(oldCanvas){const replacement=document.querySelector('#pitch-canvas');if(replacement)replacement.replaceWith(oldCanvas)}if(preserveHistory){const list=document.querySelector('.profile-match-list');if(list)list.scrollTop=historyScroll||0;if(historyListFocused)list?.focus({preventScroll:true});if(historyFocus)[...document.querySelectorAll('[data-profile-match]')].find(el=>el.dataset.profileMatch===historyFocus)?.focus({preventScroll:true});if(window.scrollY!==oldScrollY)window.scrollTo({left:window.scrollX,top:oldScrollY,behavior:'instant'})}if(page==='fixtures'){
 const strip=app.querySelector('.md-pills'),selected=strip?.querySelector('[aria-pressed="true"]');
 if(strip&&selected){
  if(oldStrip)strip.scrollLeft=oldStripScroll;
  const a=strip.getBoundingClientRect(),b=selected.getBoundingClientRect();
  if(!oldStrip||(!manualRoundSelection&&oldSelected!==selected.dataset.round))strip.scrollLeft+=b.left-a.left-(a.width-b.width)/2;
  else if(oldSelected!==selected.dataset.round){if(b.left<a.left)strip.scrollLeft+=b.left-a.left;else if(b.right>a.right)strip.scrollLeft+=b.right-a.right;}
  if(focusedRound)[...strip.querySelectorAll('[data-round]')].find(el=>el.dataset.round===focusedRound)?.focus({preventScroll:true});
 }
 }
 if(page==='match'&&state.match&&state.match.status!=='finished')startPitch()}
async function search(){const params=new URLSearchParams({offset:String(offset)});for(const [k,v] of Object.entries({q:query,era,...filters}))if(v!=='')params.set(k,v);let data=await api('/api/players?'+params);players=data.players;total=data.total;nations=data.nations||[];players.forEach(p=>cache.set(p.id,p));if(offset>=total&&offset>0){offset=0;return search()}render()}

async function showPlayer(id){
 detailReturnPage=page==='scorers'?'scorers':page==='club'?'club':'players';if(page==='scorers'){leaderboardReturnY=window.scrollY;leaderboardReturnPlayer=id}if(page==='club'){squadReturnY=window.scrollY;squadReturnPlayer=id}detailId=id;page='detail';profileHistory=[];profileSelectedMatch=null;profileHistoryStatus='loading';
 const p=await api('/api/players/'+encodeURIComponent(id));cache.set(id,p);if(detailId!==id||page!=='detail')return;render();window.scrollTo(0,0);
 try{const history=await api('/api/players/'+encodeURIComponent(id)+'/matches');if(detailId!==id||page!=='detail')return;profileHistory=history;profileHistoryStatus='ready'}
 catch(e){if(detailId!==id||page!=='detail')return;profileHistoryStatus='error'}render();
}
document.addEventListener('click',async e=>{
 if(e.target.hasAttribute?.('data-player-overlay')){closePostMatchPlayer();return}
 if(e.target.id==='fulltime-notice'&&postMatch&&postMatchMode!=='live'){closeFullTime(false);return}
 const b=e.target.closest('button');if(!b)return;try{
 if(b.hasAttribute('data-presence-demo-toggle')){demoPresenceExamples=!demoPresenceExamples;patchAuctionPresence()}
 else if(b.hasAttribute('data-floating-close'))dismissFloatingAuction();
 else if(b.dataset.floatingQuick!==undefined){const el=b.closest('#floating-auction'),lot=state?.lot;if(el?.dataset.lot===lot?.id)await floatingBid(lot.id,lot.leader?lot.price+Number(b.dataset.increment):lot.price);else alertUser('The auction changed. Check the current player before bidding.')}
 else if(b.hasAttribute('data-watch-alert-close')){dismissedWatchLot=state?.lot?.id;const el=document.querySelector('#watch-alert');if(el)el.innerHTML='';watchAlertRendered=null}
 else if(b.hasAttribute('data-watch-alert-open')){dismissedWatchLot=state?.lot?.id;const el=document.querySelector('#watch-alert');if(el)el.innerHTML='';watchAlertRendered=null;page='auction';render();window.scrollTo(0,0)}
 else if(b.hasAttribute('data-watch-permission'))askWatchPermission();
 else if(b.id==='post-match-next')closeFullTime();
 else if(b.hasAttribute('data-report-close'))closeFullTime(false);
 else if(b.hasAttribute('data-post-player-done'))closePostMatchPlayer();
 else if(b.dataset.postPlayerNav){
  const people=reportParticipants(postMatch),i=people.findIndex(x=>x.uid===postMatchPlayer?.uid&&x.pid===postMatchPlayer?.pid),next=people[i+(b.dataset.postPlayerNav==='next'?1:-1)];
  if(next)showPostMatchPlayer(next.uid,next.pid);
 }else if(b.dataset.reportSection)switchPostMatchSection(b.dataset.reportSection);
 else if(b.dataset.postPlayer)showPostMatchPlayer(b.dataset.postPlayerTeam,b.dataset.postPlayer,b);
 else if(b.dataset.compView){competitionView=b.dataset.compView;page='standings';render()}
 else if(b.dataset.standingsSort){const key=b.dataset.tableKey,col=b.dataset.standingsSort,old=standingsSort[key],scroll=b.closest('.standings-scroll').scrollLeft;standingsSort[key]=old?.key===col?(old.direction==='asc'?{key:col,direction:'desc'}:null):{key:col,direction:'asc'};render();const target=document.querySelector(`[data-table-key="${CSS.escape(key)}"][data-standings-sort="${CSS.escape(col)}"]`);if(target){target.closest('.standings-scroll').scrollLeft=scroll;target.focus({preventScroll:true})}}
 else if(b.dataset.metric){leaderboardMetric=b.dataset.metric;render();document.querySelector(`[data-metric="${CSS.escape(leaderboardMetric)}"]`)?.focus({preventScroll:true})}
 else if(b.hasAttribute('data-leaderboard-back')){page='standings';render();window.scrollTo(0,0)}
 else if(b.hasAttribute('data-profile-back')){page=detailReturnPage;render();if(page==='players'){await search();window.scrollTo(0,0)}else if(page==='club'){window.scrollTo(0,squadReturnY);[...document.querySelectorAll('.club-squad [data-player]')].find(el=>el.dataset.player===squadReturnPlayer)?.focus({preventScroll:true})}else{window.scrollTo(0,leaderboardReturnY);[...document.querySelectorAll('.scorer-player')].find(el=>el.dataset.player===leaderboardReturnPlayer)?.focus({preventScroll:true})}}
 else if(b.dataset.profileMatch){profileSelectedMatch=profileSelectedMatch===b.dataset.profileMatch?null:b.dataset.profileMatch;patchProfileMatchHistory(b.dataset.profileMatch)}else if(b.id==='sale-close'){document.querySelector('#sale-notice').classList.remove('visible');clearTimeout(saleTimer)}else if(b.dataset.lineupSlot!==undefined)pickLineup('slot',Number(b.dataset.lineupSlot));else if(b.dataset.lineupBench!==undefined)pickLineup('bench',Number(b.dataset.lineupBench));else if(b.id==='lineup-reset'){squadDraft=null;squadSelection=null;render()}else if(b.id==='lineup-remove'){if(squadSelection?.location==='slot'){squadDraft.slots[squadSelection.index]=null;squadDraft.dirty=true;squadSelection=null;render()}}else if(b.dataset.viewSquad){viewSquadId=b.dataset.viewSquad;page='club';render();window.scrollTo(0,0)}else if(b.dataset.round){selectedRound=Number(b.dataset.round);manualRoundSelection=true;render()}else if(b.dataset.page){if(b.dataset.page==='admin'&&roomCode){roomPoolInfo=await api('/api/room/pools')}if(b.dataset.page==='scorers'&&page==='standings')competitionView=currentCompetitionView();page=b.dataset.page;if(page==='scorers')leaderboardMetric='goals';if(page==='standings')competitionView=null;if(page==='fixtures'){selectedRound=null;manualRoundSelection=false}render();if(page==='players'){if(me.user&&own())await loadWatchlist();await search()}if(page==='scorers')await loadScorers();if(page==='watchlist')await loadWatchlist();window.scrollTo(0,0)}else if(b.dataset.tab){tab=b.dataset.tab;render()}else if(b.dataset.quick){let l=state.lot;await action('bid',{amount:l.leader?l.price+Number(b.dataset.quick):l.price,lot_id:l.id,key:crypto.randomUUID()})}else if(b.dataset.player)await showPlayer(b.dataset.player);else if(b.dataset.queue)await action('queue_add',{player_id:b.dataset.queue});else if(b.dataset.queueRemove)await action('queue_remove',{player_id:b.dataset.queueRemove});else if(b.dataset.undo){if(confirm('Reverse the most recent sale and refund it?'))await action('undo_sale',{lot_id:b.dataset.undo})}else if(b.dataset.fixture){const f=state.fixtures.find(x=>x.id===b.dataset.fixture);if(f?.status==='scheduled')await showFixtureLineup(f,b);else if(f?.status==='finished'){const report=await api('/api/matches/'+encodeURIComponent(f.id));await showFullTime(report,true,'historical',b)}else if(f?.status==='live'){page='match';render();window.scrollTo(0,0)}}else if(b.dataset.previewPlay){const result=await action('start_match',{fixture_id:b.dataset.previewPlay});if(result){closeFullTime(false);page='match';await receive(await api('/api/state'));render();window.scrollTo(0,0)}}else if(b.dataset.previewSim){const fixtureId=postMatch?.fixture_id;if(fixtureId)await startQuickSim({fixture_id:fixtureId,target:b.dataset.previewSim})}else if(b.dataset.report){let report=await api('/api/matches/'+encodeURIComponent(b.dataset.report));await showFullTime(report,true,'historical',b)}else if(b.dataset.fixtureLineup){const fixture=state.fixtures.find(f=>f.id===b.dataset.fixtureLineup&&f.status==='scheduled');if(fixture)await showFixtureLineup(fixture,b)}else if(b.dataset.nominate){if(confirm('Nominate this player for auction?'))await action('nominate',{player_id:b.dataset.nominate})}else if(b.dataset.action){if(!b.dataset.confirm||confirm(b.dataset.confirm))await action(b.dataset.action)}else if(b.dataset.draw)await action('draw',{all:b.dataset.draw==='all'});else if(b.dataset.speed)await action('speed',{speed:Number(b.dataset.speed)});else if(b.dataset.quickSimFixture){await startQuickSim({fixture_id:b.dataset.quickSimFixture})}else if(b.dataset.quickSimMatch){await startQuickSim({match_id:b.dataset.quickSimMatch})}else if(b.dataset.quickTarget){await startQuickSim({match_id:state.match?.id,target:b.dataset.quickTarget})}else if(b.dataset.start){const result=await action('start_match',{fixture_id:b.dataset.start});if(result){page='match';await receive(await api('/api/state'));render();window.scrollTo(0,0)}}else if(b.dataset.trading)await action('trades_enabled',{enabled:b.dataset.trading==='true'});else if(b.id==='match-editor-open')openMatchEditor();else if(b.id==='match-editor-close')closeMatchEditor();else if(b.id==='match-editor-submit')await submitMatchEditor();else if(b.dataset.matchSlot!==undefined)pickMatch('slot',Number(b.dataset.matchSlot));else if(b.dataset.matchBench!==undefined)pickMatch('bench',Number(b.dataset.matchBench));else if(b.hasAttribute('data-clear-filters')){query='';era='';filters={position:'',nation:'',status:'',min_ovr:'',max_age:'',club:''};offset=0;await search()}else if(b.dataset.pageNumber){offset=(Number(b.dataset.pageNumber)-1)*30;await search();window.scrollTo(0,0)}else if(b.dataset.watch){await toggleWatch(b.dataset.watch)}else if(b.hasAttribute('data-page-prev')){offset=Math.max(0,offset-30);await search()}else if(b.hasAttribute('data-page-next')){offset+=30;await search()}else if(b.dataset.fillUndo){if(confirm('Undo this squad fill and refund all its signings?'))await action('fill_undo',{fill_id:b.dataset.fillUndo})}else if(b.id==='copy-room'){const input=document.querySelector('#room-link');try{await navigator.clipboard.writeText(input.value);alertUser('Room link copied.')}catch(e){input.select();alertUser('Select and copy the room link.')}}else if(b.id==='room-export'){const data=await api('/api/admin/export');const url=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='auction-room.json';a.click();URL.revokeObjectURL(url)}else if(b.id==='demo-login'){await api('/auth/demo/1',{method:'POST'});location.reload()}else if(b.id==='fill-preview'){fillPreview=await api('/api/admin/fill-preview');let count=fillPreview.plan.reduce((n,x)=>n+x.players.length,0);if(!count){alertUser('All squads are full.');return}await loadPlayers(fillPreview.plan.flatMap(x=>x.players));showFillPreview()}else if(b.id==='fill-close'||b.hasAttribute('data-fill-close')){closeFillPreview()}else if(b.id==='fill-confirm'){if(!fillPreview)return;const result=await action('fill_apply',{version:fillPreview.version});if(result)closeFillPreview()}else if(b.id==='logout'){await api('/auth/logout',{method:'POST',headers:{'X-CSRF-Token':me.csrf}});location.reload()}}catch(err){alertUser(err.message)}});
async function saveSquadLineup(form){
 if(lineupSaving||!squadDraft)return;
 const missing=missingTacticAssignment();if(missing){alertUser('Choose eligible players for the selected instruction before saving.');openTacticPicker(missing,squadDraft.tactics[missing]);return}
 const draft=squadDraft,owner=draft.owner,button=form.querySelector('[type="submit"]');
 lineupSaving=true;form.inert=true;form.setAttribute('aria-busy','true');if(button){button.disabled=true;button.textContent='SAVING…'}
 try{
  const result=await action('lineup',{formation:draft.formation,lineup:[...draft.slots],tactics:{...draft.tactics}});
  if(!result)return;
  let refreshFailed=false;
  try{await receive(await api('/api/state'))}catch(e){refreshFailed=true}
  if(page!=='squad'||squadDraft!==draft)return;
  squadDraft=null;squadSelection=null;viewSquadId=owner;page='club';render();window.scrollTo(0,0);
  if(refreshFailed)alertUser('Lineup saved, but the squad could not refresh. Reconnect to see the latest lineup.');
 }finally{lineupSaving=false;if(form.isConnected){form.inert=false;form.removeAttribute('aria-busy');if(button){button.disabled=false;button.textContent='SAVE LINEUP'}}else if(page==='squad'&&squadDraft===draft)render()}
}
document.addEventListener('submit',async e=>{e.preventDefault();const f=e.target, data=new FormData(f);if(f.id==='floating-bid-form'){const lotId=f.closest('#floating-auction')?.dataset.lot;await floatingBid(lotId,Number(data.get('amount')))}if(f.id==='bid-form')await action('bid',{amount:Number(data.get('amount')),lot_id:state.lot.id,key:crypto.randomUUID()});if(f.id==='search-form'){query=data.get('q');era=data.get('era');for(const k of Object.keys(filters))filters[k]=data.get(k)||'';offset=0;await search()}if(f.id==='room-pool-form'){const selected=data.get('pool');try{await api('/api/room/pool',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':me.csrf},body:JSON.stringify(selected==='all_time'?{kind:'all_time'}:selected==='ucl'?{kind:'ucl'}:selected==='ucl_extended'?{kind:'ucl_extended'}:selected.startsWith('squad:')?{kind:'league_squad',league:selected.slice(6)}:selected.startsWith('league:')?{kind:'historical_league',league:selected.slice(7)}:{kind:'country',country:selected.slice(8)})});roomPoolInfo=await api('/api/room/pools');alertUser('Player pool saved.');render()}catch(err){alertUser(err.message)}}if(f.id==='register-form')await action('register',{user_id:data.get('user_id'),name:data.get('name')});if(f.id==='competition-form')await action('create_fixtures',{format:data.get('format')});if(f.id==='lineup-form')await saveSquadLineup(f)});
function showRoomLobby(joining){
 document.body.classList.add('room-lobby');
 document.querySelector('#user-area').innerHTML='';
 app.innerHTML=joining?`<div class="room-welcome panel"><div class="eyebrow">YOUR INVITATION</div><h1>JOIN THE ROOM</h1><p>Enter your name to join. No Discord login required.</p><p class="hint">Room code: ${esc(roomCode)}</p><form id="room-join-form" class="admin-form"><label for="room-name">Your name</label><input class="input" id="room-name" name="name" maxlength="80" required autocomplete="nickname"><button class="btn primary">JOIN ROOM</button></form><p class="hint">Keep this browser's site data to return to the same manager account.</p><a class="login" href="/?room=${encodeURIComponent(roomCode)}&amp;spectator=1">WATCH AS SPECTATOR</a><br><a class="login" href="/">Back to rooms</a></div>`:`<div class="room-welcome panel"><div class="eyebrow">BUILD YOUR CLUB. SHARE THE GAME.</div><h1>YOUR AUCTION ROOM</h1><p>Create a private room and invite your friends, or join with a room code.</p><div class="room-welcome-grid"><form id="room-create-form" class="admin-form"><h2>CREATE A ROOM</h2><label for="host-name">Your name</label><input class="input" id="host-name" name="name" maxlength="80" required autocomplete="nickname"><button class="btn primary">CREATE ROOM</button></form><form id="room-code-form" class="admin-form"><h2>JOIN A ROOM</h2><label for="room-code">Room code or invitation link</label><input class="input" id="room-code" name="code" required><button class="btn">CONTINUE</button></form></div><p class="hint">Your manager access is saved in this browser. Keep your site data to return to your room.</p><a class="login" href="/?legacy=1">OPEN EXISTING DISCORD EVENT</a></div>`;
}
document.addEventListener('submit',async e=>{
 const f=e.target;if(!['room-create-form','room-join-form','room-code-form'].includes(f.id))return;e.preventDefault();
 const data=new FormData(f);const submit=f.querySelector('button[type=submit],button:not([type])');if(submit?.disabled)return;if(submit)submit.disabled=true;
 try{
  if(f.id==='room-code-form'){
   let code=String(data.get('code')||'').trim();try{if(code.includes('://'))code=new URL(code).searchParams.get('room')||''}catch(e){}
   if(!/^[a-f0-9]{20}$/.test(code))throw Error('Enter a valid room code or invitation link.');location.href='/?room='+code;return;
  }
  const bootstrap=await api('/api/rooms/bootstrap');
  const path=f.id==='room-create-form'?'/api/rooms':'/api/rooms/'+encodeURIComponent(roomCode)+'/join';
  const result=await api(path,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':bootstrap.csrf},body:JSON.stringify({name:data.get('name')})});
  localStorage.setItem('auction-room:'+result.code,result.token);location.href='/?room='+result.code;
 }catch(err){alertUser(err.message);if(submit)submit.disabled=false}
});
(async()=>{try{[me,window.formations,window.tacticsConfig]=await (async()=>{if(!roomCode&&!legacyMode){showRoomLobby(false);return []}if(roomCode&&!roomToken&&!spectatorMode){showRoomLobby(true);return []}return Promise.all([api('/api/me'),api('/api/formations'),api('/api/tactics-config')])})();if(!me)return;if(roomCode&&!me.user&&!spectatorMode){showRoomLobby(true);return}let s=await api('/api/state');s.receivedAt=Date.now()/1000;await receive(s);initNotificationWorker();await loadWatchlist(true);connect();let saved;try{saved=sessionStorage.getItem(postMatchStorageKey)}catch(e){}if(saved){try{const report=await api('/api/matches/'+encodeURIComponent(saved));await showFullTime(report,true)}catch(e){try{sessionStorage.removeItem(postMatchStorageKey)}catch(e){}}}}catch(e){app.innerHTML=`<div class="notice">Unable to connect: ${esc(e.message)}</div>`}})();


document.addEventListener('change',async e=>{if(e.target.id==='demo-manager'){try{await api('/auth/demo/'+encodeURIComponent(e.target.value),{method:'POST'});location.reload()}catch(err){alertUser(err.message)}}});
