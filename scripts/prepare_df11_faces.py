"""Match local player catalogue to supplied FM data, then copy reviewed faces.

Offline after datasets are obtained. Never downloads a facepack or uploads to R2.
See README for workflow, review requirements and image-use permissions.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from contextlib import contextmanager
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_URL = ('https://api.github.com/repos/siddhraj1412/football-manager-data-scraping/'
            'contents/dataset/merged_players%20%281%29.zip?ref=3d699e8d6556452c33288bd09000db8a6e214704')
DATA_SHA256 = 'f6289ec0473f3567455305bc663feca6bc5f1bc92da177e935d21fa9d1053f0a'
IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.webp')

# Football Manager often uses its own three-letter codes (ENG, GER, NED,
# POR, etc.). Spanish labels from the Drive export are included. Unknown
# nationalities are never treated as a match for automatic selection.
COUNTRIES = {
 'Argentina':'ARG|Argentina', 'Brazil':'BRA|Brasil', 'France':'FRA|Francia', 'England':'ENG|Inglaterra',
 'Spain':'ESP|España|Espana', 'Germany':'GER|Alemania|DEU', 'Belgium':'BEL|Belgica', 'Italy':'ITA|Italia',
 'Portugal':'POR|Portugal|PRT', 'Netherlands':'NED|Paises Bajos|Holanda|NLD', 'United States':'USA|Estados Unidos|U.S.A.',
 'Uruguay':'URU|Uruguay', 'Colombia':'COL|Colombia', 'Mexico':'MEX|Mexico', 'Sweden':'SWE|Suecia',
 'Turkey':'TUR|Turquia', 'Canada':'CAN|Canada', 'South Korea':'KOR|Corea del Sur|Korea Republic',
 'Scotland':'SCO|Escocia', 'Ireland':'IRL|Republic of Ireland|Irlanda', 'Northern Ireland':'NIR|Irlanda del Norte',
 'Wales':'WAL|Gales', 'Nigeria':'NGA|Nigeria', 'Ghana':'GHA|Ghana', 'Morocco':'MAR|Marruecos',
 'Senegal':'SEN|Senegal', 'Ivory Coast':'CIV|Cote d Ivoire|Costa de Marfil', 'Australia':'AUS|Australia',
 'Croatia':'CRO|Croacia', 'Cameroon':'CMR|Camerun', 'Iran':'IRN|Iran', 'Denmark':'DEN|Dinamarca',
 'Poland':'POL|Polonia', 'Serbia':'SRB|Serbia', 'Austria':'AUT|Austria', 'Uzbekistan':'UZB|Uzbekistan',
 'Ecuador':'ECU|Ecuador', 'DR Congo':'COD|Congo DR|RD Congo|Republica Democratica del Congo',
 'Mali':'MLI|Mali', 'Albania':'ALB|Albania', 'Algeria':'ALG|Algeria', 'China':'CHN|China PR',
 'Romania':'ROU|Rumania', 'Syria':'SYR|Siria', 'Jamaica':'JAM|Jamaica', 'Paraguay':'PAR|Paraguay|PRY',
 'Saudi Arabia':'KSA|Saudi Arabia|Arabia Saudita', 'Venezuela':'VEN|Venezuela',
 'Bosnia and Herzegovina':'BIH|Bosnia & Herzegovina|Bosnia y Herzegovina', 'Bermuda':'BER|Bermudas',
 'Japan':'JPN|Japon', 'Switzerland':'SUI|Suiza|CHE', 'Czech Republic':'CZE|Czechia|Republica Checa',
 'Norway':'NOR|Noruega', 'Finland':'FIN|Finlandia', 'Ukraine':'UKR|Ucrania', 'Greece':'GRE|Grecia|GRC',
 'Russia':'RUS|Rusia', 'Hungary':'HUN|Hungria', 'Slovakia':'SVK|Eslovaquia', 'Slovenia':'SVN|Eslovenia',
 'South Africa':'RSA|Sudafrica', 'Tunisia':'TUN|Tunez', 'Egypt':'EGY|Egipto', 'Iceland':'ISL|Islandia',
 'Costa Rica':'CRC|Costa Rica', 'Chile':'CHI|Chile|CHL', 'Peru':'PER|Peru', 'Bolivia':'BOL|Bolivia',
 'Israel':'ISR|Israel', 'New Zealand':'NZL|Nueva Zelanda', 'India':'IND|India', 'Qatar':'QAT|Catar',
 'Kosovo':'KVX|KOS|Kosovo', 'Georgia':'GEO|Georgia', 'Armenia':'ARM|Armenia', 'Montenegro':'MNE|Montenegro',
 'North Macedonia':'MKD|Macedonia del Norte', 'Guinea':'GUI|Guinea|GIN', 'Guinea-Bissau':'GNB|Guinea-Bisau',
 'Cape Verde':'CPV|Cabo Verde', 'Angola':'ANG|AGO|Angola', 'Moldova':'MDA|Moldavia',
}


def norm(value):
    text = unicodedata.normalize('NFKD', str(value or '').casefold())
    return ''.join(c for c in text if c.isalnum() and not unicodedata.combining(c))


def words(value):
    text = unicodedata.normalize('NFKD', str(value or '').casefold())
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return re.findall(r'[^\W_]+', text, re.UNICODE)


COUNTRY_LOOKUP = {norm(a): norm(country) for country, aliases in COUNTRIES.items() for a in [country, *aliases.split('|')]}


def countries(value):
    # Do not guess country names outside this table; they still receive review.
    return {COUNTRY_LOOKUP[norm(v)] for v in re.split(r'[,;/]', str(value or '')) if norm(v) in COUNTRY_LOOKUP}


def load_catalog():
    data, h = [], hashlib.sha256()
    for era, filename in [('current', 'players_fl26.json'), ('icon', 'icons_fl26.json')]:
        raw = (ROOT / 'data' / filename).read_bytes()
        # Git for Windows may check out text files with CRLF instead of LF.
        # Hash canonical line endings, while retaining all content and ordering
        # checks. Existing reports made on LF checkouts remain compatible.
        h.update(era.encode() + b'\0' + raw.replace(b'\r\n', b'\n'))
        for i, p in enumerate(json.loads(raw)):
            pes_id = str(p.get('pes_id') or '')
            if not pes_id.isdecimal():
                raise ValueError(f'Invalid catalogue pes_id for {era}-{i}')
            data.append({'auction_order':len(data)+1, 'id': f'{era}-{i}', 'key': f'{era}:{pes_id}', 'pes_id': pes_id, 'era': era,
                         'name': p.get('name', ''), 'country': p.get('country', ''), 'club': p.get('club', ''),
                         'age': p.get('age', ''), 'ovr': p.get('ovr', 0)})
    if len({p['key'] for p in data}) != len(data):
        raise ValueError('Duplicate catalogue keys; refusing to produce mappings')
    return sorted(data, key=lambda p: (-int(p['ovr'] or 0), p['era'], p['id'])), h.hexdigest()


@contextmanager
def open_data(path):
    path = Path(path)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            members = [i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith(('.csv', '.txt'))]
            if len(members) != 1:
                raise ValueError(f'{path}: ZIP must contain exactly one CSV or TXT; extract the desired file yourself')
            # Read only, streaming: never extract arbitrary paths from a ZIP.
            with z.open(members[0]) as raw:
                with io.TextIOWrapper(raw, encoding='utf-8-sig', newline='') as f:
                    yield f
    else:
        with path.open(encoding='utf-8-sig', newline='') as f:
            yield f


def parse_dataset(path, source):
    with open_data(path) as f:
        # Both input formats are known: GitHub CSV or Drive pipe-delimited TXT.
        first = f.readline()
        if not first:
            raise ValueError(f'{path}: empty input')
        f.seek(0)
        delimiter = '|' if first.count('|') > first.count(',') else ','
        reader = csv.DictReader(f, delimiter=delimiter)
        fields = set(reader.fieldnames or [])
        is_github = {'UID', 'Name', 'Nat'} <= fields
        is_drive = {'ID', 'Nombre Completo', 'Nacionalidad'} <= fields
        if not (is_github or is_drive):
            raise ValueError(f'{path}: unrecognized columns (expected UID/Name/Nat or ID/Nombre Completo/Nacionalidad)')
        count = 0
        for row in reader:
            uid = (row.get('UID') if is_github else row.get('ID') or '').strip()
            if not uid or not uid.isascii() or not uid.isdecimal():
                continue
            if is_github:
                names = [row.get('Name', '')] + ([row.get('Aliases', '')] if row.get('Aliases') else [])
                country, club, dob = row.get('Nat', ''), row.get('Club', ''), row.get('DOB', '')
            else:
                names = [row.get('Nombre Completo', ''), row.get('Apodo', '')]
                parts = ' '.join([row.get('Nombre', '') or '', row.get('Apellidos', '') or '']).strip()
                if parts: names.append(parts)
                country, club, dob = row.get('Nacionalidad', ''), row.get('Equipo', ''), ''
            names = list(dict.fromkeys(n.strip() for n in names if n and n.strip() and n.strip() not in ('-', 'N/A')))
            if not names:
                continue
            count += 1
            yield {'uid': uid, 'names': names, 'country': country or '', 'club': club or '',
                   'dob': dob or '', 'source': source, 'reference': row.get('Reference', '') or ''}
        if not count:
            raise ValueError(f'{path}: no valid player records found')


def build_index(datasets, target_players=None):
    by_id, exact, last = defaultdict(list), defaultdict(set), defaultdict(set)
    relevant = None
    if target_players is not None:
        names = {norm(p['name']) for p in target_players if p['name']}
        surnames = {words(p['name'])[-1] for p in target_players if len(words(p['name'])) >= 2}
        relevant = set()
        # Two streaming passes keep a large Drive export out of memory, while
        # retaining all cross-source records for any potentially relevant UID.
        for path, label in datasets:
            for rec in parse_dataset(path, label):
                if any(norm(n) in names or (len(words(n)) >= 2 and words(n)[-1] in surnames) for n in rec['names']):
                    relevant.add(rec['uid'])
    for path, label in datasets:
        for rec in parse_dataset(path, label):
            if relevant is not None and rec['uid'] not in relevant:
                continue
            by_id[rec['uid']].append(rec)
            for n in rec['names']:
                exact[norm(n)].add(rec['uid'])
                tokens = words(n)
                if len(tokens) >= 2:
                    last[tokens[-1]].add(rec['uid'])
    return by_id, exact, last


def year_conflict(player, records):
    # The bundled current-player ages are an FL26-era snapshot (approx. 2026),
    # not today's age. We only use clear disagreement as a review warning.
    if player['era'] != 'current' or not str(player['age']).isdigit():
        return False
    expected = 2026 - int(player['age'])
    years = []
    for r in records:
        match = re.search(r'\b(?:19|20)\d{2}\b', r['dob'])
        if match: years.append(int(match.group(0)))
    return bool(years) and any(abs(y - expected) > 3 for y in years)


def find_candidates(player, by_id, exact, last, local_duplicates):
    target = norm(player['name'])
    if not target:
        return 'missing', [], ['Catalogue name is missing']
    ids = exact.get(target, set())
    match_kind = 'exact'
    if not ids and len(words(player['name'])) >= 2:
        pool = last.get(words(player['name'])[-1], set())
        # Common surnames are not safe or useful to fuzzy-search without more evidence.
        if len(pool) <= 400:
            ids = {uid for uid in pool if any(SequenceMatcher(None, target, norm(n)).ratio() >= .84
                                               for r in by_id[uid] for n in r['names'])}
            match_kind = 'similar'
    candidates = []
    for uid in ids:
        records = by_id[uid]
        matched = [r for r in records if any(norm(n) == target for n in r['names'])] if match_kind == 'exact' else records
        natsets = [countries(r['country']) for r in records if countries(r['country'])]
        expected = countries(player['country'])
        # Unknown and conflicting nationality evidence cannot result in an automatic match.
        agrees = bool(expected and natsets and all(expected & s for s in natsets))
        disagree = bool(expected and any(not expected & s for s in natsets))
        alias_only = match_kind == 'exact' and all(norm(r['names'][0]) != target for r in matched)
        conflict = year_conflict(player, records)
        # Prefer a manually researched reference only as a tie-breaker. It is
        # still subject to all conflict checks and never approves icons/aliases.
        score = ((100 if match_kind == 'exact' else 50) + (30 if agrees else 0)
                 - (30 if disagree else 0) - (30 if conflict else 0)
                 + (1 if any(r['source'] == 'priority_reference' and r['reference'] for r in records) else 0))
        candidates.append({'uid':uid, 'score':score, 'match_kind':match_kind, 'nationality_agrees':agrees,
                           'nationality_conflict':disagree, 'age_conflict':conflict, 'alias_only':alias_only,
                           'names':sorted({n for r in records for n in r['names']}),
                           'nationalities':sorted({r['country'] for r in records if r['country']}),
                           'clubs':sorted({r['club'] for r in records if r['club']}),
                           'birth_dates':sorted({r['dob'] for r in records if r['dob']}),
                           'sources':sorted({r['source'] for r in records}),
                           'references':sorted({r['reference'] for r in records if r['reference']})})
    candidates.sort(key=lambda c: (-c['score'], int(c['uid'])))
    if not candidates:
        return 'missing', [], ['No candidate found in supplied datasets']
    warnings = []
    top = candidates[0]
    if len(candidates) != 1: warnings.append(f'{len(candidates)} candidate FM IDs')
    if match_kind != 'exact': warnings.append('Similar spelling only')
    if top['alias_only']: warnings.append('Matched an alias, not the primary name')
    if len(words(player['name'])) < 2: warnings.append('Single-word name is ambiguous')
    if target in local_duplicates: warnings.append('Name appears multiple times in our catalogue')
    if player['era'] == 'icon': warnings.append('Icon requires manual identity review')
    if not top['nationality_agrees']: warnings.append('Nationality missing, unknown or different')
    if top['age_conflict']: warnings.append('Birth year conflicts with approximate catalogue age')
    # A score is a ranking hint, not proof. No icons, short names, aliases,
    # duplicate catalogue names, conflicting evidence or fuzzy names qualify.
    likely = (len(candidates) == 1 and match_kind == 'exact' and not top['alias_only']
              and len(words(player['name'])) >= 2 and target not in local_duplicates
              and player['era'] == 'current' and top['nationality_agrees'] and not top['age_conflict'])
    return ('likely' if likely else 'review'), candidates, warnings


def file_hash(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def safe_csv(value):
    value = str(value if value is not None else '')
    return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value


def save_csv(path, fields, rows):
    # Never overwrite user-edited reports or any other existing file.
    with path.open('x', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field:safe_csv(row.get(field, '')) for field in fields})


def within(path, root):
    return path == root or root in path.parents


def check_output(out, inputs):
    out = out.resolve()
    for input_path in inputs:
        root = Path(input_path).resolve()
        if within(out, root) or within(root, out):
            raise ValueError(f'Output must be separate from inputs: {root}')
    if out.exists():
        raise ValueError(f'Output already exists: {out}. Choose a NEW directory; nothing was overwritten.')
    out.mkdir(parents=True)
    return out


def image_index(root, uids):
    root = root.resolve()
    if not root.is_dir():
        raise ValueError('Facepack must be an extracted directory')
    found = defaultdict(set)
    configs = []
    # Restrict the retained index to candidate IDs, even for a 260k+ pack.
    for dirname, dirs, files in os.walk(root, followlinks=False):
        base = Path(dirname)
        dirs[:] = [d for d in dirs if not (base / d).is_symlink()]
        for filename in files:
            p = base / filename
            if p.is_symlink(): continue
            if filename.lower() == 'config.xml':
                configs.append(p)
            elif p.suffix.lower() in IMAGE_EXTS and p.stem in uids and p.stem.isascii() and p.stem.isdecimal():
                found[p.stem].add(p.resolve())
    for config in configs:
        try:
            for _, element in ET.iterparse(config, events=('end',)):
                ref, dest = element.attrib.get('from', ''), element.attrib.get('to', '')
                m = re.search(r'(?:^|/)person/(\d+)/(?:portrait|icon)(?:/|$)', dest.replace('\\', '/'), re.I)
                if m and m.group(1) in uids and ref:
                    ref = ref.replace('\\', '/')
                    for ext in ('', *IMAGE_EXTS):
                        p = config.parent / (ref + ext)
                        # Ref can name a file or a directory; never follow symlinks or escape the pack.
                        resolved = p.resolve()
                        if (p.suffix.lower() in IMAGE_EXTS and within(resolved, root) and p.is_file()
                                and not p.is_symlink() and all(not x.is_symlink() for x in p.parents if within(x, root))):
                            found[m.group(1)].add(resolved)
                element.clear()
        except ET.ParseError as exc:
            raise ValueError(f'Invalid facepack config: {config}: {exc}') from exc
    return {uid:sorted(paths) for uid,paths in found.items()}


def image_state(index, uid):
    if index is None: return 'not_scanned'
    n = len(index.get(uid, []))
    return 'present' if n == 1 else 'missing' if n == 0 else 'multiple_files'


def scan(args):
    datasets = [(Path(args.github), 'github'), (ROOT / 'data' / 'fm_priority_ids.csv', 'priority_reference')]
    if args.drive: datasets.append((Path(args.drive), 'drive'))
    for path, _ in datasets:
        if not path.is_file(): raise ValueError(f'Dataset file not found: {path}')
    if args.faces and not Path(args.faces).is_dir(): raise ValueError('Facepack must be an extracted directory')
    players, digest = load_catalog()
    local_duplicates = {n for n,c in Counter(norm(p['name']) for p in players).items() if c > 1}
    selected = players[:args.top] if args.top else players
    by_id, exact, last = build_index(datasets, selected)
    matched = [(p, *find_candidates(p, by_id, exact, last, local_duplicates)) for p in selected]
    all_uids = {c['uid'] for _,_,cs,_ in matched for c in cs}
    index = image_index(Path(args.faces), all_uids) if args.faces else None
    out = check_output(Path(args.out), [p for p,_ in datasets] + ([args.faces] if args.faces else []))
    meta = {'schema':1, 'catalog_sha256':digest, 'datasets':[{'source':label, 'path':str(p.resolve()), 'sha256':file_hash(p)} for p,label in datasets],
            'facepack':str(Path(args.faces).resolve()) if args.faces else None, 'top':args.top,
            'note':'All candidates require review; likely is a heuristic, not identity confirmation.'}
    rfields = ['rank','auction_order','catalog_id','catalog_key','name','era','ovr','country','club','status','suggested_uid','image_status','image_paths','warnings','decision','chosen_uid','chosen_file']
    cfields = ['rank','auction_order','catalog_id','catalog_key','name','era','ovr','candidate_uid','candidate_names','nationalities','clubs','birth_dates','sources','references','match_kind','nationality_agrees','nationality_conflict','age_conflict','image_status','image_paths']
    review, choices = [], []
    for rank,(p,status,cs,warnings) in enumerate(matched,1):
        first = cs[0] if cs else None
        review.append({'rank':rank,'auction_order':p['auction_order'],'catalog_id':p['id'],'catalog_key':p['key'],'name':p['name'],'era':p['era'],'ovr':p['ovr'],
                       'country':p['country'],'club':p['club'],'status':status,'suggested_uid':first['uid'] if first else '',
                       'image_status':image_state(index,first['uid']) if first else '',
                       'image_paths':' | '.join(str(x.relative_to(Path(args.faces).resolve())) for x in index.get(first['uid'], [])) if index is not None and first else '',
                       'warnings':'; '.join(warnings),
                       'decision':'','chosen_uid':'','chosen_file':''})
        for c in cs[:10]:
            choices.append({'rank':rank,'auction_order':p['auction_order'],'catalog_id':p['id'],'catalog_key':p['key'],'name':p['name'],'era':p['era'],'ovr':p['ovr'],
                            'candidate_uid':c['uid'], 'candidate_names':' | '.join(c['names']),
                            'nationalities':' | '.join(c['nationalities']), 'clubs':' | '.join(c['clubs']),
                            'birth_dates':' | '.join(c['birth_dates']), 'sources':' | '.join(c['sources']), 'references':' | '.join(c['references']),
                            'match_kind':c['match_kind'], 'nationality_agrees':c['nationality_agrees'],
                            'nationality_conflict':c['nationality_conflict'],'age_conflict':c['age_conflict'],
                            'image_status':image_state(index,c['uid']),
                            'image_paths':' | '.join(str(x.relative_to(Path(args.faces).resolve())) for x in index.get(c['uid'], [])) if index is not None else ''})
    save_csv(out/'review.csv', rfields, review)
    save_csv(out/'candidates.csv', cfields, choices)
    suggestions = {r['catalog_key']:{'status':r['status'], 'suggested_uid':r['suggested_uid']} for r in review}
    (out/'suggestions.json').write_text(json.dumps(suggestions, ensure_ascii=False, separators=(',', ':'))+'\n', encoding='utf-8')
    meta['suggestions_sha256'] = file_hash(out/'suggestions.json')
    (out/'scan.json').write_text(json.dumps(meta, indent=2)+'\n', encoding='utf-8')
    counts = Counter(r['status'] for r in review)
    print(f'Scanned {len(selected)} players: likely={counts["likely"]}, review={counts["review"]}, missing={counts["missing"]}.')
    if index is not None:
        print('Suggested image files:', dict(Counter(r['image_status'] for r in review if r['suggested_uid'])))
    print(f'Reports: {out}\nNo faces copied or uploaded. All matches need review.')


def copy_faces(args):
    report = Path(args.review).resolve()
    facepack = Path(args.faces).resolve()
    scan_file = report.parent/'scan.json'
    if not report.is_file() or not scan_file.is_file(): raise ValueError('Review CSV and its scan.json must be in the same report folder')
    if not facepack.is_dir(): raise ValueError('Facepack must be an extracted directory')
    meta = json.loads(scan_file.read_text(encoding='utf-8'))
    suggestions_file = report.parent/'suggestions.json'
    if not suggestions_file.is_file() or file_hash(suggestions_file) != meta.get('suggestions_sha256'):
        raise ValueError('Original suggestions.json is missing or changed; run a new scan.')
    suggestions = json.loads(suggestions_file.read_text(encoding='utf-8'))
    players, digest = load_catalog()
    if meta.get('schema') != 1 or meta.get('catalog_sha256') != digest:
        raise ValueError('Catalogue changed since scan. Run a new scan; no images copied. '
                         f"Report SHA-256: {meta.get('catalog_sha256', 'missing')}; "
                         f'local SHA-256: {digest}.')
    by_key = {p['key']:p for p in players}
    selections = []
    seen = set()
    with report.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        required = {'catalog_key','status','suggested_uid','decision','chosen_uid'}
        if not required <= set(reader.fieldnames or []): raise ValueError('Review CSV missing required columns')
        for row in reader:
            key = row['catalog_key']
            if key in seen or key not in by_key: raise ValueError(f'Duplicate or unknown catalogue key: {key}')
            seen.add(key)
            original = suggestions.get(key)
            if not original or row['status'] != original['status'] or row['suggested_uid'] != original['suggested_uid']:
                raise ValueError(f'{key}: original status/suggested_uid was changed. Use decision and chosen_uid columns instead.')
            decision = (row.get('decision') or '').strip().lower()
            if decision not in ('', 'approve', 'approved', 'reject', 'rejected'):
                raise ValueError(f'Unknown decision for {key}; use approve, reject or blank')
            if decision in ('reject', 'rejected'): continue
            manual = decision in ('approve', 'approved')
            if not manual and (not args.include_likely or row['status'] != 'likely'): continue
            uid = (row.get('chosen_uid') or row.get('suggested_uid') or '').strip()
            if not uid.isascii() or not uid.isdecimal(): raise ValueError(f'Invalid or missing chosen FM ID for {key}')
            selected_file = (row.get('chosen_file') or '').strip()
            if not manual and (row.get('chosen_uid','').strip() or selected_file):
                raise ValueError(f'{key}: changing an FM ID or file requires an explicit approve decision')
            selections.append((by_key[key], uid, 'manual_approved' if manual else 'likely_unverified', selected_file))
    if not selections: raise ValueError('No selected faces. Approve rows or use --include-likely after review.')
    index = image_index(facepack, {uid for _,uid,_,_ in selections})
    # The entire output must be new, and never overlap either inputs or reports.
    out = check_output(Path(args.out), [facepack, report.parent])
    images = out/'images'
    images.mkdir()
    copied, skipped = [], []
    for player, uid, method, selected_file in selections:
        paths = index.get(uid, [])
        if selected_file:
            relative = Path(selected_file)
            chosen = (facepack / relative).resolve()
            if relative.is_absolute() or '..' in relative.parts or chosen not in paths:
                skipped.append({'catalog_key':player['key'], 'name':player['name'], 'fm_uid':uid,
                                'reason':'chosen_file is not an indexed image for that FM ID', 'paths':selected_file})
                continue
            paths = [chosen]
        if len(paths) != 1:
            skipped.append({'catalog_key':player['key'], 'name':player['name'], 'fm_uid':uid,
                            'reason':'missing image' if not paths else 'multiple image files',
                            'paths':' | '.join(str(p.relative_to(facepack)) for p in paths)})
            continue
        src = paths[0]
        name = f"{player['era']}-{player['pes_id']}{src.suffix.lower()}"
        dest = images/name
        # Exclusive creation, no overwrite. Source pack is read-only.
        with src.open('rb') as source, dest.open('xb') as target:
            shutil.copyfileobj(source, target, length=1024*1024)
        copied.append({'catalog_id':player['id'], 'catalog_key':player['key'], 'name':player['name'],
                       'fm_uid':uid, 'object_key':name, 'source_relative_path':str(src.relative_to(facepack)),
                       'selection':method, 'bytes':dest.stat().st_size})
    (out/'manifest.json').write_text(json.dumps({'schema':1, 'scan':meta, 'review_file':str(report), 'source_facepack':str(facepack), 'selection':'manual approvals plus likely' if args.include_likely else 'manual approvals only'}, indent=2)+'\n', encoding='utf-8')
    save_csv(out/'mapping.csv', ['catalog_id','catalog_key','name','fm_uid','object_key','source_relative_path','selection','bytes'], copied)
    save_csv(out/'skipped.csv', ['catalog_key','name','fm_uid','reason','paths'], skipped)
    print(f'Copied {len(copied)} images ({sum(r["bytes"] for r in copied):,} bytes); skipped {len(skipped)} missing/ambiguous files.')
    print(f'Images for upload: {images}. Original facepack unchanged; no upload performed.')
    if any(r['selection']=='likely_unverified' for r in copied):
        print('Some copied identities are still heuristic suggestions; inspect them before uploading.')


def check_candidates(args):
    """Check review candidates against the local pack, without copying images."""
    report = Path(args.review).resolve()
    candidates_path = Path(args.candidates).resolve()
    facepack = Path(args.faces).resolve()
    if not report.is_file() or not candidates_path.is_file() or report.parent != candidates_path.parent:
        raise ValueError('review.csv and candidates.csv must be in the same report folder')
    if not facepack.is_dir():
        raise ValueError('Facepack must be an extracted directory')
    meta_path, suggestions_path = report.parent/'scan.json', report.parent/'suggestions.json'
    if not meta_path.is_file() or not suggestions_path.is_file():
        raise ValueError('scan.json and suggestions.json must be in the report folder')
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    if file_hash(suggestions_path) != meta.get('suggestions_sha256'):
        raise ValueError('Original suggestions.json is missing or changed; run a new scan')
    suggestions = json.loads(suggestions_path.read_text(encoding='utf-8'))
    players, digest = load_catalog()
    if meta.get('schema') != 1 or meta.get('catalog_sha256') != digest:
        raise ValueError('Catalogue changed since scan; no report was created. '
                         f"Report SHA-256: {meta.get('catalog_sha256', 'missing')}; local SHA-256: {digest}.")
    by_key = {p['key']:p for p in players}
    reviews = {}
    with report.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if not {'catalog_key','status','suggested_uid'} <= set(reader.fieldnames or []):
            raise ValueError('Review CSV missing required columns')
        seen = set()
        for row in reader:
            key = row['catalog_key']
            if key in seen or key not in by_key:
                raise ValueError(f'Duplicate or unknown catalogue key: {key}')
            seen.add(key)
            original = suggestions.get(key)
            if not original or row['status'] != original['status'] or row['suggested_uid'] != original['suggested_uid']:
                raise ValueError(f'{key}: original status/suggested_uid was changed')
            if row['status'] == 'review':
                reviews[key] = row
    with candidates_path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []
        if not {'catalog_key','candidate_uid','image_status'} <= set(fields):
            raise ValueError('Candidate CSV missing required columns')
        rows = []
        seen = set()
        for row in reader:
            key, uid = row['catalog_key'], row['candidate_uid']
            if key not in reviews:
                continue
            if not uid.isascii() or not uid.isdecimal() or (key, uid) in seen:
                raise ValueError(f'Invalid or duplicate candidate ID for {key}')
            seen.add((key, uid))
            rows.append(row)
    if not rows:
        raise ValueError('No review candidates found in the supplied report')
    index = image_index(facepack, {r['candidate_uid'] for r in rows})
    states_by_player = defaultdict(set)
    for row in rows:
        uid = row['candidate_uid']
        row['image_status'] = image_state(index, uid)
        row['image_paths'] = ' | '.join(str(p.relative_to(facepack)) for p in index.get(uid, []))
        states_by_player[row['catalog_key']].add(row['image_status'])
    player_counts = Counter()
    for key in reviews:
        states = states_by_player[key]
        state = 'present' if 'present' in states else 'multiple_files' if 'multiple_files' in states else 'missing'
        player_counts[state] += 1
    if 'image_paths' not in fields:
        fields = [*fields, 'image_paths']
    out = check_output(Path(args.out), [facepack, report.parent])
    save_csv(out/'candidates_checked.csv', fields, rows)
    summary = {'schema':1, 'review_players':len(reviews), 'candidate_rows':len(rows),
               'player_image_status':dict(player_counts),
               'candidate_image_status':dict(Counter(r['image_status'] for r in rows)),
               'note':'File availability only; no identity or photo has been verified. Candidate list is capped at ten per player.'}
    (out/'summary.json').write_text(json.dumps(summary, indent=2)+'\n', encoding='utf-8')
    print(f"Checked {len(rows)} candidate rows for {len(reviews)} review players; player image availability: {dict(player_counts)}.")
    print(f'Report: {out / "candidates_checked.csv"}')
    print('No faces copied or uploaded; candidates still need identity and photo review.')


def fetch_github(args):
    out = Path(args.out).resolve()
    if out.exists(): raise ValueError(f'{out} already exists; refusing to overwrite')
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = out.with_name(out.name + '.download')
    if temp.exists(): raise ValueError(f'{temp} exists; refusing to overwrite')
    h = hashlib.sha256()
    created_temp = False
    try:
        req = urllib.request.Request(DATA_URL, headers={'User-Agent':'AuctionBot-DF11-research','Accept':'application/vnd.github.raw+json'})
        with urllib.request.urlopen(req,timeout=60) as response, temp.open('xb') as f:
            created_temp = True
            total = 0
            while True:
                chunk = response.read(1024*1024)
                if not chunk: break
                total += len(chunk)
                if total > 50_000_000: raise ValueError('Unexpectedly large download')
                h.update(chunk);f.write(chunk)
        if h.hexdigest() != DATA_SHA256: raise ValueError('GitHub dataset checksum differs; download was not installed')
        # Avoid replacing an existing file if another process creates it mid-download.
        with temp.open('rb') as src, out.open('xb') as dest: shutil.copyfileobj(src,dest)
        print(f'Downloaded pinned GitHub dataset to {out} (SHA-256 verified).')
    finally:
        if created_temp: temp.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    get = sub.add_parser('fetch-data', help='Download the pinned GitHub metadata ZIP (not the facepack)')
    get.add_argument('--out', required=True, help='New ZIP file path')
    lookup = sub.add_parser('scan', help='Create match/review reports without copying photos')
    lookup.add_argument('--github', required=True, help='GitHub ZIP or extracted CSV')
    lookup.add_argument('--drive', help='Optional downloaded Drive pipe-delimited TXT/CSV or ZIP')
    lookup.add_argument('--faces', help='Optional extracted facepack folder; report actual image availability')
    lookup.add_argument('--top', type=int, default=0, help='Highest-OVR players to scan (default: all)')
    lookup.add_argument('--out', required=True, help='NEW report directory (never overwrite)')
    check = sub.add_parser('check-candidates', help='Check review candidates for face availability without copying')
    check.add_argument('--review', required=True, help='Original review.csv from scan')
    check.add_argument('--candidates', required=True, help='candidates.csv in the same report folder')
    check.add_argument('--faces', required=True, help='Extracted facepack directory')
    check.add_argument('--out', required=True, help='NEW report directory (never overwrite)')
    copy = sub.add_parser('copy', help='Copy selected faces from an extracted pack into a NEW folder')
    copy.add_argument('--review', required=True, help='review.csv from scan')
    copy.add_argument('--faces', required=True, help='Extracted facepack directory')
    copy.add_argument('--out', required=True, help='NEW output directory (never overwrite)')
    copy.add_argument('--include-likely', action='store_true', help='Also copy unapproved likely matches; still review before publishing')
    args = parser.parse_args(argv)
    if args.command == 'scan' and args.top < 0: parser.error('--top must be 0 or greater')
    {'fetch-data':fetch_github, 'scan':scan, 'check-candidates':check_candidates, 'copy':copy_faces}[args.command](args)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, UnicodeError, zipfile.BadZipFile) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        sys.exit(1)
