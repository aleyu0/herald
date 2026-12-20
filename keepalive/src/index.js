const IMPORT_CRON = "0 13 * * *";

// A network failure throws, which marks the cron run as failed in the
// Cloudflare dashboard.
export default {
  async scheduled(controller, env) {
    const api = env.HERALD_API_URL.replace(/\/+$/, "");
    if (controller.cron === IMPORT_CRON) {
      await importOfficialEvents(api, env.IMPORT_SECRET);
    } else {
      await ping(api);
    }
  },
};

// Pings a public route that reads from Supabase, so one request keeps both
// Render awake and Supabase active.
async function ping(api) {
  const start = Date.now();
  const res = await fetch(`${api}/api/events`);
  await res.arrayBuffer();
  console.log(`${res.status} ${Date.now() - start}ms`);
}

async function importOfficialEvents(api, secret) {
  if (!secret) throw new Error("IMPORT_SECRET is not set");
  const res = await fetch(`${api}/internal/import-official`, {
    method: "POST",
    headers: { "X-Import-Secret": secret },
  });
  const body = await res.text();
  if (!res.ok) throw new Error(`Import failed: ${res.status} ${body.slice(0, 500)}`);
  console.log(`Import: ${body}`);
}
