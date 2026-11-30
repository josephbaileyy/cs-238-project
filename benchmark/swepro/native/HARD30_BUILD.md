# Hard-30 native arm64 build (Nov 26–27, M2 Max, Docker Desktop)

**Result: 29 of 30 tasks valid natively.** Valid = Scale's reference fix gets reward 1 (all required tests passed) and the
untouched repo gets reward 0, both via Harbor `-a oracle` / `-a nop`, with test counts read from `verifier/test-stdout.txt`.
No paid model was run. Dropped: qutebrowser-3e21c821 (reason in table).

- Split of the 29 valid: 24 dev, 5 held-out (the dropped task was dev). By language: Go 12, Python 11, JS/TS 6.
- Harbor task folders: `scratchpad/pro-pilot/tasks_hard30/` (29 tasks, each `task.toml` docker_image -> `cs238n/<tag>`).
- Disk: Docker uses 104 GB of 248 GB in total, which includes about 2.5 GB of non-project images (messageboard, alpine, Harbor sidecar).
  All Scale (amd64) originals were deleted after validation, and the build cache was cleared.
- Shared Go layers (`cs238n/deps-*`, one layer each for the union module cache): flipt 13.1 GB (3 tasks), navidrome 4.7 GB (3),
  teleport-go116 3.0 GB (2), teleport-go118 4.0 GB (2), vuls-go12212 4.9 GB (1). Per-task unique size is in the table.
  (The first build stacked one COPY per task, which stored duplicates; I rebuilt those layers as single layers and rechecked all 10
  affected tasks: all still valid.)

