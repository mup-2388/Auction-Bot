"""Collect *unapproved* TheSportsDB image candidates; never changes the app.

Run from the repository root with Python 3.11+. Uses only the standard library.
See README for rate limits, output, licensing and resuming the pilot.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
CATALOG_FILES = {'current': ROOT / 'data/players_fl26.json', 'icon': ROOT / 'data/icons_fl26.json'}
BASE = 'https://www.thesportsdb.com/api/v1/json/123/'
FIELDS = ('idPlayer', 'strPlayer', 'strPlayerAlternate', 'strSport', 'strGender', 'strNationality',
          'strTeam', 'strPosition', 'dateBorn', 'strStatus', 'strThumb', 'strCutout', 'strRender',
          'strCreativeCommons', 'strCreativeCommonsAttribution')


def now():
    return datetime.now(timezone.utc).isoformat()


def normalized(value):
    value = unicodedata.normalize('NFKD', str(value or '').casefold())
    return ''.join(c for c in value if c.isalnum() and not unicodedata.combining(c))


def read_catalog():
    digest = hashlib.sha256()
    all_players = []
    for era, path in CATALOG_FILES.items():
        raw = path.read_bytes()
        digest.update(era.encode('ascii') + b'\0' + raw)
        for index, player in enumerate(json.loads(raw)):
            pes_id = str(player.get('pes_id') or '')
            if not pes_id or not pes_id.isdecimal():
                raise ValueError(f'Missing or invalid pes_id in {era} record {index}.')
            all_players.append({
                'key': f'{era}:{pes_id}', 'catalog_id': f'{era}-{index}', 'pes_id': pes_id,
                'era': era, 'name': player.get('name', ''), 'country': player.get('country', ''),
                'club': player.get('club', ''), 'position': player.get('position', ''),
                'ovr': player.get('ovr', 0),
            })
    if len({p['key'] for p in all_players}) != len(all_players):
        raise ValueError('Duplicate catalogue IDs; refusing to make ambiguous mappings.')
    return all_players, digest.hexdigest()


def select_players(players, all_players=False, per_era=50):
    # Same selection across runs; covers current players and icons rather than
    # relying on an assumed order in the source files.
    ordered = sorted(players, key=lambda p: (p['era'], -int(p['ovr'] or 0), p['key']))
    if all_players:
        return ordered
    counts = Counter()
    result = []
    for player in ordered:
        if counts[player['era']] < per_era:
            result.append(player)
            counts[player['era']] += 1
    return result


class ApiError(Exception):
    pass


class Client:
    def __init__(self, requests_per_minute=24, opener=urlopen, clock=time.monotonic, sleep=time.sleep,
                 limiter_path=None, wall_clock=time.time):
        self.interval = 60 / requests_per_minute
        self.limit = requests_per_minute
        self.next_request = 0.0
        self.opener, self.clock, self.sleep = opener, clock, sleep
        self.limiter_path, self.wall_clock = limiter_path, wall_clock
        self.recent = []
        if limiter_path and limiter_path.exists():
            self.recent = json.loads(limiter_path.read_text(encoding='utf-8'))
            if not isinstance(self.recent, list) or any(type(x) not in (int, float) or not 0 < x < 1e12 for x in self.recent):
                raise ValueError('Request timing checkpoint is invalid; use a new --output-dir after waiting a minute.')
            self.recent.sort()

    def wait_for_slot(self):
        # Spacing plus a persisted rolling window protects quick stop/restarts.
        # Only one process should use this output directory at a time.
        while True:
            wall = self.wall_clock()
            self.recent = [t for t in self.recent if t > wall - 60]
            wait = max(0, self.next_request - self.clock())
            if self.recent:
                wait = max(wait, self.recent[-1] + self.interval - wall)
            if len(self.recent) >= self.limit:
                wait = max(wait, self.recent[-self.limit] + 60 - wall)
            if wait <= 0:
                break
            self.sleep(wait + .001)
        self.next_request = self.clock() + self.interval
        self.recent.append(self.wall_clock())
        if self.limiter_path:
            temp = self.limiter_path.with_suffix('.tmp')
            temp.write_text(json.dumps(self.recent), encoding='utf-8')
            os.replace(temp, self.limiter_path)

    def request(self, endpoint, params):
        url = BASE + endpoint + '?' + urlencode(params)
        last_error = ''
        for attempt in range(4):
            self.wait_for_slot()
            try:
                request = Request(url, headers={'User-Agent': 'AuctionBot-image-pilot/1.0', 'Accept': 'application/json'})
                with self.opener(request, timeout=20) as response:
                    # Limit data from an unexpected upstream response.
                    payload = response.read(2_000_001)
                    if len(payload) > 2_000_000:
                        raise ApiError('API response too large')
                    try:
                        result = json.loads(payload)
                    except (ValueError, UnicodeDecodeError) as exc:
                        raise ApiError('API returned invalid JSON') from exc
                    if not isinstance(result, dict):
                        raise ApiError('API returned an unexpected response')
                    return result
            except HTTPError as exc:
                last_error = f'HTTP {exc.code}'
                if exc.code != 429 and exc.code < 500:
                    raise ApiError(last_error) from exc
                delay = 60 if exc.code == 429 else min(60, 2 ** (attempt + 1))
                if exc.code == 429 and exc.headers:
                    retry_after = exc.headers.get('Retry-After', '')
                    try:
                        delay = max(delay, int(retry_after))
                    except ValueError:
                        try:
                            delay = max(delay, int((parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds()))
                        except (TypeError, ValueError, OverflowError):
                            pass
            except (URLError, TimeoutError, OSError, HTTPException) as exc:
                last_error = f'{type(exc).__name__}: {exc.reason if isinstance(exc, URLError) else str(exc)}'
                delay = min(60, 2 ** (attempt + 1))
            if attempt < 3:
                print(f'Temporary API problem ({last_error}); waiting {delay}s before retry.', flush=True)
                self.sleep(delay)
        raise ApiError(f'API unavailable after retries ({last_error})')


def entries(payload, field):
    if field not in payload:
        raise ApiError(f'API response missing {field!r}; it may be an error response')
    value = payload[field]
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ApiError(f'API returned an unexpected {field!r} field')
    return value


def collect(player, client, duplicate_names):
    # The free search may return just one match. Even an exact name/country is
    # only a candidate and must be reviewed; we cannot establish uniqueness.
    found = entries(client.request('searchplayers.php', {'p': player['name'].replace(' ', '_')}), 'player')
    result = {'catalog': player, 'checked_at': now(), 'status': 'not_found', 'warnings': [], 'candidate': None}
    if not found:
        return result
    search_result = found[0]
    provider_id = str(search_result.get('idPlayer') or '')
    if not provider_id.isdecimal():
        raise ApiError('Search result has no valid TheSportsDB player ID')
    details = entries(client.request('lookupplayer.php', {'id': provider_id}), 'players')
    if not details:
        raise ApiError('Player search returned an ID but its detailed lookup returned no player')
    source = details[0]
    if str(source.get('idPlayer') or '') != provider_id:
        raise ApiError('Detailed lookup returned a different player ID')
    candidate = {field: source.get(field) for field in FIELDS}
    result['candidate'] = candidate
    result['provider_page'] = f'https://www.thesportsdb.com/player/{provider_id}'
    result['status'] = 'needs_review' if any(candidate.get(field) for field in ('strThumb', 'strCutout', 'strRender')) else 'no_image'
    warnings = result['warnings']
    names = [candidate.get('strPlayer'), candidate.get('strPlayerAlternate')]
    if normalized(player['name']) not in {normalized(n) for n in names if n}:
        warnings.append('Name differs; check aliases and identity')
    if not candidate.get('strSport') or normalized(candidate['strSport']) not in ('soccer', 'football'):
        warnings.append('Sport is missing or not soccer')
    if player.get('country') and candidate.get('strNationality') and normalized(player['country']) != normalized(candidate['strNationality']):
        warnings.append('Nationality differs; verify identity')
    if not candidate.get('strNationality'):
        warnings.append('Nationality missing; verify identity')
    if normalized(player['name']) in duplicate_names:
        warnings.append('Name appears more than once in our catalogue')
    warnings.append('Free search may omit other matches; identity is not confirmed')
    warnings.append('Image-specific rights and attribution are unverified')
    return result


def initialize_output(directory, digest):
    directory.mkdir(parents=True, exist_ok=True)
    meta = directory / 'run.json'
    if meta.exists():
        info = json.loads(meta.read_text(encoding='utf-8'))
        if info.get('schema') != 1 or info.get('catalog_sha256') != digest:
            raise ValueError('Output belongs to a different catalogue/schema. Use a new --output-dir; existing files were not changed.')
    else:
        # Never attach a fresh identity to existing, unrecognized results.
        if any((directory / name).exists() for name in ('results.jsonl', 'candidates.csv')):
            raise ValueError('Output contains existing results without run.json. Use a new --output-dir.')
        meta.write_text(json.dumps({'schema': 1, 'catalog_sha256': digest, 'created_at': now()}, indent=2) + '\n', encoding='utf-8')


def load_results(path):
    results = {}
    if not path.exists():
        return results
    with path.open('rb') as f:
        for number, line in enumerate(f, 1):
            try:
                if not line.endswith(b'\n'):
                    raise ValueError('incomplete line')
                record = json.loads(line)
                key = record['catalog']['key']
                if not isinstance(key, str) or record.get('status') not in ('not_found', 'needs_review', 'no_image'):
                    raise ValueError('invalid record')
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f'Checkpoint line {number} is damaged. Preserve it and use a new --output-dir; no existing file was changed.') from exc
            results[key] = record
    return results


def append_result(path, record):
    with path.open('a', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(record, ensure_ascii=False, separators=(',', ':')) + '\n')
        f.flush()
        os.fsync(f.fileno())


def csv_cell(value):
    value = str(value if value is not None else '')
    # CSV is meant for a spreadsheet; neutralize formula-like external text.
    return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value


def export_csv(directory, players, results):
    fields = ('key', 'catalog_id', 'era', 'name', 'country', 'club', 'ovr', 'status', 'warnings',
              'provider_id', 'provider_name', 'provider_nationality', 'provider_team', 'provider_sport',
              'provider_birth_date', 'thumb_url', 'cutout_url', 'render_url', 'provider_cc_flag',
              'provider_cc_attribution', 'provider_page', 'checked_at')
    target, temporary = directory / 'candidates.csv', directory / 'candidates.csv.tmp'
    with temporary.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for p in players:
            r = results.get(p['key'])
            if not r:
                continue
            c = r.get('candidate') or {}
            row = {**{k:p.get(k, '') for k in fields}, 'status':r['status'], 'warnings':'; '.join(r.get('warnings', [])),
                   'provider_id':c.get('idPlayer'), 'provider_name':c.get('strPlayer'), 'provider_nationality':c.get('strNationality'),
                   'provider_team':c.get('strTeam'), 'provider_sport':c.get('strSport'), 'provider_birth_date':c.get('dateBorn'),
                   'thumb_url':c.get('strThumb'), 'cutout_url':c.get('strCutout'), 'render_url':c.get('strRender'),
                   'provider_cc_flag':c.get('strCreativeCommons'), 'provider_cc_attribution':c.get('strCreativeCommonsAttribution'),
                   'provider_page':r.get('provider_page'), 'checked_at':r.get('checked_at')}
            writer.writerow({k:csv_cell(row.get(k)) for k in fields})
    os.replace(temporary, target)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Look up unapproved player image candidates (does not modify the website).')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'output/thesportsdb-pilot', help='Output directory; use the same directory to resume')
    parser.add_argument('--per-era', type=int, default=50, help='Pilot players per era (default: 50 current + 50 icons)')
    parser.add_argument('--all', action='store_true', help='Look up the entire catalogue instead of a pilot')
    parser.add_argument('--requests-per-minute', type=int, default=24, help='API requests per minute, 1–30 (default: 24)')
    args = parser.parse_args(argv)
    if args.per_era < 1 or not 1 <= args.requests_per_minute <= 30:
        parser.error('--per-era must be positive and --requests-per-minute must be between 1 and 30')
    players, digest = read_catalog()
    selected = select_players(players, args.all, args.per_era)
    duplicate_names = {name for name, count in Counter(normalized(p['name']) for p in players).items() if count > 1}
    initialize_output(args.output_dir, digest)
    path = args.output_dir / 'results.jsonl'
    results = load_results(path)
    remaining = [p for p in selected if p['key'] not in results]
    print(f'Selected {len(selected)} players; {len(selected)-len(remaining)} already saved; {len(remaining)} remaining.', flush=True)
    print('Every image is an unapproved candidate. candidates.csv is regenerated; save edits in a separate file.', flush=True)
    client = Client(args.requests_per_minute, limiter_path=args.output_dir / 'request-times.json')
    exit_code = 0
    try:
        completed = len(selected) - len(remaining)
        for number, player in enumerate(remaining, start=completed + 1):
            record = collect(player, client, duplicate_names)
            append_result(path, record)
            results[player['key']] = record
            print(f"[{number}/{len(selected)}] {player['key']}: {record['status']}", flush=True)
    except KeyboardInterrupt:
        print('\nStopped safely. Run the same command to resume.', file=sys.stderr, flush=True)
        exit_code = 130
    except ApiError as exc:
        print(f'Lookup stopped: {exc}. Run the same command later to retry this player.', file=sys.stderr, flush=True)
        exit_code = 1
    finally:
        export_csv(args.output_dir, selected, results)
    counts = Counter(results[p['key']]['status'] for p in selected if p['key'] in results)
    print('Saved:', ', '.join(f'{k}={v}' for k,v in sorted(counts.items())) or 'no completed lookups', flush=True)
    for era in ('current', 'icon'):
        subset = [results[p['key']] for p in selected if p['era']==era and p['key'] in results]
        images = [r for r in subset if r['status']=='needs_review']
        flags = Counter(str(r['candidate'].get('strCreativeCommons') or 'Unknown').strip().lower() for r in images)
        print(f"{era}: {len(images)} image candidates / {len(subset)} checked; provider CC flags: Yes={flags['yes']}, No={flags['no']}, other/unknown={len(images)-flags['yes']-flags['no']}. None are approved.", flush=True)
    print(f'Report: {args.output_dir / "candidates.csv"}\nCheckpoint: {path}', flush=True)
    return exit_code


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f'Cannot continue: {exc}', file=sys.stderr)
        sys.exit(1)
