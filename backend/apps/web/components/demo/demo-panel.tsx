"use client";

import { useEffect, useRef, useState, useTransition } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { RadioTower } from "lucide-react";

import {
  demoAttackAction,
  demoStatusAction,
  startDemoAction,
  stopDemoAction,
  type DemoResult,
} from "@/app/demo-actions";
import { Panel, PanelHeader } from "@/components/panel";
import { Button } from "@/components/ui/button";
import { formatCount, formatShare } from "@/lib/format";
import { useVisibleInterval } from "@/lib/use-visible-interval";
import { cn } from "@/lib/utils";
import { DEMO_ATTACK_KINDS, type DemoAttack, type DemoAttackKind, type DemoStatus } from "@/lib/types";

const POLL_MS = 3_000;
/** The rest of the Overview refreshes on every third poll (~9 s) while traffic runs. */
const PAGE_REFRESH_EVERY = 3;
/** The API's spacing between attacks; only used to draw the cooldown bar. */
const COOLDOWN_FULL_S = 20;

const ATTACKS: Record<DemoAttackKind, { name: string; description: string }> = {
  card_testing: { name: "Card testing", description: "Six tiny payments on one card within seconds." },
  account_takeover: {
    name: "Account takeover",
    description: "New device, unfamiliar shop, then a very large payment.",
  },
  device_ring: { name: "Device ring", description: "One device paying for six different customers." },
};

const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

function formatClock(iso: string | null): string {
  if (!iso) return "—";
  const t = Date.parse(iso);
  return Number.isNaN(t) ? "—" : clock.format(t);
}

/** Wall-clock time for event handlers (kept out of render). */
function stamp(): number {
  return Date.now();
}

type Notice = { tone: "ok" | "warn"; text: string; queueLink?: boolean } | null;

/** "2 review, 4 approved"; plural words read as the engine's decisions. */
function decisionSummary(d: DemoAttack["decisions"]): string {
  const parts: string[] = [];
  if (d.decline) parts.push(`${d.decline} declined`);
  if (d.review) parts.push(`${d.review} review`);
  if (d.approve) parts.push(`${d.approve} approved`);
  return parts.length ? parts.join(", ") : "no decisions yet";
}

/* ------------------------------------------------------------------------------------------ */

