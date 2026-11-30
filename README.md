# Performance results

The Rust server against the pinned reference, measured by scripts/perf_compare.py on each push to main (.github/workflows/perf.yml); docs/performance.md on main explains the method. One file per run is under results/. This file is generated: do not edit it.

## Latest

Commit `9f77551c30ae`, reference `2e830d77`, 2026-11-30T10:06:47Z, Intel(R) Xeon(R) 6975P-C (4 CPUs), Linux 7.0.0-1018-aws.

Ratio: how many times smaller, faster or lighter the Rust server is (the reference's median over Rust's, or Rust's over the reference's for turns per second). Medians, with the range in brackets.

| Measure | Rust | Reference | Ratio |
| --- | ---: | ---: | ---: |
| Installed size | 75.4 MiB | 203 MiB | **2.7×** |
| Start to first RPC | 59.8 ms <sub>(57.9–66.2)</sub> | 2019 ms <sub>(1967–2030)</sub> | **33.8×** |
| Memory at idle (RSS) | 41.8 MiB <sub>(41.1–42.1)</sub> | 512 MiB <sub>(511–513)</sub> | **12.2×** |
| CPU while idle (per 10 s) | 10.0 ms <sub>(10.0–20.0)</sub> | 20.0 ms <sub>(20.0–30.0)</sub> | **2.0×** |
| CPU while idle, large database with clients (per 10 s) | 20.0 ms <sub>(20.0–20.0)</sub> | 20.0 ms <sub>(20.0–20.0)</sub> | **1.0×** |
| Memory at idle, large database | 151 MiB <sub>(142–159)</sub> | 520 MiB <sub>(517–522)</sub> | **3.5×** |
| Peak memory, 3 clients opening long threads | 386 MiB | 1233 MiB | **3.2×** |
| GET / p99 while 3 clients open long threads | 1.50 ms | 83.7 ms | **55.9×** |
| Peak memory, Codex turns | 59.3 MiB <sub>(58.7–59.6)</sub> | 650 MiB <sub>(645–661)</sub> | **11.0×** |
| Peak memory, Claude turns | 57.9 MiB <sub>(57.5–58.4)</sub> | 656 MiB <sub>(648–675)</sub> | **11.3×** |
| Codex turns per second | 5.57 /s <sub>(5.43–5.70)</sub> | 7.27 /s <sub>(7.18–7.40)</sub> | **0.8×** |
| Claude turns per second | 4.62 /s <sub>(4.59–4.72)</sub> | 5.92 /s <sub>(5.89–5.93)</sub> | **0.8×** |
| CPU per Codex turn | 216 ms <sub>(211–225)</sub> | 221 ms <sub>(218–228)</sub> | **1.0×** |
| CPU per Claude turn | 289 ms <sub>(285–293)</sub> | 290 ms <sub>(290–291)</sub> | **1.0×** |
| server.getConfig p50 | 2.82 ms <sub>(2.81–2.90)</sub> | 3.85 ms <sub>(3.85–3.86)</sub> | **1.4×** |
| server.getConfig p95 | 3.02 ms <sub>(3.00–3.23)</sub> | 4.64 ms <sub>(4.59–4.67)</sub> | **1.5×** |
| server.getSettings p50 | 0.40 ms <sub>(0.38–0.42)</sub> | 0.56 ms <sub>(0.54–0.61)</sub> | **1.4×** |
| server.getSettings p95 | 0.59 ms <sub>(0.53–0.59)</sub> | 0.77 ms <sub>(0.76–0.77)</sub> | **1.3×** |
| orchestration.subscribeShell p50 | 1.45 ms <sub>(1.44–1.48)</sub> | 2.87 ms <sub>(2.82–2.94)</sub> | **2.0×** |
| orchestration.subscribeShell p95 | 1.52 ms <sub>(1.51–1.85)</sub> | 4.43 ms <sub>(4.39–5.21)</sub> | **2.9×** |
| orchestration.subscribeThread p50 | 3.81 ms <sub>(3.69–3.83)</sub> | 11.4 ms <sub>(11.2–11.4)</sub> | **3.0×** |
| orchestration.subscribeThread p95 | 4.19 ms <sub>(4.14–4.27)</sub> | 13.3 ms <sub>(13.1–13.8)</sub> | **3.2×** |
| orchestration.getThreadProjection p50 | 2.19 ms <sub>(2.17–2.20)</sub> | 9.54 ms <sub>(9.23–9.58)</sub> | **4.3×** |
| orchestration.getThreadProjection p95 | 2.46 ms <sub>(2.41–2.54)</sub> | 10.5 ms <sub>(10.2–11.1)</sub> | **4.3×** |
| orchestration.getTurnDiff p50 | 1.02 ms <sub>(1.02–1.02)</sub> | 14.2 ms <sub>(14.0–14.2)</sub> | **13.9×** |
| orchestration.getTurnDiff p95 | 1.20 ms <sub>(1.14–1.22)</sub> | 15.7 ms <sub>(15.7–16.2)</sub> | **13.1×** |

Installed size: Rust is one binary (75.4 MiB). The reference is Node (143.4 MiB), its bundle (23.1 MiB) and 21 external packages (143.2 MiB), 309.6 MiB in all; the table leaves out the 106.7 MiB of packages for features Rust lacks (local speech-to-text, Cursor turns).

Startup: 5 runs per server after one warm-up; idle measured over 10 s after 3 s. Latency: 3 servers each, 200 calls per RPC after 20 warm-up calls. Turns: 8 threads at once, 5 turns each, 3 runs.

## History

Ratios (Rust against the reference, higher is better for Rust) by commit, newest first.

| Date | Commit | Installed size | Start to first RPC | Memory at idle (RSS) | CPU while idle (per 10 s) | CPU while idle, large database with clients (per 10 s) | Memory at idle, large database | Peak memory, 3 clients opening long threads | GET / p99 while 3 clients open long threads | Peak memory, Codex turns | Peak memory, Claude turns | Codex turns per second | Claude turns per second | CPU per Codex turn | CPU per Claude turn |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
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
