# Performance results

The Rust server against the pinned reference, measured by scripts/perf_compare.py on each push to main (.github/workflows/perf.yml); docs/performance.md on main explains the method. One file per run is under results/. This file is generated: do not edit it.

## Latest

Commit `22a5e48175c2`, reference `2e830d77`, 2026-12-04T12:21:06Z, Intel(R) Xeon(R) 6975P-C (4 CPUs), Linux 7.0.0-1018-aws.

Ratio: how many times smaller, faster or lighter the Rust server is (the reference's median over Rust's, or Rust's over the reference's for turns per second). Medians, with the range in brackets.

| Measure | Rust | Reference | Ratio |
| --- | ---: | ---: | ---: |
| Installed size | 76.3 MiB | 203 MiB | **2.7×** |
| Start to first RPC | 64.6 ms <sub>(56.7–65.7)</sub> | 2025 ms <sub>(1982–2050)</sub> | **31.4×** |
| Memory at idle (RSS) | 42.1 MiB <sub>(41.5–42.5)</sub> | 513 MiB <sub>(512–515)</sub> | **12.2×** |
| CPU while idle (per 10 s) | 10.0 ms <sub>(10.0–10.0)</sub> | 20.0 ms <sub>(20.0–30.0)</sub> | **2.0×** |
| CPU while idle, large database with clients (per 10 s) | 15.0 ms <sub>(10.0–20.0)</sub> | 30.0 ms <sub>(30.0–30.0)</sub> | **2.0×** |
| Memory at idle, large database | 170 MiB <sub>(149–191)</sub> | 516 MiB <sub>(516–516)</sub> | **3.0×** |
| Peak memory, 3 clients opening long threads | 462 MiB | 1127 MiB | **2.4×** |
| GET / p99 while 3 clients open long threads | 1.62 ms | 30.3 ms | **18.6×** |
| Peak memory, Codex turns | 61.1 MiB <sub>(59.8–62.3)</sub> | 654 MiB <sub>(644–662)</sub> | **10.7×** |
| Peak memory, Claude turns | 59.5 MiB <sub>(58.3–59.8)</sub> | 675 MiB <sub>(654–678)</sub> | **11.4×** |
| Codex turns per second | 5.79 /s <sub>(5.44–5.96)</sub> | 7.30 /s <sub>(7.21–7.48)</sub> | **0.8×** |
| Claude turns per second | 4.49 /s <sub>(4.40–4.52)</sub> | 5.79 /s <sub>(5.78–5.94)</sub> | **0.8×** |
| CPU per Codex turn | 210 ms <sub>(202–226)</sub> | 224 ms <sub>(218–228)</sub> | **1.1×** |
| CPU per Claude turn | 300 ms <sub>(293–306)</sub> | 294 ms <sub>(291–298)</sub> | **1.0×** |
| server.getConfig p50 | 2.84 ms <sub>(2.83–2.96)</sub> | 3.85 ms <sub>(3.85–3.95)</sub> | **1.4×** |
| server.getConfig p95 | 3.11 ms <sub>(3.06–3.25)</sub> | 4.50 ms <sub>(4.41–4.70)</sub> | **1.4×** |
| server.getSettings p50 | 0.39 ms <sub>(0.36–0.43)</sub> | 0.59 ms <sub>(0.57–0.59)</sub> | **1.5×** |
| server.getSettings p95 | 0.54 ms <sub>(0.37–0.62)</sub> | 0.75 ms <sub>(0.74–0.78)</sub> | **1.4×** |
| orchestration.subscribeShell p50 | 1.46 ms <sub>(1.46–1.70)</sub> | 2.91 ms <sub>(2.91–2.92)</sub> | **2.0×** |
| orchestration.subscribeShell p95 | 1.72 ms <sub>(1.60–1.84)</sub> | 4.87 ms <sub>(4.71–5.04)</sub> | **2.8×** |
| orchestration.subscribeThread p50 | 4.90 ms <sub>(4.86–4.94)</sub> | 11.3 ms <sub>(11.3–11.4)</sub> | **2.3×** |
| orchestration.subscribeThread p95 | 5.37 ms <sub>(5.31–5.47)</sub> | 13.3 ms <sub>(13.3–13.3)</sub> | **2.5×** |
| orchestration.getThreadProjection p50 | 4.37 ms <sub>(4.35–4.38)</sub> | 9.45 ms <sub>(9.43–9.52)</sub> | **2.2×** |
| orchestration.getThreadProjection p95 | 4.61 ms <sub>(4.59–4.66)</sub> | 10.5 ms <sub>(10.4–10.7)</sub> | **2.3×** |
| orchestration.getTurnDiff p50 | 1.02 ms <sub>(1.02–1.03)</sub> | 14.1 ms <sub>(14.0–14.2)</sub> | **13.9×** |
| orchestration.getTurnDiff p95 | 1.19 ms <sub>(1.10–1.23)</sub> | 15.8 ms <sub>(15.7–16.0)</sub> | **13.3×** |

Installed size: Rust is one binary (76.3 MiB). The reference is Node (143.4 MiB), its bundle (23.1 MiB) and 21 external packages (143.2 MiB), 309.6 MiB in all; the table leaves out the 106.7 MiB of packages for features Rust lacks (local speech-to-text, Cursor turns).

Startup: 5 runs per server after one warm-up; idle measured over 10 s after 3 s. Latency: 3 servers each, 200 calls per RPC after 20 warm-up calls. Turns: 8 threads at once, 5 turns each, 3 runs.

## History

Ratios (Rust against the reference, higher is better for Rust) by commit, newest first.

| Date | Commit | Installed size | Start to first RPC | Memory at idle (RSS) | CPU while idle (per 10 s) | CPU while idle, large database with clients (per 10 s) | Memory at idle, large database | Peak memory, 3 clients opening long threads | GET / p99 while 3 clients open long threads | Peak memory, Codex turns | Peak memory, Claude turns | Codex turns per second | Claude turns per second | CPU per Codex turn | CPU per Claude turn |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-12-04 | `22a5e481` | 2.7× | 31.4× | 12.2× | 2.0× | 2.0× | 3.0× | 2.4× | 18.6× | 10.7× | 11.4× | 0.8× | 0.8× | 1.1× | 1.0× |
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
