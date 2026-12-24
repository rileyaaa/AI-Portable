"""Real packaged Windows reader, Playwright, Chromium, ten tabs, Unicode PNG."""
import json
import os
from pathlib import Path
import subprocess
import runpy
import unittest


@unittest.skipUnless(os.environ.get('AI_ROOT') and os.name=='nt','Windows ZIP only')
class Native(unittest.TestCase):
    def test_real_chromium(self):
        root = Path(os.environ['AI_ROOT'])
        work = root/'work'/'浏览器验证'
        work.mkdir(parents=True)
        calls = [('initialize',{}),('tools/list',{})]
        calls.extend(('tools/call',dict(name='open_tab',arguments=dict(url='about:blank'))) for _ in range(10))
        calls.extend([('tools/call',dict(name='list_tabs',arguments={})),
                      ('tools/call',dict(name='screenshot',arguments=dict(tab=8))),
                      ('tools/call',dict(name='close_tab',arguments=dict(tab=8))),
                      ('tools/call',dict(name='list_tabs',arguments={})),
                      ('tools/call',dict(name='close_tab',arguments=dict(tab=8)))])
        raw = ''.join(json.dumps(dict(jsonrpc='2.0',id=i,method=m,params=p))+'\n'
                      for i,(m,p) in enumerate(calls))
        result = subprocess.run([root/'tool/node/node.exe',root/'system/public-web.js',work],
                                cwd=work,input=raw,stdout=subprocess.PIPE,encoding='utf8',timeout=120)
        self.assertEqual(result.returncode,0)
        rows = [json.loads(x)['result'] for x in result.stdout.splitlines()]
        self.assertEqual(len(rows),len(calls))
        assertion=runpy.run_path(str(Path(__file__).resolve().with_name("mcp_schema_contract.py")))["assert_schema"]
        assertion(rows[1]["tools"],"reader")
        for row in rows[:-1]:
            self.assertFalse(row.get('isError'),row)
        self.assertEqual(len(json.loads(rows[-5]['content'][0]['text'])),10)
        remaining = json.loads(rows[-2]['content'][0]['text'])
        self.assertEqual([t['tab'] for t in remaining],[*range(8),9])
        self.assertTrue(rows[-1]['isError'])
        self.assertTrue(next(work.glob('page-*.png')).read_bytes().startswith(b'\x89PNG'))


if __name__ == '__main__':
    unittest.main()
