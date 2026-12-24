'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {test} = require('node:test');
const {inside, portableEnvironment, corepackEnvironment, planArguments, preflightConfigFiles} = require('../tool/node/portable-npm');

const repository = path.resolve(__dirname, '..');
const npmPath = path.join(repository, 'tool/node/node_modules/npm');
const parser = {
  Config: require(path.join(npmPath, 'node_modules/@npmcli/config')),
  ...require(path.join(npmPath, 'node_modules/@npmcli/config/lib/definitions')),
};

function fixture(t) {
  inside(repository, repository, {directory: true, required: true});
  const scratch = inside(repository, path.join(repository, 'tmp'), {directory: true});
  fs.mkdirSync(scratch, {recursive: true});
  const base = fs.mkdtempSync(path.join(scratch, 'npm-boundary-'));
  t.after(() => fs.rmSync(base, {recursive: true, force: true}));
  const root = path.join(base, 'portable package');
  const cwd = path.join(root, 'work', 'project with spaces');
  fs.mkdirSync(cwd, {recursive: true});
  fs.writeFileSync(path.join(base, 'package.json'), JSON.stringify({name: 'synthetic-parent', version: '1.0.0'}));
  fs.writeFileSync(path.join(base, '.npmrc'), 'tag=outside-parent-value\n');
  const env = portableEnvironment(root, {});
  return {base, root, cwd, env};
}

function plan(f, mode, args) {
  return planArguments({...f, npmPath, parser, mode, args});
}

async function actualConfig(f, argv) {
  const config = new parser.Config({...parser, npmPath, cwd: f.cwd, env: {...f.env},
    argv: [process.execPath, path.join(npmPath, 'bin/npm-cli.js'), ...argv], warn: false});
  await config.load();
  return config;
}

// Execute the bundled npx argument transformation, replacing only the final
// npm execution with a capture function. No process or network is started.
function actualNpxArguments(args) {
  const filename = path.join(npmPath, 'bin/npx-cli.js');
  const fakeProcess = {argv: [process.execPath, filename, ...args]};
  const requireForTest = name => {
    if (name === '../lib/cli.js') return () => {};
    if (name === '@npmcli/config/lib/definitions') return parser;
    throw new Error(`Unexpected npx dependency: ${name}`);
  };
  requireForTest.resolve = name => {
    assert.equal(name, './npm-cli.js');
    return path.join(npmPath, 'bin/npm-cli.js');
  };
  vm.runInNewContext(fs.readFileSync(filename, 'utf8'), {process: fakeProcess, require: requireForTest, console});
  return fakeProcess.argv.slice(2);
}

test('nearest in-package parent project is selected with the pinned npm parser', async t => {
  const f = fixture(t);
  const parent = path.dirname(f.cwd);
  fs.writeFileSync(path.join(parent, 'package.json'), JSON.stringify({name:'owned-parent',version:'1.0.0'}));
  const planned = plan(f, 'npm', ['prefix']);
  const config = await actualConfig(f, planned.args);
  assert.equal(config.localPrefix, parent);
});

test('actual npm config ignores a parent project and its npmrc', async t => {
  const f = fixture(t);
  const planned = plan(f, 'npm', ['prefix']);
  const config = await actualConfig(f, planned.args);
  assert.equal(config.localPrefix, f.cwd);
  assert.equal(config.get('tag'), 'latest');
  assert.equal(config.get('cache'), f.env.NPM_CONFIG_CACHE);
});

test('explicit in-package prefix and global cache prefix remain usable', async t => {
  const f = fixture(t);
  const selected = path.join(f.root, 'work', 'selected package');
  fs.mkdirSync(selected);
  const explicit = plan(f, 'npm', ['--prefix', selected, 'prefix']);
  assert.equal((await actualConfig(f, explicit.args)).localPrefix, selected);
  const global = plan(f, 'npm', ['--global', 'prefix']);
  assert.equal(global.prefix, f.env.NPM_CONFIG_PREFIX);
  assert.equal((await actualConfig(f, global.args)).globalPrefix, f.env.NPM_CONFIG_PREFIX);
});

