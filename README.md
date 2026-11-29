# Performance results

The Rust server against the pinned reference, measured by scripts/perf_compare.py on each push to main (.github/workflows/perf.yml); docs/performance.md on main explains the method. One file per run is under results/. This file is generated: do not edit it.

## Latest

Commit `3f40760c7898`, reference `2e830d77`, 2026-11-29T08:56:04Z, AMD EPYC 9V45 96-Core Processor (4 CPUs), Linux 7.0.0-1020-azure.

Ratio: how many times smaller, faster or lighter the Rust server is (the reference's median over Rust's, or Rust's over the reference's for turns per second). Medians, with the range in brackets.

| Measure | Rust | Reference | Ratio |
| --- | ---: | ---: | ---: |
| Installed size | 74.8 MiB | 203 MiB | **2.7×** |
| Start to first RPC | 69.1 ms <sub>(64.3–73.0)</sub> | 1919 ms <sub>(1900–2095)</sub> | **27.8×** |
| Memory at idle (RSS) | 41.5 MiB <sub>(40.8–41.6)</sub> | 513 MiB <sub>(510–514)</sub> | **12.3×** |
| CPU while idle (per 10 s) | 10.0 ms <sub>(0.00–20.0)</sub> | 20.0 ms <sub>(20.0–30.0)</sub> | **2.0×** |
| CPU while idle, large database with clients (per 10 s) | 15.0 ms <sub>(10.0–20.0)</sub> | 135 ms <sub>(20.0–250)</sub> | **9.0×** |
| Memory at idle, large database | 156 MiB <sub>(156–157)</sub> | 514 MiB <sub>(513–514)</sub> | **3.3×** |
| Peak memory, 3 clients opening long threads | 380 MiB | 1284 MiB | **3.4×** |
| GET / p99 while 3 clients open long threads | 1.56 ms | 47.1 ms | **30.1×** |
| Peak memory, Codex turns | 58.9 MiB <sub>(58.7–60.4)</sub> | 651 MiB <sub>(633–653)</sub> | **11.1×** |
| Peak memory, Claude turns | 58.1 MiB <sub>(57.9–58.2)</sub> | 651 MiB <sub>(649–655)</sub> | **11.2×** |
| Codex turns per second | 6.09 /s <sub>(5.97–6.25)</sub> | 6.64 /s <sub>(6.21–7.04)</sub> | **0.9×** |
| Claude turns per second | 4.91 /s <sub>(4.88–5.00)</sub> | 5.19 /s <sub>(5.17–5.65)</sub> | **0.9×** |
| CPU per Codex turn | 188 ms <sub>(182–196)</sub> | 245 ms <sub>(230–261)</sub> | **1.3×** |
| CPU per Claude turn | 265 ms <sub>(260–266)</sub> | 328 ms <sub>(300–329)</sub> | **1.2×** |
| server.getConfig p50 | 2.13 ms <sub>(2.04–2.25)</sub> | 3.04 ms <sub>(2.96–3.05)</sub> | **1.4×** |
| server.getConfig p95 | 2.22 ms <sub>(2.18–2.28)</sub> | 3.91 ms <sub>(3.52–4.17)</sub> | **1.8×** |
| server.getSettings p50 | 0.28 ms <sub>(0.26–0.30)</sub> | 0.40 ms <sub>(0.39–0.42)</sub> | **1.4×** |
| server.getSettings p95 | 0.32 ms <sub>(0.30–0.32)</sub> | 0.57 ms <sub>(0.54–0.57)</sub> | **1.8×** |
| orchestration.subscribeShell p50 | 1.07 ms <sub>(1.06–1.15)</sub> | 2.27 ms <sub>(2.20–2.49)</sub> | **2.1×** |
| orchestration.subscribeShell p95 | 1.18 ms <sub>(1.09–1.18)</sub> | 4.19 ms <sub>(3.98–4.56)</sub> | **3.6×** |
| orchestration.subscribeThread p50 | 2.80 ms <sub>(2.78–2.97)</sub> | 10.5 ms <sub>(9.67–11.1)</sub> | **3.8×** |
| orchestration.subscribeThread p95 | 2.92 ms <sub>(2.91–3.12)</sub> | 12.6 ms <sub>(12.1–13.2)</sub> | **4.3×** |
| orchestration.getThreadProjection p50 | 1.73 ms <sub>(1.60–1.81)</sub> | 7.52 ms <sub>(7.26–8.04)</sub> | **4.3×** |
| orchestration.getThreadProjection p95 | 1.79 ms <sub>(1.63–1.84)</sub> | 8.78 ms <sub>(8.57–9.69)</sub> | **4.9×** |
| orchestration.getTurnDiff p50 | 1.39 ms <sub>(1.36–1.44)</sub> | 16.9 ms <sub>(15.9–18.5)</sub> | **12.2×** |
| orchestration.getTurnDiff p95 | 1.43 ms <sub>(1.40–1.54)</sub> | 19.0 ms <sub>(17.6–21.2)</sub> | **13.3×** |

