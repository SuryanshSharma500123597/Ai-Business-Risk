import { useState } from "react";
import { Link } from "react-router-dom";
import { BrandMark } from "../components/BrandMark";
import { scoreTone, titleCase } from "../lib/format";
import "./landing.css";

// Names mirror backend/risk_engine/registry.py DIMENSIONS. Starting values are an illustration only.
const DIMENSIONS = [
  { name: "Financial strength", short: "Financial", start: 70 },
  { name: "Market and price exposure", short: "Market", start: 55 },
  { name: "Operational", short: "Operational", start: 40 },
  { name: "Concentration", short: "Concentration", start: 25 },
  { name: "Credit", short: "Credit", start: 35 },
  { name: "Liquidity", short: "Liquidity", start: 45 },
  { name: "Macroeconomic exposure", short: "Macro", start: 50 },
];

function point(index: number, radius: number): [number, number] {
  const angle = (index / DIMENSIONS.length) * Math.PI * 2 - Math.PI / 2;
  return [200 + Math.cos(angle) * radius, 200 + Math.sin(angle) * radius];
}
const ring = (radius: (i: number) => number) => DIMENSIONS.map((_, i) => point(i, radius(i)).join(",")).join(" ");

/** The live element: move the seven dimensions, watch the shape and the equal-weight average. */
function ProfileTool() {
  const [values, setValues] = useState(() => DIMENSIONS.map((d) => d.start));
  const composite = values.reduce((sum, v) => sum + v, 0) / values.length;
  const tone = scoreTone(composite);
  return (
    <div className="lp-tool" data-ui>
      <figure>
        <svg viewBox="0 0 400 400" role="img" aria-label={`Illustrative seven-dimension profile, average ${composite.toFixed(1)}`}>
          <polygon className="lp-outer" points={ring(() => 180)} />
          <polygon className="lp-mid" points={ring(() => 120)} />
          <polygon className="lp-inner" points={ring(() => 60)} />
          <polygon className={`lp-shape ${tone}`} points={ring((i) => 12 + (values[i] ?? 0) * 1.68)} />
        </svg>
        <figcaption>
          <output className={tone}>{composite.toFixed(1)}</output>
          {titleCase(tone)} risk, out of 100
        </figcaption>
      </figure>
      <fieldset>
        <legend>Shape a company</legend>
        {DIMENSIONS.map((d, i) => (
          <label key={d.name}>
            <span>{d.short}</span>
            <input
              type="range"
              min={0}
              max={100}
              aria-label={d.name}
              value={values[i]}
              onChange={(e) => setValues(values.map((v, j) => (j === i ? Number(e.target.value) : v)))}
            />
          </label>
        ))}
        <p>An illustration with equal weights, not a real company.</p>
      </fieldset>
    </div>
  );
}

function Shot({ name, alt, width, height }: { name: string; alt: string; width: number; height: number }) {
  return (
    <figure className="lp-shot" data-ui>
      <img src={`/shots/${name}.jpg`} alt={alt} width={width} height={height} />
    </figure>
  );
}

export function LandingPage() {
  return (
    <div className="lp">
      <header className="lp-bar">
        <Link to="/welcome" className="lp-brand">
          <BrandMark />
          AI Business Risk
        </Link>
        <nav aria-label="Page">
          <a href="#product">Product</a>
          <a href="#tools">Tools</a>
          <a href="#how">How it works</a>
          <Link to="/login" className="lp-btn">
            Sign in
          </Link>
        </nav>
      </header>

      <main>
        <section className="lp-hero">
          <div className="lp-hero-text">
            <h1>Find the weak side</h1>
            <p>Score a company&apos;s business risk across seven dimensions, see what drives it, then stress it.</p>
            <Link to="/login" className="lp-btn lp-btn-big">
              Open the platform
            </Link>
          </div>
          <ProfileTool />
        </section>

        <section className="lp-show" id="product">
          <h2>One score, seven reasons</h2>
          <p>The composite score never stands alone. Each dimension is shown beside it.</p>
          <div className="lp-disc">
            <Shot name="profile" width={965} height={401} alt="App screen: composite risk score 47.3, Moderate, beside a seven-sided dimension profile" />
          </div>
          <Shot name="dimensions" width={965} height={393} alt="App screen: table of dimension scores, severity, weight and contribution" />
          <p className="lp-note">Screens from the app, showing a synthetic demo company.</p>
        </section>

        <section className="lp-tools" id="tools">
          <h2>Dig in, then push back</h2>
          <article className="lp-tile lp-amber">
            <h3>Top risk factors</h3>
            <p>The metrics behind the result, with their values, scores and severity.</p>
            <Shot name="factors" width={965} height={470} alt="App screen: top risk factors table" />
          </article>
          <article className="lp-tile lp-teal">
            <h3>What-if simulation</h3>
            <p>Change growth, costs or collection days and compare with the unchanged path. Simulated, not forecast.</p>
            <Shot name="whatif" width={965} height={571} alt="App screen: what-if simulation form" />
          </article>
          <article className="lp-tile lp-coral">
            <h3>The whole portfolio</h3>
            <p>Every company&apos;s latest score placed on the same four-band scale.</p>
            <Shot name="portfolio" width={965} height={292} alt="App screen: companies placed on the risk scale with a bar chart" />
          </article>
        </section>

        <section className="lp-how" id="how">
          <h2>From ledger to decision</h2>
          <ol>
            <li>
              <h3>Bring the data</h3>
              <p>Enter monthly financials by hand, or generate a synthetic company to explore.</p>
            </li>
            <li>
              <h3>Run the analysis</h3>
              <p>A deterministic engine computes the scores. Language models are optional and never set them.</p>
            </li>
            <li>
              <h3>Stress the result</h3>
              <p>Run scenarios, see which thresholds break, and check the run trace.</p>
            </li>
          </ol>
        </section>

        <section className="lp-cta">
          <h2>Start with one company</h2>
          <p>Sign in, or create an account on the same page.</p>
          <Link to="/login" className="lp-btn lp-btn-big">
            Open the platform
          </Link>
        </section>
      </main>

      <footer className="lp-foot">
        <p>AI Business Risk is a decision-support tool. It is not investment or financial advice.</p>
      </footer>
    </div>
  );
}
