#!/usr/bin/env bash
set -euo pipefail
umask 077

fail() {
  printf '%s\n' "$*" >&2
  exit 1
}

if [[ ${1:-} == --help ]]; then
  printf '%s\n' 'Usage: bash start-ragflow-burst.sh [Bursting staging directory]' \
    'Default staging directory: /scratch/$USER/ragflow-burst' \
    'Put serve-models.sh next to this launcher. Run inside a Bursting allocation.' \
    'Set OLLAMA_PORT to change the local Ollama port (default 11434).' \
    'Local tools default to both saved project DataFrame Agent workflows.' \
    'Set RAGFLOW_DATAFRAME_CANVAS_ID for one workflow, or set it empty to disable local tools.' \
    'Set RAGFLOW_DATAFRAME_CANVAS_IDS to a comma-separated benchmark allowlist.' \
    'Set RAGFLOW_OOD_PROXY_IP to override the verified OnDemand proxy allowlist.'
  exit 0
fi
[[ $# -le 1 ]] || fail 'Run with --help for usage.'

export OLLAMA_PORT="${OLLAMA_PORT:-11434}"
[[ $OLLAMA_PORT =~ ^[1-9][0-9]{0,4}$ ]] && (( OLLAMA_PORT <= 65535 )) || fail 'OLLAMA_PORT must be an integer from 1 to 65535.'
stack_ports='3306|4222|6666|8080|9000|9001|9200|9300|9380|9381'
[[ ! $OLLAMA_PORT =~ ^($stack_ports)$ ]] || fail "OLLAMA_PORT $OLLAMA_PORT is reserved by another service in this stack."
ollama_base_url="http://127.0.0.1:$OLLAMA_PORT"

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
base=$(cd -- "${1:-/scratch/$USER/ragflow-burst}" && pwd) || fail 'Bursting staging directory is missing.'
host=$(hostname -s)
[[ -n ${SLURM_JOB_ID:-} || $host == b-* ]] || fail 'Run this from the Bursting compute terminal.'
[[ $host =~ ^[A-Za-z0-9-]+$ ]] || fail 'Unexpected compute hostname.'

node_ip=${RAGFLOW_NODE_IP:-$(hostname -I | awk '{for (i=1;i<=NF;i++) if ($i ~ /^[0-9.]+$/) {print $i; exit}}')}
ipv4='^([0-9]{1,3}\.){3}[0-9]{1,3}$'
[[ $node_ip =~ $ipv4 && $node_ip != 127.* ]] || fail 'Set a valid non-loopback IPv4 address for RAGFLOW_NODE_IP.'

# NYU OnDemand forwards requests through either of its two verified proxy nodes.
ood_proxy_ips=(10.144.0.49 10.144.0.50)
if [[ -n ${RAGFLOW_OOD_PROXY_IP:-} ]]; then
  [[ $RAGFLOW_OOD_PROXY_IP =~ $ipv4 ]] || fail 'Set a valid IPv4 address for RAGFLOW_OOD_PROXY_IP.'
  ood_proxy_ips=("$RAGFLOW_OOD_PROXY_IP")
fi

command -v singularity >/dev/null || fail 'SingularityCE is required for the staged images.'
[[ -r $script_dir/serve-models.sh ]] || fail 'Copy serve-models.sh next to this launcher.'
images=$base/images
for image in ragflow-v1.0.0 mysql search silo kvrocks nats ollama; do
  [[ -s $images/$image.sif ]] || fail "Missing image: $images/$image.sif"
done

dataframe_canvas_id=${RAGFLOW_DATAFRAME_CANVAS_ID-b3c4c783acc742eca1524476c050059a}
dataframe_canvas_ids=$dataframe_canvas_id
if [[ ${RAGFLOW_DATAFRAME_CANVAS_IDS+x} ]]; then
  [[ ! ${RAGFLOW_DATAFRAME_CANVAS_ID+x} ]] || fail 'Choose either the single workflow ID or the allowlist.'
  dataframe_canvas_ids=$RAGFLOW_DATAFRAME_CANVAS_IDS
  [[ $dataframe_canvas_ids =~ ^[a-f0-9]{32}(,[a-f0-9]{32})*$ ]] || fail 'Invalid workflow allowlist.'
  dataframe_canvas_id=${dataframe_canvas_ids%%,*}
elif [[ ! ${RAGFLOW_DATAFRAME_CANVAS_ID+x} ]]; then
  dataframe_canvas_ids+=,8f9ac81c78944a76b56c000fd31607f9
fi
if [[ -n $dataframe_canvas_id ]]; then
  [[ $dataframe_canvas_id =~ ^[a-f0-9]{32}$ ]] || fail 'Set a valid RAGFlow workflow ID.'
  dataframe_api=$base/local-tools/bin/ragflow_server
  dataframe_input=$base/analysis-inputs
  dataframe_venv=$base/dataframe-venv
  dataframe_bridge=$script_dir/bursting_python_bridge.py
  dataframe_runner=$script_dir/run-dataframe-tool.sh
  dataframe_python=/share/apps/pyenv/py3.9
  [[ -x $dataframe_api && -r $dataframe_bridge && -x $dataframe_runner && -d $dataframe_input && -x $dataframe_venv/bin/python ]] || \
    fail 'Local dataframe tools are missing their built API, runner, bridge, input directory, or Python environment. See README.md.'
  [[ -x $dataframe_python/bin/python3.9 && -x /usr/bin/bwrap ]] || \
    fail 'Local dataframe tools require Bursting Python 3.9 and Bubblewrap.'
fi

state=$base/state-v1
mkdir -p "$state"/{mysql,kvrocks,nats,search,esconf,eslogs,silo,appconf,applogs} "$base/models" "$base/logs"
exec 9>"$state/launcher.lock"
flock -n 9 || fail 'Another RAGFlow launcher is already using this state directory.'
if ss -H -ltn | awk -v ports="$stack_ports|$OLLAMA_PORT" '$4 ~ (":(" ports ")$") {found=1} END {exit !found}'; then
  fail 'A required port is already in use. Use the running deployment or start on a fresh worker.'
fi

runtime=$(mktemp -d "/tmp/ragflow-${SLURM_JOB_ID:-burst}.XXXXXX")
log_dir=$(mktemp -d "$base/logs/run-${SLURM_JOB_ID:-burst}.XXXXXX")
printf 'Startup logs: %s\n' "$log_dir"
service_pids=()
cleanup() {
  if (( ${#service_pids[@]} )); then
    kill "${service_pids[@]}" 2>/dev/null || true
    wait "${service_pids[@]}" 2>/dev/null || true
  fi
  rm -rf -- "$runtime"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

start() {
  local name=$1
  shift
  "$@" >"$log_dir/$name.log" 2>&1 </dev/null &
  service_pids+=("$!")
}

wait_for() {
  local service=$1 attempt
  shift
  for ((attempt = 0; attempt < 90; attempt++)); do
    if "$@" >/dev/null 2>&1; then return 0; fi
    sleep 2
  done
  fail "Timed out waiting for $service. See $log_dir."
}

if [[ ! -s $state/credentials ]]; then
  printf 'MYSQL_ROOT_PASSWORD=%s\nKV_PASSWORD=%s\nELASTIC_PASSWORD=%s\nSILO_PASSWORD=%s\n' \
    "$(openssl rand -hex 20)" "$(openssl rand -hex 20)" \
    "$(openssl rand -hex 20)" "$(openssl rand -hex 20)" >"$runtime/credentials"
  install -m 600 "$runtime/credentials" "$state/credentials"
fi
set -a
source "$state/credentials"
set +a

if [[ ! -f $state/esconf/elasticsearch.yml ]]; then
  singularity exec "$images/search.sif" tar -C /usr/share/elasticsearch/config -cf - . | tar -C "$state/esconf" -xf -
fi
if [[ ! -f $state/appconf/service_conf.yaml.template ]]; then
  singularity exec "$images/ragflow-v1.0.0.sif" tar -C /ragflow/conf -cf - . | tar -C "$state/appconf" -xf -
fi

tokenizer=$state/cl100k_base.tiktoken
tokenizer_hash=223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7
if [[ ! -r $tokenizer ]]; then
  curl -fLsS --max-time 60 https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken -o "$runtime/tokenizer"
  printf '%s  %s\n' "$tokenizer_hash" "$runtime/tokenizer" | sha256sum -c -
  install -m 600 "$runtime/tokenizer" "$tokenizer"
fi
printf '%s  %s\n' "$tokenizer_hash" "$tokenizer" | sha256sum -c -

singularity exec "$images/kvrocks.sif" cat /var/lib/kvrocks/kvrocks.conf | \
  sed -E '/^[[:space:]]*(bind|port|dir|log-dir|pidfile|requirepass)[[:space:]]/d' >"$runtime/kvrocks.conf"
cat >>"$runtime/kvrocks.conf" <<EOF
bind 127.0.0.1
port 6666
dir /state
log-dir /state
pidfile /state/kvrocks.pid
requirepass $KV_PASSWORD
EOF

export MYSQL_HOST=127.0.0.1 MYSQL_USER=root MYSQL_PASSWORD="$MYSQL_ROOT_PASSWORD" MYSQL_DBNAME=rag_flow
export ES_HOST=127.0.0.1 KVROCKS_HOST=127.0.0.1 KVROCKS_PORT=6666 REDIS_PASSWORD="$KV_PASSWORD"
export NATS_HOST=127.0.0.1 MINIO_HOST=127.0.0.1 MINIO_USER=ragflow MINIO_PASSWORD="$SILO_PASSWORD"
export MINIO_ROOT_USER="$MINIO_USER" MINIO_ROOT_PASSWORD="$MINIO_PASSWORD"
export RAGFLOW_HOST=127.0.0.1 DOC_ENGINE=elasticsearch DB_TYPE=mysql CLICKHOUSE_HOST=127.0.0.1 CLICKHOUSE_TCP_PORT=9900
export OLLAMA_SIF="$images/ollama.sif" OLLAMA_MODELS="$base/models"

start ollama bash "$script_dir/serve-models.sh" serve
# The image uses MYSQL_USER to create a non-root user on first boot.
start mysql env -u MYSQL_USER -u MYSQL_PASSWORD singularity run -B "$state/mysql:/var/lib/mysql,$runtime:/var/run/mysqld" \
  "$images/mysql.sif" mysqld --bind-address=127.0.0.1 --mysqlx=OFF --max-allowed-packet=1G
start nats singularity exec -B "$state/nats:/state" "$images/nats.sif" /nats-server -a 127.0.0.1 -p 4222 -js -sd /state
start kvrocks singularity exec -B "$state/kvrocks:/state" "$images/kvrocks.sif" kvrocks -c "$runtime/kvrocks.conf"
start silo singularity exec -B "$state/silo:/data" "$images/silo.sif" silo server /data \
  --address 127.0.0.1:9000 --console-address 127.0.0.1:9001
search_bind="$state/esconf:/usr/share/elasticsearch/config,$state/search:/usr/share/elasticsearch/data,$state/eslogs:/usr/share/elasticsearch/logs"
start search env 'SINGULARITYENV_ES_JAVA_OPTS=-Xms1g -Xmx1g' singularity run -B "$search_bind" \
  "$images/search.sif" eswrapper -Enetwork.host=127.0.0.1 -Ediscovery.type=single-node \
  -Enode.store.allow_mmap=false -Expack.security.enabled=true -Expack.security.autoconfiguration.enabled=false

mysql=(env "MYSQL_PWD=$MYSQL_ROOT_PASSWORD" singularity exec "$images/mysql.sif" mysql -h127.0.0.1 -uroot)
wait_for MySQL "${mysql[@]}" -e 'SELECT 1'
"${mysql[@]}" -e 'CREATE DATABASE IF NOT EXISTS rag_flow CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci'
wait_for 'object storage' curl -fsS --max-time 3 http://127.0.0.1:9000/minio/health/live
wait_for Elasticsearch curl -sS --max-time 3 http://127.0.0.1:9200/

search_status() {
  printf 'user = "elastic:%s"\n' "$ELASTIC_PASSWORD" | \
    curl --config - -sS --max-time 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:9200/
}
if [[ $(search_status) == 401 ]]; then
  printf '%s\n%s\n' "$ELASTIC_PASSWORD" "$ELASTIC_PASSWORD" | \
    singularity exec -B "$search_bind" "$images/search.sif" /usr/share/elasticsearch/bin/elasticsearch-reset-password \
      -u elastic -b -i --url http://127.0.0.1:9200 >"$log_dir/search-auth.log" 2>&1
fi
[[ $(search_status) == 200 ]] || fail 'Elasticsearch did not accept the deployment credential.'

wait_for Ollama curl -fsS --max-time 3 "$ollama_base_url/api/tags"
models=$(curl -fsS --max-time 5 "$ollama_base_url/api/tags")
if [[ ${ORCHARD_DEMO:-0} == 1 ]]; then
  [[ $models == *'"bge-m3:latest"'* ]] || bash "$script_dir/serve-models.sh" embeddings
elif [[ $models != *'"llama3.2:3b"'* || $models != *'"bge-m3:latest"'* ]]; then
  printf 'A model is missing. Download both with this command from another Bursting terminal:\n'
  printf 'OLLAMA_PORT=%q OLLAMA_SIF=%q OLLAMA_MODELS=%q bash %q pull\n' \
    "$OLLAMA_PORT" "$OLLAMA_SIF" "$OLLAMA_MODELS" "$script_dir/serve-models.sh"
fi

app=(singularity exec --pwd /ragflow -B "$state/appconf:/ragflow/conf,$state/applogs:/ragflow/logs,$tokenizer:/ragflow/deps/cl100k_base.tiktoken:ro" "$images/ragflow-v1.0.0.sif")
"${app[@]}" /ragflow/entrypoint.sh --init-model-provider-tables >"$log_dir/migrate.log" 2>&1 || \
  fail "Database migrations failed. See $log_dir/migrate.log."
start admin "${app[@]}" /ragflow/bin/ragflow_server --admin --init-superuser
if [[ -n $dataframe_canvas_id ]]; then
  app_binds="$state/appconf:/ragflow/conf,$state/applogs:/ragflow/logs,$tokenizer:/ragflow/deps/cl100k_base.tiktoken:ro"
  if [[ ${ORCHARD_DEMO:-0} == 1 ]]; then
    source "$script_dir/demo/bootstrap.sh"
  fi
  local_binds="/usr:/burst-host-usr:ro,$dataframe_python:$dataframe_python:ro"
  local_binds+=",$dataframe_api:/ragflow/bin/ragflow_server:ro,$dataframe_bridge:/burst-analysis/bridge.py:ro"
  local_binds+=",$dataframe_runner:/burst-analysis/run-tool:ro"
  local_binds+=",$dataframe_input:/burst-analysis/input:ro,$dataframe_venv:/burst-analysis/venv:ro"
  local_binds+=",$script_dir:/burst-analysis/project:ro"
  start api env "SINGULARITYENV_BURSTING_DATAFRAME_CANVAS_ID=$dataframe_canvas_id" \
    "SINGULARITYENV_RAGFLOW_DATAFRAME_CANVAS_ID=$dataframe_canvas_id" \
    "SINGULARITYENV_RAGFLOW_DATAFRAME_CANVAS_IDS=$dataframe_canvas_ids" \
    SINGULARITYENV_RAGFLOW_DATAFRAME_RUNNER=/burst-analysis/run-tool \
    singularity exec --pwd /ragflow -B "$app_binds,$local_binds" \
    "$images/ragflow-v1.0.0.sif" /ragflow/bin/ragflow_server --api
else
  start api "${app[@]}" /ragflow/bin/ragflow_server --api
fi
if [[ ${ORCHARD_DEMO:-0} != 1 ]]; then
  start ingestor "${app[@]}" /ragflow/bin/ragflow_server --ingestor
  touch "$runtime/demo.conf"
fi

prefix=/rnode/$host/8080
cat >"$runtime/ragflow-ood-auth.js" <<'EOF'
(() => {
  const scriptPath = new URL(document.currentScript.src).pathname;
  const prefix = scriptPath.slice(0, scriptPath.lastIndexOf('/') + 1);
  const appHeader = 'X-Ragflow-Authorization';

  function isRagflowApi(url) {
    const target = new URL(url, location.href);
    return target.origin === location.origin &&
      (target.pathname.startsWith(prefix + 'api/') || target.pathname.startsWith(prefix + 'v1/'));
  }

  const originalFetch = window.fetch;
  window.fetch = function (input, init) {
    const request = input instanceof Request ? input : null;
    if (!isRagflowApi(request ? request.url : input)) return originalFetch.call(this, input, init);
    const headers = new Headers(init?.headers ?? request?.headers);
    const token = headers.get('Authorization');
    if (!token) return originalFetch.call(this, input, init);
    headers.delete('Authorization');
    headers.set(appHeader, token);
    return originalFetch.call(this, input, { ...init, headers });
  };

  const originalOpen = XMLHttpRequest.prototype.open;
  const originalSetHeader = XMLHttpRequest.prototype.setRequestHeader;
  const apiRequests = new WeakSet();
  XMLHttpRequest.prototype.open = function (method, url, ...args) {
    if (isRagflowApi(url)) apiRequests.add(this);
    else apiRequests.delete(this);
    return originalOpen.call(this, method, url, ...args);
  };
  XMLHttpRequest.prototype.setRequestHeader = function (name, value) {
    const mapped = apiRequests.has(this) && String(name).toLowerCase() === 'authorization' ? appHeader : name;
    return originalSetHeader.call(this, mapped, value);
  };
})();
EOF

cat >"$runtime/routes.conf" <<'EOF'
root /ragflow/web/dist;
location ^~ /api/v1/admin { proxy_pass http://127.0.0.1:9381; }
location ^~ /api/ { proxy_pass http://127.0.0.1:9380; }
location ^~ /v1/ { proxy_pass http://127.0.0.1:9380; }
location ~ ^/(entry|assets|chunk/(js|css))/ { try_files $uri =404; }
location / { try_files $uri $uri/ /index.html; }
EOF

# The packaged v1.0.0 UI assumes it is served at /. OnDemand serves it under /rnode.
cat >"$runtime/nginx.conf" <<EOF
daemon off;
worker_processes 1;
pid nginx.pid;
error_log stderr;
events { worker_connections 256; }
http {
  include /etc/nginx/mime.types;
  client_body_temp_path client_body;
  proxy_temp_path proxy;
  fastcgi_temp_path fastcgi;
  uwsgi_temp_path uwsgi;
  scgi_temp_path scgi;
  client_max_body_size 128m;
  access_log off;
  proxy_http_version 1.1;
  proxy_buffering off;
  proxy_read_timeout 600s;
  proxy_set_header Authorization \$ragflow_authorization;
  proxy_set_header X-Ragflow-Authorization "";
  server {
    listen 127.0.0.1:8080;
    set \$ragflow_authorization \$http_authorization;
    include "$runtime/routes.conf";
  }
  server {
    listen $node_ip:8080;
$(printf '    allow %s;\n' "${ood_proxy_ips[@]}")
    deny all;
    include "$runtime/demo.conf";
    set \$ragflow_authorization \$http_x_ragflow_authorization;
    include "$runtime/routes.conf";
    sub_filter_once off;
    sub_filter_types application/javascript text/javascript text/css;
    sub_filter '</head>' '<script src="$prefix/ragflow-ood-auth.js"></script></head>';
    sub_filter 'src="/' 'src="$prefix/';
    sub_filter 'href="/' 'href="$prefix/';
    sub_filter 'basename:"/"' 'basename:"$prefix/"';
    sub_filter 'location.origin+"/login"' 'location.origin+"$prefix/login"';
    sub_filter 'Ck=function(t){return"/"+t}' 'Ck=function(t){return"$prefix/"+t}';
    sub_filter 'if(t.code===0){o({language:m.getLanguage()});const{data:n}=t' 'if(t.code===0){const{data:n}=t';
    sub_filter 'm.saveLoginCredentials({authorization:a,token:g,userInfo:JSON.stringify(p)})}return t.code' 'm.saveLoginCredentials({authorization:a,token:g,userInfo:JSON.stringify(p)});o({language:m.getLanguage()})}return t.code';
    sub_filter 'url(/' 'url($prefix/';
$(for path in api/ v1/ assets/ entry/ vs/ pdfjs-dist/ logo.svg conf.json iconfont.js; do
    printf '    sub_filter '\''"/%s'\'' '\''"%s/%s'\'';\n' "$path" "$prefix" "$path"
done)
    location = /ragflow-ood-auth.js {
      alias "$runtime/ragflow-ood-auth.js";
      default_type application/javascript;
      add_header Cache-Control no-store;
    }
  }
}
EOF

nginx=(singularity exec "$images/ragflow-v1.0.0.sif" /usr/sbin/nginx -p "$runtime/" -c "$runtime/nginx.conf")
"${nginx[@]}" -t >"$log_dir/nginx-config.log" 2>&1 || fail "Web configuration failed. See $log_dir/nginx-config.log."
start web "${nginx[@]}"
ragflow_ready() {
  curl -fsS --max-time 5 http://127.0.0.1:8080/api/v1/system/healthz | \
    python3 -c 'import json,sys; sys.exit(json.load(sys.stdin).get("status") != "ok")'
}
wait_for RAGFlow ragflow_ready
if [[ ${ORCHARD_DEMO:-0} == 1 ]]; then
  printf 'Open privately in a new browser profile: https://ood.burst.hpc.nyu.edu%s/orchard#%s\n' "$prefix" "$session_key"
  printf 'Saved experiments: https://ood.burst.hpc.nyu.edu%s/history.html\n' "$prefix"
else
  printf 'RAGFlow is ready: https://ood.burst.hpc.nyu.edu%s/login\n' "$prefix"
  printf 'Ollama base URL for RAGFlow: %s\n' "$ollama_base_url"
fi
printf 'Leave this terminal running. Press Ctrl+C to stop the services.\n'

wait -n "${service_pids[@]}" || fail "A service exited. See $log_dir."
fail "A service stopped. See $log_dir."
