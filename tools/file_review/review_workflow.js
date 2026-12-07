export const meta = {
  name: 'shared-folder-review',
  description: 'Review a folder of vendor contract documents in batches against the dashboard, then have a second reader try to refute each batch',
  phases: [
    { title: 'Review', detail: 'one agent per batch: documents, checks, gap answers, untracked contracts, renewal insights' },
    { title: 'Verify', detail: 'one second reader per batch: tries to refute contradictions, gap answers, additions, large or future terms' },
  ],
}

// Arguments: pass the contents of <work folder>/batches/workflow_args.json (written by build_batches.py) as the
// workflow args. A workflow script cannot read files or the clock, so the work folder, today's date, the fiscal
// year and the wording that describes your organization all arrive this way:
//   work, tools, python      absolute paths with forward slashes (work folder, this folder, the Python interpreter)
//   batches                  number of batches
//   today                    YYYY-MM-DD
//   fiscal_year              {label, start, end, start_month}
//   organization             name of the organization whose contracts these are (optional)
//   about                    one sentence on where the collection came from (optional)
//   reviewer_context         one or two sentences on what the dashboard joins (optional)
//   as_of                    date the collection was last current (optional)
//   large_amount             annual amount from which the second reader always re-checks a document
//   read_only_roots          folders nobody may write to
const A = args || {}
if (!A.work || !A.today) {
  throw new Error('Pass the contents of <work folder>/batches/workflow_args.json as the workflow args (work and today are required).')
}
const fwd = p => String(p).replace(/\\/g, '/').replace(/\/+$/, '')
const WORK = fwd(A.work)
const TOOLS = A.tools ? fwd(A.tools) : WORK
const PY = A.python ? fwd(A.python) : 'python'
const TODAY = String(A.today).slice(0, 10)
const FY = A.fiscal_year || {}
const ORG = A.organization ? String(A.organization) : 'the organization'
const LARGE = Number(A.large_amount) > 0 ? Number(A.large_amount) : 50000
const READ_ONLY = (A.read_only_roots || []).map(fwd)
const CHECK = `"${PY}" "${TOOLS}/check_quotes.py"`
const pad = n => String(n).padStart(2, '0')

const FY_LINE = FY.label && FY.start && FY.end
  ? `The current fiscal year is ${FY.label} (${FY.start} to ${FY.end}).`
  : 'No fiscal year was given; work in calendar dates.'

const CONTEXT = `
CONTEXT
- A local dashboard tracks the software and IT service contracts of ${ORG}. ${A.reviewer_context || 'It joins a renewals tracker with contract exports, vendor folders and notes.'} Its facts can be stale or wrong, which is why they are being compared with the contract documents.
- ${A.about || 'A collection of working vendor files was shared for review.'}${A.as_of ? ` The collection was last current on ${A.as_of}; it cannot know what happened after that date.` : ''} Files the dashboard's own folders already hold (same name and size) were skipped. The rest was extracted to text: ${WORK}/text/<doc_id>.txt (first line "SOURCE:" and the original relative path; PDF pages delimited "=== page N ==="; "[OCR]" marks OCR text, which can contain misread characters). Some long scans have no text (flagged "scan N" in the index).
- Today is ${TODAY}. ${FY_LINE}
- Field meanings in the known facts: end_date and start_date = current term per the renewals tracker; annual_previous = the tracker's previous-year amount; fy_dollars = the tracker's amount for the current fiscal year; annual_current = best current annual figure, and annual_current_source says where it came from; po_current = latest purchase order; matrix_* = contract matrix (close reads of vendor contracts, by agreement); knowledge_* and the knowledge text blocks = handover notes whose claims are marked Candidate until confirmed; evidence = Validated | Candidate | Tracker.

RULES
- Read only. Never create, move or modify anything outside ${WORK}/results.${READ_ONLY.length ? ' In particular, never write under: ' + READ_ONLY.join(', ') + '.' : ''} Do not open the original files (they may be cloud placeholders); use the extracted text files.
- Never use em dashes or en dashes in any text you write; use commas, colons, parentheses, or the word "to".
- Do not record personal contact details (emails, phone numbers, street addresses) or people's names in the fields you write. A department name is fine when it identifies who owns the service. Names inside a verbatim quote are removed later by a separate step.
- Dates as YYYY-MM-DD. Money as plain numbers in the contract's currency (no symbols or separators). null when unknown.
- Every record must cite doc_id (the 40-character hex id) and a verbatim quote: one contiguous span copied exactly from the text file, 20 to 300 characters, that supports the claim. Include the PDF page number when there is one. A claim you cannot quote is not a finding: leave it out.
`

