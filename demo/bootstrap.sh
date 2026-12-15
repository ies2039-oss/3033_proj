# Sourced only by the dedicated demo launch, after the stock migration.
# The demo uses the patched API for provisioning, without enabling tools until
# the server has assigned and verified the new canvas IDs.
[[ $base == "$script_dir/.review" || $base == "/scratch/$USER/orchard-demo" ]] || fail 'Use bash demo.sh for a dedicated demo installation.'
# v1.0.0 lacks fields written by the pinned API during signup and ingestion.
for field in 'tenant default_role_id INT NULL' \
             'user_tenant scoring_id VARCHAR(256) NULL' \
             'user_tenant tenant_scoring_id VARCHAR(35) NULL' \
             'document restored_version BIGINT NULL' \
             'knowledgebase version BIGINT NOT NULL DEFAULT 0'; do
  read -r table column definition <<<"$field"
  present=$("${mysql[@]}" -Nse "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema='rag_flow' AND table_name='$table' AND column_name='$column'")
  if [[ $present == 0 ]]; then
    "${mysql[@]}" rag_flow -e "ALTER TABLE $table ADD COLUMN $column $definition"
  fi
done
start ingestor "${app[@]}" /ragflow/bin/ragflow_server --ingestor
start setup-api singularity exec --pwd /ragflow -B "$app_binds,$dataframe_api:/ragflow/bin/ragflow_server:ro" \
  "$images/ragflow-v1.0.0.sif" /ragflow/bin/ragflow_server --api
setup_pid=${service_pids[-1]}
wait_for 'setup API' curl -fsS --max-time 5 http://127.0.0.1:9380/api/v1/system/healthz
echo 'Preparing datasets and GPT-OSS workflows…'
dataframe_canvas_ids=$(python3 -m demo.provision "$state" "$runtime" "$OLLAMA_PORT") || \
  fail "Workspace setup failed. Check $log_dir/setup-api.log and $log_dir/ingestor.log."
if [[ $DEMO_MODE == review && ! -e $state/history-loaded ]]; then
  python3 -m demo.review history "$state" | "${mysql[@]}" --default-character-set=utf8mb4 rag_flow > "$log_dir/import.log" 2>&1 || fail "History import failed. See $log_dir/import.log"
  touch "$state/history-loaded"
fi
dataframe_canvas_id=${dataframe_canvas_ids%%,*}
kill "$setup_pid"
wait "$setup_pid" || true
unset 'service_pids[-1]'

# The fragment in the printed URL is stripped before navigating to RAGFlow.
# Never expose a demo session via a predictable public route.
ln -sfn "$runtime/session.json" "$state/demo-session.json"
session_key=$(openssl rand -hex 24)
cp "$script_dir/demo/session.html" "$runtime/open.html"
cp "$base/history.html" "$runtime/history.html"
cat > "$runtime/demo.conf" <<EOF
location = /orchard { alias "$runtime/open.html"; default_type text/html; add_header Cache-Control no-store; }
location = /history.html { alias "$runtime/history.html"; default_type text/html; }
location = /session-$session_key { alias "$runtime/session.json"; default_type application/json; add_header Cache-Control no-store; }
EOF
