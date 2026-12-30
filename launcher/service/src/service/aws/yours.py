"""Your side of a refund. Each fails until you have written it, so nothing looks done that isn't.

`once` is the same for each try of one refund. Give it to your payment system as its key, and it never pays twice."""

from __future__ import annotations

from typing import Any, Dict


def ask(event: Dict[str, Any], context: Any) -> None:
    """Show event["request"] to a person. Their word goes back with send_task_success(taskToken=event["token"], output='{"yes": true}')."""
    raise NotImplementedError("Say here whom to ask, and where.")


def pay(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    raise NotImplementedError("Pay event['request'] here, with event['once'] as the key.")


def write(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    raise NotImplementedError("Write down here what was paid.")


def undo(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """It may be asked although nothing was paid. Then it has nothing to do, and says so without failing."""
    raise NotImplementedError("Take back here what was paid under event['once'].")
