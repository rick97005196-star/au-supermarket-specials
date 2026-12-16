// The update timer's rules (used by index.js, checked by test/timer.test.js).
//
// GitHub's own schedule skips most runs when GitHub is busy (only 4-6 of ~48 a day ran in the week
// of 5 Oct 2026), so this small Worker starts the "Weekly Specials Auto Update & Deploy" workflow
// on time instead. GitHub's own schedule stays switched on as a backup.
//
// Safety:
//   * No public web address: it only runs on its timer (workers_dev / preview_urls are off).
//   * The GitHub key it uses (secret GH_DISPATCH_TOKEN) is a fine-grained token for this one
//     repository with only "Actions: Read and write": it can start and list update runs, but it
//     cannot read or change the code, the data or any other secret.
//   * If an update is already waiting in the queue, it does not add another one
//     (unless that one has been stuck there for over an hour).
//
// Plan (Brisbane time, the same as the GitHub schedule):
//   Mon 00:00 - Tue 23:59   every hour, at :17
//   Wed 00:01               the weekly switch-over to next week's specials
//   Wed 00:07 - 11:57       every 10 minutes, so next week's specials are complete by the morning
//   Wed 12:17 - 23:47       every 30 minutes, at :17 and :47
//   Thu - Sun               twice a day, 10:17 and 22:17
// The Cloudflare timer fires at minutes 1, 7, 17, 27, 37, 47 and 57 of every hour; shouldRun() picks
// the times above.
//
// Catch-up mode (added 9 Dec 2026): while the new week's website lists are not completely read yet
// (Coles lets us read only ~5 pages per update), the update itself writes data/catch_up.json with
// needed=true. Then extra updates start at :07, :27 and :47 ("fast", every 20 minutes), or at :47 only
// ("hourly", e.g. while the Woolworths website is down), until every list is complete.

export const REPO = 'rick97005196-star/au-supermarket-specials';
export const WORKFLOW = 'auto_update.yml';

export function brisbaneTime(ms) {
  const t = new Date(ms + 10 * 3600 * 1000);     // Queensland has no daylight saving: always UTC+10
  return { day: t.getUTCDay(), hour: t.getUTCHours(), minute: t.getUTCMinutes() };
}

/** Why an update should start at this moment ('' = not now). */
export function shouldRun(ms) {
  const { day, hour, minute } = brisbaneTime(ms);
  if (day === 3 && hour === 0 && minute === 1) return 'Wednesday 00:01 weekly switch-over';
  if (day === 1 || day === 2) return minute === 17 ? 'Mon-Tue every hour' : '';
  if (day === 3 && hour < 12) return minute % 10 === 7 ? 'Wednesday morning every 10 minutes' : '';
  if (day === 3) return (minute === 17 || minute === 47) ? 'Wednesday afternoon every 30 minutes' : '';
  return (minute === 17 && (hour === 10 || hour === 22)) ? 'Thu-Sun twice a day' : '';
}

// Catch-up mode: data/catch_up.json in the (public) repository, written by scripts/catch_up.py
export const CATCH_UP_URL = `https://raw.githubusercontent.com/${REPO}/main/data/catch_up.json`;
export const CATCH_UP_MAX_AGE_MS = 12 * 3600 * 1000;   // an old file (updates stopped) is not trusted

/** Is this moment an extra catch-up time for this pace? */
export function catchUpSlot(ms, pace) {
  const { minute } = brisbaneTime(ms);
  if (pace === 'fast') return minute === 7 || minute === 27 || minute === 47;
  if (pace === 'hourly') return minute === 47;
  return false;
}

