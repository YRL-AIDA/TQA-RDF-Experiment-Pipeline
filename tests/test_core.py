from gutsqa.evaluate import metrics
from gutsqa.runner import parse_answer
from gutsqa.manifest import table_id,normalize_structure
from gutsqa.tools import Tools

def test_metrics():
    assert metrics('A B','a b')['em']==1
    assert metrics('A','B')['f1']==0

def test_parser():
    assert parse_answer('{"answer":42}')['answer']==42
    assert not parse_answer('42')['valid']

def test_ids():
    assert table_id('environment-table39.xlsx')=='environment-table39'
    assert normalize_structure('Backgroundcolor')=='BackgroundColor'

def test_schema_hidden():
    t=Tools({'tables':[{'table_id':'test-table01','ttl':'/tmp/nonexistent'}]},'T')
    assert t.call('read_schema',{'table_id':'test-table01'})['error']=='schema unavailable in T'
