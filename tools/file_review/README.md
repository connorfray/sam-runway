# Shared-folder review pipeline

This pipeline reads a folder of vendor contract documents (order forms, agreements, amendments, quotes, emails),
compares what they say with what the dashboard believes, and writes the result as a register the dashboard shows:
facts the documents confirm, facts they contradict, blanks they fill, newer terms, contracts that are not on the
tracker, and facts worth knowing at renewal time.

Use it when someone hands you a folder you have not read: an export from a colleague who moved on, an archive from
a shared drive, a team's working folders.

Two things to know before you start:

- **The review step uses an AI model.** Steps 1 to 6 and 8 are ordinary scripts that run on your computer. Step 7
  has an AI model (Claude, through the workflow feature of Claude Code) read the extracted text and write the
  findings. The document text is sent to that model, so check that you are allowed to do that with these
  documents.
- **Findings are only as good as the second-reader check.** Every finding must cite a document and a verbatim
  quote, a script confirms that each quote really is in the document, and a second reader tries to refute the
  important findings. That removes invented quotes and many misreadings. It does not make a finding true: a real
  quote can still come from a draft, or from a document that a later one replaced. Treat the register as leads to
  confirm, not as the record.

The reviewed folders are only ever read. Every step writes into a **work folder** (one per collection). The last
step writes `data/registers/file_review_<id>.json`, which the dashboard's `file_review` loader reads.

## What you need

