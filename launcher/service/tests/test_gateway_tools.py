from decimal import Decimal
import json

from service.aws.gateway_tools import TOOLS, answer, schema


class Taken(Exception):
    response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class Table:
    def __init__(self):
        self.rows = {("north#order", "7"): {"total": Decimal("5000"), "customer": "Tern"}, ("south#order", "9"): {"total": Decimal("100"), "customer": "Kite"}}

    def get_item(self, Key, ConsistentRead):
        row = self.rows.get((Key["pk"], Key["sk"]))
        return {"Item": {**Key, **row}} if row else {}

    def put_item(self, Item, ConditionExpression):
        key = (Item["pk"], Item["sk"])
        if key in self.rows:
            raise Taken()
        self.rows[key] = {k: v for k, v in Item.items() if k not in ("pk", "sk")}


def call(tool, given, table, tenant="north", started=None):
    custom = {"bedrockAgentCoreToolName": f"shop___{tool}", "bedrockAgentCorePropagatedHeaders": {"X-Tenant": tenant} if tenant else {}}
    return answer(given, custom, table, (started if started is not None else []).append)


def test_each_customer_sees_only_their_own():
    table = Table()
    assert call("look_up_order", {"order": "7"}, table) == {"total": 5000, "customer": "Tern"}
    json.dumps(call("look_up_order", {"order": "7"}, table))
    assert call("look_up_order", {"order": "9"}, table) == {"known": False, "say": "There is no such order."}
    assert call("look_up_order", {"order": "9", "tenant": "south"}, table) == {"refused": "It takes order, and nothing else."}
    assert call("look_up_order", {"order": "7"}, table, tenant="") == {"refused": "Nobody is signed in."}
    assert "refused" in call("look_up_order", {"order": "7"}, table, tenant="north#order")


def test_a_refund_waits_for_a_person_and_is_asked_once():
    table, started = Table(), []
    for _ in range(2):  # Asked twice, it is the same request, and starting it again is harmless.
        assert call("ask_for_refund", {"order": "7", "cents": 1200}, table, started=started)["state"] == "waiting"
    assert started[0] == started[1] == {"tenant": "north", "request": "refund-7", "order": "7", "cents": 1200}
    assert call("ask_for_refund", {"order": "7", "cents": 900}, table, started=started) == {"refused": "Another refund for this order was asked for already."}
    for cents in (0, -5, 5001, True, "12"):
        assert "between" in call("ask_for_refund", {"order": "7", "cents": cents}, Table(), started=started)["refused"]
    assert "no such order" in call("ask_for_refund", {"order": "9", "cents": 5}, table, started=started)["refused"]
    assert len(started) == 2


def test_the_gateway_gets_the_form_that_it_asks_for():
    assert [t["name"] for t in schema()] == list(TOOLS)
    for t in schema():
        assert set(t) == {"name", "description", "inputSchema"} and t["inputSchema"]["type"] == "object" and t["inputSchema"]["required"] == list(t["inputSchema"]["properties"])
    assert call("delete_all", {}, Table()) == {"refused": "There is no such tool."}
