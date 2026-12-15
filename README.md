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
| Software and network | Bash, Git, SingularityCE, Bursting Python 3.9 with cryptography, Bubblewrap and outgoing HTTPS access to the download sites and private relay. |
| Access and cost | Bring the private review invitation supplied separately. No personal Groq key required. Live requests use the owner's Groq quota and may incur charges. NYU allocation limits apply. Offline review needs only Bash and Python 3.9+ and makes no API calls. |

## 2. Clone and launch

Allow **about 40 minutes for the first installation**. Our clean run took about 20 minutes to install and start services and another 19 minutes to index 12 PDFs and restore the workspace. Leave the terminal running until the private link appears.

The **private review invitation expires at the end of January 15, 2027 (New York time)**. The invitation also unlocks the encrypted project files. Keep it private. The expiration applies to live model access. Anyone with the original invitation and archive can still read the snapshot offline.

Have the invitation ready and run these commands in the JupyterLab terminal. Leave `$USER` as written. The shell fills in your NYU NetID automatically.

```bash
cd /scratch/$USER
git clone --depth 1 --branch codex/nyu-bursting https://github.com/ies2039-oss/3033_proj.git
cd 3033_proj
bash demo.sh
```

At **Private review invitation (hidden)**, paste the entire invitation including the part after `#`, then press Enter. The prompt stays blank while you paste. The launcher checks access, downloads dependencies, builds the project server, stages the data and creates a private RAGFlow workspace. It also creates a **3033-demo** shortcut in your JupyterLab home folder for CSV uploads. It prints two links after the health check.

Singularity may print `ENOTSUP` warnings and then go quiet for several minutes while packaging Ollama. After “Building the project API” appears, check progress from a second terminal with `tail -5 /scratch/$USER/3033_proj/.review/build.log`. Leave the first terminal running.

### Open the demo

- Copy the complete **Open privately** URL into a new tab in the same Guest window. Include `#` and the code after it. It signs you into the new demo account and opens Agents. Keep the entire link private.
- Open **Saved experiments** to see all 180 recorded attempts. Switch models or trials, expand the retrieved passages and Python calls, or select **Show a failure**. These records are separate from your own live chat history.

Press **Ctrl+C** to stop. To resume on another allocation, run `cd /scratch/$USER/3033_proj && bash demo.sh` from the same NYU account. Use the new link each time. Your review workspace lives under `.review/` in this clone and is subject to scratch retention.

**Offline option.** After cloning, run `bash demo.sh --history` and open `output-history.html` locally. From JupyterLab, download that HTML file first. The page contains the recorded answers and requires no login or live services.

## 3. Explore the original project

Open **Datasets**. Each PDF should have indexed chunks. The counts below refer to documents, since parsing can change chunk boundaries.

| Dataset | PDFs |
|---|---:|
| bootstrap method | 1 |
| linear regression | 7 |
| logistic regression & random forest | 4 |

Open **Agents → Workflow** and select an agent. Use **Launch** to browse saved chats. Open a previous conversation to read its prompts and responses, or start a new chat.

| Agent | Model | Saved chats | Messages |
|---|---|---:|---:|
| dataframe agent | GPT-OSS 20B with retrieval | 62 | 247 |
| DataFrame Agent (No RAG) | GPT-OSS 120B without retrieval | 29 | 96 |

The snapshot preserves conversation text, including unsuccessful attempts. Old plot attachments, source previews and internal execution traces are outside the text export. Ask the agent to rerun an analysis to produce new artifacts. To view the seven project CSVs, run `ls -1 *.csv` in the clone. The runner reads the project CSVs first. It also has fallback copies and two small fixtures for older conversations in `.review/analysis-inputs/`.

- `bike_demand.csv`, `heart_failure_clinical_records_dataset.csv`, `house_prices_openml_train.csv`
- `loan_approval_dataset.csv`, `manufacturing.csv`, `spam_mail_classifier.csv`, `titanic_full.csv`

Try this prompt in a new chat with either agent.

> Use run_python on loan_approval_dataset.csv. Print the number of rows in the preloaded df and report it.

Expect **4,269 rows**. Try the same question with the other agent. To check the installed datasets, workflows and saved messages, open a second terminal on this worker and run the following commands.

```bash
cd /scratch/$USER/3033_proj
python3 -m demo.verify
```

### Upload your own CSV

Use a public or synthetic `.csv` file up to **64 MiB**. Prompts and analysis results may pass through Cloudflare and Groq.

1. Leave `bash demo.sh` running. In the left sidebar of JupyterLab, click the **home folder** at the start of the file path, then click **Refresh** ↻.
2. Double-click **3033-demo** and drag your CSV into the file list alongside `demo.sh` and the seven sample CSVs. You can also click **Upload Files**. Use a unique name such as `my_dataset.csv`. If the shortcut name was already taken, open the numbered name printed next to `CSV uploads` in the terminal, such as `3033-demo-2`.
3. Once the upload finishes, open either agent in RAGFlow and ask **“List all available CSV files.”** Your filename should appear immediately. No restart or RAGFlow dataset upload is needed.
4. Try this prompt with your filename in place of `my_dataset.csv`.

