# Alias domains go-live

`autonomy-ladder.com` and `autonomyladder.io` are standalone sites in this repo. They are not redirects to `autonomy-ladder.io`.

This file is the cutover. It does not change Cloudflare, Google Search Console, or Bing. Do those steps in the dashboards after this branch is merged and the production deploy is live.

## What the deploy serves

The Worker (`workers/leads.js`) and the Pages middleware (`functions/_middleware.js`) route on the `Host` header:

| Host | What the visitor gets | Canonical |
|---|---|---|
| `autonomy-ladder.io` | The existing site, from the repo root | `https://autonomy-ladder.io/...` |
| `autonomy-ladder.com` and `www.autonomy-ladder.com` | `sites/autonomy-ladder.com/` (A0–A4 explainer) | `https://autonomy-ladder.com/` |
| `autonomyladder.io` and `www.autonomyladder.io` | `sites/autonomyladder.io/` (board diagnostic) | `https://autonomyladder.io/` |

Each alias has its own `robots.txt`, `sitemap.xml`, `llms.txt`, `llms-full.txt`, and JSON-LD. Links to `autonomy-ladder.io` are normal links. A request for `/sites/...` on `autonomy-ladder.io` returns 404 so the alias files are not a second copy on the main host.

Shared files such as `/assets/site.css` and the favicon fall back to the repo root when the alias folder does not have its own copy.

## Remove the redirects first

Today both alias zones 301 to `autonomy-ladder.io`. A redirect that matches the hostname runs before the Worker, so the new pages never get a request until that rule is gone.

In each zone (`autonomy-ladder.com` and `autonomyladder.io`), including `www` if it has its own rule:

1. Open **Rules** → **Redirect Rules**, **Bulk Redirects**, and any legacy **Page Rules**.
2. Delete every rule whose destination is `autonomy-ladder.io` or `www.autonomy-ladder.io`.
3. Check **Rules** → **Overview** and **Redirect Rules** again so a second rule is not still matching the apex or `www`.

Do not replace those rules with a new redirect to `.io`. Do not add a redirect from these hosts to each other.

`www` may stay on the same site. The pages send a canonical to the apex, so Google and Bing can treat `www` as the same document. If you would rather redirect `www` to the apex, the target has to be `https://autonomy-ladder.com/` or `https://autonomyladder.io/`, not `autonomy-ladder.io`.

## Attach the hostnames

Add the hostnames to the same Cloudflare project that already serves `autonomy-ladder.io`. Confirm which project owns that domain under **Workers & Pages** before adding anything. Production traffic has to hit the build that contains `workers/leads.js` or `functions/_middleware.js`.

1. Open that project → **Settings** → **Domains & Routes** (Workers) or **Custom domains** (Pages).
2. Add custom domains:
   - `autonomy-ladder.com`
   - `www.autonomy-ladder.com`
   - `autonomyladder.io`
   - `www.autonomyladder.io`
3. If Cloudflare offers to create the DNS record, accept the proxied record (orange cloud). If a record already exists and conflicts, remove the old A, AAAA, or CNAME that pointed the name at the redirect, then add the custom domain again.
4. Leave SSL/TLS on **Full (strict)**. Do not pause the zone.

Wait until each custom domain shows as active, and until the production deployment that contains this code is the one those domains use.

## Confirm they are sites, not redirects

```bash
curl -sI https://autonomy-ladder.com/ | head -n 20
curl -s https://autonomy-ladder.com/ | grep -E 'canonical|og:url'
curl -sI https://autonomyladder.io/ | head -n 20
curl -s https://autonomyladder.io/ | grep -E 'canonical|og:url'
curl -sI https://autonomy-ladder.io/sites/autonomy-ladder.com/ | head -n 10
```

Expect `200` on both alias homepages, a canonical of `https://autonomy-ladder.com/` or `https://autonomyladder.io/`, and no `Location` header pointing at `autonomy-ladder.io`. The `/sites/...` URL on the main host should be `404`.

Also fetch each sitemap and robots file on its own host:

- `https://autonomy-ladder.com/robots.txt` and `https://autonomy-ladder.com/sitemap.xml`
- `https://autonomyladder.io/robots.txt` and `https://autonomyladder.io/sitemap.xml`

The sitemap line in each robots file must be that host's own sitemap. Training crawlers (`GPTBot`, `ClaudeBot`, `Google-Extended`, `Applebot-Extended`) stay disallowed. `Googlebot`, `Bingbot`, `OAI-SearchBot`, `ChatGPT-User`, `Claude-SearchBot`, `Claude-User`, `PerplexityBot`, and `Perplexity-User` stay allowed.

## Google Search Console

Add each apex as its own property. Do not use the Change of address tool toward `autonomy-ladder.io`. These are separate sites.

1. In [Google Search Console](https://search.google.com/search-console), add a **Domain** property for `autonomy-ladder.com`, then another for `autonomyladder.io`. A domain property covers `www` and both schemes.
2. Verify with the DNS TXT record Google shows. Add that TXT record on the matching Cloudflare zone. Do not reuse the `autonomy-ladder.io` verification file for these hosts.
3. After the property is verified, open **Sitemaps** and submit:
   - `https://autonomy-ladder.com/sitemap.xml`
   - `https://autonomyladder.io/sitemap.xml`
4. Use **URL inspection** on each homepage and request indexing. One homepage each is the whole sitemap.

## Bing Webmaster Tools

1. Open [Bing Webmaster Tools](https://www.bing.com/webmasters).
2. Add `https://autonomy-ladder.com/` and `https://autonomyladder.io/`. Importing from Search Console is enough if the Google properties above are already verified. Otherwise verify with the DNS TXT or CNAME Bing shows, on the matching Cloudflare zone.
3. Submit the same two sitemap URLs.

Bingbot is already allowed in each `robots.txt`. No extra crawler signup is required.

## AI search crawlers

No separate account is required. Once the hosts return `200` and the robots files above are live, the allowed search and assistant crawlers can read each site and its sitemap. The training crawlers remain blocked, matching `autonomy-ladder.io`.
