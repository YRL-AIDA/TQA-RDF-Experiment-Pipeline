import hashlib, json, re
from pathlib import Path

def digest(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()

def jsonl(path):
    with open(path,encoding='utf-8') as f:
        for line in f:
            if line.strip(): yield json.loads(line)

def append_jsonl(path,obj):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    with open(path,'a',encoding='utf-8') as f: f.write(json.dumps(obj,ensure_ascii=False,default=str)+'\n')

def safe_id(value):
    return re.sub(r'[^a-zA-Z0-9_.-]','_',str(value))[:150]
