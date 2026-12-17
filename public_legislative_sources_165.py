"""Bounded public legislative discovery; never sends the user's query to a site."""
import asyncio
import hashlib
import logging
import os
import json
import time
import tempfile
from pathlib import Path
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, parse_qs
import httpx
from normative_engine_165 import MAX_BYTES, allowed_source, recover_document, extract_pages, locate_instrument_article, ARTICLE_HEADER, identify_instrument, INSTRUMENT_HEADER, locate_article, separate_legislative_closure
from scj_query_strategy_165 import fold_text

CATALOGS = (
    'https://www.bibliotecadelcongreso.gob.do/recursos.htm',
    'https://www.consultoria.gov.do/',
    'https://poderjudicial.gob.do/sobre-nosotros/normativa-del-poder-judicial/',
    'https://tse.do/transparencia/base-legal-de-la-institucion/leyes-de-la-institucion/',
)
# Institutional gazette endpoint identified independently; runtime still checks PDF and boundaries.
GAZETTE_LAWS = {'834-78': 'https://www.consultoria.gov.do/api/document/3313564',
                '39-25': 'https://www.consultoria.gov.do/api/document/3403502'}
KNOWN_LAWS = {**GAZETTE_LAWS,
    '4-23': 'https://tse.do/wp-content/uploads/2023/06/Ley-No.-4-23-Orgnica-de-los-Actos-del-Estado-Civil-G.O.-1-64.pdf',
    '39-25': 'https://tse.do/wp-content/uploads/2023/06/Ley-num.-39-25-Organica-del-Tribunal-Superior-Electoral.pdf',
    '20-23': 'https://tse.do/wp-content/uploads/2023/06/Ley-nm.-20-23-Orgnica-del-Rgimen-Electoral.pdf',
    '137-11': 'https://tribunalsitestorage.blob.core.windows.net/media/3561/ley_137-11.pdf'}

ALTERNATE_LAWS = {
    "39-25": ("https://tse.do/wp-content/uploads/2025/11/Ley-Organica-TSE-NUM-39-25.pdf", GAZETTE_LAWS["39-25"]),
}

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

JCE_REGULATION = 'https://jce.gob.do/DesktopModules/Bring2mind/DMX/Download.aspx?Command=Core_Download&EntryId=31821&PortalId=1&TabId=190&language=es-ES'


# Only curated public URLs are eligible. No user query or private registry data
# is persisted. A dedicated operator-controlled directory enables reuse across
# processes; durable storage across deployments depends on the hosting volume.
def _cache_path(url):
    root = os.environ.get('ELCOHE_PUBLIC_PDF_CACHE_DIR')
    if not root or url not in {*KNOWN_LAWS.values(), *GAZETTE_LAWS.values(), JCE_REGULATION, *(u for urls in ALTERNATE_LAWS.values() for u in urls)} or not allowed_source(url):
        return None
    return Path(root) / (hashlib.sha256(url.encode()).hexdigest() + '.json')


def _read_cached_pdf(url, diagnostics=None):
    def report(status):
        if diagnostics is not None:
            diagnostics.append({"status": status})
        return None
    path = _cache_path(url)
    if path is None:
        return report("PUBLIC_CACHE_DISABLED_OR_INELIGIBLE")
    try:
        # One atomic envelope per curated URL; bounded reads and age.
        with path.open('rb') as stream:
            raw = stream.read(2 * MAX_BYTES + 4096)
        record = json.loads(raw)
        age = time.time() - record['retrieved_at']
        if record['url'] != url:
            return report('PUBLIC_CACHE_INVALID')
        if not 0 <= age <= 7 * 86400:
            return report('PUBLIC_CACHE_EXPIRED')
        data = bytes.fromhex(record['pdf'])
        if not data.startswith(b'%PDF-') or len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != record['sha256']:
            return report("PUBLIC_CACHE_INVALID")
        return data
    except FileNotFoundError:
        return report("PUBLIC_CACHE_MISS")
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return report("PUBLIC_CACHE_INVALID")


