"""The same answers inside a Flask or a Django program that is there already. For something new, take api.py: it checks the input by itself."""

from __future__ import annotations

from typing import Any, Callable

from pydantic import ValidationError

from .shapes import Answer, Question


def flask(ask: Callable[[str], Answer]) -> Any:
    from flask import Blueprint, jsonify, request

    part = Blueprint("papers", __name__)

    @part.post("/ask")
    def answer() -> Any:
        try:
            question = Question.model_validate(request.get_json(silent=True))
        except ValidationError as error:
            return jsonify(error.errors(include_url=False, include_context=False)), 422
        return jsonify(ask(question.text).model_dump())

    return part  # app.register_blueprint(flask(ask), url_prefix="/papers"), behind the sign-in that the program has


def django(ask: Callable[[str], Answer]) -> Callable[[Any], Any]:
    from django.contrib.auth.decorators import login_required
    from django.http import JsonResponse
    from django.views.decorators.http import require_POST

    @require_POST
    @login_required
    def answer(request: Any) -> Any:
        try:
            question = Question.model_validate_json(request.body)
        except ValidationError as error:
            return JsonResponse(error.errors(include_url=False, include_context=False), status=422, safe=False)
        return JsonResponse(ask(question.text).model_dump())

    return answer  # path("papers/ask", django(ask))
