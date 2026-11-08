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
from app.vendor.betterball.sim.engine import MatchEngine, State, Flight, DT, BALL_DECEL, FOV, OPEN_BODY, TURN_PRESSED, TURN_ON_BALL, TURN_OFF_BALL

# Three model seconds per real second at 1x. Spatial-2/3 use nine model
# minutes; spatial-4/5/6 use 7.2. Spatial-1 retains 18 model minutes.
SIM_PER_REAL = 3
SIM_SECONDS_PER_MINUTE = 6
STEPS_PER_HALF = int(45 * SIM_SECONDS_PER_MINUTE / DT)


def _clamp(x, lo, hi): return max(lo, min(hi, x))


class SpatialEngine(MatchEngine):
    def _penalty_area(self, p):
        # Preserve the original rule for matches already using older engines.
        return p[0]>88.5 and 13.85<p[1]<54.15

    def _shot_distance_adjustment(self, distance):
        return 0.

    def _penalty_spot_x(self):
        return 94.03

    def turn_bodies(self):
        if not getattr(self,'quick_calculation',False):
            return super().turn_bodies()
        # Identical body-turn equations without a NumPy scalar clip for every
        # player on every fixed physics step. The full motion still runs.
        s=self.s;speed=np.linalg.norm(self.vel,axis=1)
        for i in range(self.n):
            if s.mode=='owned' and s.owner==i:
                goal=self.raw(np.array([105.0,34.0]),self.team[i])
                d=self.vel[i] if speed[i]>1.5 else goal-self.pos[i]
                rate=TURN_PRESSED if self.nearest_opp_dist(i)<2.5 else TURN_ON_BALL
            else:
                d=self.vel[i] if speed[i]>3.5 else s.ball-self.pos[i]
                rate=TURN_OFF_BALL
            want=math.atan2(d[1],d[0]);diff=(want-self.face[i]+math.pi)%(2*math.pi)-math.pi
            step=rate*DT;self.face[i]+=float(_clamp(diff,-step,step))

    def log(self, etype, player, **kw):
        if etype == 'save' and self.s.flight and self.s.flight.kind == 'shot':
            kw['penalty_save'] = self.s.flight.event.get('set_piece') == 'penalty'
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
                    penalty=self._penalty_area(p)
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
            # Shootout keepers must commit from the line; use a narrower
            # contact envelope than the moving keeper in open play.
            radius=(1.0 if getattr(self,'shootout_kick',False) else 2.0) if is_keeper and in_box else .75
            if dist>radius:continue
            if isinstance(self,SituationalMatchEngine):
                # One save/block attempt per player per shot, not a new dice
                # roll on every 0.1-second frame while the ball is in reach.
                attempted=f.event.setdefault('_attempted',[])
                if int(j) in attempted:continue
                attempted.append(int(j))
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
        shot_range=33 if isinstance(self,MatchdayEngine) else 30
        if distance<shot_range and not dead and not self.is_gk[i]:
            q=xg_model(me,P[opp[~self.is_gk[opp]]],header=self.is_header())
            # In a compressed match, players take plausible sights of goal sooner
            # instead of endlessly recycling the ball at the edge of the area.
            shot=(.30 if isinstance(self,StagedMatchEngine) else .43 if isinstance(self,MatchdayEngine) else .35)+max(0.,30-distance)*.055+q*1.5 + .06*self.a('finishing',i)
            if abs(me[1]-34)>20:shot-=.15
            options.append((shot,'shot',None,None))
        for j in self.mates(i):
            if self.is_gk[j] and not (near<4 and me[0]<40):continue
            if j in offside and self.rng.random()<(.97 if isinstance(self,TacticalMatchEngine) else .9+.09*vision):continue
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
                if isinstance(self,TacticalMatchEngine):
                    t=self.tactics_for(team);ad={t['adv_attack_1'],t['adv_attack_2']}
                    if t['build_up']=='long_pass':score+=min(d,55)*.006
                    else:score-=max(0,d-18)*.008
                    if t['attacking_style']=='possession_game':score+=.15*safe-.12*prog
                    if t['attacking_area']=='wide':score+=.12*abs(tgt[1]-34)/34
                    if 'tiki_taka' in ad:score-=max(0,d-12)*.009
                    if isinstance(self,MatchRealismEngine) and 'centering_targets' in ad and abs(me[1]-34)>15 and me[0]>55 and self.players[j]['role']=='FWD' and tgt[0]>80 and 17<tgt[1]<51:score+=.35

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



class MatchdayEngine(AttackingSpatialEngine):
    """Matchday pacing, basic referee decisions and physically resolved restarts."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.dismissed_ids=set();self.bookings={};self.kickoff_until=0.;self.kickoff_anchors=None

    def mates(self,i):
        return [j for j in super().mates(i) if self.ids[j] not in self.dismissed_ids]

    def opps(self,team):
        return np.array([j for j in super().opps(team) if self.ids[j] not in self.dismissed_ids],dtype=int)

    def _park_dismissed(self):
        for i,pid in enumerate(self.ids):
            if pid in self.dismissed_ids:
                self.pos[i]=[-100.,-100.];self.vel[i]=0

    def kickoff(self,team):
        # The upstream kickoff selects from all slots. Ensure dismissed players
        # cannot be the taker or participate in later phases.
        super().kickoff(team)
        if self.ids[self.s.owner] in self.dismissed_ids:
            striker=max((i for i in range(self.n) if self.team[i]==team and not self.is_gk[i] and self.ids[i] not in self.dismissed_ids),key=lambda i:self.base[i,0])
            self.pos[striker]=pitch.CENTER+np.array([-.6*self.attack_dir[team],0]);self.gain(striker,quiet=True)
            self.events[-1]['player']=striker;self.events[-1]['pid']=self.ids[striker]
        self._park_dismissed();self.s.decide_at=self.s.t+2.0
        self.kickoff_until=self.s.t+5.;self.kickoff_anchors=self.pos.copy()

    def team_targets(self,team):
        if self.kickoff_anchors is not None and self.s.t<self.kickoff_until:
            idx=np.where(self.team==team)[0];target=self.kickoff_anchors[idx].copy();cap=np.full(len(idx),1.8)
            if self.s.mode=='owned' and self.s.owner in idx:
                k=int(np.where(idx==self.s.owner)[0][0]);target[k]=self.pos[self.s.owner]
        else:
            idx,target,cap=super().team_targets(team)
            if self.s.mode=='owned' and self.s.poss_team==team:
                opponents=self.opps(team);P=self.att(self.pos,team)
                line=max(float(np.sort(P[opponents,0])[-2]),float(self.att(self.s.ball,team)[0]),52.5)
                T=self.att(target,team)
                for k,i in enumerate(idx):
                    if i in self.s.runs:T[k,0]=min(T[k,0],line-1.)
                target=self.raw(T,team)
        for k,i in enumerate(idx):
            if self.ids[i] in self.dismissed_ids:target[k]=self.pos[i];cap[k]=0.
        return idx,target,cap

    def move_players(self):
        super().move_players();self._park_dismissed()

    def go_dead(self,kind,team,spot):
        super().go_dead(kind,team,spot)
        if self.ids[self.s.dead_taker] in self.dismissed_ids:
            choices=[i for i in range(self.n) if self.team[i]==team and self.ids[i] not in self.dismissed_ids and (kind=='goal_kick' or not self.is_gk[i])]
            self.s.dead_taker=min(choices,key=lambda i:np.linalg.norm(self.pos[i]-spot))

    def check_pressure_and_tackles(self):
        s=self.s;i=s.owner
        if i is not None and s.mode=='owned':
            for j in self.opps(self.team[i]):
                if self.is_gk[j] or np.linalg.norm(self.pos[j]-self.pos[i])>1.25:continue
                attack=int(self.team[i]);p=self.att(self.pos[i],attack)
                penalty=self._penalty_area(p)
                if self.rng.random()<((.08 if penalty else .02) if isinstance(self,StagedMatchEngine) else (.035 if penalty else .0075)):
                    spot=self.raw(np.array([94.,34.]),attack) if penalty else self.pos[i].copy()
                    self.log('foul',int(j),on=int(i),penalty=penalty,start=self.pos[i].round(2).tolist())
                    # Cards are heuristic; an actual dismissal removes the slot.
                    r=self.rng.random();pid=self.ids[j]
                    if r<.003:
                        self.dismissed_ids.add(pid);self.log('red_card',int(j),reason='serious foul')
                    elif r<.20:
                        self.bookings[pid]=self.bookings.get(pid,0)+1;self.log('yellow_card',int(j))
                        if self.bookings[pid]>=2:
                            self.dismissed_ids.add(pid);self.log('red_card',int(j),reason='second yellow')
                    self._park_dismissed();self.go_dead('penalty' if penalty else 'free_kick',attack,spot);return
        # Skip SpatialEngine's older foul draw while keeping its tackle logic.
        MatchEngine.check_pressure_and_tackles(self)

    def pass_ball(self,i,j,target,offside=False):
        # Riskier passes near the touchline can run out; the boundary, not
        # an event lottery, determines the resulting throw-in.
        if not (isinstance(self,ThrowInMatchEngine) and self.s.dead_kind=='throw_in') and min(target[1],pitch.WIDTH-target[1])<18 and self.rng.random()<.32:
            target=target.copy();target[1]+=self.rng.uniform(5,15)*(-1 if target[1]<34 else 1)
        super().pass_ball(i,j,target,offside)

    def take(self,i):
        s=self.s;f=s.flight
        if f is not None and f.kind=='shot' and f.event.get('outcome')=='saved' and self.rng.random()<.5:
            # Keeper parries away from goal. If the ball crosses the goal line,
            # ball_out awards a corner based on the defender's last touch.
            s.flight=None;s.mode='loose';s.owner=None;s.last_touch=int(self.team[i]);s.ball_z=0
            attack=1-int(self.team[i]);side=-1 if self.rng.random()<.5 else 1
            target=self.raw(np.array([105.5,34.+side*6.]),attack)
            direction=target-s.ball;direction/=np.linalg.norm(direction)+1e-9
            s.ball_v=direction*self.rng.uniform(7.,11.);s.no_touch={int(i):s.t+1.5}
            return
        super().take(i)



class StagedMatchEngine(MatchdayEngine):
    """Calmer shapes, two-pass kickoff build-up, and staged restarts."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.kickoff_passes=0;self.kickoff_team=None;self.restart_info=None

    def kickoff(self,team):
        super().kickoff(team);self.kickoff_team=team;self.kickoff_passes=2
        self.kickoff_until=self.s.t+36.

    def _kickoff_protected(self):
        return self.kickoff_passes>0 and self.s.t<self.kickoff_until and self.s.poss_team==self.kickoff_team

    def gain(self,i,quiet=False):
        if self.kickoff_team is not None and self.team[i]!=self.kickoff_team:self.kickoff_passes=0
        super().gain(i,quiet)

    def take(self,i):
        f=self.s.flight;team=int(self.team[i]);is_pass=f is not None and f.kind=='pass'
        if self._kickoff_protected() and is_pass:
            if team==self.kickoff_team and team==self.team[f.passer]:self.kickoff_passes-=1
            elif team!=self.kickoff_team:self.kickoff_passes=0
        super().take(i)

    def decide(self):
        s=self.s
        if self._kickoff_protected() and s.mode=='owned' and not s.dead_kind:
            i=s.owner;team=int(self.team[i]);P=self.att(self.pos,team);opp=self.opps(team)
            candidates=[j for j in self.mates(i) if not self.is_gk[j] and 4<np.linalg.norm(P[j]-P[i])<32]
            if candidates:
                # A short, spatially valid pass starts a measured build-up.
                offside=pitch.offside_players(P,self.mates(i),opp,self.att(s.ball,team)[0],i)
                safe=[j for j in candidates if j not in offside]
                if safe:
                    j=min(safe,key=lambda x:np.linalg.norm(P[x]-P[i]))
                    self.pass_ball(i,j,self.pos[j].copy());return
        super().decide()

    def team_targets(self,team):
        s=self.s;idx=np.where(self.team==team)[0];P=self.att(self.pos,team);B=self.att(s.ball,team)
        active=[k for k,i in enumerate(idx) if self.ids[i] not in self.dismissed_ids]
        # At a dead ball, players hold shape while the assigned taker approaches.
        if s.mode in ('dead','restart_wait'):
            target=self.pos[idx].copy();cap=np.full(len(idx),1.2)
            if s.mode=='dead' and s.dead_taker is not None and self.team[s.dead_taker]==team:
                k=int(np.where(idx==s.dead_taker)[0][0]);target[k]=s.ball;cap[k]=5.
            return idx,target,cap
        if self._kickoff_protected() and self.kickoff_anchors is not None:
            target=self.kickoff_anchors[idx].copy();cap=np.full(len(idx),1.5)
            if s.mode=='flight' and s.flight is not None and s.flight.recipient is not None and self.team[s.flight.recipient]==team:
                k=int(np.where(idx==s.flight.recipient)[0][0]);target[k]=s.flight.target;cap[k]=self.pace[idx[k]]
            elif s.mode=='loose' and team==self.kickoff_team:
                field=[k for k in active if not self.is_gk[idx[k]]]
                if field:
                    k=min(field,key=lambda x:np.linalg.norm(self.pos[idx[x]]-s.ball));target[k]=s.ball;cap[k]=self.pace[idx[k]]
        else:
            base=self.base[idx];shape=base.copy();shape[:,0]+=np.clip((B[0]-52.5)*.30,-16,16)
            shape[:,1]=34+(base[:,1]-34)+np.clip((B[1]-34)*.12,-4,4)
            in_poss=s.poss_team==team and s.mode!='loose'
            opp=self.opps(team)
            if in_poss:
                line=max(float(np.sort(P[opp,0])[-2]),float(B[0]),52.5)
                shape[:,0]=np.minimum(shape[:,0],line-1.)
            shape[:,0]=np.clip(shape[:,0],1,104);shape[:,1]=np.clip(shape[:,1],1,67)
            # Keep the goalkeeper connected to the goal, not the midfield block.
            gk=next(k for k,i in enumerate(idx) if self.is_gk[i])
            shape[gk]=[min(8.,1.+max(0.,B[0])*.10),34+np.clip((B[1]-34)*.18,-7,7)]
            target=self.raw(shape,team);cap=np.full(len(idx),3.4)
            if s.mode=='owned' and s.owner is not None:
                if self.team[s.owner]==team:
                    k=int(np.where(idx==s.owner)[0][0]);target[k],cap[k]=self.dribble_target(s.owner)
                else:
                    field=[k for k in active if not self.is_gk[idx[k]]]
                    if field:
                        k=min(field,key=lambda x:np.linalg.norm(self.pos[idx[x]]-s.ball))
                        press=self.teams[team]['press'];distance=np.linalg.norm(self.pos[idx[k]]-s.ball)
                        if distance<24+12*press:target[k]=s.ball;cap[k]=self.pace[idx[k]]*(.85+.15*press)
            if s.mode=='flight' and s.flight is not None and s.flight.kind=='pass':
                f=s.flight
                if f.recipient is not None and self.team[f.recipient]==team:
                    k=int(np.where(idx==f.recipient)[0][0]);target[k]=f.target;cap[k]=self.pace[idx[k]]
                elif self.team[f.passer]!=team:
                    field=[k for k in active if not self.is_gk[idx[k]]]
                    if field:
                        if getattr(self,'quick_calculation',False):
                            distances=pitch.point_segment_distance(self.pos[idx[field]],s.ball,f.target)
                            nearest=int(np.argmin(distances));k=field[nearest];distance=distances[nearest]
                        else:
                            k=min(field,key=lambda x:pitch.point_segment_distance(self.pos[idx[x]][None],s.ball,f.target)[0])
                            distance=pitch.point_segment_distance(self.pos[idx[k]][None],s.ball,f.target)[0]
                        if distance<5:
                            line=f.target-s.ball;fraction=np.clip(((self.pos[idx[k]]-s.ball)@line)/(line@line+1e-9),0,1)
                            target[k]=s.ball+fraction*line;cap[k]=self.pace[idx[k]]
            if s.mode=='loose':
                field=[k for k in active if not self.is_gk[idx[k]]]
                if field:
                    k=min(field,key=lambda x:np.linalg.norm(self.pos[idx[x]]-s.ball));target[k]=s.ball;cap[k]=self.pace[idx[k]]
        for k,i in enumerate(idx):
            if self.ids[i] in self.dismissed_ids:target[k]=self.pos[i];cap[k]=0.
        return idx,target,cap

    def go_dead(self,kind,team,spot):
        s=self.s;out_start=s.ball.copy()
        # Keep the ball beyond the boundary for the buffered visual to finish;
        # the restart itself teleports it to the legal spot later.
        if not pitch.in_bounds(s.ball):
            v=s.ball_v;speed=np.linalg.norm(v)
            if speed>1e-6:s.ball=s.ball+v/speed*2.0
        self.restart_info={'kind':kind,'team':int(team),'spot':spot.tolist(),'out_start':out_start.tolist()}
        s.mode='restart_wait';s.owner=None;s.flight=None;s.ball_v=np.zeros(2);s.ball_z=0;s.dead_kind=kind;s.poss_team=int(team)

    def activate_restart(self):
        info=self.restart_info;self.restart_info=None
        super().go_dead(info['kind'],info['team'],np.array(info['spot'],float))
        if info['kind']=='goal_kick':
            self.pos[self.s.dead_taker]=self.s.ball.copy();self.vel[self.s.dead_taker]=0.



