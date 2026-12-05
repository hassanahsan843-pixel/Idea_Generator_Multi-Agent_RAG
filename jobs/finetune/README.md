# M10t Fine-tuning pipeline

Owner: Hussain Ali (data and training), Ahsan Khalid (serving). Model weights are never committed.

Run from this folder, with the repo's virtual environment (`pip install -e ../../libs/common`; step 1 also needs `pip install -e ../../libs/kbcore`).

| Step | Command | Output |
|---|---|---|
| 1. Build examples | `python build_dataset.py` | `data/examples.jsonl` |
| 2. Draft labels (needs `LLM_API_KEY` in `.env`; resumable) | `python label_draft.py` | `data/labelled.jsonl` |
| 3. Hand-check 30 each | `python review.py --who hussain` / `--who ahsan` | `checked_by` set |
| 4. Export | `python export.py` | `data/train.jsonl`, `val.jsonl`, `test.jsonl` |
| 5. Train (Colab T4) | `train.ipynb` | predictions, training log, GGUF |
| 6. Compare | `python eval.py --run-hosted` | `data/results.md` |

## Data

- 75 seed ideas (`data/ideas.txt`, drafted with an AI tool) x 6 dimensions = 450 examples.
- Evidence comes from the committed card snapshot, found with the knowledge base's own embedding and reranking
  models. Difference from live search: no sparse (BM25) fusion before reranking.
- Evidence amount and relevance are varied (`mix` field) so that low scores and abstentions occur.
- Split by idea, 80 / 20. Validation is also split by idea. Ideas found in `eval/verdict/` are excluded.
- Hand-checked labels are test rows only. Training labels are unchecked hosted-model drafts.
- The hosted model drafted the labels, so its agreement with the checked labels is biased upwards where a draft
  was accepted unchanged. Report this next to the comparison table.

## Settings and results

Planned: Qwen2.5-1.5B-Instruct, QLoRA, r=16, alpha=32, lr=2e-4, 3 epochs, batch 4 x 4 accumulation.
**Not trained yet.** After training, record `training_log.json`, `versions.txt` and `results.md` here.

Latency in the notebook is measured on a GPU. CPU latency of the served GGUF must be measured on the cluster.