export function DemoPanel({ initial }: { initial: DemoStatus }) {
  const router = useRouter();
  const [status, setStatus] = useState<DemoStatus | null>(initial);
  // When the cooldown was last measured: the countdown runs on the client between polls.
  const [cooldown, setCooldown] = useState(() => ({ s: initial.cooldown_s, at: Date.now() }));
  const [now, setNow] = useState(() => Date.now());
  const [notice, setNotice] = useState<Notice>(null);
  const [sending, setSending] = useState<DemoAttackKind | null>(null);
  const [switching, startSwitch] = useTransition();
  const polls = useRef(0);

  function apply(result: DemoResult, measuredAt: number): void {
    if (result.ok) {
      setStatus(result.status);
      setCooldown({ s: result.status.cooldown_s, at: measuredAt });
    } else if (result.reason === "none") {
      setStatus(null);
    }
  }

  useVisibleInterval(async () => {
    const at = stamp();
    const result = await demoStatusAction();
    apply(result, at);
    if (result.ok && result.status.running && ++polls.current % PAGE_REFRESH_EVERY === 0) router.refresh();
  }, status ? POLL_MS : null);

  const remaining = Math.max(0, Math.ceil(cooldown.s - (now - cooldown.at) / 1000));
  const coolingDown = remaining > 0;

  // A one-second clock only while a cooldown is counting down.
  useEffect(() => {
    if (!coolingDown) return;
    const id = setInterval(() => setNow(stamp()), 1_000);
    return () => clearInterval(id);
  }, [coolingDown]);

  // Confirmations fade out on their own; errors stay until the next action.
  useEffect(() => {
    if (notice?.tone !== "ok") return;
    const id = setTimeout(() => setNotice(null), 12_000);
    return () => clearTimeout(id);
  }, [notice]);

  if (!status) return null;

  const offline = !status.simulator_online;

  function toggle(): void {
    const action = status?.running ? stopDemoAction : startDemoAction;
    startSwitch(async () => {
      const at = stamp();
      const result = await action();
      apply(result, at);
      if (result.ok) {
        setNotice(null);
        router.refresh();
      } else if (result.reason === "error") {
        setNotice({ tone: "warn", text: `The switch didn't respond: ${result.message}` });
      }
    });
  }

  async function attack(kind: DemoAttackKind): Promise<void> {
    setSending(kind);
    const at = stamp();
    try {
      const result = await demoAttackAction(kind);
      apply(result, at);
      const name = ATTACKS[kind].name;
      if (result.ok) {
        setNotice({ tone: "ok", text: `${name} attack sent. Watch the case queue.`, queueLink: true });
      } else if (result.reason === "cooldown") {
        setCooldown({ s: result.retryAfter, at });
        setNow(at);
        setNotice({ tone: "warn", text: `Attacks are ${COOLDOWN_FULL_S} s apart. Try again in ${result.retryAfter} s.` });
      } else if (result.reason === "offline") {
        setStatus((s) => (s ? { ...s, simulator_online: false } : s));
        setNotice({ tone: "warn", text: "The simulator is offline, so the attack wasn't sent." });
      } else if (result.reason === "error") {
        setNotice({ tone: "warn", text: `${name} attack wasn't sent: ${result.message}` });
      }
    } catch {
      setNotice({ tone: "warn", text: "The attack wasn't sent: the console server didn't answer." });
    } finally {
      setSending(null);
    }
  }

  return (
    <Panel aria-labelledby="demo-title" data-testid="demo-panel">
      <PanelHeader
        id="demo-title"
        icon={<RadioTower />}
        title="Demo traffic"
        aside="Synthetic payments from the demo merchant, decided by the live engine"
      />

      <StateBar status={status} switching={switching} onToggle={toggle} />

      <div className="grid lg:grid-cols-2 lg:divide-x [&>*]:min-w-0">
        <section aria-labelledby="demo-attacks-title" className="max-lg:border-b">
          <div className="flex min-h-11 flex-wrap items-center gap-x-3 gap-y-1 px-4 pt-3 sm:px-5">
            <h3 id="demo-attacks-title" className="text-sm font-medium">
              Send an attack
            </h3>
            <p className="ml-auto text-xs text-muted-foreground tabular">
              {offline
                ? "Unavailable while the simulator is offline"
                : coolingDown
                  ? `Next attack in ${remaining} s`
                  : status.pending_attacks > 0
                    ? `${status.pending_attacks} queued, sending now`
                    : "Ready"}
            </p>
          </div>
          <div aria-hidden className="mx-4 mt-2 h-0.5 overflow-hidden rounded-full bg-border sm:mx-5">
            <div
              className="h-full origin-left bg-primary/70 motion-safe:transition-transform motion-safe:duration-1000 motion-safe:ease-linear"
              style={{ transform: `scaleX(${coolingDown ? Math.min(1, remaining / COOLDOWN_FULL_S) : 0})` }}
            />
          </div>
          <ul className="mt-1">
            {DEMO_ATTACK_KINDS.map((kind) => (
              <li
                key={kind}
                className="flex items-center gap-4 border-b px-4 py-3 last:border-b-0 sm:px-5"
              >
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">{ATTACKS[kind].name}</p>
                  <p id={`demo-attack-${kind}-desc`} className="text-sm text-muted-foreground">
                    {ATTACKS[kind].description}
                  </p>
                </div>
                <Button
                  type="button"
                  variant="outline"
                  className="h-10 min-w-[5.5rem] sm:h-9"
                  data-testid={`demo-attack-${kind}`}
                  aria-label={`Send ${ATTACKS[kind].name.toLowerCase()} attack`}
                  aria-describedby={`demo-attack-${kind}-desc`}
                  disabled={offline || coolingDown || sending !== null}
                  onClick={() => void attack(kind)}
                >
                  {sending === kind ? "Sending…" : coolingDown ? <span className="font-mono tabular">{remaining} s</span> : "Send"}
                </Button>
              </li>
            ))}
          </ul>
          <div aria-live="polite" className="min-h-0 empty:hidden">
            {notice ? (
              <p
                className={cn(
                  "mx-4 mb-4 flex flex-wrap items-center gap-x-2 rounded-md border px-3 py-2 text-sm sm:mx-5",
                  notice.tone === "ok" ? "border-primary/40 bg-primary/10" : "border-review/40 bg-review-soft",
                )}
              >
                <span>{notice.text}</span>
                {notice.queueLink ? (
                  <Link href="/cases" className="font-medium text-primary underline-offset-4 hover:underline">
                    Open the case queue
                  </Link>
                ) : null}
              </p>
            ) : null}
          </div>
        </section>

        <SessionNumbers status={status} />
      </div>
    </Panel>
  );
}

/* ------------------------------------------------------------------------------------------ */

