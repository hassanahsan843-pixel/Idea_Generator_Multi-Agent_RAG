import { useEffect, useState } from "react";
import { api, setToken } from "../api";
import type { Profile } from "../types";

export function AuthForm({ onLogin }: { onLogin: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const go = async (path: string) => {
    setError("");
    try {
      const res = await api("POST", path, { email, password });
      setToken(res.token);
      onLogin();
    } catch (e) { setError((e as Error).message); }
  };
  return (
    <form className="card" onSubmit={(e) => { e.preventDefault(); void go("/auth/login"); }}>
      <h2>Sign in</h2>
      <label>Email<input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
      <label>Password (8+ characters)<input type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} /></label>
      {error && <p role="alert" className="bad">{error}</p>}
      <button type="submit">Log in</button>
      <button type="button" onClick={() => void go("/auth/register")}>Create account</button>
    </form>
  );
}

const list = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

export function ProfileForm() {
  const [p, setP] = useState<Profile | null>(null);
  const [skills, setSkills] = useState("");
  const [interests, setInterests] = useState("");
  const [note, setNote] = useState("");
  useEffect(() => {
    api<Profile>("GET", "/profile").then((x) => { setP(x); setSkills(x.skills.join(", ")); setInterests(x.interests.join(", ")); })
      .catch((e) => setNote(e.message));
  }, []);
  if (!p) return <p>{note || "Loading profile…"}</p>;
  const num = (k: "hours_per_week" | "weeks_available" | "team_size", label: string) => (
    <label>{label}<input type="number" min={0} value={p[k]} onChange={(e) => setP({ ...p, [k]: Number(e.target.value) })} /></label>
  );
  const save = async () => {
    setNote("");
    try {
      const { version: _v, ...rest } = p as Profile & { user_id?: string };
      const { user_id: _u, ...body } = rest as typeof rest & { user_id?: string };
      const saved = await api<Profile>("PUT", "/profile", { ...body, skills: list(skills), interests: list(interests) });
      setP(saved);
      setNote(`Saved (profile version ${saved.version}).`);
    } catch (e) { setNote((e as Error).message); }
  };
  return (
    <form className="card" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <h2>Your profile</h2>
      <label>Skills (comma separated)<input value={skills} onChange={(e) => setSkills(e.target.value)} /></label>
      <label>Interests<input value={interests} onChange={(e) => setInterests(e.target.value)} /></label>
      {num("hours_per_week", "Hours per week")}
      {num("weeks_available", "Weeks available")}
      {num("team_size", "Team size")}
      <label>Compute<select value={p.compute} onChange={(e) => setP({ ...p, compute: e.target.value })}>
        <option value="laptop">laptop</option><option value="free_gpu">free GPU</option><option value="paid">paid</option>
      </select></label>
      <label>Goal<select value={p.goal} onChange={(e) => setP({ ...p, goal: e.target.value })}>
        <option value="startup">startup</option><option value="portfolio">portfolio</option><option value="course_project">course project</option>
      </select></label>
      <button type="submit">Save</button>
      {note && <p role="status">{note}</p>}
    </form>
  );
}

export function StartRun({ onStarted }: { onStarted: (runId: string) => void }) {
  const [idea, setIdea] = useState("");
  const [wish, setWish] = useState("");
  const [deep, setDeep] = useState(false);
  const [error, setError] = useState("");
  const start = async (path: string, body: unknown) => {
    setError("");
    try { onStarted((await api(`POST`, path, body)).run_id); } catch (e) { setError((e as Error).message); }
  };
  return (
    <div>
      <form className="card" onSubmit={(e) => { e.preventDefault(); void start("/validate", { idea_text: idea }); }}>
        <h2>Validate my idea</h2>
        <label>Describe it: who is it for and what problem does it solve?
          <textarea required minLength={3} maxLength={5000} rows={4} value={idea} onChange={(e) => setIdea(e.target.value)} />
        </label>
        <button type="submit">Validate</button>
      </form>
      <form className="card" onSubmit={(e) => { e.preventDefault(); void start("/discover", { niche_wish: wish || null, deep }); }}>
        <h2>Discover ideas</h2>
        <label>Niche (optional)<input maxLength={300} value={wish} onChange={(e) => setWish(e.target.value)} /></label>
        <label className="row"><input type="checkbox" checked={deep} onChange={(e) => setDeep(e.target.checked)} /> Deep search (asks before spending)</label>
        <button type="submit">Discover</button>
      </form>
      {error && <p role="alert" className="bad">{error}</p>}
    </div>
  );
}