class BalancedMatchEngine(StagedMatchEngine):
    """Active compact defending and physically resolved, more accurate shots."""
    def team_targets(self, team):
        idx, target, cap = super().team_targets(team)
        s = self.s
        if s.mode in ('dead', 'restart_wait', 'pause') or self._kickoff_protected():
            return idx, target, cap
        # Only reshape the defending side; attacking movement and staged
        # restarts retain the preceding engine's rules.
        if s.poss_team == team or s.mode not in ('owned', 'flight'):
            return idx, target, cap
        P = self.att(self.pos, team); B = self.att(s.ball, team)
        opponent = [j for j in self.opps(team) if not self.is_gk[j]]
        field = [k for k, i in enumerate(idx) if not self.is_gk[i] and self.ids[i] not in self.dismissed_ids]
        if not field or not opponent:
            return idx, target, cap
        press = self.teams[team]['press']
        shape = self.att(target, team)
        for k in field:
            cap[k] = self.pace[idx[k]] * .68
        # Assign nearby attackers at most one marker each; stay goal-side and
        # preserve zones instead of sending all eleven players to the ball.
        # For background calculation, compute the same pairwise distances in
        # one NumPy operation rather than hundreds of tiny calls per tick.
        # Keep the same candidate order and distance/k/j tie-breaking.
        if getattr(self, 'quick_calculation', False):
            eligible = [j for j in opponent if j != s.owner]
            distances = np.linalg.norm(shape[field, None, :] - P[eligible][None, :, :], axis=2)
            candidates = [(distances[a, b], k, j) for a, k in enumerate(field) for b, j in enumerate(eligible)]
        else:
            candidates = [(np.linalg.norm(shape[k] - P[j]), k, j) for k in field for j in opponent if j != s.owner]
        used_k, used_j = set(), set()
        for distance, k, j in sorted(candidates):
            if distance > 14 or k in used_k or j in used_j:
                continue
            used_k.add(k); used_j.add(j)
            mark = P[j] + np.array([-2., (34 - P[j, 1]) * .05])
            weight = .55 if B[0] < 35 else .35
            shape[k] = (1 - weight) * shape[k] + weight * mark
        if s.mode == 'owned' and s.owner is not None:
            # First defender closes down; a second covers the goal-side lane.
            order = sorted(field, key=lambda k: np.linalg.norm(P[idx[k]] - B))
            first = order[0]
            if np.linalg.norm(P[idx[first]]-B) < 28+10*press:
                shape[first] = B + np.array([-.6, 0.]);cap[first] = self.pace[idx[first]]
            if len(order) > 1 and B[0] < 48:
                second = order[1]
                toward_goal = np.array([0., 34.]) - B
                toward_goal /= np.linalg.norm(toward_goal) + 1e-9
                shape[second] = B + toward_goal * (5. if B[0] < 25 else 7.)
                cap[second] = self.pace[idx[second]] * .9
        elif s.mode == 'flight' and s.flight is not None and s.flight.kind == 'pass':
            end = self.att(s.flight.target, team); line = end - B
            receiver_guard = min(field, key=lambda k: np.linalg.norm(P[idx[k]] - end))
            if np.linalg.norm(P[idx[receiver_guard]] - end) < 10:
                shape[receiver_guard] = end + np.array([-1., 0.]);cap[receiver_guard] = self.pace[idx[receiver_guard]]
            others = [k for k in field if k != receiver_guard]
            if others:
                if getattr(self,'quick_calculation',False):
                    distances=pitch.point_segment_distance(P[idx[others]],B,end)
                    nearest=int(np.argmin(distances));lane=others[nearest];distance=distances[nearest]
                else:
                    lane = min(others, key=lambda k: pitch.point_segment_distance(P[idx[k]][None], B, end)[0])
                    distance = pitch.point_segment_distance(P[idx[lane]][None], B, end)[0]
                if distance < 4:
                    fraction = np.clip(((P[idx[lane]] - B) @ line) / (line @ line + 1e-9), 0, 1)
                    shape[lane] = B + fraction * line;cap[lane] = self.pace[idx[lane]]
        shape[field, 0] = np.clip(shape[field, 0], 1, 104)
        shape[field, 1] = np.clip(shape[field, 1], 1, 67)
        return idx, self.raw(shape, team), cap

    def shoot(self, i, penalty=False):
        s = self.s;team = int(self.team[i]);P = self.att(self.pos, team);opp = self.opps(team)
        distance = float(pitch.distance_to_goal(P[i])[0]);fin = self.a('finishing', i)
        pressure = max(0., (3. - self.nearest_opp_dist(i)) / 3.)
        q = .76 if penalty else xg_model(P[i], P[opp[~self.is_gk[opp]]], header=self.is_header())
        # Sample aim at the goal LINE, then extend that exact trajectory past
        # the line. A shot is still saved, blocked or scored by physical contact.
        spread = 1.3 + distance * .12 + (1 - fin) * 2.3 + pressure * 1.2
        if penalty: spread = 2.0 + (1 - fin) * 1.4
        line_y = 34. + self.rng.normal(0, spread)
        start = self.att(s.ball, team)
        aim_y = line_y + (line_y - start[1]) / max(.1, pitch.LENGTH - start[0])
        aim = self.raw(np.array([pitch.LENGTH + 1., aim_y]), team)
        ev = self.log('shot', int(i), start=self.pos[i].round(2).tolist(), target=aim.round(2).tolist(),
                      xg=round(float(q), 4), distance=round(distance, 1),
                      set_piece='penalty' if penalty else None, outcome=None)
        self.launch(i, None, aim, False, ev, kind='shot')



