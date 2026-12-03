import { useEffect, useState } from "react";
import { api } from "../api";
import { type IdeaRow, LABELS, type Verdict } from "../types";
import { VerdictCard } from "./VerdictCard";

export function History({ initial }: { initial?: string }) {
  const [ideas, setIdeas] = useState<IdeaRow[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [rows, setRows] = useState<any[]>([]);
  const [versions, setVersions] = useState<any[]>([]);
  const [card, setCard] = useState<Verdict | null>(null);
  const [error, setError] = useState("");

  const fail = (e: Error) => setError(e.message);
  const open = (id: string, version?: number) => {
    setError("");
    api("GET", `/ideas/${id}/versions`).then(setVersions).catch(fail);
    api<Verdict>("GET", `/ideas/${id}/verdict${version ? `?version=${version}` : ""}`).then(setCard).catch(fail);
  };
  useEffect(() => {
    api<IdeaRow[]>("GET", "/ideas").then(setIdeas).catch(fail);
    if (initial) open(initial);
  }, [initial]);

  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p.slice(-1), id]));

  return (
    <section>
      <div className="card">
        <h2>History</h2>
        {ideas.length === 0 && <p>No ideas yet.</p>}
        <ul>
          {ideas.map((i) => (
            <li key={i.id}>
              <input type="checkbox" aria-label={`compare ${i.title}`} checked={picked.includes(i.id)} onChange={() => toggle(i.id)} />
              <button className="link" onClick={() => open(i.id)}>{i.title}</button> v{i.latest_version} {i.latest_verdict} {i.latest_score}
            </li>
          ))}
        </ul>
        <button disabled={picked.length !== 2} onClick={() => api("GET", `/compare?ids=${picked.join(",")}`).then(setRows).catch(fail)}>
          Compare two ideas
        </button>
        {error && <p role="alert" className="bad">{error}</p>}
      </div>
      {rows.length === 2 && (
        <table className="card">
          <thead><tr><th>Dimension</th>{rows.map((r) => <th key={r.idea_id}>{r.title}<br />{r.verdict} {r.score}</th>)}</tr></thead>
          <tbody>
            {Object.keys(LABELS).map((d) => (
              <tr key={d}><td>{LABELS[d]}</td>{rows.map((r) => <td key={r.idea_id}>{r.dimensions[d]?.score ?? "-"}</td>)}</tr>
            ))}
          </tbody>
        </table>
      )}
      {versions.length > 0 && (
        <div className="card">
          <h3>Versions</h3>
          <ul>{versions.map((v) => (
            <li key={v.version}><button className="link" onClick={() => open(v.idea_id, v.version)}>Version {v.version}</button> {v.verdict} {v.score} {v.change_note}</li>
          ))}</ul>
        </div>
      )}
      {card && <VerdictCard verdict={card} />}
    </section>
  );
}
