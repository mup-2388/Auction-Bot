"""Build a partial UCL pool from published matchday and named squad evidence.

Transcribed factual names are in data/ucl_2026_27_*; match to existing catalog
using the independently matched domestic roster when available, or an exact
full name and historical club. Short aliases require a manual ID. Inspect the
result before publication; this is not a live registration or appearances feed.
"""
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.catalog import CATALOG


def norm(s):
    s = s.replace('ø', 'o').replace('Ø', 'O').replace('ł', 'l').replace('Ł', 'L')
    return ' '.join(re.sub(r'[^a-z0-9 ]', ' ', unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()).split())

# Canonical names in domestic roster data, and FL26 recorded club names.
CLUBS = {
 'Como':('Como','Como 1907'), 'Manchester United':('Manchester United','Manchester United'),
 'Lille':('Lille','LOSC Lille'), 'Galatasaray':('Galatasaray','Galatasaray SK'),
 'Aston Villa':('Aston Villa','Aston Villa FC'), 'Viking':(None,'Viking FK'),
 'Club Brugge':('Club Brugge','Club Brugge KV'), 'Lens':('Lens','RC Lens'),
 'Bayern':('Bayern Munich','Bayern München'), 'Arsenal':('Arsenal','Arsenal FC'),
 'Inter':('Internazionale','Inter Milan'), 'Shakhtar':(None,'Shakhtar Donetsk'),
 'Real Madrid':('Real Madrid','Real Madrid CF'), 'Leipzig':('RB Leipzig','RB Leipzig'),
 'Real Betis':('Betis','Real Betis'), 'Feyenoord':('Feyenoord','Feyenoord Rotterdam'),
 'Sporting CP':('Sporting CP','Sporting CP'), 'LASK':(None,'LASK Linz'),
 'Fenerbahçe':('Fenerbahçe','Fenerbahçe SK'), 'Slavia Praha':(None,'SK Slavia Praha'),
 'Sabah':(None,'Sabah FK'), 'Dortmund':('Borussia Dortmund','Borussia Dortmund'),
 'Roma':('Roma','AS Roma'), 'Slovan Bratislava':(None,'ŠK Slovan Bratislava'),
 'Porto':('FC Porto','FC Porto'), 'PSV':('PSV Eindhoven','PSV Eindhoven'),
 'Liverpool':('Liverpool','Liverpool FC'), 'Villarreal':('Villarreal','Villarreal CF'),
 'Manchester City':('Manchester City','Manchester City'), 'AEK Athens':('AEK','AEK Athens'),
 'Paris':('Paris Saint-Germain','Paris Saint-Germain'), 'Barcelona':('Barcelona','FC Barcelona'),
 'Napoli':('Napoli','SSC Napoli'), 'Bodø/Glimt':(None,'FK Bodø/Glimt'),
 'Stuttgart':('VfB Stuttgart','VfB Stuttgart'), 'Atleti':('Atlético Madrid','Atlético Madrid')}
ALIASES = {('Real Madrid','Endrick'):'current-1564', ('Real Madrid','Trent Alexander-Arnold'):'current-59',
 ('Barcelona','Gavi'):'current-414', ('Barcelona','Pedri'):'current-18', ('Barcelona','Rodri'):'current-7',
 ('Barcelona','Raphinha'):'current-6', ('Arsenal','Gabriel'):'current-15'}


