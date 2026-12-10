"use client";

import { useMemo } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Smartphone, User } from "lucide-react";
import { Tabs as TabsPrimitive } from "radix-ui";

import { segmentTrack, segmentTrigger } from "@/components/segmented";
import { formatCount, formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { RelatedGraph } from "@/lib/types";

type Kind = "case" | "device" | "customer";
type GraphNode = Node<{ label: string; full: string; kind: Kind; detail: string }, "entity">;

const R_DEVICE = 150;
const R_CUSTOMER = 300;

function tokenOf(id: string): string {
  return id.slice(id.indexOf(":") + 1);
}

/** Short display label: long synthetic tokens keep their tail, where they differ. */
function shortLabel(token: string): string {
  return token.length > 14 ? `…${token.slice(-12)}` : token;
}

/**
 * Fixed radial layout, computed here (no layout library): the case's customer in the centre,
 * their devices on an inner ring, and every other customer on an outer ring inside the arc of
 * the first device they share. The same graph always draws the same way.
 */
export function layout(graph: RelatedGraph): { nodes: GraphNode[]; edges: Edge[] } {
  const centreId = graph.customer_token ? `customer:${graph.customer_token}` : null;
  const devices = graph.nodes.filter((n) => n.type === "device").map((n) => n.id).sort();
  const customers = graph.nodes.filter((n) => n.type === "customer" && n.id !== centreId).map((n) => n.id).sort();

  const stats = new Map<string, { payments: number; failed: number }>();
  for (const e of graph.edges) {
    for (const id of [e.source, e.target]) {
      const s = stats.get(id) ?? { payments: 0, failed: 0 };
      s.payments += e.payments;
      s.failed += e.failed;
      stats.set(id, s);
    }
  }
  const detail = (id: string) => {
    const s = stats.get(id);
    return s ? `${formatCount(s.payments)} payments, ${formatCount(s.failed)} failed` : "No payments in the window";
  };

  const nodes: GraphNode[] = [];
  const at = (r: number, a: number) => ({ x: r * Math.cos(a), y: r * Math.sin(a) });

  if (centreId) {
    nodes.push({
      id: centreId,
      type: "entity",
      position: { x: 0, y: 0 },
      data: { label: shortLabel(tokenOf(centreId)), full: tokenOf(centreId), kind: "case", detail: detail(centreId) },
    });
  }

  const sector = devices.length ? (2 * Math.PI) / devices.length : 2 * Math.PI;
  const angleOf = new Map<string, number>();
  devices.forEach((id, i) => {
    const a = -Math.PI / 2 + i * sector;
    angleOf.set(id, a);
    nodes.push({
      id,
      type: "entity",
      position: at(R_DEVICE, a),
      data: { label: shortLabel(tokenOf(id)), full: tokenOf(id), kind: "device", detail: detail(id) },
    });
  });

  // Each other customer belongs to the first device (sorted) they share an edge with.
  const byDevice = new Map<string, string[]>();
  for (const c of customers) {
    const dev = devices.find((d) => graph.edges.some((e) => (e.source === c && e.target === d) || (e.source === d && e.target === c)));
    const key = dev ?? "";
    byDevice.set(key, [...(byDevice.get(key) ?? []), c]);
  }
  // Customers fan out beyond their device: ~90px apart on the outer ring, inside the
  // device's own sector, and the ring grows when a sector is too narrow for its customers.
  for (const [dev, group] of byDevice) {
    const centre = angleOf.get(dev) ?? Math.PI / 2;
    const maxArc = Math.min(sector * 0.9, (160 * Math.PI) / 180);
    const wanted = ((group.length - 1) * 90) / R_CUSTOMER;
    const arc = Math.min(maxArc, wanted);
    const r = arc < wanted ? Math.max(R_CUSTOMER, ((group.length - 1) * 90) / arc) : R_CUSTOMER;
    group.forEach((id, i) => {
      const a = group.length === 1 ? centre : centre - arc / 2 + (arc * i) / (group.length - 1);
      nodes.push({
        id,
        type: "entity",
        position: at(r, a),
        data: { label: shortLabel(tokenOf(id)), full: tokenOf(id), kind: "customer", detail: detail(id) },
      });
    });
  }

  const max = Math.max(1, ...graph.edges.map((e) => e.payments));
  const edges: Edge[] = graph.edges.map((e) => ({
    id: `${e.source}->${e.target}`,
    source: e.source,
    target: e.target,
    type: "straight",
    style: {
      stroke: e.failed > 0 ? "var(--chart-decline)" : "var(--rule-strong)",
      strokeWidth: 1 + (2 * e.payments) / max,
    },
  }));
  return { nodes, edges };
}

const HIDDEN_HANDLE = { opacity: 0, top: "50%", left: "50%", width: 1, height: 1, minWidth: 0, minHeight: 0, border: 0 };

function EntityNode({ data }: NodeProps<GraphNode>) {
  const Icon = data.kind === "device" ? Smartphone : User;
  return (
    <div className="flex w-24 flex-col items-center gap-1.5" title={`${data.full}: ${data.detail}`}>
      <Handle type="target" position={Position.Top} style={HIDDEN_HANDLE} isConnectable={false} />
      <Handle type="source" position={Position.Top} style={HIDDEN_HANDLE} isConnectable={false} />
      <span
        className={cn(
          "grid place-items-center rounded-full border",
          data.kind === "case" && "size-12 border-primary bg-accent text-accent-foreground ring-4 ring-primary/20",
          data.kind === "device" && "size-10 rounded-lg border-rule-strong bg-surface-raised text-foreground",
          data.kind === "customer" && "size-9 border-rule-strong bg-surface text-muted-foreground",
        )}
      >
        <Icon aria-hidden className={data.kind === "case" ? "size-5" : "size-4"} />
      </span>
      <span
        translate="no"
        className={cn(
          "max-w-24 truncate rounded-sm bg-background/80 px-1 font-mono text-2xs",
          data.kind === "case" ? "text-foreground" : "text-muted-foreground",
        )}
      >
        {data.label}
      </span>
    </div>
  );
}

const NODE_TYPES = { entity: EntityNode };

function Legend() {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label="Legend">
      <li className="flex items-center gap-1.5">
        <span aria-hidden className="size-2.5 rounded-full border border-primary bg-accent" />
        This case&apos;s customer
      </li>
      <li className="flex items-center gap-1.5">
        <span aria-hidden className="size-2.5 rounded-[3px] border border-rule-strong bg-surface-raised" />
        Device
      </li>
      <li className="flex items-center gap-1.5">
        <span aria-hidden className="size-2.5 rounded-full border border-rule-strong" />
        Other customer
      </li>
      <li className="flex items-center gap-1.5">
        <span aria-hidden className="h-0.5 w-4 rounded-full bg-chart-decline" />
        Link with failed payments
      </li>
    </ul>
  );
}

