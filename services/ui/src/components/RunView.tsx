import { useEffect, useState } from "react";
import { api, follow } from "../api";
import type { Change, Run, TraceEvent, Verdict } from "../types";
import { ApprovalDialog, QuestionBox } from "./Dialogs";
import { VerdictCard } from "./VerdictCard";

export function RunView({ runId, onNewRun, onOpenIdea }: { runId: string; onNewRun: (id: string) => void; onOpenIdea: (id: string) => void }) {
  const [run, setRun] = useState<Run | null>(null);
  const [events, setEvents] = useState<TraceEvent[]>([]);
  const [card, setCard] = useState<Verdict | null>(null);
  const [note, setNote] = useState("");

  useEffect(() => {
    const abort = new AbortController();
    let stopped = false;
    setRun(null); setEvents([]); setCard(null); setNote("");
    follow(runId, (e) => setEvents((old) => [...old.slice(-200), e]), abort.signal).catch(() => {});
    const poll = async () => {
      while (!stopped) {
        try {
          const r = await api<Run>("GET", `/runs/${runId}`);
          if (stopped) return;
          setRun(r);
          if (r.state === "DONE" || r.state === "FAILED") {
            if (r.kind === "validate" && r.result) setCard(r.result);
            return;
          }
        } catch (e) {
          setNote((e as Error).message);
        }
        await new Promise((ok) => setTimeout(ok, 1000));
      }
    };
    void poll();
    return () => { stopped = true; abort.abort(); };
  }, [runId]);

  const act = async (fn: () => Promise<unknown>) => {
    setNote("");
    try { await fn(); } catch (e) { setNote((e as Error).message); }
  };

  const challenge = (dimension: string) => act(async () => {
    const res = await api("POST", `/ideas/${card!.idea_id}/challenge`, { dimension, version: card!.version });
    setNote(res.explanation);
    if (res.verdict) setCard(res.verdict);
  });
  const apply = (c: Change) => act(async () => {
    const res = await api("POST", `/ideas/${card!.idea_id}/whatif`, { version: card!.version, dimension: c.dimension, change: c.change });
    onNewRun(res.run_id);
  });

  const traces = events.filter((e) => e.type === "trace");
  const cost = traces.reduce((a, e) => a + (e.cost_usd ?? 0), 0);
  const tokens = traces.reduce((a, e) => a + (e.tokens_in ?? 0) + (e.tokens_out ?? 0), 0);

  return (
    <section>
      <h2>Run {runId}: {run?.state ?? "starting"}</h2>
      {note && <p role="status" className="note">{note}</p>}
      {run?.error && <p role="alert" className="bad">{run.error.message}</p>}
      {run?.pending?.type === "question" && (
        <QuestionBox pending={run.pending} onAnswer={(answer) => act(() => api("POST", `/runs/${runId}/answer`, { question_id: run.pending!.id, answer }))} />
      )}
      {run?.pending?.type === "approval" && (
        <ApprovalDialog pending={run.pending} onDecide={(decision) => act(() => api("POST", `/runs/${runId}/approve`, { decision }))} />
      )}

      {card && <VerdictCard verdict={card} onChallenge={challenge} onApply={apply} />}

      {run?.kind === "discover" && run.result && (
        <div className="card">
          <h3>Ranked ideas ({run.result.rounds} debate round(s))</h3>
          <ol>
            {run.result.ideas.map((i: any) => (
              <li key={i.idea_id}>
                <button className="link" onClick={() => onOpenIdea(i.idea_id)}>{i.title}</button> <strong>{i.verdict}</strong> ({i.score}, {i.stability})
                <p>{i.text}</p><small>{i.reason}</small>
              </li>
            ))}
          </ol>
          {run.result.dropped.length > 0 && (
            <details><summary>Dropped ideas ({run.result.dropped.length})</summary>
              <ul>{run.result.dropped.map((d: any) => <li key={d.title + d.round}>{d.title}: {d.reason}</li>)}</ul>
            </details>
          )}
        </div>
      )}

      <div className="card" aria-label="Live agent panel">
        <h3>Agents at work</h3>
        <p>Spend: ${cost.toFixed(4)} · {tokens} tokens</p>
        <ul className="log">
          {events.filter((e) => e.type === "trace" || e.type === "state").slice(-30).map((e, i) => (
            <li key={i}>{e.type === "state" ? `state → ${e.state}` : `${e.agent}: ${e.tool ?? e.kind}${e.latency_ms ? ` (${e.latency_ms} ms)` : ""}`}</li>
          ))}
        </ul>
      </div>
    </section>
  );
}