/** 'catch-up (...)' when catch-up mode asks for an update now, else ''. Never throws. */
export async function catchUpReason(ms, fetchImpl = fetch) {
  try {
    const r = await fetchImpl(`${CATCH_UP_URL}?t=${Math.floor(ms / 60000)}`, { headers: { 'User-Agent': 'au-specials-timer' } });
    if (!r.ok) return '';
    const c = await r.json();
    const updated = Date.parse(c.updated || '');
    if (!c.needed || Number.isNaN(updated) || ms - updated > CATCH_UP_MAX_AGE_MS) return '';
    return catchUpSlot(ms, c.pace) ? `catch-up (${(c.why || []).join('; ').slice(0, 200)})` : '';
  } catch (e) {
    console.log(`catch-up file not read (${e.message})`);
    return '';
  }
}

const WAITING = new Set(['queued', 'pending', 'waiting', 'requested']);
// A run that has waited this long is stuck on GitHub's side (on 7 Dec 2026 one run stayed "queued"
// for 30+ hours and the timer skipped every update because of it). Ignore such a run.
export const STUCK_AFTER_MS = 60 * 60 * 1000;

/** Is this run really waiting to start soon (not stuck)? Runs without a time count as waiting. */
export function isWaiting(run, ms) {
  if (!WAITING.has(run.status)) return false;
  const created = Date.parse(run.created_at || '');
  return Number.isNaN(created) || ms - created < STUCK_AFTER_MS;
}

