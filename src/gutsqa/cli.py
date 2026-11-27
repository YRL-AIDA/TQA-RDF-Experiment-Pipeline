import argparse,json
from pathlib import Path
from .sync_data import prepare, REPO
from .runner import run
from .evaluate import evaluate,summarize,paired

def main():
    parser=argparse.ArgumentParser(prog='gutsqa');sub=parser.add_subparsers(dest='cmd',required=True)
    a=sub.add_parser('sync-github')
    a.add_argument('--repo',default=REPO)
    a.add_argument('--ref',default='HEAD')
    a.add_argument('--xlsx-dir',default='data/xlsx')
    a.add_argument('--ttl-dir',default='data/ground_truth')
    a.add_argument('--qa-path',default='data/qa_pairs/QA_final.json')
    a.add_argument('--realhitbench-ref', help='Use XLSX from this pinned RealHiTBench dataset commit')
    a.add_argument('--out',default='outputs/corpora')
    a.add_argument('--test-tables',type=int,default=5)
    a.add_argument('--seed',type=int,default=42)
    a=sub.add_parser('run')
    source=a.add_mutually_exclusive_group(required=True)
    source.add_argument('--snapshot',type=Path)
    source.add_argument('--manifest')
    a.add_argument('--mode',choices=['test','full'],default='test')
    a.add_argument('--models',default='config/models.yaml')
    a.add_argument('--config')
    a.add_argument('--out')
    a.add_argument('--limit',type=int)
    a=sub.add_parser('evaluate');a.add_argument('--runs',default='outputs/runs.jsonl');a.add_argument('--out',default='outputs/scores.jsonl')
    a=sub.add_parser('summarize');a.add_argument('--scores',default='outputs/scores.jsonl');a.add_argument('--out',default='outputs/summary.json')
    a=sub.add_parser('paired');a.add_argument('--scores',default='outputs/scores.jsonl');a.add_argument('--out',default='outputs/paired.json')
    args=parser.parse_args()
    if args.cmd=='sync-github':
        if args.test_tables < 1: parser.error('--test-tables must be positive')
        prepare(args)
    elif args.cmd=='run':
        manifest=args.manifest or args.snapshot / (args.mode + '.jsonl')
        config=args.config or ('config/test.yaml' if args.mode=='test' else 'config/experiment.yaml')
        output=args.out or f'outputs/runs-{args.mode}.jsonl'
        if not Path(manifest).is_file(): parser.error(f'Missing prepared manifest: {manifest}')
        print('New trajectories:',run(manifest,args.models,config,output,args.limit))
    elif args.cmd=='evaluate':evaluate(args.runs,args.out)
    elif args.cmd=='summarize':print(json.dumps(summarize(args.scores,args.out),indent=2))
    elif args.cmd=='paired':print(json.dumps(paired(args.scores,args.out),indent=2))
if __name__=='__main__':main()
