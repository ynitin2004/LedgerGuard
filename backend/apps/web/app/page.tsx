import type { Metadata, Viewport } from "next";
import Image from "next/image";
import Link from "next/link";
import {
  Activity,
  ChartColumn,
  FileCheck2,
  History,
  Inbox,
  Link2,
  ListChecks,
  Lock,
  Repeat,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  Tag,
  Users,
} from "lucide-react";
import type { ReactNode } from "react";

import { Brand } from "@/components/brand";
import { AtomicWrite } from "@/components/landing/atomic-write";
import { CaseStory, type StoryStep } from "@/components/landing/case-story";
import { CaseVisual } from "@/components/landing/case-visual";
import { DecisionStream } from "@/components/landing/decision-stream";
import { FlowDiagram } from "@/components/landing/flow-diagram";
import { geist } from "@/components/landing/fonts";
import { HeroHeadline, StackMarquee, Tracks } from "@/components/landing/hero-parts";
import { HoverTilt } from "@/components/landing/hover-tilt";
import { InView } from "@/components/landing/in-view";
import { Container, FeatureList, PillLink, ProductShot, SectionHeading } from "@/components/landing/parts";
import { Results } from "@/components/landing/results";
import { cn } from "@/lib/utils";

import "@/components/landing/landing.css";

export const metadata: Metadata = {
  title: { absolute: "LedgerGuard: every payment decided and explained" },
  description:
    "A payment-risk engineering project on synthetic data: each payment approved, reviewed or declined in real time by versioned rules, an ML model and explicit thresholds, written in one Postgres transaction. An AI investigator drafts cited, advisory case summaries.",
};

export const viewport: Viewport = {
  themeColor: "#f3f6f7",
  colorScheme: "light",
};

const GITHUB = "https://github.com/ynitin2004/LedgerGuard";

const STACK = ["PostgreSQL", "Redpanda", "FastAPI", "Next.js", "scikit-learn", "OpenTelemetry"];

/* ---------- header ---------------------------------------------------------- */

const NAV = [
  { href: "#platform", label: "Platform" },
  { href: "#how-it-works", label: "How it works" },
  { href: "#results", label: "Results" },
];

function Header() {
  return (
    <header className="sticky top-0 z-40 border-b border-lp-rule/70 bg-lp-canvas/85 backdrop-blur-md">
      <Container className="flex h-16 items-center gap-10">
        <Link href="/" aria-label="LedgerGuard, home" className="rounded-sm text-[1.0625rem]">
          <Brand />
        </Link>
        <nav aria-label="Page sections" className="hidden items-center gap-7 text-[0.9375rem] text-lp-body md:flex">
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
    <section aria-labelledby="hero-title" className="lp-hero-wash relative overflow-x-clip">
      {/* The background motif: ruled tracks with packets in the colours of the three verdicts. */}
      <Tracks className="pointer-events-none absolute bottom-24 left-0 max-lg:hidden" />
      <Container className="relative grid gap-14 pt-14 pb-16 sm:pt-20 lg:grid-cols-[minmax(0,33rem)_minmax(0,1fr)] lg:gap-12 lg:pt-24 lg:pb-40">
        <div className="relative z-10">
          <p className="inline-flex items-center gap-2 rounded-full bg-lp-paper/80 py-1 pr-3.5 pl-1.5 text-sm text-lp-body ring-1 ring-lp-rule">
            <span className="rounded-full bg-lp-mat px-2 py-0.5 text-xs font-medium whitespace-nowrap text-lp-ink">
              Synthetic data
            </span>
            <span className="max-sm:hidden">An engineering project, not a payment service</span>
            <span className="sm:hidden">An engineering project</span>
          </p>
          <HeroHeadline
            id="hero-title"
            className="mt-7 text-[2.875rem] leading-[1.02] font-semibold tracking-[-0.045em] text-balance sm:text-[4rem] lg:text-[4.5rem]"
          />
          <p className="mt-7 max-w-[34rem] text-[1.125rem] leading-[1.75rem] text-pretty text-lp-body">
            LedgerGuard approves, reviews or declines each payment in milliseconds, from versioned rules, an ML
            model and explicit thresholds. An AI investigator drafts a cited summary for every flagged case, and
            an analyst makes the call.
          </p>
          <div className="mt-9 flex flex-wrap items-center gap-x-6 gap-y-4">
            <PillLink href="/overview">Open the console</PillLink>
            <a
              href="#how-it-works"
              className="rounded-sm text-[0.9375rem] font-medium text-lp-ink underline decoration-lp-ghost/60 underline-offset-[6px] transition-[text-decoration-color] duration-150 hover:decoration-lp-ink"
            >
              See how a payment flows
            </a>
          </div>
        </div>

        {/* The engine at work, in the console's dark frame, bleeding off the right edge. */}
        <div className="relative lg:min-h-[36rem]">
          <DecisionStream className="lp-rise w-full lg:absolute lg:top-0 lg:left-0 lg:w-[52rem]" />
        </div>
      </Container>

      {/* Built on: the real stack, as plain wordmarks, on a slow loop. */}
      <div className="relative border-t border-lp-rule/80">
        <Container className="flex flex-col gap-4 py-7 sm:flex-row sm:items-center sm:gap-10">
          <p className="shrink-0 text-sm text-lp-quiet">Built on</p>
          <StackMarquee items={STACK} />
        </Container>
      </div>
    </section>
  );
}