test('outside prefixes and cwd are rejected before npm config loading', t => {
  const f = fixture(t);
  for (const args of [['--prefix', f.base, 'prefix'], [`--prefix=${f.base}`, 'prefix'], [`--prefi=${f.base}`, 'prefix']])
    assert.throws(() => plan(f, 'npm', args), /inside the current portable package/);
  assert.throws(() => plan({...f, cwd: f.base}, 'npm', ['prefix']), /inside the current portable package/);
});

test('project npmrc links are rejected without loading their target', t => {
  const f = fixture(t);
  const dest = path.join(f.cwd, '.npmrc');
  try { fs.linkSync(path.join(f.base, '.npmrc'), dest); }
  catch (error) { t.skip(`Hardlink creation unavailable: ${error.code}`); return; }
  assert.throws(() => plan(f, 'npm', ['prefix']), /single-link files/);
});

test('npx keeps target arguments intact and prevents parent discovery', async t => {
  const f = fixture(t);
  const target = ['example-tool', '--prefix', f.base, 'literal $(text) & value'];
  for (const options of [[], ['--yes'], ['-p', 'synthetic-package'], ['--package=synthetic-package']]) {
    const planned = plan(f, 'npx', [...options, ...target]);
    assert.deepEqual(planned.args.slice(-target.length), target);
    const transformed = actualNpxArguments(planned.args);
    assert.deepEqual(transformed.slice(transformed.indexOf('--') + 1), target);
    assert.equal((await actualConfig(f, transformed)).localPrefix, f.cwd);
  }
});

test('npx validates explicit prefix options before its command', async t => {
  const f = fixture(t);
  const prefix = path.join(f.root, 'work');
  const planned = plan(f, 'npx', ['--prefix', prefix, 'example-tool']);
  assert.equal((await actualConfig(f, actualNpxArguments(planned.args))).localPrefix, prefix);
  assert.throws(() => plan(f, 'npx', ['--prefix', f.base, 'example-tool']), /inside the current portable package/);
});

test('npm -- preserves subcommand options without interpreting its prefix', async t => {
  const f = fixture(t);
  const target = ['--prefix', f.base];
  const planned = plan(f, 'npm', ['run', 'example', '--', ...target]);
  assert.deepEqual(planned.args.slice(-target.length), target);
  assert.equal((await actualConfig(f, planned.args)).localPrefix, f.cwd);
});

test('stale state paths rebase while safe session paths are retained', t => {
  const f = fixture(t);
  const cache = path.join(f.root, 'tmp', 'session-cache');
  const env = portableEnvironment(f.root, {HOME: f.base, NPM_CONFIG_CACHE: cache,
    NPM_CONFIG_USERCONFIG: path.join(f.base, '.npmrc'), NODE_OPTIONS: '--require outside.js'});
  assert.equal(env.HOME, path.join(f.root, 'home-runtime'));
  assert.equal(env.NPM_CONFIG_CACHE, cache);
  assert.equal(env.NPM_CONFIG_USERCONFIG, path.join(f.root, 'home-runtime', '.npmrc'));
  assert.equal(env.NODE_OPTIONS, undefined);
});


test('inherited npm path options cannot redirect files outside the package', t => {
  const f = fixture(t);
  for (const [name, value] of Object.entries({
    npm_config_cafile: path.join(f.base, 'outside.pem'),
    NPM_CONFIG_LOGS_DIR: path.join(f.base, 'outside-logs'),
    NPM_CONFIG_INIT_MODULE: path.join(f.base, 'outside-init.js'),
    NPM_CONFIG_PROVENANCE_FILE: path.join(f.base, 'outside.json'),
    NPM_CONFIG_PACK_DESTINATION: f.base,
  })) {
    const env = portableEnvironment(f.root, {...f.env, [name]: value});
    assert.throws(() => plan({...f, env}, 'npm', ['prefix']), /inside the current portable package/);
  }
});

