'use strict';
// Run only on the synthetic HTTP cache prepared by check_ai_parallel.py.
// Do not open, navigate with or import the automation browser's profile.
const fs = require('node:fs');
const path = require('node:path');
const net = require('node:net');

async function main(root) {
  const lab = process.cwd();
  if (process.platform !== 'win32' || !path.isAbsolute(root) ||
      lab !== path.join(root, 'tmp/http-probe') || !fs.existsSync('synthetic-only'))
    throw new Error('Not the disposable cache lab');

  const {chromium} = require(path.join(root, 'tool/automation/playwright/node_modules/playwright'));
  const manifest = require(path.join(root, 'tool/automation/browser-manifest.json'));
  const emptyProfile = path.join(lab, 'blank');
  fs.mkdirSync(emptyProfile);
  let denied = 0, requests = 0;
  const reject = net.createServer(socket => { denied++; socket.destroy(); });
  await new Promise((resolve, fail) => {
    reject.once('error', fail);
    reject.listen(0, '127.0.0.1', resolve);
  });
  try {
    const context = await chromium.launchPersistentContext(emptyProfile, {
      executablePath: path.join(root, 'b01/chrome.exe'),
      headless: true, chromiumSandbox: true, offline: true,
      serviceWorkers: 'block', acceptDownloads: false, timeout: 30000,
      args: [
        '--disable-background-networking', '--disable-component-update', '--disable-sync',
        '--host-resolver-rules=MAP * ~NOTFOUND',
        '--proxy-server=http://127.0.0.1:' + reject.address().port,
        '--proxy-bypass-list=<-loopback>',
        '--disk-cache-dir=' + path.join(root, 'cache/browser/cache'),
        '--crash-dumps-dir=' + lab,
      ],
    });
    try {
      context.on('request', () => requests++);
      const [page] = context.pages();
      if (context.pages().length !== 1 || page.url() !== 'about:blank' ||
          context.browser().version() !== manifest.browserVersion)
        throw new Error('Unexpected initial state');
      const session = await context.newCDPSession(page);
      // Require the parent to observe all three exclusive package locks.
      fs.writeFileSync('ready', '1', {flag: 'wx'});
      const until = Date.now() + 15000;
      while (!fs.existsSync('proceed')) {
        if (Date.now() > until) throw new Error('Lock check timed out');
        await new Promise(resolve => setTimeout(resolve, 100));
      }
      await session.send('Network.clearBrowserCache');
      await session.detach();
    } finally {
      await context.close();
    }
  } finally {
    reject.close();
  }
  if (requests !== 0) throw new Error('Unexpected page network request');
  fs.writeFileSync('done', JSON.stringify({denied, requests}), {flag: 'wx'});
}

main(process.argv[2]).catch(() => { process.exitCode = 1; });
