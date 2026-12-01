# First RAGFlow chatbot on NYU HPC Bursting

This project starts the upstream RAGFlow v1.0.0 application and its built-in web UI on NYU Bursting. Ollama serves both models on the same compute node.

## Restart the staged Bursting deployment

Copy `start-ragflow-burst.sh` and `serve-models.sh` to the same directory on Bursting once. For example, upload both to your Bursting home directory using JupyterLab’s file browser. Start an OnDemand Jupyter session on `n2c48m24` with `--cpus-per-task=4 --mem=20G`. The successful test allocation had 20 GB requested and 24 CPUs allocated. In its Jupyter terminal, run:

```bash
bash ~/start-ragflow-burst.sh
```

The launcher reuses `/scratch/$USER/ragflow-burst/images`, `models`, and `state-v1` from the initial setup. It starts the core services, verifies RAGFlow’s health, and prints the OnDemand URL for that worker. Leave the terminal running while you use the app. The worker name changes across allocations. The OnDemand proxy is restricted to the portal address observed during setup. If NYU changes that address, set `RAGFLOW_OOD_PROXY_IP` when launching with the new proxy address.

Both APIs already passed live requests during the initial deployment. The next step inside RAGFlow is to add the **Ollama** provider at `http://127.0.0.1:11434` and select `llama3.2:3b` for chat and `bge-m3:latest` for embedding. See [Build and verify the chatbot](#4-build-and-verify-the-chatbot) for the dataset and assistant steps. [RAGFlow local model setup](https://ragflow.io/docs/v1.0.0/deploy_local_llm)

The sections below cover manual checks, model staging and SSH access for troubleshooting.

## 1. Locate the running RAGFlow UI

Use your existing Bursting access. [NYU’s documented route](https://services.rt.nyu.edu/docs/cloud/hpc_bursting_to_cloud/intro/) enters the Bursting cluster with `ssh burst` from the Torch login gateway. From the Bursting login shell, `squeue -u "$USER"` shows your jobs and their assigned nodes. In the Bursting compute shell where RAGFlow is running, run `hostname` and `ss -ltn` to identify the node and check the listening ports. Test the web port from that node, replacing `8080` with the configured port.

The Bursting `interactive` partition inspected for this project had 1,500 MB nodes. The course account passed a Slurm submission dry run on the CPU partition `n2c48m24` with `--cpus-per-task=4 --mem=20G`. Slurm estimated a 24-CPU node allocation. Verify the actual resources after launch. If you use Elasticsearch, check `sysctl vm.max_map_count` on the assigned node. RAGFlow's Elasticsearch quickstart expects at least `262144`. [RAGFlow prerequisites](https://ragflow.io/docs/v1.0.0/)

```bash
RF_WEB_PORT=8080
curl -fsS -o /dev/null -w 'RAGFlow web HTTP %{http_code}\n' \
  "http://127.0.0.1:$RF_WEB_PORT/"
```

If the UI, backend, and ingestion worker are already running with their dependencies, reuse that deployment. If you only have the RAGFlow image or source checkout, use the Compose files **from the deployed release** as the service inventory. Run the application and its required dependencies as individual Apptainer containers under Slurm or point it to existing services. Set explicit service addresses and bind persistent storage for stateful services. The document engine, database, object storage, and queue or cache vary by release and configuration. [NYU container guidance](https://services.rt.nyu.edu/docs/hpc/containers/intro/) · [RAGFlow 1.0 service configuration](https://ragflow.io/docs/v1.0.0/configurations)

## 2. Start the chat and embedding APIs

Copy `serve-models.sh` and `check-models.py` to the filesystem visible from the Bursting compute node. Bursting’s compute storage is separate from Torch’s storage. In the compute shell, choose a persistent Bursting directory for model weights. Use the same environment in each shell that runs the script.

```bash
export OLLAMA_MODELS="${SCRATCH:-$HOME}/ragflow/ollama-models"
```

If `ollama` is already on `PATH`, the launcher can use it directly. To use SingularityCE or Apptainer instead, prepare the image in a Bursting compute allocation with registry access, or stage an existing SIF on Bursting storage. Set `OLLAMA_NVIDIA=1` if the allocation provides an NVIDIA GPU and you want to use it.

```bash
export OLLAMA_SIF="${SCRATCH:-$HOME}/ragflow/ollama.sif"
mkdir -p "$(dirname "$OLLAMA_SIF")"
singularity pull "$OLLAMA_SIF" docker://ollama/ollama
```

Start the server and leave it running within the allocation.

```bash
bash serve-models.sh serve
```

In a second shell **on the same compute node**, download the two models on first setup and check both endpoints. If the compute node cannot reach the Ollama registry, stage the model cache on the Bursting filesystem first.

```bash
bash serve-models.sh pull
python3 check-models.py
```

| Function | Model | Ollama endpoint |
| --- | --- | --- |
| Chat | `llama3.2:3b` | `POST /api/chat` |
| Embedding | `bge-m3:latest` | `POST /api/embed` |

Both APIs listen on `127.0.0.1:11434` by default. If you set `OLLAMA_PORT`, pass the matching `--base-url` to `check-models.py` and use that port in RAGFlow. The RAGFlow API and ingestion worker both need access to Ollama. The loopback URL assumes they share the server’s network namespace, as with ordinary Apptainer host networking on the same node. If the deployment uses a different network namespace or separate nodes, use the approved internal connectivity for those processes. [Ollama chat API](https://docs.ollama.com/api/chat) · [Ollama embedding API](https://docs.ollama.com/api/embed) · [Apptainer networking](https://apptainer.org/docs/user/main/networking.html)

## 3. Open the RAGFlow UI on your laptop

From your laptop, use your configured SSH route to the Bursting compute node. If your route allows SSH to the compute node through both gateways, use the command below with your NetID, compute hostname, and RAGFlow web port. Use your actual Bursting gateway hostname if `burst` is an alias in your setup.

```bash
NETID=your_netid
COMPUTE_NODE=your_burst_compute_node
RF_WEB_PORT=8080
ssh -N -o ExitOnForwardFailure=yes \
  -J "$NETID@login.torch.hpc.nyu.edu,$NETID@burst" \
  -L "127.0.0.1:7860:127.0.0.1:$RF_WEB_PORT" \
  "$NETID@$COMPUTE_NODE"
```

Open [http://localhost:7860](http://localhost:7860) and leave the tunnel running while you use the UI. If SSH to the compute node is unavailable and the existing RAGFlow web listener is reachable from the Bursting login node over the private network, forward through that login node instead.

```bash
ssh -N -o ExitOnForwardFailure=yes \
  -J "$NETID@login.torch.hpc.nyu.edu" \
  -L "127.0.0.1:7860:$COMPUTE_NODE:$RF_WEB_PORT" \
  "$NETID@burst"
```

## 4. Build and verify the chatbot

1. In RAGFlow, open **User settings → Model providers** and add Ollama. Use `http://127.0.0.1:11434` as the native Ollama base URL. Add `llama3.2:3b` as **Chat** and `bge-m3:latest` as **Embedding**.
2. Create a dataset named `Marigold Archive`, select the embedding model, upload `demo-knowledge.txt`, and start parsing. Wait for parsing to finish.
3. Create a Chat assistant using the dataset and the chat model. Enable citations if your release exposes that setting. If the assistant exposes an empty response setting, use `I couldn't find that in the archive guide.`
4. Ask “When does the Marigold Archive open on Tuesdays?” Verify that the response says **10:15 a.m.** and cites the uploaded document. Ask “How much is admission?” and verify that the assistant reports that the document does not say.

[RAGFlow local model setup](https://github.com/infiniflow/ragflow/blob/main/docs/guides/models/deploy_local_llm.mdx) · [RAGFlow chatbot quickstart](https://ragflow.io/docs)
