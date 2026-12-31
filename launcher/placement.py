"""Inspect Ollama metadata, manage local pulls and ask Core before choosing one model."""

from collections import deque
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import threading
import time
import urllib.request
from urllib.parse import urlsplit

from .capacity import GB, HARDWARE
from infra import fence

def _address():
    """Where Ollama answers. It has a setting of its own for this, OLLAMA_HOST. One on another computer is a model server, for Connections."""
    said = os.environ.get("OLLAMA_HOST", "").strip().removeprefix("http://").rstrip("/")
    host, _, port = said.rpartition(":") if ":" in said else (said, "", "")
    return f"http://127.0.0.1:{int(port) if port.isdigit() and host in ('', '127.0.0.1', 'localhost', '0.0.0.0') else 11434}"


OLLAMA = _address()
REGISTRY = "https://registry.ollama.ai"
PART = r"\w[\w.-]{0,79}"
NAME = re.compile(r"(?:\w[\w-]{0,79}/)?" + PART + "(?::" + PART + ")?", re.ASCII)
LIMIT = 4_000_000
MANIFEST = "application/vnd.docker.distribution.manifest.v2+json"
INDEX = "application/vnd.ollama.manifest.list.v2+json"
DIGEST = re.compile("sha256:[a-f0-9]{64}")
RESERVE = 2 * GB
# Published peaks, exact names only. Omit chips with multiple bandwidths under one name.
# Apple tech specs 118551, 117736 and 121555, and Apple's M1 and M2 Pro/Max announcements.
BANDWIDTH = {card["name"]: int(card["bandwidth"]) for card in HARDWARE}
BANDWIDTH.update({"Apple M1 Pro": 200 * GB, "Apple M1 Max": 400 * GB, "Apple M2": 100 * GB,
                  "Apple M2 Pro": 200 * GB, "Apple M2 Max": 400 * GB, "Apple M3": 100 * GB,
                  "Apple M3 Pro": 150 * GB, "Apple M4": 120 * GB, "Apple M4 Pro": 273 * GB})


def _key(name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError("Use a model name such as qwen2.5:7b or maker/model:tag.")
    return (("" if "/" in name else "library/") + name + ("" if ":" in name else ":latest")).lower()


def _root():
    return Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama/models").expanduser()


def _free():
    try:
        path = _root()
        while not path.exists() and path != path.parent:
            path = path.parent
        return shutil.disk_usage(path).free
    except OSError:
        return None


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, url):
        if req.full_url.startswith("https://") and url.startswith("https://"):
            # urllib otherwise drains the entire redirect body before following it.
            if len(fp.read(LIMIT + 1)) > LIMIT:
                raise ValueError("The registry sent an oversized redirect.")
            return super().redirect_request(req, fp, code, msg, headers, url)
        raise ValueError("The model service redirected the request to an unexpected address.")


def _read(stream, limit=LIMIT):
    data = stream.read(limit + 1)
    if len(data) <= limit:
        result = json.loads(data)
        if isinstance(result, dict) and not result.get("error"):
            return result
    raise ValueError("The model service returned incomplete or oversized details.")


def _request(url, body=None, method=None, limit=LIMIT):
    data = json.dumps(body).encode() if body else None
    headers = {"Content-Type": "application/json", "Accept": f"{INDEX}, {MANIFEST}" if "/manifests/" in url else "application/json"}
    req = urllib.request.Request(url, data, headers, method=method)
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirect())
        # The registry keeps its files at Cloudflare and leads there.
        with fence.way(urlsplit(url).hostname, *(["cloudflarestorage.com"] if url.startswith(REGISTRY) else [])), opener.open(req, timeout=8) as answer:
            if method != "DELETE":
                return _read(answer, limit)
    except (OSError, http.client.HTTPException, ValueError, RecursionError) as error:
        if url.startswith(OLLAMA + "/"):
            raise ValueError("Check that Ollama is running and try again.") from error
        raise ValueError("Check the model name and the connection to the Ollama registry.") from error


def _models(path):
    rows = _request(OLLAMA + "/api/" + path).get("models")
    if not isinstance(rows, list) or any(not isinstance(m, dict) or not isinstance(m.get("name"), str) or not m["name"] for m in rows):
        raise ValueError("Ollama could not list the models, please try again.")
    return rows