test('config file preflight rejects external paths before following the config chain', async t => {
  const f = fixture(t);
  // Trusted bundled parser/defaults remain in the real package; only synthetic
  // configuration files are read. The external path must never be probed.
  const context = {...f, root: repository, npmPath, parser};
  const outside = path.join(path.dirname(repository), 'must-not-be-probed-npm-private');
  const npmrc = path.join(f.cwd, '.npmrc');
  // The widened root includes fixture()'s synthetic parent project. Give the
  // intended cwd its own project marker so its npmrc is actually selected.
  fs.writeFileSync(path.join(f.cwd, 'package.json'), JSON.stringify({name:'owned-config-project',version:'1.0.0'}));
  for (const name of ['cafile', 'globalconfig', '//registry.invalid/:certfile', 'pack-destination']) {
    fs.writeFileSync(npmrc, `${name}=${outside}\n`);
    const selected = planArguments({...context, mode: 'npm', args: ['prefix']});
    assert.equal(selected.prefix, f.cwd, name);
    await assert.rejects(preflightConfigFiles(context, selected.config), /inside the current portable package/, name);
    const project = selected.config.data.get('project');
    assert.equal(project.source, npmrc, name);
    assert.equal(project.raw[name], outside, name);
    assert.equal(selected.config.data.get('user').source, null, name);
    assert.equal(selected.config.data.get('global').source, null, name);
  }
  fs.writeFileSync(npmrc, 'registry=https://registry.npmjs.org/\nproxy=http://127.0.0.1:9999\n');
  const selected = planArguments({...context, mode: 'npm', args: ['prefix']});
  assert.equal(selected.prefix, f.cwd);
  await preflightConfigFiles(context, selected.config);
  assert.equal(selected.config.data.get('project').source, npmrc);
  assert.equal(selected.config.data.get('cli').data.registry, 'https://registry.npmjs.org/');
  assert.equal(selected.config.data.get('cli').data.proxy, 'http://127.0.0.1:9999');
});

// All negative targets belong to the disposable fixture, never to a real profile.
test('Corepack ignores ambient home/config and preserves the exact session cache', t => {
  const f = fixture(t);
  const hostile = path.join(f.base, 'outside-corepack');
  const session = path.join(f.root, 'tmp', 'session-state-' + 'a'.repeat(32), 'xdg-cache');
  const env = corepackEnvironment(f.root, {...f.env, COREPACK_HOME: hostile,
    COREPACK_ENV_FILE: path.join(f.base, 'outside.env'), COREPACK_INTEGRITY_KEYS: '0',
    COREPACK_ENABLE_UNSAFE_CUSTOM_URLS: '1', XDG_CACHE_HOME: session,
    NODE_REPL_HISTORY: path.join(f.base, 'outside-history')});
  assert.equal(env.COREPACK_HOME, path.join(session, 'node', 'corepack'));
  assert.equal(env.COREPACK_ENV_FILE, '0');
  assert.equal(env.COREPACK_INTEGRITY_KEYS, undefined);
  assert.equal(env.COREPACK_ENABLE_UNSAFE_CUSTOM_URLS, '0');
  assert.equal(env.NODE_REPL_HISTORY, path.join(f.root, 'home-runtime', '.node_repl_history'));
  assert.equal(corepackEnvironment(f.root, {...f.env, COREPACK_HOME: f.root}).COREPACK_HOME,
    path.join(f.root, 'cache', 'xdg', 'node', 'corepack'));
  assert.equal(fs.existsSync(hostile), false);
});

test('Antigravity Corepack and pnpm use the private launcher profile, not the shared fallback', t => {
  const f = fixture(t);
  const google = path.join(f.root, 'antigravity');
  const profile = {
    ANTIGRAVITY_PORTABLE_ROOT: f.root,
    ANTIGRAVITY_PORTABLE_HOME: path.join(google, 'home'),
    HOME: path.join(google, 'home'), XDG_CACHE_HOME: path.join(google, 'cache', 'xdg'),
    COREPACK_HOME: path.join(f.root, 'cache', 'xdg', 'node', 'corepack'),
  };
  const env = corepackEnvironment(f.root, profile);
  assert.equal(env.COREPACK_HOME, path.join(google, 'cache', 'corepack'));
  for (const key of ['NPM_CONFIG_STORE_DIR', 'PNPM_CONFIG_STORE_DIR', 'PNPM_STORE_DIR']) {
    assert.equal(env[key], path.join(google, 'cache', 'pnpm-store'));
    assert.equal(portableEnvironment(f.root, {...profile, [key]: f.base})[key], env[key]);
  }
  for (const changed of [{ANTIGRAVITY_PORTABLE_ROOT: f.base}, {HOME: f.root},
    {ANTIGRAVITY_PORTABLE_HOME: f.root}, {CODEX_HOME: path.join(f.root, 'home')}]) {
    assert.equal(corepackEnvironment(f.root, {...profile, ...changed}).COREPACK_HOME, profile.COREPACK_HOME);
  }
  fs.mkdirSync(path.join(google, 'cache'), {recursive: true});
  fs.symlinkSync(f.base, env.COREPACK_HOME, process.platform === 'win32' ? 'junction' : 'dir');
  assert.throws(() => corepackEnvironment(f.root, profile), /must not contain links/);
});

