import { useEffect, type RefObject } from "react";
import { ringPath } from "./shape";

const EASE = "cubic-bezier(0.2, 0.8, 0.2, 1)";

export const reducedMotion = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? true;

/** Staggered entrance for the phone menu's list items. */
export function enterList(root: HTMLElement | null, dx: number, dy: number) {
  if (!root || reducedMotion()) return;
  root.querySelectorAll(".stage li").forEach((li, i) =>
    li.animate([{ opacity: 0, transform: `translate(${dx}px, ${dy}px)` }, { opacity: 1, transform: "none" }], { duration: 450, delay: i * 40, easing: EASE, fill: "backwards" }),
  );
}

const ENTRANCES: Record<string, Keyframe[]> = {
  // Negative insets leave room for descenders.
  head: [{ clipPath: "inset(0 0 100% 0)", transform: "translateY(60%)" }, { clipPath: "inset(-20% -5% -20% -5%)", transform: "none" }],
  rise: [{ opacity: 0, transform: "translateY(28px)" }, { opacity: 1, transform: "none" }],
  bar: [{ transform: "scaleX(0)" }, { transform: "none" }],
};

/**
 * All scroll motion for the page. Markup opts in with data-enter, data-drift, data-trail or
 * data-profile. Nothing is hidden in CSS, so the page is complete if this never runs.
 */
export function useLandingMotion(ref: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const root = ref.current;
    if (!root || typeof IntersectionObserver === "undefined" || !window.matchMedia) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)");
    let stop = () => {};
    const apply = () => {
      stop();
      stop = still.matches ? () => {} : start(root);
    };
    apply();
    still.addEventListener("change", apply);
    return () => {
      still.removeEventListener("change", apply);
      stop();
    };
  }, [ref]);
}

function start(root: HTMLElement) {
  const undo: (() => void)[] = [];

  const entrances = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      if (!isIntersecting) continue;
      entrances.unobserve(target);
      target.animate(ENTRANCES[(target as HTMLElement).dataset.enter ?? "rise"] ?? [], { duration: 900, easing: EASE });
    }
  });
  root.querySelectorAll("[data-enter]").forEach((el) => entrances.observe(el));
  undo.push(() => entrances.disconnect());

  const drift = root.querySelector<HTMLElement>("[data-drift]");
  const trail = root.querySelector<HTMLElement>("[data-trail]");
  let queued = 0;
  const place = () => {
    queued = 0;
    const view = window.innerHeight;
    if (drift?.parentElement) {
      const box = drift.parentElement.getBoundingClientRect();
      const p = Math.min(Math.max((view - box.top) / (view + box.height), 0), 1);
      drift.style.transform = `translateY(${90 - 120 * p}px)`;
    }
    if (trail) {
      const box = trail.getBoundingClientRect();
      trail.style.setProperty("--p", String(Math.min(Math.max((view * 0.7 - box.top) / box.height, 0), 1)));
    }
  };
  const queue = () => { queued ||= requestAnimationFrame(place); };
  place();
  window.addEventListener("scroll", queue, { passive: true });
  window.addEventListener("resize", queue);
  undo.push(() => {
    window.removeEventListener("scroll", queue);
    window.removeEventListener("resize", queue);
    cancelAnimationFrame(queued);
    drift?.style.removeProperty("transform");
    trail?.style.removeProperty("--p");
  });

  root.querySelectorAll<SVGSVGElement>("[data-profile]").forEach((svg) => undo.push(ripple(svg)));
  return () => undo.forEach((f) => f());
}

/** Contour ripple. The solid shape that carries the scores never moves. */
function ripple(svg: SVGSVGElement) {
  const values = (svg.dataset.profile ?? "").split(",").map(Number);
  const rings = [...svg.querySelectorAll<SVGPathElement>("[data-k]")].map((el) => ({ el, k: Number(el.dataset.k) }));
  const began = performance.now();
  let frame = 0;
  let last = 0;
  const tick = (now: number) => {
    frame = requestAnimationFrame(tick);
    if (now - last < 31) return;
    last = now;
    const t = (now - began) / 1000;
    const open = 1 - (1 - Math.min(Math.max(t / 1.8, 0), 1)) ** 3;
    for (const { el, k } of rings) {
      const calm = Math.sin(Math.PI * k); // Still at the centre and the outer edge.
      el.setAttribute("d", ringPath(values, k * (0.35 + 0.65 * open), (i) => Math.sin(k * 11 - t * 0.9 + i * 1.8) * 9 * calm));
    }
  };
  // Runs only while the shape is on screen.
  const seen = new IntersectionObserver(([entry]) => {
    cancelAnimationFrame(frame);
    if (entry?.isIntersecting) frame = requestAnimationFrame(tick);
  });
  seen.observe(svg);
  return () => {
    seen.disconnect();
    cancelAnimationFrame(frame);
    rings.forEach(({ el, k }) => el.setAttribute("d", ringPath(values, k)));
  };
}
