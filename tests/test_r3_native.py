"""Use a disposable local Responses endpoint and no stdin to exercise the production MCP override."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import sys


def main(override):
    root = Path(os.environ['AI_ROOT'])
    fixture = runpy.run_path(str(Path(__file__).with_name('check_codex_browser_mcp.py')))
    calls = fixture['MODEL_REQUESTS']
    errors = fixture['MODEL_ERRORS']

    steps = [('open_tab', {'url':'about:blank'}, ('tab','title'))] * 10 + [
        ('screenshot', {'tab':4}, ('page-', '.png', 'sha256')),
        ('download', {'url':'https://127.0.0.1/private','filename':'blocked.zip'}, ('Non-public network destination',)),
    ]

    def reply(body, _):
        n = len(calls)
        if n > 1:
            previous = fixture['call_output'](body, f'tab-{n-1}')
            if not previous or not all(key in json.dumps(previous) for key in steps[n-2][2]):
                print('prior result',json.dumps(previous)[:800])
                raise AssertionError('missing browser result for call '+str(n-1))
        if n == len(steps)+1:
            return dict(id='msg_ok',type='message',role='assistant',status='completed',
                        content=[dict(type='output_text',text='ten-tabs-complete',annotations=[])])
        operation, args, _ = steps[n-1]
        entries = list(fixture['tool_entries'](body.get('tools', [])))
        item = {'call_id':f'tab-{n}'}
        for ns, tool in entries:
            name = tool.get('name','')
            if tool.get('type')=='custom' and name=='exec':
                item.update(name=name,type='custom_tool_call',input=(
                    f'const t=ALL_TOOLS.find(x=>x.name.includes("portable_public") && x.name.endsWith("{operation}"));'
                    f'const v=await tools[t.name]({json.dumps(args)}); text(JSON.stringify(v));'))
            elif tool.get('type')=='function' and 'portable_public' in (str(ns)+name) and name.endswith(operation):
                item.update(name=name,type='function_call',arguments=json.dumps(args))
            else:
                continue
            if ns is not None:
                item['namespace']=ns
            return item
        print('request keys',sorted(body),'tool count',len(body.get('tools',[])))
        raise AssertionError('missing reader among '+repr([(ns,t.get('type'),t.get('name')) for ns,t in entries]))

    with tempfile.TemporaryDirectory(dir=os.environ['RUNNER_TEMP']) as tmp, \
         fixture['serving'](fixture['provider']('', handler=reply, max_requests=13)) as port:
        home = Path(tmp)/'home'
        home.mkdir()
        scratch = Path(tmp)/'temp'
        scratch.mkdir()
        override = override[:-1] + ',required=true}'
        (home/'config.toml').write_text(f'''model="gpt-6-sol"
model_provider="offline_test"
model_catalog_json={json.dumps(str(home/'catalog.json'))}
sandbox_mode="workspace-write"
approval_policy="on-request"
check_for_update_on_startup=false
[windows]
sandbox="unelevated"
[projects.{json.dumps(str(root/'work'))}]
trust_level="untrusted"
[sandbox_workspace_write]
network_access=false
[model_providers.offline_test]
name="fixture"
base_url="http://127.0.0.1:{port}/v1"
env_key="OPENAI_API_KEY"
wire_api="responses"
supports_websockets=false
''',encoding='utf8')
        env = {k:os.environ[k] for k in ('SystemRoot','WINDIR','SystemDrive','ComSpec','PATHEXT','OS',
               'PROCESSOR_ARCHITECTURE','USERNAME','COMPUTERNAME') if k in os.environ}
        env.update(OPENAI_API_KEY='offline-fixture',CODEX_HOME=str(home),HOME=tmp,USERPROFILE=tmp,
                   TEMP=str(scratch),TMP=str(scratch),PATH=str(Path(os.environ['SystemRoot'])/'System32'))
        # Match Ensure-ModelCatalog for a third-party Responses endpoint.
        cli = root/'cores/codex/codex.exe'
        models = json.loads(subprocess.check_output([cli,'debug','models','--bundled'],
                           env=env,cwd=root/'work',timeout=40))['models']
        model = next(m for m in models if m['slug']=='gpt-6-sol')
        model['use_responses_lite'] = False
        (home/'catalog.json').write_text(json.dumps(dict(models=[model])), encoding='utf8')
        cmd = [root/'cores/codex/codex.exe','-c',override,'exec','--skip-git-repo-check','--json',
               'Use portable_public to open ten blank tabs, one per call.']
        result = subprocess.run(cmd,env=env,cwd=root/'work',stdin=subprocess.DEVNULL,capture_output=True,timeout=165)
        if result.returncode or errors or len(calls)!=len(steps)+1 or b'ten-tabs-complete' not in result.stdout:
            print('request count',len(calls),'errors',errors[:2])
            print(result.stdout.decode('utf8','replace')[-1600:])
            print(result.stderr.decode('utf8','replace')[-3000:])
            raise AssertionError('Native Codex to restricted MCP roundtrip failed')
        if (root/'work/blocked.zip').exists() or not any(
                p.read_bytes().startswith(b'\x89PNG') for p in (root/'work').glob('page-*.png')):
            raise AssertionError('Unexpected work files')
        print('PASS native exec, 10 browser opens, screenshot and private download refusal, stdin unavailable')


if __name__ == '__main__':
    main(Path(sys.argv[1]).read_text(encoding='utf-8-sig'))
