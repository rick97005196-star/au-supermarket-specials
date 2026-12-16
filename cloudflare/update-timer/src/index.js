// Cloudflare Worker "au-specials-timer": starts the GitHub update on time.
// All rules are in timer.js. Only the Worker itself may be exported from this file.
import { tick, tickExtra } from './timer.js';

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(tick(event.scheduledTime, env));          // the specials update
    ctx.waitUntil(tickExtra(event.scheduledTime, env));     // the other scheduled jobs, on time
  },
};
