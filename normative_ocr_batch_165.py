"""Offline, resumable OCR of an original PDF; no database writes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from normative_engine_165 import extract_pages, MAX_BYTES
from normative_ocr_165 import recover_scanned_pages


def process(data, checkpoint, batch=5):
    original = extract_pages(data)
    sha = hashlib.sha256(data).hexdigest()
    checkpoint = Path(checkpoint)
    state = json.loads(checkpoint.read_text(encoding='utf-8')) if checkpoint.exists() else {'sha256': sha, 'pages': {}}
    if state['sha256'] != sha:
        raise ValueError('Checkpoint belongs to another PDF')
    pages = state['pages']
    def save():
        tmp = checkpoint.with_suffix('.tmp')
        tmp.write_text(json.dumps(state, ensure_ascii=False), encoding='utf-8')
        tmp.replace(checkpoint)
    for p in original:
        if p['text'].strip():
            pages[str(p['page'])] = dict(p, extraction_method='DIRECT_TEXT')
    for p in [p for p in original if str(p['page']) not in pages][:batch]:
        result = recover_scanned_pages(data, [p], timeout=45)
        if result['status'] != 'OCR_COMPLETED':
            raise RuntimeError(f"Page {p['page']}: {result['status']}")
        pages[str(p['page'])] = result['pages'][0]
        save()
    save()
    return {'sha256': sha, 'processed': len(pages), 'total': len(original), 'complete': len(pages)==len(original), 'review_required': True}


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('pdf',type=Path)
    p.add_argument('checkpoint',type=Path)
    p.add_argument('--batch',type=int,default=5,choices=range(1,61))
    args=p.parse_args()
    os.environ['OMP_THREAD_LIMIT']='1'
    with args.pdf.open('rb') as f:
        data=f.read(MAX_BYTES+1)
    print(json.dumps(process(data,args.checkpoint,args.batch)))
