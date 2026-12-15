# Research deployment notes

For the public demo, use the [tutorial](README.md). These instructions refer to the older owner-managed environment and the Marigold prototype.

## Run the retrieval prototype on NYU Bursting

You need access to NYU HPC Bursting and its OnDemand Jupyter service. The launcher uses Bash, SingularityCE, and Python 3 on the allocated Linux worker.

Use `~/3033_proj-burst` as the course project directory on Bursting. It contains the launch scripts, model checker, and demo document. The [`main` branch](https://github.com/ies2039-oss/3033_proj/tree/main) holds RAGFlow application source. Keep that checkout separate from this deployment directory. The launcher uses `/scratch/$USER/ragflow-burst` for container images, model weights, and persistent app state.

1. In a Bursting terminal, clone the course project into your home directory:

   ```bash
   git clone --single-branch --branch codex/nyu-bursting \
     https://github.com/ies2039-oss/3033_proj.git ~/3033_proj-burst
   ```

   If GitHub access is unavailable from Bursting, create `~/3033_proj-burst` and use JupyterLab to upload `start-ragflow-burst.sh` and `serve-models.sh` from your local checkout. Keep the two scripts side by side. Copy `check-models.py` there for the optional model checks, and keep `demo-knowledge.txt` available to upload in the UI.
2. Stage the container images in `/scratch/$USER/ragflow-burst/images`. The launcher expects `ragflow-v1.0.0.sif`, `mysql.sif`, `search.sif` (Elasticsearch), `silo.sif`, `kvrocks.sif`, `nats.sif`, and `ollama.sif`. If you are using the existing staged deployment, reuse its images and model cache. See the [RAGFlow v1.0.0 documentation](https://ragflow.io/docs/v1.0.0/) and [NYU container guide](https://services.rt.nyu.edu/docs/hpc/containers/intro/) for staging components on a fresh account.
3. In Bursting OnDemand, start a Jupyter allocation on `n2c48m24` with `--cpus-per-task=4 --mem=20G`. Open a terminal on that worker and run:

   ```bash
   cd ~/3033_proj-burst
   bash start-ragflow-burst.sh
   ```

   Open the OnDemand URL printed after the health check passes and keep the terminal running. Pass the staging directory as the first argument if you use a different path. If the URL shows **403 Forbidden** after the health check passes, check `web.log` in the printed startup log directory. An `access forbidden by rule` message identifies the proxy address that Nginx rejected. The launcher allows both verified NYU OnDemand proxies. Use `RAGFLOW_OOD_PROXY_IP` to override the list if NYU changes the proxy and you have verified its address.

   Ollama listens on `127.0.0.1:11434` by default. To use a different port, run `OLLAMA_PORT=11435 bash start-ragflow-burst.sh`.
4. If either model is missing, run the `serve-models.sh pull` command printed by the launcher in a second terminal on the same worker. Registry access is needed for the download unless the weights are already staged. Run `python3 ~/3033_proj-burst/check-models.py` from that worker to check the chat and embedding endpoints independently. For a custom port, pass `--base-url` with the printed Ollama URL.
5. In RAGFlow, open **User settings → Model providers → Ollama** and enter the **Ollama base URL** printed by the launcher. Select `llama3.2:3b` for chat and `bge-m3:latest` for embeddings. Create a dataset named `Marigold Archive`, upload [the demo document](demo-knowledge.txt), and enable **Parse on creation** before saving. If you already uploaded with that option off, select the document and click **Run**. Wait for parsing to succeed and check that the file has chunks. Create a chat assistant using that dataset and enable **Show citations**.
6. Ask “When does the Marigold Archive open on Tuesdays?” Expect **10:15 a.m.** with a citation to the guide. Then ask “How much is admission?” Expect the assistant to say the guide lacks that information.

## Run the Python bridge on Bursting

The Agent node in RAGFlow retrieves the methodology, writes Python, and interprets the tool output. [bursting_python_bridge.py](bursting_python_bridge.py) runs that Python on the active worker. Upload CSVs to `~/3033_proj-burst` in JupyterLab and refer to them by filename. Both workflows discover new files on each tool call. If a name exists in the project and staged input directories, the project copy takes precedence. Use a separate terminal from the RAGFlow launcher for the initial setup below.

```bash
cd ~/3033_proj-burst
runner_env="/scratch/$USER/ragflow-burst/dataframe-venv"
csv_dir="/scratch/$USER/ragflow-burst/analysis-inputs"
install -d -m 700 "$csv_dir"
/share/apps/pyenv/py3.9/bin/python3.9 -m venv "$runner_env"
"$runner_env/bin/python" -m pip install --no-cache-dir numpy==2.0.2 pandas==2.3.3 matplotlib==3.9.4 scikit-learn==1.6.1
MPLBACKEND=Agg MPLCONFIGDIR="$runner_env/matplotlib-cache" \
  "$runner_env/bin/python" -c 'import matplotlib.font_manager'
cp manufacturing.csv "$csv_dir/"
python3 bursting_python_bridge.py --data-dir "$csv_dir" --python-env "$runner_env" --inspect manufacturing.csv
printf '%s\n' 'print(df.describe(include="all").to_string())' |
  python3 bursting_python_bridge.py --data-dir "$csv_dir" --python-env "$runner_env" --run manufacturing.csv
```

Each call starts a fresh sandbox with a read-only copy of the selected CSV, `df` and `pd`. Both `/input.csv` and the selected CSV's basename resolve to that copy. It returns stdout, stderr, and the execution status. The worker needs Bubblewrap, libseccomp, and `prlimit`. Availability of statistical libraries depends on the worker's Python environment.

For plots, use Matplotlib with `save_plot(fig)` inside `run_python`. The bridge uses the headless Agg backend and mounts the prebuilt font cache read-only so Matplotlib can start with the sandbox's process and thread restrictions. It can return one PNG up to 64 KiB per successful call. Start with a small figure, such as `figsize=(5, 3)`. The plot-enabled RAGFlow API stores the PNG as an authenticated artifact and attaches it to the agent answer. Both the updated bridge and the plot-enabled API are required for inline charts.

## Enable dataframe tools in the RAGFlow workflow

The RAGFlow workflow hooks and tool definitions live on [`main`](https://github.com/ies2039-oss/3033_proj/tree/main/internal/agent/component). This branch provides the executable runner, the Python bridge and the Singularity mounts. The server passes the tool name as an argument, sends JSON on standard input and reads JSON from standard output.

The current launcher uses the tested RAGFlow v1.0.0 image and the patched API binary at `/scratch/$USER/ragflow-burst/local-tools/bin/ragflow_server`. Reuse that binary for the existing deployment. If it needs rebuilding, check out deployment commit `afb6d9d16` in a separate worktree and follow its [v1.0.0 build instructions](https://github.com/ies2039-oss/3033_proj/blob/afb6d9d163835aca4510e653f28acdf50cff1af0/README.md#enable-dataframe-tools-in-the-ragflow-workflow).

Build a newer revision from `main` with the [application's build instructions](https://github.com/ies2039-oss/3033_proj/blob/main/AGENTS.md#go-backend). Validate the matching API, UI, ingestor and database migration together in a separate deployment before upgrading the running stack.

On Bursting, the launcher enables the Python runner for the owners of both saved project workflows by default. The staged API must support `RAGFLOW_DATAFRAME_CANVAS_IDS`. Start from the existing staging directory so the app can load the workflows, model provider settings, indexed guides, and runner environment.

```bash
bash start-ragflow-burst.sh
```

To enable Python for a single workflow, set `RAGFLOW_DATAFRAME_CANVAS_ID` to its ID. Set it to an empty string to start without dataframe tools. On a fresh staging directory, install the runner prerequisites and restore the workflow state before launching. Keep credentials and deployment state on NYU.

Open **Agent → Workflow → dataframe agent → Run**. The model receives `list_csvs`, `inspect_csv`, and `run_python` from the patched API at runtime. The API sends JSON arguments to the bridge over standard input and feeds the result back into the Agent loop. In this draft, **Show citations** is off because the citation rewrite replaced values computed from the CSV. The Agent instructions ask for the names of any sources used for methodology.

Keep the methods datasets on the upstream Retrieval node, with its output connected to the Agent. The Agent's tool list does not need a second Retrieval tool. An unconfigured second tool can stop a response with `dataset_ids is required`. If chat shows a Thought with no answer, check the current run's `api.log` for `tool_use_failed`. The application change in [7568213](https://github.com/ies2039-oss/3033_proj/commit/7568213) makes tool-limit failures visible in chat and applies an eight-round minimum to dataframe workflows. The change takes effect when the staged API binary is rebuilt and validated from that revision or newer.

## Validate a candidate build end to end

Run [`validate-ragflow-e2e.py`](validate-ragflow-e2e.py) on the candidate worker before upgrading the Bursting deployment. Use an isolated deployment with its own database, index, and object storage. Build the API, UI, and ingestor together from a clean `main` checkout and confirm the candidate dashboard opens. The version endpoint must report the commit in the image's `VERSION` stamp, which the [RAGFlow Dockerfile](https://github.com/ies2039-oss/3033_proj/blob/main/Dockerfile) generates from Git. The existing v1.0.0 launcher starts the current deployment.

1. In the candidate UI, configure a working embedding provider and a chat model that supports tool calls. Create a private test dataset with the General parser. Create a draft workflow connected as **Begin → Retrieval → Agent → Message**. Set Retrieval to search the test dataset using the user query. Give Agent both the user query and Retrieval's formatted output. Configure Message to display the Agent's content. For this test leave citation rewriting off so the workflow can return the exact source filename.
2. Launch the candidate with `RAGFLOW_DATAFRAME_CANVAS_ID` set to that draft ID and `RAGFLOW_DATAFRAME_RUNNER=/burst-analysis/run-tool` in the API environment. Use the same read-only runner, bridge, CSV and Python mounts as in the dataframe section of [the launcher](start-ragflow-burst.sh). Prepare a dedicated writable directory on the host for the candidate's CSV bind mount.
3. Run the validator in a terminal on the candidate worker. When prompted, paste the **Authorization** header from a signed-in request in the candidate UI's Network panel. Use the same account that owns the draft. The prompt hides the value. For automation, supply it through `RAGFLOW_E2E_AUTHORIZATION`.

   ```bash
   cd ~/3033_proj-burst
   python3 validate-ragflow-e2e.py \
     --base-url http://127.0.0.1:8080 \
     --commit "$(git -C "$ragflow_source" rev-parse HEAD)" \
     --dataset-id "$validation_dataset_id" \
     --canvas-id "$validation_canvas_id" \
     --csv-dir "$validation_csv_dir"
   ```

The validator verifies the candidate revision and dependency health, uploads a new synthetic methods document, queues parsing, waits for indexed text, and opens a fresh draft run. It requires the retrieval event to contain the uploaded document, the recorded Python tool output to match an independently computed score, and the final answer to report both the score and the source filename. It exits nonzero on a failed check. It removes its temporary CSV after the run and leaves the synthetic document and workflow session in the validation deployment for inspection.

## Orchard evaluation

The automated [Orchard benchmark](evaluation/orchard/benchmark.json) compares three Groq configurations on identical prompts and a synthetic 240-row CSV.

| ID | Model | Dataframe workflow |
|---|---|---|
| 20b-rag | openai/gpt-oss-20b | Agent with Retrieval |
| 20b | openai/gpt-oss-20b | Agent only |
| 120b | openai/gpt-oss-120b | Agent only |

Compare the two 20B runs to measure the effect of retrieval. Compare the two agent-only runs to measure the effect of model size. The guided classifier has access to protocol settings omitted from the question, so accuracy here measures agreement with that protocol. The experiment does not estimate the effect of retrieval on 120B.

### Run the benchmark on Bursting

Start the existing deployment with the usual launcher. The default templates are **dataframe agent** and **DataFrame Agent (No RAG)**. Use the same owner for both, register both Groq models and set the default embedding model to BGE-M3. The [setup script](evaluation/setup.py) creates a private dataset with four synthetic guides, waits for indexed chunks, then creates three private draft copies with shared Agent settings. Keep the original templates unchanged. Supply different template IDs with `--rag` and `--baseline` if needed.

From the checkout on that worker, use the same hidden Authorization prompt as the [candidate validator](#validate-a-candidate-build-end-to-end). For unattended runs the scripts accept `RAGFLOW_E2E_AUTHORIZATION`. Keep credentials and reports outside Git.

```bash
umask 077
mkdir -p ~/orchard-results
cp -n evaluation/orchard/orchard_benchmark.csv .
cmp evaluation/orchard/orchard_benchmark.csv orchard_benchmark.csv
python3 -m evaluation.setup --canvases ~/orchard-results/canvases.json
```

Run setup once. Stop the original launcher with Ctrl+C and restart with the exact command printed by setup. It sets `RAGFLOW_DATAFRAME_CANVAS_IDS` to the three new IDs for that launch only. To restore the existing two workflows, restart without the override. From a second terminal in the same directory, run the five-case pilot and inspect the saved evidence before the full experiment.

```bash
python3 evaluate_rag.py --compare --canvases ~/orchard-results/canvases.json \
  --limit 5 --output ~/orchard-results/pilot
python3 evaluate_rag.py --compare --canvases ~/orchard-results/canvases.json \
  --repeats 3 --output ~/orchard-results/full
```

After a batch finishes, audit the saved records locally or on the worker.

```bash
python3 -m evaluation.audit ~/orchard-results/full
```

The audit checks that all expected case, condition and repetition combinations appear exactly once, verifies matching prompts, and recomputes deterministic scores without executing generated code. It writes `attempts.csv` and `report.md` with matched comparisons, method breakdowns and a check of explicit classifier settings. Use the same evaluator revision as the live run. The offline report also shows a separate post-hoc sensitivity check (`normalized_verified`). It accepts numeric strings, NumPy float scalars and labeled key=value lines in Python stdout while preserving the original answer and tolerance checks. See `verification_reason` for each attempt. The live summary retains the original strict scores.

Each output folder must be new. The default is one pass of 20 tasks across all three drafts (60 requests). Three passes produce 180 requests. Each request opens a fresh run. The runner rotates order and checks the saved model and Retrieval nodes before submitting prompts. Use `--delay 5` to space requests by five seconds, and `--timeout 300` to allow more time per workflow. The optional `--judge llama3.2:3b` sends each completed numerical case and its evidence to local Ollama for binary ratings of relevance, faithfulness, method fidelity and, for RAG, context relevance. Missing evidence forces zero for the affected criteria. A pilot with Llama 3.2 3B awarded full credit to an unsupported response before those checks were added. Treat judge ratings as exploratory and manually review them.

### Interpret the reports

- `manifest.json` records the cases, models, IDs and run settings. `runs.jsonl` records each attempt with ranked passages, available tool calls and results, answer, elapsed time and scores. Protect this file as it can contain document text and Python output.
- `summary.csv` and `summary.json` give means and denominators by configuration. Workflow errors count against completion and numerical accuracy. Missing judge results are excluded from judge averages. Workflow or judge errors give a nonzero exit. A low score alone does not.
- For 16 numerical tasks, the guided run scores precision, recall, hit rate and reciprocal rank at 1, 3 and 5 over filenames in first-occurrence order. Preflight resolves document IDs from the selected datasets. Precision divides by K even when fewer documents return. Each question has one relevant guide, so recall equals hit rate and precision@5 is at most 0.2. Supported source requires the exact gold filename on a SOURCE line and in the retrieval results. It does not check every claim.
- Numeric correctness requires all requested JSON values within absolute tolerance 0.0001. Verified numeric correctness also requires matching successful Python stdout on the requested CSV. The parser accepts simple single-quoted dictionary keys and identical repeated objects. Other format errors can score zero even for correct arithmetic. The four ambiguous cases check for a question about the missing field before Python execution. This is a keyword heuristic.
- [Reference calculations](evaluation/reference.py) generate the CSV, guides and targets using NumPy and scikit-learn. Reproduce them in a fresh directory with `"$runner_env/bin/python" evaluation/reference.py ~/orchard-reference`. Review differences across library versions before changing the targets.

For a separate short-answer smoke test, run `python3 evaluate_rag.py evaluation/marigold.json --predictions evaluation/example.json` offline. Replace the predictions option with `--canvas-id "$marigold_canvas"` for a draft connected to the parsed demo guide. The example contains deliberate errors. This mode reports exact match, token F1, filename support and abstention on unknown questions.

## Contribute

Branch from `codex/nyu-bursting` and use it as the base for your pull request. Include the change, reproduction steps, and checks you ran. Use synthetic or shareable fixtures. Keep credentials, uploaded datasets, model weights, and deployment state outside Git. Run the [local checks](CODEX.md#build-and-test) after changing the scripts. For deployment changes, also run the model checks and retrieval smoke test on a Bursting worker and include the results in the pull request.
