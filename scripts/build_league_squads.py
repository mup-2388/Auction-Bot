"""Build dated league identity matches from an explicitly supplied roster snapshot.

For maintenance only: pip install pycountry, then run with a locally downloaded
football-world-rosters.js from the commit documented in the source notes.
Never treat this as an automatic transfer feed or official registration list.
"""
import collections
import json
import re
import sys
import unicodedata
from pathlib import Path
import pycountry

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.catalog import CATALOG  # noqa: E402

LEAGUES = {
    ('england', 1): 'Premier League', ('england', 2): 'Championship',
    ('spain', 1): 'La Liga', ('spain', 2): 'Segunda División',
    ('germany', 1): 'Bundesliga', ('germany', 2): '2. Bundesliga',
    ('italy', 1): 'Serie A', ('italy', 2): 'Serie B',
    ('france', 1): 'Ligue 1', ('france', 2): 'Ligue 2',
    ('portugal', 1): 'Primeira Liga', ('netherlands', 1): 'Eredivisie',
    ('turkey', 1): 'Süper Lig', ('belgium', 1): 'Belgian Pro League',
    ('greece', 1): 'Super League Greece', ('scotland', 1): 'Scottish Premiership',
}
# FootballSquads uses FIFA rather than ISO codes in several cases.
CODES = {'England':'ENG','Scotland':'SCO','Wales':'WAL','Northern Ireland':'NIR',
 'Germany':'GER','Netherlands':'NED','Uruguay':'URU','Portugal':'POR','Denmark':'DEN',
 'Switzerland':'SUI','Croatia':'CRO','Greece':'GRE','Austria':'AUT',
 'Algeria':'ALG','Argentina':'ARG','Belgium':'BEL','Brazil':'BRA','Chile':'CHI',
 'China PR':'CHN','China':'CHN','Czech Republic':'CZE','Ivory Coast':'CIV',"Côte D'Ivoire":'CIV',
 'DR Congo':'COD','Congo DR':'COD','Congo':'CGO','South Korea':'KOR','USA':'USA',
 'United States':'USA','Russia':'RUS','Turkey':'TUR','Saudi Arabia':'KSA','UAE':'UAE',
 'United Arab Emirates':'UAE','Senegal':'SEN','Morocco':'MAR','Cameroon':'CMR',
 'Nigeria':'NGA','Paraguay':'PAR','South Africa':'RSA','Guinea':'GUI','Kosovo':'KVX',
 'Ireland':'IRL','Iran':'IRN','Romania':'ROU','North Macedonia':'MKD','Bosnia and Herzegovina':'BIH',
 'Serbia':'SRB','Slovenia':'SVN','Slovakia':'SVK','Iceland':'ISL','Bulgaria':'BUL',
 'New Zealand':'NZL','Finland':'FIN','Egypt':'EGY','Japan':'JPN','Australia':'AUS',
 'Colombia':'COL','Ecuador':'ECU','Mexico':'MEX','Peru':'PER','Poland':'POL','Ukraine':'UKR',
 'Mali':'MLI','Ghana':'GHA','Tunisia':'TUN','Jamaica':'JAM','Cape Verde':'CPV',
 'Gambia':'GAM','Congo Republic':'CGO','Curacao':'CUW','Guinea-Bissau':'GNB',
 'Togo':'TOG','Burkina Faso':'BFA','Angola':'ANG','Honduras':'HON','Costa Rica':'CRC'}
# Individually checked against the source's club, nationality and age. Aliases are
# intentionally explicit: no fuzzy surname or automatic single-name matching.
ALIASES = {
 ('Real Madrid','Endrick'): 'current-1564', ('Real Madrid','Rodrygo'): 'current-102',
 ('Real Madrid','Trent Alexander-Arnold'): 'current-59',
 ('Barcelona','Gavi'): 'current-414', ('Barcelona','Pedri'): 'current-18',
 ('Barcelona','Raphinha'): 'current-6', ('Barcelona','Rodri'): 'current-7',
 ('Arsenal','Gabriel'): 'current-15',
}

def norm(value):
    return re.sub(r'[^a-z0-9]+', ' ', unicodedata.normalize('NFKD', value).encode('ascii','ignore').decode().lower()).strip()

def code(value):
    if value in CODES: return CODES[value]
    try: return pycountry.countries.lookup(value).alpha_3
    except LookupError: return ''

def compatible(p, source):
    age=source.get('age')
    return (bool(source.get('nationality')) and code(p.get('country','')) == source['nationality']
            and (p.get('position') == 'GK') == (source.get('position') == 'حارس مرمى')
            and isinstance(age, int) and isinstance(p.get('age'), int) and abs(p['age']-age) <= 2)

def main():
    text=Path(sys.argv[1]).read_text(encoding='utf8')
    source=json.loads(text.split(' = ',1)[1].rstrip().removesuffix(';'))
    assert source['season']=='2026/27' and source['generatedAt'].startswith('2026-10-25')
    index=collections.defaultdict(list)
    for pid,p in CATALOG.items():
        if p['era']=='current': index[norm(p['name'])].append(pid)
    results={}; all_matches=collections.defaultdict(list)
    for league in source['leagues']:
        key=(league['leagueId'],league['division'])
        if key not in LEAGUES: continue
        name=LEAGUES[key]
        record={'source_url':league['sourceUrl'], 'clubs':[], 'players':[], 'unmatched':[]}
        results[name]=record
        for club in league['clubs']:
            record['clubs'].append({'name':club['name'], 'source_url':club['sourceUrl'], 'listed':len(club['players'])})
            for row in club['players']:
                n=norm(row['name']); alias=ALIASES.get((club['name'],row['name']))
                candidates=[i for i in index[n] if compatible(CATALOG[i],row)] if len(n.split())>=2 else []
                if alias and compatible(CATALOG[alias],row): candidates=[alias]
                if len(candidates)==1:
                    pid=candidates[0]
                    match={'id':pid,'catalog_name':CATALOG[pid]['name'],'roster_name':row['name'], 'club':club['name']}
                    record['players'].append(match); all_matches[pid].append((record,match))
                else:
                    record['unmatched'].append({'club':club['name'],'name':row['name'],'reason':'ambiguous' if len(candidates)>1 else 'no confident catalog match'})
    # Conflicting club listings (including across divisions/leagues) cannot tell
    # us which is the current club, so exclude every affected identity.
    for pid, occurrences in all_matches.items():
        if len(occurrences)>1:
            for record,match in occurrences:
                record['players'].remove(match)
                record['unmatched'].append({'club':match['club'],'name':match['roster_name'],'reason':'conflicting squad listings'})
    assert len(results)==len(LEAGUES)
    output={'season':'2026/27','snapshot_at':source['generatedAt'],
     'source':'FootballSquads.com, via GeKa121111/last-whistle commit 25e2cd2f54d77652a463da5a4ad38d028257afbc',
     'attribution':'Source of Material is http://www.footballsquads.com/. Material: © FootballSquads.com, 1999 -, All Rights Reserved',
     'terms':'https://www.footballsquads.co.uk/tou.htm',
     'note':'Non-commercial use only without permission; dated third-party squad listings, not live or official registrations. Matching is approximate. Excludes uncertain identities and duplicate club listings.',
     'leagues':results}
    (ROOT/'data/league_squads_2026_27.json').write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    for name,r in results.items():
        print(name, len(r['clubs']), len(r['players']), sum(CATALOG[x['id']]['position']=='GK' for x in r['players']), len(r['unmatched']))

if __name__=='__main__': main()
