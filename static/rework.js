/* Squad and player-profile components adapted from the original AuctionBot
   squad_detail.html, lineup-editor.js and player_detail.html (reference 08da030).
   This version deliberately snaps to the 14 fixed FL26 formation slots. */
function formationSlots(formation) {
  return (window.formations?.[formation]?.rows || []).slice().sort((a,b)=>b.y-a.y)
    .flatMap(row=>row.slots.map(slot=>({...slot,y:row.y})));
}
// Spread each fixed formation row evenly so enlarged portraits and labels stay
// distinct, while keeping the original left-to-right slot order and roles.
function formationPitchTop(slot, slots) {
  const rows=[...new Set(slots.map(s=>s.y))].sort((a,b)=>a-b);
  return 8+84*rows.indexOf(slot.y)/Math.max(1,rows.length-1);
}
function normalizeTactics(raw={}) {
  const t={...window.tacticsConfig.defaults,...raw};
  if(!raw.defensive_style&&raw.press==='low')t.defensive_style='all_out_defence';
  if(!raw.compactness&&raw.width==='narrow')t.compactness=7;
  if(!raw.attacking_style&&raw.style)t.attacking_style=raw.style==='possession'?'possession_game':'counter_attack';
  if(!raw.attacking_area&&raw.width)t.attacking_area=raw.width==='wide'?'wide':'center';
  if(!raw.pressuring&&raw.press)t.pressuring=raw.press==='high'?'aggressive':'conservative';
  if(!raw.defensive_line&&raw.press)t.defensive_line={low:3,balanced:5,high:7}[raw.press]||5;
  return t;
}
function tacticsEditor(t) {
  const cfg=window.tacticsConfig;
  const select=(label,key)=>`<label>${label}<select name="${key}" class="input">${Object.entries(cfg.choices[key]).map(([value,o])=>`<option value="${esc(value)}" ${t[key]===value?'selected':''}>${esc(o.label)}</option>`).join('')}</select><small class="hint">${esc(cfg.choices[key][t[key]]?.desc||'')}</small></label>`;
  const slider=(key)=>{const c=cfg.sliders[key], val=t[key];return `<label>${esc(c.label)} · <b>${key==='defensive_line'?val*10:val}</b><input type="range" name="${key}" min="1" max="10" value="${val}"><small class="hint">${esc(c.desc)}${key==='defensive_line'?' Displayed on a 10–100 scale; FL26 uses 1–10.':''}</small></label>`};
  return `<h3>ATTACKING</h3><div class="tactics-controls">${select('Attacking style','attacking_style')}${select('Build-up','build_up')}${select('Attacking area','attacking_area')}${select('Positioning','positioning')}${slider('support_range')}</div><h3>DEFENSIVE</h3><div class="tactics-controls">${select('Defensive style','defensive_style')}${select('Containment area','containment_area')}${select('Pressuring','pressuring')}${slider('defensive_line')}${slider('compactness')}</div><h3>ADVANCED INSTRUCTIONS</h3><div class="tactics-controls">${select('Attack 1','adv_attack_1')}${select('Attack 2','adv_attack_2')}${select('Defence 1','adv_defence_1')}${select('Defence 2','adv_defence_2')}</div>`;
}
function ensureSquadDraft(m) {
  if (!squadDraft || squadDraft.owner!==m.id) {
    squadDraft={owner:m.id, formation:m.formation, slots:Array.from({length:11},(_,i)=>m.lineup[i]||null), tactics:normalizeTactics(m.tactics), dirty:false};
    squadSelection=null;
  }
  return squadDraft;
}
function squadCard(pid, location, index, label='') {
  if (!pid) return `<button type="button" class="formation-empty" data-lineup-slot="${index}" aria-label="Empty ${esc(label)} slot. Select a player to place here."><span>＋</span><b>${esc(label)}</b></button>`;
  const p=player(pid), chosen=squadSelection?.location===location && squadSelection?.index===index;
  return `<button type="button" draggable="true" class="${location==='slot'?'formation-player':'bench-player'} ${chosen?'selected':''}" data-lineup-${location}="${index}" data-drag-location="${location}" data-drag-index="${index}" aria-pressed="${chosen}" aria-label="${esc(p.name)}, ${esc(p.position)}, ${esc(p.ovr)} overall${label?', '+esc(label)+' slot':''}. Select to move.">
    ${img(p.face,'formation-face',p.face_fallback)}<span class="formation-name">${esc(p.name)}</span><span class="formation-position">${esc(label||p.position)} <b>${esc(p.ovr)}</b></span></button>`;
}
function renderSquad() {
  const m=own();
  if(!m) return title('YOUR CLUB','MY SQUAD','Your team and tactical setup in one place.')+'<div class="panel content-panel empty">Log in and ask an organizer to register you for the event.</div>';
  if(state.match&&state.match.status!=='finished'&&[state.match.home,state.match.away].includes(m.id)) return title('YOUR CLUB','MY SQUAD','Lineup and tactics are locked during a match.')+`<div class="panel content-panel"><p class="hint">Go to Match Centre to request a substitution if your team is playing.</p><div class="list">${m.players.map(x=>playerRow(x)).join('')}</div></div>`;
  const d=ensureSquadDraft(m), slots=formationSlots(d.formation), bench=m.players.filter(id=>!d.slots.includes(id));
  const nodes=slots.map((slot,i)=>`<div class="formation-node" style="left:${(slot.x*100).toFixed(1)}%;top:${(10+80*(formationPitchTop(slot,slots)-8)/84).toFixed(1)}%" data-drop-slot="${i}">${squadCard(d.slots[i],'slot',i,slot.pos)}</div>`).join('');
  const options=(values,selected)=>values.map(x=>`<option value="${esc(x)}" ${selected===x?'selected':''}>${esc(x)}</option>`).join('');
  return `<div class="my-squad-editor"><div class="squad-heading">${m.club?`<img class="squad-crest" src="${esc(clubLogo(m.club))}" onerror="this.style.display='none'" alt="">`:''}<div><div class="eyebrow">YOUR CLUB · ${esc(m.name)}</div><h1 class="squad-title text-3d">${esc(m.club||'MY SQUAD')}</h1><p>${m.players.length}/16 players · ${M(m.budget)} remaining</p></div></div>
  <form id="lineup-form" ${lineupSaving?'inert aria-busy="true"':''}><div class="lineup-toolbar"><label>Formation <select name="formation" id="formation-select" class="input">${options(Object.keys(window.formations||{}),d.formation)}</select></label><span class="lineup-hint">Tap a player, then a slot to move or swap. On desktop, you can also drag.</span><button class="btn primary" type="submit" ${lineupSaving?'disabled':''}>${lineupSaving?'SAVING…':'SAVE LINEUP'}</button><button class="btn" type="button" id="lineup-reset">RESET</button></div>
  <div class="formation-layout"><section class="formation-wrap"><div class="formation-label">${esc(d.formation)} STARTING XI <span>${d.slots.filter(Boolean).length}/11</span></div><div class="formation-pitch" aria-label="${esc(d.formation)} formation pitch"><div class="pitch-markings" aria-hidden="true"><i></i><b></b><em></em></div>${nodes}</div></section>
  <section class="bench-panel panel"><div class="panel-head"><h2>SUBSTITUTES</h2><small>${bench.length} AVAILABLE</small></div><p class="bench-help">Select a player and tap a position on the pitch. Swap starters by selecting two players.</p><div class="bench-grid" data-drop-bench>${bench.length?bench.map((pid,i)=>squadCard(pid,'bench',i)).join(''):'<p class="hint">Your remaining players will appear here.</p>'}</div>${squadSelection?.location==='slot'?'<button type="button" class="btn small" id="lineup-remove">MOVE SELECTED TO BENCH</button>':''}</section></div>
  <section class="panel tactics-panel"><div class="panel-head"><h2>FL26 TACTICS</h2><small>Locked during matches</small></div>${tacticsEditor(d.tactics)}<p class="hint">Instructions are approximations, not the FL26 engine. Advanced roles are assigned automatically; identical slots do not stack.</p></section></form></div>`;
}
function lineupBench() {const m=own();return m ? m.players.filter(id=>!squadDraft.slots.includes(id)) : [];}
function pickLineup(location,index) {
  if(!squadDraft)return;
  const bench=lineupBench(), pid=location==='slot'?squadDraft.slots[index]:bench[index];
  if(!squadSelection){if(pid)squadSelection={location,index,pid};else alertUser('Select a player from the bench first.');render();return;}
  const from=squadSelection;
  if(from.location===location && from.index===index){squadSelection=null;render();return;}
  if(location==='slot' && index===0 && player(from.pid).position!=='GK'){alertUser('Choose a goalkeeper for the goalkeeper slot.');return;}
  if(from.location==='slot' && from.index===0 && !(location==='slot' && index===0) && (!pid || player(pid).position!=='GK')){alertUser('The goalkeeper slot needs another goalkeeper.');return;}
  if(location==='slot'){
    const replaced=squadDraft.slots[index];
    if(from.location==='slot') squadDraft.slots[from.index]=replaced||null;
    squadDraft.slots[index]=from.pid;
  } else if(from.location==='slot') {
    squadDraft.slots[from.index]=pid;
  } else { squadSelection={location,index,pid};render();return; }
  squadDraft.dirty=true;squadSelection=null;render();
}
document.addEventListener('change', e=>{
  if(page!=='squad'||!squadDraft||!e.target.closest('#lineup-form'))return;
  if(e.target.name==='formation')squadDraft.formation=e.target.value;
  else if(window.tacticsConfig.choices[e.target.name]||window.tacticsConfig.sliders[e.target.name])squadDraft.tactics[e.target.name]=window.tacticsConfig.sliders[e.target.name]?Number(e.target.value):e.target.value;
  squadDraft.dirty=true;render();
});
let lineupDrag=null;
document.addEventListener('dragstart',e=>{const el=e.target.closest('[data-drag-location]');if(!el)return;lineupDrag={location:el.dataset.dragLocation,index:Number(el.dataset.dragIndex)};e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('text/plain','lineup');});
document.addEventListener('dragover',e=>{if(lineupDrag&&e.target.closest('[data-drop-slot], [data-drop-bench]'))e.preventDefault();});
document.addEventListener('drop',e=>{
  if(!lineupDrag)return;const slot=e.target.closest('[data-drop-slot]'),bench=e.target.closest('[data-lineup-bench]');
  if(!slot&&!bench){lineupDrag=null;return;}e.preventDefault();
  const start=lineupDrag;lineupDrag=null;squadSelection=null;pickLineup(start.location,start.index);
  if(slot)pickLineup('slot',Number(slot.dataset.dropSlot));else pickLineup('bench',Number(bench.dataset.lineupBench));
});
document.addEventListener('dragend',()=>{lineupDrag=null;});

