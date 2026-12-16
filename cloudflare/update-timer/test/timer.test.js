// Checks for the update timer: run with  node --test cloudflare/update-timer/test/
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { shouldRun, tick, brisbaneTime, REPO, WORKFLOW, catchUpSlot, CATCH_UP_URL, EXTRA, extraDue, tickExtra } from '../src/timer.js';

const MIN = 60 * 1000;
// Brisbane time -> UTC milliseconds
const bne = (y, mo, d, h, mi) => Date.UTC(y, mo - 1, d, h, mi) - 10 * 3600 * 1000;

test('Brisbane time is UTC+10 all year (no daylight saving)', () => {
  assert.deepEqual(brisbaneTime(bne(2026, 10, 7, 0, 1)), { day: 3, hour: 0, minute: 1 });
  assert.deepEqual(brisbaneTime(bne(2026, 1, 15, 23, 59)), { day: 4, hour: 23, minute: 59 });
});

test('the plan for a whole week (Mon 5 Oct - Sun 11 Oct 2026, Brisbane)', () => {
  const perDay = {};
  const times = [];
  for (let t = bne(2026, 10, 5, 0, 0); t < bne(2026, 10, 12, 0, 0); t += MIN) {
    if (!shouldRun(t)) continue;
    const b = new Date(t + 10 * 3600 * 1000);
    const key = b.toISOString().slice(0, 10);
    perDay[key] = (perDay[key] || 0) + 1;
    times.push(b.toISOString().slice(0, 16));
  }
  assert.deepEqual(perDay, {
    '2026-10-05': 24, '2026-10-06': 24,                     // Mon, Tue: every hour
    '2026-10-07': 97,                                        // Wed: 00:01 + 72 in the morning + 24 after noon
    '2026-10-08': 2, '2026-10-09': 2, '2026-10-10': 2, '2026-10-11': 2,
  });
  assert.ok(times.includes('2026-10-07T00:01'), 'Wednesday 00:01 switch-over');
  assert.ok(times.includes('2026-10-05T00:17'), 'Monday starts at 00:17');
  assert.ok(!times.includes('2026-10-05T00:47'), 'Monday is every hour, not every 30 minutes');
  assert.ok(times.includes('2026-10-07T00:07') && times.includes('2026-10-07T03:27') && times.includes('2026-10-07T11:57'),
    'Wednesday morning every 10 minutes');
  assert.ok(!times.includes('2026-10-07T12:07') && times.includes('2026-10-07T12:17'), 'Wednesday afternoon every 30 minutes');
  assert.ok(times.includes('2026-10-07T23:47'), 'Wednesday ends at 23:47');
  assert.ok(!times.includes('2026-10-08T00:17'), 'Thursday is not every 30 minutes');
  assert.deepEqual(times.filter((x) => x.startsWith('2026-10-09')), ['2026-10-09T10:17', '2026-10-09T22:17']);
  assert.ok(!times.includes('2026-10-06T00:01') && !times.includes('2026-10-08T00:01'), '00:01 only on Wednesday');
});

test('every run time is a minute the Cloudflare timer actually fires (1, 7, 17, 27, 37, 47, 57)', () => {
  const cfg = readFileSync(new URL('../wrangler.jsonc', import.meta.url), 'utf8');
  assert.match(cfg, /"crons":\s*\["1,7,17,27,37,47,57 \* \* \* \*"\]/);
  for (let t = bne(2026, 10, 5, 0, 0); t < bne(2026, 10, 12, 0, 0); t += MIN) {
    if (shouldRun(t)) assert.ok([1, 7, 17, 27, 37, 47, 57].includes(new Date(t).getUTCMinutes()));
  }
});

