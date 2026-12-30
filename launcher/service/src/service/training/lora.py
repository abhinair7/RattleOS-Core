"""Fine-tuning a language model with LoRA, in plain PyTorch on a Hugging Face model, so that each step can be read. Train for a form or a tone, once
prompts and search weren't enough. Facts that change belong in the papers and not in the weights.

    python -m service.training.lora MODEL examples.jsonl OUT        with lines like {"prompt": "...", "answer": "...", "group": "customer 7"}
    torchrun --standalone --nproc-per-node 4 -m service.training.lora MODEL examples.jsonl OUT        on four cards at once"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import random
import sys
from typing import Any, Dict, Iterator, List, Sequence, Tuple

import torch
import torch.distributed as dist
from torch import nn


class Lora(nn.Module):
    """A layer that stays as it is, plus a small product of two matrices that learns. It begins at zero, so nothing changes before training."""

    def __init__(self, base: nn.Module, rank: int, alpha: float, drop: float) -> None:
        super().__init__()
        weight = base.weight
        # GPT-2 keeps its weights the other way around, in a layer called Conv1D.
        self.turned = type(base).__name__ == "Conv1D"
        wide, narrow = (weight.shape[0], weight.shape[1]) if self.turned else (weight.shape[1], weight.shape[0])
        self.base, self.scale, self.drop = base, alpha / rank, nn.Dropout(drop)
        self.down = nn.Parameter(torch.empty(rank, wide, device=weight.device, dtype=torch.float32))
        self.up = nn.Parameter(torch.zeros(narrow, rank, device=weight.device, dtype=torch.float32))
        nn.init.kaiming_uniform_(self.down, a=math.sqrt(5))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        small = self.drop(x).to(self.down.dtype) @ self.down.T @ self.up.T
        out: torch.Tensor = self.base(x)
        return out + (small * self.scale).to(out.dtype)

    def merged(self) -> nn.Module:
        change = self.up @ self.down * self.scale
        with torch.no_grad():
            self.base.weight += (change.T if self.turned else change).to(self.base.weight.dtype)
        return self.base


def fit(model: nn.Module, names: Sequence[str], rank: int = 8, alpha: float = 16, drop: float = 0.05) -> int:
    """Freezes the model and puts a small layer beside each one whose name ends like one of `names`. Returns how many numbers will learn."""
    for p in model.parameters():
        p.requires_grad_(False)
    for path, layer in list(model.named_modules()):
        if path.rsplit(".", 1)[-1] in names and hasattr(layer, "weight"):
            above, _, last = path.rpartition(".")
            setattr(model.get_submodule(above), last, Lora(layer, rank, alpha, drop))
    learns = sum(p.numel() for p in model.parameters() if p.requires_grad)
    if not learns:
        raise ValueError(f"No layer is called {' or '.join(names)}. Look at model.named_modules().")
    return learns


def merge(model: nn.Module) -> None:
    for path, layer in list(model.named_modules()):
        if isinstance(layer, Lora):
            above, _, last = path.rpartition(".")
            setattr(model.get_submodule(above), last, layer.merged())


def parted(rows: Sequence[Dict[str, str]], share: float = 0.1, seed: int = 0) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
    """Training and held-out examples. All of one group stay on one side, or near copies would make it look better than it is."""
    groups = sorted({r.get("group") or r["prompt"] for r in rows})
    if len(groups) < 2:
        raise ValueError("It takes examples from at least two groups to hold some out.")
    random.Random(seed).shuffle(groups)
    held = set(groups[: max(1, round(share * len(groups)))])
    return [r for r in rows if (r.get("group") or r["prompt"]) not in held], [r for r in rows if (r.get("group") or r["prompt"]) in held]


def batches(tokenizer: Any, rows: Sequence[Dict[str, str]], size: int, most: int, device: Any) -> Iterator[Dict[str, torch.Tensor]]:
    """Only the answer is learned. The prompt is read, and marked with -100 so that it doesn't count."""
    end = tokenizer.eos_token_id
    for start in range(0, len(rows), size):
        pairs = []
        for r in rows[start : start + size]:
            asked, said = tokenizer(r["prompt"])["input_ids"], [*tokenizer(r["answer"], add_special_tokens=False)["input_ids"], end]
            asked = asked[-max(1, most - len(said)) :]  # A long prompt loses its beginning, and the answer stays whole.
            pairs.append((asked + said, [-100] * len(asked) + said))
        long = max(len(ids) for ids, _ in pairs)
        yield {
            "input_ids": torch.tensor([ids + [end] * (long - len(ids)) for ids, _ in pairs], device=device),
            "labels": torch.tensor([marks + [-100] * (long - len(marks)) for _, marks in pairs], device=device),
            "attention_mask": torch.tensor([[1] * len(ids) + [0] * (long - len(ids)) for ids, _ in pairs], device=device),
        }


