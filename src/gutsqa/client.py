import os,requests,time
class ChatClient:
    def __init__(self,config):self.cfg=config
    def chat(self,messages,tools=None,seed=None):
        if self.cfg.get('transport') == 'codex-subscription':
            from .subscription import chat
            return chat(self.cfg, messages, tools)
        c=self.cfg;url=c['base_url'].rstrip('/')+'/chat/completions'
        payload={'model':c['model'],'messages':messages,'temperature':c.get('temperature',0),'max_tokens':c.get('max_tokens',2048)}
        if tools:payload['tools']=tools;payload['tool_choice']='auto'
        if seed is not None and c.get('supports_seed',False):payload['seed']=seed
        headers={'Content-Type':'application/json'}
        if os.getenv(c.get('api_key_env','')):headers['Authorization']='Bearer '+os.environ[c['api_key_env']]
        for attempt in range(4):
            try:
                response=requests.post(url,json=payload,headers=headers,timeout=c.get('timeout_seconds',120))
                if response.status_code in (429,500,502,503,504) and attempt<3:time.sleep(2**attempt);continue
                response.raise_for_status();return response.json()
            except (requests.Timeout,requests.ConnectionError):
                if attempt==3:raise
                time.sleep(2**attempt)
