# Document-Guided Analysis of Data

An NYU CSCI-GA 3033-091 course project to build an assistant that applies statistical methods from a user’s documents to their data. For example, a user could upload methods papers and a CSV, then ask for a bootstrap confidence interval for mean income. The assistant should show which source passages informed the analysis and how the executed code followed them.

## What the assistant will do

1. Retrieve the relevant procedure, assumptions, and preprocessing instructions from a small collection of readable methods documents.
2. Inspect one uploaded CSV, match the required variables to its columns, and ask for clarification when information is missing or ambiguous.
3. Generate an analysis plan and Python code and run the code in an isolated environment.
4. Return the results, source references, executed code, assumptions, and any deviations from the sources.

The initial prototype targets simple exploratory data analysis and ordinary bootstrap confidence intervals for means and medians. It should flag unsupported procedures. Testing one additional method is a stretch goal.

Possible later extensions include regression, hypothesis testing, and preprocessing. The proposal also identifies approved-folder access through MCP and analysis of images or video as optional directions.

## Current status

RAGFlow has been downloaded to NYU HPC Bursting, and the Slurm submission dry run passed on the `n2c48m24` CPU partition. The deployment scripts and a small retrieval test fixture are in this repository. The next milestone is to verify the RAGFlow retrieval demo end to end. The dataframe agent, isolated Python analysis, and benchmark are planned.

## Run the retrieval prototype on NYU Bursting

You need access to NYU HPC Bursting and its OnDemand Jupyter service. The launcher uses Bash, SingularityCE, and Python 3 on the allocated Linux worker.

Use `~/3033_proj` as the course project directory on Bursting. It contains the launch scripts, model checker, and demo document. The upstream RAGFlow source checkout, if present, is in `/scratch/$USER/ragflow`. The launcher uses `/scratch/$USER/ragflow-burst` for container images, model weights, and persistent app state.

1. In a Bursting terminal, clone the course project into your home directory:

   ```bash
   git clone --single-branch --branch codex/nyu-bursting \
     https://github.com/ies2039-oss/3033_proj.git ~/3033_proj
   ```

   If GitHub access is unavailable from Bursting, create `~/3033_proj` and use JupyterLab to upload `start-ragflow-burst.sh` and `serve-models.sh` from your local checkout. Keep the two scripts side by side. Copy `check-models.py` there for the optional model checks, and keep `demo-knowledge.txt` available to upload in the UI.
2. Stage the container images in `/scratch/$USER/ragflow-burst/images`. The launcher expects `ragflow-v1.0.0.sif`, `mysql.sif`, `search.sif` (Elasticsearch), `silo.sif`, `kvrocks.sif`, `nats.sif`, and `ollama.sif`. If you are using the existing staged deployment, reuse its images and model cache. See the [RAGFlow v1.0.0 documentation](https://ragflow.io/docs/v1.0.0/) and [NYU container guide](https://services.rt.nyu.edu/docs/hpc/containers/intro/) for staging components on a fresh account.
3. In Bursting OnDemand, start a Jupyter allocation on `n2c48m24` with `--cpus-per-task=4 --mem=20G`. Open a terminal on that worker and run:

   ```bash
   cd ~/3033_proj
   bash start-ragflow-burst.sh
   ```

   Open the OnDemand URL printed after the health check passes and keep the terminal running. Pass the staging directory as the first argument if you use a different path. If the URL shows **403 Forbidden** after the health check passes, check `web.log` in the printed startup log directory. An `access forbidden by rule` message identifies the proxy address that Nginx rejected. The launcher allows both verified NYU OnDemand proxies. Use `RAGFLOW_OOD_PROXY_IP` to override the list if NYU changes the proxy and you have verified its address.
4. If either model is missing, run the `serve-models.sh pull` command printed by the launcher in a second terminal on the same worker. Registry access is needed for the download unless the weights are already staged. Run `python3 ~/3033_proj/check-models.py` from that worker to check the chat and embedding endpoints independently.
5. In RAGFlow, add the Ollama provider at `http://127.0.0.1:11434`. Select `llama3.2:3b` for chat and `bge-m3:latest` for embeddings. Create a dataset named `Marigold Archive`, upload [the demo document](demo-knowledge.txt), and wait for parsing to finish. Create a chat assistant using that dataset and enable citations if the UI offers the option.
6. Ask “When does the Marigold Archive open on Tuesdays?” Expect **10:15 a.m.** with a citation to the guide. Then ask “How much is admission?” Expect the assistant to say the guide lacks that information.

## Planned evaluation

Use roughly 20 tasks with independently checked reference implementations. Give each configuration the same CSV and initial request.

| Configuration | Model and tools | Methods documents |
| --- | --- | --- |
| Dataframe agent | GPT-OSS 120B through Groq and the project’s dataframe/code agent | None |
| Dataframe agent with RAG | Same model and dataframe/code agent, plus retrieval | Supplied methods folder |
| ChatGPT baseline | ChatGPT with data analysis and code execution | None |

Score method fidelity, numerical correctness, execution success, and appropriate clarification when information is missing. Use the first two configurations to measure the effect of source access and report differences in model capability when interpreting the ChatGPT comparison.

## Contribute

Branch from `codex/nyu-bursting` and use it as the base for your pull request. Include the change, reproduction steps, and checks you ran. Use synthetic or shareable fixtures. Keep credentials, uploaded datasets, model weights, and deployment state outside Git. Run the [local checks](CODEX.md#build-and-test) after changing the scripts. For deployment changes, also run the model checks and retrieval smoke test on a Bursting worker and include the results in the pull request.
