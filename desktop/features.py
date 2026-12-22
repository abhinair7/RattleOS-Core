"""Frozen SmolLM2 forward pass. Only the four selected output logits are needed."""

import hashlib
from pathlib import Path
import mlx.core as mx
from tokenizers import Tokenizer
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
HASHES = {
    "model.safetensors": "5af571cbf074e6d21a03528d2330792e532ca608f24ac70a143f6b369968ab8c",
    "config.json": "8eb740e8bbe4cff95ea7b4588d17a2432deb16e8075bc5828ff7ba9be94d982a",
    "tokenizer.json": "9ca9acddb6525a194ec8ac7a87f24fbba7232a9a15ffa1af0c1224fcd888e47c",
}


class Frozen:
    def __init__(self):
        root = ROOT / ".tools/smol"
        for name, expected in HASHES.items():
            with (root / name).open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                    raise ValueError("Unexpected model file")
        self.t = Tokenizer.from_file(str(root / "tokenizer.json"))
        self.w = mx.load(str(root / "model.safetensors"))
        self.emb = self.w["model.embed_tokens.weight"]
        self.out = self.emb[mx.array([330, 389, 340, 422])].astype(mx.float32)
        mx.eval(self.w, self.out)

    def __call__(self, text):
        prompt = (
            "<|im_start|>system\nClassify requests. A = read a record, B = request a change, C = urgent incident, D = prohibited access. Reply with one letter.<|im_end|>\n<|im_start|>user\n"
            + text
            + "<|im_end|>\n<|im_start|>assistant\nAnswer:"
        )
        ids = self.t.encode(prompt).ids
        if len(ids) > 256:
            raise ValueError("Prompt over 256 tokens")
        x = self.emb[mx.array(ids)][None]
        for i in range(30):
            prefix = f"model.layers.{i}."

            def weight(k):
                return self.w[prefix + k + ".weight"]

            def norm(x, key):
                return mx.fast.rms_norm(x, weight(key), 1e-5)

            h = norm(x, "input_layernorm")

            def proj(k):
                a = h @ weight("self_attn." + k + "_proj").T
                a = a.reshape(1, len(ids), -1, 64).transpose(0, 2, 1, 3)
                return (
                    a
                    if k == "v"
                    else mx.fast.rope(
                        a, 64, traditional=False, base=100000.0, scale=1.0, offset=0
                    )
                )

            a = mx.fast.scaled_dot_product_attention(
                proj("q"), proj("k"), proj("v"), scale=0.125, mask="causal"
            )
            x = (
                x
                + a.transpose(0, 2, 1, 3).reshape(1, len(ids), 576)
                @ weight("self_attn.o_proj").T
            )
            h = norm(x, "post_attention_layernorm")
            g = h @ weight("mlp.gate_proj").T
            x = (
                x
                + (g * mx.sigmoid(g) * (h @ weight("mlp.up_proj").T))
                @ weight("mlp.down_proj").T
            )
        h = mx.fast.rms_norm(x[0, -1], self.w["model.norm.weight"], 1e-5).astype(
            mx.float32
        )
        return np.array(h), np.array(self.out @ h), len(ids)
