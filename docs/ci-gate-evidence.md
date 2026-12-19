# CI gate evidence

This note shows that the CI workflow ([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)) blocks bad code. It records one deliberate test failure, the revert that fixed it, and a separate check of the coverage limit.

All runs are on branch `Week3` of `carolynjung/10x-engineer-project-repo`.

## Summary

| Stage | Commit | CI run | Result |
|---|---|---|---|
| Workflow added | `8451873` | [Run 1](https://github.com/carolynjung/10x-engineer-project-repo/actions/runs/50413849970) | Passed |
| Test broken on purpose | `61cfd11` | [Run 2](https://github.com/carolynjung/10x-engineer-project-repo/actions/runs/50422050116) | **Failed** |
| Break reverted | `dc271b3` | [Run 3](https://github.com/carolynjung/10x-engineer-project-repo/actions/runs/50424259768) | Passed |

## 1. What was broken

In `backend/tests/test_api.py`, `TestHealth.test_health_check` was changed to expect the wrong status:

```diff
-        assert response.json() == {"status": "healthy", "version": __version__}
+        assert response.json() == {"status": "broken", "version": __version__}
```

This is a wrong value, not a syntax error. The code still passes lint, so only the tests can catch it.

## 2. The failed run

- **Commit:** `61cfd11a831e39b2b9705597694759264c9e783a`
- **Run:** https://github.com/carolynjung/10x-engineer-project-repo/actions/runs/50422050116
- **Failed step:** `Run tests with coverage`. It runs only if `Lint with ruff` has passed.

Key log lines:

```text
FAILED tests/test_api.py::TestHealth::test_health_check - AssertionError: assert {'status': 'h...ion': '0.1.0'} == {'status': 'b...ion': '0.1.0'}
  Differing items:
  {'status': 'healthy'} != {'status': 'broken'}
================== 1 failed, 217 passed, 3 warnings in 1.07s ===================
Error: Process completed with exit code 1.
```

The `test (3.11)` job failed. GitHub then cancelled `test (3.10)`, because by default one failed matrix job stops the others.

Screenshots, kept here because GitHub logs expire:

![Failed CI run, screenshot 1](ci-gate-failed-run-1.png)
![Failed CI run, screenshot 2](ci-gate-failed-run-2.png)
![Failed CI run, screenshot 3](ci-gate-failed-run-3.png)

## 3. The revert and the passing run

The break was undone with `git revert`, so both commits stay in the history.

- **Revert commit:** `dc271b341902650b60a9019aa161a74690544827`
- **Run:** https://github.com/carolynjung/10x-engineer-project-repo/actions/runs/50424259768

![Passing CI run after the revert](ci-gate-passing-run.png)

## 4. The coverage limit also blocks

The full suite covers 100% of `app`, so it cannot fall below the 80% limit. To test the limit, only one test file was run locally (Python 3.13.3), from `backend/`:

```bash
python -m pytest tests/test_utils.py --cov=app --cov-fail-under=80; echo $?
```

```text
TOTAL               197     77    61%

FAIL Required test coverage of 80% not reached. Total coverage: 60.91%
48 passed, 44 warnings in 0.18s
1
```

All 48 tests passed, but the exit code was `1`. The coverage limit alone caused the failure. CI uses the same `--cov-fail-under=80` option, and any non-zero exit code fails the job.
