"""Size a model on real hardware, then write the files that serve it.

Facts come from two places: the model's own config.json and file sizes on Hugging Face, pinned to a commit, and the
hardware makers' spec sheets below. Times are floors from the roofline model (bytes read over memory bandwidth, or
operations over peak rate, whichever is slower). Real servers are slower, which is what the load test is for.

Whether something fits is not decided here. The Rattle kernel decides it: `admit_setup` for memory, and
`plan_fabric_placement` for memory, bandwidth and power together.
"""

import http.client
import json
import re
from pathlib import Path
import shlex

from infra import fence

GB = 10**9
MAX_PER_NODE = 8
COUNTS = (1, 2, 4, 8, 16, 32, 64)
NV = "https://www.nvidia.com/en-us/data-center/"
# Memory in GB, bandwidth in bytes a second, dense BF16 operations a second, watts, and the AWS machine that has eight.
HARDWARE = [
    dict(id="rubin", name="NVIDIA Rubin (HGX NVL8)", gb=288, bandwidth=22e12, flops=4.0e15, watts=None, aws=None, source=NV + "hgx/"),
    dict(id="b200", name="NVIDIA B200 SXM", gb=180, bandwidth=8e12, flops=2.25e15, watts=1000, aws="p6-b200.48xlarge", source=NV + "hgx/"),
    dict(id="h200", name="NVIDIA H200 SXM", gb=141, bandwidth=4.8e12, flops=0.9895e15, watts=700, aws="p5en.48xlarge", source=NV + "h200/"),
    dict(id="h100", name="NVIDIA H100 SXM", gb=80, bandwidth=3.35e12, flops=0.9895e15, watts=700, aws="p5.48xlarge", source=NV + "h100/"),
    dict(id="a100", name="NVIDIA A100 80GB SXM", gb=80, bandwidth=2.039e12, flops=0.312e15, watts=400, aws="p4de.24xlarge", source=NV + "a100/"),
    dict(id="mi300x", name="AMD MI300X", gb=192, bandwidth=5.3e12, flops=1.3074e15, watts=750, aws=None, source="https://www.amd.com/en/products/accelerators/instinct/mi300/mi300x.html"),
    dict(id="rtxpro6000", name="NVIDIA RTX PRO 6000", gb=96, bandwidth=1.792e12, flops=None, watts=600, aws=None, source="https://www.nvidia.com/en-us/products/workstations/professional-desktop-gpus/rtx-pro-6000/"),
    dict(id="l40s", name="NVIDIA L40S", gb=48, bandwidth=0.864e12, flops=0.36205e15, watts=350, aws="g6e.48xlarge", source=NV + "l40s/"),
]
WEIGHTS = {"published": None, "bf16": 2.0, "fp8": 1.0, "int4": 0.55}  # Bytes a parameter. 4-bit allows for scales.
KV = {"bf16": 2.0, "fp8": 1.0}
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}/(?!\.{1,2}$)[A-Za-z0-9._-]{1,95}")
LIMITS = {  # The least, the most and the usual value of every number that a plan takes.
    "prompt": (1, 10_000_000, 4096), "output": (1, 1_000_000, 512), "concurrency": (1, 100_000, 32),
    "itl_ms": (0.01, 60_000, 25), "ttft_ms": (0.1, 600_000, 500), "utilization": (0.1, 1.0, 0.9), "reserve_gb": (0, 64, 2), "watts": (1, 5000, 1200),
}


