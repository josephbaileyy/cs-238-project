# SWE-bench Pro hard tasks, native arm64 (Nov 26)

AI-assisted (Claude). 29 tasks from Scale's SWE-bench Pro (v2 images, public set), chosen from the "hard" tasks, rebuilt as native arm64 images so they run without emulation on an Apple-silicon Mac.

- `hard30.csv`: instance id, repo, language, split (24 dev / 5 held-out). The 30th task, qutebrowser-3e21c821, was dropped: its pinned PyQt5 has no arm64 build and would not compile against the distribution's Qt. It has no folder in `tasks/`, so the loader skips it.
- `tasks/<instance_id>/`: Harbor-format task folders. `instruction.md` is the prompt. `tests/` holds Scale's verifier (`test.sh`, `run_script.sh`, `parser.py`, `config.json` with FAIL_TO_PASS / PASS_TO_PASS, `test_patch.patch`), and `solution/gold_patch.diff` holds the reference fix. `task.toml` names the native image (`cs238n/<short id>`).
- `native/`: how the images were built. `HARD30_BUILD.md` gives per-task tags, sizes, test times and every deviation from Scale's environment; `dockerfiles/` holds the Dockerfiles. The build scripts expect `SCRATCH` to point at a working directory.

**Validity.** Every task passed both checks under Harbor before use: the reference fix gives reward 1, and the untouched repo gives reward 0. Tasks that failed either check were dropped, not patched.

**Use.** `python -m harness.swepro` (see `harness/README.md`, "SWE-bench Pro on Docker"). The images exist only locally (about 104 GB in total). Rebuilding them needs Scale's amd64 images from `ghcr.io/scaleapi/swe-bench_pro-v2` and the Dockerfiles here.
