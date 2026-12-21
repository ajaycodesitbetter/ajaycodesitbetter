"""Read public GitHub counts and refresh the approved After Dark animation."""
import argparse
from datetime import timezone, datetime
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw, ImageSequence

from counter_art import ascii_title, bold, mono

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / 'images' / 'after-dark'
LOGIN = 'ajaycodesitbetter'
KEYS = {'Commits': 'commits', 'Pull Requests': 'pull_requests', 'Contributed To': 'repositories_contributed_to'}
OUTPUTS = ('after-dark.gif', 'after-dark-still.png', 'stats.md', 'stats.json')
ROSE, MIST, MINT, INK = (228,157,183), (174,199,226), (158,215,201), (246,231,238)


def checked_count(n):
    if type(n) is not int or not 0 <= n <= 999999999:
        raise ValueError(f'Invalid bounded nonnegative count: {n!r}')
    return n


def read_contributions(path):
    data = path.read_bytes()
    if not (0 < len(data) < 1_000_000) or re.search(br'<!\s*(doctype|entity)', data, re.I):
        raise ValueError('Unexpected contribution SVG document')
    doc = ET.fromstring(data)
    svg = '{http://www.w3.org/2000/svg}'
    if doc.tag != svg + 'svg':
        raise ValueError('Not a contribution SVG')
    groups = [[(t.get('x'), ''.join(t.itertext()).strip()) for t in g.findall(svg + 'text')]
              for g in doc.iter(svg + 'g')]
    columns = [col for row in groups if ('0', 'Contributions') in row
               for col, value in row if value == 'Past Year' and col]
    if len(columns) != 1:
        raise ValueError('Could not identify the Past Year column unambiguously')
    result = {}
    for label, key in KEYS.items():
        rows = [row for row in groups if any(t == label for _, t in row)]
        values = [value for row in rows for col, value in row if col == columns[0]]
        if len(rows) != 1 or len(values) != 1 or not re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)', values[0]):
            raise ValueError(f'Could not find a single numeric Past Year value for {label}')
        result[key] = checked_count(int(values[0].replace(',', '')))
    return result


def parse_search(payload):
    if not isinstance(payload, dict) or payload.get('incomplete_results') is not False:
        raise ValueError('GitHub Search returned incomplete results')
    return checked_count(payload.get('total_count'))


def merged_external():
    query = urlencode({'q': f'type:pr is:merged author:{LOGIN} -user:{LOGIN} is:public', 'per_page': 1})
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'After-Dark-Profile'}
    if token := os.getenv('GITHUB_TOKEN'):
        headers['Authorization'] = 'Bearer ' + token
    req = Request('https://api.github.com/search/issues?' + query, headers=headers)
    with urlopen(req, timeout=25) as res:
        return parse_search(json.loads(res.read(1_000_000)))


def fitted_size(value, max_width):
    for size in range(114, 29, -1):
        if bold(size).getlength(value) <= max_width:
            return size
    raise ValueError('Counter will not fit the available space')


