'use strict';
// Separate, stateless public reader. Never load the user's browser profile,
// Playwright task scripts, extensions, or an MCP-supplied command.
const fs = require('node:fs');
const dns = require('node:dns').promises;
const net = require('node:net');
const http = require('node:http');
const https = require('node:https');
const tls = require('node:tls');
const path = require('node:path');
const crypto = require('node:crypto');
const bridge = require('../tool/automation/browser-bridge.js');
const root = path.resolve(__dirname, '..');
const forbidden = new net.BlockList();
for (const subnet of ['0.0.0.0/8','10.0.0.0/8','100.64.0.0/10','127.0.0.0/8',
  '169.254.0.0/16','172.16.0.0/12','192.0.0.0/24','192.0.2.0/24','192.88.99.0/24',
  '192.168.0.0/16','198.18.0.0/15','198.51.100.0/24','203.0.113.0/24','224.0.0.0/3']) {
  const [addr, mask] = subnet.split('/');
  forbidden.addSubnet(addr, Number(mask));
}

async function target(raw, lookup = dns.lookup) {
  const url = new URL(raw);
  if (url.protocol !== 'https:' || url.username || url.password || url.port ||
      !url.hostname.includes('.') || url.hostname.startsWith('[') || /\.(local|localhost|internal)\.?$/i.test(url.hostname))
    throw Error('Only public HTTPS on port 443');
  const addresses = await lookup(url.hostname, {family: 4, all: true});
  if (!addresses.length || addresses.some(a => !net.isIPv4(a.address) || forbidden.check(a.address)))
    throw Error('Non-public network destination');
  return {url, address: addresses[0].address};
}

// The application proxy receives a pinned address, not another DNS lookup.
// SNI and certificate validation still use the original HTTPS hostname.
function proxyOptions(proxy, address, env = process.env) {
  const authenticated = proxy === '--session-bridge';
  const raw = authenticated ? env.HTTPS_PROXY : proxy;
  if (authenticated && !/^http:\/\/codex:[0-9a-f]{64}@(127[.]0[.]0[.]1|localhost|\[::1\]):[0-9]+$/.test(raw))
    throw Error('Missing authenticated session bridge');
  const via = new URL(raw);
  if (via.protocol !== 'http:' || (!authenticated && (via.username || via.password)))
    throw Error('HTTP bridge required');
  const headers = {Host:address+':443'};
  if (authenticated) headers['Proxy-Authorization'] = 'Basic '+Buffer.from('codex:'+via.password).toString('base64');
  return {host:via.hostname.replace(/^\[|\]$/g,''), port:via.port || 80,
    method:'CONNECT', path:address+':443', headers, agent:false};
}

async function get(raw, proxy, limit) {
  const {url, address} = await target(raw);
  const agent = new https.Agent({keepAlive:false});
  agent.createConnection = (options, done) => {
    const connect = socket => {
      // SNI accepts DNS names only. For IP literals still verify the IP SAN.
      let secure;
      try {
        secure = tls.connect({socket, host:address, port:443,
          servername:net.isIP(url.hostname) ? undefined : url.hostname,
          checkServerIdentity: (_, cert) => tls.checkServerIdentity(url.hostname, cert)});
      } catch (error) {
        socket?.destroy();
        return done(error);
      }
      secure.setTimeout(15000, () => secure.destroy(Error('TLS timeout')));
      done(null, secure);
    };
    if (!proxy) return void connect(undefined);
    let optionsForTunnel;
    try { optionsForTunnel = proxyOptions(proxy, address); }
    catch (e) { return done(e); }
    const tunnel = http.request(optionsForTunnel);
    tunnel.setTimeout(15000, () => tunnel.destroy(Error('Proxy timeout')));
    tunnel.once('error', done);
    tunnel.once('connect', (res, socket, head) => {
      if (res.statusCode !== 200 || head.length) {
        socket.destroy();
        return done(Error('Proxy refused'));
      }
      connect(socket);
    });
    tunnel.end();
  };
  try {
    const res = await new Promise((resolve,reject) => {
      const req = https.get(url, {agent, signal:AbortSignal.timeout(90000),
        headers:{'Accept-Encoding':'identity','User-Agent':'AI-Portable-Reader/3'}}, resolve);
      req.once('error',reject);
    });
    const chunks = [];
    let size = 0;
    for await (const chunk of res) {
      if ((size += chunk.length) > limit) throw Error('File exceeds reader limit');
      chunks.push(chunk);
    }
    return {body:Buffer.concat(chunks), status:res.statusCode, headers:res.headers};
  } finally { agent.destroy(); }
}

