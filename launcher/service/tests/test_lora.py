import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")
from tiny import small  # noqa: E402


def test_it_changes_nothing_before_and_learns_after():
    from service.training import lora

    model, tokenizer = small()
    ids = torch.tensor([[2, 3, 9, 10]])
    model.eval()
    before = model(ids).logits
    learns = lora.fit(model, ("c_attn",), rank=4)
    assert learns == 2 * (4 * 32 + 96 * 4) and torch.allclose(model.eval()(ids).logits, before)
    frozen = {n: p.detach().clone() for n, p in model.named_parameters() if not p.requires_grad}
    rows = [{"prompt": f"say it politely {x}", "answer": "please thanks", "group": x} for x in "abcdefgh"] * 3
    held = lora.parted(rows)[1][0]  # Its group was never trained on.
    asked = torch.tensor([tokenizer(held["prompt"])["input_ids"]])

    def says():
        out = asked
        for _ in range(3):
            out = torch.cat([out, model.eval()(out).logits[:, -1:].argmax(-1)], 1)
        return out[0, asked.shape[1] :].tolist()

    right = [*tokenizer("please thanks")["input_ids"], tokenizer.eos_token_id]
    assert says() != right
    seen = lora.train(model, tokenizer, list(rows), lora.Plan(rounds=8, rate=1e-2, gather=1))
    assert min(seen) < seen[0] and says() == right
    assert all(torch.equal(p, frozen[n]) for n, p in model.named_parameters() if not p.requires_grad)
    trained = model.eval()(ids).logits
    lora.merge(model)
    assert not any(isinstance(m, lora.Lora) for m in model.modules()) and torch.allclose(model(ids).logits, trained, atol=1e-4)


def test_only_the_answer_is_learned():
    from service.training import lora

    _, tokenizer = small()
    (b,) = lora.batches(tokenizer, [{"prompt": "say it", "answer": "please"}, {"prompt": "say it politely a", "answer": "thanks now"}], 2, 64, "cpu")
    assert b["labels"].tolist() == [[-100, -100, 6, 0, -100, -100, -100], [-100, -100, -100, -100, 7, 8, 0]]
    assert b["attention_mask"].sum(1).tolist() == [4, 7]


def test_one_group_stays_on_one_side():
    from service.training import lora

    learn, held = lora.parted([{"prompt": str(i), "answer": "x", "group": str(i % 6)} for i in range(60)])
    assert held and len(learn) + len(held) == 60 and not {r["group"] for r in learn} & {r["group"] for r in held}


def test_two_cards_learn_the_same_thing(tmp_path):
    """Two programs on this computer stand for two cards."""
    import pathlib
    import subprocess
    import sys

    from service.training import lora

    here = tmp_path / "two.py"
    here.write_text(f"""
import sys
sys.path.insert(0, {str(pathlib.Path(lora.__file__).parents[2])!r})
import torch, torch.distributed as dist
from transformers import GPT2Config, GPT2LMHeadModel
from service.training import lora
dist.init_process_group("gloo")
torch.manual_seed(dist.get_rank())  # They begin differently on purpose.
model = GPT2LMHeadModel(GPT2Config(vocab_size=20, n_positions=32, n_embd=16, n_layer=1, n_head=2, bos_token_id=0, eos_token_id=0))
for p in model.parameters(): dist.broadcast(p.data, 0)
lora.fit(model, ("c_attn",), rank=2, drop=0)
class Words:
    eos_token_id = 0
    def __call__(self, text, **more): return {{"input_ids": [2 + ord(c) % 17 for c in text]}}
rows = [{{"prompt": "ab" + c, "answer": "xy", "group": c}} for c in "abcdefghij"] * 2
seen = lora.train(model, Words(), rows, lora.Plan(rounds=3, rate=1e-2, size=2, gather=2))
learned = torch.cat([p.detach().flatten() for p in model.parameters() if p.requires_grad])
other = learned.clone(); dist.broadcast(other, 0)
assert torch.equal(other, learned) and min(seen) < seen[0], seen
""")
    done = subprocess.run([sys.executable, "-W", "ignore", "-m", "torch.distributed.run", "--nproc-per-node", "2", "--master-addr", "127.0.0.1", "--master-port", "29513", str(here)], capture_output=True, text=True, timeout=200)
    assert done.returncode == 0, done.stderr[-1500:]