def fetch(path):
    """Read one public file from Hugging Face. Only the model's name leaves this computer."""
    for _ in range(3):
        connection = http.client.HTTPSConnection("huggingface.co", timeout=15)
        try:
            with fence.way("huggingface.co"):
                connection.connect()
            connection.request("GET", path, headers={"User-Agent": "RattleOS", "Accept": "application/json"})
            answer = connection.getresponse()
            data = answer.read(8_000_001)
            if answer.status in (301, 302, 307, 308) and (answer.getheader("Location") or "").startswith("/"):
                path = answer.getheader("Location")
                continue
        except OSError as error:
            raise ValueError(f"Hugging Face couldn't be reached: {error}") from None
        finally:
            connection.close()
        if answer.status in (401, 403, 404):
            raise ValueError("Hugging Face has no such public model, or its maker asks you to accept terms first.")
        if answer.status != 200 or len(data) > 8_000_000:
            raise ValueError(f"Hugging Face answered with status {answer.status}.")
        return json.loads(data)
    raise ValueError("Hugging Face kept redirecting.")


def model(repo, get=fetch):
    if not isinstance(repo, str) or not MODEL.fullmatch(repo):
        raise ValueError("Write the model as maker/name, as on Hugging Face.")
    about = get(f"/api/models/{repo}")
    revision = about.get("sha") or ""
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Hugging Face gave no commit for this model.")
    return architecture(repo, revision, get(f"/{repo}/raw/{revision}/config.json"), about.get("safetensors") or {})