async function download(raw, proxy, read = get) {
  for (let n=0; n<=5; n++) {
    const {status, headers, body} = await read(raw, proxy, 256*1024*1024);
    if (status === 200) return body;
    if (![301,302,303,307,308].includes(status) || !headers.location) throw Error('Download failed');
    raw = new URL(headers.location, raw).href;
  }
  throw Error('Redirect limit');
}

function save(work, name, bytes) {
  if (!/^[\p{L}\p{N}_-][\p{L}\p{N}_. -]{0,118}[\p{L}\p{N}_-]$/u.test(name) ||
      /^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]) *(\.|$)/i.test(name) || /^(?:AGENTS|CLAUDE|GEMINI)\.md$/i.test(name))
    throw Error('Choose an ordinary file name, without a path');
  const file = bridge.checkedPath(work,name,{missing:true});
  fs.writeFileSync(file,bytes,{flag:'wx',mode:0o600});
  return {file,bytes:bytes.length,sha256:crypto.createHash('sha256').update(bytes).digest('hex')};
}

const str = {type:'string'};
const index = {type:'integer',minimum:0};
const specs = {
  open_tab: ['Open a new isolated tab for a public HTTPS page. No personal login.',{url:str}],
  read_tab: ['Read visible text, title, console errors and public request paths.',{tab:index}],
  close_tab: ['Close one tab opened by this isolated task.',{tab:index}],
  list_tabs: ['List only tabs created by this task.',{}],
  screenshot: ['Save a new PNG in the work directory.',{tab:index}],
  download: ['Download public HTTPS content to a new work file, never run or overwrite it.',{url:str,filename:str}],
};
const tools = Object.entries(specs).map(([name,[description,properties]]) =>
  ({name,description,inputSchema:{type:'object',properties,required:Object.keys(properties),additionalProperties:false}}));

function validate(name,args) {
  const spec = tools.find(t=>t.name===name)?.inputSchema;
  if (!spec || !args || Array.isArray(args) || typeof args !== 'object' ||
      Object.keys(args).length !== spec.required.length ||
      spec.required.some(key=>key==='tab' ? !Number.isSafeInteger(args.tab) || args.tab<0 :
        typeof args[key] !== 'string' || !args[key] || args[key].length>4096)) throw Error('Unexpected reader operation');
}

