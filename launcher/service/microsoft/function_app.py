"""The same answer for Power Automate and Logic Apps, as an Azure Function: func start. They call POST /api/ask with {"text": "..."} and the function's key."""

import json
import sys
from pathlib import Path

import azure.functions as func

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from service import chunks, rag  # noqa: E402
from service.model import Silent, chosen  # noqa: E402
from service.paths import COMPANY  # noqa: E402

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)
papers, model = rag.Papers(chunks.ready(COMPANY)), chosen()


@app.route(route="ask", methods=["POST"])
def ask(req: func.HttpRequest) -> func.HttpResponse:
    try:
        text = req.get_json()["text"]
        if not isinstance(text, str) or not 0 < len(text) <= 4000:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return func.HttpResponse('{"error": "Send {\\"text\\": \\"a question\\"}."}', status_code=400, mimetype="application/json")
    try:
        said = rag.ask(papers, model, text)
    except Silent:
        return func.HttpResponse('{"error": "The model didn\'t answer."}', status_code=503, mimetype="application/json")
    sources = [{"paper": f.passage.paper, "page": f.passage.page} for f in said.sources]
    return func.HttpResponse(json.dumps({"known": said.known, "text": said.text, "sources": sources}), mimetype="application/json")
