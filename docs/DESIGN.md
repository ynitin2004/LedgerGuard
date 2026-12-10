# Console design direction

> **Status: M14 in progress (backend done 2026-12-10, ADR-052; the frontend follows).** The console as built in M9 is described in [ARCHITECTURE.md](ARCHITECTURE.md) and
> [M9_WALKTHROUGH.md](M9_WALKTHROUGH.md). The working standards for frontend code are in `backend/apps/web/CLAUDE.md`.
> This file records the direction the user set on 2026-12-07 from four reference designs.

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

| Element | Today | Needs |
|---|---|---|
| Left sidebar with navigation | Top bar (`components/app-header.tsx`, `main-nav.tsx`) | UI only. Collapses to a drawer below `lg` |
| Status counts in the sidebar | — | UI only: `cases_by_status` from `GET /v1/overview` |
| Four stat tiles | Built (`KpiStrip`): payments decided, decline rate, review rate, open cases | — |
| Change against the previous period | — | Backend: a previous-window figure in `/v1/overview` (open cases are not windowed today) |
| Queue with tabs (All, Declined, Review, Escalated, Closed) | Two rows of filter links | UI only for status and priority. A "final decision" filter needs the list endpoint to return and filter on the current decision |
| Risk score and band per row | Decision badge only | Backend: the score in the list payload. The band comes from the thresholds in `/v1/risk/config` |
| Analysis panel beside the table | Separate case page | UI only for score bar, amount, merchant, rule hits and notes (all in `GET /v1/investigations/{id}`). Customer and payment time need to be added to the evidence. Device and location need M11 |

### 2. Connection graph with timeline → "Related" tab on a case
Reference: a timeline of related events on the left; a graph linking the payment to cards, devices, cookies, emails, IPs
and users; a Graph / Table switch; a time scrubber.

| Element | Today | Needs |
|---|---|---|
| Timeline of related events | Case actions only (`case-timeline.tsx`) | UI only to merge in the customer's earlier payments (already in the evidence) |
| Connection graph | — | **M11**: device, IP, email and card-fingerprint entities and a tenant-scoped related-entities endpoint. A graph library (none is installed) |
| Graph / Table switch | — | UI only once the data exists (add shadcn/ui `tabs` when this is built). The table is also the accessible fallback |
| Time scrubber | — | After the graph; only if the related-entity data carries first-seen and last-seen times |

### 3. Case page with network and activity → case detail
Reference: status pill and action buttons in the page header, Map / Network tabs with a device-centred graph of linked
accounts, an activity feed with a comment box on the right.

| Element | Today | Needs |
|---|---|---|
| Actions in the header (decline as fraud, approve as not fraud, escalate, assign) | In the right rail (`action-panel.tsx`) | UI only. Confirm dialogs stay |
| Status pill | Dot and label | UI only |
| Assign to a named analyst | "Assign to me" only | Backend: a list of analysts in the tenant, and validation of the assignee |
| Network tab | — | Same data and library as reference 2 |
| Activity feed with comment box | Split between the history rail and the note field | UI only |
| Map tab | — | Not planned |

### 4. Model performance dashboard → new "Models" page
Reference: precision, recall, F1 and MAP tiles; precision over time with a threshold line and a "degradation detected"
marker; a text call-out; a list of top issues with sparklines.

| Element | Today | Needs |
|---|---|---|
| Precision, recall, F1 tiles | Precision, recall, false-positive rate and PR-AUC in a table on the Rules page; F1 is not shown | UI only (F1 is computed from precision and recall). They are training-time values and must be labelled as such. PR-AUC takes the place of MAP |
| Metric over time | — | **M13**: metrics computed from labels as they arrive. Without outcomes there is nothing true to plot |
| Threshold line, degradation marker | — | After the series exists; the rule for "degraded" is fixed in M12 |
| Call-out text | — | Generated from the same numbers by a template, not by the LLM |
| Top issues with sparklines | Top reason codes (counts) | Backend: a per-reason series; cohort metrics from M12 |
| Calibration plot, challenger against champion | — | M12 |

## What can be built before M11
Sidebar shell with status counts, queue tabs, the analysis panel beside the queue (with the fields that exist), header
actions and status pill, merged activity feed, model tiles on a Models page. Everything else in the tables above waits
for the milestone named.

## Known clean-up to do in the same pass
From the 2026-12-07 audit of `backend/apps/web`: three identical `error.tsx` files; two `Fact` and two stat-tile
components; three segmented-control implementations; `ApiUnreachable` and `NoAccess` copy that mentions cases on every
page; sizes outside the type scale (`text-[0.8125rem]`, `text-[1.75rem]`, `rounded-[5px]`); `dark:` classes that never
apply because no `.dark` class is set; unused `ui/badge.tsx`; screenshots in `e2e/screenshots/` that no spec produces.

## Libraries
Chosen in the M14 design (2026-12-10): **Recharts** (MIT) for charts, the base of shadcn/ui's chart components, and
**React Flow** (`@xyflow/react`, MIT) for the connection graph, with a fixed layout computed in our code (case
customer in the centre, devices around it, linked customers outside), so no layout library is needed.

## Reference images
The four reference screenshots are kept locally in `docs/design-refs/` (git-ignored: they show other companies'
products and are not ours to publish). Only their structure is used.
