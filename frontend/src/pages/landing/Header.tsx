import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { BrandMark } from "../../components/BrandMark";
import { nav } from "./content";
import { enterList } from "./motion";

type Items = NonNullable<(typeof nav)[number]["items"]>;

function Dropdown({ label, items }: { label: string; items: Items }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLLIElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const hoveredAt = useRef(-Infinity);

  useEffect(() => {
    const away = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, []);

  return (
    <li
      className="has"
      ref={root}
      onPointerEnter={(e) => {
        if (e.pointerType !== "mouse" || open) return;
        hoveredAt.current = performance.now();
        setOpen(true);
      }}
      onPointerLeave={(e) => e.pointerType === "mouse" && setOpen(false)}
      onBlur={(e) => !e.currentTarget.contains(e.relatedTarget) && setOpen(false)}
      onKeyDown={(e) => {
        if (e.key !== "Escape" || !open) return;
        setOpen(false);
        trigger.current?.focus();
      }}
    >
      <button
        type="button"
        ref={trigger}
        aria-expanded={open}
        aria-controls="lp-product-menu"
        // A click right after hover opened the panel should not close it again.
        onClick={() => performance.now() - hoveredAt.current > 400 && setOpen((v) => !v)}
      >
        {label}
        <svg width="10" height="6" viewBox="0 0 10 6" aria-hidden="true"><path d="M1 1l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.6" /></svg>
      </button>
      <ul id="lp-product-menu" className="lp-panel">
        {items.map((i) => (
          <li key={i.href}><a href={i.href} onClick={() => setOpen(false)}><strong>{i.label}</strong><span>{i.note}</span></a></li>
        ))}
      </ul>
    </li>
  );
}

function Chevron({ back = false }: { back?: boolean }) {
  return (
    <svg width="9" height="16" viewBox="0 0 9 16" aria-hidden="true"><path d={back ? "M8 1L1 8l7 7" : "M1 1l7 7-7 7"} fill="none" stroke="currentColor" strokeWidth="1.8" /></svg>
  );
}

export function Header() {
  const [scrolled, setScrolled] = useState(false);
  const [sub, setSub] = useState(false);
  // The native dialog gives the menu its focus trap, Escape key and focus return.
  const menu = useRef<HTMLDialogElement>(null);
  const subOpen = useRef<HTMLButtonElement>(null);
  const subBack = useRef<HTMLButtonElement>(null);
  const items = nav[0]?.items ?? [];

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  useEffect(() => {
    const wide = window.matchMedia?.("(min-width: 861px)");
    const onChange = () => wide?.matches && menu.current?.close();
    wide?.addEventListener("change", onChange);
    return () => wide?.removeEventListener("change", onChange);
  }, []);

  const go = (toSub: boolean) => {
    setSub(toSub);
    requestAnimationFrame(() => {
      (toSub ? subBack : subOpen).current?.focus();
      enterList(menu.current, toSub ? 28 : -28, 0);
    });
  };
  const close = () => menu.current?.close();
  const brand = <><BrandMark /> AI Business Risk</>;

  return (
    <>
      <header className={`lp-top on-dark${scrolled ? " scrolled" : ""}`}>
        <a className="lp-brand" href="#top">{brand}</a>
        <nav aria-label="Main" className="desk">
          <ul>
            {nav.map((n) => (n.items ? <Dropdown key={n.label} label={n.label} items={n.items} /> : <li key={n.label}><a href={n.href}>{n.label}</a></li>))}
          </ul>
          <Link className="lp-btn line" to="/login">Sign in</Link>
        </nav>
        <button
          type="button"
          className="burger"
          aria-label="Open menu"
          aria-haspopup="dialog"
          onClick={() => {
            setSub(false);
            menu.current?.showModal();
            requestAnimationFrame(() => enterList(menu.current, 0, 20));
          }}
        ><i /><i /></button>
      </header>
      <dialog className="lp-menu on-dark" aria-label="Menu" ref={menu}>
        <div className="top">
          <a className="lp-brand" href="#top" onClick={close}>{brand}</a>
          <button type="button" className="burger x" aria-label="Close menu" onClick={close}><i /><i /></button>
        </div>
        <div className="stage">
          {sub ? (
            <div data-level="sub">
              <button type="button" className="back" ref={subBack} onClick={() => go(false)}><Chevron back />Back to menu</button>
              <ul>{items.map((i) => <li key={i.href}><a href={i.href} onClick={close}>{i.label}<span>{i.note}</span></a></li>)}</ul>
            </div>
          ) : (
            <ul>
              {nav.map((n) => (
                <li key={n.label}>
                  {n.items
                    ? <button type="button" ref={subOpen} onClick={() => go(true)}>{n.label}<Chevron /></button>
                    : <a href={n.href} onClick={close}>{n.label}</a>}
                </li>
              ))}
              <li><Link to="/login">Sign in</Link></li>
            </ul>
          )}
        </div>
      </dialog>
    </>
  );
}
