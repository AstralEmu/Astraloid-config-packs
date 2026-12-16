#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Runs the validator and builder tests. Used locally and by the validate workflow.
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
python3 -I "$root/tests/test_validate.py" -v
bash "$root/tests/run.sh"