async function serve(work, proxy) {
  bridge.checkedPath(path.join(root,'work'),work,{directory:true});
  const cache = bridge.checkedPath(root,'cache',{directory:true,missing:true});
  fs.mkdirSync(cache,{recursive:true});
  const temp = fs.mkdtempSync(path.join(cache,'reader-'));
  const tabs = new Map();
  let browser, context, next = 0;
  async function start() {
    if (context) return;
    const exe = bridge.checkedPath(root,'b01/chrome.exe');
    bridge.checkPlaywright(root);
    bridge.assertDefaultBrowserExecutable(root,exe,{launch:true});
    const {chromium} = require('../tool/automation/playwright/node_modules/playwright');
    const env = {PATH:path.join(root,'tool','node'),SystemRoot:process.env.SystemRoot,WINDIR:process.env.SystemRoot};
    for (const key of ['TMP','TEMP','TMPDIR','HOME','USERPROFILE','LOCALAPPDATA','APPDATA','PROGRAMDATA','PUBLIC','ALLUSERSPROFILE']) {
      env[key] = temp;
      process.env[key] = temp;
    }
    // Fail closed for requests not intercepted by Playwright, including browser background traffic.
    browser = await chromium.launch({env,executablePath:exe,chromiumSandbox:true,headless:true,
      args:['--proxy-server=http://127.0.0.1:0','--proxy-bypass-list=<-loopback>','--disable-quic','--disable-background-networking']});
    context = await browser.newContext({acceptDownloads:false,serviceWorkers:'block'});
    await context.routeWebSocket('**/*', ws=>ws.close());
    await context.route('**/*', async route=>{
      const req = route.request();
      try {
        if (req.method() !== 'GET' || !req.url().startsWith('https://')) return await route.abort();
        const {status,headers,body} = await get(req.url(),proxy,12*1024*1024);
        const safe = {};
        for (const key of ['content-type','content-encoding','location','content-security-policy','access-control-allow-origin'])
          if (headers[key]) safe[key]=headers[key];
        if (safe.location) {
          const dest = new URL(safe.location,req.url());
          if (dest.protocol !== 'https:') return await route.abort();
          // Playwright does not re-route a redirected request. Do not let it bypass the gate.
          return await route.fulfill({status:200,contentType:'text/plain',body:'Redirect to '+dest.href});
        }
        await route.fulfill({status,headers:safe,body});
      } catch { await route.abort().catch(()=>{}); }
    });
  }
  async function call(name,args) {
    validate(name,args);
    if (name==='download') return save(work,args.filename,await download(args.url,proxy));
    if (name==='list_tabs') return [...tabs].map(([tab,{page}])=>({tab,url:page.url()}));
    if (name==='open_tab') {
      if (tabs.size>=32) throw Error('Tab limit');
      if (args.url!=='about:blank') await target(args.url);
      await start();
      const page = await context.newPage(), events = [];
      page.on('popup', popup=>popup.close().catch(()=>{}));
      const record = line=>{events.push(line.slice(0,256)); if(events.length>60) events.shift();};
      page.on('pageerror',e=>record(e.message));
      page.on('console',msg=>record(msg.text()));
      page.on('request',req=>record(req.method()+' '+req.url().split(/[?#]/)[0]));
      try {
        await page.goto(args.url,{waitUntil:'domcontentloaded',timeout:45000});
        const tab = next++;
        page.once('close',()=>tabs.delete(tab));
        tabs.set(tab,{page,events});
        return {tab,title:await page.title()};
      } catch(e) { await page.close(); throw e; }
    }
    if (!tabs.has(args.tab)) throw Error('Unknown task tab');
    const {page,events} = tabs.get(args.tab);
    if (name==='close_tab') {
      await page.close();
      tabs.delete(args.tab);
      return {closed:args.tab};
    }
    if (name==='screenshot') return save(work,'page-'+crypto.randomUUID()+'.png',await page.screenshot());
    return {title:await page.title(),text:(await page.locator('body').innerText({timeout:5000})).slice(0,24000),events};
  }
  try {
    const lines = require('node:readline').createInterface({input:process.stdin,crlfDelay:Infinity});
    for await (const line of lines) {
      let id=null;
      try {
        const msg = JSON.parse(line);
        if (msg.id===undefined) continue;
        id=msg.id;
        let result;
        if(msg.method==='initialize') result={protocolVersion:'2025-06-18',capabilities:{tools:{}},serverInfo:{name:'portable_public',version:'3.0'}};
        else if(msg.method==='ping') result={};
        else if(msg.method==='tools/list') result={tools};
        else if(msg.method==='tools/call') {
          try {
            const data = await call(msg.params.name,msg.params.arguments ?? {});
            result={content:[{type:'text',text:JSON.stringify(data)}]};
          } catch(e) { result={isError:true,content:[{type:'text',text:'Reader failed: '+(e.code||e.message).slice(0,160)}]}; }
        } else throw Error();
        process.stdout.write(JSON.stringify({jsonrpc:'2.0',id,result})+'\n');
      } catch { process.stdout.write(JSON.stringify({jsonrpc:'2.0',id,error:{code:-32600,message:'Invalid request'}})+'\n'); }
    }
  } finally {
    if(browser) await browser.close();
    fs.rmSync(temp,{recursive:true,force:true,maxRetries:3});
  }
}
module.exports = {proxyOptions,target,download,save,validate};
if (require.main===module) serve(process.argv[2],process.argv[3]).catch(()=>{process.exitCode=1;});
