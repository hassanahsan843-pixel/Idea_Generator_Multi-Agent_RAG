# ADR-005: One scoring contract for live scorers and fine-tuning data

- **Status:** Accepted (2026-12-05)
- **Context:**
  - The fine-tuned scorer (M10) must be asked at run time exactly what it was trained on.
  - Every score must cite evidence ids from the retrieved set; a score without one is an abstention.
- **Options:**
  1. Separate prompts for training and serving, kept in step by hand.
  2. One module (`libs/common/common/scoring.py`) that builds the prompts and checks the reply, imported by M9 at
     run time and by `jobs/finetune` when building the dataset.
- **Decision:** Option 2. The dataset builder also reuses M9's feature code, so features are computed identically.
- **Why (found while drafting labels, 2026-12-05):**
  - The hosted model often cited `card_x` or `x` instead of `card_x#c0`. The strict check treated these as invented,
    and 59 of the first 73 drafted labels were 0. We now map a bare card id to that card's retrieved chunks
    (ids not in the retrieved set are still dropped). The same bug would have hit the live system.
  - For feasibility, learning and risk the model abstained when the retrieved posts were not about the idea, although
    these dimensions depend mostly on the computed features. A one-sentence hint now tells it to score from the features.
  - Zero labels fell from 81% (59/73) to 50% (15/30) after the id fix; the hint is measured on the full run.
  - Because the fix is in the shared module, the live scorers got it at the same time as the training data.
- **Cost:**
  - A change to the prompt means rebuilding the dataset and re-drafting labels (about three days on the free tier).
  - Accepting bare card ids is slightly looser: it cites every retrieved chunk of that card.
- **AI use:** code and this record drafted with Claude Code; the problem was found by inspecting drafted labels.
  Not yet reviewed by us.
