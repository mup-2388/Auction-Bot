"""Experimental authoritative spatial match adapter, derived from The Better Ball (MIT).

Positions and ball motion are simulated on the server. This is a game model,
not a calibrated representation of real football. See vendor notice and README.
"""
import math
from dataclasses import asdict

import numpy as np

from app.catalog import CATALOG
from app.formations import FORMATIONS
from app.vendor.betterball import pitch
from app.vendor.betterball.analysis.xg import xg as xg_model
from app.vendor.betterball.sim.engine import MatchEngine, State, Flight, DT, FOV, OPEN_BODY

# 90 displayed minutes in three real minutes at 1x: nine model minutes.
# Older spatial-1 matches retain their original 18-minute physical clock.
SIM_PER_REAL = 3
SIM_SECONDS_PER_MINUTE = 6
STEPS_PER_HALF = int(45 * SIM_SECONDS_PER_MINUTE / DT)


def _clamp(x, lo, hi): return max(lo, min(hi, x))


class SpatialEngine(MatchEngine):
    def log(self, etype, player, **kw):
        ev=super().log(etype, player, **kw)
        if player is not None:
            ev['pid']=self.ids[int(player)];ev['uid']=self.uids[int(self.team[player])]
        else:
            ti=ev.get('team_idx');ev['uid']=self.uids[int(ti)] if ti is not None else None
        return ev

    def check_pressure_and_tackles(self):
        s=self.s; i=s.owner
        if i is not None and s.mode=='owned':
            for j in self.opps(self.team[i]):
                if self.is_gk[j] or np.linalg.norm(self.pos[j]-self.pos[i])>1.25:continue
                # A deliberately small, heuristic foul chance. No cards/injuries yet.
                if self.rng.random()<.002:
                    attack=int(self.team[i]); p=self.att(self.pos[i],attack)
                    penalty=p[0]>88.5 and 13.85<p[1]<54.15
                    spot=self.raw(np.array([94.,34.]),attack) if penalty else self.pos[i].copy()
                    self.log('foul',int(j),on=int(i),penalty=penalty,start=self.pos[i].round(2).tolist())
                    self.go_dead('penalty' if penalty else 'free_kick',attack,spot)
                    return
        super().check_pressure_and_tackles()

    def decide(self):
        if self.s.dead_kind=='penalty':
            self.shoot(self.s.owner, penalty=True)
            self.s.dead_kind=None
        else:
            super().decide()

    def shoot(self, i, penalty=False):
        """Shot trajectory and spatial contacts determine the result, not a preselected goal."""
        s=self.s;team=int(self.team[i]);P=self.att(self.pos,team);opp=self.opps(team)
        q=.76 if penalty else xg_model(P[i],P[opp[~self.is_gk[opp]]],header=self.is_header())
        fin=self.a('finishing',i);pressure=max(0.,(3.-self.nearest_opp_dist(i))/3.)
        target_y=34.+self.rng.uniform(-2.8,2.8)+self.rng.normal(0, 1.0+(1-fin)*4.+pressure*1.4)
        aim=self.raw(np.array([106.,target_y]),team)
        ev=self.log('shot',int(i),start=self.pos[i].round(2).tolist(),target=aim.round(2).tolist(),xg=round(float(q),4),set_piece='penalty' if penalty else None, outcome=None)
        self.launch(i,None,aim,False,ev,kind='shot')

    def step_shot(self):
        s=self.s;f=s.flight;team=int(self.team[f.passer]);ball=s.ball
        # Test spatially close defenders rather than moving the goalkeeper to the ball.
        opponents=self.opps(team)
        for j in opponents[np.argsort(np.linalg.norm(self.pos[opponents]-ball,axis=1))]:
            dist=float(pitch.point_segment_distance(self.pos[j][None],ball-s.ball_v*DT,ball)[0]);is_keeper=bool(self.is_gk[j])
            in_box=self.att(ball,int(self.team[j]))[0]<16.5
            radius=2.0 if is_keeper and in_box else .75
            if dist>radius:continue
            if is_keeper:
                chance=_clamp(.45+.4*self.a('keeper',int(j))-(float(np.linalg.norm(s.ball_v))-20)*.008,.3,.88)
                if self.rng.random()<chance:
                    f.event['outcome']='saved';self.log('save',int(j),start=ball.round(2).tolist())
                    self.take(int(j));return
            elif self.rng.random()<.42:
                f.event['outcome']='blocked';self.log('block',int(j),start=ball.round(2).tolist())
                s.flight=None;s.mode='loose';s.last_touch=int(self.team[j]);s.ball_v=self.rng.normal(0,3.,2);return
        B=self.att(ball,team)
        if B[0]>=pitch.LENGTH:
            prev=self.att(ball-s.ball_v*DT,team);alpha=_clamp((pitch.LENGTH-prev[0])/max(B[0]-prev[0],1e-9),0,1)
            goal_y=prev[1]+alpha*(B[1]-prev[1])
            if abs(goal_y-34.)<=pitch.GOAL_WIDTH/2:
                f.event['outcome']='goal';self.score[team]+=1
                self.log('goal',f.passer,start=ball.round(2).tolist(),score=list(self.score))
                s.mode='pause';s.flight=None;s.ball_v[:]=0;s.pause_until=s.t+4.;s.poss_team=1-team
            else:
                f.event['outcome']='off_target';self.go_dead('goal_kick',1-team,self.raw(np.array([5.5,34.]),1-team))



