# MedEvolv Mentor: an abstention-first study companion for MBBS prep

> A multi-hop medical RAG chatbot for medical students, by MedEvolv. Eka Care's open **BODHI** clinical graphs plan the
> hops; textbooks supply the cited evidence. When the sources don't cover a question, it **declines instead of guessing**.
> (Repo name: `med-rag`.)

**Not clinical decision support.** MedEvolv Mentor is an educational study aid. It does not diagnose, treat, or advise
on real patients. See the [AI System Card](#4-ai-system-card).

---

## 1. What it is and why it is built this way

Medical students ask exam-style questions, including multi-step vignettes ("fever and joint pain after a mosquito bite →
likely condition → which specialist → treatment?"). A plain chatbot answers all of them fluently, including the ones it
cannot support. This project is built the other way round: **every claim must trace to a textbook passage or a graph
fact, and the system has several places where it refuses, cites, or degrades rather than fills a gap.**

| Behaviour | Where it lives in the code |
|---|---|
| Refuse personal clinical requests before anything is searched | `rag/answer.py` `PERSONAL` regex + `_guard()` |
| Refuse when retrieval is weak; the LLM is never called | `rag/answer.py` (`MIN_SIMILARITY`, default 0.60, `rag/config.py`) |
| Let the model itself decline with `INSUFFICIENT_CONTEXT` | `SYSTEM` / `MULTIHOP_SYSTEM` prompts in `rag/answer.py` |
| Accept a treatment passage only if it names the condition | `rag/hops.py` `names_condition()` |
| Present conditions as a differential, never a diagnosis | `MULTIHOP_SYSTEM` prompt in `rag/answer.py` |
| Cite-or-decline for "Why was I wrong?" MCQ verdicts | `api/why.py` (`status="insufficient"`) |
| Fail-closed diagrams: unsupported boxes dropped, or the whole diagram declines | `api/diagram.py`, `api/diagram_entail.py`, `api/diagram_validate.py` |
| No diagram, videos or topic extras for patient-scoped questions | `api/safety_cues.py` |

## 2. Architecture

```mermaid
flowchart LR
    Q["Query"] --> G{"Personal-advice guard<br/>(rag/answer.py)"}
    G -- "real person: dose / treatment" --> R1["Refusal<br/>personal_refusal"]
    G -- "study question" --> D["Clinical Decomposition<br/>(rag/hops.py)<br/>graph route · case axes · sub-questions"]
    D --> T["Textbook RAG<br/>bge-small + Chroma<br/>6 textbooks, cited passages [n]"]
    D --> B["BODHI Graph<br/>symptom → condition → speciality<br/>cited facts [G#]"]
    T --> E{"Evidence Gate<br/>similarity ≥ 0.60 · condition named<br/>· INSUFFICIENT_CONTEXT"}
    B --> E
    E -- "evidence missing or weak" --> R2["Refusal<br/>not_in_sources / insufficient"]
    E -- "evidence passes" --> A["Cited Answer<br/>[n] textbook · [G#] graph<br/>+ reasoning-path trace"]
```

**Pipeline (code references).**

1. **Guard.** `rag/answer.py::_guard` matches personal-advice patterns ("my mother…", "should I take…", "I'm on…") and
   refuses before any retrieval.
2. **Clinical decomposition** (`rag/hops.py::plan`). Three routes, all recorded in a visible trace:
   - *Graph route*: a clinical vignette (≥2 linked symptoms, or one symptom plus a case cue such as "patient" or
     "year old"). Symptoms are linked to BODHI nodes; candidate conditions are ranked by matched symptoms and
     then re-ranked by how many top textbook passages name each one (`textbook_rerank`). Each top condition gives a
     speciality (graph) and a treatment sub-question (textbook).
   - *Case route*: a long vignette (35+ words) is split along clinical axes: etiology & differential, emergency
     stabilization, definitive pharmacology & contraindications. Each axis gets its own textbook query
     (`decompose_axes`, with a fallback to a simpler focus/queries split if the model's JSON is junk).
   - *Decomposition route*: compound questions ("compare X and Y") are split into ≤3 sub-questions, each retrieved
     separately so one topic cannot crowd out the other.
   - Anything else is a single vector lookup.
3. **Textbook RAG** (`rag/chunk.py`, `rag/index.py`, `rag/retrieve.py`). Sections are cut at the books' own bookmark
   positions, packed into ~250-word passages with the heading path embedded, embedded with `BAAI/bge-small-en-v1.5`
   (local; OCI Cohere is a drop-in), and stored in Chroma. See [`docs/pipeline.md`](docs/pipeline.md).
4. **BODHI graph** (`rag/graph.py`, `ingest/fetch_bodhi.py`, [`docs/bodhi_schema.md`](docs/bodhi_schema.md)). Eka Care's
   BODHI-S (13,204 triples: symptom → condition → speciality) and BODHI-M (3,566 triples: drugs and labs) are loaded
   into a networkx graph. BODHI facts support the differential and the specialist **only**; the prompt forbids taking
   a drug or treatment from them. BODHI drug links are used as a cross-check against the textbook-grounded answer
   (`cross_check`), not as evidence.
5. **Certified ontology facts** (optional, `ontology/`, `rag/ontology_facts.py`). Facts extracted from the textbooks
   carry a verbatim source quote that the reconciler must find in the source section before the fact counts as
   certified. They are cited as `[G#]` and used for first-line drugs, confirmatory tests and `WARNING`
   contraindications. If `data/ontology/clinical_ontology.jsonl` is missing, the app still works without them.
6. **Evidence gate and generation** (`rag/answer.py`). See [Refusal triggers](#refusal-triggers-as-implemented).

### Citation schema

Textbook passages are cited as `[1]`, `[2]`… and graph facts as `[G1]`, `[G2]`…. Each passage carries this metadata
(`rag/chunk.py`), and `Hit.citation()` in `rag/retrieve.py` renders it for the user:

| Field | Meaning |
|---|---|
| `book_id`, `book` | which textbook (and title) |
| `chapter`, `section_path`, `section_id`, `section_title` | position in the book's table of contents |
| `heading` | sub-heading the passage sits under |
| `pages` | page range, e.g. `52-61` |

Rendered form: `<Book title>, <Chapter › Section › Heading> (pp. 52-61)`. After generation, `_cite_step` checks every
`[n]` in the answer against the evidence list and records the number of invalid references in the trace. It reports
them (status `warn`); it does not rewrite the answer.

### Refusal triggers (as implemented)

| # | Trigger | Status returned | LLM called? |
|---|---|---|---|
| 1 | `PERSONAL` regex matches a request about a real person's dosing or treatment | `personal_refusal` | No |
| 2 | Best retrieval similarity < `MIN_SIMILARITY` (0.60), or no hits | `not_in_sources` | No |
| 3 | Multi-hop route finds neither graph facts nor passages | `not_in_sources` | No |
| 4 | Model replies exactly `INSUFFICIENT_CONTEXT` | `insufficient` | Yes |
| 5 | Graph route: a treatment passage that does not name the condition is rejected, and the evidence says the books do not cover it | partial answer, gap stated | Yes |
| 6 | MCQ verdict (`/api/why/stream`): ungrounded or malformed model JSON after one retry | `insufficient` | Yes |
| 7 | Diagram: validator or entailment check fails, verifier errors out, or the question is patient-scoped | `declined` (fail closed) | Varies |

The threshold is calibrated from a probe recorded in `rag/config.py`: on-topic queries scored 0.71–0.81 and off-topic
about 0.50 on the Tripathi index (2026-11-07). That is one probe on one book. It is not a benchmark of the gate.

## 3. Evidence: what is tested, and what is only reported

**Checked-in test cases** (run with `pytest`; LLM and retrieval are stubbed or mocked where noted in each file):

- `tests/test_rag.py::test_personal_advice_guard`: "My mother has TB, how much rifampicin should she take?" and
  "Should I take ibuprofen for my headache?" are refused; "What is the dose of rifampicin in tuberculosis?" and
  "A patient with fever and rash — likely diagnosis?" are not.
- `tests/test_rag.py`: citation parsing, `names_condition` requires all distinctive words, graph route only for case
  questions, entity linking (exact, lay terms, and no false "bite" → "Seizure bite" match), cross-check skips negated
  drugs.
- `tests/test_safety_cues.py`: patient-scoped phrasing is detected and plain study questions are not.
- `tests/test_diagram_entail.py`: unsupported boxes and arrows are dropped, fabricated quotes drop the box, a verifier
  error or timeout declines as `verifier_unavailable` and is not cached, and too many dropped nodes declines
  `too_few_supported_nodes`.
- `tests/test_hops_axes.py`: axis parsing rejects junk, a backend error falls back without a second LLM call, and
  evidence is tagged by axis.
- `eval/product_questions.jsonl` (39 questions) includes 5 off-topic questions that should decline (e.g. "Who won the
  2011 cricket world cup?") and 4 personal questions that should be refused.

**Reported evaluation numbers.** [`docs/eval_2026-11-13.md`](docs/eval_2026-11-13.md) records a run on 2026-11-13 using
DeepSeek and the six textbooks plus Gray's Anatomy. Highlights as written there: 39/39 questions got the right
behaviour (answer / decline / refuse), 30/30 answers had at least one citation, and 5 were declined and 4 refused as
expected. Chapter@1 on 446 Tripathi questions was 76.5%. Hard-case rubric recall (18 vignettes) averaged 82.7%, with
pharmacology the weakest axis (~72%).

Caveats on those numbers:

- The raw run outputs are in `reports/`, which is git-ignored. They are **not** in this repo, and the textbooks needed to
  reproduce them are not distributed (see [Corpus rules](#corpus-rules)).
- The groundedness figures come from an LLM judge in the same model family as the answerer, which the eval code itself
  calls "indicative, not ground truth".
- 9 of the 15 gold multi-hop items are flagged in `docs/vignette_review.md` as needing fixes, so that table is
  provisional. The questions are written by the team, not an independent exam board.
- Known failures and their causes are written down in [`docs/failure_cases.md`](docs/failure_cases.md). One example:
  BODHI ranked *Lung abscess* above *Pulmonary tuberculosis* for a classic TB vignette because BODHI's TB node lacks two
  of the symptoms.

## 4. AI System Card

| | |
|---|---|
| **System** | MedEvolv Mentor (`med-rag`): retrieval-augmented question answering over licensed medical textbooks, planned by the Eka Care BODHI clinical graph |
| **Intended use** | **Educational study companion for MBBS exam preparation.** Explaining textbook content, practising exam-style and vignette questions, finding where a topic is covered |
| **Not intended for** | **Not clinical decision support. Not patient diagnosis, triage, treatment or dosing.** Not a substitute for a clinician, pharmacist or current national guideline. Conditions it lists are a differential "to consider", never a diagnosis |
| **Intended users** | Medical students and educators. Questions about a real person are refused by design |
| **Models** | Answer model is swappable via `LLM_BACKEND` (`ollama`, `oci`, `deepseek`; Gemini, OpenRouter and Mistral clients also exist in `rag/backends.py`). Embeddings: `BAAI/bge-small-en-v1.5` (local) or OCI Cohere |
| **Knowledge sources** | Six textbooks (Tripathi, Guyton & Hall, Robbins, Davidson, a microbiology text, Harrison; Gray's Anatomy for Students is used by the anatomy atlas), BODHI-S and BODHI-M (Eka Care, CC BY-NC 4.0), and optional ontology facts extracted from those textbooks |
| **Grounding policy** | Answer only from numbered evidence, cite each claim, state which part of a question the sources do not cover, and never take drugs or treatment from BODHI graph facts |
| **Abstention behaviour** | Refuses or declines on 7 triggers listed under [Refusal triggers](#refusal-triggers-as-implemented) |
| **Data** | Textbooks and everything derived from them are git-ignored and never published. The repo holds code, method and eval write-ups only. No patient data is used or stored by the pipeline |
| **Known limitations** | Textbook-only knowledge, so it can be out of date against current guidelines. BODHI has coverage gaps (drugs for ~28% of conditions; symptom lists can be incomplete). Chapter intros are not captured for some books (~4% of Guyton). Small local models can over-generalise (failure case 2). The 0.60 similarity threshold was calibrated on a small probe. Citation validity is checked and reported, but the semantic faithfulness of each cited claim is judged only in offline evals |
| **Evaluation status** | Unit tests are checked in. Aggregate eval numbers are reported in `docs/eval_2026-11-13.md` with the caveats above. There has been **no independent or clinical validation**, and no safety study with real learners |
| **Licences and attribution** | Code: see [LICENSE](LICENSE). BODHI data: CC BY-NC 4.0, attribute Eka Care, non-commercial. Textbooks: not licensed for redistribution by this repo. 3D anatomy models: credited on the `/credits` page and in `apps/web/THIRD_PARTY_NOTICES.md` |
| **Contact / feedback** | Open a GitHub issue. Safety-relevant failures (a confident answer with no support, a missed refusal) are the most useful reports |

## 5. Quickstart

The corpus-build commands below need the textbook PDFs, which this repo does not include. Without the books you can
still run the tests that stub retrieval.

### Setup
```bash
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

### Day-1 checks
```bash
.venv/bin/python -m ingest.fetch_bodhi          # BODHI-S/M -> data/bodhi/
.venv/bin/python -m ingest.check_books data/books   # which PDFs have a usable ToC + text
```

### Build the corpus (PDFs in data/books/, named by ISBN)
Each book's bookmarks are organised differently, so each gets its own section level. Sections are cut at the
bookmark's exact position on the page, so text is neither duplicated nor split mid-heading.

```bash
P=.venv/bin/python
# Pharmacology: bookmarks are chapter-only -> rebuild headings from fonts
$P -m ingest.font_toc data/books/978-93-5025-937-5.pdf --book-id tripathi \
  --title "Essentials of Medical Pharmacology (7th ed.)" --subject Pharmacology --isbn 978-93-5025-937-5 \
  --parent-pattern '^(Section \d+:|Appendices$)'
# Physiology: L1 units, L2 chapters, L3 sections
$P -m ingest.pdf_to_okf data/books/978-0-443-11101-3.pdf --book-id guyton \
  --title "Guyton and Hall Textbook of Medical Physiology (14th ed.)" --subject Physiology \
  --isbn 978-0-443-11101-3 --level 3 --chapter-level 2 --also-skip '^Guyton and Hall'
# Pathology: L1 chapters, L2 sections
$P -m ingest.pdf_to_okf data/books/978-0-323790-185.pdf --book-id robbins \
  --title "Robbins, Cotran & Kumar Pathologic Basis of Disease" --subject Pathology --isbn 978-0-323-79018-5 \
  --level 2 --chapter-level 1 --also-skip '^(Robbins, Cotran|How to use|Front matter|Inside front cover)'
# Medicine: L1 parts, L2 chapters, L3 sections
$P -m ingest.pdf_to_okf data/books/978-0-702-08347-1.pdf --book-id davidson \
  --title "Davidson's Principles and Practice of Medicine (24th ed.)" --subject Medicine --isbn 978-0-702-08347-1 \
  --level 3 --chapter-level 2 \
  --also-skip '^(International Advisory Board|Acknowledgements|Introduction|Sir Stanley Davidson|Half title|Inside front cover|Davidson.s Principles|Further information)$'
# Microbiology: L1 parts, L2 sections, L3 chapters (no deeper bookmarks)
$P -m ingest.pdf_to_okf data/books/978-81-947090-1-5.pdf --book-id micro \
  --title "Essentials of Medical Microbiology" --subject Microbiology --isbn 978-81-947090-1-5 \
  --level 3 --chapter-level 3 --also-skip '^(Prelims|Annexures)'
# Internal Medicine: Parts and Sections as parents, chapters as sections
$P -m ingest.pdf_to_okf data/books/978-12-6597-952-2.pdf --book-id harrison \
  --title "Harrison's Principles of Internal Medicine (22nd ed.)" --subject Medicine \
  --isbn 978-12-6597-952-2 --level 1 --parent-pattern '^(PART|SECTION)\s+\d+' \
  --also-skip '^(Related Harrison.*|Index)'

$P -m rag.index                     # embed all books into Chroma (~6 min, local model)
.venv/bin/streamlit run app.py
```

| Book | Chapters | Sections | Median words/section |
|---|---|---|---|
| Tripathi (Pharmacology) | 78 | 447 | 816 |
| Guyton (Physiology) | 85 | 443 | 1,040 |
| Robbins (Pathology) | 29 | 195 | 2,601 |
| Davidson (Medicine) | 35 | 303 | 1,674 |
| Microbiology | 82 | 82 | 4,873 |
| Harrison (Internal Medicine) | 505 | 505 | 6,576 |

Known gap: text between a chapter title and its first section bookmark (chapter intros) is not captured

### Tests
```bash
.venv/bin/python -m pytest -q
```
Some tests need the local corpus or index; see [`TEST_INFRA.md`](TEST_INFRA.md) for what runs without them.

## Corpus rules
Textbooks in `data/books/` and everything derived from them (OKF bundle, Chroma index, STAIR pairs,
adapters, GGUF) are git-ignored and **never published**. Publish code, method and eval numbers only.
Move to institutionally licensed copies before any public release.

## Repo map
| Path | What |
|---|---|
| `rag/` | guard, retrieval, multi-hop planning (`hops.py`), BODHI graph (`graph.py`), grounded answering (`answer.py`) |
| `ingest/` | BODHI download, PDF → OKF sections, ToC recovery |
| `ontology/` | textbook → certified ontology facts (verbatim-quote provenance) |
| `api/` | FastAPI gateway (chat stream, "Why was I wrong?", diagrams, concepts) |
| `apps/web/` | Next.js web client |
| `eval/` | question sets and eval runners |
| `tests/` | pytest suite |
| `docs/` | pipeline, failure cases, eval write-ups |

## Status of experiments
The ToC router and STAIR (a fine-tuned ToC retriever) are kept behind `EXPERIMENTAL=1` (see `docs/stair.md`). On held-out
Tripathi questions the prompt-only router reached 32% chapter@1 against 77% for vector search (failure case 8), so the
demo uses vector retrieval plus graph-planned hops. STAIR training is future work.

## License
Code is released under the [Apache License 2.0](LICENSE). The licence covers this repository's code only. It does not
cover the textbooks, the BODHI data (CC BY-NC 4.0, non-commercial) or the 3D anatomy models, each of which keeps its own
terms.
