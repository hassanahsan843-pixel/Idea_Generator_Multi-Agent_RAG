"""Writes train.ipynb. Edit the cells here, then run this file (a notebook is hard to review as JSON)."""

import json

from common_io import HERE

CELLS = [
    ("markdown", "# M10t: QLoRA training\nRuntime > Change runtime type > **T4 GPU**. Upload `train.jsonl`, "
                 "`val.jsonl`, `test.jsonl` in the Files panel, then Runtime > Run all."),
    ("code", "!pip install -q -U transformers peft trl bitsandbytes accelerate datasets\n!pip freeze | grep -E "
             "'^(transformers|peft|trl|bitsandbytes|accelerate|datasets|torch)==' | tee versions.txt"),
    ("code", """BASE = "Qwen/Qwen2.5-1.5B-Instruct"
SETTINGS = dict(lora_r=16, lora_alpha=32, lora_dropout=0.05, learning_rate=2e-4, epochs=3, batch_size=4,
                grad_accumulation=4, max_length=3072, seed=7)"""),
    ("code", """import json, time, torch
from datasets import load_dataset
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, set_seed

set_seed(SETTINGS["seed"])
tok = AutoTokenizer.from_pretrained(BASE)
bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16,
                         bnb_4bit_use_double_quant=True)
model = AutoModelForCausalLM.from_pretrained(BASE, quantization_config=bnb, device_map={"": 0})
data = load_dataset("json", data_files={"train": "train.jsonl", "val": "val.jsonl"})
test = [json.loads(l) for l in open("test.jsonl", encoding="utf-8")]
assert len(test) >= 60, "hand-check at least 60 test labels first"
longest = max(len(tok.apply_chat_template(r["messages"], tokenize=True, return_dict=False))
              for s in data for r in data[s])
print({s: len(data[s]) for s in data}, "test", len(test), "longest example (tokens)", longest)
assert longest <= SETTINGS["max_length"], "raise max_length so no label is cut off" """),
    ("code", """def predict(m, name):
    m.eval()
    out = []
    for r in test:
        msgs = [{"role": "system", "content": r["system"]}, {"role": "user", "content": r["user"]}]
        enc = tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt", return_dict=True).to(0)
        t = time.perf_counter()
        with torch.no_grad():
            g = m.generate(**enc, max_new_tokens=400, do_sample=False, pad_token_id=tok.eos_token_id)
        n_in = enc["input_ids"].shape[1]
        out.append({"id": r["id"], "content": tok.decode(g[0][n_in:], skip_special_tokens=True),
                    "latency_ms": int((time.perf_counter() - t) * 1000), "tokens_in": n_in,
                    "tokens_out": int(g.shape[1] - n_in)})
    with open(f"predictions_{name}.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(p) + "\\n" for p in out)
    print(name, len(out), "predictions")

predict(model, "base")"""),
    ("code", """from peft import LoraConfig
from trl import SFTConfig, SFTTrainer

lora = LoraConfig(r=SETTINGS["lora_r"], lora_alpha=SETTINGS["lora_alpha"], lora_dropout=SETTINGS["lora_dropout"],
                  task_type="CAUSAL_LM", target_modules="all-linear")

def split(r):  # prompt/completion form: the loss is computed on the assistant's JSON only
    return {"prompt": r["messages"][:-1], "completion": r["messages"][-1:]}

args = SFTConfig(output_dir="out", num_train_epochs=SETTINGS["epochs"], learning_rate=SETTINGS["learning_rate"],
                 per_device_train_batch_size=SETTINGS["batch_size"], per_device_eval_batch_size=1,
                 gradient_accumulation_steps=SETTINGS["grad_accumulation"], gradient_checkpointing=True,
                 eval_strategy="epoch", logging_steps=5, save_strategy="no", fp16=True,
                 max_length=SETTINGS["max_length"], report_to="none", seed=SETTINGS["seed"])
trainer = SFTTrainer(model=model, args=args, peft_config=lora, processing_class=tok,
                     train_dataset=data["train"].map(split, remove_columns=["messages"]),
                     eval_dataset=data["val"].map(split, remove_columns=["messages"]))
trainer.train()
log = [h for h in trainer.state.log_history if "eval_loss" in h]
json.dump({"base": BASE, "settings": SETTINGS, "val_loss_by_epoch": log}, open("training_log.json", "w"), indent=2)
print(log)"""),
    ("code", """predict(trainer.model, "finetuned")
trainer.model.save_pretrained("adapter")"""),
    ("code", """# Merge the adapter into a full-precision copy of the base model, then convert to GGUF Q4_K_M.
from peft import PeftModel
del trainer, model
torch.cuda.empty_cache()
full = AutoModelForCausalLM.from_pretrained(BASE, torch_dtype=torch.float16, device_map="cpu")
PeftModel.from_pretrained(full, "adapter").merge_and_unload().save_pretrained("merged")
tok.save_pretrained("merged")
!git clone -q --depth 1 https://github.com/ggml-org/llama.cpp
!pip install -q -r llama.cpp/requirements/requirements-convert_hf_to_gguf.txt
!python llama.cpp/convert_hf_to_gguf.py merged --outfile scorer-f16.gguf --outtype f16
!cmake -S llama.cpp -B llama.cpp/build > /dev/null
!cmake --build llama.cpp/build -j --target llama-quantize > /dev/null
!./llama.cpp/build/bin/llama-quantize scorer-f16.gguf scorer-q4_k_m.gguf Q4_K_M
!ls -lh scorer-q4_k_m.gguf"""),
    ("code", """!zip -q results.zip predictions_base.jsonl predictions_finetuned.jsonl training_log.json versions.txt
from google.colab import files
files.download("results.zip")
files.download("scorer-q4_k_m.gguf")  # do NOT commit this file; it goes to a release or model registry"""),
]


def notebook() -> dict:
    cells = []
    for kind, source in CELLS:
        cell = {"cell_type": kind, "metadata": {}, "source": source.strip().splitlines(keepends=True)}
        if kind == "code":
            cell.update(execution_count=None, outputs=[])
        cells.append(cell)
    return {"cells": cells, "nbformat": 4, "nbformat_minor": 5,
            "metadata": {"accelerator": "GPU", "kernelspec": {"name": "python3", "display_name": "Python 3"}}}


if __name__ == "__main__":
    (HERE / "train.ipynb").write_text(json.dumps(notebook(), indent=1) + "\n")