def main():
    old = json.loads((ROOT/'data/ucl_2026_27_selection.json').read_text())['players']
    domestic = json.loads((ROOT/'data/league_squads_2026_27.json').read_text())['leagues']
    index = defaultdict(list)
    for league in domestic.values():
        for row in league['players']:
            index[(row['club'],norm(row['roster_name']))].append(row['id'])
    old_names = defaultdict(list)
    for pid,p in CATALOG.items():
        if p['era']=='current': old_names[(p['club'],norm(p['name']))].append(pid)
    def match(club, name, keeper):
        domestic_club, old_club = CLUBS[club]
        ids = index.get((domestic_club,norm(name)), [])
        if not ids and len(norm(name).split()) >= 2:
            ids = old_names.get((old_club,norm(name)), [])
        alias=ALIASES.get((club,name))
        if alias: ids=[alias]
        ids=[pid for pid in set(ids) if (CATALOG[pid]['position']=='GK') == keeper]
        return ids[0] if len(ids)==1 else None
    rows = {}
    for r in old:
        rows[r['id']]={'id':r['id'],'catalog_name':r['catalog_name'],'club':r['ucl_club'],
                       'evidence':[{'type':'selected scorer' if r.get('source')=='scorers' else 'MD3 starter',
                                    'name':r['lineup_name'], 'url':('https://sportsdigest.in/uefa-champions-league-2026-27-top-scorers-and-most-assists/227354/' if r.get('source')=='scorers' else 'https://www.uefa.com/uefachampionsleague/news/02aa-21dd60778d8f-1ea14fd92256-1000--champions-league-starting-and-predicted-line-ups-matchday-3-/')}]}
    missed=[]; bench_counts={}
    for line in (ROOT/'data/ucl_2026_27_md3_benches.txt').read_text().splitlines():
        if not line or line.startswith('#'):continue
        club, mid, gks, outfield = line.split('|')
        url='https://www.uefa.com/uefachampionsleague/match/'+mid+'--match/lineups/'
        # UEFA accepts match IDs with the descriptive slug omitted.
        items=[(n.strip(),keeper) for group,keeper in ((gks,True),(outfield,False)) for n in group.split(',') if n.strip()]
        bench_counts[club]={'listed':len(items),'matched':0}
        for name,keeper in items:
            pid=match(club,name,keeper)
            if not pid or (pid in rows and rows[pid]['club']!=club):
                missed.append({'club':club,'name':name,'reason':'no confident catalog match or conflicting club','source':'MD3 substitute'});continue
            bench_counts[club]['matched']+=1
            row=rows.setdefault(pid, {'id':pid,'catalog_name':CATALOG[pid]['name'],'club':club,'evidence':[]})
            row['evidence'].append({'type':'MD3 substitute','name':name,'url':url})
    squad_reports=json.loads((ROOT/'data/ucl_2026_27_published_squads.json').read_text())
    squad_counts = {}
    for squad in squad_reports:
        squad_counts[squad['club']] = {'listed': len(squad['goalkeepers']) + len(squad['outfield']), 'matched': 0, 'source_url': squad['url']}
        for group, keeper in (('goalkeepers',True),('outfield',False)):
            for name in squad[group]:
                pid=match(squad['club'],name,keeper)
                if not pid or (pid in rows and rows[pid]['club']!=squad['club']):
                    missed.append({'club':squad['club'],'name':name,'reason':'no confident catalog match or conflicting club','source':'published squad'});continue
                squad_counts[squad['club']]['matched'] += 1
                row=rows.setdefault(pid,{'id':pid,'catalog_name':CATALOG[pid]['name'],'club':squad['club'],'evidence':[]})
                row['evidence'].append({'type':'published squad','name':name,'url':squad['url'], **({'date': squad['date']} if 'date' in squad else {})})
    # Include missing starter names in audit; the baseline stores matched starters.
    starters={(r['ucl_club'],r['lineup_name']) for r in old if not r.get('source')}
    for line in (ROOT/'data/ucl_2026_27_md3_starters.txt').read_text().splitlines():
        club,names=line.split('|')
        for name in names.replace(';',',').split(','):
            name=name.strip()
            if (club,name) not in starters:
                missed.append({'club':club,'name':name,'reason':'no confident catalog match','source':'MD3 starter'})
    out={'description':'Partial 2026/27 UCL pool: MD3 starters and substitutes plus selected scorers and seven published club squad lists. Not a complete roster or verified current eligibility.',
         'as_of':'2026-10-25','bench_coverage':bench_counts,'published_squad_coverage':squad_counts,
         'players':list(rows.values()),'unmatched':missed}
    (ROOT/'data/ucl_2026_27_extended.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print('players',len(rows),'keepers',sum(CATALOG[x]['position']=='GK' for x in rows),'excluded observations',len(missed))
    print('bench coverage',sum(c['matched'] for c in bench_counts.values()),'/',sum(c['listed'] for c in bench_counts.values()))
    print('new',len(rows)-len(old))
    for club,c in bench_counts.items():print(club,c)
if __name__=='__main__':main()
