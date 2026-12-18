# Console design direction

> **Status: built in M14 (2026-12-10, ADR-052).** The tables below record each reference element and its state; not built: time scrubber, threshold line, top issues with sparklines, calibration plot in the console, map. The console as built in M9 is described in [ARCHITECTURE.md](ARCHITECTURE.md) and
> [M9_WALKTHROUGH.md](M9_WALKTHROUGH.md). The working standards for frontend code are in `backend/apps/web/CLAUDE.md`.
> This file records the direction the user set on 2026-12-07 from four reference designs.

## Redesign of 2026-12-15
The user found the M14 console and the landing page too weak, had a case-queue layout drafted in Figma Make, and asked
for a full redesign with the design choices made in-session. Built by the frontend agent (frontend only, no API change);
screenshots at 1440/834/390 px in `docs/design-refs/redesign-2026-12-15/` (git-ignored).
- **Console:** still dark, teal accent (#2ec4b6), IBM Plex. Full-width top bar, sidebar with workspace, nav and case-status
  counts. Queue rows are two lines: short case id, merchant id + MCC category, customer token, amount, score with bar,
  engine-decision pill (filled, "overridden" marker) and case-status pill (outlined), P1/P2 + due, owner. Preview panel
  from 1280 px, cards on phones, keyboard `/`, `j`/`k`, `o`. Case page: actions in the header; tabs Summary, Evidence,
  Related, Activity; AI text always carries the "AI · advisory" badge and model name.
- **No invented data:** IDs instead of names (the backend stores none), no fake tenant name. Search, date filter and the
  Overdue / Due-within-1-h counts cover the loaded page only and say so, because the API has no search or date filter.
- **Landing:** light editorial page with captioned console mock-ups, a score-scale motif, six product areas, measured
  percentiles, guarantees and the real-data result. Every figure lives in `lib/landing-facts.ts` with its source.
  Structure was compared with sardine.ai's landing page (captured locally); nothing of theirs was copied.

## Decisions
- **Keep the look.** Dark only, the "ledger cyan" accent, IBM Plex Sans and Mono, the decision colours and the dashed
  lilac "advisory" frame for anything the AI wrote. The references are light themed; only their layouts are adopted.
- **Adopt the structure** of the four references, described below.
- **Data before pixels.** No screen shows a number, entity or trend the backend does not produce. An element whose data
  does not exist yet is not built as a placeholder; it waits for its milestone.
- **No map.** No geographic data is planned (ROADMAP.md).
- Frontend work is done by the frontend agent, tested at 1440, 834 and 390 px.

## The four references and what each becomes

### 1. Fraud dashboard → console shell and case queue
Reference: left sidebar with navigation and alert counts, four stat tiles with a change against the previous period, a
table of flagged payments with tabs and a risk score per row, and a panel on the right analysing the selected payment.

| Element | State after M14 |
|---|---|
| Left sidebar with navigation | Built (`components/sidebar.tsx`); a drawer below `lg` |
| Status counts in the sidebar | Built, from `cases_by_status` in `GET /v1/overview` |
| Four stat tiles | Built (M9); since M14 with the change against `previous` (ADR-052). Open cases have no previous figure and show none |
| Queue with tabs | Built: All, Declined, Review, Escalated, Closed, Approved after review (`current_decision`) |
| Risk score and band per row | Built: `score` per item, band from the thresholds in `/v1/risk/config` |
| Analysis panel beside the table | Built from `xl` (`app/cases/case-analysis.tsx`), fetched only when shown. No location (no geographic data) |

### 2. Connection graph with timeline → "Related" tab on a case
Reference: a timeline of related events on the left; a graph linking the payment to cards, devices, cookies, emails, IPs
and users; a Graph / Table switch; a time scrubber.

| Element | State after M14 |
|---|---|
| Timeline of related events | Built: case actions and the customer's earlier payments from the evidence |
| Connection graph | Built for devices (`/related`, M11), React Flow with a fixed radial layout. IP, email and card links are not served (ADR-047) |
| Graph / Table switch | Built; the table is also the accessible fallback |
| Time scrubber | **Not built**: the related-entity data has last-seen times only, and nothing asked for it yet |

### 3. Case page with network and activity → case detail
Reference: status pill and action buttons in the page header, Map / Network tabs with a device-centred graph of linked
accounts, an activity feed with a comment box on the right.

| Element | State after M14 |
|---|---|
| Actions in the header (decline, approve, escalate, assign) | Built (`app/cases/[id]/case-actions.tsx`); confirm dialogs kept |
| Status pill | Built |
| Assign to a named analyst | Built: picker from `GET /v1/analysts`; escalation rules shown in the UI (ADR-052) |
| Network tab | Built as the "Related" tab (reference 2) |
| Activity feed with comment box | Built (`activity-feed.tsx`, `comment-box.tsx`) |
| Map tab | **Not planned** (no geographic data) |

### 4. Model performance dashboard → new "Models" page
Reference: precision, recall, F1 and MAP tiles; precision over time with a threshold line and a "degradation detected"
marker; a text call-out; a list of top issues with sparklines.

| Element | State after M14 |
|---|---|
| Precision, recall, F1 tiles | Built, labelled as held-out at training time; F1 computed; PR-AUC in place of MAP |
| Metric over time | Built from the M13 snapshots (`GET /v1/models`); the partial last week is marked |
| Degradation marker | Built (ADR-051 rule) |
| Threshold line | **Not built**: the "degraded" rule is relative to the previous weeks, so a fixed line would mislead |
| Call-out text | Built from the same numbers by a fixed template, not by the LLM |
| Top issues with sparklines | **Not built**: needs a per-reason or per-cohort series the backend does not produce |
| Challenger against champion | Built from the artifacts' training metrics |
| Calibration plot | **Not built in the console**: its data is in an offline report only (MODEL_CARD, `docs/m12/reliability.svg`) |

## Clean-up done in M14
From the 2026-12-07 audit of `backend/apps/web`: three identical `error.tsx` files; two `Fact` and two stat-tile
components; three segmented-control implementations; `ApiUnreachable` and `NoAccess` copy that mentions cases on every
page; sizes outside the type scale (`text-[0.8125rem]`, `text-[1.75rem]`, `rounded-[5px]`); `dark:` classes that never
apply because no `.dark` class is set; unused `ui/badge.tsx`; screenshots in `e2e/screenshots/` that no spec produces. All done in the console; the landing page keeps two `text-[0.8125rem]` (`app/page.tsx`, `components/landing/case-visual.tsx`) and one `rounded-[5px]` (`components/landing/decision-stream.tsx`).

## Libraries
Chosen in the M14 design (2026-12-10): **Recharts** (MIT) for charts, the base of shadcn/ui's chart components, and
**React Flow** (`@xyflow/react`, MIT) for the connection graph, with a fixed layout computed in our code (case
customer in the centre, devices around it, linked customers outside), so no layout library is needed.

## Reference images
The four reference screenshots are kept locally in `docs/design-refs/` (git-ignored: they show other companies'
products and are not ours to publish). Only their structure is used.