def architecture(repo, revision, config, files):
    """What serving costs depend on, from a model's config."""
    c = {**config, **(config.get("text_config") or {})}
    try:
        layers, hidden, heads = (int(c[k]) for k in ("num_hidden_layers", "hidden_size", "num_attention_heads"))
        params = int(files["total"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("This model's config doesn't give its layers, heads or size, so it can't be planned.") from None
    if min(layers, hidden, heads, params) < 1:
        raise ValueError("This model's config has impossible sizes.")
    notes = []
    kinds = c.get("layer_types") or []
    window = c.get("sliding_window") or 0
    if len(kinds) != layers:
        kinds = ["sliding_attention" if window and c.get("use_sliding_window", True) else "full_attention"] * layers
    other = sorted({k for k in kinds if k not in ("full_attention", "sliding_attention")})
    if other:
        notes.append(f"Some layers are {', '.join(other)}. Their fixed state isn't counted.")
    if c.get("kv_lora_rank"):  # Multi-head latent attention keeps one compressed vector instead of keys and values.
        each, attention = c["kv_lora_rank"] + c.get("qk_rope_head_dim", 0), "MLA"
    else:
        groups = c.get("num_key_value_heads") or heads
        each = 2 * groups * (c.get("head_dim") or hidden // heads)
        attention = "MHA" if groups == heads else "MQA" if groups == 1 else f"GQA {heads}:{groups}"
    # Sparse attention finds its place by a small key of its own, kept beside the rest. Some layers use the one of the layer before.
    index = (c.get("index_head_dim") or 0) * (c["indexer_types"].count("full") if c.get("indexer_types") else layers)
    experts = next((c[k] for k in ("n_routed_experts", "num_local_experts", "num_experts") if c.get(k)), 0)
    used = c.get("num_experts_per_tok") or c.get("experts_per_token") or 0
    inside = 0
    if experts and used:
        width = c.get("moe_intermediate_size") or c.get("intermediate_size") or 0
        inside = 3 * hidden * width * experts * (layers - (c.get("first_k_dense_replace") or 0))
        if not 0 < inside < params:
            raise ValueError("This model's mixture of experts isn't laid out in a way that can be planned.")
    quantized = (c.get("quantization_config") or {}).get("quant_method")
    size = {"F64": 8, "F32": 4, "BF16": 2, "F16": 2, "F8_E4M3": 1, "I8": 1, "U8": 1}
    stored = files.get("totalFileSize") or sum(n * size.get(kind, 2) for kind, n in (files.get("parameters") or {}).items()) or params * 2
    return dict(
        repo=repo, revision=revision, kind=(config.get("architectures") or ["unknown"])[0], params=params, stored=int(stored), layers=layers,
        heads=heads, attention=attention, full=each * kinds.count("full_attention") + index, sliding=each * kinds.count("sliding_attention"), window=window,
        experts=experts, used=used, inside=inside, context=int(c.get("max_position_embeddings") or 0),
        precision=quantized or str(c.get("torch_dtype") or c.get("dtype") or "bf16"), notes=notes,
    )


def numbers(body):
    out = {}
    for name, (least, most, usual) in LIMITS.items():
        value = body.get(name, usual)
        if type(value) not in (int, float) or not least <= value <= most:
            raise ValueError(f"{name} has to be between {least:g} and {most:g}.")
        out[name] = value if name in ("itl_ms", "ttft_ms", "utilization", "reserve_gb") else int(value)
    for name, choices in (("weights", WEIGHTS), ("kv", KV)):
        out[name] = body.get(name, next(iter(choices)))
        if out[name] not in choices:
            raise ValueError(f"{name} has to be one of {', '.join(choices)}.")
    return out


def cache(m, tokens, scalar):
    """Bytes that one request of this length keeps in the KV cache."""
    return (m["full"] * tokens + m["sliding"] * min(tokens, m["window"] or tokens)) * scalar


def one(m, want, card, count, port):
    weights = int(m["stored"] if want["weights"] == "published" else m["params"] * WEIGHTS[want["weights"]])
    length, batch = want["prompt"] + want["output"], want["concurrency"]
    each = cache(m, length, KV[want["kv"]])
    share = m["used"] / m["experts"] if m["experts"] else 1
    routed = m["inside"] / m["params"]
    # A step reads every weight that some request in the batch needs, and every request's cache.
    touched = weights * (1 - routed * (1 - share) ** batch)
    read, working = touched + batch * each, 2 * m["params"] * (1 - routed * (1 - share))
    speed, rate = card["bandwidth"] * count, (card["flops"] or 0) * count
    step = max(read / speed, batch * working / rate if rate else 0)
    first = max(want["prompt"] * working / rate, weights / speed) if rate else None
    usable = int(card["gb"] * GB * want["utilization"])
    reserve = int(want["reserve_gb"] * GB)
    room = usable * count - weights - reserve * count
    # One request keeps a group busy while its prompt is read, and for its share of every step after. A real server does less.
    flow = want["output"] / (first + want["output"] * step / batch) if first else None
    per_weights, per_cache = -(-weights // count), -(-int(batch * each) // count) + reserve
    memory = port.call("admit_setup", 0, 0, 0, 0, per_weights, per_cache, usable) == 1
    floor = int(read / count / (want["itl_ms"] / 1000))
    whole = port.call("plan_fabric_placement", usable, per_weights + per_cache, int(card["bandwidth"]), floor, card["watts"] or 0, want["watts"], 0, 1) == 1
    why = None
    if m["heads"] % min(count, MAX_PER_NODE):
        why = f"{m['heads']} heads don't divide by {min(count, MAX_PER_NODE)}"
    elif not memory:
        why = "memory"
    elif card["watts"] and card["watts"] > want["watts"]:
        why = "power"
    elif not whole or step * 1000 > want["itl_ms"]:
        why = "ITL"
    elif first is not None and first * 1000 > want["ttft_ms"]:
        why = "TTFT"
    return dict(
        count=count, weights=per_weights, cache=int(batch * each) // count, usable=usable, spare=usable - per_weights - per_cache,
        most=max(0, int(room // each)) if each else None, itl_ms=step * 1000, ttft_ms=None if first is None else first * 1000, rate=batch / step, flow=flow,
        watts=card["watts"] and card["watts"] * count, bound="memory" if not rate or read / speed >= batch * working / rate else "compute",
        memory=memory, kernel=whole, ok=why is None, why=why,
    )


def plan(m, body, port):
    """For each kind of hardware, the fewest that do the job, or what stops the largest group."""
    want, rows = numbers(body), []
    if m["context"] and want["prompt"] + want["output"] > m["context"]:
        raise ValueError(f"This model takes {m['context']:,} tokens, and the prompt and output add up to {want['prompt'] + want['output']:,}.")
    for card in HARDWARE:
        tried = [one(m, want, card, count, port) for count in COUNTS]
        chosen = next((r for r in tried if r["ok"]), None) or next((r for r in reversed(tried) if r["memory"]), tried[-1])
        rows.append({**{k: card[k] for k in ("id", "name", "gb", "bandwidth", "flops", "source")}, **chosen, "tried": tried})
    return {"model": m, "want": want, "each": cache(m, want["prompt"] + want["output"], KV[want["kv"]]), "rows": rows}


PRICES, NEWEST = (Path(__file__).resolve().parent.parent / "infra" / name for name in ("prices.json", "models.json"))


def ways(body=None):
    """Paid by the token, rented or bought: what a month costs, and how busy a GPU has to be before it pays."""
    from .bases import ask as engine  # Here, since that module needs this one's neighbours first.

    prices = json.loads(PRICES.read_text())
    if body is None:
        return {"prices": prices, "newest": json.loads(NEWEST.read_text()), "hardware": [{"id": c["id"], "name": c["name"], "watts": c["watts"]} for c in HARDWARE if c["id"] in prices["rent"]]}
    keys = ("read", "write", "speed", "busy", "gpus", "read_price", "write_price", "rent", "price", "years", "watts", "power", "care")
    if any(type(body.get(k)) not in (int, float) for k in keys):
        raise ValueError("Every field needs a number.")
    return engine("meter", {k: body[k] for k in keys})


def emit(m, body, hardware, count, port):
    """The files that serve this plan. Nothing is started, and nothing is bought."""
    want, card = numbers(body), next((c for c in HARDWARE if c["id"] == hardware), None)
    if not card or count not in COUNTS:
        raise ValueError("Pick a row of the plan.")
    row = one(m, want, card, count, port)
    if not row["memory"]:
        raise ValueError("The kernel doesn't admit this plan: it needs more memory than there is.")
    inside, nodes = min(count, MAX_PER_NODE), max(1, count // MAX_PER_NODE)
    length, name = want["prompt"] + want["output"], re.sub(r"[^a-z0-9]+", "-", m["repo"].split("/")[1].lower()).strip("-")[:40]
    vllm = ["vllm", "serve", m["repo"], "--revision", m["revision"], "--tensor-parallel-size", inside]
    vllm += ["--pipeline-parallel-size", nodes] if nodes > 1 else []
    vllm += ["--max-model-len", length, "--max-num-seqs", want["concurrency"], "--gpu-memory-utilization", want["utilization"], "--enable-prefix-caching"]
    vllm += ["--kv-cache-dtype", "fp8"] if want["kv"] == "fp8" else []
    sglang = ["python3", "-m", "sglang.launch_server", "--model-path", m["repo"], "--revision", m["revision"], "--tp-size", inside]
    sglang += ["--pp-size", nodes] if nodes > 1 else []
    sglang += ["--context-length", length, "--max-running-requests", want["concurrency"], "--mem-fraction-static", want["utilization"]]
    sglang += ["--kv-cache-dtype", "fp8_e4m3"] if want["kv"] == "fp8" else []
    if want["weights"] == "bf16":
        vllm += ["--dtype", "bfloat16"]
        sglang += ["--dtype", "bfloat16"]
    line = lambda words: " \\\n  ".join(re.split(r" (?=--)", " ".join(shlex.quote(str(w)) for w in words)))
    head = f"# {m['repo']} at {m['revision'][:12]} on {count} x {card['name']}.\n"
    if want["weights"] in ("fp8", "int4"):
        head += f"# Planned for {want['weights']} weights. Point this at a checkpoint that is already quantized that way.\n"
    here = "# Listens on this machine only. Put a proxy that checks who is asking in front of it.\n"
    files = {
        "vllm.sh": f"#!/bin/bash\n{head}{here}set -euo pipefail\nexec {line([*vllm, '--host', '127.0.0.1', '--port', 8000])}\n",
        "sglang.sh": f"#!/bin/bash\n{head}{here}set -euo pipefail\nexec {line([*sglang, '--host', '127.0.0.1', '--port', 30000])}\n",
        "plan.json": json.dumps({"model": m, "want": want, "hardware": hardware, "count": count, "result": row}, indent=2) + "\n",
    }
    if nodes == 1:
        files["job.sbatch"] = f"#!/bin/bash\n{head}#SBATCH --job-name={name}\n#SBATCH --nodes=1\n#SBATCH --ntasks=1\n#SBATCH --gres=gpu:{count}\n#SBATCH --exclusive\n#SBATCH --output=%x-%j.log\nset -euo pipefail\nsrun {line([*vllm, '--host', '127.0.0.1', '--port', 8000])}\n"
        kind = "amd.com/gpu" if hardware == "mi300x" else "nvidia.com/gpu"
        files["k8s.yaml"] = kubernetes(head, name, kind, count, [str(w) for w in vllm[1:]])
    if card["aws"] and nodes == 1:
        files["main.tf"] = terraform(head, name, card["aws"], count)
    return files


def kubernetes(head, name, kind, count, words):
    q = json.dumps
    args = "\n".join(f"            - {q(w)}" for w in [*words, "--host", "0.0.0.0", "--port", "8000"])
    return f"""{head}# Set the image to a version you have tested, by digest. The key comes from a secret that you make first:
#   kubectl create secret generic {name}-key --from-literal=key="$(openssl rand -hex 32)"
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {name}
spec:
  replicas: 1
  strategy: {{type: Recreate}}
  selector:
    matchLabels: {{app: {name}}}
  template:
    metadata:
      labels: {{app: {name}}}
    spec:
      containers:
        - name: vllm
          image: vllm/vllm-openai@sha256:REPLACE_WITH_A_TESTED_DIGEST
          command: ["vllm"]
          args:
{args}
          env:
            - name: VLLM_API_KEY
              valueFrom:
                secretKeyRef: {{name: {name}-key, key: key}}
          ports:
            - containerPort: 8000
          readinessProbe:
            httpGet: {{path: /health, port: 8000}}
            periodSeconds: 10
            failureThreshold: 180
          resources:
            limits: {{{q(kind)}: {count}}}
          volumeMounts:
            - {{name: shm, mountPath: /dev/shm}}
      volumes:
        - name: shm
          emptyDir: {{medium: Memory}}
---
apiVersion: v1
kind: Service
metadata:
  name: {name}
spec:
  selector: {{app: {name}}}
  ports:
    - port: 8000
"""


def terraform(head, name, machine, count):
    return f"""{head}# {machine} has eight GPUs, and this plan uses {count}. Read `terraform plan` before you apply it: this machine costs a lot by the hour.
terraform {{
  required_providers {{
    aws = {{ source = "hashicorp/aws" }}
  }}
}}

variable "region" {{ type = string }}
variable "subnet_id" {{ type = string }}
variable "ami_id" {{
  type        = string
  description = "An image with the GPU driver that you have tested"
}}

provider "aws" {{ region = var.region }}

data "aws_subnet" "chosen" {{ id = var.subnet_id }}

# Nothing may connect in. Reach it through Session Manager or your own network.
resource "aws_security_group" "gpu" {{
  name_prefix = "{name}-"
  vpc_id      = data.aws_subnet.chosen.vpc_id
  egress {{
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }}
}}

resource "aws_instance" "gpu" {{
  ami                    = var.ami_id
  instance_type          = "{machine}"
  subnet_id              = var.subnet_id
  vpc_security_group_ids = [aws_security_group.gpu.id]
  metadata_options {{ http_tokens = "required" }}
  root_block_device {{
    volume_size = 500
    volume_type = "gp3"
    encrypted   = true
  }}
  tags = {{ Name = "{name}" }}
}}

output "instance_id" {{ value = aws_instance.gpu.id }}
"""
