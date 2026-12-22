"""Kubernetes DRA v1. Only a preauthorized, bounded pool may be used."""

from http.client import HTTPSConnection
from pathlib import Path
import re, ssl, time, hashlib
from ..core import canonical, require, decode
from ..shield import verify


class Claims:
    def __init__(
        self,
        port,
        journal,
        api,
        ca,
        token_path,
        namespace,
        classes,
        authority,
        budget,
        tenant,
    ):
        require(re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,251}", api))
        require(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", namespace))
        self.api, self.context, self.token = (
            api,
            ssl.create_default_context(cafile=ca),
            Path(token_path),
        )
        self.base = (
            "/apis/resource.k8s.io/v1/namespaces/" + namespace + "/resourceclaims"
        )
        self.port, self.journal, self.tenant = port, journal, tenant
        self.classes, self.authority, self.budget = classes, authority, budget
        self.namespace = namespace

    def _request(self, method, name="", body=None):
        require(not name or re.fullmatch("ros-[a-f0-9]{32}", name))
        client = HTTPSConnection(self.api, context=self.context, timeout=15)
        try:
            client.request(
                method,
                self.base + ("/" + name if name else ""),
                None if body is None else canonical(body),
                {
                    "Authorization": "Bearer " + self.token.read_text().strip(),
                    "Content-Type": "application/json",
                },
            )
            result = client.getresponse()
            require(result.status in (200, 201, 202), "provider receipt unavailable")
            return decode(result.read(1048577), 1048576)
        finally:
            client.close()

    def create(self, grant, plan, signature):
        require(
            set(plan)
            == {
                "namespace",
                "api",
                "tenant",
                "device_class",
                "count",
                "expiry",
                "charge",
                "boot",
                "id",
                "cleanup",
            }
        )
        require(
            verify(
                self.port,
                self.authority,
                b"RattleOS.Claim.v1\x00" + canonical(plan),
                signature,
            )
        )
        require(
            self.api == plan["api"]
            and self.namespace == plan["namespace"]
            and self.tenant == plan["tenant"]
        )
        require(
            self.port.boot == plan["boot"]
            and plan["cleanup"] is True
            and re.fullmatch("[a-f0-9]{32}", plan["id"])
        )
        count = plan["count"]
        pool = self.classes[plan["device_class"]]
        now = int(time.time())
        require(
            0 < count <= pool["max"]
            and plan["expiry"] <= now + pool["ttl"]
            and pool["hard_stop"] is True
        )
        require(self.port.call(68, grant, self.tenant, 16, now))
        require(
            self.port.call(
                "sys_provision_plan",
                1,
                1,
                1,
                plan["charge"],
                self.budget,
                now,
                plan["expiry"],
                0,
            )
        )
        digest = hashlib.sha256(canonical(plan)).hexdigest()
        require(self.journal.increment("plan:" + digest) == 1)
        uid = self.journal.reserve("claim", plan["charge"], self.budget)
        name = "ros-" + plan["id"]
        obj = {
            "apiVersion": "resource.k8s.io/v1",
            "kind": "ResourceClaim",
            "metadata": {
                "name": name,
                "namespace": self.namespace,
                "annotations": {
                    "rattleos.io/owner": str(self.tenant),
                    "rattleos.io/intent": uid,
                    "rattleos.io/digest": digest,
                    "rattleos.io/expiry": str(plan["expiry"]),
                },
            },
            "spec": {
                "devices": {
                    "requests": [
                        {
                            "name": "worker",
                            "exactly": {
                                "deviceClassName": plan["device_class"],
                                "allocationMode": "ExactCount",
                                "count": count,
                            },
                        }
                    ]
                }
            },
        }
        self.journal.transition(uid, 1, 2)
        try:
            response = self._request("POST", body=obj)
            meta = response["metadata"]
            require(meta["name"] == name and meta["namespace"] == self.namespace)
            require(meta["annotations"]["rattleos.io/intent"] == uid and meta["uid"])
            return (name, meta["uid"], uid, digest)
        except BaseException:
            self.journal.transition(uid, 2, 5)
            raise

    def inspect(self, receipt):
        name, resource, uid, digest = receipt
        response = self._request("GET", name)
        meta = response["metadata"]
        ann = meta["annotations"]
        require(
            meta["uid"] == resource
            and meta["namespace"] == self.namespace
            and meta["name"] == name
        )
        require(
            ann["rattleos.io/owner"] == str(self.tenant)
            and ann["rattleos.io/intent"] == uid
            and ann["rattleos.io/digest"] == digest
        )
        return response

    def release(self, receipt):
        current = self.inspect(receipt)
        name, resource, uid, _ = receipt
        with self.journal.txn() as db:
            row = db.execute(
                "SELECT phase FROM intents WHERE id=? AND kind='claim'", (uid,)
            ).fetchone()
            require(row and row[0] in (2, 5))
        require(self.journal.increment("delete:" + resource) == 1)
        return self._request(
            "DELETE",
            name,
            {
                "apiVersion": "v1",
                "kind": "DeleteOptions",
                "preconditions": {
                    "uid": resource,
                    "resourceVersion": current["metadata"]["resourceVersion"],
                },
            },
        )
