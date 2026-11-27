# Native arm64 rebuild of 5 SWE-bench Pro tasks (Nov 26, M2 Max, Docker Desktop)

Method ("transplant"): native toolchain image matching Scale's (golang:1.24.3-bookworm, node:18.20.8-bullseye,
debian:bookworm python 3.11) + Scale's apt packages; /app (repo at task commit, sanitized git) and /go/pkg
(Go module sources) copied verbatim from Scale's amd64 image; only compiled pieces rebuilt for arm64.
Dockerfiles: hy/*.Dockerfile. Rebuilding from Scale's published Dockerfiles failed for 4/5
(vanished Go module csaf-poc v3.0.0, bullseye-security arm64 404, PyQt5 wheels x86-only, disk full).

Deviations from Scale's image:
- NodeBB: sharp 0.28.3 reinstalled for arm64; bullseye-security apt source dropped.
- qutebrowser: PyQt5 5.15.9 / PyQtWebEngine 5.15.6 from Debian bookworm (Qt 5.15.8 instead of 5.15.2);
  Python 3.11.2 (system) instead of 3.11.13; other pip packages pinned to Scale's freeze (hy/qute-req.txt).
- navidrome: taglib v2.0.2 built from source (same version as Scale's image).

Validation (reference fix must pass, untouched repo must fail): 5/5 pass both.

Job wall clock (3 concurrent): oracle 7.1 min, nop 7.4 min, Haiku 8.0 min.
Emulated oracle job on the same 5 tasks: 50 min (vuls-5af1a227 hit the 50-min verifier timeout).