/* ---------- platform bento -------------------------------------------------- */

function BentoCard({
  title,
  body,
  href,
  dark = false,
  className,
  children,
}: {
  title: string;
  body: string;
  href: string;
  dark?: boolean;
  className?: string;
  children: ReactNode;
}) {
  return (
    <article
      className={cn(
        "lp-reveal relative flex flex-col overflow-hidden rounded-2xl",
        dark ? "bg-lp-night text-white" : "bg-lp-paper ring-1 ring-lp-rule",
        className,
      )}
    >
      <div className="space-y-2.5 p-7 sm:p-9">
        <h3 className="text-[1.5rem] leading-8 font-semibold tracking-[-0.03em]">{title}</h3>
        <p className={cn("max-w-[42ch] text-[0.9375rem] leading-6 text-pretty", dark ? "text-white/65" : "text-lp-quiet")}>
          {body}
        </p>
        <a
          href={href}
          className={cn(
            "inline-block pt-2 text-sm font-medium underline underline-offset-4 transition-[text-decoration-color] duration-150",
            dark ? "decoration-white/30 hover:decoration-white" : "decoration-lp-ghost/50 hover:decoration-lp-ink",
          )}
        >
          Learn more
          <span className="sr-only"> about {title.toLowerCase()}</span>
        </a>
      </div>
      <div className="relative mt-auto">{children}</div>
    </article>
  );
}

