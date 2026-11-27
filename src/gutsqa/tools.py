import json
from pathlib import Path
from openpyxl import load_workbook

TOOL_SPEC=[{'type':'function','function':{'name':'list_sheets','description':'List sheet names and dimensions for an allowed XLSX file','parameters':{'type':'object','properties':{'table_id':{'type':'string'}},'required':['table_id']}}},{'type':'function','function':{'name':'read_cells','description':'Read a bounded rectangular cell range (1-based inclusive coordinates), including values','parameters':{'type':'object','properties':{'table_id':{'type':'string'},'sheet':{'type':'string'},'min_row':{'type':'integer'},'max_row':{'type':'integer'},'min_col':{'type':'integer'},'max_col':{'type':'integer'}},'required':['table_id','sheet','min_row','max_row','min_col','max_col']}}},{'type':'function','function':{'name':'read_schema','description':'Read the TTL schema for one allowed table (only in T+S)','parameters':{'type':'object','properties':{'table_id':{'type':'string'}},'required':['table_id']}}}]

PYTHON_SPEC = {'type':'function','function':{'name':'run_python',
    'description':'Run Python in a new offline container. Read /input/table.xlsx with openpyxl. When supplied, the schema is /input/schema.ttl. Print the result.',
    'parameters':{'type':'object','properties':{'table_id':{'type':'string'},'code':{'type':'string'}},'required':['table_id','code']}}}
TOOL_SPEC[2]['function']['parameters']['properties']['offset'] = {'type':'integer','minimum':0}

class Tools:
    def __init__(self,record,condition,max_cells=250,max_ttl_chars=12000):
        self.tables={x['table_id']:x for x in record['tables']};self.condition=condition;self.max_cells=max_cells;self.max_ttl_chars=max_ttl_chars
    def call(self,name,args):
        try:
            key=args['table_id']
            if key not in self.tables:return {'error':'table_id not allowed'}
            item=self.tables[key]
            if name=='run_python':
                from .sandbox import run_python
                return run_python(item,self.condition,args['code'])
            if name=='list_sheets':
                w=load_workbook(item['xlsx'],read_only=True,data_only=True)
                try:return {'sheets':[{'name':s.title,'rows':s.max_row,'columns':s.max_column} for s in w]}
                finally:w.close()
            if name=='read_schema':
                if self.condition!='T+S':return {'error':'schema unavailable in T'}
                text=Path(item['ttl']).read_text(encoding='utf-8')
                offset=max(0,int(args.get('offset',0)))
                end=offset+self.max_ttl_chars
                return {'ttl':text[offset:end],'next_offset':end if end<len(text) else None}
            if name=='read_cells':
                a,b,c,d=(int(args[k]) for k in ('min_row','max_row','min_col','max_col'))
                if min(a,b,c,d)<1 or b<a or d<c or (b-a+1)*(d-c+1)>self.max_cells:return {'error':'invalid or oversized range'}
                w=load_workbook(item['xlsx'],read_only=True,data_only=True)
                try:
                    if args['sheet'] not in w.sheetnames:return {'error':'unknown sheet'}
                    s=w[args['sheet']];rows=[]
                    for row in s.iter_rows(min_row=a,max_row=b,min_col=c,max_col=d,values_only=True):rows.append([str(x) if x is not None else None for x in row])
                    return {'start_row':a,'start_col':c,'values':rows}
                finally:w.close()
            return {'error':'unknown tool'}
        except Exception as e:return {'error':type(e).__name__,'detail':str(e)[:300]}
