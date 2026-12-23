"""Growing: what holds this computer back now, how many copies a load needs, and the patterns that large companies found.

Readings follow Brendan Gregg's USE method: for each resource, how much is used and what is waiting. The number of copies comes
from a simulation in the Rust engine (engine/src/queue.rs). The patterns are files to start from. Nothing here starts, buys or
changes anything by itself.
"""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import urllib.request

from . import placement
from .bases import ENGINE
from .toolbox import find, said

GB = 1e9


# What holds this computer back


def memory():
    """How much memory is taken, and whether the system is short of it."""
    if sys.platform == "darwin":
        total = int(said(("sysctl", "-n", "hw.memsize"), 4) or 0)
        free = re.search(r"free percentage: (\d+)", said(("memory_pressure", "-Q"), 6) or "")
        level = (said(("sysctl", "-n", "kern.memorystatus_vm_pressure_level"), 4) or "").strip()
        swap = re.search(r"used = ([\d.]+)M", said(("sysctl", "-n", "vm.swapusage"), 4) or "")
        return {"total": total, "used": 1 - int(free[1]) / 100 if free else None, "short": level in ("2", "4"), "swap": float(swap[1]) * 2**20 if swap else 0}
    facts = {m[1]: int(m[2]) * 1024 for m in re.finditer(r"(\w+):\s+(\d+) kB", Path("/proc/meminfo").read_text())}
    waits = re.search(r"some avg10=([\d.]+)", Path("/proc/pressure/memory").read_text()) if Path("/proc/pressure/memory").exists() else None
    return {"total": facts["MemTotal"], "used": 1 - facts["MemAvailable"] / facts["MemTotal"], "short": bool(waits and float(waits[1]) > 10), "swap": facts["SwapTotal"] - facts["SwapFree"]}


def models():
    try:
        with urllib.request.urlopen(f"{placement.OLLAMA}/api/ps", timeout=2) as answer:
            return [{"name": m["name"], "size": m.get("size", 0), "graphics": m.get("size_vram", 0)} for m in json.loads(answer.read(4_000_000)).get("models") or []]
    except (OSError, ValueError):
        return []


def now(folder):
    """Each resource, with how full it is, what waits for it and what would lift the limit. The tightest comes first."""
    with ThreadPoolExecutor(2) as pool:
        held, running = pool.submit(memory), pool.submit(models)
        held, running = held.result(), running.result()
    cores, load, disk = os.cpu_count() or 1, os.getloadavg()[0], shutil.disk_usage(folder)
    size = lambda v: f"{v / 2**30:.1f} GB" if v < 100 * 2**30 else f"{v / 2**30:,.0f} GB"
    rows = [
        {"id": "processor", "name": "Processor", "used": min(1.0, load / cores), "waits": max(0.0, load - cores) / cores,
         "says": f"{load:.1f} of {cores} cores busy over the last minute" + (f", and work for {load - cores:.1f} more is waiting" if load > cores else ""),
         "lift": "Spread the work over more processes, or move it to another machine."},
        {"id": "memory", "name": "Memory", "used": held["used"], "waits": 1.0 if held["short"] else 0.0,
         "says": f"{size(held['total'] * (held['used'] or 0))} of {size(held['total'])} taken" + (f". {size(held['swap'])} was moved to disk" if held["swap"] > 2**30 else ""),
         "lift": "Use a smaller or 4-bit model, close what you don't use, or serve the model from another machine."},
        {"id": "disk", "name": "Disk space", "used": disk.used / disk.total if disk.total else None, "waits": 1.0 if disk.free < 5e9 else 0.0,
         "says": f"{size(disk.free)} free of {size(disk.total)}", "lift": "Remove models you don't use, or keep them on another disk."},
    ]
    spilled = [m for m in running if m["size"] and m["graphics"] < 0.98 * m["size"]]
    if running:
        rows.append({"id": "models", "name": "AI models", "used": None, "waits": 1.0 if spilled else 0.0,
                     "says": f"{', '.join(m['name'] for m in running)} in memory, {size(sum(m['size'] for m in running))}" + (f". {spilled[0]['name']} doesn't fit in graphics memory, which slows every answer" if spilled else ""),
                     "lift": "Pick a model that fits in graphics memory whole."})
    for r in rows:
        r["state"] = "bad" if r["waits"] > 0 else "warn" if (r["used"] or 0) >= 0.85 else "ok"
    rows.sort(key=lambda r: (-r["waits"], -(r["used"] or 0)))
    return {"rows": rows, "limit": rows[0]["id"] if rows[0]["state"] != "ok" else None}