function Platform() {
  return (
    <section id="platform" aria-labelledby="platform-title" className="scroll-mt-16 py-24 sm:py-32">
      <Container>
        <SectionHeading
          id="platform-title"
          align="center"
          title="One system, from payment to verdict"
          lead="The engine decides, the investigator explains, the analyst decides again when it matters. Each part does one job and records what it did."
        />
        <div className="mt-14 grid gap-4 lg:grid-cols-12">
          <BentoCard
            className="lg:col-span-7"
            title="Real-time decisions"
            body="Rules, a logistic model and explicit thresholds score every payment. The verdict, its reasons and the versions that made it are written with the payment."
            href="#rules"
          >
            <div className="pl-7 sm:pl-9">
              <Image
                src="/landing/crop-thresholds.png"
                alt="The score-to-decision scale: soft rules add weight to the model score, review starts at 0.30 and decline at 0.80."
                width={1232}
                height={420}
                sizes="(min-width: 1024px) 860px, 130vw"
                className="lp-frame block h-auto w-[130%] max-w-none rounded-tl-xl sm:w-[115%] lg:w-[54rem]"
              />
            </div>
          </BentoCard>
          <BentoCard
            dark
            className="lg:col-span-5"
            title="AI investigator, advisory only"
            body="Every review and decline gets a summary whose claims cite the evidence. It suggests; it can’t change a decision."
            href="#cases"
          >
            <div className="pl-7 sm:pl-9">
              <Image
                src="/landing/crop-summary.png"
                alt="An AI summary naming the rules that drove a decline, with its confidence and a suggested action, marked advisory only."
                width={824}
                height={268}
                sizes="(min-width: 1024px) 800px, 130vw"
                className="block h-auto w-[130%] max-w-none rounded-tl-xl border-t border-l border-white/12 sm:w-[110%] lg:w-[50rem]"
              />
            </div>
          </BentoCard>
          <BentoCard
            className="lg:col-span-12 lg:grid lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]"
            title="An analyst console that keeps the record"
            body="Declines arrive first, then reviews, oldest first. Analysts assign, note, escalate or override, and every action lands in the audit trail; the original decision stays on record."
            href="#overview"
          >
            <div className="max-lg:pl-7 sm:max-lg:pl-9 lg:pt-9">
              <Image
                src="/landing/console-queue.png"
                alt="The case queue: priority, transaction, amount, merchant, the engine’s decision, case status, the advisory AI summary, assignee and age."
                width={1280}
                height={800}
                sizes="(min-width: 1024px) 860px, 140vw"
                className="lp-frame block h-auto w-[140%] max-w-none rounded-tl-xl lg:-mb-40 lg:w-full"
              />
            </div>
          </BentoCard>
        </div>
      </Container>
    </section>
  );
}

/* ---------- pinned case story ----------------------------------------------- */

const STORY: StoryStep[] = [
  {
    name: "Score",
    title: "Rules and the model read the same features",
    body: "The model scores the payment 0.46. Two soft rules fire and add their weights: 0.46 + 0.20 + 0.20 = 0.86. A hard rule would decline outright.",
  },
  {
    name: "Explain",
    title: "The verdict carries its reasons",
    body: "0.86 is past the decline threshold of 0.80. The decision is stored with its reason codes, the feature snapshot and the versions that produced it.",
  },
  {
    name: "Investigate",
    title: "The investigator drafts a cited summary",
    body: "Every claim points at evidence in the case. The summary suggests a next step; the app role has no way to change the decision.",
  },
  {
    name: "Decide",
    title: "An analyst makes the call",
    body: "Here the analyst approves after the customer confirms the purchase. The override is a new decision row, and the engine’s decline stays on record.",
  },
];

function Story() {
  return (
    <section id="story" aria-labelledby="story-title" className="scroll-mt-16 pb-24 sm:pb-32">
      <Container>
        <SectionHeading
          id="story-title"
          title="Follow one flagged payment"
          lead="From the first signal to the analyst’s call, with the same rules, thresholds and records the console shows. The payment is synthetic."
        />
        <div className="mt-12 lg:mt-4">
          <CaseStory
            steps={STORY}
            visual={<CaseVisual />}
            stepVisuals={STORY.map((s, i) => (
              <CaseVisual key={s.name} only={i} />
            ))}
          />
        </div>
      </Container>
    </section>
  );
}

/* ---------- alternating feature sections ------------------------------------ */

function Feature({
  id,
  title,
  lead,
  items,
  shot,
  flip = false,
}: {
  id: string;
  title: string;
  lead: string;
  items: { icon: ReactNode; title: string; body: ReactNode }[];
  shot: ReactNode;
  flip?: boolean;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="scroll-mt-16 py-16 sm:py-20">
      <Container className="grid items-center gap-12 lg:grid-cols-12 lg:gap-16">
        <div className={cn("space-y-8 lg:col-span-5", flip && "lg:order-2")}>
          <SectionHeading id={`${id}-title`} title={title} lead={lead} />
          <FeatureList items={items} />
        </div>
        <div className={cn("lg:col-span-7", flip && "lg:order-1")}>{shot}</div>
      </Container>
    </section>
  );
}

