import json,re,collections,statistics,random
from pathlib import Path
from .common import jsonl,append_jsonl

def normalize(v):
    if isinstance(v,(dict,list)):return json.dumps(v,ensure_ascii=False,sort_keys=True)
    return ' '.join(str(v).casefold().strip().split())
def tokens(v):return re.findall(r'\w+',normalize(v),flags=re.UNICODE)
def metrics(pred,gold):
    if gold is None or pred is None:return {'em':None,'f1':None}
    a=tokens(pred);b=tokens(gold)
    ca=collections.Counter(a);cb=collections.Counter(b);shared=sum((ca&cb).values())
    f1=2*shared/(len(a)+len(b)) if a or b else 1.0
    return {'em':int(normalize(pred)==normalize(gold)),'f1':f1}
def evaluate(path,out):
    with Path(out).open('w',encoding='utf-8') as f:
        for row in jsonl(path):
            parsed=row.get('parsed') or {};m=metrics(parsed.get('answer'),row.get('reference'))
            item={k:row.get(k) for k in ('question_id','model','condition','repeat','status','purpose','subtype','domain','structure_category','usage','elapsed_seconds')}
            item.update({'syntax_valid':bool(parsed.get('valid')),'em':m['em'],'f1':m['f1']})
            f.write(json.dumps(item,ensure_ascii=False)+'\n')
def summarize(path,out):
    groups=collections.defaultdict(list)
    for row in jsonl(path):groups[(row['model'],row['condition'])].append(row)
    result=[]
    for (model,condition),rows in sorted(groups.items()):
        em=[r['em'] for r in rows if r['em'] is not None]
        result.append({'model':model,'condition':condition,'n':len(rows),'n_scored':len(em),'em_mean':statistics.mean(em) if em else None,'syntax_rate':statistics.mean(int(r['syntax_valid']) for r in rows),'mean_tokens':statistics.mean((r.get('usage') or {}).get('total_tokens',0) for r in rows)})
    Path(out).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');return result

def paired(path,out):
    by=collections.defaultdict(dict)
    for r in jsonl(path):
        if r['em'] is not None:by[(r['question_id'],r['model'],r['repeat'])][r['condition']]=r['em']
    groups=collections.defaultdict(list)
    for (qid,model,rep),v in by.items():
        if 'T' in v and 'T+S' in v:groups[model].append((v['T'],v['T+S']))
    result=[]
    for model,pairs in groups.items():
        n=len(pairs);gain=sum(b-a for a,b in pairs)/n
        rng=random.Random(42);samples=[sum(pairs[i][1]-pairs[i][0] for i in (rng.randrange(n) for _ in range(n)))/n for _ in range(2000)]
        samples.sort();result.append({'model':model,'n_pairs':n,'delta_em':gain,'bootstrap_95_ci':[samples[49],samples[1949]],'T_wrong_S_right':sum(a==0 and b==1 for a,b in pairs),'T_right_S_wrong':sum(a==1 and b==0 for a,b in pairs)})
    Path(out).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');return result
