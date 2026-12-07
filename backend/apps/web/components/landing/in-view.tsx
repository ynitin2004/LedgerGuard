"use client";

import { useEffect, useEffectEvent, useRef, type ComponentProps, type RefObject } from "react";

/**
 * One IntersectionObserver per rootMargin for the whole landing page, shared by every
 * component that needs to know whether it is on screen (pausing loops, scroll fallbacks,
 * the active step of the case story). Components register a callback per element.
 */
type Callback = (entry: IntersectionObserverEntry) => void;
interface Pool {
  io: IntersectionObserver;
  callbacks: Map<Element, Callback>;
}

const pools = new Map<string, Pool>();

function getPool(rootMargin: string): Pool {
  let pool = pools.get(rootMargin);
  if (!pool) {
    const callbacks = new Map<Element, Callback>();
    const io = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) callbacks.get(entry.target)?.(entry);
      },
      { rootMargin },
    );
    pool = { io, callbacks };
    pools.set(rootMargin, pool);
  }
  return pool;
}

function observe(el: Element, cb: Callback, rootMargin: string): () => void {
  const pool = getPool(rootMargin);
  pool.callbacks.set(el, cb);
  pool.io.observe(el);
  return () => {
    pool.callbacks.delete(el);
    pool.io.unobserve(el);
  };
}

/** Calls `onEntry` whenever the element enters or leaves the (margin-adjusted) viewport. */
export function useInView(ref: RefObject<Element | null>, onEntry: Callback, rootMargin = "0px") {
  const handle = useEffectEvent(onEntry);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    return observe(el, (e) => handle(e), rootMargin);
  }, [ref, rootMargin]);
}

/**
 * A div that sets `data-inview="true|false"` on itself, without re-rendering. CSS reads it
 * to pause loops off-screen and to drive the scroll fallbacks. Before hydration the
 * attribute is absent, so everything renders in its final, visible state.
 */
export function InView({ rootMargin, ...props }: ComponentProps<"div"> & { rootMargin?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useInView(
    ref,
    (e) => {
      ref.current?.setAttribute("data-inview", String(e.isIntersecting));
    },
    rootMargin,
  );
  return <div ref={ref} {...props} />;
}