## Method by language
- **Go:** a native golang image with the same version and OS as Scale's, plus Scale's apt/apk packages; a shared deps layer with the
  union of the tasks' `/go/pkg/mod`; `/app`, `/preprocess.sh` and `/build.sh` copied from Scale's image; prebuilt binaries rebuilt for
  arm64 and the Go build cache warmed natively (Scale's amd64 `/root/.cache` is not copied).
- **JS:** a native node image with the same version and OS; `/app` including `node_modules` copied; x64-only platform packages
  (esbuild, swc, netlify proxy) added as their arm64 builds at the same version; sharp reinstalled at the same version
  (`hy/fix_node_platform.sh`).
- **Python:** `python:<same x.y.z>-slim-<same codename>` (or the same Ubuntu image); Scale's manually installed apt packages
  reinstalled; site-packages, Python scripts and `/root/.gitconfig` copied; every installed package that ships compiled code is
  reinstalled natively at the same version (the list is computed inside Scale's image); a check confirms no x86 `.so` files remain,
  apart from inert debugpy and selenium helpers.
- **ENV** copied from `docker image inspect` of Scale's image, apart from base-image variables.

## Per task
| task | lang | repo | split | image | size / shared / unique | oracle | nop | verify min | deviations |
|---|---|---|---|---|---|---|---|---|---|
| nodebb-8168c6c4 | js | NodeBB/NodeBB | heldout | `cs238n/nodebb-8168c6c4` | 2.36GB / 1.385GB / 975.9MB | 1.0 (311/311) | 0.0 (307/311) | 0.4m | node:18.20.8-bullseye; bullseye-security apt source dropped; sharp 0.28.3 reinstalled for arm64 |
| ansible-40ade1f8 | python | ansible/ansible | dev | `cs238n/ansible-40ade1f8` | 1.5GB / 135.8MB / 1.364GB | 1.0 (48/48) | 0.0 (0/48) | 0.4m | python:<same x.y.z>-slim-bookworm; pure-Python site-packages + scripts + /app copied; compiled dists reinstalled natively at same versions |
| ansible-d33bedc4 | python | ansible/ansible | dev | `cs238n/ansible-d33bedc4` | 1.55GB / 220.7MB / 1.329GB | 1.0 (107/107) | 0.0 (81/107) | 0.4m | python:<same x.y.z>-slim-bookworm; pure-Python site-packages + scripts + /app copied; compiled dists reinstalled natively at same versions |
| ansible-de5858f4 | python | ansible/ansible | heldout | `cs238n/ansible-de5858f4` | 1.33GB / 214.7MB / 1.116GB | 1.0 (58/58) | 0.0 (41/58) | 0.4m | python:<same x.y.z>-slim-bookworm; pure-Python site-packages + scripts + /app copied; compiled dists reinstalled natively at same versions |
| element-5dfde12c | js | element-hq/element-web | dev | `cs238n/element-5dfde12c` | 2.51GB / 1.447GB / 1.058GB | 1.0 (61/61) | 0.0 (52/61) | 0.5m | node:22.15.0-bullseye; security apt dropped; ripgrep from apt instead of Scale's rg binary; yarn offline cache (/usr/local/share/.cache/yarn) not copied; no native addons |
| element-66d0b318 | js | element-hq/element-web | dev | `cs238n/element-66d0b318` | 2.59GB / 1.447GB / 1.142GB | 1.0 (63/63) | 0.0 (39/63) | 0.4m | node:22.15.0-bullseye; security apt dropped; ripgrep from apt instead of Scale's rg binary; yarn offline cache (/usr/local/share/.cache/yarn) not copied; no native addons |
| flipt-2ca5dfb3 | go | flipt-io/flipt | dev | `cs238n/flipt-2ca5dfb3` | 14.4GB / 13.11GB / 1.292GB | 1.0 (2/2) | 0.0 (0/2) | 0.7m | golang:1.24.3-bookworm; shared deps layer (union of 3 module caches); native build cache warmed with go build ./... |
| flipt-c1728053 | go | flipt-io/flipt | dev | `cs238n/flipt-c1728053` | 13.7GB / 13.11GB / 614.3MB | 1.0 (2/2) | 0.0 (0/2) | 0.3m | golang:1.24.3-bookworm; shared deps layer (union of 3 module caches); native build cache warmed with go build ./... |
| flipt-e2bd19da | go | flipt-io/flipt | heldout | `cs238n/flipt-e2bd19da` | 14GB / 13.11GB / 838.4MB | 1.0 (10/10) | 0.0 (0/10) | 0.2m | golang:1.24.3-bookworm; shared deps layer (union of 3 module caches); native build cache warmed with go build ./... |
| vuls-5af1a227 | go | future-architect/vuls | dev | `cs238n/vuls-5af1a227` | 6.17GB / 1.25GB / 4.923GB | 1.0 (11/11) | 0.0 (0/11) | 6.8m | golang:1.24.3-bookworm native; /go/pkg + /app copied; amd64 build cache not copied |
| vuls-e1fab805 | go | future-architect/vuls | dev | `cs238n/vuls-e1fab805` | 6.6GB / 4.862GB / 1.74GB | 1.0 (4/4) | 0.0 (0/4) | 1.0m | golang:1.22.12-alpine3.21 native; + binutils-gold (Go arm64 links with gold); build.sh re-run natively (warms cache) |
| teleport-1316e672 | go | gravitational/teleport | dev | `cs238n/teleport-1316e672` | 4.22GB / 2.975GB / 1.244GB | 1.0 (5/5) | 0.0 (0/5) | 1.1m | golang:1.16.15-bullseye; shared deps layer (go116); security apt dropped; + ripgrep (Scale image ships rg); binaries rebuilt arm64 |
| teleport-65438e6e | go | gravitational/teleport | dev | `cs238n/teleport-65438e6e` | 7.98GB / 3.997GB / 3.982GB | 1.0 (2/2) | 0.0 (0/2) | 0.3m | golang:1.18.10-alpine3.17; shared deps layer (go118); + binutils-gold, gcc wrapper named aarch64-linux-gnu-gcc (Makefile hardcodes it); binaries rebuilt arm64 |
| teleport-7744f72c | go | gravitational/teleport | dev | `cs238n/teleport-7744f72c` | 7.35GB / 3.997GB / 3.358GB | 1.0 (1/1) | 0.0 (0/1) | 0.2m | golang:1.18.10-alpine3.17; shared deps layer (go118); + binutils-gold, gcc wrapper; binaries rebuilt arm64 |
| teleport-f432a71a | go | gravitational/teleport | dev | `cs238n/teleport-f432a71a` | 4.3GB / 2.975GB / 1.328GB | 1.0 (2/2) | 0.0 (0/2) | 0.9m | golang:1.16.15-bullseye; shared deps layer (go116); security apt dropped; + ripgrep; binaries rebuilt arm64 |
| openlibrary-0dc5b20f | python | internetarchive/openlibrary | dev | `cs238n/openlibrary-0dc5b20f` | 3.16GB / 220.7MB / 2.936GB | 1.0 (61/61) | 0.0 (55/61) | 0.0m | python:<same x.y.z>-slim-<same codename>; site-packages copied, compiled dists reinstalled natively at same versions; google-chrome-stable -> chromium + chromium-driver (no arm64 Chrome); apt nodejs is the distro version (Scale used nodesource on some); debugpy/selenium keep inert amd64 helper .so files |
| openlibrary-322d7a46 | python | internetarchive/openlibrary | dev | `cs238n/openlibrary-322d7a46` | 3.5GB / 34B / 3.498GB | 1.0 (11/11) | 0.0 (0/11) | 0.1m | python:<same x.y.z>-slim-<same codename>; site-packages copied, compiled dists reinstalled natively at same versions; google-chrome-stable -> chromium + chromium-driver (no arm64 Chrome); apt nodejs is the distro version (Scale used nodesource on some); debugpy/selenium keep inert amd64 helper .so files |
| openlibrary-53d376b1 | python | internetarchive/openlibrary | dev | `cs238n/openlibrary-53d376b1` | 3.67GB / 34B / 3.674GB | 1.0 (8/8) | 0.0 (4/8) | 0.1m | python:<same x.y.z>-slim-<same codename>; site-packages copied, compiled dists reinstalled natively at same versions; google-chrome-stable -> chromium + chromium-driver (no arm64 Chrome); apt nodejs is the distro version (Scale used nodesource on some); debugpy/selenium keep inert amd64 helper .so files |
| openlibrary-6e889f4a | python | internetarchive/openlibrary | dev | `cs238n/openlibrary-6e889f4a` | 2.81GB / 2.075GB / 733MB | 1.0 (17/17) | 0.0 (10/17) | 0.0m | python:<same x.y.z>-slim-<same codename>; site-packages copied, compiled dists reinstalled natively at same versions; google-chrome-stable -> chromium + chromium-driver (no arm64 Chrome); apt nodejs is the distro version (Scale used nodesource on some); debugpy/selenium keep inert amd64 helper .so files |
| openlibrary-7cbfb812 | python | internetarchive/openlibrary | heldout | `cs238n/openlibrary-7cbfb812` | 2.31GB / 214.7MB / 2.097GB | 1.0 (8/8) | 0.0 (0/8) | 0.0m | python:<same x.y.z>-slim-<same codename>; site-packages copied, compiled dists reinstalled natively at same versions; google-chrome-stable -> chromium + chromium-driver (no arm64 Chrome); apt nodejs is the distro version (Scale used nodesource on some); debugpy/selenium keep inert amd64 helper .so files |
| openlibrary-b67138b3 | python | internetarchive/openlibrary | dev | `cs238n/openlibrary-b67138b3` | 2.8GB / 2.075GB / 725MB | 1.0 (64/64) | 0.0 (53/64) | 0.0m | python:<same x.y.z>-slim-<same codename>; site-packages copied, compiled dists reinstalled natively at same versions; google-chrome-stable -> chromium + chromium-driver (no arm64 Chrome); apt nodejs is the distro version (Scale used nodesource on some); debugpy/selenium keep inert amd64 helper .so files |
| navidrome-69e0a266 | go | navidrome/navidrome | dev | `cs238n/navidrome-69e0a266` | 6.04GB / 4.675GB / 1.365GB | 1.0 (1/1) | 0.0 (0/1) | 0.3m | golang:1.24.3-bookworm; shared deps layer; taglib v2.0.2 from source (same version); navidrome binary rebuilt arm64; node 20 from nodesource |
| navidrome-874b17b8 | go | navidrome/navidrome | dev | `cs238n/navidrome-874b17b8` | 5.64GB / 4.675GB / 962MB | 1.0 (1/1) | 0.0 (0/1) | 0.3m | golang:1.24.3-bookworm; shared deps layer; taglib v2.0.2 from source (same version); navidrome binary rebuilt arm64; node 20 from nodesource |
| navidrome-bf2bcb12 | go | navidrome/navidrome | heldout | `cs238n/navidrome-bf2bcb12` | 6.13GB / 4.675GB / 1.453GB | 1.0 (3/3) | 0.0 (0/3) | 0.4m | golang:1.24.3-bookworm; shared deps layer; taglib v2.0.2 from source (same version); navidrome binary rebuilt arm64; node 20 from nodesource |
| webclients-5f0745dd | js | protonmail/webclients | dev | `cs238n/webclients-5f0745dd` | 10.3GB / 1.688GB / 8.579GB | 1.0 (3/3) | 0.0 (0/3) | 1.6m | node:16.20.2-alpine3.18 (Scale's published Dockerfile says ubuntu:20.04 but its image is Alpine 3.18; matched the image); apk world list reinstalled unpinned; arm64 esbuild/netlify-proxy packages added at same versions; sharp reinstalled at same version |
| webclients-c5a2089c | js | protonmail/webclients | dev | `cs238n/webclients-c5a2089c` | 8.64GB / 1.688GB / 6.956GB | 1.0 (13/13) | 0.0 (7/13) | 11.6m | node:16.20.2-alpine3.18 (Scale's published Dockerfile says ubuntu:20.04 but its image is Alpine 3.18; matched the image); apk world list reinstalled unpinned; arm64 esbuild/netlify-proxy packages added at same versions; sharp reinstalled at same version |
| qutebrowser-3e21c821 | python | qutebrowser/qutebrowser | dev | **DROPPED** | — | — | — | — | PyPI PyQt5-Qt5 5.15.2 is x86-only; building PyQt5 5.15.7 from sdist against Ubuntu 20.04 Qt 5.12.8 failed 3 ways (sip ABI mismatch with latest sip; Q_PID undefined with sip 6.7; make install aborting on Qt modules absent from 20.04 — xmlpatterns, then winextras/x11extras). Dropped after 3 attempts. |
| qutebrowser-c09e1439 | python | qutebrowser/qutebrowser | dev | `cs238n/qutebrowser-c09e1439` | 2.67GB / 214.7MB / 2.459GB | 1.0 (105/105) | 0.0 (100/105) | 0.2m | python:3.9.23-slim-bookworm; PyPI PyQt5-Qt5 5.15.2 bundle is x86-only, so PyQt5 5.15.4 / PyQtWebEngine 5.15.4 / PyQt5-sip 12.8.1 built from sdist (same versions) against Debian Qt 5.15.8 with sip 6.0.3 + PyQt-builder 1.9.1 (left installed); leftover x86 PyQt5/Qt5 folder removed |
| qutebrowser-e70f5b03 | python | qutebrowser/qutebrowser | dev | `cs238n/qutebrowser-e70f5b03` | 2.68GB / 34B / 2.678GB | 1.0 (43/43) | 0.0 (36/43) | 0.2m | ubuntu:22.04 (same), system Python 3.10.12; PyQt6 6.5.0 / PyQt6-WebEngine 6.5.0 / PyQt6-sip 13.5.1 built from sdist against Ubuntu's Qt 6.2.4 (Scale: bundled Qt 6.5.1), QtPdf bindings disabled (no QtPdf in jammy); sip 6.7.9 + PyQt-builder 1.15.0 left installed; leftover PyQt6/Qt6 folder removed |
| tutanota-f373ac38 | js | tutao/tutanota | dev | `cs238n/tutanota-f373ac38` | 3.3GB / 1.385GB / 1.913GB | 1.0 (10/10) | 0.0 (2/10) | 1.2m | node:18.20.8-bullseye; security apt dropped; + ripgrep; @esbuild/linux-arm64 0.17.15 added; sqlcipher's static OpenSSL for arm64 taken from Debian (1.1.1w vs bundled x64 1.1.1d); test bundle rebuilt |

VALID 29/30

## Notable deviations from Scale's environments
- Packages without arm64 builds were substituted: google-chrome-stable became chromium for openlibrary; the qutebrowser
  PyQt Qt bundles became PyQt built from source against the distro's Qt (Qt 5.15.8 instead of 5.15.2, and Qt 6.2.4 instead
  of 6.5.1 with QtPdf disabled); tutanota's sqlcipher uses Debian's static libcrypto 1.1.1w instead of the bundled 1.1.1d.
- Old Debian security apt sources were dropped where their arm64 packages are gone (bullseye-based images).
- Build tools were added where arm64 needs them: binutils-gold (Alpine Go), a gcc wrapper (teleport Makefile), zlib1g-dev
  (lxml source build), sip and PyQt-builder (qutebrowser).
- ripgrep was added only where Scale's image ships rg. The yarn offline cache in the element images was not copied.
- webclients: Scale's published Dockerfile says ubuntu:20.04, but its image is Alpine 3.18 with node 16.20.2; I matched the image.

## Dockerfiles (scratchpad/native/hy/)
- Earlier pilot: vuls-5af1a227, nodebb-8168c6c4 (+ fix_node_platform not used; sharp inline)
- Teleport: deps-teleport-go116, deps-teleport-go118, teleport-{1316e672,f432a71a,65438e6e,7744f72c}(.rebase).Dockerfile
- Go: deps-flipt-go1243, deps-navidrome-go1243, deps-vuls-go12212, flipt-*, navidrome-*, vuls-e1fab805 (+ *.rebase for flipt/navidrome/teleport); generators gen_go.py, rebase_go.py
- JS: element-5dfde12c, element-66d0b318, tutanota-f373ac38 (+ tutanota-fix), webclients-5f0745dd, webclients-c5a2089c, fix_node_platform.sh
- Python: ansible-*, openlibrary-* (+ openlibrary-6e889f4a-fix, openlibrary-b67138b3-fix), generator gen_py.py
- qutebrowser: qutebrowser-c09e1439, qutebrowser-e70f5b03 (+ *-fix), qutebrowser-3e21c821 (failed); generator gen_qute.py
- Scripts: inspect.sh, build_list.sh, prep_tasks.sh, check.sh, report.py; logs in native/logs/ (build logs b-*.log, check_*.tsv)
