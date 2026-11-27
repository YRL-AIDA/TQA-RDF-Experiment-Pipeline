"""Prepare one immutable Git revision. Never expose reference records to tools."""
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from openpyxl import load_workbook
from rdflib import Graph
import requests

from .common import digest
from .manifest import normalize_structure, table_id

REPO = 'https://github.com/YRL-AIDA/GUTS-Agent-Framework.git'
REALHITBENCH = 'https://huggingface.co/datasets/spzy/RealHiTBench'
RES = Path(__file__).with_name('resources')

def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()

def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf8')

def lines(path, rows):
    with path.open('w', encoding='utf8') as f:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False), file=f)

def source_path(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f'Path outside the dataset: {name}')
    return path

def index(root, directory, suffix):
    folder = source_path(root, directory)
    if not folder.is_dir():
        raise ValueError(f'Missing directory: {directory}')
    files = {}
    for p in sorted(folder.rglob('*' + suffix)):
        if '_swap' in p.stem.lower() or p.name.startswith('~$'):
            continue
        key = table_id(p.name)
        if not key or key in files or not p.resolve().is_relative_to(folder):
            raise ValueError(f'Unexpected or duplicate table: {p}')
        files[key] = p
    return files

def build(root, dest, xlsx_dir, ttl_dir, qa_path, seed, test_size):
    xlsx = index(root, xlsx_dir, '.xlsx')
    ttl = index(root, ttl_dir, '.ttl')
    known = set((RES / 'annotated_blobs.txt').read_text().split())
    annotated, invalid = [], {}
    tables = {}
    for key in sorted(xlsx.keys() & ttl.keys()):
        p = xlsx[key]
        blob = hashlib.sha1(b'blob ' + str(p.stat().st_size).encode() + b'\0' + p.read_bytes()).hexdigest()
        if blob in known:
            annotated.append(key)
        try:
            book = load_workbook(p, read_only=True)
            book.close()
            if not len(Graph().parse(ttl[key], format='turtle')):
                raise ValueError('Empty RDF graph')
        except Exception as exc:
            invalid[key] = str(exc)
            continue
        tables[key] = {'table_id': key, 'xlsx': f'xlsx/{key}.xlsx', 'ttl': f'ttl/{key}.ttl',
                       'xlsx_sha256': digest(p), 'ttl_sha256': digest(ttl[key])}
    qa_file = source_path(root, qa_path)
    questions = json.loads(qa_file.read_text(encoding='utf-8-sig'))['queries']
    groups = defaultdict(list)
    skipped = defaultdict(list)
    seen = set()
    for q in questions:
        qid = str(q['id'])
        if qid in seen:
            raise ValueError(f'Duplicate question ID {qid}')
        seen.add(qid)
        name = q['FileName']
        key = table_id(name)
        if not key or key not in tables:
            skipped['outside_paired_tables'].append(qid)
            continue
        question = q['Question'].strip()
        if not question:
            skipped['empty_question'].append(qid)
            continue
        groups[key, ' '.join(question.casefold().split())].append(q)
    rows = []
    for (key, _), group in groups.items():
        def reference(q):
            for field in ('ProcessedAnswer', 'FinalAnswer'):
                val = q.get(field)
                if val is not None and str(val).strip():
                    return val.strip() if isinstance(val, str) else val
        golds = {json.dumps(reference(q), sort_keys=True) for q in group if reference(q) is not None}
        if len(golds) > 1:
            skipped['conflicting_references'].extend(str(q['id']) for q in group)
            continue
        q = next((q for q in group if reference(q) is not None), group[0])
        skipped['duplicate'].extend(str(v['id']) for v in group if v is not q)
        rows.append(dict(question_id=str(q['id']), question=q['Question'].strip(),
                         reference=reference(q), purpose=q['QuestionType'], subtype=q.get('SubQType'),
                         structure_category=normalize_structure(q.get('CompStrucCata')),
                         domain=key.split('-table')[0], tables=[tables[key]]))
    ids = sorted({r['tables'][0]['table_id'] for r in rows})
    sample = set(random.Random(seed).sample(ids, min(test_size, len(ids))))
    test_rows = [r for r in rows if r['tables'][0]['table_id'] in sample]
    ready = bool(rows) and not (annotated or invalid or xlsx.keys() ^ ttl.keys())
    report = dict(ready=ready, xlsx=len(xlsx), ttl=len(ttl), questions_read=len(questions),
                  questions_after_filter=len(rows), with_reference=sum(r['reference'] is not None for r in rows),
                  tables_with_questions=len(ids), tables_without_questions=sorted(tables.keys()-set(ids)),
                  xlsx_without_ttl=sorted(xlsx.keys()-ttl.keys()), ttl_without_xlsx=sorted(ttl.keys()-xlsx.keys()),
                  known_annotated_xlsx=annotated, invalid_files=invalid, excluded_ids=skipped,
                  excluded_counts={k:len(v) for k,v in skipped.items()}, test_tables=sorted(sample),
                  test_questions=len(test_rows), categories=dict(Counter(r['purpose'] for r in rows)),
                  questions_sha256=digest(qa_file))
    if ready:
        for folder, source, suffix in [('xlsx', xlsx, '.xlsx'), ('ttl', ttl, '.ttl')]:
            (dest / folder).mkdir()
            for key in tables:
                shutil.copyfile(source[key], dest / folder / (key + suffix))
        lines(dest/'full.jsonl', rows)
        lines(dest/'test.jsonl', test_rows)
    return report