test('Corepack refuses a linked cache target before launching upstream', t => {
  const f = fixture(t);
  const target = path.join(f.root, 'cache', 'xdg', 'node');
  fs.mkdirSync(target, {recursive: true});
  fs.symlinkSync(f.base, path.join(target, 'corepack'), process.platform === 'win32' ? 'junction' : 'dir');
  assert.throws(() => corepackEnvironment(f.root, f.env), /must not contain links/);
});

test('tool search keeps only this package, never the cwd, a stale install or the other AI prefix', t => {
  const f = fixture(t);
  const owned = relative => path.resolve(f.root, relative);
  const baseline = {Path: [f.base, '.', '', f.cwd, owned('tool/git/cmd')].join(path.delimiter),
    PATH: [owned('cache/npm-prefix'), owned('antigravity/cache/npm-prefix')].join(path.delimiter),
    NoDefaultCurrentDirectoryInExePath: 'stale'};
  const google = {ANTIGRAVITY_PORTABLE_ROOT: f.root, ANTIGRAVITY_PORTABLE_HOME: owned('antigravity/home'),
    HOME: owned('antigravity/home'), XDG_CACHE_HOME: owned('antigravity/cache/xdg')};
  for (const create of [portableEnvironment, corepackEnvironment]) {
    for (const profile of [{}, google]) {
      const env = create(f.root, {...baseline, ...profile});
      assert.equal(env.NoDefaultCurrentDirectoryInExePath, '1');
      assert.equal(env.Path, undefined);
      assert.deepEqual(env.PATH.split(path.delimiter), ['tool/node', 'tool/bin', 'tool/python', 'tool/git/cmd',
        (profile === google ? 'antigravity/' : '') + 'cache/npm-prefix'].map(owned));
    }
  }
  fs.mkdirSync(owned('tool'), {recursive: true});
  fs.symlinkSync(f.base, owned('tool/linked'), process.platform === 'win32' ? 'junction' : 'dir');
  assert.throws(() => portableEnvironment(f.root, {PATH: owned('tool/linked')}), /must not contain links/);
});

test('offline npm run resolves a plain node command from the package, not cwd or inherited PATH', t => {
  const f = fixture(t);
  const win = process.platform === 'win32';
  const nodeDir = path.join(f.root, 'tool/node');
  fs.mkdirSync(nodeDir, {recursive: true});
  for (const directory of [f.base, f.cwd]) {
    fs.writeFileSync(path.join(directory, win ? 'node.cmd' : 'node'),
      win ? '@echo WRONG_INSTALL\r\n' : '#!/bin/sh\necho WRONG_INSTALL\n', {mode: 0o700});
  }
  // Only controlled files in a disposable package. Run the actual wrapper and
  // bundled npm lifecycle lookup without installing anything or using a registry.
  for (const marker of ['run-ai.ps1', 'env.ps1']) fs.writeFileSync(path.join(f.root, marker), '');
  fs.copyFileSync(path.join(repository, 'tool/node/portable-npm.js'), path.join(nodeDir, 'portable-npm.js'));
  fs.cpSync(npmPath, path.join(nodeDir, 'node_modules/npm'), {recursive: true});
  fs.copyFileSync(process.execPath, path.join(nodeDir, 'node.exe'));
  if (!win) fs.writeFileSync(path.join(nodeDir, 'node'), '#!/bin/sh\necho CURRENT_PACKAGE\n', {mode: 0o700});
  fs.writeFileSync(path.join(f.cwd, 'package.json'), JSON.stringify({
    name: 'offline-routing', version: '1.0.0', scripts: {check: 'node --version'},
  }));
  const env = {PATH: [f.base, '.', '', nodeDir].join(path.delimiter)};
  if (win) Object.assign(env, {SystemRoot: process.env.SystemRoot, ComSpec: process.env.ComSpec,
    PATHEXT: '.COM;.EXE;.BAT;.CMD', WINDIR: process.env.WINDIR});
  const result = require('node:child_process').spawnSync(process.execPath, [
    path.join(nodeDir, 'portable-npm.js'), 'npm', '--silent', '--offline',
    ...win ? [] : ['--script-shell=/bin/sh'], 'run', 'check',
  ], {cwd: f.cwd, env, encoding: 'utf8', timeout: 30000});
  assert.equal(result.status, 0, result.stderr);
  assert.equal(result.stdout.trim(), win ? process.version : 'CURRENT_PACKAGE');
});