def stays(row):
    """Does this model really run here? Ollama also lists cloud models, which send everything to its servers."""
    size = row.get("size")
    return not (row.get("remote_host") or row.get("remote_model") or re.search(r"[:-]cloud$", row["name"]) or type(size) is int and size < 1_000_000)


def held():
    """The models on this computer that write, or none while Ollama isn't running. Its command isn't needed, only its server."""
    try:
        return [m for m in _models("tags") if stays(m) and "completion" in (m.get("capabilities") or ["completion"]) and "embed" not in m["name"]]
    except ValueError:
        return []


def _same(row, key):
    name = row["name"].removeprefix("registry.ollama.ai/")
    return bool(NAME.fullmatch(name)) and _key(name) == key


def _positive(value):
    return value if type(value) is int and value > 0 else None


def _manifest(key):
    repo, tag = key.split(":")
    base = f"{REGISTRY}/v2/{repo}"
    manifest = _request(f"{base}/manifests/{tag}")
    runner = None
    if manifest.get("mediaType") == INDEX:
        # Pin the same variant on pull so that preflight and download agree.
        apple = platform.system() == "Darwin" and platform.machine() == "arm64"
        choices = ("mlx", "llamacpp") if apple else ("llamacpp",)
        children = manifest.get("manifests") or []
        child = next((m for r in choices for m in children if isinstance(m, dict) and m.get("runner") == r), {})
        if child.get("mediaType") != MANIFEST or not DIGEST.fullmatch(str(child.get("digest"))):
            raise ValueError("Choose a model with a compatible version for this computer.")
        runner = child["runner"]
        manifest = _request(f"{base}/blobs/{child['digest']}")
    config, layers = manifest.get("config"), manifest.get("layers")
    if not isinstance(config, dict) or not isinstance(layers, list) or not layers:
        raise ValueError("Choose a tag with a single published model size.")
    parts = [config, *layers]
    if any(not isinstance(p, dict) or not _positive(p.get("size")) for p in parts):
        raise ValueError("The registry did not give a complete download size.")
    return base, config, layers, sum(p["size"] for p in parts), runner


def _config(base, config, layers):
    digest = config.get("digest")
    if (not isinstance(digest, str) or not DIGEST.fullmatch(digest)
            or config.get("mediaType") not in (None, "application/vnd.docker.container.image.v1+json", "application/vnd.oci.image.config.v1+json")
            or config["size"] > 1_000_000 or any(p.get("digest") == digest for p in layers)):
        return {}
    return _request(f"{base}/blobs/{digest}", limit=1_000_000)


def _weights(layers):
    """Stored model files, including container overhead. Never read a weight blob."""
    kinds = ("model", "tensor", "adapter", "projector", "draft")
    sizes = [p.get("size") for p in layers if str(p.get("mediaType")).removeprefix("application/vnd.ollama.image.") in kinds]
    return sum(sizes) if sizes and all(map(_positive, sizes)) else None


def _installed_weights(key, tag):
    # /tags includes templates and licenses. Only use a matching local manifest.
    try:
        path = _root() / "manifests/registry.ollama.ai" / key.replace(":", "/")
        with path.open("rb") as f:
            raw = f.read(LIMIT + 1)
        if len(raw) > LIMIT:
            return None
        layers = json.loads(raw)["layers"]
        digest = tag["digest"]
        if hashlib.sha256(raw).hexdigest() == digest or any(p.get("digest") == "sha256:" + digest for p in layers):
            return _weights(layers)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        pass
    return None