@dataclass
class Plan:
    rounds: int = 5
    rate: float = 2e-4
    size: int = 4
    gather: int = 4  # Batches that are added up before one step, for cards with little memory.
    most: int = 1024
    seed: int = 0


def loss(model: Any, tokenizer: Any, rows: Sequence[Dict[str, str]], plan: Plan) -> float:
    model.eval()
    device, whole, count = next(model.parameters()).device, 0.0, 0
    with torch.inference_mode():
        for b in batches(tokenizer, rows, plan.size, plan.most, device):
            n = int((b["labels"][:, 1:] != -100).sum())
            whole, count = whole + float(model(**b).loss) * n, count + n
    return whole / max(1, count)


def train(model: Any, tokenizer: Any, rows: Sequence[Dict[str, str]], plan: Plan) -> List[float]:
    """The loss on the held-out examples before training and after each round. It stops when that rises, and keeps the best state."""
    learn, held = parted(rows, seed=plan.seed)
    small = [p for p in model.parameters() if p.requires_grad]
    device, step = small[0].device, torch.optim.AdamW(small, lr=plan.rate, weight_decay=0.01)
    mine, cards = (dist.get_rank(), dist.get_world_size()) if dist.is_initialized() else (0, 1)
    if cards > 1:  # All begin with the same numbers.
        for p in small:
            dist.broadcast(p.data, 0)
    torch.manual_seed(plan.seed + mine)
    seen, best = [loss(model, tokenizer, held, plan)], [p.detach().clone() for p in small]
    for n in range(plan.rounds):
        model.train()
        random.Random(plan.seed + n).shuffle(learn)
        some = list(batches(tokenizer, learn, plan.size, plan.most, device))
        some = some[mine : len(some) - len(some) % cards : cards] or some  # The same number for each, or one would wait forever.
        for i, b in enumerate(some, 1):
            (model(**b).loss / plan.gather).backward()
            if i % plan.gather == 0 or i == len(some):
                for p in small if cards > 1 else ():
                    dist.all_reduce(p.grad)
                    p.grad /= cards
                nn.utils.clip_grad_norm_(small, 1.0)
                step.step()
                step.zero_grad(set_to_none=True)
        seen.append(loss(model, tokenizer, held, plan))
        if seen[-1] >= min(seen[:-1]):
            break
        best = [p.detach().clone() for p in small]
    with torch.no_grad():
        for p, was in zip(small, best):
            p.copy_(was)
    return seen


def main(name: str, examples: str, out: str) -> None:
    from transformers import AutoModelForCausalLM, AutoTokenizer

    rows = [json.loads(line) for line in Path(examples).read_text(encoding="utf-8").splitlines() if line.strip()]
    tokenizer, model = AutoTokenizer.from_pretrained(name), AutoModelForCausalLM.from_pretrained(name)
    card = int(os.environ.get("LOCAL_RANK", 0))
    if "LOCAL_RANK" in os.environ:
        dist.init_process_group("nccl" if torch.cuda.is_available() else "gloo")
    model.to(f"cuda:{card}" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() and "LOCAL_RANK" not in os.environ else "cpu")
    print(f"{fit(model, ('q_proj', 'v_proj', 'c_attn')):,} numbers learn")
    seen = train(model, tokenizer, rows, Plan())
    print("Held-out loss: " + ", ".join(f"{x:.3f}" for x in seen))
    if min(seen) >= seen[0]:
        sys.exit("Training made it no better, so nothing was saved.")
    if dist.is_initialized() and dist.get_rank():
        return  # One of them saves.
    merge(model)
    model.save_pretrained(out)
    tokenizer.save_pretrained(out)


if __name__ == "__main__":
    main(*sys.argv[1:4])
