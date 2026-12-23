import { useRef } from "react";
import { Link } from "react-router-dom";
import { BrandMark } from "../components/BrandMark";
import { composite, dimensions, limits, REPO, sectionLinks, severity, trail } from "./landing/content";
import { Header } from "./landing/Header";
import { useLandingMotion } from "./landing/motion";
import { Profile } from "./landing/Profile";
import { vertex } from "./landing/shape";
import { StressLab } from "./landing/StressLab";
import "./landing.css";

const ENGINE = ["Computes all seven scores and the composite", "Runs every scenario and stress test", "Gives the same answer for the same input", "Works with no AI model connected"];
const MODEL = ["Turns a plain-English scenario into settings, which you confirm", "Comments on findings the engine produced", "Explains results when you ask", "Can’t change a score"];

function Hero() {
  return (
    <section className="lp-hero on-dark" id="top">
      <div className="text">
        <h1>See how risky a company is, and exactly why</h1>
        <p className="lede">AI Business Risk scores a company’s financial statements from 0 to 100 across seven dimensions. Then it shows what happens when things go wrong.</p>
        <p className="acts"><Link className="lp-btn solid" to="/login">Open the platform</Link><a className="lp-btn line" href="#stress">Try a stress test</a><a className="more" href="#score">See the score</a></p>
      </div>
      <figure>
        <div className="shape">
          <Profile />
          <p className="total"><strong className="num">{composite}</strong><span className="sev moderate">Moderate</span></p>
          <ul aria-hidden="true">
            {dimensions.map((d, i) => {
              const v = vertex(i, 1);
              return <li key={d.name} className={`at${i}`} style={{ left: `${v.x / 8}%`, top: `${v.y / 8}%` }}><span>{d.name}</span> <b className={`num sev ${severity(d.score).toLowerCase()}`}>{d.score.toFixed(1)}</b></li>;
            })}
          </ul>
        </div>
        <figcaption className="fine">Demo Software, a synthetic company. The outer edge is 100, the highest risk.</figcaption>
      </figure>
    </section>
  );
}

function Score() {
  return (
    <section className="lp-score section" id="score" aria-labelledby="score-h">
      <div className="wrap grid">
        <div className="intro">
          <h2 id="score-h" data-enter="head">One score, seven reasons</h2>
          <p className="lede">The composite never stands alone. Each dimension counts for one seventh of it, and each opens up to the metrics underneath.</p>
        </div>
        <div className="sheet">
          <div className="head" aria-hidden="true"><span /><p><i>Low</i><i>Moderate</i><i>High</i><i>Critical</i></p><span /></div>
          {dimensions.map((d, i) => {
            const word = severity(d.score);
            const tone = word.toLowerCase();
            return (
              <details key={d.name} name="dimension" open={i === 0}>
                <summary>
                  <span className="name">{d.name}<small>{d.asks}</small></span>
                  <span className="track" aria-hidden="true"><i className={tone} style={{ width: `${d.score}%` }} data-enter="bar" /></span>
                  <span className="val"><b className="num">{d.score.toFixed(1)}</b><span className={`sev ${tone}`}>{word}</span></span>
                  <svg width="12" height="8" viewBox="0 0 12 8" aria-hidden="true"><path d="M1 1.5l5 5 5-5" fill="none" stroke="currentColor" strokeWidth="1.8" /></svg>
                </summary>
                <div className="open">
                  <ul>{d.metrics.map((m) => <li key={m}>{m}</li>)}</ul>
                  {d.pending.length > 0 && <p className="fine">Not scored yet, because the app doesn’t fetch this data: {d.pending.join(", ")}.</p>}
                </div>
              </details>
            );
          })}
          <p className="fine note">Scores for Demo Software, a synthetic company. Higher means more risk.</p>
        </div>
      </div>
    </section>
  );
}

function CodeAndAi() {
  return (
    <section className="lp-ai" id="ai" aria-labelledby="ai-h">
      <div className="side engine on-dark">
        <h2 id="ai-h" data-enter="head">Code decides</h2>
        <p className="lede">Tested Python formulas set every number.</p>
        <ul>{ENGINE.map((t) => <li key={t} data-enter="rise">{t}</li>)}</ul>
      </div>
      <div className="side model">
        <h2 data-enter="head">AI explains</h2>
        <p className="lede">A language model is optional, and it works inside limits.</p>
        <ul>{MODEL.map((t) => <li key={t} data-enter="rise">{t}</li>)}</ul>
      </div>
    </section>
  );
}