const FORMAT = `
OUTPUT FILE FORMAT (JSON, UTF-8)
{
  "batch": <n>,
  "folders": [ {"group": "<folder group as in the index>", "scope": "software | it-services | not-software | sourcing-only | reference | empty",
                "maps_to": ["<entity id>", ...], "vendor": "<vendor name>", "docs_read": <int>,
                "summary": "<1 to 3 sentences: what the folder holds, latest commercial state>"} ],
  "instruments": [ {"entity_id": "<id or null>", "vendor": "", "product": "", "doc_type": "order form | agreement | amendment | renewal | quote | sow | data/privacy | invoice/PO | email | other",
                    "title": "<short doc title>", "doc_id": "", "also_in": ["<doc ids of identical copies>"], "executed": "yes | no | unknown",
                    "effective_date": null, "start_date": null, "end_date": null, "auto_renew": "yes | no | unknown", "notice_days": null,
                    "total_amount": null, "annual_amount": null, "amount_basis": "<how you derived the amounts>", "po": null,
                    "order_number": null, "uplift_cap": null, "quote": "", "page": null} ],
  "verifications": [ {"entity_id": "", "field": "end_date | start_date | annual_amount | po | reseller | auto_renew | notice | vendor | scope | knowledge_claim",
                      "dashboard_value": "<as in known facts>", "ext_value": "<what the document says>",
                      "verdict": "confirms | contradicts | fills_gap | newer_info | older_info", "doc_id": "", "quote": "", "page": null, "note": ""} ],
  "gaps_closed": [ {"agreement_id": "", "gap": "<gap text as given>", "resolution": "<the answer>", "confidence": "high | medium | low", "doc_id": "", "quote": "", "page": null} ],
  "additions": [ {"vendor": "", "product": "", "suggested_name": "", "scope": "software | it-services", "why_not_tracked": "<checked entity_catalog.tsv: no match for ...>",
                  "status_guess": "active | likely-active | expired | ended | sourcing-only | unknown", "latest_start": null, "latest_end": null,
                  "annual_amount": null, "auto_renew": "yes | no | unknown", "notice_days": null, "owner_hint": "<owning department if stated>",
                  "doc_ids": [""], "doc_id": "<main doc>", "quote": "", "page": null} ],
  "insights": [ {"entity_id": null, "vendor": "", "kind": "pricing_history | renewal_terms | uplift_cap | termination | negotiation | savings | scope | risk | relationship",
                 "text": "<one or two sentences>", "doc_id": "", "quote": "", "page": null} ],
  "notes": "<anything the next reader should know: unreadable key documents, folders skipped and why>"
}
Verdicts: confirms = the document agrees with the dashboard value. contradicts = a document for the same term or period says something else. fills_gap = the dashboard value is blank and the document supplies it. newer_info = the document shows a later term, price or state than the dashboard has. older_info = the document describes an earlier term than the dashboard's.
`

function reviewPrompt(n) {
  const b = pad(n)
  return `You are reviewing batch ${b} of a collection of vendor contract documents, comparing what the documents say with what a contract dashboard believes.
${CONTEXT}
INPUTS
- ${WORK}/batches/batch_${b}.md : the folder groups in your batch and a ranked index of every extracted document (type guess, signed signal, key dates, top amounts, path).
- ${WORK}/batches/batch_${b}_known.json : what the dashboard already believes for those folders (candidate entities with current facts, open contract-matrix gaps, knowledge note blocks, hygiene findings).
- ${WORK}/batches/entity_catalog.tsv : every dashboard title. Use it to map folders that say "none mapped by name". Folder names can be misspelled or out of date (a folder named "Brightwel" may hold Brightwell Insight), and a reseller's folder (for example Pennant Technology Partners) may hold a publisher's product.

TASK
1. For each folder group decide its scope and which dashboard entities it maps to.
2. Read the key documents: executed agreements, order forms, amendments, renewals and quotes from the last few years, and emails about renewals or pricing. Then skim older or minor documents through the index. You do not need to read everything; put the newest commercial terms first, and anything that bears on a known fact or an open gap. Searching the text folder helps (for example "auto", "renew", "notice", "terminat", "increase", "Term").
3. Record:
   a. instruments: each commercial document that sets or proposes terms (one record per distinct document; list identical copies in also_in). Mark executed only with a signature signal (an e-signature envelope, signature blocks with names and dates, "fully executed").
   b. verifications: compare the documents with the known facts of the mapped entities: end_date, start_date, annual amount (annual_current, fy_dollars, annual_previous), po_current, reseller, auto_renew, notice terms, and Candidate claims in the knowledge text. One record per entity and field. Use newer_info when the document shows a later term or price than the dashboard. Skip older_info unless it explains a discrepancy.
   c. gaps_closed: each open matrix gap in the known facts that a document answers.
   d. additions: software or IT service contracts with no matching dashboard entity (check entity_catalog.tsv by vendor, product and reseller first). Say whether the contract looks active today.
   e. insights: facts useful at renewal time (price caps, uplift limits, termination for convenience, negotiated discounts or savings, seat counts or modules, auto-renewal with a long notice period, renewal history). At most about 8 per vendor, only with evidence.
4. Write the result to ${WORK}/results/batch_${b}.json in the format below. Then run:
   ${CHECK} "${WORK}/results/batch_${b}.json"
   Fix every failure (copy the exact span from the text file again, or drop the record) and run it again until it reports 0 failed.
${FORMAT}
Return the counts per section, the number of quote failures left, and a short note.`
}

