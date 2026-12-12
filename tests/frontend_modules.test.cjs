const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');
const root = path.resolve(__dirname, '..');
const read = name => fs.readFileSync(path.join(root, 'app/static', name), 'utf8');

test('shared formatting and result rendering work together and escape model text', () => {
  const context = vm.createContext({});
  vm.runInContext(read('ui-utils.js') + '\n' + read('tool-results.js'), context);
  assert.equal(context.escapeHtml('<img "x">&'), '&lt;img &quot;x&quot;&gt;&amp;');
  assert.equal(context.formatBytes(1024), '1.0 KB');
  assert.equal(context.initials('Demo Student'), 'DS');
  const rendered = context.renderToolResult('tutoring-chatbot', {
    answer: '<script>unsafe</script>', grounded: true, hints: [],
    retrieved_passages: [], follow_up_question: '',
  }, 'ollama');
  assert.match(rendered, /&lt;script&gt;/);
  assert.doesNotMatch(rendered, /<script>/);
});

test('API module attaches current authentication and preserves JSON/204 handling', async () => {
  const requests = [];
  const context = vm.createContext({
    state: {token: 'fixture-token'}, Response,
    fetch: async (url, options) => {
      requests.push({url, options});
      return url === '/empty' ? new Response(null, {status: 204}) : Response.json({ok: true});
    },
  });
  vm.runInContext(read('api-client.js'), context);
  assert.equal((await context.api('/test')).ok, true);
  assert.equal(requests[0].options.headers.Authorization, 'Bearer fixture-token');
  assert.equal(await context.api('/empty'), null);
});

test('expired session logs out only the account that initiated the request', async () => {
  let logouts = 0;
  const context = vm.createContext({
    state: {token: 'old-token'}, Response,
    fetch: async () => new Response(null, {status: 401}),
    logout: () => { logouts++; },
  });
  vm.runInContext(read('api-client.js'), context);
  await assert.rejects(context.api('/private'), /session expired/);
  assert.equal(logouts, 1);
  context.fetch = async () => {
    context.state.token = 'new-token';
    return new Response(null, {status: 401});
  };
  await assert.rejects(context.api('/private'), /session expired/);
  assert.equal(logouts, 1);
});

test('login and shared campus failures do not log out the local account', async () => {
  let logouts = 0;
  const context = vm.createContext({
    state: {token: 'fixture-token'}, Response,
    fetch: async () => Response.json({detail: 'Denied'}, {status: 401}),
    logout: () => { logouts++; },
  });
  vm.runInContext(read('api-client.js'), context);
  for (const url of ['/api/auth/login', '/api/campus/status']) {
    await assert.rejects(context.api(url), /Denied/);
  }
  assert.equal(logouts, 0);
});

test('offline requests notify the UI without deleting saved chats', async () => {
  let offline = false;
  const context = vm.createContext({
    state: {token: 'fixture-token'}, fetch: async () => { throw new Error('offline'); },
    markBackendOffline: () => { offline = true; },
  });
  vm.runInContext(read('api-client.js'), context);
  await assert.rejects(context.api('/private'), /saved chats have not been deleted/);
  assert.equal(offline, true);
});

test('queued chat polling retains progress callbacks and returns the completed result', async () => {
  const requests = [], progress = [], taskIds = [];
  const context = vm.createContext({
    state: {token: 'fixture-token'}, Response, Date,
    setTimeout: resolve => resolve(),
    fetch: async (url, options) => {
      requests.push({url, options});
      return requests.length === 1
        ? Response.json({task_id: 'fixture-job'}, {status: 202})
        : Response.json({status: 'completed', progress: {stage: 'completed'}, result: {ok: true}});
    },
  });
  vm.runInContext(read('api-client.js'), context);
  const result = await context.api('/api/assistant/messages', {
    method: 'POST', body: '{}', onProgress: item => progress.push(item), onTask: id => taskIds.push(id),
  });
  assert.equal(result.ok, true);
  assert.equal(requests[0].url, '/api/web/tasks/assistant');
  assert.equal(requests[1].url, '/api/web/tasks/fixture-job');
  assert.equal(requests[0].options.onProgress, undefined);
  assert.deepEqual(taskIds, ['fixture-job']);
  assert.equal(progress.length, 2);
});

test('hosted website sends AI requests to the PC origin and keeps the rest on the website', async () => {
  const requests = [];
  let pc = {online: true, url: 'https://quiet-river.trycloudflare.com', ready: true};
  const context = vm.createContext({
    window: {IALP_SPLIT: true}, state: {token: 'fixture-token'}, Response, Date,
    document: {dispatchEvent: () => {}}, CustomEvent: class { constructor(type, init) { this.detail = init.detail; } },
    fetch: async (url, options) => {
      requests.push(url);
      if (url === '/api/ai-backend') return Response.json(pc);
      return Response.json({ok: true});
    },
  });
  vm.runInContext(read('backend-routing.js') + '\n' + read('api-client.js'), context);
  await context.api('/api/courses');
  await context.api('/api/llm/settings');
  assert.deepEqual(requests, ['/api/courses', '/api/ai-backend', 'https://quiet-river.trycloudflare.com/api/llm/settings']);
  pc = {online: false, url: '', stage: 'The AI PC is offline.'};
  await context.refreshAiBackend(true);
  await assert.rejects(context.api('/api/llm/settings'), /AI PC is offline/);
  assert.equal((await context.api('/api/courses')).ok, true);
});
