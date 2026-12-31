#!/usr/bin/env bash
# Copy the reader components the public site reuses. The app in frontend/ is the source; never edit the copies.
#   scripts/sync-site-components.sh          copy
#   scripts/sync-site-components.sh --check  exit 1 if a copy is out of date
set -euo pipefail
cd "$(dirname "$0")/.."

files=(
  app/globals.css app/paper-view.css app/explain-models.ts app/components/paper-view.tsx app/components/source-panel.tsx
  app/glossary.ts app/diagram-columns.ts app/diagram-flow.ts app/interactive-models.ts app/walkthrough-models.ts
  app/widgets/attention-math.ts app/widgets/latex-highlight.ts app/widgets/provenance.ts app/widgets/table-numbers.ts
  app/components/walkthrough/glossary-text.tsx app/components/walkthrough/step-diagram.tsx
  app/components/walkthrough/widgets/equation-walker.tsx app/components/walkthrough/widgets/results-explorer.tsx
  app/components/walkthrough/widgets/attention-demo.tsx app/components/walkthrough/widgets/algorithm-card.tsx
  app/components/walkthrough/widgets/worked-example.tsx
)
for font in frontend/public/fonts/*; do files+=("public/fonts/$(basename "$font")"); done

stale=0
for file in "${files[@]}"; do
  if [[ "${1:-}" == "--check" ]]; then
    cmp -s "frontend/$file" "site/$file" || { echo "out of date: site/$file"; stale=1; }
  else
    mkdir -p "site/$(dirname "$file")"
    cp "frontend/$file" "site/$file"
  fi
done
exit "$stale"