def _architecture(data, details):
    info = {**data, **(data.get("text_config") or {}), **(data.get("model_info") or {})}
    arch = info.get("general.architecture") or details.get("family") or info.get("model_family") or info.get("model_type")

    def field(suffix, other):
        return _positive(info.get(f"{arch}.{suffix}")) or _positive(info.get(other))

    layers = field("block_count", "num_hidden_layers")
    maximum = field("context_length", "max_position_embeddings") or _positive(details.get("context_length"))
    heads = field("attention.head_count", "num_attention_heads")
    groups = field("attention.head_count_kv", "num_key_value_heads")
    hidden = field("embedding_length", "hidden_size")
    width = hidden // heads if heads and hidden and not hidden % heads else None
    key = field("attention.key_length", "head_dim") or width
    value = field("attention.value_length", "head_dim") or width
    # Full, dense attention only. Hybrid state, routing, windowing and shared caches need different accounting.
    special = ("expert", "sliding_window", "shared_kv", "kv_shar", "kv_lora", "ssm.", "full_attention_interval")
    simple = (arch in ("llama", "qwen2", "qwen3", "mistral", "gemma")
              and not any(v and any(s in k for s in special) for k, v in info.items())
              and all(t == "full_attention" for t in info.get("layer_types") or []))
    each = None
    if simple and layers and groups and heads and groups <= heads and not heads % groups and key and value:
        each = layers * groups * (key + value) * 2  # FP16 keys and values for one token.
    params = _positive(info.get("general.parameter_count")) or _positive(info.get("parameter_count"))
    precision = details.get("quantization_level") or data.get("file_type") or None
    return dict(parameters=params, precision=precision, layers=layers, max_context=maximum), each


def _memory(devices, live, key):
    """Use one device. CPU and CUDA probes already report free bytes. Metal reports a process limit."""
    cpu = next((d["available"] for d in devices if d["id"] == "cpu"), None)
    gpu = [d for d in devices if d["id"] == "metal" or d["id"].startswith("cuda:")]
    device = max(gpu or devices, key=lambda d: d["available"], default=None)
    if not device:
        return None, None
    bandwidth = BANDWIDTH.get(device["label"])
    if live is None:
        return None, bandwidth
    room = device["available"]
    own = next((m for m in live if _same(m, key)), {})
    if device["id"] == "metal":
        others = [m.get("size") for m in live if not _same(m, key)]
        if not all(map(_positive, others)):
            return None, bandwidth
        room -= sum(others)
        if cpu is not None:
            room = min(room, cpu + (_positive(own.get("size")) or 0))
    elif device["id"] == "cpu":
        room += max(0, (own.get("size") or 0) - (own.get("size_vram") or 0))
    elif len(gpu) == 1:
        room += _positive(own.get("size_vram")) or 0
    return room - RESERVE, bandwidth


