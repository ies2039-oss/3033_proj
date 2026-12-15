# Owner setup for the private Groq relay

Use your own Cloudflare account and a dedicated Groq project key. This step is separate from the professor's launch. It deploys a Cloudflare Worker. Only the Worker receives the upstream key. Cloudflare and Groq process prompts, retrieved text and tool output, so use shareable data only.

1. Set spending controls in the Groq account and verify access to both GPT-OSS models. Install Node.js 22 or newer, npm and OpenSSL on your own computer.
2. From the project root run `npx wrangler@4 login`, then `bash relay/deploy.sh 7`. Supply the Groq key at the hidden Wrangler prompt. The script creates a seven-day invitation and replaces any previous code. Use 1 to 30 days. Use a unique Worker name in [wrangler.toml](wrangler.toml) if that account already has an unrelated orchard-groq Worker.
3. Combine the deployed HTTPS workers.dev origin and the printed suffix into one line like `https://orchard-groq.YOUR-SUBDOMAIN.workers.dev#REVIEW_CODE`. Send it privately with the submission. Keep the invitation, deployment output and terminal screenshots out of GitHub. Test the invitation on a fresh worker before submission.
4. Revoke early with `cd relay && npx wrangler@4 secret delete REVIEW_CODE`. To renew, rerun the deployment and share the replacement invitation. An expired or revoked code stops live access. The recorded history remains available.

The review code grants metered inference to anyone holding it. The relay accepts only the two project models on a fixed endpoint and limits each request to 64 KiB and up to 4,096 completion tokens. The [Cloudflare rate limiter](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/) targets 20 requests per minute per location. This is approximate and cannot cap total charges. [Worker secrets](https://developers.cloudflare.com/workers/configuration/secrets/) hold the key, code and expiry. A reviewer's private scratch database holds the revocable code. Never substitute your Groq key for it.

Run `node --test relay/worker.test.mjs` locally to test access checks, model restrictions, streaming and error handling without spending tokens. A successful invitation check only verifies the relay's model list. Use the live smoke test in the tutorial to check upstream inference.
