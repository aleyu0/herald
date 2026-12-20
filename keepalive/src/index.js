// Pings a public route that reads from Supabase, so one request keeps both
// Render awake and Supabase active. A network failure throws, which marks the
// cron run as failed in the Cloudflare dashboard.
export default {
  async scheduled(controller, env) {
    const url = `${env.HERALD_API_URL.replace(/\/+$/, "")}/api/events`;
    const start = Date.now();
    const res = await fetch(url);
    await res.arrayBuffer();
    console.log(`${res.status} ${Date.now() - start}ms`);
  },
};
