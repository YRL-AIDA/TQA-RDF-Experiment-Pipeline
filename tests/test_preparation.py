import json
from openpyxl import Workbook
from gutsqa import sync_data
from gutsqa.sync_data import build
from gutsqa.runner import run, ChatClient


def test_download_realhitbench_workbooks_uses_pinned_matching_files(tmp_path, monkeypatch):
    revision = 'a' * 40

    def get(url, timeout):
        assert url.startswith(f'{sync_data.REALHITBENCH}/resolve/{revision}/tables/')
        response = sync_data.requests.Response()
        response.status_code = 200 if url.endswith('/test-table01.xlsx') else 404
        response._content = b'unchanged workbook bytes'
        return response

    monkeypatch.setattr(sync_data.requests, 'get', get)
    folder = tmp_path / 'xlsx'
    sync_data.download_realhitbench_workbooks(folder, revision, ['test-table01', 'test-table02'])
    assert (folder / 'test-table01.xlsx').read_bytes() == b'unchanged workbook bytes'
    assert not (folder / 'test-table02.xlsx').exists()

def test_build_to_run_and_resume(tmp_path, monkeypatch):
    for folder in ['xlsx','ttl','snapshot']:
        (tmp_path/folder).mkdir()
    book = Workbook()
    book.active['A1'] = 17
    book.save(tmp_path/'xlsx/test-table01.xlsx')
    (tmp_path/'ttl/test-table01.ttl').write_text('<urn:a> <urn:b> <urn:c>.')
    question = dict(id=1, FileName='test-table01', Question='What value is in A1?',
                    QuestionType='Fact Checking', ProcessedAnswer='17')
    data = [question, dict(question,id=2), dict(question,id=3,FileName='test-table01_swap')]
    (tmp_path/'questions.json').write_text(json.dumps({'queries':data}))
    snapshot = tmp_path/'snapshot'
    report = build(tmp_path,snapshot,'xlsx','ttl','questions.json',42,5)
    assert report['ready'] and report['questions_after_filter']==1
    assert report['excluded_ids']['duplicate']==['2']
    models=tmp_path/'models.yaml'
    models.write_text('models: [{name: demo, enabled: true}]')
    calls=[]
    def chat(self, messages, tools, seed):
        calls.append([t['function']['name'] for t in tools])
        assert 'ProcessedAnswer' not in str(messages)
        if len(messages)==2:
            answer={'tool_calls':[{'id':'a','function':{'name':'read_cells','arguments':json.dumps(
                dict(table_id='test-table01',sheet='Sheet',min_row=1,max_row=1,min_col=1,max_col=1))}}]}
        else:
            assert json.loads(messages[-1]['content'])['values']==[['17']]
            answer={'content':'{"answer":17,"explanation":"Sheet!A1"}'}
        return {'choices':[{'message':answer}]}
    monkeypatch.setattr(ChatClient,'chat',chat)
    args=(snapshot/'test.jsonl',models,'config/test.yaml',tmp_path/'runs.jsonl')
    assert run(*args)==2
    assert run(*args)==0
    assert 'read_schema' not in calls[0] and 'read_schema' in calls[-1]
    assert 'run_python' in calls[0] and 'run_python' in calls[-1]
