#!/bin/bash
# GD7 batch v1, second resume under amendment v1.2 (perf_run.py gates on
# Tetragon's Prometheus counter instead of the rotated container log).
# The first resume stopped at "P rep2 C1" (run gd7-perf-C1-rep2-1796895930034890657,
# kept as failed). Same remaining order as gd7-batch-v1.sh; lab must be in C1.
#   sudo nohup bash evaluation/gd7-batch-v1-resume2.sh > ~/gd7-batch-v1-resume2.log 2>&1 &
set -euo pipefail
cd "$(dirname "$0")/.."
P="python3 evaluation/perf_run.py"
C="python3 evaluation/conditions.py goto"
B="python3 evaluation/blast_run.py"
step() { echo "== $(date -u +%FT%TZ) $*"; }

step start; python3 evaluation/conditions.py status | head -2 || true
step check C1; $C C1 --check-only

step P rep2 C1; $P --condition C1 --label rep2
step goto C0; $C C0
step P rep2 C0; $P --condition C0 --label rep2

step P rep3 C0; $P --condition C0 --label rep3
step goto C1; $C C1
step P rep3 C1; $P --condition C1 --label rep3
for r in rep1 rep2 rep3; do step B0 $r; $B --state B0 --label $r; done
for r in rep1 rep2 rep3; do step B2 $r; $B --state B2 --label $r; done
step D 10 auto cases; python3 mitigation/run_s2.py --protocol evaluation/gd7-d-protocol.json
step goto C2; $C C2
for r in rep1 rep2 rep3; do step B1 $r; $B --state B1 --label $r; done
step P rep3 C2; $P --condition C2 --label rep3
step P rep3 C3; $P --condition C3 --label rep3

step final; python3 evaluation/conditions.py status | head -2 || true
echo BATCH-DONE