def _store_cached_pdf(url, data):
    path = _cache_path(url)
    if path is None or not data.startswith(b'%PDF-') or len(data) > MAX_BYTES:
        return
    tmp = None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            tmp = stream.name
            stream.write(json.dumps({'url': url, 'retrieved_at': time.time(), 'sha256': hashlib.sha256(data).hexdigest(), 'pdf': data.hex()}).encode())
        os.replace(tmp, path)
    except OSError:
        logging.getLogger(__name__).warning('public_pdf_cache_write_failed')
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def document_link(url):
    if not allowed_source(url):
        return False
    p = urlsplit(url)
    return p.path.lower().endswith('.pdf') or (
        p.hostname in {'jce.gob.do', 'www.jce.gob.do'}
        and p.path.lower() == '/desktopmodules/bring2mind/dmx/download.aspx'
        and parse_qs(p.query).get('Command') == ['Core_Download']
        and len(parse_qs(p.query).get('EntryId', [])) == 1
        and parse_qs(p.query)['EntryId'][0].isdigit())


def candidate_links(html, base, number):
    parser = Links(); parser.feed(html)
    urls = []
    for href, label in parser.links:
        label = fold_text(label)
        if number not in law_numbers(label) or re.search(r'\b(proyecto|anteproyecto|iniciativa|reglamento)\b', label): continue
        url = urljoin(base, href)
        if document_link(url) and url not in urls:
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


def _bounded_gazette_pages(pages, start, offset):
    """Do not attribute a subsequent instrument to the selected law."""
    scoped = []
    for i in range(start, len(pages)):
        text = pages[i]['text'][offset:] if i == start else pages[i]['text']
        boundary = INSTRUMENT_HEADER.search(text)
        scoped.append({**pages[i], 'text': text[:boundary.start()] if boundary else text})
        if boundary:
            break
    return scoped


def gazette_scope(pages, url, number):
    """Scope a curated gazette to a unique historical law heading, never the whole issue."""
    if url == GAZETTE_LAWS['39-25']:
        if number != '39-25': return []
        pattern = r'(?im)^[ \t]*ley[ \t]+n[úu]m\.?[ \t]*39[ \t]*[-–][ \t]*25[ \t]*$'
        starts = [(i, m) for i, p in enumerate(pages) for m in re.finditer(pattern, p['text'])]
        if len(starts) != 1: return []
        i, m = starts[0]
        return _bounded_gazette_pages(pages, i, m.end())
    if url in (KNOWN_LAWS['4-23'], KNOWN_LAWS['39-25'], *ALTERNATE_LAWS['39-25']):
        if url not in (KNOWN_LAWS.get(number), *ALTERNATE_LAWS.get(number, ())): return []
        if number == '39-25':
            # Accept a unique standalone promulgation heading, not a citation.
            pattern = r'(?im)^[ \t]*(?:ley[ \t]+(?:org[aá]nica[ \t]+)?)?(?:n[úu]m(?:ero)?\.?|no\.|n[°º])[ \t]*:?[ \t]*39[ \t]*[-–][ \t]*25[ \t]*[.]?(?:[ \t]*[,.:–—-]?[ \t]*org[aá]nica[ \t]+del[ \t]+tribunal[ \t]+superior[ \t]+electoral)?(?:[ \t]+EN[ \t]+NOMBRE[ \t]+DE[ \t]+LA[ \t]+REP[ÚU]BLICA)?[ \t]*$'
            starts = [(i,m) for i,p in enumerate(pages) for m in re.finditer(pattern,p['text'])]
            if not starts:
                # Institutional editions may wrap the full title across lines.
                title = r'(?im)^[ \t]*ley[ \t]+org[aá]nica[ \t]+del[ \t]+tribunal[ \t]+superior[ \t]+electoral[ \t]*[,.:–—-]?[ \t]*(?:\n[ \t]*)?(?:n[úu]m(?:ero)?\.?|no\.|n[°º])[ \t]*39[ \t]*[-–][ \t]*25[ \t]*[.]?[ \t]*$'
                starts = [(i,m) for i,p in enumerate(pages) for m in re.finditer(title,p['text'])]
            if len(starts) != 1: return []
            i,m = starts[0]
            if i == 0 and re.search(r"(?i)EN NOMBRE DE LA REP[ÚU]BLICA", m.group()):
                return None  # standalone congressional edition; use instrument locator
            return _bounded_gazette_pages(pages, i, m.end())
        # The official edition starts with a gazette index. Scope to the
        # actual promulgated law, not the index or its cited instruments.
        starts = [i for i, p in enumerate(pages) if re.search(r'(?im)^[ \t]*(?:ley[ \t]+)?n(?:[úu]m(?:ero)?\.?|o\.)[ \t]*:?[ \t]*4[ \t]*[-–][ \t]*23[ \t]*[.]?[ \t]*$', p['text'])]
        if len(starts) != 1: return []
        return pages[starts[0]:]
    if url not in GAZETTE_LAWS.values():
        return None
    if GAZETTE_LAWS.get(number) != url:
        return []
    bare = number.split('-')[0]
    matches = [(i, m) for i, p in enumerate(pages)
               for m in INSTRUMENT_HEADER.finditer(p['text'])
               if fold_text(m.group(1)) == 'ley' and re.sub(r'\s+', '', m.group(2)).replace('–', '-') in {bare, number, bare + '-19' + number.split('-')[1]}]
    if len(matches) != 1:
        return []
    start, heading = matches[0]
    return _bounded_gazette_pages(pages, start, heading.end())