function StateBar({
  status,
  switching,
  onToggle,
}: {
  status: DemoStatus;
  switching: boolean;
  onToggle: () => void;
}) {
  const offline = !status.simulator_online;
  const tone = offline ? "bg-review" : status.running ? "bg-primary" : "bg-rule-strong";
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b px-4 py-3 sm:px-5">
      <p className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-sm" role="status">
        <span aria-hidden className="relative flex size-2">
          {status.running && !offline ? (
            <span className="absolute inset-0 rounded-full bg-primary opacity-60 motion-safe:animate-ping" />
          ) : null}
          <span className={cn("relative size-2 rounded-full", tone)} />
        </span>
        {offline ? (
          <>
            <span className="font-medium">Simulator offline</span>
            <span className="text-muted-foreground">
              Start it with <code translate="no" className="rounded-sm border bg-background px-1.5 py-0.5 font-mono text-code text-foreground">./scripts/dev.ps1 demo-merchant</code>
            </span>
          </>
        ) : status.running ? (
          <>
            <span className="font-medium">Running</span>
            <span className="text-muted-foreground">
              until{" "}
              <time dateTime={status.running_until ?? undefined} className="font-mono text-foreground tabular" suppressHydrationWarning>
                {formatClock(status.running_until)}
              </time>
              {status.rate_per_s > 0 ? ` · about ${status.rate_per_s} payments a second` : null}
            </span>
          </>
        ) : (
          <>
            <span className="font-medium">Off</span>
            <span className="text-muted-foreground">
              {status.rate_per_s > 0
                ? `Start sends about ${status.rate_per_s} payments a second for 15 minutes.`
                : "Start sends synthetic payments for 15 minutes."}
            </span>
          </>
        )}
      </p>
      {status.running ? (
        <Button
          type="button"
          variant="outline"
          className="ml-auto h-10 sm:h-9"
          data-testid="demo-stop"
          disabled={switching}
          onClick={onToggle}
        >
          {switching ? "Stopping…" : "Stop"}
        </Button>
      ) : (
        <Button
          type="button"
          className="ml-auto h-10 sm:h-9"
          data-testid="demo-start"
          disabled={switching}
          onClick={onToggle}
        >
          {switching ? "Starting…" : "Start (15 min)"}
        </Button>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------------------------------ */

function Ratio({ part, whole }: { part: number; whole: number }) {
  if (whole <= 0) return <span className="font-mono text-muted-foreground">—</span>;
  return (
    <span className="flex items-baseline justify-end gap-2 font-mono tabular">
      <span className="whitespace-nowrap text-foreground">
        {formatCount(part)} <span className="text-muted-foreground">of</span> {formatCount(whole)}
      </span>
      <span className="w-14 text-right text-xs text-muted-foreground">{formatShare(part, whole)}</span>
    </span>
  );
}

function SessionNumbers({ status }: { status: DemoStatus }) {
  const d = status.decisions;
  const s = status.scorecard ?? {};
  const fraudSent = s.fraud_sent ?? 0;
  const legitSent = s.legit_sent ?? 0;
  const counts = [
    { label: "Payments sent", value: status.sent, bar: null },
    { label: "Approved", value: d.approve ?? 0, bar: "bg-approve" },
    { label: "Review", value: d.review ?? 0, bar: "bg-review" },
    { label: "Declined", value: d.decline ?? 0, bar: "bg-decline" },
  ];

  return (
    <section aria-labelledby="demo-session-title" className="pb-2">
      <h3 id="demo-session-title" className="px-4 pt-3 text-sm font-medium sm:px-5">
        This session
      </h3>
      <dl className="grid grid-cols-2 gap-y-3 px-4 pt-3 sm:grid-cols-4 sm:px-5">
        {counts.map((c) => (
          <div key={c.label} className="min-w-0">
            <dt className="flex items-center gap-1.5 text-xs text-muted-foreground">
              {c.bar ? <span aria-hidden className={cn("h-2.5 w-1 rounded-full", c.bar)} /> : null}
              {c.label}
            </dt>
            <dd className="mt-0.5 font-mono text-lg font-medium tabular">{formatCount(c.value)}</dd>
          </div>
        ))}
      </dl>

      <div data-testid="demo-scorecard" className="mx-4 mt-4 rounded-md border bg-background/40 sm:mx-5">
        <p className="border-b px-3 py-2 text-xs text-muted-foreground">
          Against the simulator&apos;s ground truth · this session · synthetic data
        </p>
        <dl className="divide-y text-sm">
          <div className="flex items-baseline justify-between gap-3 px-3 py-2">
            <dt>Frauds caught (review or decline)</dt>
            <dd>
              <Ratio part={(s.fraud_review ?? 0) + (s.fraud_decline ?? 0)} whole={fraudSent} />
            </dd>
          </div>
          <div className="flex items-baseline justify-between gap-3 px-3 py-2">
            <dt>Frauds declined automatically</dt>
            <dd>
              <Ratio part={s.fraud_decline ?? 0} whole={fraudSent} />
            </dd>
          </div>
          <div className="flex items-baseline justify-between gap-3 px-3 py-2">
            <dt>Genuine payments declined</dt>
            <dd>
              <Ratio part={s.legit_decline ?? 0} whole={legitSent} />
            </dd>
          </div>
        </dl>
      </div>

      <div className="px-4 pt-4 sm:px-5">
        <h4 className="text-xs text-muted-foreground">Recent attacks</h4>
        {status.attacks.length === 0 ? (
          <p className="py-2 text-sm text-muted-foreground">None this session.</p>
        ) : (
          <ul className="divide-y">
            {status.attacks.map((a) => (
              <li key={`${a.kind}-${a.at}`} className="flex items-baseline gap-3 py-2 text-sm">
                <span className="min-w-0 flex-1">
                  <span className="font-medium">{ATTACKS[a.kind]?.name ?? a.kind}</span>
                  <span className="text-muted-foreground">
                    {" · "}
                    {formatCount(a.payments)} {a.payments === 1 ? "payment" : "payments"} · {decisionSummary(a.decisions)}
                  </span>
                </span>
                <time dateTime={a.at} className="font-mono text-xs text-muted-foreground tabular" suppressHydrationWarning>
                  {formatClock(a.at)}
                </time>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
