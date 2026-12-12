"""Measure OpenCode request bytes on disposable fixtures, without a remote model."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


def mcp():
    for line in sys.stdin:
        request = json.loads(line)
        if 'id' not in request:
            continue
        result = {}
        if request['method'] == 'initialize':
            result = dict(protocolVersion=request['params']['protocolVersion'], capabilities={'tools':{}},
                          serverInfo=dict(name='sample', version='1'))
        if request['method'] == 'tools/list':
            result = dict(tools=[dict(name='sample', description='Synthetic lookup', inputSchema={'type':'object'})])
        print(json.dumps(dict(jsonrpc='2.0', id=request['id'], result=result)), flush=True)


class Capture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.requests.append(request)
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream')
        self.end_headers()
        self.wfile.write(b'data: {"id":"sample","object":"chat.completion.chunk","created":1,"model":"sample","choices":[{"index":0,"delta":{"role":"assistant","content":"ok"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')


def measure(server, case):
    from agent_policy import compact_notice, ORCHESTRATION_NOTICE
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp).resolve()
        root = home/'project'
        root.mkdir()
        env = dict(PATH=os.environ['PATH'], HOME=str(home), XDG_CONFIG_HOME=str(home/'config'),
                   XDG_DATA_HOME=str(home/'data'), XDG_CACHE_HOME=str(home/'cache'),
                   XDG_STATE_HOME=str(home/'state'), OPENCODE_DISABLE_MODELS_FETCH='true',
                   OPENCODE_DISABLE_AUTOUPDATE='true', OPENCODE_DISABLE_CLAUDE_CODE='true')
        url = f'http://127.0.0.1:{server.server_port}/v1'
        cfg = dict(enabled_providers=['sample'], provider=dict(sample=dict(
            npm='@ai-sdk/openai-compatible', options=dict(baseURL=url, apiKey='sample'),
            models=dict(sample=dict(name='sample')))))
        message = 'Reply ok'
        if case in ('before','compact'):
            cfg['agent'] = dict(build=dict(prompt=ORCHESTRATION_NOTICE))
            message = ORCHESTRATION_NOTICE+'\n\n'+message
            if case == 'compact':
                message = compact_notice(message, cfg['agent']['build']['prompt'], ORCHESTRATION_NOTICE)
        if case == 'agent':
            cfg['agent'] = dict(helper=dict(mode='subagent',description='Synthetic helper',prompt='Sample instructions'))
        if case == 'mcp':
            cfg['mcp'] = dict(sample=dict(type='local',command=[sys.executable,str(Path(__file__).resolve()),'mcp']))
        if case == 'skill':
            skill = root/'.opencode/skills/sample/SKILL.md'
            skill.parent.mkdir(parents=True)
            skill.write_text('---\nname: sample\ndescription: Synthetic skill\n---\nSample')
        if case == 'global':
            folder = home/'config/opencode'
            folder.mkdir(parents=True)
            (folder/'opencode.json').write_text(json.dumps(dict(instructions=['SAMPLE.md'])))
            (root/'SAMPLE.md').write_text('Synthetic global rule')
        if case == 'rules':
            (root/'AGENTS.md').write_text('Synthetic mandatory rule')
        (root/'opencode.json').write_text(json.dumps(cfg))
        server.requests.clear()
        subprocess.run([shutil.which('opencode'),'run','--agent','build','--model','sample/sample',message],
                       cwd=root,env=env,timeout=40,stdout=subprocess.DEVNULL,check=True)
        request = next(r for r in server.requests if r.get('tools'))
        def size(obj):
            return len(json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode())
        if case in ('before','compact') and not any(
                ORCHESTRATION_NOTICE in str(m) for m in request['messages'] if m['role']=='system'):
            raise RuntimeError('Native notice missing')
        return dict(messages=size(request['messages']), tools=size(request['tools']),
                    system=size([m for m in request['messages'] if m['role']=='system']))


if __name__ == '__main__':
    if sys.argv[1:] == ['mcp']:
        mcp()
    else:
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
        with HTTPServer(('127.0.0.1',0),Capture) as server:
            server.requests = []
            threading.Thread(target=server.serve_forever,daemon=True).start()
            for case in ('base','rules','global','agent','skill','mcp','before','compact'):
                print(case,measure(server,case),flush=True)
