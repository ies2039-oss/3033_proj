#!/usr/bin/env bash
# Invoked under demo.sh's exclusive installation lock.
set -euo pipefail
umask 077
base=$1
revision=ce7a819c61d3c83cca491c2a6500e38654beddbe
trap 'echo "Installation stopped at line $LINENO. Check scratch space and network, then rerun bash demo.sh." >&2' ERR
# Shared scratch is persistent but slow at extracting thousands of small files.
# Keep final images there and prefer worker-local storage for temporary builds.
work=$base/tmp
if (( $(df -Pk /tmp | awk 'END {print $4}') >= 10485760 )); then
  work=$(mktemp -d /tmp/orchard-build.XXXXXX)
  cleanup_build() {
    # Go unpacks modules into read-only directories, including its toolchain.
    if [[ -d $work/go/path/pkg/mod ]]; then
      chmod -R u+w "$work/go/path/pkg/mod"
    fi
    rm -rf -- "$work"
  }
  trap cleanup_build EXIT
fi
pull() {
  local image="$base/images/$1.sif"
  if [[ ! -s $image ]]; then
    echo "Downloading $2"
    local temp=$work
    # The GPU libraries in the upstream Ollama image can fill a small root disk.
    if [[ $1 == ollama ]]; then temp=$base/tmp; fi
    SINGULARITY_TMPDIR="$temp" singularity pull --force "$image.part.sif" "docker://$2"
    mv "$image.part.sif" "$image"
  fi
}
python=/share/apps/pyenv/py3.9/bin/python3.9
[[ -x $python && -x /usr/bin/bwrap ]] || { echo 'Need Bursting Python 3.9 and Bubblewrap.' >&2; exit 1; }
venv=$base/dataframe-venv
if [[ ! -f $venv/.ready ]]; then
  "$python" -m venv "$venv"
  "$venv/bin/python" -m pip install --no-cache-dir numpy==2.0.2 pandas==2.3.3 matplotlib==3.9.4 scikit-learn==1.6.1
  MPLBACKEND=Agg MPLCONFIGDIR="$venv/matplotlib-cache" "$venv/bin/python" -c 'import matplotlib.font_manager, sklearn, pandas'
  touch "$venv/.ready"
fi
cp evaluation/orchard/orchard_benchmark.csv "$base/analysis-inputs/"
python3 -m demo.data "$base"
pull ragflow-v1.0.0 infiniflow/ragflow:v1.0.0
pull mysql mysql:8.0.40
pull search elasticsearch:8.11.3
pull silo pgsty/silo:RELEASE.2026-08-06T00-00-00Z
pull kvrocks apache/kvrocks:2.16.0
pull nats nats:2.14.2
pull ollama ollama/ollama:latest

# The stock server lacks the course project's owner-scoped dataframe tools.
bin=$base/local-tools/bin
if [[ ! -x $bin/ragflow_server || ! -f $bin/$revision ]]; then
  pull builder infiniflow/github_action_runner:latest
  src=$work/source-$revision
  mkdir -p "$src" "$base/build-cache" "$work/go"
  curl -fLsS --retry 3 "https://codeload.github.com/ies2039-oss/3033_proj/tar.gz/$revision" |
    tar -xz --strip-components=1 -C "$src"
  echo "Building the project API from $revision. See $base/build.log"
  singularity exec --cleanenv --pwd /ragflow -B "$src:/ragflow,$base/build-cache:/build-cache,$work/go:/go-work" \
    "$base/images/builder.sif" bash -ec '
      export HOME=/build-cache GOPATH=/go-work/path GOCACHE=/go-work/cache
      export GOMAXPROCS=6 CMAKE_BUILD_PARALLEL_LEVEL=4 GOPROXY=https://proxy.golang.org,direct
      export RAGFLOW_NATIVE_LIBS_DIR=/build-cache/native
      bash build.sh --cpp
      bash build.sh --go
    ' >"$base/build.log" 2>&1
  install -m 700 "$src/bin/ragflow_server" "$bin/ragflow_server"
  touch "$bin/$revision"
fi
