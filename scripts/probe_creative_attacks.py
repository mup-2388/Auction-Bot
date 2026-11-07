"""Small, reproducible version comparison using fictional demo squads.

Run: PYTHONPATH=. DEMO_MODE=true python scripts/probe_creative_attacks.py
This observes actual logged physical shots and pass release/aim locations, not
successful outcomes inferred from intentions. It does not calibrate realism.
"""
import argparse
import collections
import copy

import numpy as np

from app import simulation, spatial
from app.store import initial
from scripts.tactical_demo_data import populate_varied


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--seeds',type=int,default=4);parser.add_argument('--versions',nargs=2,default=['spatial-11','spatial-12'],choices=['spatial-11','spatial-12','spatial-13','spatial-14','spatial-15']);args=parser.parse_args()
    if not 1<=args.seeds<=16:parser.error('--seeds must be between 1 and 16')
    state=initial();populate_varied(state)
    original_log=spatial.SpatialEngine.log;observed=[]
    def capture(engine,kind,player,**kw):
        event=original_log(engine,kind,player,**kw)
        if player is not None and kind in ('shot','pass','goal'):
            team=int(engine.team[player]);start=engine.att(np.array(kw.get('start',engine.pos[player])),team)
            target=engine.att(np.array(kw.get('target',engine.pos[player])),team)
            observed.append({'type':kind,'role':engine.players[player]['position'],'group':engine.players[player]['role'],
                             'distance':float(np.linalg.norm(start-[105,34])), 'start':start.tolist(), 'target':target.tolist(),
                             'set_piece':kw.get('set_piece')})
        return event
    spatial.SpatialEngine.log=capture
    try:
        for version in args.versions:
            all_events=[];print(f'\n{version}',flush=True)
            for seed in range(args.seeds):
                fixture_state=copy.deepcopy(state);fixture=fixture_state['fixtures'][seed]
                simulation.start(fixture_state,fixture['id']);m=fixture_state['match'];m['seed']=seed
                spatial.initialize(m,version=version);m['speed']=4;observed.clear();updates=0
                while m['status']=='live' and updates<1000:
                    spatial.advance(fixture_state,4);updates+=1
                if m['status']!='finished':raise RuntimeError(f'{version} fixture {seed} did not finish')
                events=copy.deepcopy(observed);all_events.extend(events)
                shots=[x for x in events if x['type']=='shot']
                print(f"seed={seed} score={m['score']} shots={len(shots)} "
                      f"shot_roles={dict(collections.Counter(x['role'] for x in shots))} "
                      f"goal_roles={[x['role'] for x in events if x['type']=='goal']}",flush=True)
            shots=[x for x in all_events if x['type']=='shot']
            passes=[x for x in all_events if x['type']=='pass' and not x['set_piece']]
            deliveries=[x for x in passes if x['start'][0]>65 and abs(x['start'][1]-34)>14 and x['target'][0]>78 and 15<x['target'][1]<53]
            print(f"total shots={len(shots)} roles={dict(collections.Counter(x['role'] for x in shots))} "
                  f"mean_distance={np.mean([x['distance'] for x in shots]):.1f}m "
                  f"open_passes={len(passes)} wide_box_deliveries={len(deliveries)}",flush=True)
    finally:
        spatial.SpatialEngine.log=original_log


if __name__=='__main__':main()
