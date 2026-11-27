import hashlib,json,time,traceback
from pathlib import Path
from .client import ChatClient
from .tools import Tools,TOOL_SPEC,PYTHON_SPEC
from .common import append_jsonl,jsonl,safe_id

RES = Path(__file__).with_name('resources')
SYSTEM = (RES/'system.txt').read_text(encoding='utf8').strip()
QUESTION = (RES/'question.txt').read_text(encoding='utf8').strip()

def parse_answer(text):
    if not text:return {'valid':False,'answer':None,'raw':text}
    try:
        obj=json.loads(text)
        return {'valid':isinstance(obj,dict) and 'answer' in obj,'answer':obj.get('answer') if isinstance(obj,dict) else None,'raw':text}
    except Exception:return {'valid':False,'answer':None,'raw':text}

def execute(row,condition,model,cfg,log_path,repeat):
    start=time.monotonic();tools=Tools(row,condition,cfg['max_cells_per_call'],cfg['max_ttl_chars']);client=ChatClient(model)
    allowed=', '.join(x['table_id'] for x in row['tables'])
    messages=[{'role':'system','content':SYSTEM},{'role':'user','content':QUESTION.format(table_id=allowed,question=row['question'])}]
    events=[];status='max_steps';answer=None;usage={'prompt_tokens':0,'completion_tokens':0,'total_tokens':0}
    for step in range(cfg['max_steps']):
        if time.monotonic()-start>cfg['max_seconds_per_trajectory']:status='timeout';break
        try:
            result=client.chat(messages,(TOOL_SPEC if condition=='T+S' else TOOL_SPEC[:2])+[PYTHON_SPEC],cfg['seed']+repeat)
            choice=result['choices'][0];msg=choice['message'];u=result.get('usage') or {}
            for k in usage:usage[k]+=u.get(k,0) or 0
            events.append({'type':'response','step':step,'message':msg,'usage':u,'finish_reason':choice.get('finish_reason')})
            messages.append(msg)
            calls=msg.get('tool_calls') or []
            if not calls:
                answer=parse_answer(msg.get('content'));status='complete';break
            for call in calls:
                try:args=json.loads(call['function']['arguments'])
                except Exception:args={}
                name=call['function']['name'];out=tools.call(name,args)
                payload=json.dumps(out,ensure_ascii=False,default=str)
                if len(payload)>cfg['max_tool_output_chars']:payload=json.dumps({'error':'tool output too large; request smaller range'})
                messages.append({'role':'tool','tool_call_id':call['id'],'content':payload})
                events.append({'type':'tool','step':step,'name':name,'arguments':args,'output':payload})
        except Exception as e:
            status='error';events.append({'type':'error','detail':str(e),'traceback':traceback.format_exc()});break
    return {'question_id':row['question_id'],'model':model['name'],'condition':condition,'repeat':repeat,'status':status,'parsed':answer,'usage':usage,'elapsed_seconds':round(time.monotonic()-start,3),'events':events,'tables':row['tables'],'reference':row.get('reference'),'purpose':row.get('purpose'),'subtype':row.get('subtype'),'domain':row.get('domain'),'structure_category':row.get('structure_category')}

def run(manifest,models,cfg,out,limit=None):
    import yaml
    models=[m for m in yaml.safe_load(Path(models).read_text(encoding='utf-8'))['models'] if m.get('enabled')]
    if not models:raise ValueError('No enabled models; edit config/models.yaml')
    cfg=yaml.safe_load(Path(cfg).read_text(encoding='utf-8'))
    from .common import digest
    stamp=hashlib.sha256(json.dumps([digest(manifest),models,cfg,SYSTEM,QUESTION,TOOL_SPEC,PYTHON_SPEC],sort_keys=True).encode()).hexdigest()
    output=Path(out);output.parent.mkdir(parents=True,exist_ok=True)
    done=set()
    if output.exists():
        for x in jsonl(output):
            if x.get('experiment_id') != stamp: raise ValueError('Different dataset, models or settings. Choose another --out.')
            done.add((x['question_id'],x['model'],x['condition'],x['repeat']))
    count=0
    for row in jsonl(manifest):
        for item in row['tables']:
            for field in ('xlsx','ttl'):
                item[field]=str((Path(manifest).resolve().parent/item[field]).resolve())
        for model in models:
            for repeat in range(cfg['repeats']):
                for condition in cfg['conditions']:
                    key=(row['question_id'],model['name'],condition,repeat)
                    if key in done:continue
                    if limit is not None and count>=limit:return count
                    result=execute(row,condition,model,cfg,output,repeat)
                    result.update(experiment_id=stamp,question=row['question'])
                    append_jsonl(output,result);count+=1
                    print(result['question_id'],result['model'],condition,repeat,result['status'],flush=True)
    return count
