"""Versioned reference player catalog. Current clubs reflect the bundled snapshot."""
import json
import os
import ipaddress
from urllib.parse import urlsplit
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Public endpoint; contains no upload credentials. Override or disable per deployment.
DEFAULT_FACE_PUBLIC_BASE_URL = 'https://ik.imagekit.io/Mumu/auction-bot-cutouts'
DEFAULT_FACE_FALLBACK_BASE_URL = 'https://ik.imagekit.io/Mumu/auction-bot-faces'
DEFAULT_ICON_FACE_PUBLIC_BASE_URL = 'https://ik.imagekit.io/Mumu/auction-bot-icons'


def slug(value):
    return re.sub(r'[^a-z0-9]+', '-', unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode().lower()).strip('-')


def load_catalog():
    faces = json.loads((ROOT / 'data/df11_face_manifest.json').read_text(encoding='utf8'))
    recovery = json.loads((ROOT / 'data/df11_recovery_manifest.json').read_text(encoding='utf8'))
    allowed = {r['catalog_key'] for r in json.loads((ROOT / 'data/df11_recovery_candidates.json').read_text(encoding='utf8'))}
    if not isinstance(recovery, dict):
        raise ValueError('Invalid recovery face manifest')
    for key, filename in recovery.items():
        if (key not in allowed or key in faces or not re.fullmatch(r'current:[0-9]+', key)
                or filename != f"current-{key[8:]}.png"):
            raise ValueError(f'Invalid recovery face mapping: {key}')
    faces.update(recovery)
    icons = json.loads((ROOT / 'data/icons_fl26.json').read_text(encoding='utf8'))
    icons_by_key = {f"icon:{p['pes_id']}": p for p in icons}
    if len(icons_by_key) != len(icons):
        raise ValueError('Duplicate icon catalog IDs')
    icon_path = ROOT / 'data/lotbg_icon_manifest.json'
    icon_faces = json.loads(icon_path.read_text(encoding='utf8')) if icon_path.exists() else {}
    if not isinstance(icon_faces, dict):
        raise ValueError('Invalid LOTBG icon manifest')
    review_path = ROOT / 'data/lotbg_icon_reviewed.json'
    review = json.loads(review_path.read_text(encoding='utf8')) if review_path.exists() else {'selected': []}
    if not isinstance(review, dict) or not isinstance(review.get('selected'), list):
        raise ValueError('Invalid LOTBG icon review evidence')
    reviewed = {}
    source_ids = set()
    for row in review['selected']:
        if not isinstance(row, dict):
            raise ValueError('Invalid LOTBG icon review evidence')
        key, uid, digest = row.get('catalog_key', ''), row.get('inferred_lotbg_id', ''), row.get('source_sha256', '')
        if (key not in icons_by_key or key in reviewed or row.get('catalog_name') != icons_by_key[key]['name']
                or not re.fullmatch(r'200204[0-9]{4}', uid) or uid in source_ids
                or not re.fullmatch(r'[a-f0-9]{64}', digest)
                or row.get('evidence') != 'sequence_and_visual_plausibility_unverified'):
            raise ValueError(f'Invalid LOTBG icon review evidence: {key}')
        reviewed[key] = row
        source_ids.add(uid)
    for key, filename in icon_faces.items():
        if (not re.fullmatch(r'icon:[0-9]+', key) or key not in reviewed
                or filename != f'icon-{key[5:]}.png' or key in faces):
            raise ValueError(f'Invalid LOTBG icon face mapping: {key}')
    faces.update(icon_faces)
    players = {}
    for kind, filename in [('current', 'players_fl26.json'), ('icon', 'icons_fl26.json')]:
        records = icons if kind == 'icon' else json.loads((ROOT / 'data' / filename).read_text(encoding='utf8'))
        for i, original in enumerate(records):
            p = dict(original)
            p['id'] = f'{kind}-{i}'
            p['era'] = kind
            p['face_key'] = faces.get(f"{kind}:{p.get('pes_id')}", '')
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


def face_url(pid, base=None):
    """Public image URL built only from configured HTTPS base and bundled object key."""
    p = CATALOG.get(pid)
    key = p.get('face_key', '') if p else ''
    if not re.fullmatch(r'(current|icon)-[0-9]+\.(png|jpg|jpeg|webp)', key):
        return ''
    if base is None:
        if p and p.get('era') == 'icon':
            base = os.getenv('ICON_FACE_PUBLIC_BASE_URL', '').strip() or DEFAULT_ICON_FACE_PUBLIC_BASE_URL
        else:
            base = (os.getenv('FACE_PUBLIC_BASE_URL', '').strip()
                    or os.getenv('R2_PUBLIC_BASE_URL', '').strip()
                    or DEFAULT_FACE_PUBLIC_BASE_URL)
    base = base.strip().rstrip('/')
    if base.lower() in ('off', 'none'):
        return ''
    try:
        parsed = urlsplit(base)
        host = parsed.hostname or ''
        # Configuration is public, never an R2 S3/API endpoint or credentials.
        if (parsed.scheme != 'https' or not host or parsed.username or parsed.password
                or parsed.query or parsed.fragment or parsed.port not in (None, 443)
                or not re.fullmatch(r'[a-zA-Z0-9.-]+', host)
                or '.' not in host or host.lower().endswith(('.local', '.localhost', '.r2.cloudflarestorage.com'))
                or not re.fullmatch(r'(?:/[a-zA-Z0-9_-]+)*', parsed.path)):
            return ''
        try:
            ipaddress.ip_address(host)
            return ''
        except ValueError:
            pass
    except ValueError:
        return ''
    return f'{base}/{key}'


def face_fallback_url(pid, primary):
    """Temporary original-portrait fallback while the cutout batch uploads."""
    if not primary or CATALOG.get(pid, {}).get('era') == 'icon':
        return ''
    configured = os.getenv('FACE_FALLBACK_BASE_URL', '').strip()
    if not configured and primary.startswith(DEFAULT_FACE_PUBLIC_BASE_URL + '/'):
        configured = DEFAULT_FACE_FALLBACK_BASE_URL
    fallback = face_url(pid, configured) if configured else ''
    return fallback if fallback != primary else ''


def public_player(pid):
    p = CATALOG.get(pid)
    if not p: return None
    result = {k: p.get(k) for k in ('id','name','position','club','country','ovr','face','era','stats','all_stats','alt_positions','position_ratings','playing_style','skills','age','height','weight','foot','weak_foot','weak_foot_acc','data_note')}
    result['face'] = face_url(pid)
    result['face_fallback'] = face_fallback_url(pid, result['face'])
    result['club_logo'] = logo(p.get('club',''))
    return result
