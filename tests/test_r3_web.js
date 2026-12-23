'use strict';
const {proxyOptions,target,download,save,validate} = require('../system/public-web.js');
const assert = require('node:assert/strict');
const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
(async()=>{
  for (const name of ['browser_evaluate','browser_click','browser_tabs','file_upload','__proto__']) {
    assert.throws(()=>validate(name,{}));
  }
  assert.throws(()=>validate('open_tab',{url:'https://example.com',headers:{}}));
  assert.throws(()=>validate('read_tab',{tab:-1}));
  for (const raw of ['file:///C:/x','http://example.com','https://a:b@example.com','https://example.com:80','https://[::1]']) {
    await assert.rejects(target(raw,async()=>[{address:'1.1.1.1'}]));
  }
  for(const address of ['0.0.0.0','127.0.0.1','172.16.0.1','192.168.1.1','169.254.169.254','10.1.2.3','224.0.0.1','::1']) {
    await assert.rejects(target('https://example.com',async()=>[{address}]));
  }
  const token = 'a'.repeat(64);
  const env = {HTTPS_PROXY:'http://codex:'+token+'@127.0.0.1:10808'};
  const opts = proxyOptions('--session-bridge','1.1.1.1',env);
  assert.equal(opts.path,'1.1.1.1:443');
  assert.equal(opts.host,'127.0.0.1');
  assert.equal(opts.headers['Proxy-Authorization'],'Basic '+Buffer.from('codex:'+token).toString('base64'));
  assert.throws(()=>proxyOptions('--session-bridge','1.1.1.1',{}));
  assert.throws(()=>proxyOptions('--session-bridge','1.1.1.1',{HTTPS_PROXY:env.HTTPS_PROXY.replace('127.0.0.1','example.org')}));
  assert.throws(()=>proxyOptions(env.HTTPS_PROXY,'1.1.1.1'));
  assert.deepEqual(proxyOptions('http://localhost:8080','1.1.1.1',env).headers,{Host:'1.1.1.1:443'});
  let hits=0;
  await assert.rejects(download('https://example.com',null,async raw=>{
    hits++;
    await target(raw,async host=>[{address:host==='example.com'?'1.1.1.1':'127.0.0.1'}]);
    return {status:302,headers:{location:'https://127.0.0.1/'}};
  }));
  assert.equal(hits,2);
  const dir = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()),'r3-'));
  try {
    for (const name of ['../file','file:stream','NUL.txt','AGENTS.md','sub/file']) {
      assert.throws(()=>save(dir,name,Buffer.from('bad')));
    }
    const data = await download('https://example.com',null,async()=>({status:200,body:Buffer.from('ok')}));
    const output = save(dir,'中文.zip',data);
    assert.equal(fs.readFileSync(output.file,'utf8'),'ok');
    assert.throws(()=>save(dir,'中文.zip',data));
  } finally { fs.rmSync(dir,{recursive:true,force:true}); }
  console.log('PASS restricted reader URL, method, path, no-clobber, redirect checks');
})().catch(e=>{console.error(e);process.exitCode=1;});