function EdgeTable({ graph }: { graph: RelatedGraph }) {
  const centre = graph.customer_token ? `customer:${graph.customer_token}` : null;
  const rows = graph.edges.toSorted(
    (a, b) => Number(b.source === centre || b.target === centre) - Number(a.source === centre || a.target === centre) || b.payments - a.payments,
  );
  return (
    <div className="-mx-4 overflow-x-auto sm:mx-0">
      <table className="w-full min-w-[34rem] text-sm">
        <caption className="sr-only">Customer and device links, with payment counts</caption>
        <thead className="text-left text-xs text-muted-foreground">
          <tr className="h-9 border-b">
            <th scope="col" className="pr-3 pl-4 font-medium sm:pl-0">Customer</th>
            <th scope="col" className="px-3 font-medium">Device</th>
            <th scope="col" className="px-3 text-right font-medium">Payments</th>
            <th scope="col" className="px-3 text-right font-medium">Failed</th>
            <th scope="col" className="pr-4 pl-3 font-medium sm:pr-0">Last seen</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((e) => {
            const [cust, dev] = e.source.startsWith("customer:") ? [e.source, e.target] : [e.target, e.source];
            const mine = cust === centre;
            return (
              <tr key={`${e.source}->${e.target}`} className={cn("h-9 border-b border-border/70 last:border-0", mine && "bg-muted/40")}>
                <th scope="row" translate="no" className="pr-3 pl-4 text-left font-mono text-code font-normal sm:pl-0">
                  {tokenOf(cust)}
                  {mine ? <span className="ml-2 font-sans text-xs text-muted-foreground">this case</span> : null}
                </th>
                <td translate="no" className="px-3 font-mono text-code">{tokenOf(dev)}</td>
                <td className="px-3 text-right tabular">{formatCount(e.payments)}</td>
                <td className={cn("px-3 text-right tabular", e.failed > 0 && "text-decline")}>{formatCount(e.failed)}</td>
                <td className="pr-4 pl-3 whitespace-nowrap text-muted-foreground sm:pr-0">{formatDateTime(e.last_seen)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/**
 * Connection graph with a Graph / Table switch. The table carries the same links with their
 * numbers and is the accessible fallback: the graph is a picture of it.
 */
export function ConnectionGraph({ graph }: { graph: RelatedGraph }) {
  const { nodes, edges } = useMemo(() => layout(graph), [graph]);
  const devices = graph.nodes.filter((n) => n.type === "device").length;
  const customers = graph.nodes.filter((n) => n.type === "customer").length;

  return (
    <TabsPrimitive.Root defaultValue="graph" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Legend />
        <TabsPrimitive.List aria-label="View" className={segmentTrack}>
          <TabsPrimitive.Trigger value="graph" className={segmentTrigger}>
            Graph
          </TabsPrimitive.Trigger>
          <TabsPrimitive.Trigger value="table" className={segmentTrigger}>
            Table
          </TabsPrimitive.Trigger>
        </TabsPrimitive.List>
      </div>
      <TabsPrimitive.Content value="graph" className="outline-none">
        <div
          role="img"
          aria-label={`Connection graph: this customer, ${devices} ${devices === 1 ? "device" : "devices"} and ${customers - 1} other ${customers - 1 === 1 ? "customer" : "customers"}. The table view lists every link.`}
          className="lg-graph h-[22rem] overflow-hidden rounded-md border bg-background sm:h-[26rem]"
        >
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={NODE_TYPES}
            forceColorMode="dark"
            fitView
            fitViewOptions={{ padding: 0.2 }}
            minZoom={0.3}
            maxZoom={2}
            nodesDraggable={false}
            nodesConnectable={false}
            elementsSelectable={false}
          >
            <Background variant={BackgroundVariant.Dots} gap={18} size={1} color="var(--grid)" />
            <Controls showInteractive={false} position="top-right" />
          </ReactFlow>
        </div>
      </TabsPrimitive.Content>
      <TabsPrimitive.Content value="table" className="outline-none">
        <EdgeTable graph={graph} />
      </TabsPrimitive.Content>
    </TabsPrimitive.Root>
  );
}