class SituationalMatchEngine(BalancedMatchEngine):
    """Persisted, spatial set-piece organization and varied kick-off build-up."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.setpiece=None;self.kick_plan=None

    def kickoff(self,team):
        super().kickoff(team)
        self.setpiece=None
        self.kick_plan={'team':int(team),'variant':str(self.rng.choice(['short','wide','keeper','through'],p=[.35,.25,.2,.2])),
                        'completed':0,'runner':int(self.s.owner),'previous':None,'release_at':None,'until':self.s.t+42.}

    def gain(self,i,quiet=False):
        plan=getattr(self,'kick_plan',None)
        if plan and int(self.team[i])!=plan['team']:self.kick_plan=None
        super().gain(i,quiet)

    def take(self,i):
        s=self.s;f=s.flight;plan=self.kick_plan
        completed=bool(plan and f and f.kind=='pass' and self.team[i]==plan['team'] and self.team[f.passer]==plan['team'])
        header=bool(f and f.kind=='pass' and f.event.get('set_piece') in ('corner','free_kick') and
                    f.lofted and max(s.ball_z,getattr(self,'previous_ball_z',0.))>1 and self.team[i]==self.team[f.passer] and
                    self.att(s.ball,int(self.team[i]))[0]>86 and not self.is_gk[i])
        passer=int(f.passer) if completed else None
        super().take(i)
        if f and f.event.get('set_piece') in ('corner','free_kick','throw_in'):self.setpiece=None
        if completed and self.kick_plan is plan:
            plan['completed']+=1;plan['previous']=passer
            if plan['completed']==2:plan['release_at']=s.t
        if header and s.mode=='owned' and s.owner==i:
            # Only a player who physically meets the aerial delivery can head it.
            s.received_air_at=s.t;self.shoot(i);self.s.flight.event['header']=True

    def go_dead(self,kind,team,spot):
        indirect=bool(kind=='free_kick' and self.events and self.events[-1]['type']=='offside')
        self.kick_plan=None;self.setpiece=None
        super().go_dead(kind,team,spot)
        if indirect:self.restart_info['indirect']=True

    def _field(self,team,exclude=()):
        return [int(i) for i in np.where(self.team==team)[0] if not self.is_gk[i] and
                self.ids[i] not in self.dismissed_ids and i not in exclude]

    def activate_restart(self):
        info=self.restart_info.copy();super().activate_restart()
        kind=info['kind'];team=int(info['team']);s=self.s;B=self.att(s.ball,team)
        if kind not in ('corner','free_kick','throw_in'):return
        taker=int(s.dead_taker);targets={};critical=[]
        attackers=self._field(team,(taker,));defenders=self._field(1-team)
        def place(pool,point,important=False):
            if not pool:return None
            point=pitch.clamp_to_pitch(np.asarray(point,float),1.)
            i=min(pool,key=lambda j:np.linalg.norm(self.att(self.pos[j],team)-point))
            pool.remove(i);targets[str(i)]=self.raw(point,team).tolist()
            if important:critical.append(i)
            return i
        targets[str(taker)]=s.ball.tolist()
        if kind=='corner' or (kind=='free_kick' and B[0]>65 and (abs(B[1]-34)>17 or B[0]<76)):
            side=-1 if B[1]<34 else 1
            # Near post, penalty spot, far post and edge-of-box options.
            points=[[97,34+side*5],[94,34],[96,34-side*7],[90,34+side*7],[86,34-side*2]]
            for point in points:place(attackers,point,True)
            for point in points[:4]:place(defenders,[min(103,point[0]+2),point[1]+side*1.4],True)
            place(defenders,[101,34+side*3]);place(defenders,[87,34-side*4])
            gk=next(i for i in range(self.n) if self.team[i]==1-team and self.is_gk[i])
            targets[str(gk)]=self.raw(np.array([103.,34.]),team).tolist()
        elif kind=='free_kick' and B[0]>70 and abs(B[1]-34)<22:
            # Defensive wall: targets just over 9.15 m from the ball.
            direction=np.array([105.,34.])-B;direction/=np.linalg.norm(direction)+1e-9
            perpendicular=np.array([-direction[1],direction[0]])
            center=B+direction*9.5
            for n in (-1.5,-.5,.5,1.5):place(defenders,center+perpendicular*n*1.2,True)
            for point in ([91,25],[89,34],[91,43],[83,34]):place(attackers,point,True)
            for point in ([94,25],[93,34],[94,43]):place(defenders,point)
        elif kind=='throw_in':
            inward=1 if B[1]<34 else -1
            points=[[B[0]-8,B[1]+inward*7],[B[0]+8,B[1]+inward*8],
                    [B[0]+1,B[1]+inward*14],[B[0]+16,B[1]+inward*11]]
            for point in points:place(attackers,point,True)
            for point in points[:3]:place(defenders,[point[0]+2,point[1]+inward*1.5],True)
        else:
            # Deep free kick: support angles and a defensive block, not a wall.
            points=[[B[0]-9,B[1]-8],[B[0]-9,B[1]+8],[B[0]+10,B[1]],[B[0]+18,34]]
            for point in points:place(attackers,point,True)
            for point in points[2:]:place(defenders,[point[0]+3,point[1]+2],True)
        self.setpiece={'kind':kind,'team':team,'targets':targets,'critical':critical,
                       'start':s.t,'indirect':bool(info.get('indirect'))}

    def check_pressure_and_tackles(self):
        # A restart taker cannot be challenged before the ball is in play.
        if self.s.dead_kind is not None:return
        super().check_pressure_and_tackles()

    def _setup_ready(self):
        setup=self.setpiece;s=self.s
        elapsed=s.t-setup['start'];taker=s.dead_taker
        if taker is None or np.linalg.norm(self.pos[taker]-s.ball)>=1.:return False
        critical=setup['critical']
        ready=sum(np.linalg.norm(self.pos[i]-np.array(setup['targets'][str(i)]))<6 for i in critical)
        return elapsed>=24 or (elapsed>=7 and ready>=max(1,math.ceil(len(critical)*.7)))

    def step_ball(self):
        if self.setpiece and self.s.mode=='dead' and not self._setup_ready():return
        s=self.s;old=s.ball.copy();self.previous_ball_z=s.ball_z
        super().step_ball()
        f=s.flight
        if f and f.kind=='pass' and f.lofted and f.event.get('set_piece') in ('corner','free_kick') and 2<=s.ball_z<=3.1:
            # Aerial contact is available to either side only when the cross
            # physically passes within reach at heading height.
            eligible=[i for i in range(self.n) if not self.is_gk[i] and self.ids[i] not in self.dismissed_ids and s.no_touch.get(i,-1)<=s.t]
            eligible.sort(key=lambda i:pitch.point_segment_distance(self.pos[i][None],old,s.ball)[0])
            for i in eligible[:4]:
                if pitch.point_segment_distance(self.pos[i][None],old,s.ball)[0]>1.7:break
                if s.ball_z>2.45+.65*self.a('jump',i):continue
                if self.rng.random()<.12+.36*self.a('heading',i):
                    attacking=self.team[i]==self.team[f.passer];self.take(i)
                    if not attacking and s.mode=='owned':
                        options=[j for j in self.mates(i) if not self.is_gk[j]]
                        if options:
                            j=max(options,key=lambda j:self.att(self.pos[j],int(self.team[i]))[0])
                            self.pass_ball(i,j,self.pos[j].copy())
                    break
        if self.setpiece and s.mode=='loose':self.setpiece=None

    def team_targets(self,team):
        s=self.s;setup=self.setpiece
        if setup and (s.mode=='dead' or (s.mode=='owned' and s.dead_kind==setup['kind'])):
            idx=np.where(self.team==team)[0];target=self.pos[idx].copy();cap=np.full(len(idx),1.2)
            for k,i in enumerate(idx):
                dest=setup['targets'].get(str(i))
                if dest is not None and self.ids[i] not in self.dismissed_ids:
                    target[k]=dest;cap[k]=self.pace[i]*.9
            return idx,target,cap
        idx,target,cap=super().team_targets(team)
        if setup and s.mode=='flight' and s.flight and s.flight.event.get('set_piece')==setup['kind']:
            for k,i in enumerate(idx):
                dest=setup['targets'].get(str(i))
                if dest is not None and self.ids[i] not in self.dismissed_ids:target[k]=dest;cap[k]=self.pace[i]*.8
            f=s.flight
            if f.recipient is not None and self.team[f.recipient]==team:
                k=int(np.where(idx==f.recipient)[0][0]);target[k]=f.target;cap[k]=self.pace[f.recipient]
            elif self.team[f.passer]!=team:
                defenders=self._field(team)
                if defenders:
                    nearest=min(defenders,key=lambda j:np.linalg.norm(self.pos[j]-f.target))
                    k=int(np.where(idx==nearest)[0][0]);target[k]=f.target;cap[k]=self.pace[nearest]
        plan=self.kick_plan
        if plan and plan['release_at'] is None and not self._kickoff_protected():plan['release_at']=s.t
        if plan and plan['variant']=='through' and 1<=plan['completed']<4 and self.team[plan['runner']]==team and plan['runner']!=s.owner:
            runner=plan['runner'];k=int(np.where(idx==runner)[0][0]);P=self.att(self.pos,team);opp=self.opps(team)
            line=pitch.offside_line(P,opp,self.att(s.ball,team)[0]);run=P[runner].copy()
            run[0]=min(line-1.,run[0]+12.);target[k]=self.raw(run,team);cap[k]=self.pace[runner]
        if plan and plan['release_at'] is not None and s.t<plan['release_at']+9 and self.kickoff_anchors is not None:
            alpha=np.clip((s.t-plan['release_at'])/9,0,1)
            for k,i in enumerate(idx):
                if i==s.owner or (s.flight and i==s.flight.recipient) or (plan['variant']=='through' and i==plan['runner']) or self.ids[i] in self.dismissed_ids:continue
                target[k]=(1-alpha)*self.kickoff_anchors[i]+alpha*target[k]
        return idx,target,cap

    def decide(self):
        s=self.s;setup=self.setpiece
        if setup and s.dead_kind==setup['kind'] and s.owner is not None:
            kind=setup['kind'];i=int(s.owner);team=int(self.team[i]);B=self.att(s.ball,team)
            if kind=='corner' or (kind=='free_kick' and B[0]>65 and (abs(B[1]-34)>17 or B[0]<76)):
                options=[int(j) for j in setup['critical'] if self.team[j]==team and not self.is_gk[j] and j!=i]
                if options:
                    if kind=='free_kick':
                        P=self.att(self.pos,team);offside=pitch.offside_players(P,self.mates(i),self.opps(team),B[0],i)
                        options=[j for j in options if j not in offside]
                    if options:
                        j=int(self.rng.choice(options[:3]));self.pass_ball(i,j,self.pos[j].copy())
                        if s.flight and s.flight.lofted:s.flight.length=float(np.linalg.norm(s.flight.target-s.flight.start))
                        s.dead_kind=None;return
            if kind=='free_kick' and not setup['indirect'] and B[0]>70 and abs(B[1]-34)<22 and self.rng.random()<.55:
                self.shoot(i);s.dead_kind=None;self.setpiece=None;return
            if kind=='throw_in':
                options=[int(j) for j in setup['critical'] if self.team[j]==team and j!=i]
                if options:
                    j=min(options,key=lambda k:np.linalg.norm(self.pos[k]-s.ball));self.pass_ball(i,j,self.pos[j].copy())
                    s.dead_kind=None;return
            self.setpiece=None
        plan=self.kick_plan
        if plan and s.mode=='owned' and s.owner is not None and s.dead_kind is None and s.t<plan['until'] and plan['completed']<4:
            i=int(s.owner);team=int(self.team[i]);P=self.att(self.pos,team);opp=self.opps(team)
            offside=pitch.offside_players(P,self.mates(i),opp,self.att(s.ball,team)[0],i)
            mates=[j for j in self.mates(i) if self.ids[j] not in self.dismissed_ids and j not in offside]
            if plan['variant']=='through' and plan['completed']>=2 and plan['runner'] in mates and not self.is_gk[i]:
                runner=plan['runner'];target=P[runner].copy();target[0]=min(94.,target[0]+22.)
                if np.linalg.norm(target-P[i])>15:
                    self.pass_ball(i,runner,self.raw(target,team));plan['completed']=4;return
            candidates=[j for j in mates if not self.is_gk[j] and 4<np.linalg.norm(P[j]-P[i])<37]
            if plan['variant']=='keeper' and plan['completed']==1:
                candidates=[j for j in mates if self.is_gk[j]] or candidates
            if plan['completed']<2:
                own_half=[j for j in candidates if P[j,0]<51.5]
                if own_half:candidates=own_half
            nonrepeat=[j for j in candidates if j!=plan['previous']]
            if nonrepeat:candidates=nonrepeat
            if candidates:
                if plan['variant']=='wide':j=max(candidates,key=lambda x:abs(P[x,1]-34))
                elif plan['completed']>=2:j=max(candidates,key=lambda x:P[x,0]-.15*np.linalg.norm(P[x]-P[i]))
                else:j=min(candidates,key=lambda x:np.linalg.norm(P[x]-P[i]))
                self.pass_ball(i,j,self.pos[j].copy());return
        if plan and (s.t>=plan['until'] or (plan['completed']>=4 and plan['release_at'] is not None and s.t>=plan['release_at']+9)):
            self.kick_plan=None
        super().decide()


class TacticalMatchEngine(SituationalMatchEngine):
    """Versioned approximation of the legacy PES tactical panel."""
    def tactics_for(self, team):
        return self.tactics[team]

    def activate_restart(self):
        info=self.restart_info.copy();super().activate_restart()
        if info['kind']!='goal_kick':return
        team=int(info['team']);s=self.s;taker=int(s.dead_taker)
        t=self.tactics_for(team);long=self.rng.random() < (.75 if t['build_up']=='long_pass' else .25)
        targets={str(taker):s.ball.tolist()};critical=[]
        own=self._field(team,(taker,));opp=self._field(1-team)
        def place(pool,point,important=False):
            if not pool:return
            point=np.array(point,float);i=min(pool,key=lambda j:np.linalg.norm(self.att(self.pos[j],team)-point));pool.remove(i)
            targets[str(i)]=self.raw(point,team).tolist()
            if important:critical.append(i)
        points=([[45,25],[48,34],[45,43],[35,34]] if long else
                [[12,14],[12,54],[23,25],[23,43],[29,7],[29,61]])
        for point in points:place(own,point,True)
        # The opposing team must be outside the penalty area until the kick.
        opposing=([[40,21],[42,31],[42,39],[40,47]] if long else
                  [[19,18],[20,29],[20,39],[19,50]])
        for point in opposing:place(opp,point,True)
        for i in [j for j in self.opps(team) if self.ids[j] not in self.dismissed_ids and str(j) not in targets]:
            P=self.att(self.pos[i],team).copy()
            if P[0]<16.6 and 13.84<P[1]<54.16:
                P[0]=18.;targets[str(i)]=self.raw(P,team).tolist();critical.append(i)
        self.setpiece={'kind':'goal_kick','team':team,'targets':targets,'critical':critical,'start':s.t,'indirect':False,'variant':'long' if long else 'short'}

    def _setup_ready(self):
        if self.setpiece and self.setpiece['kind']=='goal_kick':
            team=self.setpiece['team'];P=self.att(self.pos,team)
            # Do not take while an opponent is still inside the penalty area.
            if any(P[j,0]<16.5 and 13.84<P[j,1]<54.16 for j in self.opps(team) if self.ids[j] not in self.dismissed_ids):
                return False
        return super()._setup_ready()

    def decide(self):
        s=self.s;setup=self.setpiece
        if setup and setup['kind']=='goal_kick' and s.dead_kind=='goal_kick' and s.owner is not None:
            i=int(s.owner);team=int(self.team[i]);P=self.att(self.pos,team)
            choices=[j for j in setup['critical'] if self.team[j]==team and j!=i and not self.is_gk[j]]
            if choices:
                j=(max(choices,key=lambda x:P[x,0]) if setup['variant']=='long' else min(choices,key=lambda x:np.linalg.norm(P[x]-P[i])))
                self.pass_ball(i,j,self.pos[j].copy());s.dead_kind=None;return
        super().decide()

    def pass_ball(self,i,j,target,offside=False):
        s=self.s;team=int(self.team[i]);exempt=s.dead_kind in pitch.OFFSIDE_EXEMPT
        P=self.att(self.pos,team)
        candidates=[] if exempt else sorted(pitch.offside_players(P,self.mates(i),self.opps(team),self.att(s.ball,team)[0],i))
        super().pass_ball(i,j,target,offside=False)
        if s.flight and s.flight.kind=='pass':s.flight.event['offside_at_kick']=candidates

    def take(self,i):
        s=self.s;f=s.flight
        if f and f.kind=='pass' and self.team[i]==self.team[f.passer] and int(i) in f.event.get('offside_at_kick',[]):
            f.event['outcome']='offside';self.log('offside',int(i),start=self.pos[i].round(2).tolist())
            self.setpiece=None;self.go_dead('free_kick',1-int(self.team[i]),pitch.clamp_to_pitch(self.pos[i],1.));return
        super().take(i)
        if self.setpiece and self.setpiece['kind']=='goal_kick' and f and f.kind=='pass':self.setpiece=None

    def team_targets(self,team):
        idx,target,cap=super().team_targets(team);s=self.s
        if self.setpiece or self._kickoff_protected() or (self.kick_plan and self.kick_plan.get('release_at') is not None and s.t<self.kick_plan['release_at']+9) or s.mode in ('dead','restart_wait','pause','loose'):
            return idx,target,cap
        t=self.tactics_for(team);adv={t['adv_attack_1'],t['adv_attack_2']};defadv={t['adv_defence_1'],t['adv_defence_2']}
        P=self.att(self.pos,team);B=self.att(s.ball,team);shape=self.att(target,team)
        own=s.poss_team==team
        if own:
            for k,i in enumerate(idx):
                if self.is_gk[i] or i==s.owner or (s.flight and i==s.flight.recipient) or self.ids[i] in self.dismissed_ids:continue
                role=self.players[i]['position'];group=self.players[i]['role'];base=self.base[i]
                # Range controls spacing from the ball; maintain formation reduces drift.
                factor=1+(t['support_range']-5)*.035
                shape[k]=B+(shape[k]-B)*factor
                if t['attacking_area']=='wide':shape[k,1]=34+(shape[k,1]-34)*1.12
                else:shape[k,1]=34+(shape[k,1]-34)*.9
                if t['positioning']=='maintain_formation':shape[k,1]=.7*shape[k,1]+.3*base[1]
                if t['attacking_style']=='counter_attack' and group=='FWD':shape[k,0]+=3
                if 'anchoring' in adv and role in ('CF','ST'):shape[k,1]=34
                if 'defensive' in adv and group=='MID':shape[k,0]-=5
                if 'false_winger' in adv and role in ('LWF','RWF','LM','RM'):shape[k,1]=34+(shape[k,1]-34)*.65
                if 'hug_touchline' in adv and (role in ('LWF','RWF','LM','RM','LB','RB','LWB','RWB')):shape[k,1]=5 if base[1]<34 else 63
                if 'attacking_full_backs' in adv and role in ('LB','RB','LWB','RWB'):shape[k,0]+=12
                if 'wing_rotation' in adv and abs(B[1]-34)>14 and role in ('LB','RB','LWB','RWB','LM','RM') and (base[1]-34)*(B[1]-34)>0:shape[k,1]=5 if B[1]<34 else 63;shape[k,0]+=6
                if 'tiki_taka' in adv:shape[k]=.85*shape[k]+.15*B
                if 'false_9' in adv and role in ('CF','ST'):shape[k,0]-=10
                if 'centering_targets' in adv and group=='FWD' and B[0]>55 and abs(B[1]-34)>12:shape[k]=[91,34+(base[1]-34)*.35]
                if 'false_fullbacks' in adv and role in ('LB','RB','LWB','RWB'):shape[k,1]=34+(shape[k,1]-34)*.4;shape[k,0]+=5
        else:
            # One primary challenger, the remaining defenders hold a line and
            # mark threats goal-side rather than all chasing the ball.
            field=[k for k,i in enumerate(idx) if not self.is_gk[i] and self.ids[i] not in self.dismissed_ids]
            challenger=min(field,key=lambda k:np.linalg.norm(P[idx[k]]-B)) if field else None
            line=np.clip(17+2.6*t['defensive_line']+.12*B[0]-(6 if 'deep_defensive_line' in defadv else 0),17,53)
            if t['defensive_style']=='all_out_defence':line-=3
            # At higher settings, the back line occasionally steps together
            # while the ball is away from its box; actual positions determine offside.
            if t['defensive_line']>=5 and B[0]>48 and s.mode=='owned' and int(s.t//8)%4==0:line+=3
            defenders=[k for k in field if self.players[idx[k]]['role']=='DEF' and k!=challenger]
            threats=[j for j in self._field(1-team) if j!=s.owner and P[j,0]<line+22]
            used=set()
            for k in defenders:
                i=idx[k];shape[k,0]=line;shape[k,1]=34+(shape[k,1]-34)*(1-(t['compactness']-5)*.035)
                candidates=[j for j in threats if j not in used]
                if candidates:
                    j=min(candidates,key=lambda j:abs(P[j,1]-shape[k,1])+.3*abs(P[j,0]-line));used.add(j)
                    blend=.85 if 'tight_marking' in defadv else .65
                    mark=np.array([np.clip(P[j,0]-2,line-9,line+7),P[j,1]])
                    shape[k]=(1-blend)*shape[k]+blend*mark
            for k in field:
                i=idx[k];role=self.players[i]['position'];group=self.players[i]['role']
                if k==challenger:
                    if t['pressuring']=='conservative' and np.linalg.norm(P[i]-B)>15:shape[k]=.6*shape[k]+.4*P[i]
                    continue
                if t['containment_area']=='wide':shape[k,1]+=(34-B[1])*.08
                else:shape[k,1]+=(B[1]-34)*.08
                if 'wing_back' in defadv and role in ('LWF','RWF','LM','RM'):shape[k,0]-=7
                if 'swarm_the_box' in defadv and B[0]<35 and group=='MID':shape[k,0]=min(shape[k,0],22);shape[k,1]=34+(shape[k,1]-34)*.7
                if 'counter_target' in defadv and role in ('CF','ST'):shape[k,0]=max(shape[k,0],65)
                if 'gegenpress' in defadv and group=='MID' and np.linalg.norm(P[i]-B)<18:shape[k]=.65*shape[k]+.35*B;cap[k]=self.pace[i]*.9
        shape[:,0]=np.clip(shape[:,0],1,104);shape[:,1]=np.clip(shape[:,1],1,67)
        return idx,self.raw(shape,team),cap

class MatchRealismEngine(TacticalMatchEngine):
    """Penalty organisation, layered marking and smoother kickoff movement."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self.transitions={}

    def gain(self,i,quiet=False):
        before=self.s.poss_team
        if before is not None and int(before)!=int(self.team[i]):self.transitions[str(int(before))]=self.s.t
        super().gain(i,quiet)

    def launch(self,i,j,aim,lofted,ev,kind,pace=1.0):
        team=int(self.team[i]);t=self.tactics_for(team);ad={t['adv_attack_1'],t['adv_attack_2']}
        start=self.att(self.pos[i],team);end=self.att(aim,team)
        if kind=='pass' and not self.s.dead_kind and 'centering_targets' in ad and abs(start[1]-34)>15 and start[0]>55 and end[0]>80 and 17<end[1]<51:
            lofted=True;ev['lofted']=True;ev['cross']=True
        super().launch(i,j,aim,lofted,ev,kind,pace)

    def take(self,i):
        s=self.s;f=s.flight
        header=bool(f and f.kind=='pass' and f.event.get('cross') and f.lofted and
                    max(s.ball_z,getattr(self,'previous_ball_z',0.))>1 and self.team[i]==self.team[f.passer] and
                    self.att(s.ball,int(self.team[i]))[0]>86 and not self.is_gk[i])
        super().take(i)
        if header and s.mode=='owned' and s.owner==i:
            s.received_air_at=s.t;self.shoot(i);s.flight.event['header']=True

    def go_dead(self,kind,team,spot):
        if kind=='penalty':spot=self.raw(np.array([self._penalty_spot_x(),34.]),team)
        super().go_dead(kind,team,spot)

    def activate_restart(self):
        info=self.restart_info.copy();super().activate_restart()
        if info['kind']!='penalty':return
        s=self.s;team=int(info['team']);taker=int(s.dead_taker)
        keeper=next(i for i in self.opps(team) if self.is_gk[i])
        targets={str(taker):self.raw(np.array([89.5,34.]),team).tolist(),
                 str(keeper):self.raw(np.array([104.8,34.]),team).tolist()}
        others=[i for i in range(self.n) if i not in (taker,keeper) and self.ids[i] not in self.dismissed_ids]
        # All other players are outside the penalty area and arc, behind the mark.
        for n,i in enumerate(others):
            if self.is_gk[i]:point=[12.,34.]
            else:
                k=n if n<10 else n-1
                point=[80. if k%2==0 else 76.,6.+(k//2)*6.2]
            targets[str(i)]=self.raw(np.array(point),team).tolist()
        self.setpiece={'kind':'penalty','team':team,'targets':targets,'critical':others+[keeper],
                       'start':s.t,'phase':'position','keeper':int(keeper),'indirect':False}

    def _penalty_legal(self):
        setup=self.setpiece;team=setup['team'];s=self.s;P=self.att(self.pos,team);taker=s.dead_taker
        keeper=setup['keeper']
        if abs(P[keeper,0]-105)>1.1 or abs(P[keeper,1]-34)>3.7:return False
        for i in range(self.n):
            if i in (taker,keeper) or self.ids[i] in self.dismissed_ids:continue
            if P[i,0]>=self._penalty_spot_x() or (P[i,0]>88.5 and 13.84<P[i,1]<54.16):return False
            if np.linalg.norm(P[i]-np.array([self._penalty_spot_x(),34.]))<9.15:return False
        return True

    def step_ball(self):
        setup=self.setpiece;s=self.s
        if setup and setup['kind']=='penalty' and s.mode=='dead':
            taker=s.dead_taker
            if setup['phase']=='position':
                at_start=np.linalg.norm(self.pos[taker]-np.array(setup['targets'][str(taker)]))<1.2
                if s.t-setup['start']>=7 and at_start and self._penalty_legal():setup['phase']='runup'
                return
            if not self._penalty_legal():return
            if np.linalg.norm(self.pos[taker]-s.ball)>=1.:return
            # The standard dead-ball machinery identifies the taker and then
            # shoots; unlike other set pieces it need not wait for everyone to
            # reach the exact target once every legal position is satisfied.
            s.mode='owned';s.owner=taker;s.decide_at=s.t+.8;s.last_touch=int(self.team[taker]);s.pressured=set()
            self.pos[taker]=s.ball.copy();self.vel[taker]=0
            return
        super().step_ball()

    def team_targets(self,team):
        s=self.s;setup=self.setpiece
        if setup and setup['kind']=='penalty' and (s.mode=='dead' or (s.mode=='owned' and s.dead_kind=='penalty')):
            idx=np.where(self.team==team)[0];target=self.pos[idx].copy();cap=np.zeros(len(idx))
            for k,i in enumerate(idx):
                if str(i) in setup['targets']:
                    target[k]=setup['targets'][str(i)];cap[k]=self.pace[i]*.9
                if i==s.dead_taker and setup['phase']=='runup':target[k]=s.ball;cap[k]=self.pace[i]*.6
            return idx,target,cap
        # v7's gegenpress stays active indefinitely. In this engine it is a
        # short transition after possession changes, not a permanent swarm.
        t=self.tactics_for(team);saved=(t['adv_defence_1'],t['adv_defence_2'])
        for key in ('adv_defence_1','adv_defence_2'):
            if t[key]=='gegenpress':t[key]='off'
        saved_attack=(t['adv_attack_1'],t['adv_attack_2'])
        for key in ('adv_attack_1','adv_attack_2'):
            if t[key]=='defensive':t[key]='off'
        try:idx,target,cap=super().team_targets(team)
        finally:
            t['adv_defence_1'],t['adv_defence_2']=saved
            t['adv_attack_1'],t['adv_attack_2']=saved_attack
        if self._kickoff_protected() and self.kickoff_anchors is not None:
            elapsed=max(0.,s.t-(self.kickoff_until-36.));amount=min(1.,elapsed/5.)
            for k,i in enumerate(idx):
                if self.is_gk[i] or self.ids[i] in self.dismissed_ids or i==s.owner or (s.flight and i==s.flight.recipient):continue
                anchor=self.att(self.kickoff_anchors[i],team);ball=self.att(s.ball,team)
                x=np.clip((ball[0]-anchor[0])*.08,-2.,2.)+(1. if team==self.kickoff_team else .5)
                y=1.5*math.sin(i*1.7+s.t*.22)
                target[k]=self.raw(anchor+amount*np.array([x,y]),team);cap[k]=2.0
            return idx,target,cap
        if setup or s.mode in ('dead','restart_wait','pause','loose') or (self.kick_plan and self.kick_plan.get('release_at') is not None and s.t<self.kick_plan['release_at']+9):return idx,target,cap
        P=self.att(self.pos,team);B=self.att(s.ball,team);shape=self.att(target,team)
        adv=set(saved_attack);defadv=set(saved)
        if s.poss_team==team:
            mids=[k for k,i in enumerate(idx) if self.players[i]['role']=='MID' and self.ids[i] not in self.dismissed_ids]
            holding=min(mids,key=lambda k:self.base[idx[k],0]) if mids else None
            for k,i in enumerate(idx):
                if self.is_gk[i] or i==s.owner or (s.flight and i==s.flight.recipient) or self.ids[i] in self.dismissed_ids:continue
                role=self.players[i]['position'];group=self.players[i]['role']
                if 'defensive' in adv and k==holding:shape[k,0]-=7
                if 'false_winger' in adv and role in ('LB','RB','LWB','RWB'):shape[k,0]+=5
                if 'attacking_full_backs' in adv:
                    if group=='MID' and role in ('CDM','CM'):shape[k,0]-=4
                    if role in ('LWF','RWF'):shape[k,1]=34+(shape[k,1]-34)*.8
                if 'false_9' in adv and role in ('LWF','RWF','SS'):shape[k,0]+=5
        else:
            field=[k for k,i in enumerate(idx) if not self.is_gk[i] and self.ids[i] not in self.dismissed_ids]
            challenger=min(field,key=lambda k:np.linalg.norm(P[idx[k]]-B)) if field and s.mode=='owned' else None
            mids=[k for k in field if self.players[idx[k]]['role']=='MID' and k!=challenger]
            # Identify central between-the-lines creators and screen them with
            # a midfielder. If none is available, use one defender as cover.
            threats=[j for j in self._field(1-team) if j!=s.owner and P[j,0]<65 and abs(P[j,1]-34)<25]
            creators=[j for j in threats if self.players[j]['position'] in ('CAM','AM','SS','CF','ST') or self.players[j]['role']=='FWD']
            creators.sort(key=lambda j:P[j,0]+.2*abs(P[j,1]-34))
            available=mids[:] or [k for k in field if self.players[idx[k]]['role']=='DEF' and k!=challenger]
            for j in creators[:2]:
                if not available:break
                k=min(available,key=lambda k:np.linalg.norm(P[idx[k]]-P[j]));available.remove(k)
                gap=1.5 if 'tight_marking' in defadv else 2.5
                shape[k]=[max(1.,P[j,0]-gap),P[j,1]];cap[k]=self.pace[idx[k]]*.9
            # A forward already beyond the line cannot be left behind: the
            # closest covering defender tracks goal-side while others stay set.
            backs=[k for k in field if self.players[idx[k]]['role']=='DEF' and k!=challenger]
            runners=[j for j in threats if self.players[j]['role']=='FWD' and P[j,0]<35]
            if backs and runners:
                j=min(runners,key=lambda x:P[x,0]);k=min(backs,key=lambda k:np.linalg.norm(P[idx[k]]-P[j]))
                shape[k]=[max(1.,P[j,0]-2.),P[j,1]];cap[k]=self.pace[idx[k]]*.95
            if 'gegenpress' in defadv and s.t-self.transitions.get(str(team),-999)<8:
                for k in mids:
                    if np.linalg.norm(P[idx[k]]-B)<18:shape[k]=.5*shape[k]+.5*B;cap[k]=self.pace[idx[k]]*.95
        shape[:,0]=np.clip(shape[:,0],1,104);shape[:,1]=np.clip(shape[:,1],1,67)
        return idx,self.raw(shape,team),cap


class ThrowInMatchEngine(MatchRealismEngine):
    """Keep the release and intended trajectory of throw-ins inside the pitch."""
    def pass_ball(self,i,j,target,offside=False):
        if self.s.dead_kind=='throw_in':
            # The generic owned-ball offset may put the ball beyond the line
            # during setup, and receivers can drift outside while recovering.
            self.s.ball=pitch.clamp_to_pitch(self.s.ball,.2)
            self.pos[i]=pitch.clamp_to_pitch(self.pos[i],.2)
            target=pitch.clamp_to_pitch(target,1.)
        super().pass_ball(i,j,target,offside)

    def step_ball(self):
        super().step_ball()
        if self.s.mode=='owned' and self.s.dead_kind=='throw_in':
            self.s.ball=pitch.clamp_to_pitch(self.s.ball,.2)

    def launch(self,i,j,aim,lofted,ev,kind,pace=1.0):
        if kind=='pass' and ev.get('set_piece')=='throw_in':
            # Keep inaccuracy, but redirect a throw whose noisy aim lies outside.
            # There can still be an interception or a subsequent ball out.
            aim=pitch.clamp_to_pitch(aim,.5)
        super().launch(i,j,aim,lofted,ev,kind,pace)


class FinishingMatchEngine(ThrowInMatchEngine):
    """More accurate, skill-sensitive goal-line aim; contacts still decide outcomes."""
    def shoot(self,i,penalty=False):
        s=self.s;team=int(self.team[i]);P=self.att(self.pos,team);opp=self.opps(team)
        distance=float(pitch.distance_to_goal(P[i])[0]);header=self.is_header()
        skill=self.a('heading' if header else 'finishing',i)
        defenders=opp[~self.is_gk[opp]]
        nearest=min((float(np.linalg.norm(self.pos[j]-self.pos[i])) for j in defenders),default=99.)
        pressure=max(0.,(3.-nearest)/3.)
        q=.76 if penalty else xg_model(P[i],P[defenders],header=header)
        # Model an intended crossing point on the goal line, not a preselected
        # outcome. Close, unpressured high-skill chances are more accurate.
        spread=0.9+distance*.09+(1-skill)*3.5+pressure*1.6+(0.8 if header else 0.)
        if penalty:spread=1.9+(1-skill)*2.2
        line_y=34.+self.rng.normal(0,spread)
        start=self.att(s.ball,team)
        # A carrier offset can push the ball past a line before a decision.
        # Keep a shot's release inside the field rather than extrapolating
        # from behind the goal with a near-zero denominator.
        start[0]=min(start[0],pitch.LENGTH-.1);start[1]=_clamp(start[1],.1,pitch.WIDTH-.1)
        s.ball=self.raw(start,team)
        aim_y=line_y+(line_y-start[1])/max(.1,pitch.LENGTH-start[0])
        aim=self.raw(np.array([pitch.LENGTH+1.,aim_y]),team)
        ev=self.log('shot',int(i),start=self.pos[i].round(2).tolist(),target=aim.round(2).tolist(),
                    xg=round(float(q),4),distance=round(distance,1),set_piece='penalty' if penalty else None,outcome=None)
        self.launch(i,None,aim,False,ev,kind='shot')

    def log(self,etype,player,**kw):
        if etype=='save' and self.s.flight and self.s.flight.kind=='shot':
            f=self.s.flight;team=int(self.team[f.passer]);start=self.att(f.start,team);aim=self.att(f.target,team)
            fraction=(pitch.LENGTH-start[0])/max(aim[0]-start[0],1e-9)
            line_y=start[1]+fraction*(aim[1]-start[1])
            kw['on_target']=abs(line_y-34.)<=pitch.GOAL_WIDTH/2
        return super().log(etype,player,**kw)

class KickoffRecoveryMatchEngine(FinishingMatchEngine):
    """Keep the intended receiver or a nearby teammate pursuing a missed kickoff pass."""
    def team_targets(self, team):
        idx, target, cap = super().team_targets(team)
        s = self.s
        if not self._kickoff_protected() or team != self.kickoff_team:
            return idx, target, cap
        if s.mode == 'flight' and s.flight and s.flight.kind == 'pass':
            f = s.flight
            recipient = f.recipient
            if recipient is not None and self.team[recipient] == team and self.ids[recipient] not in self.dismissed_ids:
                # Once the ball rolls beyond its noisy aim, follow the ball rather
                # than stopping at an already-passed destination.
                direction = f.target - f.start
                if np.dot(s.ball - f.target, direction) > 0:
                    k = int(np.where(idx == recipient)[0][0])
                    target[k] = s.ball.copy()
                    cap[k] = self.pace[recipient]
        elif s.mode == 'loose':
            # MatchRealismEngine's gradual kickoff-shape rule otherwise replaces
            # the nearest-player recovery target selected by StagedMatchEngine.
            eligible = [int(i) for i in idx if not self.is_gk[i] and
                        self.ids[i] not in self.dismissed_ids and s.no_touch.get(int(i), -1) <= s.t]
            if eligible:
                chaser = min(eligible, key=lambda i: np.linalg.norm(self.pos[i] - s.ball))
                k = int(np.where(idx == chaser)[0][0])
                target[k] = s.ball.copy()
                cap[k] = self.pace[chaser]
        return idx, target, cap


class CreativeAttackMatchEngine(KickoffRecoveryMatchEngine):
    """Tactical support runs and bounded, spatially resolved attacking choices.

    Versioned so previously started matches retain their original decisions.
    All passes, carries, tackles and shots still use the physical ball engine.
    """
    _wide_roles = frozenset(('LWF','RWF','LM','RM','LB','RB','LWB','RWB'))
    _fullbacks = frozenset(('LB','RB','LWB','RWB'))
    _wide_attackers = frozenset(('LWF','RWF','LM','RM'))

    def team_targets(self, team):
        idx,target,cap=super().team_targets(team);s=self.s
        if (s.poss_team!=team or s.mode not in ('owned','flight') or self.setpiece or
            self._kickoff_protected() or (self.kick_plan and self.kick_plan.get('release_at') is not None and s.t<self.kick_plan['release_at']+9)):
            return idx,target,cap
        P=self.att(self.pos,team);B=self.att(s.ball,team);shape=self.att(target,team)
        t=self.tactics_for(team);adv={t['adv_attack_1'],t['adv_attack_2']}
        if B[0]<48 or abs(B[1]-34)<11:return idx,target,cap
        excluded={s.owner}
        if s.flight:excluded.add(s.flight.recipient)
        if 'anchoring' in adv:
            attackers=[int(j) for j in idx if self.players[j]['role'] in ('FWD','MID') and self.ids[j] not in self.dismissed_ids]
            if attackers:excluded.add(max(attackers,key=lambda j:self.base[j,0]))
        eligible=[(k,int(i)) for k,i in enumerate(idx) if i not in excluded and not self.is_gk[i] and self.ids[i] not in self.dismissed_ids]
        side=-1 if B[1]<34 else 1
        same_side=lambda i:(self.base[i,1]-34)*side>4
        # An overlap is an actual run into the outside lane, not a guaranteed
        # pass: the passer still weighs the moving runner and defenders.
        owner_role=self.players[s.owner]['position'] if s.mode=='owned' and s.owner is not None else ''
        if owner_role in self._fullbacks:
            runners=[(k,i) for k,i in eligible if self.players[i]['position'] in self._wide_attackers and same_side(i)]
        else:
            runners=[(k,i) for k,i in eligible if self.players[i]['position'] in self._fullbacks and same_side(i)]
        conservative='defensive' in adv or 'false_fullbacks' in adv
        if runners and not conservative:
            k,i=min(runners,key=lambda item:np.linalg.norm(P[item[1]]-B))
            if np.linalg.norm(P[i]-B)<38:
                depth=13 if ('attacking_full_backs' in adv or 'wing_rotation' in adv or 'false_winger' in adv) else 8
                if t['positioning']=='maintain_formation':depth-=3
                lane=5.5 if side<0 else 62.5
                shape[k]=[min(101.,B[0]+depth),lane];cap[k]=self.pace[i]*.92
        # A central midfielder offers a late box / cut-back option, while the
        # deepest midfielder remains available to protect against a counter.
        mids=[(k,i) for k,i in eligible if self.players[i]['position'] in ('CM','CAM','AM','SS')]
        if B[0]>62 and mids and 'defensive' not in adv:
            k,i=min(mids,key=lambda item:np.linalg.norm(P[item[1]]-B))
            if np.linalg.norm(P[i]-B)<40:
                depth=8 if t['attacking_style']=='counter_attack' else 4
                if 'defensive' in adv:depth-=5
                shape[k]=[min(94.,max(72.,B[0]+depth)),34+side*7];cap[k]=self.pace[i]*.85
        # The opposite wide attacker attacks the far side of the box on a
        # developed wide move; the central striker is not the sole target.
        if B[0]>72 and t['positioning']=='flexible' and not ({'defensive','false_winger','hug_touchline'} & adv):
            far=[(k,i) for k,i in eligible if self.players[i]['position'] in self._wide_attackers and not same_side(i)]
            if far:
                k,i=min(far,key=lambda item:np.linalg.norm(P[item[1]]-[90.,34-side*10]))
                shape[k]=[min(96.,B[0]+5),34-side*10];cap[k]=self.pace[i]*.85
        shape[:,0]=np.clip(shape[:,0],1,104);shape[:,1]=np.clip(shape[:,1],1,67)
        return idx,self.raw(shape,team),cap

    def dribble_target(self,i):
        # Steering remains continuous and tackleable. In a wide 1v1, technical
        # players can shift laterally around the nearest defender rather than
        # always driving towards the central striker/goal.
        base,speed=super().dribble_target(i);team=int(self.team[i]);P=self.att(self.pos,team);me=P[i]
        role=self.players[i]['position'];t=self.tactics_for(team)
        if (self._kickoff_protected() or self.setpiece or self.s.dead_kind or
            (self.kick_plan and self.kick_plan.get('release_at') is not None and self.s.t<self.kick_plan['release_at']+9)):
            return base,speed
        if role not in self._wide_roles or abs(me[1]-34)<9:return base,speed
        defenders=[int(j) for j in self.opps(team) if not self.is_gk[j] and self.ids[j] not in self.dismissed_ids]
        if not defenders:return base,speed
        nearest=min(defenders,key=lambda j:np.linalg.norm(P[j]-me));gap=float(np.linalg.norm(P[nearest]-me))
        skill=self.a('dribbling',i)
        if gap<8 and P[nearest,0]>me[0]-2:
            side=1. if me[1]>=P[nearest,1] else -1.
            if me[1]<8:side=1.
            if me[1]>60:side=-1.
            # A changing lane and a short diagonal carry are both visible in
            # normal frames. The opponent can still close and win the ball.
            feint=math.sin(self.s.t*1.5+i)*(.55+.8*skill)
            target=me+np.array([3.5+1.2*skill,side*(2.5+2*skill)+feint])
            return self.raw(pitch.clamp_to_pitch(target,1.5),team),min(self.pace[i]*.83,3.5+1.8*skill)
        if t['attacking_area']=='wide' and me[0]<84:
            q=self.att(base,team);q[1]=.65*q[1]+.35*me[1]
            return self.raw(pitch.clamp_to_pitch(q,1.5),team),speed
        return base,speed

    def decide(self):
        s=self.s;plan=self.kick_plan
        # Preserve set-piece execution and the complete, protected kickoff
        # sequence—including its gradual return to open-play shape.
        if (s.owner is None or s.dead_kind is not None or self.setpiece or self._kickoff_protected() or
            (plan and s.t<plan['until'] and (plan['completed']<4 or
             (plan.get('release_at') is not None and s.t<plan['release_at']+9)))):
            return super().decide()
        if plan:self.kick_plan=None
        i=int(s.owner);team=int(self.team[i]);P=self.att(self.pos,team);V=self.vel*self.attack_dir[team]
        me=P[i];opp=self.opps(team);near=self.nearest_opp_dist(i);vision=self.a('vision',i)
        t=self.tactics_for(team);adv={t['adv_attack_1'],t['adv_attack_2']}
        possession=t['attacking_style']=='possession_game';long=t['build_up']=='long_pass'
        offside=pitch.offside_players(P,self.mates(i),opp,self.att(s.ball,team)[0],i)
        options=[];distance=float(pitch.distance_to_goal(me)[0])
        if not self.is_gk[i] and distance<36:
            q=xg_model(me,P[opp[~self.is_gk[opp]]],header=self.is_header())
            shot=.29+max(0.,26-distance)*.046+q*1.05+.05*self.a('finishing',i)+self._shot_distance_adjustment(distance)
            if distance>26:shot-=.18
            if abs(me[1]-34)>19:shot-=.16
            if possession:shot-=.06
            options.append((shot,'shot',None,None))
        for j in self.mates(i):
            if self.ids[j] in self.dismissed_ids:continue
            if self.is_gk[j] and not (me[0]<42 and (near<9 or possession)):continue
            if j in offside and self.rng.random()<.97:continue
            targets=[P[j]+V[j]*.35]
            if V[j][0]>1.5 and self.rng.random()<vision:
                targets.append(P[j]+V[j]*.8)
            for tgt in targets:
                tgt=pitch.clamp_to_pitch(tgt,1.5);d=float(np.linalg.norm(tgt-me))
                if d<4 or d>25+35*vision:continue
                angle=self.angle_off(i,self.raw(tgt,team))
                if angle>FOV and self.rng.random()>.35+.5*vision:continue
                lane=float(np.min(pitch.point_segment_distance(P[opp],me,tgt)))
                space=float(np.min(np.linalg.norm(P[opp]-tgt,axis=1)))
                safety=min(lane,5)/5*min(space,8)/8
                progress=float(np.clip((tgt[0]-me[0])/40,-.55,1.))
                score=.18+.58*safety+progress*(.43 if possession else .72)
                if possession:score+=.18*safety-.10*max(0.,progress)
                if long:
                    score+=.22*min(d/38,1.)+(0.13 if me[0]<50 and tgt[0]-me[0]>18 else 0.)
                else:score-=max(0.,d-18)*.012
                if 'tiki_taka' in adv:score-=max(0.,d-12)*.014
                if t['attacking_area']=='wide':score+=.16*abs(tgt[1]-34)/34
                else:score+=.06*(1-abs(tgt[1]-34)/34)
                # Wide deliveries to actual box runners, including midfielders.
                if abs(me[1]-34)>14 and me[0]>65 and tgt[0]>78 and 15<tgt[1]<53:
                    score+=.14+(.15 if 'centering_targets' in adv else 0.)
                if tgt[0]>82 and 14<tgt[1]<54:score+=.08
                score-=.2*max(0.,angle-OPEN_BODY)/(math.pi-OPEN_BODY)
                options.append((score,'pass',int(j),tgt))
        if not self.is_gk[i]:
            ahead=[np.linalg.norm(P[o]-me) for o in opp if P[o,0]>me[0]]
            space=min(ahead) if ahead else 30.
            carry=.30+.30*min(space,12)/12-(.28 if near<2.5 else 0)-(.24 if me[0]>94 else 0)
            if possession:carry+=.15
            if self.players[i]['position'] in self._wide_roles:carry+=.07*self.a('dribbling',i)
            options.append((carry,'carry',None,None))
        if not options:s.decide_at=s.t+.5;return
        # Softmax keeps decisions varied even when the same player has a
        # slightly higher forward score in successive possessions.
        scores=np.array([x[0] for x in options]);temperature=.14+.08*(1-vision)
        # Ten passing candidates must not drown out the single carry or shot
        # candidate merely because there are more of them.
        passes=sum(x[1]=='pass' for x in options)
        if passes:
            scores-=np.array([temperature*math.log(passes) if x[1]=='pass' else 0. for x in options])
        weights=np.exp((scores-scores.max())/temperature);weights/=weights.sum()
        _,kind,j,tgt=options[int(self.rng.choice(len(options),p=weights))]
        if kind=='carry':
            s.decide_at=s.t+(.8 if possession else .5)+self.rng.exponential(.65);return
        if kind=='shot':self.shoot(i)
        else:self.pass_ball(i,j,self.raw(tgt,team),offside=j in offside)
        if s.mode!='dead':s.dead_kind=None

    def launch(self,i,j,aim,lofted,ev,kind,pace=1.0):
        if kind=='pass' and j is not None and not self.s.dead_kind:
            team=int(self.team[i]);start=self.att(self.pos[i],team);end=self.att(aim,team)
            if start[0]>65 and abs(start[1]-34)>14 and end[0]>78 and 15<end[1]<53:
                # Both lofted crosses and low cut-backs are physical passes;
                # either team can intercept or win them.
                ev['cross']=True
        super().launch(i,j,aim,lofted,ev,kind,pace)



class SmoothPassingMatchEngine(CreativeAttackMatchEngine):
    """Calibrate pass pace to the noisy destination without changing contact rules."""
    def launch(self, i, j, aim, lofted, ev, kind, pace=1.0):
        # Let the inherited code apply throw-in clipping, cross classification,
        # event logging and the original shot physics first.
        super().launch(i, j, aim, lofted, ev, kind, pace)
        f = self.s.flight
        if kind != 'pass' or f is None or f.length < 1e-4:
            return
        direction = (f.target - f.start) / f.length
        # The fixed-step integrator subtracts drag *before* moving. A full
        # step of extra launch speed conservatively offsets that discretisation.
        # Body shape affects arrival speed as well as the inherited aim error,
        # rather than reducing the speed required to cover the whole distance.
        arrival = 2.5 + 1.5 * _clamp(pace, 0.7, 1.0)
        if f.lofted:
            # The existing landing rule retains 40% of horizontal speed.
            drag = BALL_DECEL * 0.4
            terminal = arrival / 0.4
            v0 = max(float(np.linalg.norm(self.s.ball_v)),
                     math.sqrt(terminal**2 + 2 * drag * f.length) + drag * DT)
        else:
            drag = BALL_DECEL
            v0 = math.sqrt(arrival**2 + 2 * drag * f.length) + drag * DT
        self.s.ball_v = direction * v0


class SteadyPassingMatchEngine(SmoothPassingMatchEngine):
    """Keep a pass at a steady, bounded pace until it reaches its noisy aim."""
    def launch(self, i, j, aim, lofted, ev, kind, pace=1.0):
        super().launch(i, j, aim, lofted, ev, kind, pace)
        f = self.s.flight
        if kind == 'pass' and f is not None and f.length > 1e-4:
            speed = _clamp(8.0 + 0.22 * f.length, 9.0, 18.0) * (0.9 + 0.1 * _clamp(pace, .7, 1.0))
            self.s.ball_v = (f.target - f.start) / f.length * speed

    def step_ball(self):
        s = self.s
        f = s.flight
        steady = bool(s.mode == 'flight' and f and f.kind == 'pass' and
                      np.linalg.norm(s.ball - f.start) < f.length + max(2., .12 * f.length))
        was_landed = bool(f and f.landed)
        if steady:
            speed = float(np.linalg.norm(s.ball_v))
            if speed > 1e-6:
                drag = BALL_DECEL * (0.4 if f.lofted and not f.landed else 1.)
                # Cancel the inherited drag for the in-flight part only; all
                # contacts, bounds checks, loft heights and loose-ball friction
                # remain physical. No steering or automatic reception.
                s.ball_v *= (speed + drag * DT) / speed
        super().step_ball()
        if steady and s.flight is f and not was_landed and f.landed:
            # The old model instantaneously discarded 60% of speed on landing.
            s.ball_v /= .4


class PitchAlignedMatchEngine(SteadyPassingMatchEngine):
    """Penalty-area boundaries and a measured preference for closer chances."""
    def _penalty_spot_x(self):
        return pitch.LENGTH-11.
    def _penalty_area(self, p):
        epsilon=1e-9  # Account for floating-point mirroring at the painted lines.
        return bool(pitch.LENGTH-pitch.PENALTY_AREA_DEPTH-epsilon <= p[0] <= pitch.LENGTH+epsilon and
                    abs(p[1]-pitch.HALF_WIDTH) <= pitch.PENALTY_AREA_WIDTH/2+epsilon)

    def _shot_distance_adjustment(self, distance):
        # Still permit occasional long shots, but discourage repeated speculative
        # efforts relative to advancing, carrying or passing to a better chance.
        return -min(.6, max(0., distance-20.)*.04)


class IndividualTacticsMatchEngine(PitchAlignedMatchEngine):
    """Apply optional player assignments to moving tactical targets, not outcomes.

    Legacy tactics without assignments keep their previous automatic behaviour.
    An assigned player who leaves the pitch simply stops receiving the role.
    """
    def team_targets(self,team):
        t=self.tactics_for(team);assignments=t.get('player_assignments',{})
        slots=('adv_attack_1','adv_attack_2','adv_defence_1','adv_defence_2')
        chosen={key:list(assignments[key]) for key in slots if key in assignments and isinstance(assignments[key],list) and assignments[key]}
        if not chosen:return super().team_targets(team)
        saved={key:t[key] for key in slots}
        try:
            # Suppress only assigned individual instructions in the inherited
            # role-based model, leaving other tactical effects unchanged.
            for key in chosen:
                if saved[key] in ('anchoring','defensive','centering_targets','counter_target'):t[key]='off'
            idx,target,cap=super().team_targets(team)
        finally:
            t.update(saved)
        s=self.s
        if (s.mode not in ('owned','flight') or self.setpiece or self._kickoff_protected() or
            s.dead_kind or (self.kick_plan and self.kick_plan.get('release_at') is not None and s.t<self.kick_plan['release_at']+9)):
            return idx,target,cap
        shape=self.att(target,team);ball=self.att(s.ball,team);own=s.poss_team==team
        excluded={s.owner}
        if s.flight:excluded.add(s.flight.recipient)
        applied=set()
        for key in slots:
            instruction=saved[key]
            for pid in chosen.get(key,[]):
                if (instruction,pid) in applied:continue
                applied.add((instruction,pid))
                candidates=[(k,int(i)) for k,i in enumerate(idx) if self.ids[i]==pid]
                if not candidates:continue
                k,i=candidates[0]
                if self.is_gk[i] or pid in self.dismissed_ids or i in excluded:continue
                if own and instruction=='anchoring':shape[k,1]=self.base[i,1]
                elif own and instruction=='defensive':shape[k,0]-=7.
                elif own and instruction=='centering_targets' and ball[0]>55 and abs(ball[1]-34)>12:
                    shape[k]=[91.,34+(self.base[i,1]-34)*.35]
                elif not own and instruction=='counter_target':shape[k,0]=max(shape[k,0],65.)
        shape[:,0]=np.clip(shape[:,0],1,104);shape[:,1]=np.clip(shape[:,1],1,67)
        return idx,self.raw(shape,team),cap


def _timing(m):
    return (6,12) if m.get('engine_version')=='spatial-1' else (SIM_PER_REAL,4.8 if m.get('engine_version') in ('spatial-4','spatial-5','spatial-6','spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17') else SIM_SECONDS_PER_MINUTE)


def _slots(formation):
    rows=sorted(FORMATIONS[formation]['rows'],key=lambda x:x['y'],reverse=True)
    return [(slot,row) for row in rows for slot in row['slots']]


def _profile(pid, role, style, creative=False):
    from app.simulation import fit
    p=CATALOG[pid];stats=p.get('all_stats') or {};factor=fit(pid,role)
    def attr(key):
        try:return _clamp(float(stats.get(key,p.get('ovr',60)) or p.get('ovr',60))*factor/100,.2,.99)
        except (ValueError,TypeError):return .6
    profile={'pace':5.3+3.1*attr('Speed'),'passing':attr('LowPass'),'vision':attr('OffensiveAwareness'),
            'risk':{'counter':.65,'possession':.28}.get(style,.42),'tackling':attr('BallWinning'),
            'finishing':attr('Finishing'),'heading':attr('Heading'),'jump':attr('Jump'),'composure':attr('BallControl'),'keeper':attr('GKReflexes')}
    if creative:profile['dribbling']=attr('Dribbling')
    return profile


def _configure(engine,m):
    engine.uids=[m['home'],m['away']];engine.ids=[];engine.players=[];bases=[]
    if isinstance(engine,TacticalMatchEngine):
        from app.tactics import from_saved
        engine.tactics=[from_saved(m['tactics'][uid]) for uid in engine.uids]
    for team,uid in enumerate(engine.uids):
        tactic=m['tactics'][uid];engine.teams[team]['press']={'low':.25,'balanced':.5,'high':.8}.get(tactic.get('press'),.5)
        width={'narrow':.8,'balanced':1.,'wide':1.15}.get(tactic.get('width'),1.)
        if isinstance(engine,MatchdayEngine):width*=1.18
        for slot_i,(slot,row) in enumerate(_slots(m['formations'][uid])):
            pid=m['lineups'][uid][slot_i];role=slot['pos'];group=row['group'];base=[6. if slot_i==0 else 30.+(1.-row['y'])*44.,34.+(slot['x']-.5)*58.*width]
            engine.ids.append(pid);bases.append(base)
            engine.players.append({'idx':team*11+slot_i,'team_idx':team,'slot':slot_i,'number':slot_i+1,'name':CATALOG[pid]['name'], 'position':role,'role':group,'base':base,'attrs':_profile(pid,role,tactic.get('style'),isinstance(engine,CreativeAttackMatchEngine))})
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
    extras={}
    if isinstance(e,MatchdayEngine):extras={'dismissed_ids':sorted(e.dismissed_ids),'bookings':e.bookings,'kickoff_until':e.kickoff_until,'kickoff_anchors':e.kickoff_anchors}
    if isinstance(e,StagedMatchEngine):extras.update({'kickoff_passes':e.kickoff_passes,'kickoff_team':e.kickoff_team,'restart_info':e.restart_info})
    if isinstance(e,SituationalMatchEngine):extras.update({'setpiece':e.setpiece,'kick_plan':e.kick_plan})
    if isinstance(e,MatchRealismEngine):extras['transitions']=e.transitions
    return _plain({**extras,'steps':steps,'rng':e.rng.bit_generator.state,'pos':e.pos,'vel':e.vel,'noise':e.noise,'face':e.face,'attack_dir':e.attack_dir,'state':s,'score':e.score})


def _restore(m):
    raw=m['spatial_private'];cls={'spatial-1':SpatialEngine,'spatial-2':AttackingSpatialEngine,'spatial-3':MatchdayEngine,'spatial-4':StagedMatchEngine,'spatial-5':BalancedMatchEngine,'spatial-7':TacticalMatchEngine,'spatial-8':MatchRealismEngine,'spatial-9':ThrowInMatchEngine,'spatial-10':FinishingMatchEngine,'spatial-11':KickoffRecoveryMatchEngine,'spatial-12':CreativeAttackMatchEngine,'spatial-13':SmoothPassingMatchEngine,'spatial-14':SteadyPassingMatchEngine,'spatial-15':PitchAlignedMatchEngine,'spatial-16':PitchAlignedMatchEngine,'spatial-17':IndividualTacticsMatchEngine}.get(m.get('engine_version'),SituationalMatchEngine)
    e=cls(seed=m['seed']);_configure(e,m)
    e.quick_calculation=m.get('quick_sim',{}).get('status')=='running'
    e.rng.bit_generator.state=raw['rng'];e.pos=np.array(raw['pos'],float);e.vel=np.array(raw['vel'],float);e.noise=np.array(raw['noise'],float);e.face=np.array(raw['face'],float);e.attack_dir=raw['attack_dir'];e.score=list(raw['score'])
    data=dict(raw['state']);data['ball']=np.array(data['ball'],float);data['ball_v']=np.array(data['ball_v'],float)
    for k in ('no_touch','stunned','runs'):data[k]={int(i):v for i,v in data[k].items()}
    data['pressured']=set(data['pressured']);flight=data.get('flight')
    if flight:
        flight=dict(flight);flight['target']=np.array(flight['target'],float);flight['start']=np.array(flight['start'],float);data['flight']=Flight(**flight)
    e.s=State(**data);e.events=[];e.frames=[]
    if isinstance(e,MatchdayEngine):
        e.dismissed_ids=set(raw.get('dismissed_ids',[]));e.bookings=dict(raw.get('bookings',{}));e.kickoff_until=raw.get('kickoff_until',0.)
        anchors=raw.get('kickoff_anchors');e.kickoff_anchors=np.array(anchors,float) if anchors is not None else None
        e._park_dismissed()
    if isinstance(e,StagedMatchEngine):
        e.kickoff_passes=raw.get('kickoff_passes',0);e.kickoff_team=raw.get('kickoff_team');e.restart_info=raw.get('restart_info')
    if isinstance(e,SituationalMatchEngine):
        e.setpiece=raw.get('setpiece');e.kick_plan=raw.get('kick_plan')
    if isinstance(e,MatchRealismEngine):e.transitions=dict(raw.get('transitions',{}))
    return e


def _frame(e):
    return {'players':{uid:[None if isinstance(e,MatchdayEngine) and e.ids[t*11+i] in e.dismissed_ids else [round(float(x)/105,4),round(float(y)/68,4)] for i,(x,y) in enumerate(e.pos[t*11:t*11+11])] for t,uid in enumerate(e.uids)},
            'ball':[round(float(e.s.ball[0])/105,4),round(float(e.s.ball[1])/68,4)], 'height':round(float(e.s.ball_z),2), 'lob_height':round(float(e.s.ball_z),2) if e.s.flight and e.s.flight.kind=='pass' and e.s.flight.lofted else 0., 'mode':e.s.mode}


def initialize(m, version='spatial-17'):
    e=({'spatial-17':IndividualTacticsMatchEngine,'spatial-16':PitchAlignedMatchEngine,'spatial-15':PitchAlignedMatchEngine,'spatial-14':SteadyPassingMatchEngine,'spatial-13':SmoothPassingMatchEngine,'spatial-12':CreativeAttackMatchEngine,'spatial-11':KickoffRecoveryMatchEngine,'spatial-10':FinishingMatchEngine,'spatial-9':ThrowInMatchEngine,'spatial-8':MatchRealismEngine,'spatial-7':TacticalMatchEngine}.get(version,SituationalMatchEngine))(seed=m['seed']);_configure(e,m);e.kickoff(0)
    m['spatial_private']=_serialize(e,0);m['world']={'frames':[_frame(e)],'duration':0,'sequence':0};m['engine_version']=version
    if version in ('spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17'):m['clock']={'half':1,'start':0,'lost':0.,'deadline':None};m['clock_label']='0'
    else:m.pop('clock',None);m.pop('clock_label',None)


def _period_clock(half):
    return {1:(0,45),2:(45,45),3:(90,15),4:(105,15)}[half]


def _event_clock(m,ev):
    c=m['clock'];period=ev.get('period',c['half'])
    elapsed=max(0.,(ev.get('t',0)-c['start']*DT)/_timing(m)[1])
    start,length=_period_clock(period);base=start+length
    if elapsed>=length:return base,f"{base}+{int(elapsed-length)+1}"
    minute=start+int(elapsed)
    return minute,str(minute)


def _translate_events(m, events, previous_pass=None):
    from app import simulation as sim
    sim._stat_defaults(m)
    def completed(ev):
        uid=ev['uid'];m['stats'][uid]['completed_passes']+=1
        sim.record_performance(m,uid,ev.get('pid'),'completed_passes')
        receiver=ev.get('receiver',ev.get('recipient'))
        if receiver is not None:
            m.setdefault('spatial_last_pass',{})[uid]={'passer':ev.get('pid'),'receiver':m['lineups'][uid][int(receiver)%11],'time':ev.get('t',0)}
    def resolved(ev):
        outcome=ev.get('outcome');kind=ev.get('type');uid=ev.get('uid');pid=ev.get('pid')
        if kind=='pass':
            if outcome=='complete':completed(ev)
            elif outcome in ('out','intercepted'):sim.record_performance(m,uid,pid,'failed_passes')
        elif kind=='shot' and outcome in ('off_target','out','saved','blocked'):
            if ev.get('set_piece')=='penalty':sim.record_performance(m,uid,pid,'missed_penalties')
            elif outcome in ('off_target','out'):sim.record_performance(m,uid,pid,'missed_shots')
    if previous_pass:
        resolved(previous_pass)
        # A shot can be launched in one batch and resolved in another. Attach
        # its outcome to the original public event, not to the keeper's save.
        if previous_pass.get('type')=='shot' and previous_pass.get('set_piece')=='penalty' and previous_pass.get('outcome'):
            for recorded in reversed(m['events']):
                if (recorded.get('type')=='shot' and recorded.get('set_piece')=='penalty' and
                    recorded.get('team')==previous_pass.get('uid') and recorded.get('player')==previous_pass.get('pid') and
                    recorded.get('spatial_time')==previous_pass.get('t') and recorded.get('spatial_period')==previous_pass.get('period',1) and
                    'spatial_time' in recorded):
                    recorded['outcome']=previous_pass['outcome'];break
    for ev in events:
        kind=ev['type'];uid=ev.get('uid');pid=ev.get('pid');st=m['stats'].get(uid,{})
        pname=CATALOG[pid]['name'] if pid in CATALOG else None
        text=None;extra={}
        if kind=='pass':
            st['passes']+=1
            resolved(ev)
            recipient=ev.get('recipient');receiver=CATALOG.get(m['lineups'][uid][recipient%11],{}).get('name','a teammate') if recipient is not None else 'a teammate'
            text=(f'{pname} takes the throw-in towards {receiver}.' if ev.get('set_piece')=='throw_in' else f'{pname} plays a pass towards {receiver}.')
            if m.get('engine_version') in ('spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17'):extra['set_piece']=ev.get('set_piece')
        elif kind=='shot':
            resolved(ev)
            st['shots']+=1;st['xg']=round(st['xg']+ev['xg'],4);text=f"{pname} {'heads at goal' if ev.get('header') else 'shoots'+(' from the penalty spot' if ev.get('set_piece')=='penalty' else '')}!";extra={'xg':ev['xg'],'set_piece':ev.get('set_piece'),'distance':ev.get('distance'),'header':bool(ev.get('header'))}
            if ev.get('set_piece')=='penalty':
                extra.update({'outcome':ev.get('outcome'),'spatial_time':ev.get('t'),'spatial_period':ev.get('period',1)})
            last=m.get('spatial_last_pass',{}).get(uid,{})
            if last.get('receiver')==pid and last.get('passer')!=pid and ev.get('t',0)-last.get('time',-999)<12:
                st['xa']=round(st['xa']+ev['xg'],4);extra['assist']=last['passer']
            m['spatial_shot_assist']={'player':pid,'team':uid,'assist':extra.get('assist'),'set_piece':ev.get('set_piece')}
            if m.get('performance_model')==2:
                sim.record_performance(m,uid,pid,'xg',ev['xg'])
                if extra.get('assist'):sim.record_performance(m,uid,extra['assist'],'xa',ev['xg'])
            m.get('spatial_last_pass',{}).pop(uid,None)
        elif kind=='goal':
            m.get('spatial_last_pass',{}).clear()
            st['goals']+=1;st['on_target']+=1;text=f'GOAL! {pname} scores!'
            shot=m.pop('spatial_shot_assist',{})
            if shot.get('player')==pid and shot.get('team')==uid and shot.get('set_piece')=='penalty':
                extra['set_piece']='penalty'
                if m.get('performance_model')==2:sim.record_performance(m,uid,pid,'penalty_goals')
            if m.get('performance_model')==2:sim.record_performance(m,uid,pid,'shots_on_target')
            if shot.get('player')==pid and shot.get('team')==uid and shot.get('assist'):
                extra['assist']=shot['assist'];sim.record_performance(m,uid,shot['assist'],'assists')
        elif kind=='save':
            st['saves']+=1;other=m['away'] if uid==m['home'] else m['home'];m['stats'][other]['on_target']+=int(ev.get('on_target',True));text=f'{pname} saves the shot!'
            if ev.get('penalty_save') is True:
                extra['penalty_save']=True;sim.record_performance(m,uid,pid,'penalties_saved')
            shot=m.get('spatial_shot_assist',{})
            if m.get('performance_model')==2 and ev.get('on_target',True) and shot.get('team')==other:sim.record_performance(m,other,shot.get('player'),'shots_on_target')
        elif kind=='block':m.get('spatial_last_pass',{}).clear();text=f'{pname} blocks the shot.'
        elif kind=='tackle':
            if ev.get('won'):m.get('spatial_last_pass',{}).clear()
            st['tackles']+=1;text=f'{pname} challenges for the ball.'
        elif kind=='interception':m.get('spatial_last_pass',{}).clear();text=f'{pname} intercepts the pass.'
        elif kind=='ball_recovery' and m.get('engine_version') in ('spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17'):m.get('spatial_last_pass',{}).clear()
        elif kind=='yellow_card':st['yellow_cards']=st.get('yellow_cards',0)+1;text=f'Yellow card for {pname}.'
        elif kind=='red_card':st['red_cards']=st.get('red_cards',0)+1;text=f"Red card for {pname} ({ev.get('reason','foul')})."
        elif kind=='offside':
            if 'offsides' not in st:st['offsides']=sum(1 for event in m['events'] if event.get('type')=='offside' and event.get('team')==uid)
            st['offsides']+=1;text=f'{pname} is caught offside.'
        elif kind in ('manager_yellow','manager_red'):
            side='Home' if uid==m['home'] else 'Away'
            text=f'{side} manager booked for dissent.' if kind=='manager_yellow' else f'{side} manager sent off for a second caution (dissent).'
            extra={'official':True,'reason':'dissent'}
        elif kind=='foul':m.get('spatial_last_pass',{}).clear();st['fouls']+=1;text=f"Foul by {pname}. {'Penalty awarded!' if ev.get('penalty') else 'Free kick awarded.'}"
        elif kind in ('throw_in','corner','goal_kick','free_kick','penalty'):
            m.get('spatial_last_pass',{}).clear()
            if kind=='throw_in':st['throw_ins']+=1
            if kind=='corner':st['corners']+=1
            text={'throw_in':'Ball out of play. Throw-in awarded.','corner':'Corner kick.','goal_kick':'Goal kick.','free_kick':'Free kick.','penalty':'Penalty kick.'}[kind]
        elif kind=='kickoff':m.get('spatial_last_pass',{}).clear();text='Kick-off.'
        perf_key={'pass':'passes','shot':'shots','goal':'goals','save':'saves','block':'blocks',
                  'interception':'interceptions','yellow_card':'yellow_cards','red_card':'red_cards',
                  'offside':'offsides','foul':'fouls'}.get(kind)
        if kind=='tackle' and m.get('performance_model')==2:sim.record_performance(m,uid,pid,'tackles')
        if kind=='tackle' and ev.get('won'):perf_key='tackles_won'
        if perf_key:sim.record_performance(m,uid,pid,perf_key)
        if text:
            sim.add(m,kind,text,uid,pid,**extra)
            seconds=ev.get('t',0)
            if m.get('engine_version') in ('spatial-3','spatial-4','spatial-5','spatial-6'):
                if ev.get('period',1)==1:seconds=min(seconds,45*_timing(m)[1])
                else:seconds=max(0,seconds-m.get('half_extra_steps',0)*DT)
            if m.get('engine_version') in ('spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17'):
                minute,label=_event_clock(m,ev)
                m['events'][-1]['minute']=minute;m['events'][-1]['minute_label']=label
            else:m['events'][-1]['minute']=min(90,int(seconds/_timing(m)[1]))



def _set_discipline(m,e):
    if isinstance(e,MatchdayEngine):
        m['dismissed']={uid:[pid for pid in m['lineups'][uid] if pid in e.dismissed_ids] for uid in e.uids}


def _blend_frame(a,b,f):
    def point(p,q):
        if p is None or q is None:return q
        return [round(p[i]+(q[i]-p[i])*f,4) for i in range(2)]
    return {'players':{uid:[point(p,q) for p,q in zip(points,b['players'][uid])] for uid,points in a['players'].items()},
            'ball':point(a['ball'],b['ball']),'height':0,'mode':'setup'}


def _world(m,frames,duration):
    seq=m.get('world',{}).get('sequence',0)+1
    m['world']={'frames':frames,'duration':max(.05,round(duration,3)),'sequence':seq}


def _apply_substitutions(m):
    """Collect only substitutions that actually passed the server validation."""
    from app import simulation as sim
    changes=sim.apply_subs(m)
    if changes:m.setdefault('_substitution_notice',[]).extend(changes)


def _show_substitutions(m, next_presentation=None):
    changes=m.pop('_substitution_notice',[])
    if not changes:return False
    # Multiple submitted XIs at one stoppage form one ordered announcement.
    m['presentation']={'kind':'substitution','changes':changes,'remaining':4.0,'next':next_presentation}
    return True


def _presentation_tick(s,wall_seconds):
    """Stop the clock for the announcement, then visibly reset for kick-off."""
    from app import simulation as sim
    m=s['match'];p=m['presentation'];real=max(0.,wall_seconds)/max(1,m['speed'])
    previous=p['remaining'];p['remaining']=max(0.,previous-real)
    if p['kind']=='setup':
        tr=m['_match_transition'];duration=tr['duration']
        a=1-previous/duration;b=1-p['remaining']/duration
        _world(m,[_blend_frame(tr['from'],tr['to'],a),_blend_frame(tr['from'],tr['to'],b)],real)
        if p['remaining']<=0:
            m.pop('presentation',None);m.pop('_match_transition',None)
        return True
    # Keep the last on-field positions frozen while the banner is displayed.
    _world(m,[m['world']['frames'][-1]],real)
    if p['remaining']>0:return True
    if m.get('engine_version') in ('spatial-4','spatial-5','spatial-6','spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17') and p['kind']=='goal_pending':
        # The goal is translated only after the physical frame is buffered.
        # Look up the just-recorded goal once, before displaying its card.
        goal=next((ev for ev in reversed(m['events']) if ev.get('type')=='goal'),None)
        if goal and goal.get('player')==p.get('player') and goal.get('team')==p.get('team') and goal.get('assist'):
            p['assist']=goal['assist']
        p['kind']='goal';p['remaining']=3.5;return True
    if m.get('engine_version') in ('spatial-4','spatial-5','spatial-6','spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17') and p['kind']=='restart_pending':
        e=_restore(m);steps=m['spatial_private']['steps']
        if m['pending']:
            before_subs=sum(m['subs'].values());(_apply_substitutions(m) if int(m.get('engine_version','spatial-0').split('-')[-1])>=8 else sim.apply_subs(m));_configure(e,m)
            if m.get('engine_version') in ('spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17'):_add_lost(m,(sum(m['subs'].values())-before_subs)*.5)
        e.activate_restart();_translate_events(m,e.events);e.events=[]
        m['spatial_private']=_serialize(e,steps)
        continuation={'kind':'restart','restart':p['restart'],'team':p['team'],'remaining':1.5}
        if not _show_substitutions(m,continuation):m['presentation']=continuation
        _world(m,[_frame(e)],real);return True
    if m.get('engine_version') in ('spatial-4','spatial-5','spatial-6','spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17') and p['kind']=='restart':
        m.pop('presentation',None);return True
    steps=m['spatial_private']['steps'];rate,spm=_timing(m);half=int(45*spm/DT)
    clock_steps=steps-m.get('half_extra_steps',0)
    due=(m['clock']['deadline'] is not None and steps>=m['clock']['deadline']) if m.get('engine_version') in ('spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17') else clock_steps>=2*half
    if p['kind']=='goal' and due and m.get('engine_version') in ('spatial-16','spatial-17') and m['clock']['half']>=2:
        m.pop('presentation',None);_end_period(s,steps);return True
    if p['kind']=='goal' and due and (m.get('engine_version') not in ('spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17') or m['clock']['half']==2):
        m.pop('presentation',None);sim.finish_match(s,m,int(m['seed'])+steps);return True
    e=_restore(m);before=_frame(e)
    half_due=(m['clock']['deadline'] is not None and steps>=m['clock']['deadline']) if m.get('engine_version') in ('spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17') else clock_steps>=half
    if p['kind']=='goal' and e.s.period==1 and half_due:
        sim.add(m,'halftime','Half-time. Teams change ends.')
        m['presentation']={'kind':'halftime','remaining':3.0};return True
    if m['pending']:
        before_subs=sum(m['subs'].values());(_apply_substitutions(m) if int(m.get('engine_version','spatial-0').split('-')[-1])>=8 else sim.apply_subs(m));_configure(e,m)
        if m.get('engine_version') in ('spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17'):_add_lost(m,(sum(m['subs'].values())-before_subs)*.5)
    if p['kind'] in ('halftime','extra_time_break','extra_time_halftime'):
        period={'halftime':2,'extra_time_break':3,'extra_time_halftime':4}[p['kind']]
        e.s.period=period;e.attack_dir=[1,-1] if period%2 else [-1,1];e.s.no_touch={};e.s.runs={};e.s.stunned={}
        team=0 if period==3 else 1
        if m.get('engine_version') in ('spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17'):
            m['clock']={'half':period,'start':steps,'lost':0.,'deadline':None};m['minute']=_period_clock(period)[0];m['clock_label']=str(m['minute'])
    else:team=int(e.s.poss_team)
    e.kickoff(team);_translate_events(m,e.events);e.events=[]
    after=_frame(e);m['spatial_private']=_serialize(e,steps)
    if m.get('engine_version') in ('spatial-4','spatial-5','spatial-6','spatial-7','spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17'):
        m.pop('presentation',None);_show_substitutions(m);_world(m,[after],real);return True
    m['_match_transition']={'from':before,'to':after,'duration':2.5}
    m['presentation']={'kind':'setup','remaining':2.5}
    _world(m,[before],real)
    return True

def advance(s, wall_seconds):
    """Advance by scaled wall seconds; snapshots, events and score come from one world."""
    from app import simulation as sim
    m=s['match']
    if m.get('engine_version') in ('spatial-16','spatial-17') and m.get('shootout') and m['shootout'].get('status')=='active':return _shootout_tick(s,wall_seconds)
    if m.get('engine_version') in ('spatial-8','spatial-9','spatial-10','spatial-11','spatial-12','spatial-13','spatial-14','spatial-15','spatial-16','spatial-17'):return _advance_v8(s,wall_seconds)
    if m.get('engine_version')=='spatial-7':return _advance_v7(s,wall_seconds)
    if m.get('engine_version') in ('spatial-3','spatial-4','spatial-5','spatial-6') and m.get('presentation'):
        return _presentation_tick(s,wall_seconds)
    e=_restore(m);steps=m['spatial_private']['steps']
    rate,seconds_per_minute=_timing(m);half_steps=int(45*seconds_per_minute/DT)
    physical=max(0.,wall_seconds)*rate+m['spatial_private'].get('remainder',0.)
    total=int((physical+1e-9)/DT);remainder=max(0.,physical-total*DT);sample=max(1,total//5)
    frames=[_frame(e)];old_flight=e.s.flight;old_event=old_flight.event if old_flight and old_flight.kind in ('pass','shot') else None
    sim._stat_defaults(m)
    penalty_in_progress=e.s.dead_kind=='penalty' or (e.s.flight is not None and e.s.flight.kind=='shot' and e.s.flight.event.get('set_piece')=='penalty')
    for n in range(total):
        clock_steps=steps-m.get('half_extra_steps',0) if m.get('engine_version') in ('spatial-3','spatial-4','spatial-5','spatial-6') else steps
        in_half_extension=m.get('engine_version') in ('spatial-3','spatial-4','spatial-5','spatial-6') and e.s.period==1 and clock_steps>=half_steps and penalty_in_progress
        if clock_steps==half_steps and not in_half_extension:
            if m.get('engine_version') in ('spatial-3','spatial-4','spatial-5','spatial-6') and e.s.period==1:
                _translate_events(m,e.events,old_event);e.events=[];old_event=None
                sim.add(m,'halftime','Half-time. Teams change ends.')
                frames.append(_frame(e))
                m['presentation']={'kind':'halftime','remaining':3.0}
                break
            if e.s.period==1:
                e.s.period=2;e.attack_dir=[-1,1];e.s.no_touch={};e.s.runs={};e.s.stunned={};e.kickoff(1)
                sim.add(m,'halftime','Half-time. Teams change ends.')
        if e.s.mode!='restart_wait':e.move_players();e.step_ball()
        steps+=1
        if in_half_extension:m['half_extra_steps']=m.get('half_extra_steps',0)+1
        clock_steps=steps-m.get('half_extra_steps',0) if m.get('engine_version') in ('spatial-3','spatial-4','spatial-5','spatial-6') else steps
        e.s.t=steps*DT;m['minute']=min(90,int(clock_steps*DT/seconds_per_minute))
        if e.s.mode=='owned' and e.s.owner is not None:m['stats'][e.uids[int(e.team[e.s.owner])]]['possession_ticks']+=DT
        goal_event=next((ev for ev in reversed(e.events) if ev['type']=='goal'),None) if e.s.mode=='pause' else None
        _set_discipline(m,e)
        if m['pending'] and e.s.mode in ('dead','pause','restart_wait'):
            # Apply once the world is dead; slot profiles change for the next play.
            _translate_events(m,e.events,old_event);e.events=[];old_event=None
            sim.apply_subs(m);_configure(e,m)
        if (n+1)%sample==0 or n==total-1:frames.append(_frame(e))
        if m.get('engine_version') in ('spatial-3','spatial-4','spatial-5','spatial-6') and e.s.mode=='pause':
            if goal_event:
                frames.append(_frame(e));m['presentation']={'kind':'goal_pending' if m.get('engine_version') in ('spatial-4','spatial-5','spatial-6') else 'goal','remaining':max(.2,wall_seconds/max(1,m['speed'])) if m.get('engine_version') in ('spatial-4','spatial-5','spatial-6') else 3.5,'player':goal_event.get('pid'),'team':goal_event.get('uid'),'score':list(e.score)}
                break
        if m.get('engine_version') in ('spatial-4','spatial-5','spatial-6') and e.s.mode=='restart_wait':
            info=e.restart_info;out=_frame(e);out['ball']=[round(info['out_start'][0]/105,4),round(info['out_start'][1]/68,4)]
            frames.extend([out,_frame(e)])
            m['presentation']={'kind':'restart_pending','restart':info['kind'],'team':e.uids[info['team']],'remaining':max(.8,wall_seconds/max(1,m['speed']))}
            break
        penalty_in_progress=e.s.dead_kind=='penalty' or (e.s.flight is not None and e.s.flight.kind=='shot' and e.s.flight.event.get('set_piece')=='penalty')
        if clock_steps>=2*half_steps and not penalty_in_progress:break
    _translate_events(m,e.events,old_event)
    clock_steps=steps-m.get('half_extra_steps',0) if m.get('engine_version') in ('spatial-3','spatial-4','spatial-5','spatial-6') else steps
    m['score']=list(e.score);m['minute']=min(90,int(clock_steps*DT/seconds_per_minute));m['tick']=m['minute']
    m['spatial_private']=_serialize(e,steps);m['spatial_private']['remainder']=remainder
    if m.get('engine_version') in ('spatial-3','spatial-4','spatial-5','spatial-6'):_world(m,frames,wall_seconds/max(m['speed'],1))
    else:m['world']={'frames':frames,'duration':round(wall_seconds/max(m['speed'],1),3),'sequence':steps}
    if clock_steps>=2*half_steps and not penalty_in_progress and not m.get('presentation'):
        sim.finish_match(s,m, int(m['seed'])+steps)
    return True


def _add_lost(m, minutes):
    """Heuristic allowances in match minutes; announced minimum can only grow."""
    if not minutes:return
    c=m['clock'];c['lost']+=minutes
    if c['deadline'] is not None:
        wanted=max(c['announced'],int(math.ceil(c['lost'])))
        if wanted>c['announced']:
            c['deadline']+=int((wanted-c['announced'])*_timing(m)[1]/DT)
            c['announced']=wanted


def _set_clock(m,steps):
    c=m['clock'];mins=(steps-c['start'])*DT/_timing(m)[1]
    start,length=_period_clock(c['half']);base=start+length
    if mins<length:
        m['minute']=start+int(mins);m['clock_label']=str(m['minute'])
    else:
        m['minute']=base;m['clock_label']=f'{base}+{int(mins-length)+1}'
    m['tick']=m['minute']


def _advance_v7(s,wall_seconds):
    from app import simulation as sim
    m=s['match']
    if m.get('presentation'):return _presentation_tick(s,wall_seconds)
    e=_restore(m);steps=m['spatial_private']['steps'];rate,spm=_timing(m);c=m['clock']
    physical=max(0.,wall_seconds)*rate+m['spatial_private'].get('remainder',0.)
    total=int((physical+1e-9)/DT);remainder=max(0.,physical-total*DT);sample=max(1,total//5)
    frames=[_frame(e)];old_flight=e.s.flight;old_event=old_flight.event if old_flight and old_flight.kind in ('pass','shot') else None
    sim._stat_defaults(m);event_count=0;finished=False
    for n in range(total):
        _set_clock(m,steps)
        if c['deadline'] is None and steps-c['start']>=int(45*spm/DT):
            c['announced']=max(1,int(math.ceil(c['lost'])))
            c['deadline']=c['start']+int((45+c['announced'])*spm/DT)
            sim.add(m,'added_time',f"At least {c['announced']} minute{'s' if c['announced']!=1 else ''} added.")
        penalty=e.s.dead_kind=='penalty' or (e.s.flight is not None and e.s.flight.kind=='shot' and e.s.flight.event.get('set_piece')=='penalty')
        if c['deadline'] is not None and steps>=c['deadline'] and not penalty:
            attack=c.get('attack')
            if attack is None:
                team=int(e.s.poss_team);ball=e.att(e.s.ball,team)
                dangerous=e.s.mode in ('owned','flight') and ball[0]>65
                if dangerous:
                    c['attack']={'team':team,'until':steps+int(18/DT)};attack=c['attack']
            active=attack and steps<attack['until'] and int(e.s.poss_team)==attack['team'] and e.s.mode in ('owned','flight') and e.att(e.s.ball,attack['team'])[0]>52.5
            if not active:
                if e.s.period==1:
                    # Flush the preceding on-field events before recording the whistle.
                    _translate_events(m,e.events,old_event);e.events=[];old_event=None
                    sim.add(m,'halftime','Half-time. Teams change ends.');frames.append(_frame(e));m['presentation']={'kind':'halftime','remaining':3.0}
                else:finished=True
                break
        setup=e.setpiece;was_dead=e.s.mode=='dead'
        if e.s.mode!='restart_wait':e.move_players();e.step_ball()
        if was_dead and setup and e.s.mode!='dead':
            # Ordinary restarts are not time lost; only a notably prolonged setup.
            excess=max(0.,e.s.t-setup['start']-16.)
            _add_lost(m,excess/spm*.2)
        steps+=1;e.s.t=steps*DT;_set_clock(m,steps)
        if e.s.mode=='owned' and e.s.owner is not None:m['stats'][e.uids[int(e.team[e.s.owner])]]['possession_ticks']+=DT
        for ev in e.events[event_count:]:
            if ev['type']=='goal':_add_lost(m,.6)
            elif ev['type'] in ('yellow_card','red_card'):_add_lost(m,.35)
        event_count=len(e.events)
        goal_event=next((ev for ev in reversed(e.events) if ev['type']=='goal'),None) if e.s.mode=='pause' else None
        _set_discipline(m,e)
        if m['pending'] and e.s.mode in ('dead','pause','restart_wait'):
            _translate_events(m,e.events,old_event);e.events=[];event_count=0;old_event=None
            count=sum(m['subs'].values());sim.apply_subs(m);_add_lost(m,(sum(m['subs'].values())-count)*.5);_configure(e,m)
        if (n+1)%sample==0 or n==total-1:frames.append(_frame(e))
        if e.s.mode=='pause' and goal_event:
            frames.append(_frame(e));m['presentation']={'kind':'goal_pending','remaining':max(.2,wall_seconds/max(1,m['speed'])),'player':goal_event.get('pid'),'team':goal_event.get('uid'),'score':list(e.score)};break
        if e.s.mode=='restart_wait':
            info=e.restart_info;out=_frame(e);out['ball']=[round(info['out_start'][0]/105,4),round(info['out_start'][1]/68,4)]
            frames.extend([out,_frame(e)]);m['presentation']={'kind':'restart_pending','restart':info['kind'],'team':e.uids[info['team']],'remaining':max(.8,wall_seconds/max(1,m['speed']))};break
    _translate_events(m,e.events,old_event)
    m['score']=list(e.score);m['spatial_private']=_serialize(e,steps);m['spatial_private']['remainder']=remainder
    _world(m,frames,wall_seconds/max(m['speed'],1))
    if finished:sim.finish_match(s,m,int(m['seed'])+steps)
    return True


def _incident_tick(s,wall_seconds):
    m=s['match'];p=m['presentation']
    if p['kind'] not in ('incident_pending','incident','substitution_pending','substitution'):return _presentation_tick(s,wall_seconds)
    real=max(0.,wall_seconds)/max(1,m['speed']);p['remaining']=max(0.,p['remaining']-real)
    _world(m,[m['world']['frames'][-1]],real)
    if p['remaining']>0:return True
    if p['kind'] in ('substitution_pending','substitution'):
        if m.get('pending'):
            # Another manager can queue while the same stoppage is displayed.
            # Add their real changes to this card, never a second announcement.
            e=_restore(m);count=sum(m['subs'].values());_apply_substitutions(m);_add_lost(m,(sum(m['subs'].values())-count)*.5);_configure(e,m)
            m['spatial_private']=_serialize(e,m['spatial_private']['steps'])
        changes=m.pop('_substitution_notice',[])
        if changes:
            m['presentation']={'kind':'substitution','changes':p.get('changes',[])+changes,'remaining':4.0,'next':p.get('next')}
        elif p['kind']=='substitution_pending':m.pop('presentation',None)
        elif p.get('next'):m['presentation']=p['next']
        else:m.pop('presentation',None)
        return True
    if p['kind']=='incident' and not p['queue']:
        m['presentation']=p['next'];return True
    notice=p['queue'].pop(0)
    p.update({'kind':'incident','notice':notice,'remaining':2.5})
    return True

def _advance_v8(s,wall_seconds):
    from app import simulation as sim
    m=s['match']
    if m.get('presentation'):return _incident_tick(s,wall_seconds)
    e=_restore(m);steps=m['spatial_private']['steps'];rate,spm=_timing(m);c=m['clock']
    physical=max(0.,wall_seconds)*rate+m['spatial_private'].get('remainder',0.)
    total=int((physical+1e-9)/DT);remainder=max(0.,physical-total*DT);sample=max(1,total//5)
    timed=m.get('engine_version') in ('spatial-14','spatial-15','spatial-16','spatial-17')
    frames=[_frame(e)];old_flight=e.s.flight;old_event=old_flight.event if old_flight and old_flight.kind in ('pass','shot') else None
    if timed:frames[0]['at']=0.
    def capture(at):
        frame=_frame(e)
        if timed:frame['at']=min(1.,max(0.,at/max(1,total)))
        if not timed or frame != frames[-1]:frames.append(frame)
    sim._stat_defaults(m);event_count=0;finished=False;incidents=[]
    for n in range(total):
        _set_clock(m,steps)
        length=_period_clock(c['half'])[1] if m.get('engine_version') in ('spatial-16','spatial-17') else 45
        if c['deadline'] is None and steps-c['start']>=int(length*spm/DT):
            c['announced']=max(1,int(math.ceil(c['lost'])))
            c['deadline']=c['start']+int((length+c['announced'])*spm/DT)
            sim.add(m,'added_time',f"At least {c['announced']} minute{'s' if c['announced']!=1 else ''} added.")
        penalty=e.s.dead_kind=='penalty' or (e.s.flight is not None and e.s.flight.kind=='shot' and e.s.flight.event.get('set_piece')=='penalty')
        if c['deadline'] is not None and steps>=c['deadline'] and not penalty:
            team=int(e.s.poss_team);ball=e.att(e.s.ball,team);attack=c.get('attack')
            # A promising awarded free kick/corner belongs to the current
            # attack. Wait through its setup and kick, then through the play.
            restart=(e.s.dead_kind in ('free_kick','corner') and e.s.mode in ('restart_wait','dead','owned'))
            if restart and (attack is None or attack['team']==team):
                if attack is None:attack={'team':team,'until':None,'restart':True};c['attack']=attack
                else:attack['restart']=True;attack['until']=None
            if attack is None and e.s.mode in ('owned','flight') and ball[0]>52.5:
                attack={'team':team,'until':steps+int(18/DT),'restart':False};c['attack']=attack
            if attack and attack.get('restart') and not restart:
                attack['restart']=False;attack['restart_kick']=True;attack['until']=steps+int(18/DT)
            active=bool(attack and attack['team']==team and (restart or
                (attack.get('until') is not None and e.s.mode in ('owned','flight') and
                 (ball[0]>52.5 or (attack.get('restart_kick') and e.s.mode=='flight')))))
            if not active:
                if e.s.period==1:
                    # Flush the preceding on-field events before recording the whistle.
                    _translate_events(m,e.events,old_event);e.events=[];old_event=None
                    sim.add(m,'halftime','Half-time. Teams change ends.');capture(n);m['presentation']={'kind':'halftime','remaining':3.0}
                else:finished=True
                break
        setup=e.setpiece;was_dead=e.s.mode=='dead'
        if e.s.mode!='restart_wait':e.move_players();e.step_ball()
        if was_dead and setup and e.s.mode!='dead':
            # Ordinary restarts are not time lost; only a notably prolonged setup.
            excess=max(0.,e.s.t-setup['start']-16.)
            _add_lost(m,excess/spm*.2)
        steps+=1;e.s.t=steps*DT;_set_clock(m,steps)
        if e.s.mode=='owned' and e.s.owner is not None:m['stats'][e.uids[int(e.team[e.s.owner])]]['possession_ticks']+=DT
        for ev in e.events[event_count:]:
            if ev['type']=='goal':_add_lost(m,.6)
            elif ev['type'] in ('yellow_card','red_card'):_add_lost(m,.35)
            if ev['type'] in ('yellow_card','red_card','offside'):
                incidents.append({'type':ev['type'],'player':ev.get('pid'),'team':ev.get('uid')})
            manager_card=sim.manager_dissent(m,ev,steps)
            if manager_card:
                e.events.append(manager_card)
                incidents.append({'type':manager_card['type'],'team':manager_card['uid']})
                _add_lost(m,.35)
        event_count=len(e.events)
        goal_event=next((ev for ev in reversed(e.events) if ev['type']=='goal'),None) if e.s.mode=='pause' else None
        _set_discipline(m,e)
        if m['pending'] and e.s.mode in ('dead','pause','restart_wait'):
            _translate_events(m,e.events,old_event);e.events=[];event_count=0;old_event=None
            count=sum(m['subs'].values());_apply_substitutions(m);_add_lost(m,(sum(m['subs'].values())-count)*.5);_configure(e,m)
        # Sample the new model more often, evenly over the requested packet.
        # Playback still interpolates the actual physical positions, not events.
        due_frame = ((n+1)*min(total,15)//total > n*min(total,15)//total) if m.get('engine_version') in ('spatial-13','spatial-14','spatial-15','spatial-16','spatial-17') and total else ((n+1)%sample==0 or n==total-1)
        if due_frame:capture(n+1)
        if e.s.mode=='dead' and m.get('_substitution_notice'):
            capture(n+1);break
        if e.s.mode=='pause' and goal_event:
            capture(n+1);m['presentation']={'kind':'goal_pending','remaining':max(.2,wall_seconds/max(1,m['speed']))+(.2 if timed else 0.),'player':goal_event.get('pid'),'team':goal_event.get('uid'),'score':list(e.score)};break
        if e.s.mode=='restart_wait':
            info=e.restart_info;out=_frame(e);out['ball']=[round(info['out_start'][0]/105,4),round(info['out_start'][1]/68,4)]
            if timed:
                # The physical out-of-play frame may already have been sampled.
                # Never insert the earlier crossing behind it (a visible reversal).
                capture(n+1)
            else:frames.extend([out,_frame(e)])
            next_restart={'kind':'restart_pending','restart':info['kind'],'team':e.uids[info['team']],'remaining':.2}
            if incidents:
                m['presentation']={'kind':'incident_pending','queue':incidents,'next':next_restart,'remaining':max(.8,wall_seconds/max(1,m['speed']))+(.2 if timed else 0.)}
            else:
                next_restart['remaining']=max(.8,wall_seconds/max(1,m['speed']))+(.2 if timed else 0.);m['presentation']=next_restart
            break
    _translate_events(m,e.events,old_event)
    m['score']=list(e.score);m['spatial_private']=_serialize(e,steps);m['spatial_private']['remainder']=remainder
    _world(m,frames,wall_seconds/max(m['speed'],1))
    if m.get('_substitution_notice') and not m.get('presentation') and not finished:
        m['presentation']={'kind':'substitution_pending','remaining':max(.2,wall_seconds/max(m['speed'],1))+.2}
    if finished:
        if m.get('engine_version') in ('spatial-16','spatial-17'):_end_period(s,steps)
        else:sim.finish_match(s,m,int(m['seed'])+steps)
    return True


def _end_period(s,steps):
    """End regulation/extra time without deciding a tied knockout at 90'."""
    from app import simulation as sim
    m=s['match'];half=m['clock']['half']
    fixture=next(f for f in s['fixtures'] if f['id']==m['fixture_id'])
    if half==2 and fixture['stage']=='Knockout' and m['score'][0]==m['score'][1]:
        m['extra_time']=True
        sim.add(m,'extra_time_start','Regulation ends level. Extra time: two 15-minute periods.')
        m['presentation']={'kind':'extra_time_break','remaining':3.0}
    elif half==3:
        sim.add(m,'extra_time_halftime','Extra-time interval. Teams change ends.')
        m['presentation']={'kind':'extra_time_halftime','remaining':3.0}
    elif half==4 and m['score'][0]==m['score'][1]:
        _begin_shootout(s)
    else:
        sim.finish_match(s,m,int(m['seed'])+steps)


def shootout_winner(teams,kicks):
    """IFAB early clinch during five kicks; equal attempts in sudden death."""
    counts=[sum(k['team']==uid for k in kicks) for uid in teams]
    scores=[sum(k['team']==uid and k['outcome']=='goal' for k in kicks) for uid in teams]
    if max(counts)<=5:
        if scores[0]>scores[1]+max(0,5-counts[1]):return teams[0]
        if scores[1]>scores[0]+max(0,5-counts[0]):return teams[1]
    if counts[0]>=5 and counts[0]==counts[1] and scores[0]!=scores[1]:
        return teams[0] if scores[0]>scores[1] else teams[1]
    return None


def _begin_shootout(s):
    from app import simulation as sim
    m=s['match'];e=_restore(m);teams=[m['home'],m['away']]
    # Only players actually on the pitch are eligible. Reduce the larger team
    # to equal numbers, keeping its goalkeeper when possible.
    eligible={uid:[pid for pid in m['lineups'][uid] if pid not in m.get('dismissed',{}).get(uid,[])] for uid in teams}
    count=min(map(len,eligible.values()))
    if count<1:raise RuntimeError('No eligible players for the shootout')
    for uid in teams:
        players=eligible[uid]
        # The selected order is an automatic game-model choice, not a claim
        # about the real managers' preferred takers.
        players.sort(key=lambda pid:(pid==m['lineups'][uid][0],-float((CATALOG[pid].get('all_stats') or {}).get('Finishing') or CATALOG[pid].get('ovr',60))))
        if len(players)>count:
            keeper=m['lineups'][uid][0]
            chosen=players[:count]
            if keeper in players and keeper not in chosen:chosen[-1]=keeper
            eligible[uid]=chosen
    first=teams[int(e.rng.integers(0,2))]
    m['spatial_private']=_serialize(e,m['spatial_private']['steps'])
    m['shootout']={'status':'active','first':first,'score':[0,0],'kicks':[],'phase':'intro','current':None}
    m['_shootout_private']={'eligible':eligible,'remaining':2.5}
    m['pending']={};m.pop('presentation',None);m['clock_label']='120'
    sim.add(m,'shootout_start','Extra time ends level. The penalty shootout begins.')
    _world(m,[m['world']['frames'][-1]],2.5)


def _shootout_setup(m):
    e=_restore(m);so=m['shootout'];priv=m['_shootout_private'];teams=[m['home'],m['away']]
    team=so['first'] if len(so['kicks'])%2==0 else next(uid for uid in teams if uid!=so['first'])
    other=next(uid for uid in teams if uid!=team);attempt=sum(k['team']==team for k in so['kicks'])
    kicker=priv['eligible'][team][attempt%len(priv['eligible'][team])]
    goalkeeper=m['lineups'][other][0]
    if goalkeeper not in priv['eligible'][other]:goalkeeper=priv['eligible'][other][-1]
    i=e.ids.index(kicker);g=e.ids.index(goalkeeper)
    # Both sides shoot at the same goal. The non-kickers wait around the centre
    # circle, with the other goalkeeper by the penalty-area boundary.
    e.attack_dir=[1,-1] if team==m['home'] else [-1,1]
    for j in range(e.n):
        e.pos[j]=[48.0+(j%6)*1.4,27.0+(j//6)*3.4]
    e._park_dismissed();e.pos[i]=[91.3,34.];e.pos[g]=[104.6,34.]
    other_gk=m['lineups'][team][0]
    if other_gk!=kicker and other_gk in priv['eligible'][team]:e.pos[e.ids.index(other_gk)]=[88.5,13.84]
    e.vel[:]=0;e.s.ball=np.array([94.,34.]);e.s.ball_v=np.zeros(2);e.s.flight=None;e.s.mode='dead';e.s.dead_kind=None;e.s.ball_z=0
    so['current']={'team':team,'player':kicker,'goalkeeper':goalkeeper};so['phase']='setup'
    priv['remaining']=2.;m['spatial_private']=_serialize(e,m['spatial_private']['steps']);_world(m,[_frame(e)],2.)


def _shootout_runup(m):
    e=_restore(m);so=m['shootout'];i=e.ids.index(so['current']['player']);frames=[]
    for n in range(9):
        e.pos[i]=[91.3+2.7*n/8,34.];frames.append(_frame(e))
    so['phase']='runup';m['_shootout_private']['remaining']=1.3
    m['spatial_private']=_serialize(e,m['spatial_private']['steps']);_world(m,frames,1.3)


def _shootout_flight(m):
    """Use the spatial shot/ball/keeper contact model, not a preselected result."""
    e=_restore(m);so=m['shootout'];current=so['current'];i=e.ids.index(current['player']);g=e.ids.index(current['goalkeeper'])
    # If the original goalkeeper was dismissed, an eligible outfield player
    # serves as keeper in this kick's contact calculation.
    defending=int(e.team[g]);e.is_gk[np.where(e.team==defending)[0]]=False;e.is_gk[g]=True
    e.shootout_kick=True
    e.s.ball=np.array([94.,34.]);e.s.received_air_at=-10000.;e.s.mode='owned';e.s.owner=i
    before_score=list(e.score);e.shoot(i,penalty=True);shot=next(ev for ev in e.events if ev['type']=='shot')
    # The keeper commits independently of the kick's aim; its actual movement
    # and the existing shot-contact model decide whether the ball is saved.
    target=34.+float(e.rng.choice([-3.,0.,3.]));dive_speed=4.0+2.0*e.a('keeper',g)
    frames=[_frame(e)]
    for n in range(30):
        if n>=1:e.pos[g,1]+=float(np.clip(target-e.pos[g,1],-dive_speed*DT,dive_speed*DT))
        e.step_ball();e.s.t+=DT;frames.append(_frame(e))
        if shot.get('outcome') in ('goal','saved','off_target','out','blocked'):break
    outcome=shot.get('outcome')
    if outcome not in ('goal','saved','off_target','out','blocked'):
        raise RuntimeError('Shootout kick did not resolve')
    e.score=before_score
    m['spatial_private']=_serialize(e,m['spatial_private']['steps'])
    m['_shootout_private']['outcome']=outcome; m['_shootout_private']['remaining']=1.4
    so['phase']='flight';_world(m,frames,1.4)


def _shootout_tick(s,wall_seconds):
    from app import simulation as sim
    m=s['match'];so=m['shootout'];priv=m['_shootout_private']
    priv['remaining']=max(0.,priv['remaining']-max(0.,wall_seconds)/max(1,m['speed']))
    if priv['remaining']>0:return True
    if so['phase'] in ('intro','result'):
        if so.get('winner'):
            so['status']='complete';so['phase']='complete';m.pop('_shootout_private',None)
            return sim.finish_match(s,m,int(m['seed'])+m['spatial_private']['steps'])
        _shootout_setup(m)
    elif so['phase']=='setup':_shootout_runup(m)
    elif so['phase']=='runup':_shootout_flight(m)
    elif so['phase']=='flight':
        outcome=priv.pop('outcome');current=so['current'];teams=[m['home'],m['away']]
        kick={**current,'outcome':outcome};so['kicks'].append(kick)
        if outcome=='goal':so['score'][teams.index(current['team'])]+=1
        so['winner']=shootout_winner(teams,so['kicks']);so['phase']='result';priv['remaining']=2.
        result={'goal':'scores','saved':'is saved','off_target':'misses','out':'misses','blocked':'is blocked'}[outcome]
        sim.add(m,'shootout_kick',f"{CATALOG[current['player']]['name']} {result} in the shootout.",current['team'],current['player'],outcome=outcome,goalkeeper=current['goalkeeper'])
        _world(m,[m['world']['frames'][-1]],2.)
    return True