function github(env, fetchImpl, path, init = {}) {
  return fetchImpl(`https://api.github.com/repos/${REPO}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'au-specials-timer',
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
    },
  });
}

/** One timer tick. Returns what happened (also written to the Worker log). */
export async function tick(ms, env, fetchImpl = fetch, retryWaitMs = 5000) {
  let reason = shouldRun(ms);
  if (!reason) {
    const { minute } = brisbaneTime(ms);
    if (minute === 7 || minute === 27 || minute === 47) reason = await catchUpReason(ms, fetchImpl);
  }
  if (!reason) return 'not a run time';
  if (!env.GH_DISPATCH_TOKEN) {
    console.log('GitHub key (GH_DISPATCH_TOKEN) not set yet - nothing started');
    return 'no key';
  }

  // Already an update waiting? Then that one will run with the newest data anyway.
  try {
    const r = await github(env, fetchImpl, `/actions/workflows/${WORKFLOW}/runs?per_page=10`);
    if (r.status === 401 || r.status === 403) {
      throw new Error(`GitHub refused the key (${r.status}) - it may have expired; make a new one`);
    }
    if (r.ok) {
      const runs = (await r.json()).workflow_runs || [];
      const stuck = runs.filter((run) => WAITING.has(run.status) && !isWaiting(run, ms));
      if (stuck.length) console.log(`${stuck.length} run(s) stuck in the queue for over an hour - ignored`);
      if (runs.some((run) => isWaiting(run, ms))) {
        console.log(`${reason}: an update is already waiting in the queue - not adding another`);
        return 'already queued';
      }
    }
  } catch (e) {
    if (String(e.message).startsWith('GitHub refused')) throw e;
    console.log(`could not check the queue (${e.message}) - starting the update anyway`);
  }

  let last = '';
  for (let attempt = 1; attempt <= 2; attempt++) {
    try {
      const r = await github(env, fetchImpl, `/actions/workflows/${WORKFLOW}/dispatches`, {
        method: 'POST',
        body: JSON.stringify({ ref: 'main', inputs: { source: 'cloudflare' } }),
      });
      if (r.status === 204) {
        console.log(`${reason}: update started`);
        return 'started';
      }
      last = `GitHub answered ${r.status}: ${(await r.text()).slice(0, 300)}`;
      if (r.status < 500) break;                  // 4xx: trying again will not help
    } catch (e) {
      last = `network problem: ${e.message}`;
    }
    if (attempt === 1) await new Promise((res) => setTimeout(res, retryWaitMs));
  }
  throw new Error(`${reason}: could not start the update - ${last}`);
}

// ---- The other scheduled jobs of this repository (added 16 Dec 2026) ----
// GitHub's own schedule started them many hours late or skipped them. Measured 9-16 Dec 2026:
//   * the daily data check (spot_check.yml), set for 09:43 Brisbane, ran between 20:00 and 03:00;
//   * the Chemist Warehouse new-catalogue watch (chemist_watch.yml), set for every 2 hours, ran 10 times
//     in 7 days instead of 84, so a new catalogue could wait half a day before it was read.
// The all-sites data health check (site_health.yml, every 3 hours) was added the same day.
// The official-page change watch (official_watch.yml, daily 06:17) was added the same day.
// This timer now starts them on time too. Their GitHub schedule stays as a backup: each of these
// workflows skips a scheduled run when this timer already started one recently (the "gate" job).
// Times are Brisbane time and must be minutes the timer fires (1, 7, 17, 27, 37, 47, 57).
export const EXTRA = [
  { workflow: 'spot_check.yml', why: 'daily data check (09:47)',
    at: (b) => b.hour === 9 && b.minute === 47 },
  { workflow: 'chemist_watch.yml', why: 'Chemist Warehouse new-catalogue watch (every 2 hours)',
    at: (b) => b.hour % 2 === 0 && b.minute === 57 },
  { workflow: 'chemist_site.yml', why: 'Chemist Warehouse product list and names (03:37, 19:37)',
    at: (b) => (b.hour === 3 || b.hour === 19) && b.minute === 37 },
  { workflow: 'regular_prices.yml', why: 'weekly regular prices (Thu-Fri 13:37 and 19:37, Sat-Sun 13:37)',
    at: (b) => b.minute === 37 && (((b.day === 4 || b.day === 5) && (b.hour === 13 || b.hour === 19))
      || ((b.day === 6 || b.day === 0) && b.hour === 13)) },
  { workflow: 'site_health.yml', why: 'all-sites data health check (every 3 hours: 01:27, 04:27 ... 22:27)',
    at: (b) => b.hour % 3 === 1 && b.minute === 27 },
  { workflow: 'official_watch.yml', why: 'official pages the guides cite: change watch (daily 06:17)',
    at: (b) => b.hour === 6 && b.minute === 17 },
];

/** The EXTRA jobs due at this moment. */
export function extraDue(ms) {
  const b = brisbaneTime(ms);
  return EXTRA.filter((x) => x.at(b));
}

/** Starts the EXTRA jobs due now (each one only when none of it is already waiting). Never throws for
 *  one job: every job is tried; problems are reported together at the end. Returns { workflow: result }. */
export async function tickExtra(ms, env, fetchImpl = fetch) {
  const due = extraDue(ms);
  const out = {};
  if (!due.length) return out;
  if (!env.GH_DISPATCH_TOKEN) {
    console.log('GitHub key (GH_DISPATCH_TOKEN) not set yet - nothing started');
    for (const x of due) out[x.workflow] = 'no key';
    return out;
  }
  const problems = [];
  for (const x of due) {
    try {
      const r = await github(env, fetchImpl, `/actions/workflows/${x.workflow}/runs?per_page=5`);
      if (r.ok && ((await r.json()).workflow_runs || []).some((run) => isWaiting(run, ms))) {
        console.log(`${x.why}: already waiting in the queue - not adding another`);
        out[x.workflow] = 'already queued';
        continue;
      }
      const d = await github(env, fetchImpl, `/actions/workflows/${x.workflow}/dispatches`, {
        method: 'POST',
        body: JSON.stringify({ ref: 'main' }),
      });
      if (d.status === 204) {
        console.log(`${x.why}: started`);
        out[x.workflow] = 'started';
      } else {
        out[x.workflow] = `GitHub answered ${d.status}`;
        problems.push(`${x.workflow}: GitHub answered ${d.status}: ${(await d.text()).slice(0, 200)}`);
      }
    } catch (e) {
      out[x.workflow] = `error: ${e.message}`;
      problems.push(`${x.workflow}: ${e.message}`);
    }
  }
  if (problems.length) throw new Error(`could not start: ${problems.join(' | ')}`);
  return out;
}

