from prometheus_client import Counter, Histogram

FETCH_TOTAL = Counter("tools_fetch_total", "Fetches by domain and outcome", ["domain", "outcome"])
CACHE_HITS = Counter("tools_cache_hits_total", "Cache hits", ["domain"])
BLOCKED_INJECTIONS = Counter("tools_blocked_injections_total", "Sentences removed by the sanitiser")
BLOCKED_DOMAINS = Counter("tools_blocked_domains_total", "Requests to hosts not on the allow-list")
ROBOTS_BLOCKED = Counter("tools_robots_blocked_total", "Requests refused by robots.txt", ["domain"])
BUDGET_EXCEEDED = Counter("tools_budget_exceeded_total", "Requests stopped by a run budget", ["kind"])
LLM_TOKENS = Counter("tools_llm_tokens_total", "LLM tokens", ["direction"])
LLM_COST = Counter("tools_llm_cost_usd_total", "LLM spend in USD")
FETCH_LATENCY = Histogram("tools_fetch_latency_seconds", "Upstream latency", ["domain"])