def copies(body):
    """How many copies of a server a load needs."""
    if not ENGINE.is_file():
        raise ValueError("The data engine isn't built here. Run make engine.")
    asked = {k: body.get(k) for k in ("rate", "mean", "spread", "target")}
    done = subprocess.run([str(ENGINE), "scale"], input=json.dumps(asked).encode(), capture_output=True, timeout=60)
    answer = json.loads(done.stdout)
    if done.returncode:
        raise ValueError(answer["error"])
    return answer


# Patterns. `sign` is what you notice, `unless` is when to leave it. Each source is the company's own account.

COMPOSE = "# {name}, for one machine. Start it with: docker compose up\n# Every port listens on this computer only.\n"
KUBE = "# {name}, for a cluster. Look first with: kubectl diff -f {file}\n# Then: kubectl apply -f {file}\n"

PATTERNS = [
    dict(id="copies", name="Copies behind one door", sign="One server is busy, and waiting takes longer than the work", who="Google", when="2003 to 2015", source="https://research.google/pubs/large-scale-cluster-management-at-google-with-borg/", paper="Large-scale cluster management at Google with Borg",
         story="Google ran each service as many small copies, and a system called Borg placed them on machines and replaced the ones that died. Kubernetes came from that work.",
         does="Runs several copies of your server and shares the work between them. When they are busy, more start.", unless="The server keeps something in its own memory that the next request needs. Move that to a database first.",
         files={
             "compose.yaml": COMPOSE + """services:
  door:
    image: nginx:1.30.9
    ports: ["127.0.0.1:8080:80"]
    volumes: ["./nginx.conf:/etc/nginx/nginx.conf:ro"]
    depends_on: [app]
  app:
    image: ${APP_IMAGE:?Set APP_IMAGE to your own image}
    deploy:
      replicas: 3
    restart: unless-stopped
""",
             "nginx.conf": """events {}
http {
  resolver 127.0.0.11 valid=5s;   # Docker's own names, looked up again so that new copies are found.
  upstream app {
    zone app 64k;
    least_conn;                   # The copy with the least to do gets the next request.
    server app:8000 resolve;
  }
  server {
    listen 80;
    location / {
      proxy_pass http://app;
      proxy_next_upstream error timeout;
      proxy_set_header Host $host;
      proxy_buffering off;        # Lets a model's answer through word by word.
    }
  }
}
""",
             "k8s.yaml": KUBE + """apiVersion: apps/v1
kind: Deployment
metadata: {name: app}
spec:
  selector: {matchLabels: {app: app}}
  template:
    metadata: {labels: {app: app}}
    spec:
      containers:
        - name: app
          image: YOUR_IMAGE
          ports: [{containerPort: 8000}]
          resources: {requests: {cpu: 500m, memory: 512Mi}, limits: {memory: 512Mi}}
          readinessProbe: {httpGet: {path: /health, port: 8000}}
---
apiVersion: v1
kind: Service
metadata: {name: app}
spec:
  selector: {app: app}
  ports: [{port: 80, targetPort: 8000}]
---
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata: {name: app}
spec:
  scaleTargetRef: {apiVersion: apps/v1, kind: Deployment, name: app}
  minReplicas: 2
  maxReplicas: 20
  metrics:
    - type: Resource
      resource: {name: cpu, target: {type: Utilization, averageUtilization: 70}}
---
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata: {name: app}
spec:
  minAvailable: 1
  selector: {matchLabels: {app: app}}
"""}),
    dict(id="log", name="One log that everyone reads", sign="Every system sends data to every other, and each new one means more pipes", who="LinkedIn", when="2010", source="https://kafka.apache.org/documentation/#design", paper="The design of Apache Kafka",
         story="LinkedIn had a separate pipeline between each pair of systems. They replaced them with one log: systems write what happened once, and any number of others read it at their own pace. That became Kafka.",
         does="Keeps events in order and on disk, so that a slow or new reader catches up by itself and nothing is lost when one stops.", unless="You have one writer and one reader. A table in your database does the same job with less to run.",
         files={
             "compose.yaml": COMPOSE + """services:
  kafka:
    image: apache/kafka:4.4.0
    ports: ["127.0.0.1:9092:9092"]
    volumes: ["log:/var/lib/kafka/data"]
    environment:
      KAFKA_NODE_ID: 1
      KAFKA_PROCESS_ROLES: broker,controller
      KAFKA_LISTENERS: PLAINTEXT://:9092,CONTROLLER://:9093
      KAFKA_ADVERTISED_LISTENERS: PLAINTEXT://localhost:9092
      KAFKA_CONTROLLER_LISTENER_NAMES: CONTROLLER
      KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT
      KAFKA_CONTROLLER_QUORUM_VOTERS: 1@localhost:9093
      KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR: 1    # One machine has nowhere to put a second copy.
      KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR: 1
      KAFKA_TRANSACTION_STATE_LOG_MIN_ISR: 1
      KAFKA_LOG_DIRS: /var/lib/kafka/data
    restart: unless-stopped
volumes:
  log: {}
""",
             "events.py": '''"""Write and read events. Needs: pip install confluent-kafka"""
import json
import sys

from confluent_kafka import Consumer, Producer

SERVER = "localhost:9092"


def write(topic, key, event):
    """Events with the same key stay in order. It returns once the log has the event."""
    failed = []
    producer = Producer({"bootstrap.servers": SERVER, "enable.idempotence": True})
    producer.produce(topic, key=key, value=json.dumps(event), on_delivery=lambda error, _: error and failed.append(error))
    if producer.flush(10) or failed:
        raise RuntimeError(f"The event wasn't written: {failed or 'no answer'}")


def read(topic, name):
    """Each `name` gets every event once, from where it left off. An event counts as read only after your work with it is done."""
    consumer = Consumer({"bootstrap.servers": SERVER, "group.id": name, "auto.offset.reset": "earliest", "enable.auto.commit": False})
    consumer.subscribe([topic])
    try:
        while True:
            message = consumer.poll(1.0)
            if message is None or message.error():
                continue
            yield json.loads(message.value())
            consumer.commit(message)
    finally:
        consumer.close()


if __name__ == "__main__":
    if sys.argv[1:] == ["write"]:
        write("orders", "order-1", {"order": 1, "status": "shipped"})
    else:
        for event in read("orders", "example"):
            print(event)
'''}),
    dict(id="cache", name="A cache in front of the database", sign="The database answers the same questions over and over", who="Facebook", when="2013", source="https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala", paper="Scaling Memcache at Facebook",
         story="A page at Facebook needed hundreds of small lookups. They kept the answers in memory in front of the database, and wrote about the two hard parts: old answers, and many readers asking for the same missing one at once.",
         does="Keeps answers in memory for a short time. One caller fetches a missing answer while the others wait for it.", unless="An answer that is a few seconds old would do harm, such as a balance. Or the slow part is one missing index: add that first.",
         files={
             "compose.yaml": COMPOSE + """services:
  cache:
    image: valkey/valkey:9.2.2-alpine
    ports: ["127.0.0.1:6379:6379"]
    # When memory is full, the answers that were used least go first. Nothing here is the only copy.
    command: ["valkey-server", "--maxmemory", "512mb", "--maxmemory-policy", "allkeys-lfu", "--save", ""]
    restart: unless-stopped
""",
             "cached.py": '''"""Answers from the cache, or from `work` when there is none. Needs: pip install valkey"""
import json
import random
import secrets
import time

import valkey

store = valkey.Valkey(host="localhost", port=6379, decode_responses=True)
RELEASE = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) end return 0"


def cached(key, work, seconds=30):
    for _ in range(100):
        held = store.get(key)
        if held is not None:
            return json.loads(held)
        mine = secrets.token_hex(8)
        if store.set(f"lock:{key}", mine, nx=True, ex=10):  # Only one caller does the work.
            try:
                answer = work()
                # Not all at the same moment, or they would all be fetched again together.
                store.set(key, json.dumps(answer), ex=max(1, int(seconds * random.uniform(0.9, 1.1))))
                return answer
            finally:
                store.eval(RELEASE, 1, f"lock:{key}", mine)
        time.sleep(0.05)
    return work()  # The one that held the lock is slow or gone.


def changed(key):
    """Call this right after the database changed."""
    store.delete(key)
'''}),
    dict(id="shards", name="Split the database", sign="One database is full or can't keep up with writes, even on a large machine", who="YouTube", when="2010", source="https://vitess.io/docs/overview/history/", paper="The history of Vitess",
         story="YouTube's MySQL could no longer take all writes on one machine. They split the tables over many, with a layer in front that finds the right one. That became Vitess.",
         does="Puts each customer's rows on one of several machines, found by a key. Queries for one customer touch one machine.", unless="You haven't yet tried a larger machine, better indexes and copies for reading. Splitting is hard to undo.",
         files={
             "compose.yaml": COMPOSE + """# This uses Citus, which splits PostgreSQL in the same way.
x-node: &node
  image: citusdata/citus:15.0.0-pg17
  environment: {POSTGRES_PASSWORD: "${POSTGRES_PASSWORD:?Set a password}", PGPASSWORD: "${POSTGRES_PASSWORD}"}
  restart: unless-stopped
  healthcheck: {test: ["CMD-SHELL", "pg_isready -U postgres"], interval: 5s, retries: 20}
services:
  front:
    <<: *node
    ports: ["127.0.0.1:5432:5432"]
  one: {<<: *node}
  two: {<<: *node}
""",
             "split.sql": """-- Run this once on `front`, after all three have started. Every table that is joined often gets the same key.
SELECT citus_set_coordinator_host('front', 5432);
SELECT citus_add_node('one', 5432);
SELECT citus_add_node('two', 5432);

CREATE TABLE orders (customer bigint NOT NULL, id bigint NOT NULL, placed timestamptz NOT NULL DEFAULT now(), total numeric NOT NULL, PRIMARY KEY (customer, id));
SELECT create_distributed_table('orders', 'customer');

-- This should name one machine only:
EXPLAIN SELECT sum(total) FROM orders WHERE customer = 42;
"""}),
    dict(id="serving", name="Serve a model to many people", sign="Answers get slower as soon as several people ask at once", who="Seoul National University and UC Berkeley", when="2022 and 2023", source="https://arxiv.org/abs/2309.06180", paper="Efficient Memory Management for Large Language Model Serving with PagedAttention",
         story="Orca let new questions join a batch at every step instead of waiting for the whole batch to end. vLLM then kept the model's working memory in small pages, so that far more questions fit at once.",
         does="Runs an open model behind an OpenAI-style address, takes in questions continuously and reuses the part that prompts share.", unless="One person uses it. Ollama on this computer is simpler. This needs an NVIDIA graphics card and Linux.",
         files={
             "compose.yaml": COMPOSE + """# Needs an NVIDIA card and its container toolkit.
services:
  model:
    image: vllm/vllm-openai:v0.35.0
    command: ["--model", "${MODEL:-Qwen/Qwen3-8B}", "--enable-prefix-caching", "--gpu-memory-utilization", "0.9", "--max-model-len", "16384"]
    environment: {VLLM_API_KEY: "${VLLM_API_KEY:?Make one with: openssl rand -hex 32}"}
    ports: ["127.0.0.1:8000:8000"]
    volumes: ["models:/root/.cache/huggingface"]
    ipc: host
    deploy: {resources: {reservations: {devices: [{driver: nvidia, count: all, capabilities: [gpu]}]}}}
    healthcheck: {test: ["CMD", "curl", "-f", "http://localhost:8000/health"], interval: 10s, start_period: 10m}
    restart: unless-stopped
volumes:
  models: {}
"""}),
    dict(id="training", name="Train on many graphics cards", sign="A model or its training doesn't fit on one card, or takes weeks", who="Meta and Google", when="2016 to 2023", source="https://arxiv.org/abs/2304.11277", paper="PyTorch FSDP: Experiences on Scaling Fully Sharded Data Parallel",
         story="Google built TensorFlow to spread training over many machines. Meta did the same for PyTorch, and later split the model itself over the cards, so that one larger than a card's memory can be trained.",
         does="Splits the model and the data over all cards. It saves its state, so training goes on after a machine fails.", unless="Your data fits in a table. Train that in Databases on this computer, in seconds.",
         files={
             "train.py": '''"""Train over all cards. One machine: torchrun --nproc-per-node=gpu train.py
More machines: torchrun --nnodes=2 --nproc-per-node=gpu --rdzv-backend=c10d --rdzv-endpoint=FIRST_MACHINE:29500 train.py
"""
import os
from pathlib import Path

import torch
import torch.distributed as dist
import torch.distributed.checkpoint as checkpoint
from torch.distributed.checkpoint.state_dict import get_state_dict, set_state_dict
from torch.distributed.fsdp import fully_shard

FOLDER, STEPS, EVERY = Path("checkpoints"), 1000, 100


def main():
    dist.init_process_group("nccl")
    card = int(os.environ["LOCAL_RANK"])
    torch.cuda.set_device(card)
    torch.manual_seed(0)
    # Put your own model and data here.
    layer = lambda: torch.nn.TransformerEncoderLayer(512, 8, 2048, batch_first=True)
    model = torch.nn.Sequential(*[layer() for _ in range(6)]).cuda()
    for block in model:  # Each layer is split by itself, so only one has to be whole at a time.
        fully_shard(block)
    fully_shard(model)
    steps = torch.optim.AdamW(model.parameters(), lr=3e-4)
    first = 0
    saved = sorted(FOLDER.glob("step-*/.metadata")) if FOLDER.exists() else []
    if saved:
        parts = dict(zip(("model", "steps"), get_state_dict(model, steps)))
        checkpoint.load(parts, checkpoint_id=saved[-1].parent)
        set_state_dict(model, steps, model_state_dict=parts["model"], optim_state_dict=parts["steps"])
        first = int(saved[-1].parent.name.split("-")[1])
    torch.manual_seed(1000 * (first + 1) + dist.get_rank())  # Every card sees other data.
    for step in range(first + 1, STEPS + 1):
        batch = torch.randn(8, 128, 512, device="cuda")
        with torch.autocast("cuda", dtype=torch.bfloat16):
            loss = torch.nn.functional.mse_loss(model(batch), batch)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        steps.step()
        steps.zero_grad(set_to_none=True)
        if step % EVERY == 0:
            checkpoint.save(dict(zip(("model", "steps"), get_state_dict(model, steps))), checkpoint_id=FOLDER / f"step-{step:08}")
            if dist.get_rank() == 0:
                print(f"Step {step}, loss {loss.item():.4f}", flush=True)
    dist.destroy_process_group()


if __name__ == "__main__":
    main()
''',
             "job.sbatch": """#!/bin/bash
# For a Slurm cluster: sbatch job.sbatch
#SBATCH --job-name=train
#SBATCH --nodes=2
#SBATCH --ntasks-per-node=1
#SBATCH --gpus-per-node=8
#SBATCH --requeue
#SBATCH --output=%x-%j.log
set -euo pipefail
export HEAD=$(scontrol show hostnames "$SLURM_JOB_NODELIST" | head -n 1)
srun bash -c 'torchrun --nnodes="$SLURM_NNODES" --nproc-per-node=8 --max-restarts=3 --rdzv-id="$SLURM_JOB_ID" --rdzv-backend=c10d --rdzv-endpoint="$HEAD:29500" train.py'
"""}),
]
BY_ID = {p["id"]: p for p in PATTERNS}