const ATTRIBUTE_GROUPS=[['Pace',['Speed','Acceleration']],['Shooting',['OffensiveAwareness','Finishing','Heading','PlaceKicking','KickingPower']],['Passing',['LowPass','LoftedPass','Curl']],['Dribbling',['Dribbling','BallControl','TightPossession','Balance']],['Defending',['DefensiveAwareness','BallWinning','Aggression']],['Physical',['PhysicalContact','Stamina','Jump']],['Goalkeeping',['GKAwareness','GKCatching','GKClearing','GKReflexes','GKReach']]];
const prettyStat=k=>k.replace(/([a-z])([A-Z])/g,'$1 $2').replace(/^GK /,'GK ');
function radar(p){
  const keeper=p.position==='GK',keys=keeper?['AWA','CAT','CLR','REF','REA','SPD']:['PAC','SHO','PAS','DRI','DEF','PHY'];
  const source=keeper?p.all_stats:p.stats, fields=keeper?['GKAwareness','GKCatching','GKClearing','GKReflexes','GKReach','Speed']:keys.map(k=>k.toLowerCase());
  const values=fields.map(k=>source?.[k]==null?NaN:Number(source[k]));
  if(values.some(x=>!Number.isFinite(x)||x<=0))return '<div class="radar-missing">Card attributes unavailable</div>';
  const point=(r,i)=>{const a=(-120+i*60)*Math.PI/180;return [160+Math.cos(a)*r,160+Math.sin(a)*r]};
  const polygon=r=>keys.map((_,i)=>point(r,i).map(n=>n.toFixed(1)).join(',')).join(' ');
  const shape=values.map((v,i)=>point(108*Math.max(0,Math.min(99,v))/99,i).map(n=>n.toFixed(1)).join(',')).join(' ');
  return `<svg class="profile-radar" viewBox="0 0 320 320" role="img" aria-label="${esc(keys.map((k,i)=>`${k.toUpperCase()} ${values[i]}`).join(', '))}">${[108,86,64,42,20].map(r=>`<polygon points="${polygon(r)}" fill="rgba(46,204,113,.07)" stroke="rgba(180,220,190,.22)"/>`).join('')}${keys.map((_,i)=>{let [x,y]=point(108,i);return `<line x1="160" y1="160" x2="${x}" y2="${y}" stroke="rgba(180,220,190,.2)"/>`}).join('')}<polygon points="${shape}" fill="rgba(46,204,113,.28)" stroke="#9be3b0" stroke-width="2" stroke-dasharray="5 4"/>${keys.map((k,i)=>{let [x,y]=point(139,i);return `<text x="${x}" y="${y-3}" text-anchor="middle" class="radar-label">${esc(k.toUpperCase())}</text><text x="${x}" y="${y+15}" text-anchor="middle" class="radar-value">${values[i]}</text>`}).join('')}</svg>`;
}
function playerDetails(){
  const p=player(detailId);if(!p.all_stats)return '<div class="loading">Loading player…</div>';
  const sale=[...state.sold].reverse().find(x=>x.player_id===p.id),owner=sale&&state.managers[sale.manager_id];
  const attrs=p.all_stats||{};
  const ordered=p.position==='GK'?[ATTRIBUTE_GROUPS.at(-1),...ATTRIBUTE_GROUPS.slice(0,-1)]:ATTRIBUTE_GROUPS.filter(([group])=>group!=='Goalkeeping');
  const groups=ordered.map(([group,keys])=>{
    const rows=keys.filter(k=>Number.isFinite(Number(attrs[k]))&&attrs[k]!=null).map(k=>{const v=Number(attrs[k]);return `<div class="stat-bar-row"><span class="stat-bar-label">${esc(prettyStat(k))}</span><span class="stat-bar-track"><span class="stat-bar-fill" style="width:${Math.min(100,Math.max(0,v))}%"></span></span><b class="stat-bar-val">${esc(v)}</b></div>`}).join('');
    return rows?`<div class="stat-group"><h3>${esc(group)}</h3>${rows}</div>`:'';
  }).join('');
  const pr=p.position_ratings||{}, pos=['LW','ST','CF','RW','LM','CAM','RM','CM','CDM','LWB','LB','CB','RB','RWB','GK'];
  return `<div class="profile-actions"><button class="btn" data-profile-back>← BACK TO ${detailReturnPage==='scorers'?esc(leaderboardInfo[leaderboardMetric].name.toUpperCase()):detailReturnPage==='club'?'SQUAD':'PLAYERS'}</button>${me.user?`<button class="btn" data-watch="${esc(p.id)}">♡ WATCHLIST</button>`:''}</div>
  <section class="player-hero"><div class="player-hero-content"><div class="player-hero-left">${img(p.face,'player-hero-face',p.face_fallback)}<div><div class="eyebrow">PLAYER PROFILE · ${esc(p.era==='icon'?'ICON':'PLAYER')}</div><h1 class="player-hero-name text-3d">${esc(p.name)}</h1><div class="player-hero-meta"><span class="profile-ovr">${esc(p.ovr)} OVR</span><span>${esc(p.position)}</span><span>${esc(p.country||'')}</span>${owner?`<span>${esc(owner.club||owner.name)} · ${M(sale.price)}</span>`:'<span>AVAILABLE / NOT SOLD</span>'}</div><p class="hint">ID ${esc(p.id)}${p.playing_style?' · '+esc(p.playing_style):''}</p>${p.position==='GK'?'<p class="hint">GK radar: awareness, catching, clearing, reflexes, reach and speed.</p>':''}</div></div>${radar(p)}</div></section>
  <section class="panel profile-panel profile-history" data-history-player="${esc(detailId)}"><div class="profile-history-heading"><div><span class="profile-history-kicker">PLAYER PERFORMANCE</span><h2>MATCH HISTORY</h2></div><span class="profile-history-badge">MATCHDAY</span></div><p class="profile-history-intro">Completed appearances · Select a match to explore the recorded breakdown.</p><div class="profile-history-content">${profileMatchHistory()}</div></section><div class="profile-grid"><section class="panel profile-panel"><h2>ATTRIBUTES</h2>${groups||'<p class="empty">Detailed attributes unavailable.</p>'}</section><div class="profile-aside"><section class="panel profile-panel"><h2>PLAYER INFORMATION</h2><div class="profile-facts"><div><small>NATIONALITY</small><strong>${esc(p.country||'—')}</strong></div><div><small>AGE</small><strong>${esc(p.age||'—')}</strong></div><div><small>HEIGHT</small><strong>${p.height?esc(p.height)+' cm':'—'}</strong></div><div><small>FOOT</small><strong>${esc(p.foot||'—')}</strong></div></div><p class="hint">${esc(p.data_note)}</p></section><section class="panel profile-panel"><h2>POSITION COMPATIBILITY</h2><p class="hint">Natural and familiar positions from the reference player data.</p><div class="position-chips">${pos.filter(k=>pr[k]||p.position===k).map(k=>`<span class="position-compat ${pr[k]>=2||p.position===k?'natural':'familiar'}">${esc(k)}</span>`).join('')||'No position ratings available.'}</div></section><section class="panel profile-panel"><h2>SKILLS</h2><p class="profile-skills">${(p.skills||[]).length?p.skills.map(x=>esc(prettyStat(x))).join(' · '):'No skills listed.'}</p></section></div></div>`;
}
