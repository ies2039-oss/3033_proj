# Document-guided data analysis with RAGFlow

**NYU CSCI-GA 3033-091** · Ask a statistical question about a CSV, inspect the methods retrieved by the agent and check its answer against the Python it ran.

[Read the results](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/results/report.md) · [Browse the 20 tasks](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/orchard/benchmark.json) · [See the recorded calls](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/results/runs.jsonl)

## 1. Start an NYU Bursting worker

Sign in to [NYU Bursting OnDemand](https://ood.burst.hpc.nyu.edu/), start a Jupyter session and open **Terminal** on the allocated compute worker. Keep the session running. Use a fresh browser profile for the demo so saved RAGFlow sessions stay separate.

| Resource | What to request |
|---|---|
| CPU and RAM | One CPU worker, 4 CPUs and 20 GB RAM for the staged stack. The previous Slurm dry run used `n2c48m24` with `--cpus-per-task=4 --mem=20G`. For a first build, budget 8 CPUs and 32 GB if available. |
| GPU | None. Groq hosts both GPT-OSS models. Ollama runs BGE-M3 embeddings on the worker CPU. |
| Storage and time | Allow roughly 100 GB free in scratch and several hours for the first build. These are planning estimates. Images, build dependencies and weights are cached for later launches. |
| Software and network | Bash, Git, SingularityCE, Bursting Python 3.9, Bubblewrap and outgoing HTTPS access to the download sites and private relay. |
| Access and cost | Bring the private review invitation supplied separately. No personal Groq key required. Live requests use the owner's Groq quota and may incur charges. NYU allocation limits apply. Offline review needs only Bash and Python 3.9+ and makes no API calls. |

## 2. Clone and launch

```bash
git clone --depth 1 --branch codex/nyu-bursting https://github.com/ies2039-oss/3033_proj.git
cd 3033_proj
bash demo.sh
```

Paste the **private review invitation** when prompted. The terminal hides it. The launcher checks access, downloads dependencies, builds the project server, stages the data and creates a private RAGFlow workspace. It prints two links after the health check.

- Open the **private link** in the same NYU browser profile. It signs you into the new demo account and opens Agents. Keep the entire link private.
- Open **Saved experiments** to see all 180 recorded attempts. Switch models or trials, expand the retrieved passages and Python calls, or select **Show a failure**. These records are separate from your own live chat history.

A remote terminal cannot open a tab on your laptop. Click the printed link. Press **Ctrl+C** to stop. To resume on another allocation, run `cd ~/3033_proj && bash demo.sh` from the same NYU account. Your workspace lives under `/scratch/$USER/orchard-demo` and is subject to scratch retention.

**Offline option.** After cloning, run `bash demo.sh --history` and open `output-history.html` locally. From JupyterLab, download that HTML file first. The page contains the recorded answers and requires no login or live services.

## 3. Try a question

Open **Orchard 20b-rag** and select **Run**. Paste this prompt.

> Use run_python on orchard_benchmark.csv. Print the row count of the preloaded df and report it.

Expect **240**. Expand the Agent step and check Python stdout. Then start a new run.

> Use orchard_benchmark.csv. Compute a 95% percentile bootstrap interval for the mean of sun. Use NumPy default_rng seed 42 and 2000 resamples. Print low and high using run_python on df. Name the guide you used.

Expect approximately **[−1.10417, 0.41271]** and `orchard-bootstrap.txt`. Compare the same prompt in **Orchard 20b** and **Orchard 120b**. Both baselines run Python without a retrieval node. For a missing-input example ask “Bootstrap a confidence interval for the mean.” The agent should ask which column to use.

## 4. Check the experiment

| Configuration | Strict numeric verification | After output normalization |
|---|---:|---:|
| GPT-OSS 20B with retrieval | 40/48 | 42/48 |
| GPT-OSS 20B | 35/48 | 37/48 |
| GPT-OSS 120B | 30/48 | 38/48 |

Across 20 tasks, three configurations and three repetitions, 174 of 180 attempts completed. The six failures count toward the scores. The 20B retrieval difference was **+10.4 percentage points** under both scoring rules. Normalization reversed the model-size comparison because some correct Python results used alternative formats. The guided model alone saw the classifier settings. These scores measure agreement with the prescribed method on synthetic data. They do not establish general model superiority.

The [report](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/results/report.md) breaks down failures and methods. Compare `bootstrap-1` trial 1 with `forest-2` trial 1 under 20B with retrieval. The first reported the correct bounds. The second ranked the guide first but the Agent failed.

```bash
# Offline checks and regeneration from all 180 attempts
bash demo.sh --check
python3 -m evaluation.audit results
# On the live worker in a second terminal, from the clone
python3 -m demo.experiment          # one prompt across three workflows
python3 -m demo.experiment --full   # optional, 180 attempts plus tool follow-ups
```

The live smoke test checks execution, answers and guide ranking. New runs write to a timestamped scratch directory. The full run consumes substantially more quota. Groq may vary across calls or change hosted versions. The [manifest](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/results/manifest.json) records model IDs and targets. [System prompt and indexing](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/setup.py), [user prompts and scoring](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/compare.py) and [offline audit](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/audit.py) reproduce the analysis. Temperature was zero, timeout 180 seconds, tolerance 0.0001, with no LLM judge. The new relay adds rate and output limits. The archived run used direct Groq access.

## Data and code

- [Orchard](https://github.com/ies2039-oss/3033_proj/tree/codex/nyu-bursting/evaluation/orchard) includes the 240-row synthetic CSV and all four indexed text guides. [Reference generation](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/reference.py) uses seed 3033. With NumPy 2.0.2 and scikit-learn 1.6.1 run `python3 -m evaluation.reference output/reference` and compare with `diff -r evaluation/orchard output/reference`. Live execution also uses pandas 2.3.3 and Matplotlib 3.9.4.
- [Supplementary downloads](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/demo/data.py) fetch UCI Bike Sharing hourly data, OpenML 42165 housing data and the source PDFs for bike forecasting, AmesHousing, ISLP, XGBoost and CatBoost. The loader converts ARFF missing values to blank CSV fields. Find files in `analysis-inputs/` and `pdf/` inside the demo scratch directory. To try a PDF separately, create a dataset under **Datasets**, upload the PDF and enable parsing. These full texts are separate from the benchmark index. Personal files, private chats and publisher excerpts are excluded.
- [Launcher](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/demo.sh) → [installation](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/demo/stage.sh) → [services](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/start-ragflow-burst.sh) → [workspace setup](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/demo/provision.py). The [pinned Go hooks](https://github.com/ies2039-oss/3033_proj/blob/ce7a819c61d3c83cca491c2a6500e38654beddbe/internal/agent/component/dataframe_tools.go) restrict tools by owner and workflow. The [Python bridge](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/bursting_python_bridge.py) runs generated analysis in Bubblewrap. The UI and ingestor use RAGFlow v1.0.0. The builder and Ollama image tags float.
- [Owner relay setup](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/relay/README.md) is required once before distributing invitations. [Deployment notes](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/DEPLOYMENT.md) describe the earlier manually staged research environment. Use only public or synthetic data. Prompts, retrieved text and tool results can pass through Cloudflare and Groq.

## Troubleshooting

| Symptom | Recovery |
|---|---|
| Missing or expired invitation | Request a fresh private invitation from the project owner or use offline history. Never paste a Groq API key. |
| Build or download stops | Check scratch space and outgoing HTTPS. Inspect `/scratch/$USER/orchard-demo/build.log`, then rerun `bash demo.sh`. Supplementary source failures print a warning and retry on the next launch. |
| Port busy or workspace locked | Stop the previous launcher or use a fresh worker. Keep one active launch per account. |
| Login page or 403 | Reopen the complete new private link after NYU sign-in. For a proxy rejection, inspect `web.log` in the printed log directory and follow the [OnDemand notes](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/DEPLOYMENT.md#run-the-retrieval-prototype-on-nyu-bursting). |
| Model error, timeout or 429 | Wait a minute, retry a short question and check `api.log`. For missing chunks inspect `ingestor.log`. The saved experiments work during service outages. |

**Validation status.** The earlier staged Bursting deployment produced the archived results. Both GPT-OSS models passed a live arithmetic check through the hosted relay. The fresh-account installer, automatic sign-in and complete RAGFlow workflow still need an end-to-end Bursting run.