function Stress() {
  return (
    <section className="lp-stress section on-dark" id="stress" aria-labelledby="stress-h">
      <div className="wrap">
        <div className="intro">
          <h2 id="stress-h" data-enter="head">Then break it on purpose</h2>
          <p className="lede">Pick a shock. The engine runs the same company twice, once as it is and once under stress, so the gap is the shock and nothing else.</p>
        </div>
        <StressLab />
        <p className="fine foot">Real output from the project’s stress engine for Ellingsen Software, a synthetic software company. When cash reaches its ₹3.3m floor, the model draws on a credit line. A simulation, not a forecast.</p>
      </div>
    </section>
  );
}

function Product() {
  return (
    <section className="lp-app" id="app" aria-labelledby="app-h">
      <div className="wrap">
        <div className="intro">
          <h2 id="app-h" data-enter="head">Reads like a financial statement</h2>
          <p>Type in monthly figures, or upload a CSV or Excel file and check them before anything is saved. Then use the web app or the Android app. Both show the same scores.</p>
        </div>
        <div className="shots">
          <img className="web" src="/shots/web-dashboard.jpg" width={1360} height={900} loading="lazy" alt="Web dashboard: Demo Software scores 43.7, Moderate, beside a bar for each of the seven risk dimensions" />
          <div className="phone" data-drift><img src="/shots/android-dashboard.jpg" width={540} height={1170} loading="lazy" alt="Android dashboard: Demo Manufacturing scores 50.4, High" /></div>
        </div>
        <p className="note">Screens from the app, showing synthetic companies.</p>
      </div>
    </section>
  );
}

function Trail() {
  return (
    <section className="lp-trail section" id="trail" aria-labelledby="trail-h">
      <div className="wrap grid">
        <div className="intro">
          <h2 id="trail-h" data-enter="head">Every run leaves a trail</h2>
          <p className="lede">Each step is recorded as it happens, including every AI call and every check. You can open the trace and follow a number back to where it came from.</p>
        </div>
        <ol data-trail>{trail.map((t) => <li key={t.title}><h3>{t.title}</h3><p>{t.text}</p></li>)}</ol>
      </div>
    </section>
  );
}

function Limits() {
  return (
    <section className="lp-limits section" id="limits" aria-labelledby="limits-h">
      <div className="wrap">
        <h2 id="limits-h" data-enter="head">What it won’t tell you</h2>
        <ul>{limits.map((l) => <li key={l.title} data-enter="rise"><h3>{l.title}</h3><p>{l.text}</p></li>)}</ul>
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer className="lp-foot on-dark">
      <div className="art"><Profile decorative /></div>
      <div className="wrap">
        <div className="call">
          <h2 data-enter="head">Run it on your own numbers</h2>
          <p className="lede">Sign in, or create an account on the same page. The source code is on GitHub.</p>
          <p className="acts"><Link className="lp-btn solid" to="/login">Open the platform</Link><a className="lp-btn line" href={REPO}>View the code</a></p>
        </div>
        <div className="base">
          <a className="lp-brand" href="#top"><BrandMark /> AI Business Risk</a>
          <nav aria-label="Footer"><ul>{sectionLinks.map((l) => <li key={l.href}><a href={l.href}>{l.label}</a></li>)}</ul></nav>
          <p className="fine">AI Business Risk is a decision-support tool. It is not investment or financial advice.</p>
        </div>
      </div>
    </footer>
  );
}

/** Public page at /welcome. Copy lives in landing/content.ts, motion in landing/motion.ts. */
export function LandingPage() {
  const root = useRef<HTMLDivElement>(null);
  useLandingMotion(root);
  return (
    <div className="lp" ref={root}>
      <a className="skip" href="#main">Skip to content</a>
      <Header />
      <main id="main" tabIndex={-1}>
        <Hero />
        <Score />
        <CodeAndAi />
        <Stress />
        <Product />
        <Trail />
        <Limits />
      </main>
      <Footer />
    </div>
  );
}