def download_realhitbench_workbooks(folder, revision, table_ids):
    folder.mkdir()

    def download(key):
        response = requests.get(f'{REALHITBENCH}/resolve/{revision}/tables/{key}.xlsx', timeout=60)
        if response.status_code == 404:
            return  # The audit reports the missing workbook against its TTL.
        response.raise_for_status()
        (folder / f'{key}.xlsx').write_bytes(response.content)

    with ThreadPoolExecutor(max_workers=8) as pool:
        for _ in pool.map(download, sorted(table_ids)):
            pass


def prepare(args):
    workbook_revision = getattr(args, 'realhitbench_ref', None)
    if workbook_revision and not re.fullmatch(r'[0-9a-f]{40}', workbook_revision):
        raise SystemExit('--realhitbench-ref requires a full 40-character commit SHA.')
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        root = Path(tmp)/'repo'
        root.mkdir()
        git(root, 'init', '-q')
        git(root, 'fetch', '-q', '--depth=1', '--', args.repo, args.ref)
        git(root, 'checkout', '-q', '--detach', 'FETCH_HEAD')
        sha = git(root, 'rev-parse', 'HEAD')
        xlsx_dir = args.xlsx_dir
        if workbook_revision:
            xlsx_dir = '.realhitbench-xlsx'
            table_ids = index(root, args.ttl_dir, '.ttl')
            download_realhitbench_workbooks(root / xlsx_dir, workbook_revision, table_ids)
        dest = Path(tmp)/'snapshot'
        dest.mkdir()
        report = build(root, dest, xlsx_dir, args.ttl_dir, args.qa_path, args.seed, args.test_tables)
        report.update(repository=args.repo, commit=sha, xlsx_dir=xlsx_dir, ttl_dir=args.ttl_dir,
                      qa_path=args.qa_path, seed=args.seed, requested_test_tables=args.test_tables)
        if workbook_revision:
            report.update(xlsx_repository=REALHITBENCH, xlsx_commit=workbook_revision, xlsx_dir='tables')
        write(dest/'audit.json', report)
        fingerprint = digest(dest/'audit.json')[:16]
        target = out / f'{sha[:12]}-{fingerprint}'
        try:
            dest.rename(target)
        except OSError:
            if not (target/'audit.json').exists() or digest(target/'audit.json') != digest(dest/'audit.json'):
                raise
        print(target/'audit.json')
        if not report['ready']:
            raise SystemExit('Corpus blocked. See audit.json for missing, invalid or annotated files.')
        print(target/'test.jsonl', target/'full.jsonl', sep='\n')
