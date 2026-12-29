#!/usr/bin/env bash
set -euo pipefail

echo "[1/4] Instalando utilitarios de sistema e ffmpeg..."
sudo apt-get update -y
sudo apt-get install -y --no-install-recommends \
  apt-transport-https \
  ca-certificates \
  curl \
  gnupg \
  ffmpeg

echo "[2/4] Instalando Google Cloud CLI (gcloud)..."
if ! command -v gcloud >/dev/null 2>&1; then
  curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg \
    | sudo gpg --dearmor -o /usr/share/keyrings/cloud.google.gpg
  echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] https://packages.cloud.google.com/apt cloud-sdk main" \
    | sudo tee /etc/apt/sources.list.d/google-cloud-sdk.list >/dev/null
  sudo apt-get update -y
  sudo apt-get install -y --no-install-recommends google-cloud-cli
fi

echo "[3/4] Instalando Plaud CLI (@plaud-ai/cli)..."
npm install -g @plaud-ai/cli

echo "[4/4] Instalando dependencias Python do projeto..."
python3 -m pip install --upgrade pip
if [ -f "requirements.txt" ]; then
  python3 -m pip install --no-cache-dir -r requirements.txt
fi

echo "Setup concluido com sucesso."