class AttackingSpatialEngine(SpatialEngine):
    """Less time-compressed motion with more purposeful progression and shooting."""
    def decide(self):
        s=self.s
        if s.dead_kind=='penalty':
            self.shoot(s.owner,penalty=True);s.dead_kind=None;return
        i=s.owner;team=int(self.team[i]);P=self.att(self.pos,team)
        V=self.vel*self.attack_dir[team];me=P[i];opp=self.opps(team)
        risk,vision=self.a('risk',i),self.a('vision',i)
        near=self.nearest_opp_dist(i);dead=s.dead_kind is not None
        offside=set() if s.dead_kind in pitch.OFFSIDE_EXEMPT else pitch.offside_players(
            P,self.mates(i),opp,self.att(s.ball,team)[0],i)
        options=[]
        distance=float(pitch.distance_to_goal(me)[0])
        if distance<30 and not dead and not self.is_gk[i]:
            q=xg_model(me,P[opp[~self.is_gk[opp]]],header=self.is_header())
            # In a compressed match, players take plausible sights of goal sooner
            # instead of endlessly recycling the ball at the edge of the area.
            shot=.35+max(0.,30-distance)*.05+q*1.5 + .06*self.a('finishing',i)
            if abs(me[1]-34)>20:shot-=.15
            options.append((shot,'shot',None,None))
        for j in self.mates(i):
            if self.is_gk[j] and not (near<4 and me[0]<40):continue
            if j in offside and self.rng.random()<.9+.09*vision:continue
            targets=[P[j]+V[j]*.6]
            if V[j][0]>2.5 and self.rng.random()<vision:
                targets.append(P[j]+V[j]*.6+V[j]/(np.linalg.norm(V[j])+1e-9)*6)
            for tgt in targets:
                tgt=pitch.clamp_to_pitch(tgt,1.0);d=float(np.linalg.norm(tgt-me))
                if d<4 or d>25+35*vision:continue
                off=0. if dead else self.angle_off(i,self.raw(tgt,team))
                if off>FOV and self.rng.random()>.2+.5*vision:continue
                lane=float(np.min(pitch.point_segment_distance(P[opp],me,tgt)))
                space=float(np.min(np.linalg.norm(P[opp]-tgt,axis=1)))
                safe=min(lane,5)/5*min(space,8)/8
                prog=float(np.clip((tgt[0]-me[0])/40,-.5,1.))
                score=safe*(.65-.15*risk)+prog*(1.05+.5*risk)
                score-=max(0.,d-25)/60
                if tgt[0]>78 and 14<tgt[1]<54:score+=.16
                score-=.3*max(0.,off-OPEN_BODY)/(math.pi-OPEN_BODY)
                options.append((score,'pass',int(j),tgt))
        if not dead and not self.is_gk[i]:
            ahead=[np.linalg.norm(P[o]-me) for o in opp if P[o,0]>me[0]]
            space=min(ahead) if ahead else 30
            carry=.30+.5*min(space,12)/12-(.38 if near<2.5 else 0)-(.28 if me[0]>88 else 0)
            options.append((carry,'carry',None,None))
        if not options:s.decide_at=s.t+.5;return
        scores=np.array([o[0] for o in options]);temp=.05+.12*(1-vision)
        weights=np.exp((scores-scores.max())/temp);weights/=weights.sum()
        _,kind,j,tgt=options[int(self.rng.choice(len(options),p=weights))]
        if kind=='carry':s.decide_at=s.t+.5+self.rng.exponential(.6);return
        if kind=='shot':self.shoot(i)
        else:self.pass_ball(i,j,self.raw(tgt,team),offside=j in offside)
        if s.mode!='dead':s.dead_kind=None

    def step_shot(self):
        s=self.s;f=s.flight
        # A very wide effort may cross the touchline before reaching the goal line.
        if not 0<=s.ball[1]<=pitch.WIDTH and self.att(s.ball,int(self.team[f.passer]))[0]<pitch.LENGTH:
            f.event['outcome']='out';self.ball_out();return
        super().step_shot()

    def shoot(self,i,penalty=False):
        # Accuracy falls with range and pressure; a shot is still resolved by
        # its trajectory, defenders and the moving keeper, not a dice roll goal.
        s=self.s;team=int(self.team[i]);P=self.att(self.pos,team);opp=self.opps(team)
        distance=float(pitch.distance_to_goal(P[i])[0]);fin=self.a('finishing',i)
        pressure=max(0.,(3.-self.nearest_opp_dist(i))/3.)
        q=.76 if penalty else xg_model(P[i],P[opp[~self.is_gk[opp]]],header=self.is_header())
        spread=1.8+distance*.25+(1-fin)*4.+pressure*1.5
        if penalty:spread=2.8+(1-fin)*2.
        target_y=34.+self.rng.normal(0,spread)
        aim=self.raw(np.array([106.,target_y]),team)
        ev=self.log('shot',int(i),start=self.pos[i].round(2).tolist(),target=aim.round(2).tolist(),xg=round(float(q),4),distance=round(distance,1),set_piece='penalty' if penalty else None,outcome=None)
        self.launch(i,None,aim,False,ev,kind='shot')