test('npm and Corepack keep provider state separate even when package-local paths are stale', async t => {
  const f = fixture(t);
  const at = relative => path.resolve(f.root, relative);
  const google = {
    ANTIGRAVITY_PORTABLE_ROOT: f.root, ANTIGRAVITY_PORTABLE_HOME: at('antigravity/home'),
    HOME: at('antigravity/home'), XDG_CACHE_HOME: at('antigravity/cache/xdg'),
  };
  const codex = {CODEX_HOME: at('home')};
  for (const [side, relative] of [['codex', 'home-runtime'], ['google', 'antigravity/home']]) {
    fs.mkdirSync(at(relative), {recursive: true});
    fs.writeFileSync(at(relative + '/.npmrc'), 'tag=' + side + '\n');
  }
  const session = at('antigravity/tmp/' + 'a'.repeat(32));
  const googleCache = at('antigravity/cache/npm');
  for (const create of [portableEnvironment, corepackEnvironment]) {
    const expected = create(f.root, {...google, TEMP: session});
    const inherited = create(f.root, {...f.env, ...google, TEMP: session});
    for (const env of [expected, inherited]) {
      assert.equal(env.NPM_CONFIG_CACHE, googleCache);
      assert.equal(env.NPM_CONFIG_PREFIX, at('antigravity/cache/npm-prefix'));
      assert.equal(env.NPM_CONFIG_USERCONFIG, at('antigravity/home/.npmrc'));
      assert.equal(env.NPM_CONFIG_GLOBALCONFIG, path.join(googleCache, 'global.npmrc'));
      assert.equal(env.NODE_REPL_HISTORY, at('antigravity/home/.node_repl_history'));
      for (const key of ['TEMP', 'TMP', 'TMPDIR']) assert.equal(env[key], session);
      const npm = {...f, env};
      const cfg = await actualConfig(npm, plan(npm, 'npm', ['prefix']).args);
      assert.equal(cfg.get('tag'), 'google');
    }
    const back = create(f.root, {...inherited, ...codex});
    for (const [key, value] of Object.entries(f.env)) {
      if (typeof value === 'string' && path.isAbsolute(value) && key !== 'PATH')
        assert.equal(back[key], value, key);
    }
    const npm = {...f, env: back};
    assert.equal((await actualConfig(npm, plan(npm, 'npm', ['prefix']).args)).get('tag'), 'codex');
  }
});

