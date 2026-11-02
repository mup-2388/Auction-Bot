"""Versioned reference player catalog. Current clubs reflect the bundled snapshot."""
import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def slug(value):
    return re.sub(r'[^a-z0-9]+', '-', unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode().lower()).strip('-')


def load_catalog():
    faces = json.loads((ROOT / 'data/face_urls.json').read_text(encoding='utf8'))
    players = {}
    for kind, filename in [('current', 'players_fl26.json'), ('icon', 'icons_fl26.json')]:
        for i, original in enumerate(json.loads((ROOT / 'data' / filename).read_text(encoding='utf8'))):
            p = dict(original)
            p['id'] = f'{kind}-{i}'
            p['era'] = kind
            p['face'] = faces.get(slug(p.get('name', '')), '')
            p['data_note'] = 'FL26 reference snapshot; club and ratings may be out of date.'
            players[p['id']] = p
    return players

CATALOG = load_catalog()
CLUBS = ['Manchester City','Manchester United','Arsenal','Liverpool','Chelsea','Tottenham Hotspur','Brighton','Aston Villa','Crystal Palace','Fulham','Newcastle United','West Ham United','Brentford','Everton','Wolves','Real Madrid','Barcelona','Atletico Madrid','Inter Milan','AC Milan','Napoli','Juventus','Atalanta','AS Roma','Bayern Munich','Dortmund','RB Leipzig','Bayer Leverkusen','PSG','AS Monaco','Al Nassr','Inter Miami']
LOGO_ALIASES = {'Real Madrid':'real-madrid-cf','Tottenham Hotspur':'tottenham','West Ham United':'west-ham','Dortmund':'borussia-dortmund'}

def logo(club):
    name = LOGO_ALIASES.get(club, slug(club))
    file = ROOT / 'static/assets/logos' / (name + '.png')
    return f'/assets/logos/{name}.png' if file.exists() else ''


def public_player(pid):
    p = CATALOG.get(pid)
    if not p: return None
    result = {k: p.get(k) for k in ('id','name','position','club','country','ovr','face','era','stats','all_stats','alt_positions','position_ratings','playing_style','skills','age','height','weight','foot','weak_foot','weak_foot_acc','data_note')}
    result['face'] = f'/api/faces/{pid}' if p.get('face') else ''
    result['club_logo'] = logo(p.get('club',''))
    return result