def _timing(m):
    return (6,12) if m.get('engine_version')=='spatial-1' else (SIM_PER_REAL,SIM_SECONDS_PER_MINUTE)


def _slots(formation):
    rows=sorted(FORMATIONS[formation]['rows'],key=lambda x:x['y'],reverse=True)
    return [(slot,row) for row in rows for slot in row['slots']]


def _profile(pid, role, style):
    from app.simulation import fit
    p=CATALOG[pid];stats=p.get('all_stats') or {};factor=fit(pid,role)
    def attr(key):
        try:return _clamp(float(stats.get(key,p.get('ovr',60)) or p.get('ovr',60))*factor/100,.2,.99)
        except (ValueError,TypeError):return .6
    return {'pace':5.3+3.1*attr('Speed'),'passing':attr('LowPass'),'vision':attr('OffensiveAwareness'),
            'risk':{'counter':.65,'possession':.28}.get(style,.42),'tackling':attr('BallWinning'),
            'finishing':attr('Finishing'),'composure':attr('BallControl'),'keeper':attr('GKReflexes')}


def _configure(engine,m):
    engine.uids=[m['home'],m['away']];engine.ids=[];engine.players=[];bases=[]
    for team,uid in enumerate(engine.uids):
        tactic=m['tactics'][uid];engine.teams[team]['press']={'low':.25,'balanced':.5,'high':.8}.get(tactic.get('press'),.5)
        width={'narrow':.8,'balanced':1.,'wide':1.15}.get(tactic.get('width'),1.)
        for slot_i,(slot,row) in enumerate(_slots(m['formations'][uid])):
            pid=m['lineups'][uid][slot_i];role=slot['pos'];group=row['group'];base=[6. if slot_i==0 else 30.+(1.-row['y'])*44.,34.+(slot['x']-.5)*58.*width]
            engine.ids.append(pid);bases.append(base)
            engine.players.append({'idx':team*11+slot_i,'team_idx':team,'slot':slot_i,'number':slot_i+1,'name':CATALOG[pid]['name'], 'position':role,'role':group,'base':base,'attrs':_profile(pid,role,tactic.get('style'))})
    engine.n=22;engine.team=np.array([0]*11+[1]*11);engine.is_gk=np.array([i in (0,11) for i in range(22)])
    engine.base=np.array(bases,float);engine.pace=np.array([p['attrs']['pace'] for p in engine.players])


def _plain(value):
    if isinstance(value,np.ndarray):return value.tolist()
    if isinstance(value,np.generic):return value.item()
    if isinstance(value,dict):return {str(k):_plain(v) for k,v in value.items()}
    if isinstance(value,(list,tuple,set)):return [_plain(v) for v in value]
    return value