/**
 * A tinted mat with the screen set into it, cropped by the mat's right and bottom edges. The
 * screens start tilted back and flatten as they arrive (.lp-tilt), and lean toward a fine
 * pointer (HoverTilt). Tints: lilac for the advisory AI, amber for review, teal for health.
 */
function Mat({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <HoverTilt className={cn("relative overflow-hidden rounded-2xl ring-1 ring-lp-rule", className)}>
      <InView className="lp-hover-target absolute inset-0">{children}</InView>
    </HoverTilt>
  );
}

function Features() {
  return (
    <>
      <Feature
        id="cases"
        title="Cases arrive with the evidence already gathered"
        lead="The investigator reads the decision, its rule hits and features, prior payments and merchant statistics, and writes a short summary an analyst can check line by line."
        items={[
          {
            icon: <Link2 />,
            title: "Every claim cites its evidence",
            body: "Citations jump to the evidence item on the same page: scores, rules that fired, history.",
          },
          {
            icon: <ShieldCheck />,
            title: "Advisory by design",
            body: "The app role has no UPDATE on decisions, so the AI cannot change a verdict even by mistake.",
          },
          {
            icon: <History />,
            title: "Overrides add, never overwrite",
            body: "An analyst’s approve or decline is a new decision row. The engine’s original stays on record.",
          },
        ]}
        shot={
          <Mat className="aspect-[16/12] bg-[#efecfb] sm:aspect-[16/11]">
            <ProductShot
              src="/landing/console-case.png"
              alt="A declined case: the amount and the engine’s decision, the AI summary with confidence and suggested action, the rules it cites, the evidence below, and the analyst action panel."
              width={1280}
              height={800}
              sizes="(min-width: 1024px) 900px, 150vw"
              className="lp-tilt absolute top-8 left-8 w-[150%] max-w-none sm:top-10 sm:left-10 sm:w-[125%]"
            />
          </Mat>
        }
      />
      <Feature
        id="rules"
        flip
        title="Rules and models you can read"
        lead="What the engine serves is data, not code paths: a rule set, a threshold file and a model, each with a version. The console shows exactly what is live."
        items={[
          {
            icon: <Tag />,
            title: "Versioned on every decision",
            body: (
              <>
                Each decision stores{" "}
                <span translate="no" className="font-mono text-[0.8125rem] text-lp-ink">rules@1.0+model@v1+thresholds@1.0</span>.
              </>
            ),
          },
          {
            icon: <SlidersHorizontal />,
            title: "Explicit thresholds",
            body: "Review from a combined score of 0.30, decline from 0.80. Soft rules add weight; hard rules decline.",
          },
          {
            icon: <RotateCcw />,
            title: "Replayable",
            body: "A script replays every stored decision from its feature snapshot and fails on any mismatch.",
          },
        ]}
        shot={
          <Mat className="aspect-[16/12] bg-[#f8efdc] sm:aspect-[16/11]">
            <ProductShot
              src="/landing/console-rules.png"
              alt="Rules and models: the policy version in service, the score-to-decision scale with review at 0.30 and decline at 0.80, and the rule table with conditions and weights."
              width={1280}
              height={800}
              sizes="(min-width: 1024px) 900px, 150vw"
              className="lp-tilt absolute top-8 left-8 w-[150%] max-w-none sm:top-10 sm:left-10 sm:w-[125%]"
            />
          </Mat>
        }
      />
      <Feature
        id="overview"
        title="The engine and the system, on one page"
        lead="The overview shows what the engine decided and what waits for an analyst, next to live health from Prometheus."
        items={[
          {
            icon: <ChartColumn />,
            title: "Decisions per hour",
            body: "Approved, review and declined, stacked by hour, with the reason codes behind them.",
          },
          {
            icon: <Activity />,
            title: "Live latency, the full tail",
            body: "Hot-path latency as p50, p93, p97 and p99 against the 100 ms p99 target.",
          },
          {
            icon: <Inbox />,
            title: "Backlog and consumer lag",
            body: "Cases by status, outbox backlog and lag per consumer group, so a stuck pipeline shows.",
          },
        ]}
        shot={
          <Mat className="aspect-[16/12] bg-[#e2eff0] sm:aspect-[16/11]">
            <ProductShot
              src="/landing/crop-health.png"
              alt="The system health panel: throughput, hot-path latency, outbox backlog and lag per consumer group, live from Prometheus."
              width={1232}
              height={294}
              sizes="(min-width: 1024px) 1000px, 200vw"
              className="lp-tilt absolute top-8 left-8 w-[190%] max-w-none sm:top-10 sm:left-10 sm:w-[150%]"
            />
            <ProductShot
              src="/landing/crop-latency.png"
              alt="Hot-path latency over the last five minutes as p50, p93, p97 and p99, on a scale to the 100 ms p99 target."
              width={457}
              height={244}
              sizes="(min-width: 1024px) 520px, 90vw"
              className="lp-tilt absolute right-5 bottom-5 w-[82%] ring-1 ring-white/10 sm:right-8 sm:bottom-8 sm:w-[72%]"
            />
          </Mat>
        }
      />
    </>
  );
}

