# ADR-004: A small hand-written state machine for the orchestrator, with run state in Redis

- **Status:** Accepted (2026-12-02)
- **Context:**
  - Validate and Discover must pause for the user (a clarifying question, a budget approval) and continue later,
    possibly after the orchestrator pod restarted.
  - Every step must be traced, budgeted and replayable from the trace.
- **Options:**
  1. An agent framework graph (for example LangGraph) with its own checkpointing.
  2. A hand-written state machine: one function per state, the whole run saved as JSON in Redis after each step.
  3. A job queue (Celery) with one task per step.
- **Decision:** Option 2 (`services/orchestrator/src/graph.py`). `/answer` and `/approve` change the state and call
  `advance` again. Server-sent events read the run's event list from Redis.
- **Why:**
  - The workflows are fixed and short (about six states each), so a framework adds more concepts than it saves.
  - Resuming after a restart is just loading the JSON; no framework-specific checkpoint format.
  - Every external call goes through one place (`backends.py`), which records the input and output. The replay CLI
    re-runs a stored run from those records without any model or network.
  - 37 unit tests run the real state machine against fake services in about 2 seconds.
- **Cost:**
  - We wrote retry, timeout and locking code ourselves (and fixed a race in `/approve` found by a test).
  - Adding a new workflow means writing new state functions; there is no visual graph editor.
  - One orchestrator replica: concurrent work on the same run is serialised by an in-process lock only.
- **AI use:** code, tests and this record drafted with Claude Code. Not yet reviewed by us.
