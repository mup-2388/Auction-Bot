#!/usr/bin/env python3
"""Generate a *review-only* LOTBG FM24 identity report from the diagnostic ZIP.

The creator's list does not contain IDs. Positional joins, including exact name
matches, are hypotheses, not authority to publish images. This script never
reads, copies, converts, uploads, or modifies the user's full facepack.
"""
import argparse
import collections
import csv
import hashlib
import html
import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

# Deliberately narrow: the key is (catalog display name, country), not an ID
# that might accidentally be reused in another catalog. These names refer to
# the same widely known footballers, but their portrait positions remain inferred.
ALIASES = {
    ("Mané Garrincha", "Brazil"): "Garrincha",
    ("Ronaldinho G.", "Brazil"): "Ronaldinho",
    ("Xavi Hernández", "Spain"): "Xavi",
    ("K. Heinz Rummenigge", "Germany"): "Karl-Heinz Rummenigge",
    ("J. R. Riquelme", "Argentina"): "Juan Román Riquelme",
    ("Rob Rensenbrink", "Netherlands"): "Robert Rensenbrink",
    ("R. van Der Vaart", "Netherlands"): "Rafael van der Vaart",
    ("Redondo", "Argentina"): "Fernando Redondo",
    ("Juninho P.", "Brazil"): "Juninho Pernambucano",
    ("Van Der Sar", "Netherlands"): "Edwin van der Sar",
    ("Alessandro Mazzola", "Italy"): "Sandro Mazzola",
    ("Chilavert", "Paraguay"): "José Luis Chilavert",
    ("Valderrama", "Colombia"): "Carlos Valderrama",
}
# A demonstrated false positive: the creator-list player is Brazilian, the
# catalog record is the Portuguese centre-back. Never join on this name.
EXCLUDED = {("Pepe", "Portugal"): "Different player: creator-list Pepe is Brazilian; catalog Pepe is Portuguese."}
RANGES = ((2002042189, 2002042488), (2002042504, 2002042803),
          (2002042819, 2002043118), (2002043134, 2002043433))
EXPECTED_IDS = [i for a, b in RANGES for i in range(a, b + 1)]


def normalize(s):
    # Preserve only letters and digits after removing accents. This still does
    # not disambiguate namesakes, so results are never called verified.
    s = unicodedata.normalize("NFKD", s).casefold()
    return "".join(c for c in s if c.isalnum() and not unicodedata.combining(c))


def read_evidence(path):
    with ZipFile(path) as z:
        names = z.namelist()
        if names.count('creator-list.txt') != 1:
            raise ValueError('Expected exactly one creator-list.txt')
        text = z.read('creator-list.txt').decode('utf-8-sig')
        lines = [s.strip() for s in text.splitlines()]
        if lines.count('PLAYERS:') != 1 or lines.count('MANAGERS:') != 1:
            raise ValueError('Creator list section headers missing or repeated')
        start, end = lines.index('PLAYERS:'), lines.index('MANAGERS:')
        if end <= start:
            raise ValueError('Creator list sections out of order')
        players = [s for s in lines[start + 1:end] if s]
        if len(players) != 1200:
            raise ValueError(f'Expected 1200 original PLAYERS, got {len(players)}')
        configs = [n for n in names if re.fullmatch(r'pack/Players [^/]+/config\.xml', n.replace('\\', '/'))]
        if len(configs) != 8:
            raise ValueError(f'Expected eight player configs, got {len(configs)}')
        ids = []
        for config in configs:
            root = ET.fromstring(z.read(config))
            group = []
            for node in root.iter('record'):
                src, dst = node.get('from'), node.get('to')
                if src is None and dst is None:
                    continue
                if not src or not src.isdigit() or dst != f'graphics/pictures/person/{src}/portrait':
                    raise ValueError(f'Unexpected mapping in {config}: {src!r} -> {dst!r}')
                group.append(int(src))
            if len(group) != 150 or len(set(group)) != 150:
                raise ValueError(f'Expected 150 distinct entries in {config}')
            ids.extend(group)
        if sorted(ids) != EXPECTED_IDS:
            raise ValueError('Player ID ranges differ from the investigated FM24 pack')
    return list(zip(players, sorted(ids)))