/* ---------- principles ------------------------------------------------------ */

const PRINCIPLES: { icon: ReactNode; name: string; body: string; ref: string }[] = [
  {
    icon: <ListChecks />,
    name: "Deterministic decisions",
    body: "The same features and versions always give the same decision. No LLM and no vector search on the payment path.",
    ref: "ADR-020",
  },
  {
    icon: <Lock />,
    name: "One atomic write",
    body: "Payment, decision, audit event and outbox event commit in one Postgres transaction.",
    ref: "DATA_MODEL",
  },
  {
    icon: <Repeat />,
    name: "Idempotent by key",
    body: "A retried request with the same idempotency key gets the stored response, settled by a primary key.",
    ref: "ADR-018",
  },
  {
    icon: <FileCheck2 />,
    name: "Exactly-once effects",
    body: "Each consumer records the event in its inbox in the same transaction as its side effect.",
    ref: "ADR-032",
  },
  {
    icon: <Users />,
    name: "Tenant isolation",
    body: "Role and tenant come from admin-only token metadata; another tenant’s case is a 404.",
    ref: "ADR-038",
  },
  {
    icon: <ShieldCheck />,
    name: "Capped AI spend",
    body: "Every model call reserves its worst-case cost against a $2.00 all-time and $0.25 daily cap.",
    ref: "ADR-035, ADR-036",
  },
];

function Principles() {
  return (
    <section id="principles" aria-labelledby="principles-title" className="scroll-mt-16 py-24 sm:py-28">
      <Container>
        <SectionHeading
          id="principles-title"
          title="Guarantees, written down"
          lead="Each one is a decision record in the repository, enforced in code, database grants or tests."
        />
        <dl className="mt-12 grid gap-x-10 sm:grid-cols-2 lg:grid-cols-3">
          {PRINCIPLES.map((p) => (
            <div key={p.name} className="space-y-2 border-t border-lp-rule py-6">
              <dt className="flex items-center gap-2.5 font-medium tracking-[-0.01em]">
                <span aria-hidden className="text-lp-teal [&_svg]:size-4">
                  {p.icon}
                </span>
                {p.name}
              </dt>
              <dd className="text-[0.9375rem] leading-6 text-pretty text-lp-quiet">{p.body}</dd>
              <dd translate="no" className="font-mono text-xs text-lp-quiet">{p.ref}</dd>
            </div>
          ))}
        </dl>
      </Container>
    </section>
  );
}

/* ---------- closing CTA + footer ------------------------------------------- */

