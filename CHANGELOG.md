# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.0] - 2026-12-17

First public release. Covers the 146 commits on `main` from the initial baseline RAG pipeline (2026-11-07, `669f1c5`) through 2026-12-17 (`fcddeac`). Only two changes arrived via pull request (#1, #2); all other entries cite the commit that landed them.

### Added

- Baseline RAG pipeline over KD Tripathi with OKF ingestion; position-exact section slicing for five textbooks and ToC recovery from heading fonts for chapter-only PDFs (`669f1c5`, `a412158`, `aff2fc9`)
- Multi-hop answering: BODHI graph hops plus query decomposition, with graph route, case-axes route (long vignettes split along etiology/differential, emergency stabilization, pharmacology/contraindications) and ≤3-way sub-question decomposition, all recorded in a visible trace (`2bf36e7`, `692fe4c`, `7959761`)
- Swappable answer-model backends: DeepSeek, Gemini, OpenRouter, Mistral, and a local Ollama default (`e2b360d`, `29b951f`, `e5c8a57`); ToC router with vector shortlist kept behind `EXPERIMENTAL=1` (`90f44fd`, `a1364be`)
- STAIR training-data pipeline (pair generator, two-stage dataset, Unsloth script) — experimental, behind `EXPERIMENTAL=1`, and closed as a negative result on the Davidson eval (`8ffe53e`, `9806744`, `481700e`, `01fcf4b`)
- Certified ontology facts extracted from textbooks with verbatim-quote provenance, cited as `[G#]` and used for first-line drugs, confirmatory tests and contraindications (`ec62604`, `fe35c90`, `d8f0889`, `0460a8e`)
- Graph networking stages 0–7: concept pages, backlinks, Explore search, hubs, BODHI crosswalk, entity-section mention index, graph walk (off by default) (`51ecef6`, `33685ca`, `08405c8`)
- Anatomy relations (PART_OF / BOUNDED_BY) with guard rules G1–G9 and audit scripts, kept out of answers (`5e1ddd5`, `9661fc5`, `6a53c10`)
- Clinical graph visualizer with 5-level drill-down and cited edges (`615a3d7`); case diagrams from certified ontology facts (`883782a`)
- Streamlit demo UI with live step-by-step answer trace and "How it works" tab; public noindex site (`64afda7`, `639d1e3`)
- v2 web platform: Next.js standalone client + FastAPI gateway with Ask page (SSE answer cards, source drawer), "Why was I wrong?" MCQ verdicts, share pages, how-it-works and error pages, native 3D atlas with Explore search and concept pages (`289db7e`, `d1cc158`, `f9cd892`, `628cc51`, `fed3eb1`, `61dc876`, `75a68e7`)
- Web client additions: public landing page at `/` with a three.js library scene and Ask moved to `/ask` (`e509967`); `/api/features` flag and `/api/events` counter APIs with a shared rate limiter (`0a467af`); tooltip/tips registry with a check-tips gate (`c920cd1`, `de0c412`); `/credits`, `/privacy`, `/terms` pages (`0ecdf52`); fail-closed flowchart maker and videos/related-topics extras with a 13-channel allowlist (`f5106e6`, `48b8101`)
- 3D anatomy atlas (human-atlas): crosswalk and "View in 3D" links (`f567cb5`, `99b2bca`); Male | Female (organs) switch with per-sex store and female model converter (`2324f5a`, `25c2ac8`, `ba7159f`); reset view with undo action (`7cbb27c`, `ebbad0b`); cursor-centred zoom, hide/restore, grouped search, staged explode (`e9c1398`)
- Scroll-driven "how it works" story page (three.js scenes with classic fallback) and `POST /api/story/explore` (`c2581a2`, `6fdf758`, `9068d1a`)
- Diagram pipeline hardening: fail-closed validator plus entailment check, after three red-team rounds (`b392a59`, `53118e9`, `db72c88`, `82a05c6`, `e88176b`, `f822135`, `d3bd9fb`)
- OCI deploy kit (compose + Caddy/sslip.io HTTPS + setup/push scripts) and optional custom `DOMAIN` (`94d39b5`, `3c361af`)
- CI: deterministic Python (corpus-free subset) and web checks on pushes and PRs, plus weekly Dependabot updates (#1)
- Five-block README (honest-AI behaviour-to-code table, Mermaid pipeline, refusal-trigger table, AI System Card, quickstart) and Apache-2.0 `LICENSE` (#2)

### Changed

- Product renamed to MedEvolv Mentor, keeping the Eka Care credit for the BODHI graph (`0a7939e`)
- v2 deployed at mentor.medevolv.in with the Streamlit app as fallback on atlas.medevolv.in; dry-run polish (answer scrolls to top, demo prompts, comparison/refusal prompts) (`af8324c`, `2bf7336`)
- Section-heading classification M2/M3: primary-topic sections ranked first, with aliases and facets (`1186528`, `94cdef8`); ontology expanded to 120 sections with organ-system grouping and safer condition matching (`c43616a`)
- Contraindication wording keeps subtype/population qualifiers; `STRICT` only when unqualified (`677070b`, `d4cc942`)
- Atlas stage 0: 3D links hidden for systemic/misleading conditions (120 → 65) (`55c6856`)
- Demo step 1 swapped to pheochromocytoma after an adversarial review of 18×3 runs (`c1154f1`)
- `library.bin` stored as LIB2 Int16 quantized coordinates (918 KB → 477 KB) (`2c29fdb`); answer-card first load 159 → 155 kB by lazy-loading diagram, videos and related topics (`74f0339`)
- Deploy: API container recreated only when its code changes and warmed up after recreate (`d598bad`); model manifests revalidated with no-cache so a swapped model is not hidden by the 7-day `/models` cache (`7623c38`)
- Optional feature flags default off and documented as such: `FIRST_LINE_CAVEAT` (`f06acb1`), `DRUG_CHECK` (negative A/B result recorded: major errors 12→15) (`fef4355`)

### Fixed

- `NameError` crash on Gray's answers; passage count 36,725; regression test added (`436f3bc`)
- Spatial resolve on list section paths; spatial fallback to structures named in question/answer text capped at 5 (`75a68e7`, `5c79308`)
- Diagram red-team rounds 1–3 closed: grounding holes, answer-structure reading, meaning flips; deterministic `declined` instead of `generator_error` (`fa79d05`, `e7d7958`, `4e94778`, `db72c88`, `82a05c6`, `e88176b`, `53118e9`)
- Review fixes: diagram cache race, undo restoring camera pose, decline copy, landing-scene teardown, Markdown citeTip loop, spatial sex param (`7f7c4f6`, `5eeb003`)
- Proxy-IP handling in the shared rate limiter (`0a467af`)
