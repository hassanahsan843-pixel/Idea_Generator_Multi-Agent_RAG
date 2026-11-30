# M7 Niche & Trend Analyst

Owner: Ahsan Khalid (24I-3073)

The analyst clusters the KB into **named niches**, builds **monthly time series**, labels each niche **rising / flat / saturated**, and produces the **gap list** used by M8 (ideation) and M9 (validation).

## Method

### Niches

- KMeans runs over the **product** card vectors. k is chosen by cosine silhouette from 25, 30, 35 and 40; the current run picked 40.
- Complaints and discussions then join their nearest niche centroid. Clustering everything together would split cards by writing style (chatty comments vs product taglines) instead of by topic.
- Niche names come from **c-TF-IDF**: one document per niche, so the top terms are the ones distinctive to that niche. Each name is prefixed with the niche's main taxonomy tag.

### Monthly series and trend

- **Series:** `launches` counts product cards and `mentions` counts complaint and discussion cards, per month.
- **Why the trend needs care:** scouts sample sources over different windows. Hacker News covers recent weeks, YC covers batches, and GitHub covers years. So the trend is computed **within each source**, on the niche's share of that source's cards per month (months with at least 10 cards). The per-source results are then combined, weighted by card count.
- **Labels:**
  - **rising:** growth of at least +50% between the last 6 months and the previous 6, with a positive slope;
  - **saturated:** a top-quartile number of products, growth under 10%, and products outnumbering complaints 3 to 1;
  - **flat:** everything else.

### Gaps

- A **need** is a complaint with a need phrase ("I wish there was…", "I'd pay for…", "is there a tool…") **and** a product noun (app, tool, service…).
- A need is **unmet** if its best cosine to any product card is in the bottom 40% of all needs. This is relative because bge-small cosines are compressed to about 0.6–0.75.
- Each gap carries the complaint **evidence ids** and the **closest existing products**, which gives competition context.
- GitHub feature requests are left out: they ask for features in one existing project, not for a new product.

## Current results (`eval/results/niches.md`)

- 2,603 cards fall into 40 niches: 13 rising, 22 flat, 5 saturated.
- 7 gaps were found. Examples:
  - a regex generator from highlighted text;
  - simpler Google Analytics email reports;
  - a standalone YouTube client with the enhancer extensions built in.

## Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /analyse` | Recompute (also runs as a daily CronJob) |
| `GET /niches?trend=rising` | Niches with size, trend, slope, product and complaint counts |
| `GET /niches/{id}` | One niche, with its monthly series, sample cards and gaps |
| `GET /gaps?niche_id=` | The ranked gap list for M8 and M9 |
| `POST /niches/match` | `{text, interests}` → the best-fitting niches, by voting over the 50 nearest cards |

## Known limits

- Gaps are limited by complaint volume: 544 complaint cards, all from Hacker News so far. Adding Reddit (once the keys are in) is the cheapest improvement.
- Trends on a few months of data are noisy. Treat "rising" as a hint for the Ideator, never as a score input on its own.
