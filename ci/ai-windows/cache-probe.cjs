'use strict';
// Windows CI only: a new cache route in a disposable ZIP readback. This
// deliberately cannot redirect the packaged browser via a launcher option.
const fs = require('node:fs');
const path = require('node:path');
const net = require('node:net');

async function main(root, phase) {
  const lab = process.cwd();
  if (process.platform !== 'win32' || !path.isAbsolute(root) ||
      lab !== path.join(root, 'tmp/http-probe') || !fs.existsSync('synthetic-only') ||
      !['create', 'reopen', 'clear', 'verify'].includes(phase))
    throw new Error('Not the disposable cache lab');

  const automation = path.join(root, 'tool/automation');
  const manifest = require(path.join(automation, 'browser-manifest.json'));
  const {browserConfiguration, checkedPath, checkBrowserTrees, checkPlaywright} = require(path.join(automation, 'browser-bridge'));
  checkPlaywright(root);
  const {chromium} = require(path.join(automation, 'playwright/node_modules/playwright'));
  const exe = path.join(root, 'b01/chrome.exe');
  const state = path.join(root, 'cache/browser');
  const dedicated = path.join(state, 'http-lab-v1');
  const clear = phase === 'clear';
  const cfg = browserConfiguration(root, exe, false);
  if (cfg.userDataDir !== path.join(state, 'profile') || cfg.launchOptions.proxy ||
      !cfg.launchOptions.args.includes('--no-proxy-server') ||
      !cfg.launchOptions.args.includes('--disk-cache-dir=' + path.join(state, 'cache')))
    throw new Error('Unexpected browser configuration');
  checkBrowserTrees(root, exe);
  if (phase === 'create') fs.mkdirSync(dedicated);  // Never adopt an existing directory.
  checkedPath(root, dedicated, {directory: true});
  const profile = clear ? path.join(lab, 'blank') : cfg.userDataDir;
  if (clear) fs.mkdirSync(profile);
  let denied = 0, requests = 0;
  const reject = net.createServer(socket => { denied++; socket.destroy(); });
  await new Promise((resolve, fail) => {
    reject.once('error', fail);
    reject.listen(0, '127.0.0.1', resolve);
  });
  try {
    // Keep packaged settings except the candidate path and the CI-only
    // local deny proxy. Only the read phases may reach loopback.
    const args = cfg.launchOptions.args.filter(arg =>
      arg !== '--no-proxy-server' && !arg.startsWith('--disk-cache-dir='));
    args.push('--disk-cache-dir=' + dedicated,
              '--proxy-server=http://127.0.0.1:' + reject.address().port,
              '--proxy-bypass-list=' + (clear ? '<-loopback>' : '127.0.0.1'),
              '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1');
    const context = await chromium.launchPersistentContext(profile, {
      ...cfg.launchOptions, ...cfg.contextOptions, args, offline: clear, timeout: 30000,
    });
    try {
      context.on('request', () => requests++);
      const [page] = context.pages();
      if (context.pages().length !== 1 || page.url() !== 'about:blank' ||
          context.browser().version() !== manifest.browserVersion)
        throw new Error('Unexpected initial state');
      fs.writeFileSync(phase + '.ready', '1', {flag: 'wx'});
      const until = Date.now() + 15000;
      while (!fs.existsSync(phase + '.proceed')) {
        if (Date.now() > until) throw new Error('Lock check timed out');
        await new Promise(resolve => setTimeout(resolve, 100));
      }
      if (clear) {
        const session = await context.newCDPSession(page);
        await session.send('Network.clearBrowserCache');
        await session.detach();
      } else {
        const workspace = checkedPath(lab, phase, {directory: true});
        const read = require(path.join(workspace, 'read.cjs'));
        if (await read({page, context, workspace}) !== 'portable-browser-ok')
          throw new Error('Unexpected loopback page');
      }
    } finally {
      await context.close();
    }
  } finally {
    reject.close();
  }
  if (clear && requests !== 0) throw new Error('Unexpected page network request');
  fs.writeFileSync(phase + '.done', JSON.stringify({denied, requests}), {flag: 'wx'});
}

main(process.argv[2], process.argv[3]).catch(() => { process.exitCode = 1; });
