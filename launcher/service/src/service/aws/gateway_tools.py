"""An agent's tools as one Lambda function behind AgentCore Gateway: python -m service.aws.gateway_tools > tools.json gives the list that it needs.

One function serves every customer of yours, so the first question is always whose data this is. That never comes from the model. It comes from the
sign-in, which the gateway has checked, and each read and write carries it in its key. A call that names another customer is refused."""

from __future__ import annotations

from decimal import Decimal
from hashlib import sha256
import json
import os
from typing import Any, Callable, Dict, List, Mapping, Optional, Protocol, Tuple

HEADER = "x-tenant"  # Set by your own interceptor at the gateway, from the sign-in that it checked. Drop whatever a caller sends under this name.


class Table(Protocol):
    """What is used of a DynamoDB table."""

    def get_item(self, **given: Any) -> Dict[str, Any]: ...
    def put_item(self, **given: Any) -> Dict[str, Any]: ...


class Refused(ValueError):
    """Said to the model, so it holds nothing that it shouldn't know."""


class Records:
    """The records of one customer. There is no way from here to those of another."""

    def __init__(self, table: Table, tenant: str) -> None:
        if not tenant or "#" in tenant:
            raise Refused("Nobody is signed in.")
        self.table, self.tenant = table, tenant

    def key(self, kind: str, ident: str) -> Dict[str, str]:
        return {"pk": f"{self.tenant}#{kind}", "sk": ident}

    def get(self, kind: str, ident: str) -> Optional[Dict[str, Any]]:
        found = self.table.get_item(Key=self.key(kind, ident), ConsistentRead=True).get("Item")
        return {k: v if not isinstance(v, Decimal) else int(v) if v == v.to_integral_value() else str(v) for k, v in found.items() if k not in ("pk", "sk")} if found else None

    def ask(self, once: str, what: str, given: Mapping[str, Any]) -> bool:
        """Writes down what a person has to say yes to. The same request twice is one request, also when both come at the same moment."""
        try:
            self.table.put_item(Item={**self.key("request", once), "what": what, "given": json.dumps(given, sort_keys=True), "state": "waiting"}, ConditionExpression="attribute_not_exists(pk)")
            return True
        except Exception as error:
            if getattr(error, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                return False
            raise


def order(records: Records, given: Mapping[str, Any], start: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
    found = records.get("order", str(given["order"]))
    return found if found else {"known": False, "say": "There is no such order."}


def refund(records: Records, given: Mapping[str, Any], start: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
    cents, found = given["cents"], records.get("order", str(given["order"]))
    if not found:
        raise Refused("There is no such order.")
    if isinstance(cents, bool) or not isinstance(cents, int) or not 0 < cents <= int(found["total"]):
        raise Refused("A refund lies between one cent and what was paid.")
    once = f"refund-{given['order']}"
    if not records.ask(once, "refund", given) and json.loads((records.get("request", once) or {}).get("given", "null")) != dict(given):
        raise Refused("Another refund for this order was asked for already.")
    start({"tenant": records.tenant, "request": once, "order": str(given["order"]), "cents": cents})  # aws/approval.asl.json asks a person. Started twice, it is the same run, so a crash in between leaves nothing stuck.
    return {"state": "waiting", "say": "A person has to say yes first. Nothing was paid yet."}


WHOLE, TEXT = {"type": "integer", "description": "In cents"}, {"type": "string", "description": "The number of the order"}
TOOLS: Dict[str, Tuple[Callable[..., Dict[str, Any]], str, Dict[str, Any]]] = {
    "look_up_order": (order, "What is known of one order. It changes nothing.", {"order": TEXT}),
    "ask_for_refund": (refund, "Asks a person for a refund on one order. It pays nothing by itself. Not for a question about a refund.", {"order": TEXT, "cents": WHOLE}),
}


def schema() -> List[Dict[str, Any]]:
    return [{"name": name, "description": about, "inputSchema": {"type": "object", "properties": takes, "required": list(takes)}} for name, (_, about, takes) in TOOLS.items()]


def answer(event: Mapping[str, Any], custom: Mapping[str, Any], table: Table, start: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
    name = str(custom.get("bedrockAgentCoreToolName", "")).rpartition("___")[2]  # The gateway puts the name of the target and three lines before it.
    headers = {str(k).casefold(): str(v) for k, v in (custom.get("bedrockAgentCorePropagatedHeaders") or {}).items()}
    if name not in TOOLS:
        return {"refused": "There is no such tool."}
    run, _, takes = TOOLS[name]
    try:
        if set(event) != set(takes):
            raise Refused(f"It takes {' and '.join(takes)}, and nothing else.")
        return run(Records(table, headers.get(HEADER, "")), event, start)
    except Refused as error:
        return {"refused": str(error)}


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    import boto3

    table, steps = boto3.resource("dynamodb").Table(os.environ["TABLE"]), boto3.client("stepfunctions")

    def start(given: Dict[str, Any]) -> None:
        try:
            steps.start_execution(stateMachineArn=os.environ["APPROVAL"], name=sha256(f"{given['tenant']} {given['request']}".encode()).hexdigest()[:64], input=json.dumps(given, sort_keys=True))
        except steps.exceptions.ExecutionAlreadyExists:
            pass

    return answer(event, context.client_context.custom, table, start)


if __name__ == "__main__":
    print(json.dumps(schema(), indent=2))
