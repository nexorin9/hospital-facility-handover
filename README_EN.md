# Campus Facility Status Retrieval & Handover System

## What & Who

A local desktop tool for hospital logistics / facility duty staff. Drop the shift's duty log, work-order export and inspection records into the window, ask one question — "what is still unresolved?" — and get a handover list where **every row shows its effective time and the exact source row**. The incoming shift checks each item, both parties sign off, and the batch is written back to the work-order system with a receipt number. Unresolved items from the previous shift automatically carry into the next. It runs on a workstation inside the hospital; data never leaves the department, no HIS/EMR connection, no patient-identifiable information.

## Core Capabilities

- One question replaces checking 4–5 sources; results arrive in about 40 seconds (vs ~12 minutes manually).
- Every row traces back to the original document name, row number and quoted text — clickable in the evidence drawer.
- Superseded conclusions are marked invalid with a timestamp and kept in the ledger, never deleted (so "what overturned this and when" is always answerable).
- facility aliases ("East Wing 3F restroom" / "3F male WC") normalize to one facility key.
- Relative time ("last night 10 pm") resolves against the shift anchor; unresolvable times are flagged, never guessed.
- Three status words stay distinct: repaired (action done) ≠ restored (tested, serviceable) ≠ signed-off (both parties confirmed).
- Idempotent ingest (content-hash keys), dual signoff gate, idempotent writeback with receipt, and full audit export.

## Quick Start

```bash
pip install -r requirements.txt && pip install -e .
python -m hospital_handover                          # launch desktop window (daily path)
python -m hospital_handover.cli draft --inbox inbox --as-of 2026-11-22T08:00:00
python -m hospital_handover.cli doctor                # config / DB self-check
python -m hospital_handover.cli replay --inbox inbox --shift night
python -m hospital_handover.cli export-audit --out out/audit.zip
pytest tests/ -q                                      # full regression
```

No credentials are needed for the offline demo (rule-based fallback + local writeback stub); real integrations read tokens from environment variables only. See README.md for configuration, integration contracts, scenarios, benchmarks and screenshots.

## Repository Layout

```
design-system/   token source (colors / type / spacing / motion)
src/hospital_handover/
  service.py     shared business orchestration (UI + CLI single path)
  cli.py         doctor / draft / replay / export-audit
  models.py      Episode / Fact / FacilityState / FactResult
  storage/       SQLite schema, DB, audit chain
  ingest/        xlsx / csv / REST / SQL adapters, conformance, failures
  facts/         extraction, state vocab, invalidation, lifecycle, relative time
  model/         rule kernel, model gateway, schemas, prompts, fallback
  resolve/       alias normalization, ambiguity rejection
  retrieval/     FTS5 / graph / vector / RRF / as-of / intent
  handover/      draft, signoff, writeback, idempotency, recovery, export
  ui/            main window, table model, evidence drawer, timeline, tray, theme
tests/           gold fixture + full test suite
reports/         gold matrix, benchmark, retrieval benchmark, rejects
tools/           corpus generator, evaluators, screenshot capture, UI regression
docs/            design, model / ITSM interface, visual target, screenshots
```

Full documentation: see README.md (Chinese).

---

## Follow Us

Scan the QR code to follow our official account for updates and community access:

![Follow Us](qrcode.jpg)