- Python 3.10 or later, and the dashboard itself, refreshed at least once so that `data/cache/datasets.json`
  exists (the pipeline reads the dashboard's facts from it).
- Optional Python packages, by file type. A missing package only means that file type is skipped and listed with
  an error in `text_manifest.json`.

  | Package | Needed for |
  |---|---|
  | `pymupdf` | PDF text, and rendering scanned pages for OCR |
  | `python-docx` | Word `.docx` |
  | `openpyxl` | Excel `.xlsx` and `.xlsm`, and the `--xlsx` copy of the register |
  | `extract-msg` | Outlook `.msg` emails |
  | `pytesseract`, `Pillow` | OCR of scanned PDFs (step 4) |

  `pip install pymupdf python-docx openpyxl extract-msg pytesseract Pillow`
- For OCR: the Tesseract program, on `PATH` or named by the `TESSERACT_CMD` environment variable.
- For old `.doc`, `.rtf` and `.xls` files only: Windows with Microsoft Word and Excel (step 2).
- For step 7: Claude Code with its workflow feature.

## The work folder and collection.json

Create an empty folder anywhere outside the reviewed folders and put a `collection.json` in it. Only `root` is
required. Relative paths are relative to the work folder.

```json
{
  "id": "archive",
  "label": "Archived vendor folders (shared drive export)",
  "short": "Archive",
  "root": "../shared/vendor-archive",
  "compare_roots": ["../shared/vendors", "../shared/procurement"],
  "vendor_root": "../shared/vendors",
  "as_of": "2025-01-31",
  "as_of_basis": "date the folders were exported",
  "organization": "Alderline Group",
  "about": "A colleague who left the team shared the working vendor files.",
  "reviewer_context": "The dashboard joins a renewals tracker, a ServiceNow contract export and vendor folders.",
  "fiscal_year_start_month": 7,
  "skip_dirs": ["Templates"],
  "exclude_paths": ["/Chat exports/"],
  "nested_folders": ["Contracts by owner"],
  "large_amount": 50000,
  "keep_terms": ["Marlow Finch Software"]
}
```

| Key | Default | What it does |
|---|---|---|
| `id` | none, required by step 8 | Short id (letters, digits, `_`, `-`). Names the register file. |
| `label`, `short` | the id | Long and short names of the collection, shown in the dashboard. |
| `root` | required | The folder to review. Read only. |
| `compare_roots` | none | Folders the dashboard already reads. A file with the same name and size as one in these folders is skipped as already known. |
| `vendor_root` | none | The compare folder that holds one sub-folder per vendor. Folders with the same name are paired with it. |
| `as_of`, `as_of_basis` | none | The date the files were last current, and how you know. The dashboard reads a date after it as "passed, confirm". |
| `organization` | "the organization" | Whose contracts these are. Used in the review prompt. |
| `about` | a neutral sentence | One sentence on where the collection came from. Used in the review prompt. Describe a role, not a person. |
| `reviewer_context` | a neutral sentence | One or two sentences on what your dashboard joins. Used in the review prompt. |
| `fiscal_year_start_month` | the dashboard's setting, else 7 | First month of the fiscal year, 1 to 12. |
| `today` | the day you run step 6 | Fix the date (YYYY-MM-DD) only to reproduce an earlier run. |
| `skip_dirs` | none | Folder names never walked, at any depth (`node_modules`, `.git` and `__pycache__` are always skipped). |
| `exclude_paths` | none | Pieces of path whose files are listed but not read, for example chat exports or a template library. Not case sensitive. |
| `nested_folders` | none | Top-level folders that hold one sub-folder per vendor. Each sub-folder is then reviewed as its own group. |
| `large_amount` | 50000 | The second reader re-checks every document with an annual amount of at least this much. |
| `keep_terms` | none | Vendor or product names that look like a person's name and must not be masked by the privacy step. |
| `owner` | none | A note for yourself on whose files these were. It is never written to the register. |

Instead of passing `--work <w>` to every step, you can set the environment variable `RENEWAL_RUNWAY_REVIEW_WORK`
or run the steps from inside the work folder.

## Steps

Run them from the app folder, in this order. `<w>` is the work folder.

| Step | Command | What it does |
|---|---|---|
| 1 | `python tools/file_review/inventory.py --work <w>` | Lists every file by name and size without opening it (so cloud-only files are not downloaded). Marks copies of files already in the compare folders and duplicates inside the collection. Writes `inventory.json`. |
| 2 | `powershell -File tools\file_review\convert_office.ps1 -Work <w>` | Only if the collection has old `.doc`, `.rtf` or `.xls` files: Word and Excel open them read-only and text copies go into `<w>\conv`. |
| 3 | `python tools/file_review/extract_text.py --work <w>` | Text from PDFs (text layer), Word, Excel, Outlook `.msg`, `.eml`, zip listings and the converted old Office files into `<w>/text/<id>.txt`, plus `text_manifest.json`. Files over 60 MB are skipped; at most 120,000 characters are kept per document. |
| 4 | `python tools/file_review/ocr_scanned.py --work <w> 15` | OCR for scanned PDFs with up to 15 scanned pages (change the number as you like). Longer scans stay flagged as scanned. |
| 5 | `python tools/file_review/known_facts.py --work <w>` | What the dashboard already believes per folder: titles, open contract-matrix gaps, knowledge notes, hygiene findings. |
| 6 | `python tools/file_review/build_batches.py --work <w> 9` | Splits the documents into 9 review batches (pick a number that gives roughly 100 to 200 documents each), each with a ranked index: type guess, signature signal, key dates, top amounts. Also writes `batches/workflow_args.json`. |
| 7 | In Claude Code, run the workflow script `tools/file_review/review_workflow.js` with the contents of `<w>/batches/workflow_args.json` as its arguments | One reviewer per batch writes `results/batch_NN.json`; then a second reader per batch tries to refute every contradiction, newer term, gap answer, untracked contract, and every large or still-running term, and writes `results/batch_NN_verify.json`. Both run `check_quotes.py` until every quote is found in its document. |
| 8 | `python tools/file_review/merge_reviews.py --work <w> --xlsx` | Applies the second reader's verdicts (rejected findings are dropped, corrections applied), checks every quote again, clears title ids the dashboard does not know, removes people's names, and writes the register (with `--xlsx`, also a workbook copy) into `data/registers`. |

Then refresh the dashboard. If your `config/sources.json` has no `file_review` source yet, add one:

```json
{"id": "files", "type": "file_review", "label": "Shared folder reviews", "path": "data/registers", "glob": "file_review_*.json"}
```

Run step 6 on the day you run step 7: the workflow cannot read the clock, so today's date and the fiscal year
reach it through `workflow_args.json`. Run step 6 again if you come back to step 7 on a later day.

## The register

`data/registers/file_review_<id>.json` holds:

| Section | One record per | Main fields |
|---|---|---|
| `collection` | collection | id, label, short, root, as_of, as_of_basis, file counts, `merge_stats` |
| `folders` | reviewed folder group | group, scope, maps_to (title ids), vendor, docs_read, summary |
| `documents` | commercial document read | doc_type, executed, dates, auto_renew, notice_days, amounts, po |
| `checks` | dashboard fact compared with a document | field, dashboard_value, ext_value (what the document says), verdict: `confirms`, `contradicts`, `fills_gap`, `newer_info` or `older_info` |
| `gaps` | open contract-matrix gap that a document answers | agreement_id, gap, resolution, confidence |
| `additions` | contract found in the files that is not on the tracker | vendor, product, status_guess, latest dates, annual_amount |
| `insights` | fact useful at renewal time | kind, text |

Every finding also carries `doc_id`, `quote`, `page`, the document's `path`, and `verified`:

- `upheld`: the second reader read the document again and could not refute the finding.
- `corrected`: the second reader fixed a field; the finding stands.
- `found by checker`: the second reader added it.
- `reviewer only`: it was not in the second reader's must-check set (confirmations, and small or past terms).
  Treat it as a candidate.

## Privacy

- Step 8 runs `scrub_names.py` on the register: email addresses become "(email)" and people's names become
  "(name)" in every text field, quotes included. Names are found two ways: the names the dashboard already knows
  (tracker owners, contract contacts) and any "First Last" that starts with a common first name. Uncommon first
  names can slip through, so read the register before you share it.
- File and folder names are not changed. If a person's name is part of a file name, it stays.
- The work folder holds the full extracted text of every document, names included. Keep it where the documents
  themselves are allowed to live, and delete it when you are done.
- The extracted text is sent to the AI model in step 7.

## Limits and cost

- Duplicates are judged by file name and size, not content. A renamed copy is read twice; two different files
  with the same name and size count as one.
- Scans that were not put through OCR have no text and cannot be reviewed. OCR text has errors, so a quote from a
  scan can fail the quote check and be dropped.
- Reviewers put the newest commercial documents first and skim the rest through the index. A fact that sits only
  in an old or minor document can be missed.
- Folders are matched to dashboard titles by name. A folder with an unusual name depends on the reviewer finding
  it in `entity_catalog.tsv`.
- Money is taken as written in the document. There is no currency conversion.
- Step 7 is the slow and costly step: two model runs per batch, each reading tens to hundreds of documents. Cost
  grows with the amount of text, so try one small batch first (set `"batches": 1` in the arguments) before you run
  the whole collection. Steps 1 to 6 and 8 take minutes; OCR takes a few seconds per page.
- A workflow run that stops part way can be resumed in Claude Code; batches that finished are not run again.
