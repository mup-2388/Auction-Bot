"""Reproduce the candidate snapshot from the user's prior local candidate check.

Inputs are the prior candidate-check CSV and first-batch mapping. The capped
candidate report and historical metadata cannot prove identity. Output is a
new file; review provenance and collisions before distributing.
"""
import argparse
import csv,json,re,unicodedata,collections
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--checked',required=True);parser.add_argument('--original-mapping',required=True);parser.add_argument('--out',required=True)
args=parser.parse_args()
p=json.load(open(ROOT/'data/players_fl26.json',encoding='utf8'));initial=json.load(open(ROOT/'data/df11_face_manifest.json',encoding='utf8'))
existing={r['fm_uid'] for r in csv.DictReader(open(args.original_mapping,encoding='utf-8-sig'))}
rows=list(csv.DictReader(open(args.checked,encoding='utf-8-sig')))
def normalize(s):
 s=''.join(c for c in unicodedata.normalize('NFKD',s.lower()) if not unicodedata.combining(c))
 return ' '.join(w for w in re.findall('[a-z0-9]+',s) if w not in {'club','football','fc','cf','futbol','clubes','de','futebol','sc','soccer','afc','association'})
cs=collections.defaultdict(list)
for r in rows:
 if r['era']!='current' or r['image_status']!='present' or r['nationality_agrees']!='True' or r['nationality_conflict']!='False' or r['age_conflict']!='False' or not r['birth_dates']:continue
 i=int(r['catalog_id'][8:]);player=p[i];key='current:'+str(player['pes_id'])
 if key in initial or r['candidate_uid'] in existing:continue
 yr=re.search(r'\b(19\d{2}|20\d{2})\b',r['birth_dates']);age=player.get('age')
 if not yr or not age or abs(int(yr[1])-(2026-int(age)))>1:continue
 club=normalize(player.get('club') or '');clubs=[normalize(x) for x in r['clubs'].split(' | ')]
 if len(club)<5 or not any(c==club for c in clubs):continue
 cs[i].append(r)
out={}
for i,rs in cs.items():
 if len(rs)!=1:continue
 r=rs[0];item=p[i]
 out[i]={'catalog_key':f"current:{item['pes_id']}",'catalog_id':f'current-{i}','name':item['name'],'fm_uid':r['candidate_uid'], 'evidence':'metadata_corroborated_unverified','candidate_names':r['candidate_names'],'candidate_clubs':r['clubs'],'birth_dates':r['birth_dates'],'sources':r['sources'],'reference':''}
priority={
5:('85140178','https://sortitoutsi.net/football-manager-2026/person/85140178/ousmane-dembele'),
6:('19242277','https://sortitoutsi.net/football-manager-2023/person/19242277/raphinha'),
7:('67217524','https://sortitoutsi.net/football-manager-2026/person/67217524/rodri'),
11:('98028755','https://sortitoutsi.net/football-manager-2026/person/98028755/mohamed-salah'),
15:('19242094','https://sortitoutsi.net/football-manager-2021/person/19242094/gabriel-gabriel-dos-santos-magalhaes'),
18:('67293495','https://sortitoutsi.net/football-manager-2024/person/67293495/pedri'),
19:('83174762','https://sortitoutsi.net/football-manager-2026/person/83174762/vitinha'),
21:('2000256231','https://sortitoutsi.net/football-manager-2026/person/2000256231/lamine-yamal'),
26:('43124203','https://sortitoutsi.net/football-manager-2020/person/43124203/bruno-fernandes'),
28:('85111795','https://sortitoutsi.net/football-manager-data-update/team/907'),
38:('14183207','https://sortitoutsi.net/football-manager-2026/person/14183207/julian-alvarez'),
39:('59130638','https://sortitoutsi.net/football-manager-2024/person/59130638/khvicha-kvaratskhelia'),
47:('55057659','https://sortitoutsi.net/football-manager-2022/person/55057659/ederson-ederson-santana-de-moraes'),
59:('28104124','https://sortitoutsi.net/football-manager-2024/person/28104124/trent-alexander-arnold'),
62:('76049803','https://sortitoutsi.net/football-manager-2023/person/76049803/luis-diaz'),
69:('86075795','https://sortitoutsi.net/football-manager-2026/person/86075795/willian-pacho'),
70:('653054','https://sortitoutsi.net/football-manager-2022/person/653054/luka-modric'),
73:('12029963','https://sortitoutsi.net/football-manager-2026/person/12029963/yassine-bounou'),
74:('78060464','https://sortitoutsi.net/football-manager-2022/person/78060464/jose-gimenez'),
77:('35017428','https://sortitoutsi.net/football-manager-2026/person/35017428/marc-andre-ter-stegen'),
92:('48037162','https://sortitoutsi.net/football-manager-2024/person/48037162/robin-le-normand'),
97:('29156522','https://sortitoutsi.net/football-manager-2026/person/29156522/ebere-eze'),
142:('67139735','https://sortitoutsi.net/football-manager-2024/person/67139735/dani-carvajal')}
for i,(uid,ref) in priority.items():
 item=p[i];key=f"current:{item['pes_id']}";assert key not in initial and uid not in existing
 out[i]={'catalog_key':key,'catalog_id':f'current-{i}','name':item['name'],'fm_uid':uid,'evidence':'sourced_identity_image_unverified','candidate_names':'','candidate_clubs':'','birth_dates':'','sources':'identity_reference','reference':ref}
ids=[r['fm_uid'] for r in out.values()];duplicates=[id for id,n in collections.Counter(ids).items() if n>1]; print('duplicate uid',duplicates); assert not duplicates
with Path(args.out).open('x',encoding='utf-8',newline='\n') as f:
 json.dump([out[i] for i in sorted(out)],f,indent=2,ensure_ascii=False);f.write('\n')
print('candidates',len(out),'sourced',len(priority),'top100',sum(i<100 for i in out),'top800',sum(i<800 for i in out))
