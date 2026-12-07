"use client";

import { useRef, useState, type ReactNode } from "react";

import { useInView } from "./in-view";

export interface StoryStep {
  name: string;
  title: string;
  body: string;
}

function Step({
  step,
  index,
  active,
  onEnter,
  visual,
}: {
  step: StoryStep;
  index: number;
  active: boolean;
  onEnter: (i: number) => void;
  visual: ReactNode;
}) {
  const ref = useRef<HTMLLIElement>(null);
  // Active while the step crosses the middle of the viewport.
  useInView(ref, (e) => e.isIntersecting && onEnter(index), "-50% 0px -50% 0px");
  return (
    <li ref={ref} className="lg:flex lg:min-h-[72vh] lg:items-center">
      <div
        data-active={active}
        aria-current={active ? "step" : undefined}
        className="lp-step w-full rounded-2xl p-6 sm:p-7"
      >
        <p className="flex items-center gap-3 text-sm font-medium text-lp-quiet">
          <span className="lp-step-num grid size-7 place-items-center rounded-full text-xs tabular">{index + 1}</span>
          {step.name}
        </p>
        <h3 className="mt-3 text-[1.375rem] leading-7 font-semibold tracking-[-0.025em] text-balance">{step.title}</h3>
        <p className="mt-2 text-[0.9375rem] leading-6 text-pretty text-lp-quiet">{step.body}</p>
      </div>
      {/* Phones and tablets: no pinning, each step carries its own frame of the case. */}
      <div className="mt-5 lg:hidden">{visual}</div>
    </li>
  );
}

/**
 * The pinned story: the case on the left (sticky from lg up) builds as the steps on the right
 * pass the middle of the viewport. Server-rendered with every part showing; the CSS only
 * hides later parts once JS has chosen a step, and never under reduced motion.
 */
export function CaseStory({
  steps,
  visual,
  stepVisuals,
}: {
  steps: StoryStep[];
  visual: ReactNode;
  stepVisuals: ReactNode[];
}) {
  const [active, setActive] = useState(steps.length - 1);
  const sectionRef = useRef<HTMLDivElement>(null);
  // Before the reader reaches the story, start it at step one.
  useInView(sectionRef, (e) => {
    if (!e.isIntersecting && e.boundingClientRect.top > 0) setActive(0);
  });

  return (
    <div ref={sectionRef} className="grid gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,25rem)] lg:gap-16">
      <div className="max-lg:hidden">
        <div data-step={active} className="lp-story sticky top-[calc(50vh-18rem)]">
          {visual}
        </div>
      </div>
      <ol className="space-y-12 lg:space-y-0 lg:py-[14vh]">
        {steps.map((s, i) => (
          <Step key={s.name} step={s} index={i} active={i === active} onEnter={setActive} visual={stepVisuals[i]} />
        ))}
      </ol>
    </div>
  );
}