const FOOTER: { title: string; links: { href: string; label: string; console?: boolean }[] }[] = [
  {
    title: "Console",
    links: [
      { href: "/overview", label: "Overview", console: true },
      { href: "/cases", label: "Case queue", console: true },
      { href: "/rules", label: "Rules & models", console: true },
      { href: "/login", label: "Sign in" },
    ],
  },
  {
    title: "Platform",
    links: [
      { href: "#platform", label: "Real-time decisions" },
      { href: "#cases", label: "AI investigator" },
      { href: "#rules", label: "Rules and models" },
      { href: "#overview", label: "Overview" },
    ],
  },
  {
    title: "Engineering",
    links: [
      { href: "#how-it-works", label: "How a payment flows" },
      { href: "#results", label: "Results" },
      { href: "#principles", label: "Guarantees" },
    ],
  },
];

function Closing() {
  return (
    <footer className="lp-dark">
      <Container className="py-24 sm:py-32">
        <div className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-end">
          <div className="max-w-2xl space-y-5">
            <h2 className="text-[2.25rem] leading-[1.05] font-semibold tracking-[-0.04em] text-balance text-white sm:text-[3.5rem]">
              <span className="text-white/45">Open a case. </span>
              See why it was decided.
            </h2>
            <p className="max-w-[52ch] text-[1.0625rem] leading-7 text-pretty text-white/65">
              Sign in with an analyst account to work the queue, read the cited summaries and see the rules the
              engine is serving right now.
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

      <div className="border-t border-white/10">
        <Container className="grid grid-cols-2 gap-x-6 gap-y-12 py-14 lg:grid-cols-[minmax(0,1.4fr)_repeat(3,minmax(0,1fr))]">
          <div className="col-span-2 space-y-4 lg:col-span-1">
            <Brand className="text-[1.0625rem] text-white" />
            <p className="max-w-[34ch] text-sm leading-6 text-white/60">
              Engineering project running on synthetic data. Every payment, customer and case here is generated;
              this is not a payment service.
            </p>
          </div>
          {FOOTER.map((col) => (
            <nav key={col.title} aria-label={col.title} className="space-y-4">
              <h2 className="text-sm text-white/45">{col.title}</h2>
              <ul className="space-y-2.5 text-[0.9375rem]">
                {col.links.map((l) => (
                  <li key={l.label}>
                    {l.href.startsWith("#") ? (
                      <a href={l.href} className="text-white/80 transition-colors duration-150 hover:text-white">
                        {l.label}
                      </a>
                    ) : (
                      <Link
                        href={l.href}
                        prefetch={l.console ? false : undefined}
                        className="text-white/80 transition-colors duration-150 hover:text-white"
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
      </div>

      <div className="border-t border-white/10">
        <Container className="flex flex-col gap-3 py-6 text-sm text-white/50 sm:flex-row sm:items-center sm:justify-between">
          <p>LedgerGuard, 2026. Synthetic data only.</p>
          <a href={GITHUB} className="transition-colors duration-150 hover:text-white">
            Source on GitHub
          </a>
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
        <Platform />
        <Story />
        <section id="how-it-works" aria-labelledby="flow-title" className="scroll-mt-16 pb-24 sm:pb-32">
          <Container className="space-y-12">
            <div className="grid items-center gap-8 lg:grid-cols-[minmax(0,1fr)_auto] lg:gap-12">
              <SectionHeading
                id="flow-title"
                title="How one payment flows"
                lead="The request ends at the commit. Everything after it runs from events, so a slow webhook or a model call can never hold up a decision."
              />
              <AtomicWrite className="max-sm:-ml-2 lg:mr-6" />
            </div>
            <FlowDiagram />
          </Container>
        </section>
        <div className="border-t border-lp-rule">
          <Features />
        </div>
        <div className="h-16 sm:h-24" />
        <Results />
        <Principles />
      </main>
      <Closing />
    </div>
  );
}