def extract_law(data, url, number, article, *, pages=None):
    if not allowed_source(url): return []
    pages = extract_pages(data) if pages is None else pages
    preamble = fold_text(' '.join(p['text'] for p in pages[:2]))
    if re.search(r'\b(?:anteproyecto|proyecto)\s+de\s+ley\b', preamble): return []
    scoped = gazette_scope(pages, url, number)
    closure = separate_legislative_closure(scoped if scoped is not None else pages)
    if scoped is not None:
        scoped = closure['body_pages']
    else:
        pages = closure['body_pages']
    located = (locate_article(scoped, article, instrument_number=number) if scoped is not None
               else locate_instrument_article(pages, 'ley', number, article))
    candidates = located.get('candidates', [])
    if located.get('status') != 'ARTICLE_CANDIDATE' or len(candidates) != 1: return []
    c = candidates[0]
    if c.get('truncated') or (not c.get('following_article_detected') and not closure['closure_candidate_detected']) or not 1 <= len(c['text']) <= 12000: return []
    digest = hashlib.sha256(data).hexdigest()
    return [{'id': f'PUBLIC-LAW-{number}-{article}-{digest[:16]}', 'title': f'Ley {number}', 'instrument_type': 'ley', 'instrument_number': number, 'article': article,
             'text': c['text'], 'source_url': url, 'start_page': c['start_page'], 'end_page': c['end_page'],
             'sha256': digest, 'verified': False, 'reference_kind': 'PUBLIC_DOCUMENT_EXTRACT',
             'public_bytes_matched': False, 'vigency_verified': False,
             'notice': 'Texto de edición institucional candidata; identidad jurídica, promulgación, fidelidad y vigencia pendientes de cotejo.'}]


# Rank complete, scoped article candidates using query terms, not arbitrary page snippets.
STOP_WORDS = set('ley articulo articulos explica analiza conforme dominicano dominicana derecho proceso cuales sobre entre para como cuando donde sus los las del una uno que por con sin esta este son aplicables criterios jurisprudenciales fuente fuentes oficial oficiales'.split())

def extract_thematic_law(data, url, number, query, articles, *, pages=None):
    pages = extract_pages(data) if pages is None else pages
    if articles:
        return [item for article in articles[:8] for item in extract_law(data, url, number, article, pages=pages)]
    scoped = gazette_scope(pages, url, number)
    if scoped is not None:
        if not scoped: return []
    elif identify_instrument(pages, 'ley', number).get('status') != 'INSTRUMENT_CANDIDATE':
        return []
    terms = set(re.findall(r'[a-z]{4,}', fold_text(query))) - STOP_WORDS
    if not terms:
        return []
    # Bound CPU work; only headings on pages with relevant terms are candidates.
    ranked = []
    for page in (scoped if scoped is not None else pages):
        text = page['text']
        headings = list(ARTICLE_HEADER.finditer(text))
        for i, heading in enumerate(headings):
            body = fold_text(text[heading.end():headings[i+1].start() if i+1 < len(headings) else len(text)])
            score = len(terms & set(re.findall(r'[a-z]{4,}', body)))
            if score:
                ranked.append((-score, page['page'], heading.group(1)))
    candidates = list(dict.fromkeys(a for _, _, a in sorted(ranked)))[:12]
    # Prefer provisions on registry remedies when both the subject and remedy
    # are explicit. This is retrieval guidance, not a competence conclusion.
    if number == '4-23' and civil_registry_remedy(query):
        candidates = list(dict.fromkeys(['107', '108', '191', '192', '193', '194'] + candidates))[:12]
    items = []
    for article in candidates:
        items.extend(extract_law(data, url, number, article, pages=pages))
        if len(items) >= 8:
            break
    return items[:8]


