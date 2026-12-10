#!/bin/bash
# GD7 block P at load level L2 (30 users, Q2), protocol v1.2 tools.
# Same rotation as batch v1: C0->C3, C3->C0, C0->C3. Block P only (B/D are
# load-independent and were measured in batch v1). Lab starts in C2.
#   sudo nohup bash evaluation/gd7-batch-l2.sh > ~/gd7-batch-l2.log 2>&1 &
# Stops at the first failure; failed runs are kept, a re-run is a new run.
set -euo pipefail
cd "$(dirname "$0")/.."
P="python3 evaluation/perf_run.py --users 30"
C="python3 evaluation/conditions.py goto"
step() { echo "== $(date -u +%FT%TZ) $*"; }

step start; python3 evaluation/conditions.py status | head -2 || true

step goto C0; $C C0
step L2 rep1 C0; $P --condition C0 --label l2-rep1
step goto C1; $C C1
step L2 rep1 C1; $P --condition C1 --label l2-rep1
step goto C2; $C C2
step L2 rep1 C2; $P --condition C2 --label l2-rep1
step L2 rep1 C3; $P --condition C3 --label l2-rep1

step L2 rep2 C3; $P --condition C3 --label l2-rep2
step L2 rep2 C2; $P --condition C2 --label l2-rep2
step goto C1; $C C1
step L2 rep2 C1; $P --condition C1 --label l2-rep2
step goto C0; $C C0
step L2 rep2 C0; $P --condition C0 --label l2-rep2

step L2 rep3 C0; $P --condition C0 --label l2-rep3
step goto C1; $C C1
step L2 rep3 C1; $P --condition C1 --label l2-rep3
step goto C2; $C C2
step L2 rep3 C2; $P --condition C2 --label l2-rep3
step L2 rep3 C3; $P --condition C3 --label l2-rep3

step final; python3 evaluation/conditions.py status | head -2 || true
echo BATCH-DONE
