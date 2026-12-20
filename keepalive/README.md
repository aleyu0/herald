# Herald keep-alive

A Cloudflare Worker that requests `/api/events` on the Herald backend every 10 minutes. That route reads from Supabase, so each request keeps both Render awake and Supabase active. It needs no secrets.

## Deploy

1. In `wrangler.jsonc`, set `HERALD_API_URL` to your Render URL.
2. From this folder, run:

   ```bash
   npx wrangler login
   npx wrangler deploy
   ```

Run `npx wrangler deploy` again after any change. A new cron schedule can take up to 15 minutes to take effect.

## Check that it runs

In the Cloudflare dashboard, go to **Workers & Pages** and open `herald-keepalive`.

- **Settings > Trigger Events** shows the cron schedule, and **View events** lists past runs.
- **Logs** shows one line per run with the status code and time taken, such as `200 412ms`.

A `200` means Render and Supabase both responded. A `5xx` usually means the backend is failing or can't reach Supabase. A failed run means the Worker couldn't reach the URL at all.

To watch runs live, use `npx wrangler tail`.

## Stop it

Run `npx wrangler delete` from this folder.