Installed size: Rust is one binary (74.8 MiB). The reference is Node (143.4 MiB), its bundle (23.1 MiB) and 21 external packages (143.2 MiB), 309.6 MiB in all; the table leaves out the 106.7 MiB of packages for features Rust lacks (local speech-to-text, Cursor turns).

Startup: 5 runs per server after one warm-up; idle measured over 10 s after 3 s. Latency: 3 servers each, 200 calls per RPC after 20 warm-up calls. Turns: 8 threads at once, 5 turns each, 3 runs.

## History

Ratios (Rust against the reference, higher is better for Rust) by commit, newest first.

| Date | Commit | Installed size | Start to first RPC | Memory at idle (RSS) | CPU while idle (per 10 s) | CPU while idle, large database with clients (per 10 s) | Memory at idle, large database | Peak memory, 3 clients opening long threads | GET / p99 while 3 clients open long threads | Peak memory, Codex turns | Peak memory, Claude turns | Codex turns per second | Claude turns per second | CPU per Codex turn | CPU per Claude turn |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-11-29 | `3f40760c` | 2.7× | 27.8× | 12.3× | 2.0× | 9.0× | 3.3× | 3.4× | 30.1× | 11.1× | 11.2× | 0.9× | 0.9× | 1.3× | 1.2× |
| 2026-11-28 | `26a4602c` | 2.7× | 33.5× | 12.6× | 3.0× | 0.7× | 3.2× | 2.7× | 9.8× | 10.8× | 11.5× | 0.9× | 0.9× | 1.2× | 1.1× |
| 2026-11-27 | `ee1ce42a` | 2.7× | 35.0× | 12.4× | 3.0× | 1.5× | 3.3× | 2.7× | 23.2× | 10.5× | 11.4× | 0.8× | 0.8× | 1.1× | 1.0× |
| 2026-11-26 | `efb86860` | 2.8× | 33.4× | 11.1× | 2.0× | 1.3× | 3.2× | 2.7× | 22.5× | 11.0× | 11.7× | 2.4× | 2.3× | 2.9× | 2.5× |
| 2026-11-25 | `f2145255` | 2.9× | 36.0× | 11.1× | 3.0× | – | – | – | – | 11.6× | 11.2× | 2.7× | 2.4× | 3.2× | 2.6× |
| 2026-11-24 | `8c0f3e67` | 2.9× | 31.7× | 11.2× | 0.3× | – | – | – | – | 10.6× | 11.2× | 2.4× | 1.9× | 3.0× | 2.5× |
| 2026-11-24 | `1bd449a3` | 2.9× | 33.5× | 11.2× | 0.2× | – | – | – | – | 11.0× | 11.1× | 2.4× | 2.2× | 2.9× | 2.4× |
| 2026-11-24 | `e2933272` | 3.0× | 35.5× | 11.1× | 3.1× | – | – | – | – | 10.8× | 11.2× | 1.7× | 1.8× | 2.1× | 2.0× |
| 2026-11-24 | `4b8d262f` | 3.0× | 26.8× | 11.3× | 0.2× | – | – | – | – | 10.8× | 11.1× | 2.5× | 2.3× | 3.1× | 2.6× |
| 2026-11-24 | `c68bda6c` | 2.9× | 35.7× | 11.1× | 2.8× | – | – | – | – | 11.3× | 11.3× | 1.8× | 1.6× | 2.2× | 1.9× |
| 2026-11-24 | `480c4073` | 2.9× | 35.3× | 11.2× | 3.9× | – | – | – | – | 10.9× | 11.3× | 1.7× | 1.6× | 2.1× | 1.9× |
| 2026-11-24 | `52b62924` | 3.0× | 36.2× | 11.1× | 3.1× | – | – | – | – | 11.0× | 11.2× | 1.7× | 1.6× | 2.1× | 1.9× |
| 2026-11-24 | `e10f06d2` | 3.0× | 36.4× | 11.1× | 3.2× | – | – | – | – | 11.0× | 11.2× | 1.8× | 1.7× | 2.2× | 1.9× |
| 2026-11-24 | `00b0e0d7` | 3.0× | 31.2× | 11.2× | 0.3× | – | – | – | – | 11.0× | 11.2× | 2.7× | 2.8× | 3.1× | 3.0× |
| 2026-11-24 | `ec02f406` | 3.0× | 31.1× | 11.3× | 2.6× | – | – | – | – | 11.0× | 11.3× | 3.2× | 3.0× | 3.7× | 3.1× |