def civil_registry_remedy(query):
    folded = fold_text(query)
    return bool(re.search(r'\b(?:act[ao]s? (?:de nacimiento|del estado civil)|registro (?:del estado civil|civil|de nacimiento)|partidas? de nacimiento)\b', folded) and re.search(r'\b(?:restablec\w*|habilit\w*|anul\w*|rectific\w*|cancel\w*|correcci\w*)\b', folded))


def is_jce_regulation_reference(query):
    folded = fold_text(query)

    if re.search(r'\b(?:proyecto|anteproyecto|codigo|constitucion|decreto|resolucion)\b', folded):
        return False

    pattern = (
        r'\breglamento\s+(?:de\s+aplicacion\s+)?'
        r'(?:de\s+la\s+)?ley\s+'
        r'(?:organica\s+de\s+los\s+actos\s+del\s+estado\s+civil\b'
        r'|(?:num(?:ero)?\.?\s*|no\.?\s*)?4-23\b)'
    )

    if len(list(re.finditer(pattern, folded))) != 1:
        return False

    numbers = law_numbers(folded)

    if numbers and numbers != {'4-23'}:
        return False

    if len(list(LAW_REFERENCE.finditer(folded))) > 1:
        return False

    if len(re.findall(r'\breglamento\b', folded)) != 1:
        return False

    return True


async def recover_numbered_law(query, diagnostics=None):
    diagnostics = diagnostics if diagnostics is not None else []
    folded = fold_text(query)
    laws = law_numbers(folded)
    from normative_registry_165 import MULTI_ARTICLE_PATTERN
    articles = list(dict.fromkeys(a.upper() for m in MULTI_ARTICLE_PATTERN.finditer(folded)
                                  for a in re.findall(r'\d+(?:-[a-z0-9]+)?', m.group(1))))
    if is_jce_regulation_reference(query):
        return await recover_jce_regulation(
            query, articles, diagnostics
        )
    if not laws and re.search(r'\b(?:act[ao]s? (?:de nacimiento|del estado civil)|registro (?:del estado civil|civil|de nacimiento)|partidas? de nacimiento)\b', folded):
        laws = {'4-23', '39-25'}
    if not laws or len(laws) > 3 or re.search(r'\b(proyecto|anteproyecto)\b', folded): return []
    # Explicit article associations across instruments are ambiguous: fail closed.
    if re.search(r'\breglamento\b', folded):
        diagnostics.append({'status': 'REGULATION_REVIEW_REQUIRED', 'source_url': JCE_REGULATION})
        return []
    if articles and len(laws) > 1:
        from normative_registry_165 import parse_multiple_normative_references
        parsed = parse_multiple_normative_references(query)
        groups = {}
        for ref in parsed['references']:
            number = ref['instrument_number']
            matches = [n for n in laws if n == number or n.split('-')[0] == number]
            if ref['instrument_type'] != 'ley' or len(matches) != 1:
                groups = {}; break
            groups.setdefault(matches[0], []).append(ref['article'])
        if parsed['status'] != 'EXPLICIT_REFERENCES_PARSED' or set(groups) != laws or len(parsed['references']) > 8:
            diagnostics.append({'status': 'AMBIGUOUS_OR_UNSUPPORTED_ARTICLE_ASSOCIATION'})
            return []
        results = await asyncio.gather(*(recover_single_law(query, n, a, diagnostics) for n, a in groups.items()))
        return [item for group in results for item in group][:8]
    if articles and re.search(r'\b(decreto|resolucion|codigo|constitucion)\b', folded):
        diagnostics.append({'status': 'AMBIGUOUS_OR_UNSUPPORTED_ARTICLE_ASSOCIATION'})
        return []
    if len(laws) > 1:
        groups = await asyncio.gather(*(recover_single_law(query, n, [], diagnostics) for n in sorted(laws)))
        return [item for row in zip(*[g + [None]*(8-len(g)) for g in groups]) for item in row if item is not None][:8]
    return await recover_single_law(query, next(iter(laws)), articles, diagnostics)


