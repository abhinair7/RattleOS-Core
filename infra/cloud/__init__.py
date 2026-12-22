"""Explicit bounded model and object-store adapters. No implicit retries."""

from dataclasses import dataclass
from http.client import HTTPSConnection, HTTPConnection
import json, os, re, time
from ..core import canonical, require, MAX


@dataclass(frozen=True)
class Model:
    provider: str
    model: str
    rate_in: int
    rate_out: int
    p95_us: int
    context: int
    labels: int
    revision: int
    expires: int
    region: str
    fee: int = 0
    unit: int = 1000000


def select(
    port,
    models,
    inputs,
    outputs,
    labels,
    consents,
    regions,
    budget,
    deadline,
    wc,
    wl,
    revision,
):
    require(0 < wc + wl and 0 < outputs and 0 < inputs)
    winner = None
    for m in sorted(models, key=lambda m: (m.provider, m.model)):
        if (
            m.expires <= time.time()
            or inputs + outputs > m.context
            or m.region not in regions
        ):
            continue
        if m.provider not in ("local", "openai", "anthropic"):
            continue
        export = (m.provider, m.model, m.region) in consents
        allowed = port.call(75, labels, m.labels, m.provider != "local", export)
        cost = port.call(72, inputs, outputs, m.rate_in, m.rate_out, m.unit, m.fee)
        if cost == MAX or not port.call(
            "sys_route_model",
            cost,
            budget,
            m.p95_us,
            deadline,
            allowed,
            m.revision,
            revision,
            1,
        ):
            continue
        score = port.call(70, cost, m.p95_us, wc, wl)
        if score == MAX:
            continue
        prior = winner[:2] if winner else (MAX, MAX)
        if port.call(79, cost, m.p95_us, wc, wl, *prior, budget, deadline):
            winner = (score, cost, m)
    require(winner is not None, "no authorized model")
    return winner


def request_for(m, text, output):
    require(
        type(text) is str
        and 0 < len(text.encode()) <= 1048576
        and 0 < output <= m.context
    )
    if m.provider == "local":
        return (
            "127.0.0.1",
            "/api/generate",
            {},
            dict(
                model=m.model,
                prompt=text,
                stream=False,
                options={"num_predict": output},
            ),
        )
    if m.provider == "anthropic":
        return (
            "api.anthropic.com",
            "/v1/messages",
            {
                "anthropic-version": "2023-06-01",
                "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            },
            dict(
                model=m.model,
                messages=[{"role": "user", "content": text}],
                max_tokens=output,
            ),
        )
    require(m.provider == "openai")
    return (
        "api.openai.com",
        "/v1/responses",
        {"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
        dict(model=m.model, input=text, max_output_tokens=output, store=False),
    )


def invoke(
    port,
    journal,
    m,
    text,
    output,
    input_bound,
    cost,
    budget,
    revision,
    labels,
    consents,
    regions,
    timeout=30,
):
    """Trusted caller supplies the current policy, token bound and selected rate card."""
    require(m.region in regions and input_bound + output <= m.context)
    require(
        input_bound >= len(text.encode())
        and cost
        == port.call(72, input_bound, output, m.rate_in, m.rate_out, m.unit, m.fee)
    )
    require(cost < MAX and m.expires > time.time())
    allowed = port.call(
        75,
        labels,
        m.labels,
        m.provider != "local",
        (m.provider, m.model, m.region) in consents,
    )
    require(allowed)
    host, path, headers, body = request_for(m, text, output)
    con = (
        HTTPConnection(host, 11434, timeout=timeout)
        if m.provider == "local"
        else HTTPSConnection(host, timeout=timeout)
    )
    uid = journal.reserve("model", cost, budget)
    if (
        port.call(
            "dispatch_inference",
            1,
            m.revision,
            revision,
            port.boot,
            port.boot,
            int(time.time()),
            m.expires,
            allowed,
        )
        != 2
    ):
        journal.transition(uid, 1, 4, 0)
        raise PermissionError("expired route")
    journal.transition(uid, 1, 2)
    try:
        con.request(
            "POST",
            path,
            canonical(body),
            {**headers, "Content-Type": "application/json"},
        )
        response = con.getresponse()
        require(response.status == 200)
        raw = response.read(2**21 + 1)
        require(len(raw) <= 2**21)
        data = json.loads(raw)
        if m.provider == "anthropic":
            value = "".join(c["text"] for c in data["content"] if c["type"] == "text")
            counts = data["usage"]["input_tokens"], data["usage"]["output_tokens"]
        elif m.provider == "openai":
            value = "".join(
                c["text"]
                for item in data["output"]
                if item["type"] == "message"
                for c in item["content"]
                if c["type"] == "output_text"
            )
            counts = data["usage"]["input_tokens"], data["usage"]["output_tokens"]
        else:
            require(data["done"] is True)
            value = data["response"]
            counts = data["prompt_eval_count"], data["eval_count"]
        require(
            len(value.encode()) <= 1048576
            and counts[0] <= input_bound
            and counts[1] <= output
        )
        price = port.call(72, *counts, m.rate_in, m.rate_out, m.unit, m.fee)
        require(port.call("settle_route", 2, 1, price, cost) == 3)
    except BaseException:
        journal.transition(uid, 2, 5)
        raise
    finally:
        con.close()
    journal.transition(uid, 2, 3, price)
    require(time.time() < m.expires)
    return {
        "label": "UNTRUSTED_DATA",
        "restrictions": labels,
        "text": value,
        "charge": price,
        "id": uid,
    }


class S3:
    """Use a dedicated versioned bucket and narrowly scoped IAM credentials."""

    def __init__(self, bucket, owner, region):
        import boto3
        from botocore.config import Config

        require(re.fullmatch(r"[0-9]{12}", owner) and region)
        self.s3 = boto3.client(
            "s3",
            region_name=region,
            use_ssl=True,
            config=Config(
                retries={"total_max_attempts": 1}, connect_timeout=5, read_timeout=20
            ),
        )
        self.base = {"Bucket": bucket, "ExpectedBucketOwner": owner}
        require(self.s3.get_bucket_versioning(**self.base).get("Status") == "Enabled")

    def put(self, key, data):
        require(re.fullmatch("[0-9a-f]{64}", key))
        response = self.s3.put_object(
            **self.base, Key=key, Body=data, IfNoneMatch="*", ChecksumAlgorithm="SHA256"
        )
        version = response["VersionId"]
        require(version and version != "null")
        return version

    def get(self, key, version, size):
        result = self.s3.get_object(**self.base, Key=key, VersionId=version)
        try:
            require(result["ContentLength"] == size and result["VersionId"] == version)
            data = result["Body"].read(size + 1)
            require(len(data) == size)
            return data
        finally:
            result["Body"].close()

    def delete(self, key, version):
        self.s3.delete_object(**self.base, Key=key, VersionId=version)
