import { useState } from "react";
import type { Pending } from "../types";

export function ApprovalDialog({ pending, onDecide }: { pending: Pending; onDecide: (d: "approved" | "declined") => void }) {
  return (
    <div className="overlay">
      <div role="dialog" aria-modal="true" aria-label="Approval needed" className="dialog">
        <h3>Approval needed</h3>
        <p>{pending.message}</p>
        <button onClick={() => onDecide("approved")}>Approve</button>
        <button onClick={() => onDecide("declined")}>Decline</button>
      </div>
    </div>
  );
}

export function QuestionBox({ pending, onAnswer }: { pending: Pending; onAnswer: (text: string) => void }) {
  const [text, setText] = useState("");
  return (
    <form className="card" onSubmit={(e) => { e.preventDefault(); if (text.trim()) onAnswer(text.trim()); }}>
      <label>{pending.text}<input value={text} onChange={(e) => setText(e.target.value)} maxLength={2000} /></label>
      <button type="submit">Answer</button>
    </form>
  );
}
