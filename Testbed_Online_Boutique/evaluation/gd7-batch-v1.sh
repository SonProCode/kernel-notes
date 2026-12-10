#!/bin/bash
# GD7 official batch (protocol v1). Run on lab-cp from ~/Testbed_Online_Boutique:
#   sudo nohup bash evaluation/gd7-batch-v1.sh > ~/gd7-batch-v1.log 2>&1 &
# Stops at the first failure and leaves the lab where it stopped (every step
# saves its own evidence). Failed runs are kept; a re-run is a new run.
set -euo pipefail
cd "$(dirname "$0")/.."
P="python3 evaluation/perf_run.py"
C="python3 evaluation/conditions.py goto"
B="python3 evaluation/blast_run.py"
step() { echo "== $(date -u +%FT%TZ) $*"; }

step start; python3 evaluation/conditions.py status | head -2 || true

# Block P, repetition 1: C0 -> C1 -> C2 -> C3
step goto C0; $C C0
step P rep1 C0; $P --condition C0 --label rep1
step goto C1; $C C1
step P rep1 C1; $P --condition C1 --label rep1
step goto C2; $C C2
step P rep1 C2; $P --condition C2 --label rep1
step P rep1 C3; $P --condition C3 --label rep1

# Block P, repetition 2: C3 -> C2 -> C1 -> C0
step P rep2 C3; $P --condition C3 --label rep2
step P rep2 C2; $P --condition C2 --label rep2
step goto C1; $C C1
step P rep2 C1; $P --condition C1 --label rep2
step goto C0; $C C0
step P rep2 C0; $P --condition C0 --label rep2

# Block P, repetition 3: C0 -> C1 -> C2 -> C3, with blocks B/D while in C1/C2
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
