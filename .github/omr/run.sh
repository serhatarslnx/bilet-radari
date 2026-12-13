#!/usr/bin/env bash
# omr-in/ içindeki nota görsellerini Audiveris ile okur, omr-out/ içine .mxl ve status.json yazar.
# Kullanım: run.sh <audiveris-çalıştırılabilir>
set -u
AUD="$1"
rm -rf omr-out work && mkdir -p omr-out work
outs=()
log=""
for f in $(ls omr-in/* 2>/dev/null | sort); do
  b=$(basename "${f%.*}")
  timeout 900 "$AUD" -batch -option org.audiveris.omr.text.Language.defaultSpecification=tur+eng -export -output "work/$b" "$f" > "work/$b.log" 2>&1 || true
  n=0
  while IFS= read -r m; do
    n=$((n + 1)); name="$b-$n.mxl"; cp "$m" "omr-out/$name"; outs+=("$name")
  done < <(find "work/$b" -name '*.mxl' | sort)
  if [ "$n" = 0 ]; then
    log+="$b: $(grep -E 'WARN|ERROR' "work/$b.log" | sed -E 's/^[0-9: ,-]+//' | tail -n 5 | tr '\n' ' ')"$'\n'
  fi
done
python3 - "$log" "${outs[@]}" <<'PY'
import json, sys
json.dump({"ok": len(sys.argv) > 2, "outputs": sys.argv[2:], "log": sys.argv[1]}, open("omr-out/status.json", "w"), ensure_ascii=False)
PY
cat omr-out/status.json
