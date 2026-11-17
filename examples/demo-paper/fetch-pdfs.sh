#!/bin/sh
# Download the cited arXiv PDFs into references/. They are not stored in the
# repo because their licences do not allow it. The made-up reference has no PDF.
set -e
cd "$(dirname "$0")"
mkdir -p references
for pair in vaswani2017attention:1706.03762 he2016deep:1512.03385 kingma2015adam:1412.6980; do
  key=${pair%%:*}; id=${pair#*:}
  [ -f "references/$key.pdf" ] || { curl -fsSL -o "references/$key.pdf" "https://arxiv.org/pdf/$id"; sleep 3; }
done
ls references
