# LedgerGuard: console redesign brief (Figma)

## Product
LedgerGuard is a payment-fraud platform (portfolio project, simulated data). Each card payment is **approved**, sent
to **review** or **declined** within milliseconds by rules plus an ML score. Risky payments open a **case**; an AI
writes a short summary citing the evidence; a human **analyst** works the case and decides. The AI is advisory only.

## Users
- **Analyst:** clears the case queue fast and correctly; sees only their company's (tenant's) cases.
- **Admin:** all tenants, models, rules, AI spend; assigns escalated cases.
- **Visitor** (recruiter, engineer): public landing page, must understand the project in 1–2 minutes.

Queue and case pages matter most. Dense is fine (think Linear, Stripe Radar), but it must scan fast.

## Screens (1440 px; also 834 and 390 px for queue, case, overview)
1. **Landing:** hero, how it works, honest measured results: ~13 ms median decision at 200 req/s; 1,890,036
   decisions replayed with 0 mismatches; 99.7 % of AI citations valid; PR-AUC 0.10 on real data vs 0.97 synthetic
   (say it plainly). Buttons: Sign in, GitHub, Evidence.
2. **Login:** email + password; wrong password, no access, service down.
3. **Overview:** window 1–168 h (default 24). Approve/review/decline counts with change vs previous window; decisions
   per hour chart; top reason codes; cases by status; analyst actions; admin: AI spend vs budget ($0.39 of $2).
4. **Case queue:** tabs All · Declined · Review · Escalated · Closed · Approved after review; filters status,
   priority, dates. Row: case ID, amount + currency, merchant + category, customer, payment time, risk score with
   band, decision, status, priority, due time (overdue stands out), assignee. Status counts in the sidebar. Preview
   panel on the right (score, reasons, start of AI summary, actions). One tenant has 440,000 cases: paging, no page
   numbers.
5. **Case detail:**
   - Header: amount (largest text), merchant, status, decision, due time, assignee; actions Approve, Decline,
     Escalate, Assign (analyst picker), Note; approve/decline confirm.
   - Risk: score 0–1 with cut-offs 0.125 and 0.80 marked; reasons that fired with descriptions; versions in small
     mono.
   - AI summary: claims with citation chips linking to evidence; visibly advisory; states writing, failed, none.
   - Evidence: payment, recent history, velocity, device link (customers and payments on the device).
   - Related: graph of customer → devices → other customers (edges: payments, failed, last seen), Table toggle,
     "truncated" when cut.
   - Activity feed with comment box.
6. **Models:** active, shadow and inactive models; precision, recall, F1, PR-AUC tiles (labelled as training
   numbers); weekly metrics over time with "degraded" markers and a partial last week; text call-out; active vs
   challenger.
7. **Rules:** read-only rules, thresholds and model in force.

## Vocabulary
- Decisions: Approve · Review · Decline; "Approved after review" = analyst override.
- Statuses: Open → Summarizing → Summarized / Needs review → Escalated → Closed (closed: notes only).
- Escalated: only admin assigns; only assignee or admin approves/declines.
- Score bands: < 0.125 low · 0.125–0.80 review · ≥ 0.80 decline.
- Reasons: VELOCITY_5M, VELOCITY_1H, AMOUNT_ZSCORE, NEW_MERCHANT, CATEGORY_SHIFT, REPEAT_FAIL_24H, HIGH_AMOUNT_ABS,
  SHARED_DEVICE, DEVICE_FAIL_BURST (show the plain description too).
- Money: amount + currency, right-aligned, tabular figures. IDs: mono, truncated, copyable. Times: relative, exact on
  hover.

## States for every screen
Loading (skeletons) · empty · error · API down · no access · not found · action refused (with reason) · long text ·
huge counts.

## Fixed
1. AI content always marked advisory, never styled as a decision.
2. No invented data: no map, fake trends or "AI confidence".
3. WCAG AA; decisions never by colour alone; keyboard-driven queue; visible focus.
4. Phone: queue becomes a list, preview opens full page.
5. Buildable with Next.js, Tailwind, shadcn/ui, Recharts, React Flow.

## Open
Theme (today dark, cyan accent, IBM Plex, green/amber/red decisions, lilac for AI: keep or replace; light welcome),
navigation, density, icons, charts, motion, landing concept.

## Deliverables
1. Design system: colours, type, spacing, components (button, input, tabs, table row, status pill, decision badge,
   score meter, stat tile, citation chip, evidence card, activity item, dialog, toast, empty/error).
2. All screens at 1440; queue, case, overview at 834 and 390.
3. Prototype: queue → case → summary → Related → Decline → back.
4. Interaction notes (hover, shortcuts, transitions).
