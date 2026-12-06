import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { describeError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { BrandMark } from "../components/BrandMark";
import { Loading } from "../components/ui";

/** Mirrors backend/app/security.py validate_password_strength (the server stays authoritative). */
export function passwordProblem(password: string): string | null {
  if (password.length < 8) return "Use at least 8 characters.";
  if (password.length > 128) return "Use at most 128 characters.";
  if (!/[A-Z]/.test(password)) return "Include an uppercase letter.";
  if (!/[a-z]/.test(password)) return "Include a lowercase letter.";
  if (!/[0-9]/.test(password)) return "Include a digit.";
  return null;
}

const PASSWORD_RULES: [string, (p: string) => boolean][] = [
  ["8 to 128 characters", (p) => p.length >= 8 && p.length <= 128],
  ["An uppercase letter", (p) => /[A-Z]/.test(p)],
  ["A lowercase letter", (p) => /[a-z]/.test(p)],
  ["A digit", (p) => /[0-9]/.test(p)],
];

export function LoginPage() {
  const { status, signIn, signUp } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (status === "loading") return <Loading label="Restoring your session" />;
  if (status === "authenticated") {
    const from = (location.state as { from?: string } | null)?.from;
    return <Navigate to={from && from !== "/login" ? from : "/"} replace />;
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (mode === "register") {
      const problem = passwordProblem(password);
      if (problem) {
        setError(problem);
        return;
      }
    }
    setBusy(true);
    try {
      if (mode === "login") await signIn(email.trim(), password);
      else await signUp(email.trim(), password);
      navigate("/", { replace: true });
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-wrap">
      <aside className="auth-side">
        <Link to="/welcome" className="brand">
          <BrandMark />
          AI Business Risk
        </Link>
        <h1>Know where a company is exposed</h1>
        <p>
          Risk intelligence and stress testing. A decision-support tool: not investment or financial
          advice.
        </p>
      </aside>
      <div className="auth-card">
        <h2>{mode === "login" ? "Sign in" : "Create an account"}</h2>
        <form onSubmit={onSubmit} noValidate>
          <div className="field">
            <label htmlFor="email">Email</label>
            <input
              id="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="password">Password</label>
            <div className="input-with-action">
              <input
                id="password"
                type={showPassword ? "text" : "password"}
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                required
                aria-describedby={mode === "register" ? "password-rules" : undefined}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <button type="button" className="btn small" aria-pressed={showPassword} onClick={() => setShowPassword((v) => !v)}>
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
            {mode === "register" && (
              <ul className="rules" id="password-rules">
                {PASSWORD_RULES.map(([label, met]) => (
                  <li key={label} className={met(password) ? "met" : undefined}>
                    {label}
                    <span className="sr-only">{met(password) ? " (met)" : " (not yet met)"}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          {error && (
            <div className="state error" role="alert" style={{ marginBottom: "0.85rem" }}>
              {error}
            </div>
          )}
          <button type="submit" className="btn primary" style={{ width: "100%" }} disabled={busy || !email || !password}>
            {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Register"}
          </button>
        </form>
        <p className="small muted" style={{ marginTop: "1rem", marginBottom: 0 }}>
          {mode === "login" ? "No account yet? " : "Already registered? "}
          <button
            type="button"
            className="btn small"
            onClick={() => {
              setMode(mode === "login" ? "register" : "login");
              setError(null);
            }}
          >
            {mode === "login" ? "Create an account" : "Sign in instead"}
          </button>
        </p>
      </div>
    </div>
  );
}
