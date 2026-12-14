#!/usr/bin/env python3
"""Publish selected Notion pages to Jekyll without touching unrelated files."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
SOURCE = 'a8c19200-44d0-8305-999b-871a670864ef'
VERSION = '2025-09-03'
MARKER = re.compile(r'^notion_id: "([0-9a-f-]+)"$', re.M)
TOKEN = os.environ.get('NOTION_TOKEN', '')


def api(path, payload=None):
    headers = {'Authorization': 'Bearer ' + TOKEN, 'Notion-Version': VERSION}
    data = None
    if payload is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(payload).encode()
    request = urllib.request.Request('https://api.notion.com/v1/' + path, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=45) as response:
        return json.load(response)


def query_pages():
    result, cursor = [], None
    while True:
        body = {'page_size': 100, 'filter': {'property': 'Status', 'select': {'equals': 'Published'}}}
        if cursor:
            body['start_cursor'] = cursor
        page = api('data_sources/' + SOURCE + '/query', body)
        if page.get('request_status', {}).get('type') == 'incomplete':
            raise ValueError('Notion returned an incomplete query; refusing to publish.')
        result.extend(page['results'])
        if not page['has_more']:
            return result
        cursor = page['next_cursor']
        if not cursor:
            raise ValueError('Missing Notion pagination cursor')


def children(block_id):
    blocks, cursor = [], None
    while True:
        url = 'blocks/' + block_id + '/children?' + urllib.parse.urlencode({'page_size': 100, **({'start_cursor': cursor} if cursor else {})})
        result = api(url)
        blocks.extend(result['results'])
        if not result['has_more']:
            return blocks
        cursor = result['next_cursor']
        if not cursor:
            raise ValueError('Missing block pagination cursor')


def plain(parts):
    return ''.join(p.get('plain_text', '') for p in parts)


def rich(parts):
    output = []
    for p in parts:
        if p.get('type') not in ('text',):
            raise ValueError('Unsupported inline mention/equation; use ordinary text or a link')
        text = p.get('plain_text', '')
        ann = p.get('annotations', {})
        if ann.get('code'):
            fence = '`' * (max([len(x) for x in re.findall(r'`+', text)] or [0]) + 1)
            text = fence + (' ' if '`' in text else '') + text + (' ' if '`' in text else '') + fence
        else:
            text = re.sub(r'([\\`*\[\]<>])', r'\\\1', text)
            if ann.get('bold'): text = '**' + text + '**'
            if ann.get('italic'): text = '*' + text + '*'
            if ann.get('strikethrough'): text = '~~' + text + '~~'
            if ann.get('underline'): text = '<u>' + text + '</u>'
        if p.get('href'):
            href = p['href']
            if not href.startswith(('http://', 'https://', 'mailto:')):
                raise ValueError('Unsupported link protocol')
            text = '[' + text + '](' + href.replace(' ', '%20').replace(')', '%29') + ')'
        output.append(text)
    return ''.join(output)


def image(block, pending):
    image_data = block['image']
    url = image_data[image_data['type']]['url']
    if not url.startswith('https://'):
        raise ValueError('Only HTTPS images are supported')
    req = urllib.request.Request(url, headers={'User-Agent': 'rishi.my Notion publishing'})
    with urllib.request.urlopen(req, timeout=45) as response:
        content_type = response.headers.get_content_type()
        data = response.read(15 * 1024 * 1024 + 1)
    formats = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/gif': '.gif', 'image/webp': '.webp'}
    if content_type not in formats or len(data) > 15 * 1024 * 1024:
        raise ValueError('Image must be PNG, JPEG, GIF or WebP and under 15 MB')
    name = 'notion-' + hashlib.sha256(data).hexdigest()[:20] + formats[content_type]
    pending[ROOT / 'media' / name] = data
    caption = plain(image_data.get('caption', []))
    alt = caption.replace(']', '\\]').replace('\n', ' ')
    return f'![{alt}](/media/{name})' + ('\n\n_' + caption.replace('_', '\\_') + '_' if caption else '')


def render(blocks, pending, depth=0):
    result = []
    for block in blocks:
        kind = block['type']
        value = block.get(kind, {})
        s = rich(value.get('rich_text', []))
        nested = children(block['id']) if block.get('has_children') else []
        if kind in ('bulleted_list_item', 'numbered_list_item', 'to_do'):
            prefix = {'bulleted_list_item': '- ', 'numbered_list_item': '1. ', 'to_do': '- [x] ' if value.get('checked') else '- [ ] '}[kind]
            line = prefix + s
            if nested:
                line += '\n' + '\n'.join('  ' + line for line in render(nested, pending, depth + 1).splitlines())
            result.append(line)
        else:
            if nested:
                raise ValueError('Unsupported nested content in ' + kind)
            if kind == 'paragraph': result.append(s)
            elif kind in ('heading_1', 'heading_2', 'heading_3'): result.append('#' * int(kind[-1]) + ' ' + s)
            elif kind == 'quote': result.append('\n'.join('> ' + x for x in s.split('\n')))
            elif kind == 'divider': result.append('---')
            elif kind == 'code':
                code = plain(value.get('rich_text', []))
                fence = '`' * max(3, max([len(x) for x in re.findall(r'`+', code)] or [0]) + 1)
                language = value.get('language', '')
                language = language if re.fullmatch(r'[a-zA-Z0-9_+.-]+', language) else ''
                result.append(fence + language + '\n' + code + '\n' + fence)
            elif kind == 'image': result.append(image(block, pending))
            else: raise ValueError('Unsupported Notion block: ' + kind)
    return '\n\n'.join(result)


def collect_existing():
    existing = {}
    for section in ('thought', 'life', 'matter'):
        for path in (ROOT / ('_' + section)).glob('*.md'):
            text = path.read_text(encoding='utf-8')
            front = text.split('---', 2)
            match = MARKER.search(front[1]) if len(front) == 3 else None
            if match:
                if match.group(1) in existing: raise ValueError('Duplicate Notion page ID in files')
                existing[match.group(1)] = path
    return existing


def build(page, existing, pending):
    props = page['properties']
    page_id = page['id']
    title = plain(props['Title']['title']).strip()
    section = (props['Section']['select'] or {}).get('name')
    date = (props['Date']['date'] or {}).get('start', '')[:10]
    slug = plain(props['Slug']['rich_text']).strip()
    if not title or section not in ('thought', 'life', 'matter') or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date) or not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', slug):
        raise ValueError(f'{title or page_id}: Published requires title, section, date and lowercase hyphenated slug')
    filename = (date + '-' if section != 'matter' else '') + slug + '.md'
    target = ROOT / ('_' + section) / filename
    old = existing.get(page_id)
    if old and old != target:
        raise ValueError(f'{title}: changing section, date or slug changes the URL; revert those fields or move the file manually')
    if target.exists() and old != target:
        raise ValueError(f'{title}: refusing to overwrite existing {target.relative_to(ROOT)}')
    body = render(children(page_id), pending)
    if '{% endraw %}' in body:
        raise ValueError(f'{title}: unsupported Liquid endraw tag')
    front = '---\ntitle: ' + json.dumps(title, ensure_ascii=False) + '\ndate: ' + json.dumps(date) + '\nnotion_id: ' + json.dumps(page_id) + '\n'
    link = props['Project link'].get('url')
    if section == 'matter' and link:
        if not link.startswith(('http://', 'https://')): raise ValueError('Project link must be HTTP(S)')
        front += 'link: ' + json.dumps(link, ensure_ascii=False) + '\n'
    text = front + '---\n{% raw %}\n' + body + '\n{% endraw %}\n'
    if target in pending: raise ValueError('Two pages resolve to the same output filename')
    pending[target] = text.encode('utf-8')


def main():
    if not TOKEN:
        raise ValueError('Set the NOTION_TOKEN GitHub Actions secret')
    existing, pending = collect_existing(), {}
    for page in query_pages():
        build(page, existing, pending)
    # Only write after every published page has been checked successfully.
    for path, data in pending.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_bytes() != data:
            path.write_bytes(data)
    print(f'Checked {sum(1 for p in pending if p.suffix == ".md")} published entries.')
    print('Draft/archived entries are not deleted from the site automatically.')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(f'Notion publishing failed: {error}', file=sys.stderr)
        sys.exit(1)
