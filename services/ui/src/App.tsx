import { useState } from "react";
import { hasToken, setToken } from "./api";
import { AuthForm, ProfileForm, StartRun } from "./components/Forms";
import { History } from "./components/History";
import { RunView } from "./components/RunView";

type Tab = "start" | "profile" | "history" | "run";

export function App() {
  const [signedIn, setSignedIn] = useState(hasToken());
  const [tab, setTab] = useState<Tab>("start");
  const [runId, setRunId] = useState("");
  const [ideaId, setIdeaId] = useState<string>();
  const openRun = (id: string) => { setRunId(id); setTab("run"); };

  return (
    <main>
      <h1>Idea Generator with Go / No-Go</h1>
      {!signedIn ? <AuthForm onLogin={() => setSignedIn(true)} /> : (
        <>
          <nav>
            <button onClick={() => setTab("start")}>New</button>
            <button onClick={() => setTab("profile")}>Profile</button>
            <button onClick={() => { setIdeaId(undefined); setTab("history"); }}>History</button>
            {runId && <button onClick={() => setTab("run")}>Current run</button>}
            <button onClick={() => { setToken(""); setSignedIn(false); }}>Log out</button>
          </nav>
          {tab === "start" && <StartRun onStarted={openRun} />}
          {tab === "profile" && <ProfileForm />}
          {tab === "history" && <History initial={ideaId} />}
          {tab === "run" && <RunView runId={runId} onNewRun={openRun} onOpenIdea={(id) => { setIdeaId(id); setTab("history"); }} />}
        </>
      )}
      <footer>Decision support, not a prediction of success.</footer>
    </main>
  );
}