def inspect(name, devices, context=16384):
    """Only metadata. Sizes are bytes, parameters are an exact count when reported."""
    key = _key(name)
    if type(context) is not int or not 1 <= context <= 2**31:
        raise ValueError("Give the context as a positive whole number of tokens up to 2,147,483,648.")
    try:
        tags = _models("tags")
    except ValueError:
        tags = None
    tag = next((m for m in tags or [] if _same(m, key)), None)
    if tag:
        data = _request(OLLAMA + "/api/show", {"model": name})
        size = _positive(tag.get("size"))
        weights = _installed_weights(key, tag)
    else:
        base, config, layers, size, _ = _manifest(key)
        data = _config(base, config, layers)
        weights = _weights(layers)
    try:
        details = {**((tag or {}).get("details") or {}), **(data.get("details") or {})}
        facts, each = _architecture(data, details)
    except TypeError:
        raise ValueError("The model details could not be read. Check the model version.") from None
    try:
        live = _models("ps")
    except ValueError:
        live = None
    room, bandwidth = _memory(devices, live, key)
    maximum = facts["max_context"]
    cache = each * context if each else None
    safe = speed = None
    if room is not None and weights and each and maximum:
        limit = min(maximum, (room - weights) // each)
        if limit > 0:
            safe = 1 << (limit.bit_length() - 1)
    if maximum and context > maximum:
        fit, why = "no", f"Choose a shorter request because this model accepts at most {maximum:,} tokens."
    elif room is not None and weights and room <= weights:
        fit, why = "no", "The model alone is estimated to need more memory than is available for it."
    elif room is None or not weights or not cache or not maximum:
        fit, why = "unknown", "There is too little information about this model or the computer to estimate whether it fits."
    elif weights + cache > room:
        fit, why = "no", "This request is estimated to need more memory than is available."
    elif (weights + cache) * 10 >= room * 9:
        fit, why = "tight", "The model is estimated to fit with little memory left for other work."
    else:
        fit, why = "yes", "The model is estimated to fit with memory left for other work."
    if bandwidth and cache and weights and fit != "no":
        peak = bandwidth / (weights + cache)
        speed = dict(low=round(.4 * peak, 1), high=round(.9 * peak, 1),
                     basis=f"Estimated for one reply at 40–90% of {bandwidth / GB:g} GB/s, reading the model and {context:,} tokens of FP16 cache per token.")
    return dict(name=name, installed=tag is not None if tags is not None else None, bytes=size, **facts,
                weights_bytes=weights, kv_bytes=cache, fits=fit, why=why, context_safe=safe, speed=speed,
                disk_free=_free(), estimates=["kv_bytes", "fits", "context_safe", "speed"])


class _Pull:
    def __init__(self, name, total):
        self.name, self.total = name, total
        self.state, self.error, self.sock = "waiting", None, None
        self.layers, self.samples = {}, deque()
        self.done = self.received = 0
        self.cancelled = False

    def update(self, row):
        status, digest = row.get("status", ""), row.get("digest")
        if row.get("error"):
            raise ValueError("Ollama could not finish the download. Check the model name and disk space, then retry.")
        if status == "success":
            self.state, self.done = "done", self.total
        elif status.startswith(("verifying", "writing", "removing", "checking")):
            self.state = "checking"
        elif digest:
            previous, size = self.layers.get(digest, (None, None))
            size = row.get("total", size)
            done = row.get("completed", previous or 0)
            if not _positive(size) or type(done) is not int or not 0 <= done <= size:
                raise ValueError("Ollama sent invalid download progress. Try again.")
            self.state = "downloading"
            self.layers[digest] = done, size
            self.done += done - (previous or 0)
            self.total = max(self.total, sum(n for _, n in self.layers.values()))
            # The first report for each layer may include bytes from an earlier attempt.
            if previous is not None:
                self.received += max(0, done - previous)
            now = time.monotonic()
            self.samples.append((now, self.received))
            self.trim(now)

    def trim(self, now):
        while len(self.samples) > 2 and self.samples[1][0] <= now - 5:
            self.samples.popleft()

    def view(self):
        rate = left = None
        if self.state == "downloading" and len(self.samples) > 1:
            now = time.monotonic()
            self.trim(now)
            start, initial = self.samples[0]
            elapsed = now - start
            if elapsed > 0:
                rate = round((self.received - initial) / elapsed) if now - self.samples[-1][0] <= 5 else 0
                if rate:
                    left = (self.total - self.done + rate - 1) // rate
        return dict(name=self.name, state=self.state, done=self.done, total=self.total, bytes_per_second=rate,
                    seconds_left=0 if self.state == "done" else left, error=self.error, estimates=["seconds_left"])


class Pulls:
    """One manager for the desktop. Snapshots are keyed by the name used to start the pull."""

    def __init__(self):
        self.lock = threading.Lock()
        self.jobs = {}
        self.active = set()

    def view(self):
        with self.lock:
            return {job.name: job.view() for job in self.jobs.values()}

    def start(self, name):
        key = _key(name)
        *_, total, runner = _manifest(key)  # Even an installed tag may have changed upstream.
        with self.lock:
            if key in self.active:
                raise ValueError("This model is already being downloaded or removed. Wait for it to finish.")
            free = _free()
            if free is None:
                raise ValueError("Check that the Ollama model folder is available before downloading.")
            pending = sum(j.total - j.done for j in self.jobs.values() if j.state in ("waiting", "downloading", "checking"))
            if free < ((pending + total) * 11 + 9) // 10 + 5 * GB:
                raise ValueError("Free enough disk space for the download plus 10% and 5 GB, then try again.")
            job = self.jobs[key] = _Pull(name, total)
            self.active.add(key)
            try:
                threading.Thread(target=self._run, args=(key, job, runner), daemon=True).start()
            except RuntimeError:
                self.active.remove(key)
                job.state, job.error = "failed", "There are too many downloads. Try again later."
            return job.view()

    def _run(self, key, job, runner):
        where = urlsplit(OLLAMA)
        connection = http.client.HTTPConnection(where.hostname, where.port, timeout=60)
        error = "The download stopped early. Start it again to resume."
        try:
            connection.connect()
            with self.lock:
                if job.cancelled:
                    return
                job.sock = connection.sock
            body = dict(model=job.name, stream=True)
            if runner:
                body["runner"] = runner
            connection.request("POST", "/api/pull", json.dumps(body), {"Content-Type": "application/json"})
            with connection.getresponse() as response:
                if response.status != 200:
                    error = "Ollama refused the download. Check the model name and try again."
                    return
                while True:
                    line = response.readline(65537)
                    if not line or len(line) > 65536:
                        return
                    row = json.loads(line)
                    with self.lock:
                        if job.cancelled or not isinstance(row, dict):
                            return
                        job.update(row)
                        if job.state == "done":
                            return
        except (OSError, http.client.HTTPException, json.JSONDecodeError, UnicodeError, TypeError, AttributeError, RecursionError):
            pass
        except ValueError as exc:
            error = str(exc)
        finally:
            connection.close()
            with self.lock:
                job.sock = None
                if job.cancelled:
                    job.state = "cancelled"
                elif job.state != "done":
                    job.state, job.error = "failed", error
                self.active.remove(key)

    def cancel(self, name):
        key = _key(name)
        with self.lock:
            job = self.jobs.get(key)
            if not job or job.state not in ("waiting", "downloading", "checking"):
                raise ValueError("Choose a download that is still running.")
            job.cancelled = True
            # Disconnect this stream only. Ollama owns the partial layers and resumes on the next pull.
            if job.sock:
                try:
                    job.sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def remove(self, name):
        key = _key(name)
        with self.lock:
            if key in self.active:
                raise ValueError("Wait for this model's download or removal to finish.")
            self.active.add(key)
        try:
            if any(_same(m, key) for m in _models("ps")):
                raise ValueError("This model is in use. Wait until it is unloaded before removing it.")
            _request(OLLAMA + "/api/delete", {"model": name}, "DELETE")
            with self.lock:
                self.jobs.pop(key, None)
        finally:
            with self.lock:
                self.active.remove(key)


def choose(rule, models, port, fits):
    """Choose one destination. Only lack of local capacity can trigger a named fallback."""
    def ready(model):
        if model["place"] != "here":
            return True
        try:
            result = fits(model["id"])
        except Exception as error:
            raise ValueError("Check that the local model is available and try again.") from error
        if type(result) is not bool:
            raise ValueError("Check the memory available for the local model and try again.")
        return result

    place, wanted = rule.get("place"), rule.get("model")
    private, consent = rule.get("private"), rule.get("consent")
    if place not in ("here", "cloud", "server", "mix") or type(private) is not bool or type(consent) is not bool:
        raise ValueError("Choose where to run the model and review privacy and consent.")
    primary = "here" if place == "mix" else place
    choices = [m for m in models if m.get("place") == primary and (wanted is None or m.get("id") == wanted)]
    if wanted is not None and not choices:
        raise ValueError("Choose a model available at the selected location.")
    chosen = next((m for m in choices if ready(m)), None)
    fallback = chosen is None and place == "mix"
    if fallback and rule.get("fallback") is not None:
        chosen = next((m for m in models if m.get("id") == rule["fallback"]
                       and m.get("place") in ("here", "cloud", "server") and ready(m)), None)
    if not chosen:
        raise ValueError("Choose a model that can run here or name an available fallback." if primary == "here"
                         else "Choose a model at the selected location.")
    remote = chosen.get("remote")
    # A connected server can also run on loopback. Connections classifies its address.
    if (type(remote) is not bool or (chosen["place"] != "server" and remote != (chosen["place"] == "cloud"))
            or not chosen.get("id") or not chosen.get("label")
            or sum(m.get("id") == chosen["id"] for m in models) != 1):
        raise ValueError("Check the model's name, location and unique ID before using it.")
    try:
        answer = port.call(44, int(private), int(remote), int(consent))
    except Exception as error:
        raise ValueError("The kernel could not check this choice. Reconnect and try again.") from error
    if remote and private:
        raise ValueError("This app has private data. Choose a model on this computer.")
    if remote and not consent:
        raise ValueError("Give permission to send data off this computer or choose a local model.")
    if type(answer) is not int or answer != 1:
        raise ValueError("The kernel did not allow this choice. Review the app's permissions.")
    why = "The local model cannot run now, so the named fallback was approved." if fallback else "The kernel allowed this model for the app."
    return dict(id=chosen["id"], label=chosen["label"], place=chosen["place"], why=why)
