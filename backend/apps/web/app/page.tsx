import type { Metadata, Viewport } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { Brand } from "@/components/brand";
import { CasePanels, CaseScreen, ModelsPanels, ModelsScreen, QueuePhone, QueueScreen, Screen } from "@/components/landing/console-mock";
import { FlowDiagram } from "@/components/landing/flow-diagram";
import { geist } from "@/components/landing/fonts";
import {
  GlyphCases,
  GlyphDecisions,
  GlyphExplain,
  GlyphInvestigate,
  GlyphModels,
  GlyphReplay,
  ScoreRuleLarge,
  VERDICT,
} from "@/components/landing/motif";
import { Cite, Container, PillLink, PointList, SectionHeading } from "@/components/landing/parts";
import { Results } from "@/components/landing/results";
import { REAL_DATA, THRESHOLDS } from "@/lib/landing-facts";
import { cn } from "@/lib/utils";

import "@/components/landing/landing.css";

export const metadata: Metadata = {
  title: { absolute: "LedgerGuard: every payment decided and explained" },
  description:
    "A payment-risk engineering project on synthetic data: each payment approved, reviewed or declined in real time by versioned rules, an ML model and explicit thresholds, written in one Postgres transaction. An AI investigator drafts cited, advisory case summaries.",
};

export const viewport: Viewport = {
  themeColor: "#f5f7f6",
  colorScheme: "light",
};

const GITHUB = "https://github.com/ynitin2004/LedgerGuard";

/* ---------- header ---------------------------------------------------------- */

const NAV = [
  { href: "#product", label: "Product" },
  { href: "#how-it-works", label: "How it works" },
  { href: "#results", label: "Evidence" },
  { href: "#guarantees", label: "Guarantees" },
];