test('wrapper keeps work files out of inherited tool state and restores home markers', async t => {
  const f = fixture(t);
  const at = relative => path.resolve(f.root, relative);
  const inherited = {NPM_CONFIG_CACHE: at('work/project-cache'), NPM_CONFIG_PREFIX: at('work/prefix'),
    NPM_CONFIG_USERCONFIG: at('work/notes.txt'), NPM_CONFIG_GLOBALCONFIG: at('work/global.txt'),
    NODE_REPL_HISTORY: at('work/history.txt'), HOME: at('home/skills'), TMPDIR: at('work'),
    YARN_CACHE_FOLDER: f.base, PNPM_HOME: f.base, Homedrive: 'old-drive', HomePath: 'old-user'};
  fs.writeFileSync(inherited.NPM_CONFIG_USERCONFIG, 'tag=workspace-notes\n');
  fs.mkdirSync(at('home-runtime'), {recursive:true});
  fs.writeFileSync(at('home-runtime/.npmrc'), 'tag=portable-profile\n');
  for (const create of [portableEnvironment, corepackEnvironment]) {
    const env = create(f.root, inherited);
    const npm = {...f, env};
    const cfg = await actualConfig(npm, plan(npm, 'npm', ['prefix']).args);
    assert.equal(cfg.get('tag'), 'portable-profile');
    for (const key of ['NPM_CONFIG_CACHE', 'NPM_CONFIG_PREFIX', 'NPM_CONFIG_USERCONFIG',
      'NPM_CONFIG_GLOBALCONFIG', 'NODE_REPL_HISTORY', 'HOME', 'TMPDIR'])
      assert.equal(env[key], f.env[key], key);
    for (const [profile, prefix] of [[env, ''], [create(f.root, {...inherited,
      ANTIGRAVITY_PORTABLE_ROOT: f.root, ANTIGRAVITY_PORTABLE_HOME: at('antigravity/home'),
      HOME: at('antigravity/home'), XDG_CACHE_HOME: at('antigravity/cache/xdg')}), 'antigravity/']]) {
      assert.equal(profile.PNPM_HOME, at(prefix + 'cache/pnpm'));
      assert.equal(profile.YARN_CACHE_FOLDER, at(prefix + 'cache/yarn'));
      assert.equal(profile.Homedrive, undefined);
      assert.equal(profile.HomePath, undefined);
      if (process.platform === 'win32') {
        assert.equal(profile.HOMEDRIVE + profile.HOMEPATH, profile.USERPROFILE);
      }
    }
  }
  assert.equal(fs.readFileSync(inherited.NPM_CONFIG_USERCONFIG, 'utf8'), 'tag=workspace-notes\n');
});

test('npm preserves the active Codex session and the automation runtime, not arbitrary work paths', t => {
  const f = fixture(t);
  const at = relative => path.resolve(f.root, relative);
  const temp = at('tmp/session-state-' + 'b'.repeat(32));
  for (const create of [portableEnvironment, corepackEnvironment]) {
    const state = {NPM_CONFIG_CACHE: path.join(temp, 'npm'), YARN_CACHE_FOLDER: path.join(temp, 'yarn'),
      XDG_CACHE_HOME: path.join(temp, 'xdg-cache'), NODE_REPL_HISTORY: path.join(temp, 'node-repl-history'),
      PNPM_STORE_DIR: path.join(temp, 'pnpm-store')};
    const runtime = at('cache/browser/runtime');
    const browser = {HOME: runtime, NPM_CONFIG_CACHE: path.join(runtime, 'npm-cache'),
      NPM_CONFIG_USERCONFIG: path.join(runtime, 'npmrc'), NPM_CONFIG_GLOBALCONFIG: path.join(runtime, 'npm-globalrc')};
    for (const input of [state, browser]) {
      const env = create(f.root, input);
      for (const [key, value] of Object.entries(input)) assert.equal(env[key], value, key);
    }
  }
});

test('Corepack canonicalizes only the explicit proxy and keeps the local bypass', t => {
  const f=fixture(t);
  const direct=corepackEnvironment(f.root,{NODE_USE_ENV_PROXY:'1'});
  assert.equal(direct.NODE_USE_ENV_PROXY,'0');
  const socks=corepackEnvironment(f.root,{all_proxy:'socks5h://127.0.0.1:10808',NO_PROXY:'127.0.0.1'});
  assert.equal(socks.NODE_USE_ENV_PROXY,'1');
  assert.equal(socks.HTTP_PROXY,'socks5://127.0.0.1:10808');
  assert.equal(socks.HTTPS_PROXY,'socks5://127.0.0.1:10808');
  assert.equal(socks.NO_PROXY,'127.0.0.1');
  const explicit=corepackEnvironment(f.root,{HTTP_PROXY:'http://127.0.0.1:1080',ALL_PROXY:'socks5h://127.0.0.1:10808'});
  assert.equal(explicit.HTTP_PROXY,'http://127.0.0.1:1080');
  assert.equal(explicit.HTTPS_PROXY,'socks5://127.0.0.1:10808');
  assert.throws(()=>corepackEnvironment(f.root,{HTTP_PROXY:'ftp://127.0.0.1:1'}));
  assert.throws(()=>corepackEnvironment(f.root,{HTTP_PROXY:'http://127.0.0.1:1',http_proxy:'http://127.0.0.1:2'}));
  assert.equal(portableEnvironment(f.root,{NODE_USE_ENV_PROXY:'1'}).NODE_USE_ENV_PROXY,undefined);
});
