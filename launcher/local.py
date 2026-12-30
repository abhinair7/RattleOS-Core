"""The models that run on a computer of one's own, smallest first. The sizes are for planning and weren't measured."""

LOCAL = [
    {
        "id": "qwen3.5:4b",
        "label": "Qwen 3.5 4B",
        "gb": 4.0,
        "note": "Light tasks and quick answers",
    },
    {
        "id": "qwen3.5:latest",
        "label": "Qwen 3.5 9B",
        "gb": 7.6,
        "note": "Everyday work",
    },
    {
        "id": "gpt-oss:20b",
        "label": "gpt-oss 20B",
        "gb": 14.0,
        "note": "Reasoning and tools",
    },
    {
        "id": "qwen3.6:27b",
        "label": "Qwen 3.6 27B",
        "gb": 19.0,
        "note": "Coding on a large GPU",
    },
    {
        "id": "qwen3.6:35b",
        "label": "Qwen 3.6 35B",
        "gb": 23.0,
        "note": "The most capable one here",
    },
]