async def recover_single_law(query, number, articles, diagnostics):
    urls = ([KNOWN_LAWS[number]] if number in KNOWN_LAWS else []) + list(ALTERNATE_LAWS.get(number, ()))
    async def discover_urls():
        groups = await asyncio.gather(*(discover(base, number) for base in CATALOGS))
        return list(dict.fromkeys(url for group in groups for url in group))[:2]
    if not urls:
        urls = await discover_urls()
    if not urls:
        diagnostics.append({'law': number, 'status': 'NO_CATALOG_CANDIDATES'})
    attempted = set()
    async def recover_urls(candidates):
        for url in candidates:
            if url in attempted: continue
            attempted.add(url)
            try:
                from public_normative_archive_165 import read_archive, read_ocr
                archived = await asyncio.to_thread(read_archive, url, diagnostics)
                if archived is not None:
                    items = await asyncio.to_thread(extract_thematic_law, archived, url, number, query, articles)
                    if not items:
                        ocr = await asyncio.to_thread(read_ocr, url, archived, diagnostics)
                        if ocr is not None:
                            items = await asyncio.to_thread(extract_archived_ocr_law, archived, url, number, query, articles, ocr)
                    if items:
                        diagnostics.append({'law': number, 'status': 'ARCHIVED_ARTICLE_CANDIDATES', 'count': len(items)})
                        return items
                cached = await asyncio.to_thread(_read_cached_pdf, url, diagnostics)
                if cached is not None:
                    items = await asyncio.to_thread(extract_thematic_law, cached, url, number, query, articles)
                    if items:
                        diagnostics.append({'law': number, 'status': 'PUBLIC_CACHE_HIT', 'count': len(items)})
                        return items
                recovered = await recover_document(url, allow_institutional_redirects=True)
                if recovered.get('status') == 'DOCUMENT_RECOVERED':
                    items = await asyncio.to_thread(extract_thematic_law, recovered['content'], url, number, query, articles)
                    if items:
                        await asyncio.to_thread(_store_cached_pdf, url, recovered['content'])
                        diagnostics.append({'law': number, 'status': 'ARTICLE_CANDIDATES', 'count': len(items), 'retrieval': 'INSTITUTIONAL_DOWNLOAD'})
                        return items
                    diagnostics.append({'law': number, 'status': 'NO_DELIMITED_ARTICLES'})
                else:
                    diagnostics.append({'law': number, 'status': recovered.get('status', 'RECOVERY_FAILED'),
                                        **{k: recovered[k] for k in ('http_status', 'error_type', 'redirect_count') if k in recovered}})
            except Exception as exc:
                diagnostics.append({'law': number, 'status': 'EXTRACTION_OR_RECOVERY_ERROR', 'error_type': type(exc).__name__})
                logging.getLogger(__name__).warning('public_law_recovery_failed law=%s type=%s', number, type(exc).__name__)
                continue
        return []
    items = await recover_urls(urls)
    if not items and number in KNOWN_LAWS:
        items = await recover_urls(await discover_urls())
    return items


def extract_regulation_articles(data, articles, *, pages=None, query=''):
    pages = extract_pages(data) if pages is None else pages
    preamble = fold_text(' '.join(p['text'] for p in pages[:4]))
    if not re.search(r'reglamento\s+de\s+aplicacion', preamble) or '4-23' not in law_numbers(preamble) or re.search(r'\b(?:anteproyecto|proyecto)\b', preamble):
        return []
    targets = list(articles)

    if not targets and query:
        terms = set(re.findall(
            r'[a-z]{4,}', fold_text(query)
        )) - STOP_WORDS - {
            'reglamento', 'aplicacion', 'organica',
            'actos', 'estado', 'civil'
        }

        ranked = []

        for page in pages:
            text = page['text']
            headings = list(ARTICLE_HEADER.finditer(text))

            for i, heading in enumerate(headings):
                end = (
                    headings[i+1].start()
                    if i+1 < len(headings)
                    else len(text)
                )

                body = fold_text(text[heading.end():end])
                words = set(re.findall(r'[a-z]{4,}', body))
                score = len(terms & words)

                if score:
                    ranked.append((
                        -score, page['page'], heading.group(1)
                    ))

        targets = list(dict.fromkeys(
            article for _, _, article in sorted(ranked)
        ))[:8]
    digest = hashlib.sha256(data).hexdigest()
    items = []
    for article in targets[:8]:
        result = locate_article(pages, article)
        candidates = result.get('candidates', [])
        if result.get('status') != 'ARTICLE_CANDIDATE' or len(candidates) != 1:
            continue
        c = candidates[0]
        if c.get('truncated') or not c.get('following_article_detected') or not 1 <= len(c['text']) <= 4000:
            continue
        items.append({'id': f'PUBLIC-REGULATION-4-23-{article}-{digest[:16]}', 'title': 'Reglamento de aplicación de la Ley 4-23', 'instrument_type': 'reglamento', 'instrument_number': '4-23', 'article': article, 'text': c['text'], 'source_url': JCE_REGULATION, 'start_page': c['start_page'], 'end_page': c['end_page'], 'sha256': digest, 'verified': False, 'reference_kind': 'PUBLIC_DOCUMENT_EXTRACT', 'public_bytes_matched': False, 'vigency_verified': False, 'notice': 'Reglamento candidato; fidelidad, vigencia y aplicabilidad pendientes de cotejo.'})
    return items