def _serialize(e,steps):
    s=asdict(e.s)
    for key in ('ball','ball_v'):s[key]=getattr(e.s,key).tolist()
    s['pressured']=list(e.s.pressured)
    if e.s.flight:
        s['flight']=asdict(e.s.flight);s['flight']['target']=e.s.flight.target.tolist();s['flight']['start']=e.s.flight.start.tolist()
        # Upstream IDs are local to an in-memory batch; they do not affect physics.
        s['flight']['event'].pop('id',None);s['flight']['event'].pop('freeze_frame',None)
    return _plain({'steps':steps,'rng':e.rng.bit_generator.state,'pos':e.pos,'vel':e.vel,'noise':e.noise,'face':e.face,'attack_dir':e.attack_dir,'state':s,'score':e.score})


def _restore(m):
    raw=m['spatial_private'];cls=SpatialEngine if m.get('engine_version')=='spatial-1' else AttackingSpatialEngine
    e=cls(seed=m['seed']);_configure(e,m)
    e.rng.bit_generator.state=raw['rng'];e.pos=np.array(raw['pos'],float);e.vel=np.array(raw['vel'],float);e.noise=np.array(raw['noise'],float);e.face=np.array(raw['face'],float);e.attack_dir=raw['attack_dir'];e.score=list(raw['score'])
    data=dict(raw['state']);data['ball']=np.array(data['ball'],float);data['ball_v']=np.array(data['ball_v'],float)
    for k in ('no_touch','stunned','runs'):data[k]={int(i):v for i,v in data[k].items()}
    data['pressured']=set(data['pressured']);flight=data.get('flight')
    if flight:
        flight=dict(flight);flight['target']=np.array(flight['target'],float);flight['start']=np.array(flight['start'],float);data['flight']=Flight(**flight)
    e.s=State(**data);e.events=[];e.frames=[]
    return e


def _frame(e):
    return {'players':{uid:[[round(float(x)/105,4),round(float(y)/68,4)] for x,y in e.pos[t*11:t*11+11]] for t,uid in enumerate(e.uids)},
            'ball':[round(float(e.s.ball[0])/105,4),round(float(e.s.ball[1])/68,4)], 'height':round(float(e.s.ball_z),2), 'mode':e.s.mode}


def initialize(m):
    e=AttackingSpatialEngine(seed=m['seed']);_configure(e,m);e.kickoff(0)
    m['spatial_private']=_serialize(e,0);m['world']={'frames':[_frame(e)],'duration':0,'sequence':0};m['engine_version']='spatial-2'