function verifyPrompt(n, r) {
  const b = pad(n)
  return `You are the skeptical second reader for batch ${b} of a review of vendor contract documents against a contract dashboard. Your job is to try to REFUTE the first reviewer's claims before they reach the dashboard.
${CONTEXT}
INPUTS
- ${WORK}/results/batch_${b}.json : the reviewer's findings (format below). Reviewer summary: ${JSON.stringify(r || {}).slice(0, 1500)}
- ${WORK}/batches/batch_${b}.md (document index), ${WORK}/batches/batch_${b}_known.json (dashboard facts), ${WORK}/batches/entity_catalog.tsv (all titles).
${FORMAT}
TASK
1. Run ${CHECK} "${WORK}/results/batch_${b}.json" and note the failures.
2. Check, by opening the cited text, every one of: verifications with verdict contradicts, newer_info or fills_gap; every gaps_closed; every addition; every instrument with end_date on or after ${TODAY} or annual_amount of ${LARGE} or more. Also spot-check 5 confirms. For each, try to refute it:
   - Does the quote exist and does it really say what is claimed?
   - Is the document executed, or only a draft, a redline, or a quote that may never have been signed?
   - Does a newer document in the same folder (see the index: later dates, amendments, renewals) supersede it?
   - Is the entity mapping right (the right product, the right department's instance of it, the publisher and not the reseller)?
   - Is the amount annual, a multi-year total, one-time services, or a list price before discount?
   - Is the dashboard value quoted correctly from the known facts, and is the verdict right (a later term is newer_info, not contradicts)?
   - For additions: is it really absent from entity_catalog.tsv (search vendor, product, reseller and aliases), and is it software or an IT service and not something out of scope?
3. Write ${WORK}/results/batch_${b}_verify.json:
   {"batch": ${n}, "reviews": [{"section": "verifications | gaps_closed | additions | instruments | insights", "index": <0-based index in the reviewer file>,
     "verdict": "upheld | corrected | rejected", "fix": {<field>: <corrected value>, ...}, "reason": "<one sentence>"}],
    "missed": [{"section": "<section>", ...record in the reviewer format...}]}
   Use rejected when the evidence does not support the claim and cannot be fixed; when uncertain, reject. Use corrected with a fix object when a field is wrong but the finding stands. Add to missed only important findings you noticed while checking (for example a newer amendment that changes a term), each with doc_id and a verbatim quote.
4. Run check_quotes.py on your verify file too (${CHECK} "${WORK}/results/batch_${b}_verify.json"). It checks only the sections named as in the reviewer file, so keep the missed records in the top-level "missed" list and also copy them, grouped by section, into top-level keys "instruments", "verifications", "gaps_closed", "additions", "insights" of the verify file so they get checked. Fix the failures.
Return the counts of upheld, corrected, rejected and missed, plus a short note.`
}

const REVIEW_SCHEMA = {
  type: 'object',
  properties: {
    instruments: { type: 'number' }, verifications: { type: 'number' }, gaps_closed: { type: 'number' },
    additions: { type: 'number' }, insights: { type: 'number' }, quote_failures_remaining: { type: 'number' },
    note: { type: 'string' },
  },
  required: ['instruments', 'verifications', 'gaps_closed', 'additions', 'insights', 'quote_failures_remaining', 'note'],
}
const VERIFY_SCHEMA = {
  type: 'object',
  properties: {
    upheld: { type: 'number' }, corrected: { type: 'number' }, rejected: { type: 'number' }, missed: { type: 'number' },
    note: { type: 'string' },
  },
  required: ['upheld', 'corrected', 'rejected', 'missed', 'note'],
}

const BATCHES = Array.from({ length: Number(A.batches) > 0 ? Number(A.batches) : 9 }, (_, i) => i + 1)
const results = await pipeline(
  BATCHES,
  n => agent(reviewPrompt(n), { label: `review:${pad(n)}`, phase: 'Review', schema: REVIEW_SCHEMA }),
  (r, n) => agent(verifyPrompt(n, r), { label: `verify:${pad(n)}`, phase: 'Verify', schema: VERIFY_SCHEMA })
    .then(v => ({ batch: n, review: r, verify: v })),
)
return results
