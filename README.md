# Document-guided data analysis with RAGFlow

**NYU CSCI-GA 3033-091** · Ask a statistical question about a CSV, inspect the methods retrieved by the agent and check its answer against the Python it ran.

[Read the results](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/results/report.md) · [Browse the 20 tasks](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/orchard/benchmark.json) · [See the recorded calls](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/results/runs.jsonl)

## 1. Start an NYU Bursting worker

1. Open a Guest browser window and sign in to [NYU Bursting OnDemand](https://ood.burst.hpc.nyu.edu/). Use the same window for the whole demo so NYU can authenticate the links.
2. Request a **Jupyter** session using the resources below. Use your own NYU allocation.
3. From **My Interactive Sessions**, connect to JupyterLab. Click **+** to open the Launcher, then choose **Terminal**. Keep the session and terminal open.

| Resource | What to request |
|---|---|
| CPU and RAM | Request one `n2c48m24` worker, **4 CPUs and 20 GB RAM**. Slurm allocated 24 CPUs and 20 GB for this request in our test. |
| GPU | None. Groq hosts both GPT-OSS models. Ollama runs BGE-M3 embeddings on the worker CPU. |
| Storage and time | Request 2 hours and budget 100 GB free in scratch. This includes headroom for image extraction. The worker had about 12 GB free in `/tmp`. Downloads and compilation take much longer than a restart. |
| Software and network | Bash, Git, SingularityCE, Bursting Python 3.9, Bubblewrap and outgoing HTTPS access to the download sites and private relay. |
| Access and cost | Bring the private review invitation supplied separately. No personal Groq key required. Live requests use the owner's Groq quota and may incur charges. NYU allocation limits apply. Offline review needs only Bash and Python 3.9+ and makes no API calls. |

## 2. Clone and launch

Allow **about 20 minutes for the first installation** after you start `bash demo.sh`. Download speeds can affect the timing.

The **private review invitation expires at the end of January 15, 2027 (New York time)**. After that date, request a new invitation for live chat or use the offline history below.

Have the invitation ready and run these commands in the JupyterLab terminal. Leave `$USER` as written. The shell fills in your NYU NetID automatically.

```bash
cd /scratch/$USER
git clone --depth 1 --branch codex/nyu-bursting https://github.com/ies2039-oss/3033_proj.git
cd 3033_proj
bash demo.sh
```

At **Private review invitation (hidden)**, paste the entire invitation including the part after `#`, then press Enter. The prompt stays blank while you paste. The launcher checks access, downloads dependencies, builds the project server, stages the data and creates a private RAGFlow workspace. It prints two links after the health check.

Singularity may print `ENOTSUP` warnings and then go quiet for several minutes while packaging Ollama. After “Building the project API” appears, check progress from a second terminal with `tail -5 /scratch/$USER/orchard-demo/build.log`. Leave the first terminal running.

### Open the demo

- Copy the complete **Open privately** URL into a new tab in the same Guest window. Include `#` and the code after it. It signs you into the new demo account and opens Agents. Keep the entire link private.
- Open **Saved experiments** to see all 180 recorded attempts. Switch models or trials, expand the retrieved passages and Python calls, or select **Show a failure**. These records are separate from your own live chat history.

Press **Ctrl+C** to stop. To resume on another allocation, run `cd /scratch/$USER/3033_proj && bash demo.sh` from the same NYU account. Use the new link each time. Your workspace lives under `/scratch/$USER/orchard-demo` and is subject to scratch retention.

**Offline option.** After cloning, run `bash demo.sh --history` and open `output-history.html` locally. From JupyterLab, download that HTML file first. The page contains the recorded answers and requires no login or live services.

## 3. Try a question

Under **Agents → Workflow**, click **Orchard 20b-rag**, then **Run**. In the **Chat** panel, paste this prompt and click **Send message**.

> Use run_python on orchard_benchmark.csv. Print the row count of the preloaded df and report it.

Expect **240**. In the same chat, send this follow-up.

> Use orchard_benchmark.csv. Compute a 95% percentile bootstrap interval for the mean of sun. Use NumPy default_rng seed 42 and 2000 resamples. Print low and high using run_python on df. Name the guide you used.

Our browser run returned **low = −1.104167, high = 0.412708** and cited `orchard-bootstrap.txt`. Rounding and wording may vary. To inspect the recorded Python, open **Saved experiments**, select **bootstrap-1 → 20B + retrieval → Trial 1** and expand **Tool calls and Python output**. Compare the same prompt in **Orchard 20b** and **Orchard 120b**. Both baselines run Python without a retrieval node. For a missing-input example ask “Bootstrap a confidence interval for the mean.” The agent should ask which column to use.

## 4. Check the experiment

| Configuration | Strict numeric verification | After output normalization |
|---|---:|---:|
| GPT-OSS 20B with retrieval | 40/48 | 42/48 |
| GPT-OSS 20B | 35/48 | 37/48 |
| GPT-OSS 120B | 30/48 | 38/48 |

Across 20 tasks, three configurations and three repetitions, 174 of 180 attempts completed. The six failures count toward the scores. The 20B retrieval difference was **+10.4 percentage points** under both scoring rules. Normalization reversed the model-size comparison because some correct Python results used alternative formats. The guided model alone saw the classifier settings. These scores measure agreement with the prescribed method on synthetic data. They do not establish general model superiority.

The [report](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/results/report.md) breaks down failures and methods. Compare `bootstrap-1` trial 1 with `forest-2` trial 1 under 20B with retrieval. The first reported the correct bounds. The second ranked the guide first but the Agent failed.

```bash
cd /scratch/$USER/3033_proj
# Offline checks and regeneration from all 180 attempts
bash demo.sh --check
python3 -m evaluation.audit results
# On the live worker in a second terminal, from the clone
python3 -m demo.experiment          # one prompt across three workflows
python3 -m demo.experiment --full   # optional, 180 attempts plus tool follow-ups
```

The live smoke test checks execution, answers and guide ranking. New runs write to a timestamped scratch directory. The full run consumes substantially more quota. Groq may vary across calls or change hosted versions. The [manifest](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/results/manifest.json) records model IDs and targets. [System prompt and indexing](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/setup.py), [user prompts and scoring](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/compare.py) and [offline audit](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/audit.py) reproduce the analysis. Temperature was zero, timeout 180 seconds, tolerance 0.0001, with no LLM judge. The new relay adds rate and output limits. The archived run used direct Groq access.

## Data and code

- [Orchard](https://github.com/ies2039-oss/3033_proj/tree/codex/nyu-bursting/evaluation/orchard) includes the 240-row synthetic CSV and all four indexed text guides. [Reference generation](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/reference.py) uses seed 3033. The launcher installs NumPy 2.0.2, scikit-learn 1.6.1, pandas 2.3.3 and Matplotlib 3.9.4. To regenerate inputs after setup, run `/scratch/$USER/orchard-demo/dataframe-venv/bin/python -m evaluation.reference output/reference` and compare with `diff -r evaluation/orchard output/reference`. The CSV and guides should match exactly. On Bursting, four regression values in `benchmark.json` differed by less than 1e-14, within the 0.0001 scoring tolerance.
- [Supplementary downloads](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/demo/data.py) fetch UCI Bike Sharing hourly data, OpenML 42165 housing data and the source PDFs for bike forecasting, AmesHousing, ISLP, XGBoost and CatBoost. The loader converts ARFF missing values to blank CSV fields. Find files in `analysis-inputs/` and `pdf/` inside the demo scratch directory. To try a PDF separately, create a dataset under **Datasets**, upload the PDF and enable parsing. These full texts are separate from the benchmark index. Personal files, private chats and publisher excerpts are excluded.
- [Launcher](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/demo.sh) → [installation](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/demo/stage.sh) → [services](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/start-ragflow-burst.sh) → [workspace setup](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/demo/provision.py). The [pinned Go hooks](https://github.com/ies2039-oss/3033_proj/blob/ce7a819c61d3c83cca491c2a6500e38654beddbe/internal/agent/component/dataframe_tools.go) restrict tools by owner and workflow. The [Python bridge](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/bursting_python_bridge.py) runs generated analysis in Bubblewrap. The UI and ingestor use RAGFlow v1.0.0. The builder and Ollama image tags float.
- [Owner relay setup](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/relay/README.md) is required once before distributing invitations. [Deployment notes](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/DEPLOYMENT.md) describe the earlier manually staged research environment. Use only public or synthetic data. Prompts, retrieved text and tool results can pass through Cloudflare and Groq.

## Troubleshooting

| Symptom | Recovery |
|---|---|
| Missing or expired invitation | Request a fresh private invitation from the project owner or use offline history. Never paste a Groq API key. |
| Build or download stops | Check `df -h /tmp /scratch/$USER` and outgoing HTTPS. Inspect `/scratch/$USER/orchard-demo/build.log` if compilation started. Run `cd /scratch/$USER/3033_proj && bash demo.sh` again. Completed downloads are cached. Supplementary source failures print a warning and retry on the next launch. |
| Port busy or workspace locked | Stop the previous launcher or use a fresh worker. Keep one active launch per account. |
| Login page or 403 | Reopen the complete new private link after NYU sign-in. For a proxy rejection, inspect `web.log` in the printed log directory and follow the [OnDemand notes](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/DEPLOYMENT.md#run-the-retrieval-prototype-on-nyu-bursting). |
| Model error, timeout or 429 | Wait a minute, retry a short question and check `api.log`. For missing chunks inspect `ingestor.log`. The saved experiments work during service outages. |

## What we verified on December 15, 2026

On a fresh NYU Bursting worker with an empty demo directory, `bash demo.sh` took **19 minutes** to download dependencies, build the server and pass the health check. A separate run with the container images, Python environment and invitation already cached took **4 minutes 21 seconds**.

All 21 Python tests passed. The live smoke test passed across all three workflows. Every workflow executed Python and returned the correct bootstrap interval. Retrieval ranked the bootstrap guide first. We also verified automatic sign-in, both chat prompts above and the saved failure in Guest Chrome. The 180 archived attempts were reanalyzed offline. We did not repeat the full study through the relay.