async def recover_jce_regulation(query, articles, diagnostics):
    from public_normative_archive_165 import recover_archived_articles
    def extract(data, *, pages=None):
        return extract_regulation_articles(data, articles, pages=pages, query=query)
    archive_start = len(diagnostics)
    items = await recover_archived_articles(JCE_REGULATION, extract, diagnostics)
    if items:
        return items
    if any(
        d.get('status') == 'PUBLIC_ARCHIVE_HIT'
        for d in diagnostics[archive_start:]
    ):
        diagnostics.append({
            'instrument': 'REGULATION_4-23',
            'status': 'ARCHIVED_NO_DELIMITED_ARTICLES'
        })
        return []
    cached = await asyncio.to_thread(_read_cached_pdf, JCE_REGULATION, diagnostics)
    if cached is not None:
        items = await asyncio.to_thread(extract, cached)
        if items:
            diagnostics.append({'instrument': 'REGULATION_4-23', 'status': 'PUBLIC_CACHE_HIT', 'count': len(items)})
            return items
    # Two bounded attempts within the enclosing 25-second recovery budget.
    for attempt in range(2):
        try:
            recovered = await asyncio.wait_for(recover_document(JCE_REGULATION, allow_institutional_redirects=True), 9)
        except asyncio.TimeoutError:
            recovered = {'status': 'SOURCE_ACCESS_FAILED', 'error_type': 'TimeoutError'}
        transient = recovered.get('status') == 'SOURCE_ACCESS_FAILED' and (recovered.get('error_type') in {'TimeoutError', 'ReadTimeout', 'ConnectTimeout', 'ConnectError', 'ReadError'} or recovered.get('http_status') in {429, 502, 503, 504})
        if not transient or attempt == 1:
            break
        diagnostics.append({'instrument': 'REGULATION_4-23', 'status': 'TRANSIENT_RETRY'})
    if recovered.get('status') != 'DOCUMENT_RECOVERED':
        diagnostics.append({'instrument': 'REGULATION_4-23', 'status': recovered.get('status', 'RECOVERY_FAILED')})
        return []
    items = await asyncio.to_thread(extract, recovered['content'])
    if items:
        await asyncio.to_thread(_store_cached_pdf, JCE_REGULATION, recovered['content'])
    diagnostics.append({'instrument': 'REGULATION_4-23', 'status': 'ARTICLE_CANDIDATES' if items else 'NO_DELIMITED_ARTICLES', 'count': len(items), 'retrieval': 'INSTITUTIONAL_DOWNLOAD'})
    return items


def extract_archived_ocr_law(data, url, number, query, articles, pages):
    # Normalize only an OCR heading abbreviation; preserve article body text.
    normalized = [dict(p, text=re.sub(r'(?im)^([ \t]*ley[ \t]+)n[úu]n\.(?=[ \t]+\d)', r'\g<1>núm.', p['text'])) for p in pages]
    items = extract_thematic_law(data, url, number, query, articles, pages=normalized)
    for item in items:
        item.update(extraction_method='OCR_OPERATOR_SUPPLIED', review_required=True, official_source_verified=False, article_verified=False, public_bytes_matched=False, vigency_verified=False)
        item['notice'] = 'OCR aportado por operador; PDF asociado a URL candidata, procedencia institucional y fidelidad pendientes de cotejo.'
    return items