> Analyze my_dataset.csv. Show the column names, missing values per column and summary statistics.

The shortcut opens the actual project folder, so edits and deletions there affect the project. If the shortcut is unavailable, upload the CSV to your JupyterLab home folder first. Open a **second terminal** and copy it into the clone, replacing the example filename with yours.

```bash
cp -n "$HOME/my_dataset.csv" "/scratch/$USER/3033_proj/"
ls -1 "/scratch/$USER/3033_proj/"*.csv
```

The copy command keeps existing files intact. If the name is already taken, rename your upload and try again.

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
# Optional live comparison. Stop the review launcher with Ctrl+C first.
bash demo.sh --benchmark
# When the benchmark is ready, in a second terminal
cd /scratch/$USER/3033_proj
python3 -m demo.experiment          # one prompt across three workflows
python3 -m demo.experiment --full   # optional, 180 attempts plus tool follow-ups
```

Benchmark mode creates its own Orchard account, four guides and three workflows in `/scratch/$USER/orchard-demo`. The first benchmark launch requires its own installation. The live smoke test checks execution, answers and guide ranking. New runs write to a timestamped scratch directory. The full run consumes substantially more quota. Groq may vary across calls or change hosted versions. The [manifest](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/results/manifest.json) records model IDs and targets. [System prompt and indexing](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/setup.py), [user prompts and scoring](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/compare.py) and [offline audit](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/audit.py) reproduce the analysis. Temperature was zero, timeout 180 seconds, tolerance 0.0001, with no LLM judge. The new relay adds rate and output limits. The archived run used direct Groq access.

## Data and code

- [Orchard](https://github.com/ies2039-oss/3033_proj/tree/codex/nyu-bursting/evaluation/orchard) includes the 240-row synthetic CSV and all four indexed text guides. [Reference generation](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/evaluation/reference.py) uses seed 3033. The launcher installs NumPy 2.0.2, scikit-learn 1.6.1, pandas 2.3.3 and Matplotlib 3.9.4. To regenerate inputs after setup, run `/scratch/$USER/orchard-demo/dataframe-venv/bin/python -m evaluation.reference output/reference` and compare with `diff -r evaluation/orchard output/reference`. The CSV and guides should match exactly. On Bursting, four regression values in `benchmark.json` differed by less than 1e-14, within the 0.0001 scoring tolerance.
- [Workspace import](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/demo/review.py) authenticates and decrypts the teaching archive using the private invitation, uploads and indexes the original PDFs, remaps model and collection IDs, and assigns the saved message text to the new account. The archive excludes the source database, login credentials and provider keys. Keep the invitation, extracted files and `.review/` out of Git. If the invitation changes, the owner must also re-encrypt the archive.
- [Launcher](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/demo.sh) → [installation](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/demo/stage.sh) → [services](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/start-ragflow-burst.sh) → [workspace setup](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/demo/provision.py). The [pinned Go hooks](https://github.com/ies2039-oss/3033_proj/blob/ce7a819c61d3c83cca491c2a6500e38654beddbe/internal/agent/component/dataframe_tools.go) restrict tools by owner and workflow. The [Python bridge](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/bursting_python_bridge.py) runs generated analysis in Bubblewrap. The UI and ingestor use RAGFlow v1.0.0. The builder and Ollama image tags float.
- [Owner relay setup](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/relay/README.md) is required once before distributing invitations. [Deployment notes](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/DEPLOYMENT.md) describe the earlier manually staged research environment. Use only public or synthetic data. Prompts, retrieved text and tool results can pass through Cloudflare and Groq.

## Troubleshooting

| Symptom | Recovery |
|---|---|
| Missing or expired invitation | Ask the project owner for a matching invitation and archive or use offline history. Never paste a Groq API key. |
| Build or download stops | Check `df -h /tmp /scratch/$USER` and outgoing HTTPS. Inspect `/scratch/$USER/3033_proj/.review/build.log` if compilation started. Run `cd /scratch/$USER/3033_proj && bash demo.sh` again. Completed downloads are cached. If indexing stalls, check `ingestor.log` in the latest `.review/logs/run-*` folder. Rerun the launcher after fixing the problem. |
| Port busy or workspace locked | Stop the previous launcher or use a fresh worker. Keep one active launch per account. |
| Login page or 403 | Reopen the complete new private link after NYU sign-in. For a proxy rejection, inspect `web.log` in the printed log directory and follow the [OnDemand notes](https://github.com/ies2039-oss/3033_proj/blob/codex/nyu-bursting/DEPLOYMENT.md#run-the-retrieval-prototype-on-nyu-bursting). |
| Model error, timeout or 429 | Wait a minute, retry a short question and check `api.log`. For missing chunks inspect `ingestor.log`. The saved experiments work during service outages. |

## Verification

Run `bash demo.sh --check` for the 28 automated tests. Run `python3 -m demo.verify` against the live review workspace to check its contents. On December 15, 2026, the isolated Bursting test matched 386 indexed chunks and the text of all 343 original messages. Both agents ran Python on the loan CSV and returned 4,269 rows. We opened saved chats for both agents in Guest Chrome. The 180 recorded benchmark attempts are a separate experiment.
