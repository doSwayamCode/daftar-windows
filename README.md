# Daftar

**An on-device file organiser for Windows, built for Indian documents.**
Daftar reads what is inside each file and gives it a name a person would write, then files it in the right folder:

| Before | After |
| --- | --- |
| `scan0001.pdf` | `Finance/FY 2025-26/Bills/2026-03-14 Airtel Bill ₹706.82.pdf` |
| `Document(7).pdf` | `Finance/FY 2025-26/Invoices/2026-02-22 Sharma Electronics GST Invoice ₹2,999.pdf` |
| `form16.pdf` | `Finance/FY 2025-26/Tax/Form 16 AY 2026-27 Acme Learning.pdf` |
| `e_ticket.pdf` | `Travel/2026-04/2026-04-18 IRCTC Ticket New Delhi to Lucknow.pdf` |
| `Screenshot 2026-03-08 211412.png` | `Finance/FY 2025-26/Receipts/2026-03-08 Swiggy Receipt ₹444.png` |
| `CV final final.docx` | `Work/Aditi Rao Resume.docx` |
| `scan0001 (1).pdf` | `_Duplicates/scan0001 (1).pdf` (exact copy, moved aside) |

Nothing leaves the PC. Nothing is deleted. Every move can be undone.

**Download:** open the [Actions tab](../../actions), click the latest green **Windows build** run, and download **Daftar-windows** at the bottom (if there is none, press Run workflow first). Then read `READ-ME-FIRST.txt` inside the zip.

## How it decides

Every file is read by independent readers, and it is filed automatically only when they agree:

1. **Rules**: weighted keywords for 15 Indian document types (GSTIN + CGST means a GST invoice).
2. **Word statistics**: a small naive Bayes model (it counts which words appear in which kind of document), trained on example documents and on the person's own corrections.
3. **Local AI** (optional): a model already running on the PC through Ollama or Microsoft Foundry Local. It can veto, never overrule alone.

On top of that, an **evidence check**: a "bill" with no amount and no date found is not trusted. Anything uncertain goes to `_Not sure` with the best guess shown, and the person's correction teaches the statistics reader.

## What it recognises

GST invoices, invoices, receipts (food delivery, rides, UPI), utility and phone bills, bank statements, credit card statements, salary slips, tax papers (Form 16, 26AS, ITR, with the financial year taken from the assessment year), insurance policies, train/flight/bus tickets, hotel bookings, rent agreements, marksheets and certificates, resumes, and ID documents (named without ID numbers or birth dates). Photos and screenshots go by month; installers, archives, videos, audio and code by type.

Finance papers are grouped by **Indian financial year** (April to March). Amounts use Indian digit grouping (₹1,23,456).

## Built-in AI (offline)

A small language model (Qwen2.5 1.5B, Apache 2.0, about 1.1 GB) is downloaded once from inside the app and runs on the PC through llama.cpp, with no graphics card needed. It never sees anything outside the PC.

- It **chooses among the kinds the rules find plausible**, and overrules them only with strong evidence in the text.
- **Every detail it gives is checked** against the document: sender, date and amount must appear in the text, and every word of its label must be backed by the document. Anything unconfirmed is ignored.
- **Smart mode** asks it only where it adds something (unsure files, kinds that need a precise label, unknown senders). Answers are cached, so rescans are instant.

Benchmark on GitHub's Windows machines, 17 documents the rules handle badly (prescriptions, lab reports, offer letters, invitations, visa appointments, PUC, warranty, loan, property tax...):

| | Right folder | Precise name | Sender in name | Time per file |
|---|---|---|---|---|
| Rules only | 14/17 | 8/17 | 12/17 | instant |
| With Qwen2.5 1.5B | 17/17 | 13/17 | 17/17 | ~2-3 s |

On 25 documents the rules already get right, it changed none.

## Safety

- Preview first; nothing moves until you press Sort.
- Every move is written to a history file before the next one, so even a crash can be undone.
- Never overwrites: a name clash becomes `name (2).pdf`.
- Leaves alone: files still downloading, hidden/system files, shortcuts, online-only OneDrive files, code project folders.

## For developers

```
pip install -r requirements-dev.txt
python -m pytest tests          # 55 tests
python -m daftar                # the window
python -m daftar.cli preview "C:\Users\me\Downloads"
python tests/samples.py demo    # a messy sample folder to try it on
```

| Part | File |
| --- | --- |
| Reading text: PDFs, scans, Office files | `daftar/extract.py`, `daftar/ocr.py` (Windows' built-in OCR) |
| The three readers and the agreement rule | `daftar/readers.py`, `daftar/seed_corpus.py` |
| Sender, amount and date | `daftar/fields.py`, `daftar/details.py` |
| Document types and folders | `daftar/doctypes.py` |
| Planning, naming, duplicates | `daftar/planner.py`, `daftar/naming.py` |
| Moving and undo | `daftar/history.py` |
| Window, auto-sort, Windows integration | `daftar/gui.py`, `daftar/watch.py`, `daftar/winshell.py` |

Builds run only when started by hand: GitHub > Actions > **Windows build** > Run workflow. It tests on a real Windows machine, builds the app with its AI engine, and checks the packaged app really runs a model. Running it on a tag like `v0.2.0` also publishes a release. **Built-in AI benchmark** (also manual) scores the candidate models on accuracy and speed.

## Not built yet

New Windows 11 top-level right-click menu (needs a signed package), a code-signing certificate (removes the "Windows protected your PC" warning), search by meaning and "ask your files", voice-note transcription, Outlook/Gmail attachments, near-identical photo detection.
