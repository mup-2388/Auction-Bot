"""Varied, isolated demonstration presets; not representative real club tactics."""
from app import domain as d, tactics
from app.catalog import CATALOG
from app.formations import FORMATIONS
from app.simulation import formation_slots, fit
from scripts.demo_data import populate


def populate_varied(s, mode='league'):
    populate(s,mode)
    formations=list(FORMATIONS)
    attacks=list(tactics.ADV_ATTACK)
    defences=list(tactics.ADV_DEFENCE)
    for i in range(32):
        m=s['managers'][str(i+1)];formation='4-1-2-3' if i==21 else formations[i%len(formations)]
        slots=formation_slots(formation);remaining=[p for p in m['players'] if not d.is_gk(p)]
        lineup=[next(p for p in m['players'] if d.is_gk(p))]
        for role in slots[1:]:
            best=max(remaining,key=lambda pid:(fit(pid,role),int(CATALOG[pid].get('ovr') or 0)))
            lineup.append(best);remaining.remove(best)
        t=tactics.default_tactics()
        t.update({'attacking_style':('counter_attack','possession_game')[i%2],
                  'build_up':('short_pass','long_pass')[(i//2)%2],
                  'attacking_area':('center','wide')[(i//3)%2],
                  'positioning':('flexible','maintain_formation')[(i//4)%2],
                  'defensive_style':('frontline_pressure','all_out_defence')[(i//5)%2],
                  'containment_area':('center','wide')[(i//6)%2],
                  'pressuring':('conservative','aggressive')[(i//7)%2],
                  'support_range':1+i%10,'defensive_line':1+(i*3)%10,'compactness':1+(i*7)%10,
                  'adv_attack_1':attacks[i%len(attacks)],'adv_attack_2':attacks[(i+4)%len(attacks)] if i%3==0 else 'off',
                  'adv_defence_1':defences[i%len(defences)],'adv_defence_2':defences[(i+3)%len(defences)] if i%4==0 else 'off'})
        d.save_lineup(s,m['id'],formation,lineup,t)
    s['demo_seed']='groups-32-tactics-v1' if mode=='groups' else 'full-32-tactics-v1'
    d.note(s,'Tactics demonstration: fictional varied formations and instructions, not real club tactics.','info')