def build_report(evidence, icons):
    by_name = collections.defaultdict(list)
    for name, uid in evidence:
        by_name[normalize(name)].append((name, uid))
    catalog_names = collections.Counter(normalize(p['name']) for p in icons)
    keys = [str(p['pes_id']) for p in icons]
    if len(keys) != len(set(keys)):
        raise ValueError('Duplicate icon catalog IDs')
    rows = []
    for p in icons:
        name, country = p['name'], p['country']
        key = (name, country)
        alias = ALIASES.get(key)
        choices = by_name[normalize(alias or name)]
        row = dict(catalog_key=f"icon:{p['pes_id']}", catalog_name=name,
                   country=country, position=p['position'], status='',
                   creator_name='', inferred_lotbg_id='', method='', note='')
        if key in EXCLUDED:
            row.update(status='excluded', note=EXCLUDED[key])
        elif len(choices) == 1 and (alias or catalog_names[normalize(name)] == 1):
            creator, uid = choices[0]
            row.update(status='candidate_unverified', creator_name=creator,
                       inferred_lotbg_id=str(uid), method='curated_alias' if alias else 'normalized_exact',
                       note='Name and ordered-ID inference only; identity and portrait not verified.')
        elif choices:
            row.update(status='ambiguous', note='Name is not unique; no ID selected.')
        else:
            row.update(status='unmatched', note='No supported match in the original PLAYERS section.')
        rows.append(row)
    # Do not pick one of multiple catalog entries targeting the same source.
    selected = collections.Counter(r['inferred_lotbg_id'] for r in rows if r['inferred_lotbg_id'])
    for row in rows:
        if row['inferred_lotbg_id'] and selected[row['inferred_lotbg_id']] > 1:
            row.update(status='ambiguous', creator_name='', inferred_lotbg_id='', method='',
                       note='Multiple catalog entries target the same inferred portrait; no ID selected.')
    return rows


def write_report(rows, out, evidence_sha):
    if not rows:
        raise ValueError('Catalog is empty')
    # Never overwrite files in an existing directory, including either source pack.
    out.mkdir(parents=True, exist_ok=False)
    fields = list(rows[0])
    with (out / 'candidates.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    counts = collections.Counter(r['status'] for r in rows)
    (out / 'summary.json').write_text(json.dumps(dict(evidence_sha256=evidence_sha, counts=counts,
        warning='Review only. No mapping has been verified or activated.'), indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    esc = lambda value: html.escape(str(value), quote=True)
    body = ''.join('<tr>' + ''.join(f'<td>{esc(row[f])}</td>' for f in fields) + '</tr>' for row in rows)
    doc = f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>LOTBG FM24 candidate report</title>
<style>body{{font:15px system-ui;background:#15181c;color:#eee;margin:28px}}h1{{color:#efc65d}}p{{max-width:900px;line-height:1.5}}table{{border-collapse:collapse;font-size:13px}}th,td{{border:1px solid #555;padding:7px;text-align:left}}th{{background:#353027;position:sticky;top:0}}tr:nth-child(even){{background:#22262b}}</style>
<h1>LOTBG FM24 — review-only candidate report</h1><p><strong>Not verified, not uploaded and not activated.</strong> IDs are inferred by pairing the creator's ordered name list with the player IDs in the supplied diagnostic ZIP. The list contains no IDs, so matches, including aliases and exact names, can be wrong. Player identity and image quality need further checks. The later NEW PLAYERS list is not included in this inferred sequence.</p>
<p>Counts: {esc(dict(counts))}. Evidence ZIP SHA-256: {esc(evidence_sha)}. Pepe is explicitly excluded because the two names refer to different players. Unmatched means no supported match here, not proof that a portrait is unavailable anywhere.</p>
<table><thead><tr>{''.join(f'<th>{esc(f)}</th>' for f in fields)}</tr></thead><tbody>{body}</tbody></table></html>'''
    (out / 'report.html').write_text(doc, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('diagnostic_zip', type=Path)
    parser.add_argument('--catalog', type=Path, default=Path(__file__).resolve().parents[1] / 'data/icons_fl26.json')
    parser.add_argument('--output', type=Path, required=True, help='New report directory (not the source pack)')
    args = parser.parse_args()
    evidence = read_evidence(args.diagnostic_zip)
    icons = json.loads(args.catalog.read_text(encoding='utf-8'))
    rows = build_report(evidence, icons)
    write_report(rows, args.output, hashlib.sha256(args.diagnostic_zip.read_bytes()).hexdigest())
    print(dict(collections.Counter(row['status'] for row in rows)))
    print(f'Review-only report written to {args.output}; no facepack files touched.')


if __name__ == '__main__':
    main()
