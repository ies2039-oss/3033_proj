# Project memory

This is the repository’s shared memory index. Keep the current checkpoint at the top and the index under roughly 200 lines. Link to topic notes when extra detail is needed. Codex is directed here by [AGENTS.md](AGENTS.md). Codex’s generated local memories live separately in its [local memory store](https://learn.chatgpt.com/docs/customization/memories).

## Current checkpoint · December 6, 2026

- The course proposal targets document-guided analysis of an uploaded CSV. RAGFlow and the Marigold Archive fixture are the retrieval prototype for that larger workflow.
- The project owner confirmed that RAGFlow was downloaded on NYU Bursting and a Slurm submission dry run worked. The earlier [deployment notes in Git](https://github.com/ies2039-oss/3033_proj/commit/73f0ae42b) report that Ollama’s chat and embedding APIs answered during staging. Rerun those checks on the next allocation.
- Job `60144` on `b-10-190` passed RAGFlow’s live dependency health check. After correcting the proxy allowlist, Chrome Guest rendered the OnDemand sign-in page. The next milestone is to configure the model providers, parse [demo-knowledge.txt](demo-knowledge.txt), and check the cited answer and the missing-answer case. The dataframe agent, isolated execution, and evaluation are still planned.

## Bursting discoveries

- The submission dry run used `n2c48m24` with `--cpus-per-task=4 --mem=20G`. The earlier deployment notes recorded that Slurm estimated a 24-CPU node allocation. Use the resources reported by the live job when debugging.
- Bursting compute storage is separate from Torch storage. Reuse `/scratch/$USER/ragflow-burst` for staged images, model weights, and persistent state. The launcher refuses a second instance using the same state directory.
- The launcher prints the worker-specific OnDemand URL and per-service log directory. A healthy job can still return 403 if its web listener rejects the OnDemand proxy. On December 6, `web.log` showed requests from `10.144.0.50` (`ood-burst-1`) rejected by the allowlist, which had only `10.144.0.49` (`ood-burst-2`). Adding both exact addresses and reloading Nginx restored access. The portal hostname’s DNS answer differed from the reverse proxy source address. The launcher supports a single verified address override via `RAGFLOW_OOD_PROXY_IP`.
- For model errors, run [check-models.py](check-models.py) on the worker itself before testing the RAGFlow provider. If weights are missing, use the pull command printed by the launcher so the client and server share the same model cache.

## Reference

- [Setup and retrieval smoke test](README.md#run-the-retrieval-prototype-on-nyu-bursting)
- [Stack, commands, and implementation conventions](CODEX.md)
- [Planned evaluation](README.md#planned-evaluation)