def patterns():
    return [{**p, "files": list(p["files"])} for p in PATTERNS]


def files(ident):
    p = BY_ID.get(ident)
    if not p:
        raise ValueError("There is no such pattern.")
    return {name: text.replace("{name}", p["name"]).replace("{file}", name) if text.startswith("# {name}") else text for name, text in p["files"].items()}


# Containers and clusters, only to read


def lines(text):
    out = []
    for line in (text or "").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def running():
    """What Docker and the chosen Kubernetes cluster run now. None where the tool isn't installed or doesn't answer."""
    def docker():
        if not find("docker"):
            return {"installed": False, "rows": None}
        text = said(("docker", "ps", "--all", "--no-trunc", "--format", "{{json .}}"), 10)
        rows = None if text is None else [{"name": c.get("Names"), "image": c.get("Image"), "state": c.get("State"), "says": c.get("Status")} for c in lines(text)]
        return {"installed": True, "rows": rows}

    def cluster():
        if not find("kubectl"):
            return {"installed": False, "rows": None, "name": None}
        name = (said(("kubectl", "config", "current-context"), 6) or "").strip() or None
        text = name and said(("kubectl", "get", "deployments,statefulsets,daemonsets", "--all-namespaces", "--output", "json", "--request-timeout=8s"), 12)
        if not text:
            return {"installed": True, "rows": None, "name": name}
        rows = []
        for item in json.loads(text).get("items", []):
            state = item.get("status", {})
            daemon = item["kind"] == "DaemonSet"
            rows.append({"name": item["metadata"]["name"], "space": item["metadata"].get("namespace"), "kind": item["kind"],
                         "wanted": state.get("desiredNumberScheduled", 0) if daemon else item.get("spec", {}).get("replicas", 1), "ready": state.get("numberReady" if daemon else "readyReplicas", 0) or 0})
        return {"installed": True, "rows": rows, "name": name}

    with ThreadPoolExecutor(2) as pool:
        one, two = pool.submit(docker), pool.submit(cluster)
        return {"docker": one.result(), "cluster": two.result()}


class Scale:
    def __init__(self, home, exports, terminal):
        self.home, self.exports, self.terminal = Path(home), Path(exports), terminal

    def view(self):
        return {**now(self.home), "patterns": patterns()}

    def do(self, body):
        what = body.get("do")
        if what == "copies":
            return copies(body)
        if what == "running":
            return running()
        if what == "files":
            return {"files": files(body.get("id"))}
        if what in ("write", "start"):
            made, place = files(body.get("id")), self.exports / f"scale-{body['id']}"
            place.mkdir(parents=True, exist_ok=True)
            kept = []
            for name, text in made.items():
                # What a person changed there stays.
                if (place / name).exists() and (place / name).read_text() != text:
                    kept.append(name)
                else:
                    (place / name).write_text(text)
            if what == "start":
                if "compose.yaml" not in made:
                    raise ValueError("This one starts on the machines with the graphics cards.")
                if not find("docker"):
                    raise ValueError("Docker isn't installed. Get it in Tools.")
                self.terminal(("docker", "compose", "up"), place)
            return {"folder": str(place), "kept": kept}
        raise ValueError("Unknown action")
