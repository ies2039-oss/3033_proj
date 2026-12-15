#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
case "${1:-}" in
  --help) echo 'bash demo.sh [--history | --check | --benchmark]'; exit ;;
  --history) python3 -m demo.history output-history.html; echo "Open $PWD/output-history.html"; exit ;;
  --check) python3 -m unittest discover -s tests; exit ;;
  --benchmark|'') ;;
  *) echo 'Use bash demo.sh --help' >&2; exit 2 ;;
esac
[[ $(hostname -s) == b-* && -n ${SLURM_JOB_ID:-} ]] || {
  echo 'Open a terminal inside your NYU Bursting Jupyter allocation, or use bash demo.sh --history.' >&2
  exit 1
}
for tool in singularity curl sha256sum flock openssl ss tar; do
  command -v "$tool" >/dev/null || { echo "Missing $tool on this worker." >&2; exit 1; }
done
export PATH="/share/apps/pyenv/py3.9/bin:$PATH"
export DEMO_MODE=review
base="$PWD/.review"
if [[ ${1:-} == --benchmark ]]; then
  export DEMO_MODE=benchmark
  base="/scratch/$USER/orchard-demo"
fi
mkdir -p "$base"/{images,analysis-inputs,local-tools/bin,cache,tmp}
exec 8>"$base/setup.lock"
flock -n 8 || { echo 'Your demo is already running or installing.' >&2; exit 1; }
unset GROQ_API_KEY OPENAI_API_KEY RAGFLOW_E2E_AUTHORIZATION RAGFLOW_DATAFRAME_CANVAS_ID RAGFLOW_DATAFRAME_CANVAS_IDS
export SINGULARITY_CACHEDIR="$base/cache" SINGULARITY_TMPDIR="$base/tmp"
python3 -m demo.history "$base/history.html"
echo "Offline history ready in $base/history.html"
python3 -m demo.access "$base/invitation.json"
if [[ $DEMO_MODE == review ]]; then
  python3 -m demo.review stage "$base"
else
  cp evaluation/orchard/orchard_benchmark.csv "$base/analysis-inputs/"
fi
bash demo/stage.sh "$base"
export ORCHARD_DEMO=1
exec bash start-ragflow-burst.sh "$base"
