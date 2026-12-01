# Performance results

The Rust server against the pinned reference, measured by scripts/perf_compare.py on each push to main (.github/workflows/perf.yml); docs/performance.md on main explains the method. One file per run is under results/. This file is generated: do not edit it.

## Latest

Commit `bc1c686c65f8`, reference `2e830d77`, 2026-12-01T13:35:11Z, AMD EPYC 9V45 96-Core Processor (4 CPUs), Linux 7.0.0-1020-azure.

Ratio: how many times smaller, faster or lighter the Rust server is (the reference's median over Rust's, or Rust's over the reference's for turns per second). Medians, with the range in brackets.

| Measure | Rust | Reference | Ratio |
| --- | ---: | ---: | ---: |
| Installed size | 76.0 MiB | 203 MiB | **2.7×** |
| Start to first RPC | 69.3 ms <sub>(62.8–74.3)</sub> | 1968 ms <sub>(1799–2076)</sub> | **28.4×** |
| Memory at idle (RSS) | 42.6 MiB <sub>(41.6–43.4)</sub> | 516 MiB <sub>(513–518)</sub> | **12.1×** |
| CPU while idle (per 10 s) | 0.00 ms <sub>(0.00–20.0)</sub> | 20.0 ms <sub>(20.0–30.0)</sub> | – |
| CPU while idle, large database with clients (per 10 s) | 20.0 ms <sub>(20.0–20.0)</sub> | 30.0 ms <sub>(20.0–40.0)</sub> | **1.5×** |
| Memory at idle, large database | 184 MiB <sub>(177–191)</sub> | 519 MiB <sub>(516–522)</sub> | **2.8×** |
| Peak memory, 3 clients opening long threads | 368 MiB | 1123 MiB | **3.1×** |
| GET / p99 while 3 clients open long threads | 2.77 ms | 43.6 ms | **15.7×** |
| Peak memory, Codex turns | 60.3 MiB <sub>(59.7–61.8)</sub> | 653 MiB <sub>(645–658)</sub> | **10.8×** |
| Peak memory, Claude turns | 60.5 MiB <sub>(59.7–61.4)</sub> | 654 MiB <sub>(653–654)</sub> | **10.8×** |
| Codex turns per second | 5.87 /s <sub>(5.83–5.94)</sub> | 5.83 /s <sub>(5.76–5.94)</sub> | **1.0×** |
| Claude turns per second | 4.81 /s <sub>(4.71–4.87)</sub> | 4.70 /s <sub>(4.62–5.12)</sub> | **1.0×** |
| CPU per Codex turn | 199 ms <sub>(196–201)</sub> | 274 ms <sub>(274–279)</sub> | **1.4×** |
| CPU per Claude turn | 276 ms <sub>(274–282)</sub> | 358 ms <sub>(330–363)</sub> | **1.3×** |
| server.getConfig p50 | 2.14 ms <sub>(2.13–2.29)</sub> | 4.96 ms <sub>(4.22–5.22)</sub> | **2.3×** |
| server.getConfig p95 | 2.28 ms <sub>(2.23–2.63)</sub> | 5.93 ms <sub>(5.31–7.46)</sub> | **2.6×** |
| server.getSettings p50 | 0.27 ms <sub>(0.26–0.27)</sub> | 0.41 ms <sub>(0.40–0.43)</sub> | **1.5×** |
| server.getSettings p95 | 0.29 ms <sub>(0.29–0.31)</sub> | 0.57 ms <sub>(0.53–0.66)</sub> | **2.0×** |
| orchestration.subscribeShell p50 | 1.15 ms <sub>(1.14–1.17)</sub> | 3.27 ms <sub>(3.05–3.37)</sub> | **2.8×** |
| orchestration.subscribeShell p95 | 1.26 ms <sub>(1.24–1.35)</sub> | 5.21 ms <sub>(5.16–5.47)</sub> | **4.2×** |
| orchestration.subscribeThread p50 | 3.06 ms <sub>(2.98–3.16)</sub> | 11.6 ms <sub>(11.3–11.9)</sub> | **3.8×** |
| orchestration.subscribeThread p95 | 3.30 ms <sub>(3.21–3.44)</sub> | 13.8 ms <sub>(13.4–14.1)</sub> | **4.2×** |
| orchestration.getThreadProjection p50 | 2.78 ms <sub>(2.70–2.98)</sub> | 10.2 ms <sub>(9.60–10.3)</sub> | **3.7×** |
| orchestration.getThreadProjection p95 | 2.86 ms <sub>(2.82–3.11)</sub> | 11.7 ms <sub>(11.4–15.1)</sub> | **4.1×** |
| orchestration.getTurnDiff p50 | 1.51 ms <sub>(1.48–1.51)</sub> | 22.0 ms <sub>(21.2–22.4)</sub> | **14.6×** |
| orchestration.getTurnDiff p95 | 1.62 ms <sub>(1.62–1.64)</sub> | 24.3 ms <sub>(24.2–25.0)</sub> | **15.0×** |

Installed size: Rust is one binary (76.0 MiB). The reference is Node (143.4 MiB), its bundle (23.1 MiB) and 21 external packages (143.2 MiB), 309.6 MiB in all; the table leaves out the 106.7 MiB of packages for features Rust lacks (local speech-to-text, Cursor turns).

Startup: 5 runs per server after one warm-up; idle measured over 10 s after 3 s. Latency: 3 servers each, 200 calls per RPC after 20 warm-up calls. Turns: 8 threads at once, 5 turns each, 3 runs.

## History

Ratios (Rust against the reference, higher is better for Rust) by commit, newest first.

| Date | Commit | Installed size | Start to first RPC | Memory at idle (RSS) | CPU while idle (per 10 s) | CPU while idle, large database with clients (per 10 s) | Memory at idle, large database | Peak memory, 3 clients opening long threads | GET / p99 while 3 clients open long threads | Peak memory, Codex turns | Peak memory, Claude turns | Codex turns per second | Claude turns per second | CPU per Codex turn | CPU per Claude turn |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-12-01 | `bc1c686c` | 2.7× | 28.4× | 12.1× | – | 1.5× | 2.8× | 3.1× | 15.7× | 10.8× | 10.8× | 1.0× | 1.0× | 1.4× | 1.3× |
| 2026-11-30 | `9f77551c` | 2.7× | 33.8× | 12.2× | 2.0× | 1.0× | 3.5× | 3.2× | 55.9× | 11.0× | 11.3× | 0.8× | 0.8× | 1.0× | 1.0× |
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
