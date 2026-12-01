#!/usr/bin/env sh
# Schema-validate every manifest offline-ish with kubeconform
# (https://github.com/yannh/kubeconform); it downloads JSON schemas on first run.
set -eu
cd "$(dirname "$0")/.."
kubeconform -strict -summary \
  -schema-location default \
  -schema-location 'https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json' \
  -ignore-filename-pattern kustomization \
  manifests/
