#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 || ( $1 != serve && $1 != pull && $1 != embeddings ) ]]; then
  printf 'Usage: bash serve-models.sh {serve|pull|embeddings}\n' >&2
  exit 2
fi

export OLLAMA_HOST="127.0.0.1:${OLLAMA_PORT:-11434}"
export OLLAMA_MODELS="${OLLAMA_MODELS:-${SCRATCH:-$HOME}/ragflow/ollama-models}"
export OLLAMA_NO_CLOUD=1

ollama_command=(ollama)
if [[ -n ${OLLAMA_SIF:-} ]]; then
  if command -v apptainer >/dev/null; then
    ollama_command=(apptainer exec)
  elif command -v singularity >/dev/null; then
    ollama_command=(singularity exec)
  else
    printf 'Install or load SingularityCE or Apptainer to use OLLAMA_SIF.\n' >&2
    exit 1
  fi
  if [[ ${OLLAMA_NVIDIA:-0} == 1 ]]; then
    ollama_command+=(--nv)
  fi
  mkdir -p "$OLLAMA_MODELS"
  ollama_command+=(
    --bind "$OLLAMA_MODELS:/models"
    --env "OLLAMA_MODELS=/models,OLLAMA_HOST=$OLLAMA_HOST,OLLAMA_NO_CLOUD=1"
    "$OLLAMA_SIF" /bin/ollama
  )
fi

case $1 in
  serve)
    mkdir -p "$OLLAMA_MODELS"
    exec "${ollama_command[@]}" serve
    ;;
  embeddings)
    "${ollama_command[@]}" pull bge-m3:latest
    ;;
  pull)
    "${ollama_command[@]}" pull llama3.2:3b
    "${ollama_command[@]}" pull bge-m3:latest
    ;;
esac
