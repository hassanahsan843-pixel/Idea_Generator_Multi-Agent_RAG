import { useState } from "react";
import { type Change, LABELS, type Verdict } from "../types";

interface Props {
  verdict: Verdict;
  onChallenge?: (dimension: string) => void;
  onApply?: (change: Change) => void;
}

const tone: Record<string, string> = { GO: "good", PIVOT: "warn", "NO-GO": "bad", INSUFFICIENT_EVIDENCE: "muted" };

export function VerdictCard({ verdict: v, onChallenge, onApply }: Props) {
  const [open, setOpen] = useState<string | null>(null);
  const insufficient = v.verdict === "INSUFFICIENT_EVIDENCE";
  return (
    <article className="card" aria-label="Verdict card">
      <header>
        <h2 className={tone[v.verdict]}>{v.verdict.replace("_", " ")}</h2>
        <span className="chip">{v.stability}</span>
        <span>Score {v.score} / 100</span>
        <span>Confidence {Math.round(v.confidence * 100)}%</span>
        <span>Version {v.version}</span>
        {v.cache_hit && <span className="chip">cache hit</span>}
      </header>
      <ul>{v.reasons.map((r) => <li key={r}>{r}</li>)}</ul>

      {insufficient && (
        <section className="missing">
          <h3>What is missing</h3>
          <ul>{v.missing.map((m) => <li key={m}>{m}</li>)}</ul>
          <p>No verdict is guessed without enough evidence.</p>
        </section>
      )}

      <h3>Gates</h3>
      <ul className="gates">
        {Object.entries(v.gates).map(([name, state]) => (
          <li key={name} className={state === "pass" ? "good" : state === "fail" ? "bad" : "muted"}>
            {name}: {state}
            {v.gate_messages[name] && <small> {v.gate_messages[name]}</small>}
          </li>
        ))}
      </ul>

      <h3>Six scores</h3>
      <table>
        <thead><tr><th>Dimension</th><th>Score (0-5)</th><th>Weight</th><th>Confidence</th><th>Evidence</th><th /></tr></thead>
        <tbody>
          {v.scores.map((s) => (
            <tr key={s.dimension} className={s.dimension === v.weakest_dimension ? "weakest" : ""}>
              <td>{LABELS[s.dimension] ?? s.dimension}<small>{s.reason}</small></td>
              <td>{s.score}</td>
              <td>{v.weights[s.dimension]}</td>
              <td>{Math.round(s.confidence * 100)}%</td>
              <td>
                {s.evidence_ids.length === 0 && <em>none (abstained)</em>}
                {s.evidence_ids.map((id) => (
                  <button key={id} className="link" onClick={() => setOpen(open === id ? null : id)}>{id}</button>
                ))}
                {open && s.evidence_ids.includes(open) && <Quote id={open} verdict={v} />}
              </td>
              <td>{onChallenge && s.evidence_ids.length > 0 && <button onClick={() => onChallenge(s.dimension)}>Challenge</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {v.adjustments.length > 0 && <><h3>Challenge adjustments</h3><ul>{v.adjustments.map((a) => <li key={a}>{a}</li>)}</ul></>}
      {(v.sensitivity.flips?.length ?? 0) > 0 && (
        <>
          <h3>What flips it ({v.sensitivity.flipped} of {v.sensitivity.runs} runs)</h3>
          <ul>{v.sensitivity.flips!.map((f) => <li key={f.change}>{f.change} → {f.new_verdict} ({f.new_score})</li>)}</ul>
        </>
      )}
      {v.what_would_make_go.length > 0 && (
        <>
          <h3>What would make this GO?</h3>
          <ul>
            {v.what_would_make_go.map((c) => (
              <li key={c.change}>
                {c.change} {c.new_score !== null && <strong>→ {c.new_verdict} ({c.new_score})</strong>}
                {onApply && c.dimension && <button onClick={() => onApply(c)}>Apply</button>}
              </li>
            ))}
          </ul>
        </>
      )}
    </article>
  );
}

function Quote({ id, verdict }: { id: string; verdict: Verdict }) {
  const e = verdict.evidence?.[id];
  if (!e) return <blockquote>Quote not stored for {id}.</blockquote>;
  // Only web links are clickable: evidence URLs come from fetched pages.
  const safe = /^https?:\/\//i.test(e.url);
  return <blockquote>{e.quote} {safe && <a href={e.url} target="_blank" rel="noopener noreferrer">source</a>}</blockquote>;
}