def _translate_events(m, events, previous_pass=None):
    from app import simulation as sim
    sim._stat_defaults(m)
    def completed(ev):
        uid=ev['uid'];m['stats'][uid]['completed_passes']+=1
        receiver=ev.get('receiver',ev.get('recipient'))
        if receiver is not None:
            m.setdefault('spatial_last_pass',{})[uid]={'passer':ev.get('pid'),'receiver':m['lineups'][uid][int(receiver)%11],'time':ev.get('t',0)}
    if previous_pass and previous_pass.get('outcome')=='complete':completed(previous_pass)
    for ev in events:
        kind=ev['type'];uid=ev.get('uid');pid=ev.get('pid');st=m['stats'].get(uid,{})
        pname=CATALOG[pid]['name'] if pid in CATALOG else None
        text=None;extra={}
        if kind=='pass':
            st['passes']+=1
            if ev.get('outcome')=='complete':completed(ev)
            recipient=ev.get('recipient');receiver=CATALOG.get(m['lineups'][uid][recipient%11],{}).get('name','a teammate') if recipient is not None else 'a teammate'
            text=f'{pname} plays a pass towards {receiver}.'
        elif kind=='shot':
            st['shots']+=1;st['xg']=round(st['xg']+ev['xg'],4);text=f"{pname} shoots{' from the penalty spot' if ev.get('set_piece')=='penalty' else ''}!";extra={'xg':ev['xg'],'set_piece':ev.get('set_piece'),'distance':ev.get('distance')}
            last=m.get('spatial_last_pass',{}).get(uid,{})
            if last.get('receiver')==pid and last.get('passer')!=pid and ev.get('t',0)-last.get('time',-999)<12:
                st['xa']=round(st['xa']+ev['xg'],4);extra['assist']=last['passer']
            m.get('spatial_last_pass',{}).pop(uid,None)
        elif kind=='goal':
            m.get('spatial_last_pass',{}).clear()
            st['goals']+=1;st['on_target']+=1;text=f'GOAL! {pname} scores!'
        elif kind=='save':
            st['saves']+=1;other=m['away'] if uid==m['home'] else m['home'];m['stats'][other]['on_target']+=1;text=f'{pname} saves the shot!'
        elif kind=='block':m.get('spatial_last_pass',{}).clear();text=f'{pname} blocks the shot.'
        elif kind=='tackle':
            if ev.get('won'):m.get('spatial_last_pass',{}).clear()
            st['tackles']+=1;text=f'{pname} challenges for the ball.'
        elif kind=='interception':m.get('spatial_last_pass',{}).clear();text=f'{pname} intercepts the pass.'
        elif kind=='offside':text=f'{pname} is caught offside.'
        elif kind=='foul':m.get('spatial_last_pass',{}).clear();st['fouls']+=1;text=f"Foul by {pname}. {'Penalty awarded!' if ev.get('penalty') else 'Free kick awarded.'}"
        elif kind in ('throw_in','corner','goal_kick','free_kick','penalty'):
            m.get('spatial_last_pass',{}).clear()
            if kind=='throw_in':st['throw_ins']+=1
            if kind=='corner':st['corners']+=1
            text={'throw_in':'Throw-in.','corner':'Corner kick.','goal_kick':'Goal kick.','free_kick':'Free kick.','penalty':'Penalty kick.'}[kind]
        elif kind=='kickoff':m.get('spatial_last_pass',{}).clear();text='Kick-off.'
        if text:
            sim.add(m,kind,text,uid,pid,**extra)
            m['events'][-1]['minute']=min(90,int(ev.get('t',0)/_timing(m)[1]))


def advance(s, wall_seconds):
    """Advance by scaled wall seconds; snapshots, events and score come from one world."""
    from app import simulation as sim
    m=s['match'];e=_restore(m);steps=m['spatial_private']['steps']
    rate,seconds_per_minute=_timing(m);half_steps=int(45*seconds_per_minute/DT)
    physical=max(0.,wall_seconds)*rate+m['spatial_private'].get('remainder',0.)
    total=int((physical+1e-9)/DT);remainder=max(0.,physical-total*DT);sample=max(1,total//5)
    frames=[_frame(e)];old_flight=e.s.flight;old_event=old_flight.event if old_flight and old_flight.kind=='pass' else None
    sim._stat_defaults(m)
    penalty_in_progress=e.s.dead_kind=='penalty' or (e.s.flight is not None and e.s.flight.kind=='shot' and e.s.flight.event.get('set_piece')=='penalty')
    for n in range(total):
        if steps==half_steps:
            e.s.period=2;e.attack_dir=[-1,1];e.s.no_touch={};e.s.runs={};e.s.stunned={};e.kickoff(1)
            sim.add(m,'halftime','Half-time. Teams change ends.')
        e.move_players();e.step_ball();steps+=1;e.s.t=steps*DT;m['minute']=min(90,int(steps*DT/seconds_per_minute))
        if e.s.mode=='owned' and e.s.owner is not None:m['stats'][e.uids[int(e.team[e.s.owner])]]['possession_ticks']+=DT
        if m['pending'] and e.s.mode in ('dead','pause'):
            # Apply once the world is dead; slot profiles change for the next play.
            _translate_events(m,e.events,old_event);e.events=[];old_event=None
            sim.apply_subs(m);_configure(e,m)
        if (n+1)%sample==0 or n==total-1:frames.append(_frame(e))
        penalty_in_progress=e.s.dead_kind=='penalty' or (e.s.flight is not None and e.s.flight.kind=='shot' and e.s.flight.event.get('set_piece')=='penalty')
        if steps>=2*half_steps and not penalty_in_progress:break
    _translate_events(m,e.events,old_event)
    m['score']=list(e.score);m['minute']=min(90,int(steps*DT/seconds_per_minute));m['tick']=m['minute']
    m['spatial_private']=_serialize(e,steps);m['spatial_private']['remainder']=remainder;m['world']={'frames':frames,'duration':round(wall_seconds/max(m['speed'],1),3),'sequence':steps}
    if steps>=2*half_steps and not penalty_in_progress:
        sim.finish_match(s,m, int(m['seed'])+steps)
    return True
