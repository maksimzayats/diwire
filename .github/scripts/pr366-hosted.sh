#!/usr/bin/env bash
set -euo pipefail

export BASE_SHA=6cdb1353e05c6760f4848bd0ff4a465bcba01b92
export CANDIDATE_SHA=315d4f2edd02940b247446dc868e03d5c1aa85a4
export STUDY_CASE=h004
export STUDY_ROOT="$RUNNER_TEMP/pr366-h004"
proof_commit=efb0276922b36a41b6a2b0ceca9493d14de6ff15
proof_dir=performance-evidence/2026-10-29-five-issues

git fetch --no-tags origin refs/pull/366/head refs/heads/research/five-optimization-proofs-20261029
if ! git cat-file -e "$CANDIDATE_SHA^{commit}"; then
    git fetch --no-tags https://github.com/suveiko/diwire.git "$CANDIDATE_SHA"
fi
git merge-base --is-ancestor "$BASE_SHA" "$CANDIDATE_SHA"
git diff --exit-code "$BASE_SHA" "$CANDIDATE_SHA" -- uv.lock tests/benchmarks tests/performance/test_cleanup_registration_workloads.py tools/performance_suite.json
mkdir -p "$proof_dir"
for name in hosted_study.py.txt bench_candidates.py.txt bench_targeted.py.txt bench_controls.py.txt test_proof_semantics.py.txt conftest.py.txt protocol.json; do
    git show "$proof_commit:$proof_dir/$name" > "$proof_dir/$name"
done

# Keep the pinned h004 workload and acceptance criteria. Check out the two
# exact subjects in place of reconstructing a patch on the October baseline.
uv run --locked --python 3.14.10 python - "$proof_dir/hosted_study.py.txt" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
script = path.read_text()
start = script.index("for i in range(6):")
end = script.index("\nPLAN=", start)
script = (
    script[:start]
    + """for source, revision in (('h000', BASE), ('h004', CANDIDATE)):
    path = ROOT / 'candidates' / source
    path.parent.mkdir(exist_ok=True)
    subprocess.run(['git', '-C', str(REPO), 'worktree', 'add', '--detach', str(path), revision], check=True)
    assert subprocess.check_output(['git', '-C', str(path), 'rev-parse', 'HEAD'], text=True).strip() == revision
"""
    + script[end:]
)
script = script.replace(
    "BASE='6f225bf30bc8dc5e9f0f907c126396534ad6aef9'",
    "BASE = os.environ['BASE_SHA']\nCANDIDATE = os.environ['CANDIDATE_SHA']",
    1,
)
script = script.replace("'baseline':BASE,'cpu':CPU", "'baseline':BASE,'candidate':CANDIDATE,'cpu':CPU", 1)
script = script.replace("CPU=min(os.sched_getaffinity(0))", "CPU=max(os.sched_getaffinity(0))", 1)
compile(script, str(path), 'exec')
path.write_text(script)
PY

printf 'Runner affinity before pinning: '
taskset -pc $$
uname -a
lscpu
uv run --locked --python 3.14.10 python "$proof_dir/hosted_study.py.txt"