function Header() {
  return (
    <header className="sticky top-0 z-40 border-b border-lp-rule bg-lp-canvas">
      <Container className="flex h-16 items-center gap-10">
        <Link href="/" aria-label="LedgerGuard, home" className="rounded-sm text-[1.0625rem] text-lp-ink">
          <Brand />
        </Link>
        <nav aria-label="Page sections" className="hidden items-center gap-7 text-[0.9375rem] whitespace-nowrap text-lp-body lg:flex">
          {NAV.map((n) => (
            <a key={n.href} href={n.href} className="rounded-sm transition-colors duration-150 hover:text-lp-ink">
              {n.label}
            </a>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-2 sm:gap-4">
          <Link
            href="/login"
            className="rounded-sm px-2 text-[0.9375rem] whitespace-nowrap text-lp-body transition-colors duration-150 hover:text-lp-ink"
          >
            Sign in
          </Link>
          <PillLink href="/overview" size="sm">
            Open console
          </PillLink>
        </div>
      </Container>
    </header>
  );
}

/* ---------- hero ------------------------------------------------------------ */

function Hero() {
  return (
    <section aria-labelledby="hero-title" className="overflow-x-clip pt-14 sm:pt-20 lg:pt-24">
      <Container>
        <div className="grid gap-8 lg:grid-cols-12 lg:items-end lg:gap-12">
          <div className="lg:col-span-7">
            <p className="inline-flex items-center gap-2 text-sm text-lp-quiet">
              <span className="rounded-full bg-lp-ink px-2.5 py-0.5 text-xs font-medium whitespace-nowrap text-white">Synthetic data</span>
              <span className="max-sm:hidden">An engineering project, not a payment service</span>
              <span className="sm:hidden">An engineering project</span>
            </p>
            <h1
              id="hero-title"
              className="mt-6 text-[2.75rem] leading-[1.02] font-semibold tracking-[-0.045em] text-balance sm:text-[4rem] lg:text-[4.75rem]"
            >
              Every payment decided and explained.
            </h1>
          </div>
          <div className="space-y-7 lg:col-span-5 lg:pb-2">
            <p className="max-w-[34rem] text-[1.125rem] leading-7 text-pretty text-lp-body">
              LedgerGuard approves, reviews or declines each payment in milliseconds from versioned rules, an ML model
              and two explicit thresholds. An AI investigator drafts a cited summary for every flagged case. An analyst
              makes the call.
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <PillLink href="/overview">Open the console</PillLink>
              <PillLink href="#results" tone="quiet">
                See the evidence
              </PillLink>
            </div>
          </div>
        </div>

        <figure className="mt-14 sm:mt-16">
          <div className="lp-rise">
            <Screen
              width={1440}
              height={800}
              label="Case queue: cases sorted by priority with amount, merchant category, risk score, engine decision, case status and due time, and a preview of the selected case with its score against the 0.125 and 0.80 thresholds."
              className="lp-shadow overflow-hidden rounded-xl ring-1 ring-lp-ink/15 max-lg:hidden"
            >
              <QueueScreen />
            </Screen>
            <div
              className="grid items-start gap-5 md:grid-cols-[minmax(0,22rem)_minmax(0,1fr)] lg:hidden"
              role="img"
              aria-label="Case queue on a phone: each case as a two-line card with its id, engine decision, amount, category and due time; beside it the selected case's AI summary and risk score."
            >
              <div aria-hidden className="mx-auto w-full max-w-[24rem]">
                <QueuePhone />
              </div>
              <div aria-hidden className="lp-console overflow-hidden rounded-xl ring-1 ring-lp-ink/15 max-md:hidden">
                <CasePanels />
              </div>
            </div>
          </div>
          <figcaption className="mt-4 text-sm text-lp-quiet">
            The case queue. Illustration on synthetic data; thresholds, rule codes and model names are the ones the engine serves.
          </figcaption>
        </figure>
      </Container>
    </section>
  );
}

/* ---------- the score rule -------------------------------------------------- */

const OUTCOMES: { key: keyof typeof VERDICT; name: string; when: string; body: string }[] = [
  {
    key: "approve",
    name: "Approve",
    when: `below ${THRESHOLDS.review}`,
    body: "The payment goes through. No case opens, no summary is written, nobody has to look at it.",
  },
  {
    key: "review",
    name: "Review",
    when: `from ${THRESHOLDS.review}`,
    body: "The payment is held and a case opens with 24 hours to decide. The investigator drafts its summary.",
  },
  {
    key: "decline",
    name: "Decline",
    when: `from ${THRESHOLDS.decline.toFixed(2)}`,
    body: "Declined at once, and a case opens with 4 hours to check it. Hard rules decline at any score.",
  },
];

function Rule() {
  return (
    <section aria-labelledby="rule-title" className="py-20 sm:py-28">
      <Container>
        <SectionHeading
          id="rule-title"
          title="One score, two lines"
          lead="The model's probability and the weights of the soft rules add up to one combined score between 0 and 1. Two thresholds cut it into three outcomes, and the decision stores the versions that drew them."
        />
        <div className="mt-12">
          <ScoreRuleLarge />
        </div>
        <dl className="mt-10 grid gap-x-10 gap-y-8 md:grid-cols-3">
          {OUTCOMES.map((o) => (
            <div key={o.key} className="space-y-2">
              <dt className="flex items-baseline gap-2.5">
                <span aria-hidden className="size-2.5 shrink-0 translate-y-[-1px] rounded-full" style={{ background: VERDICT[o.key] }} />
                <span className="text-lg font-semibold tracking-[-0.01em]">{o.name}</span>
                <span className="font-mono text-sm text-lp-quiet">{o.when}</span>
              </dt>
              <dd className="text-[0.9375rem] leading-6 text-pretty text-lp-quiet">{o.body}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-10 font-mono text-sm text-lp-body" translate="no">
          {THRESHOLDS.policy}
        </p>
        <Cite source={THRESHOLDS.source} className="mt-1" />
      </Container>
    </section>
  );
}

/* ---------- product areas --------------------------------------------------- */

const AREAS: { title: string; body: string; glyph: ReactNode; href: string }[] = [
  {
    title: "Real-time decisions",
    body: "Each payment is scored and decided inside the request, and written with its decision, audit event and outbox event in one Postgres transaction.",
    glyph: <GlyphDecisions />,
    href: "#how-it-works",
  },
  {
    title: "Explainable rules + ML",
    body: "Nine readable rules and a logistic model add up to one score. Every decision stores the reason codes and the rule, model and threshold versions.",
    glyph: <GlyphExplain />,
    href: "#models",
  },
  {
    title: "AI investigation, advisory",
    body: "Every review and decline gets a short summary whose claims cite the case's evidence. It suggests; the database role it runs as cannot change a decision.",
    glyph: <GlyphInvestigate />,
    href: "#cases",
  },
  {
    title: "Case management",
    body: "Declines first, then reviews, each with a due time. Analysts assign, note, escalate or override, and an override is a new row: the engine's verdict stays.",
    glyph: <GlyphCases />,
    href: "#cases",
  },
  {
    title: "Model governance",
    body: "A challenger scores every live decision in shadow. Models switch and roll back without a restart, audited, and only after gates fixed in advance.",
    glyph: <GlyphModels />,
    href: "#models",
  },
  {
    title: "Reliability and replay",
    body: "Any stored decision can be replayed from its feature snapshot and versions. Events are at-least-once, and every consumer deduplicates through its inbox.",
    glyph: <GlyphReplay />,
    href: "#results",
  },
];

function Areas() {
  return (
    <section id="product" aria-labelledby="product-title" className="scroll-mt-20 border-t border-lp-rule bg-lp-paper py-20 sm:py-28">
      <Container>
        <SectionHeading
          id="product-title"
          title="Six parts, each doing one job and recording it"
          lead="The engine decides, the investigator explains, the analyst decides again when it matters, and the record makes every step checkable later."
        />
        <ul className="mt-14 grid border-t border-l border-lp-rule sm:grid-cols-2 lg:grid-cols-3">
          {AREAS.map((a) => (
            <li key={a.title} className="flex flex-col gap-5 border-r border-b border-lp-rule p-6 sm:p-8">
              <div className="rounded-lg bg-lp-canvas px-4 py-3">{a.glyph}</div>
              <div className="space-y-2">
                <h3 className="text-[1.1875rem] font-semibold tracking-[-0.02em]">{a.title}</h3>
                <p className="text-[0.9375rem] leading-6 text-pretty text-lp-quiet">{a.body}</p>
              </div>
              <a
                href={a.href}
                className="mt-auto self-start rounded-sm text-sm font-medium text-lp-teal underline decoration-lp-teal/30 underline-offset-4 transition-[text-decoration-color] duration-150 hover:decoration-lp-teal"
              >
                Read more<span className="sr-only"> about {a.title.toLowerCase()}</span>
              </a>
            </li>
          ))}
        </ul>
      </Container>
    </section>
  );
}

/* ---------- product deep dives ---------------------------------------------- */

function Feature({
  id,
  title,
  lead,
  points,
  screen,
  crop,
  caption,
  label,
  height,
}: {
  id: string;
  title: string;
  lead: string;
  points: { title: string; body: ReactNode }[];
  screen: ReactNode;
  crop: ReactNode;
  caption: string;
  label: string;
  height: number;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="scroll-mt-20 py-20 sm:py-24">
      <Container className="space-y-12">
        <div className="grid gap-10 lg:grid-cols-12 lg:gap-16">
          <SectionHeading id={`${id}-title`} title={title} lead={lead} className="lg:col-span-6" />
          <div className="lg:col-span-6 lg:pt-2">
            <PointList items={points} />
          </div>
        </div>
        <figure>
          <Screen width={1200} height={height} label={label} className="lp-shadow overflow-hidden rounded-xl ring-1 ring-lp-ink/15 max-lg:hidden">
            {screen}
          </Screen>
          <div role="img" aria-label={label} className="lp-console overflow-hidden rounded-xl ring-1 ring-lp-ink/15 lg:hidden">
            <div aria-hidden>{crop}</div>
          </div>
          <figcaption className="mt-4 text-sm text-lp-quiet">{caption}</figcaption>
        </figure>
      </Container>
    </section>
  );
}

function Features() {
  return (
    <div className="border-t border-lp-rule">
      <Feature
        id="cases"
        title="A case arrives with its evidence and a cited draft"
        lead="The investigator reads the decision, the rules that fired, the features, earlier payments, merchant statistics and the device link, then writes a summary an analyst can check claim by claim."
        points={[
          { title: "Every claim cites its evidence", body: "A citation chip jumps to the evidence item it names. A citation the case doesn't hold is rejected." },
          { title: "Marked advisory, everywhere", body: "The summary sits in its own dashed lilac frame with the model that wrote it, never styled as a decision." },
          { title: "Overrides add, never overwrite", body: "Approve or decline after review is a new decision row, audited and sent to the merchant; the original stays." },
        ]}
        height={600}
        screen={<CaseScreen />}
        crop={<CasePanels />}
        label="A declined case: short id, engine decision, case status, P1 due time and the analyst actions in the header; the AI summary marked AI advisory with citation chips; the risk score against both thresholds and the rules that fired."
        caption="The case page, Summary tab. Illustration on synthetic data; the rule descriptions are the engine's own."
      />
      <Feature
        id="models"
        title="Rules and models you can read"
        lead="What the engine serves is data, not code paths: a rule set, a threshold file and a model, each with a version. The console shows what is live and what scores beside it."
        points={[
          {
            title: "Versioned on every decision",
            body: (
              <>
                Each decision stores{" "}
                <span translate="no" className="font-mono text-[0.8125rem] text-lp-ink">
                  {THRESHOLDS.policy}
                </span>
                .
              </>
            ),
          },
          { title: "Thresholds from a search, not a guess", body: "Review from 0.125 and decline from 0.80, chosen under a cap of 2% of legitimate payments flagged." },
          { title: "A challenger has to pass gates", body: "LightGBM scores in shadow. It passed the fraud gate on a second rule but failed the latency gate, so it stays in shadow." },
        ]}
        height={640}
        screen={<ModelsScreen />}
        crop={<ModelsPanels />}
        label="The Models page: the policy version in service, lr-v2 training-time PR-AUC 0.8658 with device features and 0.6713 without, registered models lr-v2 active, lgbm-v3 shadow and lr-v1 inactive, and the score-to-decision scale with review from 0.125 and decline from 0.80."
        caption="The Models page. Illustration; model names, roles and thresholds as served."
      />
    </div>
  );
}

/* ---------- synthetic vs real ----------------------------------------------- */

function RealData() {
  const pos = (v: number) => `${v * 100}%`;
  return (
    <section id="real-data" aria-labelledby="real-title" className="scroll-mt-20 border-t border-lp-rule bg-lp-paper py-20 sm:py-28">
      <Container className="grid gap-12 lg:grid-cols-12 lg:gap-16">
        <div className="space-y-5 lg:col-span-5">
          <SectionHeading
            id="real-title"
            title="Synthetic data, and one real-data check"
            lead="Every payment, customer and case on this site is generated. The generator was written alongside the features, so the model scores well on it. That says little about real fraud, so the method was run once on real payments."
          />
          <p className="text-[0.9375rem] leading-6 text-pretty text-lp-body">
            On the public IEEE-CIS dataset ({REAL_DATA.rows}), the platform&apos;s features reach a PR-AUC of about 0.10.
            The dataset&apos;s own columns reach 0.55. The features carry little of the real signal, and the
            synthetic-trained models don&apos;t transfer. No result on this page is a claim about real-world fraud
            performance.
          </p>
        </div>
        <figure className="lg:col-span-7 lg:pt-3">
          <figcaption className="mb-6 text-sm font-medium">PR-AUC, 0 to 1 (higher is better)</figcaption>
          <ul className="space-y-7">
            {REAL_DATA.bars.map((b) => (
              <li key={b.id} className="space-y-2">
                <p className="flex items-baseline justify-between gap-4">
                  <span className="text-[0.9375rem] font-medium">{b.label}</span>
                  <span className="font-mono text-xl font-medium tabular-nums">{b.shown}</span>
                </p>
                <div aria-hidden className="relative h-3 rounded-sm bg-lp-mat">
                  <span
                    className={cn("absolute inset-y-0 left-0 rounded-sm", b.id === "platform" ? "bg-[#c8323a]" : "bg-lp-ink")}
                    style={{ width: pos(b.value) }}
                  />
                  <span className="absolute -inset-y-2 w-[2px] bg-[#b07614]" style={{ left: pos(REAL_DATA.chance) }} />
                </div>
                <p className="text-sm text-lp-quiet">{b.note}</p>
              </li>
            ))}
          </ul>
          <p className="mt-6 text-sm text-lp-quiet">
            The amber line marks chance, a PR-AUC of about {REAL_DATA.chance} on this test set.
          </p>
          <Cite source={REAL_DATA.source} className="mt-1" />
        </figure>
      </Container>
    </section>
  );
}

/* ---------- guarantees ------------------------------------------------------ */

const GUARANTEES: { name: string; body: string; ref: string }[] = [
  { name: "Deterministic decisions", body: "The same features and versions always give the same decision. No LLM and no vector search on the payment path.", ref: "ADR-020" },
  { name: "One atomic write", body: "Payment, decision, audit event and outbox event commit in one Postgres transaction, or none do.", ref: "DATA_MODEL" },
  { name: "Idempotent by key", body: "A retried request with the same idempotency key gets the stored response, settled by a primary key.", ref: "ADR-018" },
  { name: "Exactly-once effects", body: "Each consumer records the event in its inbox in the same transaction as its side effect.", ref: "ADR-032" },
  { name: "Tenant isolation", body: "Role and tenant come from admin-only token metadata. Another tenant's case answers 404.", ref: "ADR-038" },
  { name: "Capped AI spend", body: "Every model call reserves its worst-case cost against a $2.00 all-time and $0.25 daily cap.", ref: "ADR-035, ADR-036" },
];

function Guarantees() {
  return (
    <section id="guarantees" aria-labelledby="guarantees-title" className="scroll-mt-20 border-t border-lp-rule py-20 sm:py-28">
      <Container>
        <SectionHeading
          id="guarantees-title"
          title="Guarantees, written down"
          lead="Each one is a decision record in the repository, enforced in code, database grants or tests."
        />
        <dl className="mt-12 grid gap-x-10 sm:grid-cols-2 lg:grid-cols-3">
          {GUARANTEES.map((g) => (
            <div key={g.name} className="space-y-2 border-t border-lp-rule py-6">
              <dt className="font-medium tracking-[-0.01em]">{g.name}</dt>
              <dd className="text-[0.9375rem] leading-6 text-pretty text-lp-quiet">{g.body}</dd>
              <dd translate="no" className="font-mono text-xs text-lp-quiet">
                {g.ref}
              </dd>
            </div>
          ))}
        </dl>
      </Container>
    </section>
  );
}

/* ---------- closing CTA + footer ------------------------------------------- */

function Closing() {
  return (
    <section aria-labelledby="cta-title" className="pb-20 sm:pb-28">
      <Container>
        <div className="grid gap-10 rounded-2xl bg-lp-night px-6 py-12 text-white sm:px-12 sm:py-16 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-end">
          <div className="max-w-2xl space-y-5">
            <h2 id="cta-title" className="text-[2.25rem] leading-[1.05] font-semibold tracking-[-0.04em] text-balance sm:text-[3.25rem]">
              Open a case and see why it was decided.
            </h2>
            <p className="max-w-[52ch] text-[1.0625rem] leading-7 text-pretty text-white/70">
              Sign in with an analyst account to work the queue, follow the summary&apos;s citations to the evidence and see
              the rules the engine serves right now.
            </p>
          </div>
          <div className="flex flex-wrap gap-3">
            <PillLink href="/overview" tone="light">
              Open the console
            </PillLink>
            <PillLink href="/login" tone="outline">
              Sign in
            </PillLink>
          </div>
        </div>
      </Container>
    </section>
  );
}

const FOOTER: { title: string; links: { href: string; label: string; console?: boolean; external?: boolean }[] }[] = [
  {
    title: "Console",
    links: [
      { href: "/overview", label: "Overview", console: true },
      { href: "/cases", label: "Case queue", console: true },
      { href: "/models", label: "Models", console: true },
      { href: "/rules", label: "Rules", console: true },
      { href: "/login", label: "Sign in" },
    ],
  },
  {
    title: "Product",
    links: [
      { href: "#product", label: "Product areas" },
      { href: "#cases", label: "Cases and AI summaries" },
      { href: "#models", label: "Rules and models" },
      { href: "#how-it-works", label: "How a payment flows" },
    ],
  },
  {
    title: "Evidence",
    links: [
      { href: "#results", label: "Measured results" },
      { href: "#real-data", label: "Real-data check" },
      { href: "#guarantees", label: "Guarantees" },
    ],
  },
  {
    title: "Project",
    links: [{ href: GITHUB, label: "Source on GitHub", external: true }],
  },
];

function Footer() {
  return (
    <footer className="border-t border-lp-rule bg-lp-paper">
      <Container className="grid grid-cols-2 gap-x-6 gap-y-10 py-14 md:grid-cols-[minmax(0,1.4fr)_repeat(4,minmax(0,1fr))]">
        <div className="col-span-2 space-y-4 md:col-span-1">
          <Brand className="text-[1.0625rem] text-lp-ink" />
          <p className="max-w-[34ch] text-sm leading-6 text-lp-quiet">
            An engineering project running on synthetic data. Every payment, customer and case here is generated; this is
            not a payment service.
          </p>
        </div>
        {FOOTER.map((col) => (
          <nav key={col.title} aria-label={col.title} className="space-y-4">
            <h2 className="text-sm font-medium text-lp-ink">{col.title}</h2>
            <ul className="space-y-2.5 text-[0.9375rem]">
              {col.links.map((l) => (
                <li key={l.label}>
                  {l.href.startsWith("#") || l.external ? (
                    <a href={l.href} className="text-lp-quiet transition-colors duration-150 hover:text-lp-ink">
                      {l.label}
                    </a>
                  ) : (
                    <Link
                      href={l.href}
                      prefetch={l.console ? false : undefined}
                      className="text-lp-quiet transition-colors duration-150 hover:text-lp-ink"
                    >
                      {l.label}
                    </Link>
                  )}
                </li>
              ))}
            </ul>
          </nav>
        ))}
      </Container>
      <div className="border-t border-lp-rule">
        <Container className="flex flex-col gap-2 py-6 text-sm text-lp-quiet sm:flex-row sm:items-center sm:justify-between">
          <p>LedgerGuard, 2026. Synthetic data only.</p>
          <p>Figures quote the repository&apos;s benchmark, model card and cost ledger.</p>
        </Container>
      </div>
    </footer>
  );
}

/* ---------- page ------------------------------------------------------------ */

export default function LandingPage() {
  return (
    <div className={cn("landing", geist.variable)}>
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-lp-paper px-3 py-2 text-lp-ink focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <Header />
      <main id="main">
        <Hero />
        <Rule />
        <Areas />
        <Features />
        <section id="how-it-works" aria-labelledby="flow-title" className="scroll-mt-20 border-t border-lp-rule py-20 sm:py-28">
          <Container className="space-y-12">
            <SectionHeading
              id="flow-title"
              title="How one payment flows"
              lead="The request ends at the commit. Everything after it runs from events, so a slow webhook or a model call can never hold up a decision."
            />
            <FlowDiagram />
          </Container>
        </section>
        <Results />
        <RealData />
        <Guarantees />
        <Closing />
      </main>
      <Footer />
    </div>
  );
}
