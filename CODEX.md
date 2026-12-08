# Codex project instructions

## Goal and scope

- Build toward the document-guided analysis workflow in [README.md](README.md). Use the Marigold chatbot to verify retrieval infrastructure.
- Read [MEMORY.md](MEMORY.md) at the start of each session and follow its links when a task needs more detail. Record durable findings and corrections there after verification.
- Keep implementation status tied to evidence. Record a Slurm dry run, a healthy deployment, successful model calls, and an ingestion-to-answer test as distinct milestones.

## Stack and architecture

- Keep RAGFlow application changes on GitHub `main`. Keep the NYU runtime, launcher, and Python bridge on `codex/nyu-bursting`, checked out at `~/3033_proj-burst`.
- Run the current prototype on a single NYU HPC Bursting Slurm worker. Use the upstream RAGFlow v1.0.0 UI, API, and ingestion worker in SingularityCE containers.
- Use `start-ragflow-burst.sh` to bring up Ollama, MySQL, Elasticsearch, Silo object storage, Kvrocks, NATS, and RAGFlow. Keep web access through NYU OnDemand. Keep service traffic on loopback wherever the implementation supports it.
- Use `serve-models.sh` for Ollama startup or model downloads and `check-models.py` for HTTP smoke tests. Ollama listens on `127.0.0.1` with `OLLAMA_PORT` defaulting to `11434`. Register the printed URL in RAGFlow’s Model providers settings with `llama3.2:3b` for chat and `bge-m3:latest` for embeddings unless a task changes the stack.
- Use the RAGFlow Workflow Agent for the model and tool-calling loop. Run generated Python through the Bursting bridge. Retrieve the method and assumptions before mapping CSV columns. Ask for clarification when a required mapping is ambiguous. Execute code in an isolated environment and return the code, results, citations, and deviations. Use the same model and dataframe agent for both proposed Groq benchmark runs.

## Build and test

- Run these local checks from the repository root. The current checkout uses staged containers and has no separate build target.

  ```bash
  bash -n start-ragflow-burst.sh
  bash -n serve-models.sh
  bash -n run-dataframe-tool.sh
  bash start-ragflow-burst.sh --help
  python3 check-models.py --help
  python3 validate-ragflow-e2e.py --help
  ```

- Run deployment checks inside a Bursting compute allocation. Start the launcher, wait for its health check, and run `python3 check-models.py` on the same worker. When testing retrieval, follow the [README smoke test](README.md#run-the-retrieval-prototype-on-nyu-bursting) for document parsing, the cited answer, and the question with no answer in the guide. Report which checks you actually ran.
- For app upgrades, run the [candidate validation](README.md#validate-a-candidate-build-end-to-end) from the candidate worker. `python3 -m unittest discover -s tests` checks the validator with a temporary loopback HTTP server.

## Coding conventions

- Preserve Bash strict mode, quote variable expansions, and use arrays for commands with variable arguments. Preserve launcher cleanup, readiness checks, and actionable failure logs.
- Keep the Python health checker small and standard-library-only. Preserve nonzero exit status and identify the failing endpoint in error output.
- Keep image files, model weights, live datasets, credentials, and deployment state out of Git. Use `demo-knowledge.txt` or other synthetic inputs for checks.
- Update the README when user-facing commands or prerequisites change. Prefer minimal changes to the existing scripts and reuse the existing launch path.
