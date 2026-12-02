# Performance results

The Rust server against the pinned reference, measured by scripts/perf_compare.py on each push to main (.github/workflows/perf.yml); docs/performance.md on main explains the method. One file per run is under results/. This file is generated: do not edit it.

## Latest

Commit `c2578209c10f`, reference `2e830d77`, 2026-12-02T16:16:02Z, AMD EPYC 7763 64-Core Processor (4 CPUs), Linux 7.0.0-1020-azure.

Ratio: how many times smaller, faster or lighter the Rust server is (the reference's median over Rust's, or Rust's over the reference's for turns per second). Medians, with the range in brackets.

| Measure | Rust | Reference | Ratio |
| --- | ---: | ---: | ---: |
| Installed size | 76.0 MiB | 203 MiB | **2.7×** |
| Start to first RPC | 91.2 ms <sub>(84.2–97.0)</sub> | 3136 ms <sub>(3054–3212)</sub> | **34.4×** |
| Memory at idle (RSS) | 41.8 MiB <sub>(41.6–41.9)</sub> | 512 MiB <sub>(511–512)</sub> | **12.2×** |
| CPU while idle (per 10 s) | 10.0 ms <sub>(0.00–20.0)</sub> | 30.0 ms <sub>(20.0–310)</sub> | **3.0×** |
| CPU while idle, large database with clients (per 10 s) | 15.0 ms <sub>(10.0–20.0)</sub> | 175 ms <sub>(30.0–320)</sub> | **11.7×** |
| Memory at idle, large database | 145 MiB <sub>(138–151)</sub> | 511 MiB <sub>(510–512)</sub> | **3.5×** |
| Peak memory, 3 clients opening long threads | 438 MiB | 1118 MiB | **2.6×** |
| GET / p99 while 3 clients open long threads | 2.25 ms | 44.4 ms | **19.8×** |
| Peak memory, Codex turns | 60.5 MiB <sub>(59.2–60.8)</sub> | 640 MiB <sub>(637–651)</sub> | **10.6×** |
| Peak memory, Claude turns | 60.2 MiB <sub>(59.0–61.1)</sub> | 656 MiB <sub>(649–657)</sub> | **10.9×** |
| Codex turns per second | 4.35 /s <sub>(4.23–4.39)</sub> | 4.50 /s <sub>(4.40–4.54)</sub> | **1.0×** |
| Claude turns per second | 3.43 /s <sub>(3.39–3.43)</sub> | 3.77 /s <sub>(3.64–3.78)</sub> | **0.9×** |
| CPU per Codex turn | 276 ms <sub>(275–291)</sub> | 352 ms <sub>(350–364)</sub> | **1.3×** |
| CPU per Claude turn | 394 ms <sub>(393–401)</sub> | 450 ms <sub>(442–450)</sub> | **1.1×** |
| server.getConfig p50 | 3.58 ms <sub>(3.53–3.71)</sub> | 5.82 ms <sub>(5.69–6.63)</sub> | **1.6×** |
| server.getConfig p95 | 3.78 ms <sub>(3.67–4.14)</sub> | 7.54 ms <sub>(6.92–7.61)</sub> | **2.0×** |
| server.getSettings p50 | 0.58 ms <sub>(0.53–0.59)</sub> | 0.67 ms <sub>(0.66–0.68)</sub> | **1.1×** |
| server.getSettings p95 | 0.62 ms <sub>(0.58–0.63)</sub> | 0.89 ms <sub>(0.85–0.92)</sub> | **1.4×** |
| orchestration.subscribeShell p50 | 1.90 ms <sub>(1.89–1.93)</sub> | 4.49 ms <sub>(4.34–4.79)</sub> | **2.4×** |
| orchestration.subscribeShell p95 | 2.08 ms <sub>(2.05–2.08)</sub> | 6.71 ms <sub>(6.58–6.94)</sub> | **3.2×** |
| orchestration.subscribeThread p50 | 6.08 ms <sub>(5.93–6.08)</sub> | 17.1 ms <sub>(16.9–17.3)</sub> | **2.8×** |
| orchestration.subscribeThread p95 | 6.60 ms <sub>(6.22–6.62)</sub> | 19.6 ms <sub>(18.8–19.7)</sub> | **3.0×** |
| orchestration.getThreadProjection p50 | 5.51 ms <sub>(5.48–5.57)</sub> | 14.0 ms <sub>(14.0–14.2)</sub> | **2.5×** |
| orchestration.getThreadProjection p95 | 5.70 ms <sub>(5.68–5.77)</sub> | 15.6 ms <sub>(15.3–15.7)</sub> | **2.7×** |
| orchestration.getTurnDiff p50 | 1.78 ms <sub>(1.76–1.78)</sub> | 24.5 ms <sub>(24.4–25.2)</sub> | **13.8×** |
| orchestration.getTurnDiff p95 | 1.87 ms <sub>(1.87–1.91)</sub> | 27.8 ms <sub>(27.3–27.9)</sub> | **14.8×** |

Installed size: Rust is one binary (76.0 MiB). The reference is Node (143.4 MiB), its bundle (23.1 MiB) and 21 external packages (143.2 MiB), 309.6 MiB in all; the table leaves out the 106.7 MiB of packages for features Rust lacks (local speech-to-text, Cursor turns).

Startup: 5 runs per server after one warm-up; idle measured over 10 s after 3 s. Latency: 3 servers each, 200 calls per RPC after 20 warm-up calls. Turns: 8 threads at once, 5 turns each, 3 runs.

## History

Ratios (Rust against the reference, higher is better for Rust) by commit, newest first.

| Date | Commit | Installed size | Start to first RPC | Memory at idle (RSS) | CPU while idle (per 10 s) | CPU while idle, large database with clients (per 10 s) | Memory at idle, large database | Peak memory, 3 clients opening long threads | GET / p99 while 3 clients open long threads | Peak memory, Codex turns | Peak memory, Claude turns | Codex turns per second | Claude turns per second | CPU per Codex turn | CPU per Claude turn |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-12-02 | `c2578209` | 2.7× | 34.4× | 12.2× | 3.0× | 11.7× | 3.5× | 2.6× | 19.8× | 10.6× | 10.9× | 1.0× | 0.9× | 1.3× | 1.1× |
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