def patches(counts):
    line = f'{counts["merged_external_public"]:,} MERGED PUBLIC PRs ACROSS OTHER REPOSITORIES'
    label = Image.new('RGBA', (790, 31))
    ImageDraw.Draw(label).text((0, 0), line, font=mono(17), fill=ROSE + (255,))
    data = [((76, 862), label)]
    for x, y, key, color, width in [
        (73, 2295, 'commits', ROSE, 276),
        (391, 2305, 'pull_requests', MIST, 272),
        (704, 2314, 'repositories_contributed_to', MINT, 249),
    ]:
        value = f'{counts[key]:,}'
        size = fitted_size(value, width)
        data.append(((x - 10, y - 10 + (114 - size) // 2),
                     ascii_title(value, size, INK, color, 6 if size >= 80 else 4, .42)))
    return data


def render(template, counts, dest):
    rgb = json.loads(template.with_name('counter-palette.json').read_text())
    colors = [tuple(row) for row in rgb]
    code = np.array([(r << 16) | (g << 8) | b for r, g, b in colors], dtype=np.uint32)
    if not 1 <= len(colors) <= 256 or np.any(code[1:] <= code[:-1]):
        raise ValueError('Invalid animation template palette')
    colors += [colors[-1]] * (256 - len(colors))
    pal = [channel for color in colors for channel in color]
    palette = Image.new('P', (1, 1))
    palette.putpalette(pal)
    overlays = patches(counts)

    def apply(im):
        for (x, y), patch in overlays:
            box = (x, y, x + patch.width, y + patch.height)
            crop = im.crop(box).convert('RGBA')
            replaced = Image.alpha_composite(crop, patch).convert('RGB')
            im.paste(replaced, (x, y))
            yield x, y, patch, replaced

    with Image.open(template.with_suffix('.png')) as base_still:
        still = base_still.convert('RGB')
        if still.size != (1200, 2700):
            raise ValueError('Invalid still template dimensions')
        for _ in apply(still):
            pass
        still.save(dest / 'after-dark-still.png', optimize=True)
    with Image.open(template) as src:
        if (src.size, src.n_frames, src.info.get('loop')) != ((1200, 2700), 36, 0):
            raise ValueError('Unexpected animation template size, frame count, or loop')
        frames, delays = [], []
        for frame in ImageSequence.Iterator(src):
            delay = frame.info.get('duration')
            if type(delay) is not int or delay <= 0:
                raise ValueError('Animation template has invalid timing')
            delays.append(delay)
            im = frame.convert('RGB')
            # Match the existing art's exact RGB palette indices. Approximate
            # quantization is confined to newly drawn pixels in the overlays.
            a = np.asarray(im, dtype=np.uint32)
            packed = (a[:,:,0] << 16) | (a[:,:,1] << 8) | a[:,:,2]
            if np.any(packed > code[-1]):
                raise ValueError('Missing template colors in palette')
            matched = np.searchsorted(code, packed)
            if np.any(code[matched] != packed):
                raise ValueError('Missing template colors in palette')
            indices = matched.astype(np.uint8)
            for x, y, patch, replaced in apply(im):
                mask = np.asarray(patch.getchannel('A')) > 0
                sub = indices[y:y+patch.height, x:x+patch.width]
                q = replaced.quantize(palette=palette, dither=Image.Dither.NONE)
                sub[mask] = np.asarray(q)[mask]
            indexed = Image.fromarray(indices)
            indexed.putpalette(pal)
            frames.append(indexed)
    result = dest / 'after-dark.gif'
    frames[0].save(result, save_all=True, append_images=frames[1:], loop=0,
                   duration=delays, optimize=True, disposal=1)
    with Image.open(result) as decoded:
        if (decoded.size != (1200, 2700) or decoded.info.get('loop') != 0 or
                [f.info.get('duration') for f in ImageSequence.Iterator(decoded)] != delays):
            raise ValueError('Rendered animation did not preserve the scene timing')


def publish(counts, destination, force=False):
    for value in counts.values():
        checked_count(value)
    existing = destination / 'stats.json'
    if (not force and existing.exists() and json.loads(existing.read_text()).get('counts') == counts
            and all((destination / name).is_file() for name in OUTPUTS)):
        print('Counts unchanged; retaining the existing artwork.')
        return False
    destination.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).date().isoformat()
    with tempfile.TemporaryDirectory(prefix='.render-', dir=destination) as stage:
        stage = Path(stage)
        render(destination / 'counter-template.gif', counts, stage)
        (stage / 'stats.json').write_text(json.dumps({'counts': counts, 'snapshot_utc': now}, indent=2) + '\n')
        (stage / 'stats.md').write_text(
            '# GitHub activity snapshot\n\n'
            f'Snapshot generated on **{now} UTC**. GitHub data can lag.\n\n'
            '| Metric | Count | Window |\n| --- | ---: | --- |\n'
            f'| Commits | {counts["commits"]:,} | Past year |\n'
            f'| Pull requests | {counts["pull_requests"]:,} | Past year |\n'
            f'| Repositories contributed to | {counts["repositories_contributed_to"]:,} | Past year |\n'
            f'| Public merged PRs in repositories owned by others | {counts["merged_external_public"]:,} | All time |\n\n'
            'The past-year values come from the profile’s contribution snapshot. The all-time count excludes PRs in my own repositories.\n',
            encoding='utf-8')
        for name in OUTPUTS:
            (stage / name).replace(destination / name)
    print(json.dumps(counts, sort_keys=True))
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--contributions', type=Path, default=ROOT / 'images' / 'contribs.svg')
    ap.add_argument('--output', type=Path, default=DIR)
    ap.add_argument('--merged', type=int, help='Set merged count for offline testing only')
    ap.add_argument('--force', action='store_true')
    args = ap.parse_args()
    counts = read_contributions(args.contributions)
    counts['merged_external_public'] = merged_external() if args.merged is None else checked_count(args.merged)
    publish(counts, args.output, args.force)


if __name__ == '__main__':
    main()