test('index.js exports only the Worker (Cloudflare refuses to start otherwise)', () => {
  const src = readFileSync(new URL('../src/index.js', import.meta.url), 'utf8');
  assert.equal((src.match(/^export\b/gm) || []).length, 1);
  assert.match(src, /^export default \{/m);
  assert.match(src, /async scheduled\(event, env, ctx\)/);
  assert.doesNotMatch(src, /async fetch\(/, 'no web page handler');
});

test('the Worker has no public web address', () => {
  const cfg = readFileSync(new URL('../wrangler.jsonc', import.meta.url), 'utf8');
  assert.match(cfg, /"workers_dev":\s*false/);
  assert.match(cfg, /"preview_urls":\s*false/);
  assert.doesNotMatch(cfg, /"routes?"\s*:/);
});

// ---- tick() with a pretend GitHub ----
const RUN_TIME = bne(2026, 10, 6, 9, 17);            // Tuesday 09:17 -> a run time
function fakeGitHub(answers) {
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    calls.push({ url, init });
    const a = answers.shift();
    if (a instanceof Error) throw a;
    return new Response(a.body === undefined ? null : JSON.stringify(a.body), { status: a.status });
  };
  return { calls, fetchImpl };
}
const env = { GH_DISPATCH_TOKEN: 'test-key' };
const quiet = (fn) => async () => {
  const log = console.log; console.log = () => {};
  try { await fn(); } finally { console.log = log; }
};

test('not a run time: GitHub is not contacted', quiet(async () => {
  const g = fakeGitHub([]);
  assert.equal(await tick(bne(2026, 10, 6, 9, 30), env, g.fetchImpl), 'not a run time');
  assert.equal(g.calls.length, 0);
}));

test('no key yet: nothing is started', quiet(async () => {
  const g = fakeGitHub([]);
  assert.equal(await tick(RUN_TIME, {}, g.fetchImpl), 'no key');
  assert.equal(g.calls.length, 0);
}));

test('starts the update on the main branch, marked as coming from the timer', quiet(async () => {
  const g = fakeGitHub([
    { status: 200, body: { workflow_runs: [{ status: 'completed' }, { status: 'in_progress' }] } },
    { status: 204 },
  ]);
  assert.equal(await tick(RUN_TIME, env, g.fetchImpl), 'started');
  assert.equal(g.calls.length, 2);
  const post = g.calls[1];
  assert.equal(post.url, `https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches`);
  assert.equal(post.init.method, 'POST');
  assert.deepEqual(JSON.parse(post.init.body), { ref: 'main', inputs: { source: 'cloudflare' } });
  assert.equal(post.init.headers.Authorization, 'Bearer test-key');
}));

test('an update already waiting: no second one is added', quiet(async () => {
  for (const status of ['queued', 'pending', 'waiting', 'requested']) {
    const g = fakeGitHub([{ status: 200, body: { workflow_runs: [{ status: 'in_progress' }, { status }] } }]);
    assert.equal(await tick(RUN_TIME, env, g.fetchImpl), 'already queued');
    assert.equal(g.calls.length, 1);
  }
}));

test('a run stuck in the queue for over an hour does not block new updates', quiet(async () => {
  const old = new Date(RUN_TIME - 30 * 60 * MIN).toISOString();
  const g = fakeGitHub([
    { status: 200, body: { workflow_runs: [{ status: 'queued', created_at: old }, { status: 'completed' }] } },
    { status: 204 },
  ]);
  assert.equal(await tick(RUN_TIME, env, g.fetchImpl), 'started');
  assert.equal(g.calls.length, 2);
}));

test('a run queued 5 minutes ago still counts as waiting', quiet(async () => {
  const recent = new Date(RUN_TIME - 5 * MIN).toISOString();
  const g = fakeGitHub([{ status: 200, body: { workflow_runs: [{ status: 'queued', created_at: recent }] } }]);
  assert.equal(await tick(RUN_TIME, env, g.fetchImpl), 'already queued');
}));

test('expired or wrong key: reported as an error, nothing started', quiet(async () => {
  const g = fakeGitHub([{ status: 401, body: { message: 'Bad credentials' } }]);
  await assert.rejects(tick(RUN_TIME, env, g.fetchImpl), /refused the key \(401\)/);
  assert.equal(g.calls.length, 1);
}));

test('GitHub hiccup: tries once more, then succeeds', quiet(async () => {
  const g = fakeGitHub([
    { status: 200, body: { workflow_runs: [] } },
    { status: 502, body: { message: 'Bad gateway' } },
    { status: 204 },
  ]);
  assert.equal(await tick(RUN_TIME, env, g.fetchImpl, 1), 'started');
  assert.equal(g.calls.length, 3);
}));

test('queue check fails (network): still starts the update', quiet(async () => {
  const g = fakeGitHub([new Error('timeout'), { status: 204 }]);
  assert.equal(await tick(RUN_TIME, env, g.fetchImpl, 1), 'started');
}));

test('GitHub keeps failing: reported as an error after two tries', quiet(async () => {
  const g = fakeGitHub([
    { status: 200, body: { workflow_runs: [] } },
    { status: 500, body: {} },
    new Error('connection reset'),
  ]);
  await assert.rejects(tick(RUN_TIME, env, g.fetchImpl, 1), /could not start the update - network problem/);
}));

test('a rejected request (422) is not repeated', quiet(async () => {
  const g = fakeGitHub([
    { status: 200, body: { workflow_runs: [] } },
    { status: 422, body: { message: 'Unexpected inputs provided' } },
  ]);
  await assert.rejects(tick(RUN_TIME, env, g.fetchImpl, 1), /GitHub answered 422/);
  assert.equal(g.calls.length, 2);
}));

// ---- catch-up mode (data/catch_up.json) ----
const THU_0907 = bne(2026, 12, 10, 9, 7);            // Thursday 09:07: not a normal run time
const THU_0947 = bne(2026, 12, 10, 9, 47);
const fresh = (ms) => new Date(ms - 10 * MIN).toISOString();

test('catch-up fast: an extra update at :07 / :27 / :47 while lists are incomplete', quiet(async () => {
  assert.equal(shouldRun(THU_0907), '');
  const g = fakeGitHub([
    { status: 200, body: { needed: true, pace: 'fast', why: ['Coles 其他特價讀到第 40 / 150 頁'], updated: fresh(THU_0907) } },
    { status: 200, body: { workflow_runs: [] } },
    { status: 204 },
  ]);
  assert.equal(await tick(THU_0907, env, g.fetchImpl), 'started');
  assert.equal(g.calls[0].url.startsWith(CATCH_UP_URL), true);
  assert.equal(g.calls.length, 3);
}));

test('catch-up hourly: only at :47', quiet(async () => {
  const body = { needed: true, pace: 'hourly', why: ['Woolworths down'], updated: fresh(THU_0907) };
  let g = fakeGitHub([{ status: 200, body }]);
  assert.equal(await tick(THU_0907, env, g.fetchImpl), 'not a run time');
  assert.equal(g.calls.length, 1);
  g = fakeGitHub([{ status: 200, body: { ...body, updated: fresh(THU_0947) } }, { status: 200, body: { workflow_runs: [] } }, { status: 204 }]);
  assert.equal(await tick(THU_0947, env, g.fetchImpl), 'started');
}));

test('catch-up off, old file or unreadable file: no extra update', quiet(async () => {
  for (const a of [
    { status: 200, body: { needed: false, pace: '', why: [], updated: fresh(THU_0907) } },
    { status: 200, body: { needed: true, pace: 'fast', why: ['x'], updated: new Date(THU_0907 - 13 * 60 * MIN).toISOString() } },
    { status: 404, body: 'Not Found' },
    new Error('network down'),
  ]) {
    const g = fakeGitHub([a]);
    assert.equal(await tick(THU_0907, env, g.fetchImpl), 'not a run time');
    assert.equal(g.calls.length, 1);
  }
}));

test('catch-up slots', () => {
  assert.equal(catchUpSlot(THU_0907, 'fast'), true);
  assert.equal(catchUpSlot(bne(2026, 12, 10, 9, 17), 'fast'), false);
  assert.equal(catchUpSlot(THU_0907, 'hourly'), false);
  assert.equal(catchUpSlot(THU_0947, 'hourly'), true);
  assert.equal(catchUpSlot(THU_0947, ''), false);
});

// ---- the other scheduled jobs (EXTRA) ----
test('the other jobs over a whole week: right times, all on minutes the timer fires', () => {
  const runs = {};
  for (let t = bne(2026, 12, 14, 0, 0); t < bne(2026, 12, 21, 0, 0); t += MIN) {
    for (const x of extraDue(t)) {
      assert.ok([1, 7, 17, 27, 37, 47, 57].includes(new Date(t).getUTCMinutes()), `${x.workflow} at a timer minute`);
      (runs[x.workflow] = runs[x.workflow] || []).push(new Date(t + 10 * 3600 * 1000).toISOString().slice(0, 16));
    }
  }
  assert.equal(runs['spot_check.yml'].length, 7);
  assert.ok(runs['spot_check.yml'].every((x) => x.endsWith('T09:47')));
  assert.equal(runs['chemist_watch.yml'].length, 7 * 12);
  assert.equal(runs['chemist_site.yml'].length, 14);
  assert.deepEqual(runs['regular_prices.yml'], [
    '2026-12-17T13:37', '2026-12-17T19:37', '2026-12-18T13:37', '2026-12-18T19:37',
    '2026-12-19T13:37', '2026-12-20T13:37',
  ]);
  assert.equal(runs['site_health.yml'].length, 7 * 8);
  assert.deepEqual(runs['site_health.yml'].slice(0, 8).map((x) => x.slice(11)),
    ['01:27', '04:27', '07:27', '10:27', '13:27', '16:27', '19:27', '22:27']);
  assert.equal(runs['official_watch.yml'].length, 7);
  assert.ok(runs['official_watch.yml'].every((x) => x.endsWith('T06:17')));
  for (const x of EXTRA) assert.notEqual(x.workflow, WORKFLOW, 'the specials update keeps its own plan');
});

test('every EXTRA workflow exists and can be started by hand (workflow_dispatch) with a backup gate', () => {
  for (const x of EXTRA) {
    const yml = readFileSync(new URL(`../../../.github/workflows/${x.workflow}`, import.meta.url), 'utf8');
    assert.match(yml, /workflow_dispatch:/, `${x.workflow} accepts a start from the timer`);
    assert.match(yml, /^\s+gate:/m, `${x.workflow} skips its late GitHub schedule when the timer already ran it`);
  }
});

const SPOT = bne(2026, 12, 16, 9, 47);
test('EXTRA: starts a due job on main', quiet(async () => {
  const g = fakeGitHub([{ status: 200, body: { workflow_runs: [{ status: 'completed' }] } }, { status: 204 }]);
  assert.deepEqual(await tickExtra(SPOT, env, g.fetchImpl), { 'spot_check.yml': 'started' });
  assert.equal(g.calls[1].url, `https://api.github.com/repos/${REPO}/actions/workflows/spot_check.yml/dispatches`);
  assert.deepEqual(JSON.parse(g.calls[1].init.body), { ref: 'main' });
}));

test('EXTRA: nothing due, GitHub not contacted', quiet(async () => {
  const g = fakeGitHub([]);
  assert.deepEqual(await tickExtra(bne(2026, 12, 16, 9, 17), env, g.fetchImpl), {});
  assert.equal(g.calls.length, 0);
}));

test('EXTRA: already waiting is not added twice; no key starts nothing', quiet(async () => {
  let g = fakeGitHub([{ status: 200, body: { workflow_runs: [{ status: 'queued', created_at: new Date(SPOT - 2 * MIN).toISOString() }] } }]);
  assert.deepEqual(await tickExtra(SPOT, env, g.fetchImpl), { 'spot_check.yml': 'already queued' });
  g = fakeGitHub([]);
  assert.deepEqual(await tickExtra(SPOT, {}, g.fetchImpl), { 'spot_check.yml': 'no key' });
  assert.equal(g.calls.length, 0);
}));

test('EXTRA: one job failing still tries the others, then reports the failure', quiet(async () => {
  const t = bne(2026, 12, 17, 19, 37);                // Thu 19:37: chemist_site and regular_prices both due
  assert.deepEqual(extraDue(t).map((x) => x.workflow), ['chemist_site.yml', 'regular_prices.yml']);
  const g = fakeGitHub([
    new Error('timeout'),                               // chemist_site queue check
    { status: 200, body: { workflow_runs: [] } }, { status: 204 },   // regular_prices
  ]);
  await assert.rejects(tickExtra(t, env, g.fetchImpl), /chemist_site.yml: timeout/);
  assert.equal(g.calls.length, 3);
}));

