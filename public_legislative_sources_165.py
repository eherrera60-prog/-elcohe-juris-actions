"""Bounded public legislative discovery; never sends the user's query to a site."""
import asyncio
import hashlib
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
import httpx
from normative_engine_165 import allowed_source, recover_document, extract_pages, locate_instrument_article, ARTICLE_HEADER, identify_instrument
from scj_query_strategy_165 import fold_text

CATALOGS = (
    'https://www.bibliotecadelcongreso.gob.do/recursos.htm',
    'https://www.consultoria.gov.do/',
    'https://poderjudicial.gob.do/sobre-nosotros/normativa-del-poder-judicial/',
)
KNOWN_LAWS = {'137-11': 'https://tribunalsitestorage.blob.core.windows.net/media/3561/ley_137-11.pdf'}

class Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.href = None; self.label = []; self.links = []
    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.href = dict(attrs).get('href'); self.label = []
    def handle_data(self, data):
        if self.href: self.label.append(data)
    def handle_endtag(self, tag):
        if tag == 'a' and self.href:
            self.links.append((self.href, ' '.join(self.label))); self.href = None


LAW_NUMBER = r"(\d+)(?:\s*[-–]\s*(\d{2,4})|\s+(?:de|del)\s+((?:19|20)\d{2}))"
LAW_REFERENCE = re.compile(r"\bley\s+(?:(?:num(?:ero)?\.?|no\.?)\s*)?" + LAW_NUMBER + r"(?![\d-])")

def law_numbers(text):
    return {f"{m[0]}-{(m[1] or m[2])[-2:]}" for m in LAW_REFERENCE.findall(fold_text(text))}

def candidate_links(html, base, number):
    parser = Links(); parser.feed(html)
    urls = []
    for href, label in parser.links:
        label = fold_text(label)
        if number not in law_numbers(label) or re.search(r'\b(proyecto|anteproyecto|iniciativa)\b', label): continue
        url = urljoin(base, href)
        if allowed_source(url) and urlsplit(url).path.lower().endswith('.pdf') and url not in urls:
            urls.append(url)
    return urls[:2]


async def discover(base, number):
    try:
        async with httpx.AsyncClient(timeout=6, follow_redirects=False, trust_env=False) as client:
            async with client.stream('GET', base) as response:
                if response.status_code != 200: return []
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > 1024 * 1024: return []
                    data.extend(chunk)
        return candidate_links(data.decode('utf-8', errors='replace'), base, number)
    except (httpx.HTTPError, ValueError):
        return []


def extract_law(data, url, number, article, *, pages=None):
    if not allowed_source(url): return []
    pages = extract_pages(data) if pages is None else pages
    preamble = fold_text(' '.join(p['text'] for p in pages[:2]))
    if re.search(r'\b(?:anteproyecto|proyecto)\s+de\s+ley\b', preamble): return []
    located = locate_instrument_article(pages, 'ley', number, article)
    candidates = located.get('candidates', [])
    if located.get('status') != 'ARTICLE_CANDIDATE' or len(candidates) != 1: return []
    c = candidates[0]
    if c.get('truncated') or not c.get('following_article_detected') or not 1 <= len(c['text']) <= 4000: return []
    digest = hashlib.sha256(data).hexdigest()
    return [{'id': f'PUBLIC-LAW-{number}-{article}-{digest[:16]}', 'title': f'Ley {number}', 'article': article,
             'text': c['text'], 'source_url': url, 'start_page': c['start_page'], 'end_page': c['end_page'],
             'sha256': digest, 'verified': False, 'reference_kind': 'PUBLIC_DOCUMENT_EXTRACT',
             'public_bytes_matched': False, 'vigency_verified': False,
             'notice': 'Texto de edición institucional candidata; identidad jurídica, promulgación, fidelidad y vigencia pendientes de cotejo.'}]


# Rank complete, scoped article candidates using query terms, not arbitrary page snippets.
STOP_WORDS = set('ley articulo articulos explica analiza conforme dominicano dominicana derecho proceso cuales sobre entre para como cuando donde sus los las del una uno que por con sin esta este son aplicables criterios jurisprudenciales fuente fuentes oficial oficiales'.split())

def extract_thematic_law(data, url, number, query, articles):
    pages = extract_pages(data)
    if articles:
        return [item for article in articles[:3] for item in extract_law(data, url, number, article, pages=pages)]
    if identify_instrument(pages, 'ley', number).get('status') != 'INSTRUMENT_CANDIDATE':
        return []
    terms = set(re.findall(r'[a-z]{4,}', fold_text(query))) - STOP_WORDS
    if not terms:
        return []
    # Bound CPU work; only headings on pages with relevant terms are candidates.
    ranked = []
    for page in pages:
        text = page['text']
        headings = list(ARTICLE_HEADER.finditer(text))
        for i, heading in enumerate(headings):
            body = fold_text(text[heading.end():headings[i+1].start() if i+1 < len(headings) else len(text)])
            score = len(terms & set(re.findall(r'[a-z]{4,}', body)))
            if score:
                ranked.append((-score, page['page'], heading.group(1)))
    candidates = list(dict.fromkeys(a for _, _, a in sorted(ranked)))[:12]
    items = []
    for article in candidates:
        items.extend(extract_law(data, url, number, article, pages=pages))
        if len(items) >= 3:
            break
    return items[:3]


async def recover_numbered_law(query):
    folded = fold_text(query)
    laws = law_numbers(folded)
    articles = list(dict.fromkeys(re.findall(r'\bart(?:iculo)?\.?\s+(\d+(?:-[a-z0-9]+)?)\b', folded)))
    if len(laws) != 1 or re.search(r'\b(proyecto|anteproyecto|decreto|resolucion|codigo|constitucion)\b', folded): return []
    number = next(iter(laws))
    urls = [KNOWN_LAWS[number]] if number in KNOWN_LAWS else []
    if not urls:
        groups = await asyncio.gather(*(discover(base, number) for base in CATALOGS))
        urls = list(dict.fromkeys(url for group in groups for url in group))[:2]
    for url in urls:
        try:
            recovered = await recover_document(url)
            if recovered.get('status') == 'DOCUMENT_RECOVERED':
                items = await asyncio.to_thread(extract_thematic_law, recovered['content'], url, number, query, articles)
                if items: return items
        except Exception:
            continue
    return []
