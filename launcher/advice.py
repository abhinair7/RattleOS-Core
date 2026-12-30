"""Which model to start with for a job, and the research behind it.

Every number was read in the paper or model card that it links to, on 2026-12-21.
None of the papers tested the exact models offered here, and the page says so.
"""

SOURCES = {
    "helmet": {
        "title": "HELMET: How to Evaluate Long-Context Language Models Effectively and Thoroughly",
        "by": "Princeton University and Intel, ICLR 2025",
        "url": "https://arxiv.org/abs/2410.02694",
    },
    "hal": {
        "title": "Holistic Agent Leaderboard: The Missing Infrastructure for AI Agent Evaluation",
        "by": "Led from Princeton University, with other institutions, ICLR 2026",
        "url": "https://arxiv.org/abs/2510.11977",
    },
    "middle": {
        "title": "Lost in the Middle: How Language Models Use Long Contexts",
        "by": "Stanford, UC Berkeley and Samaya AI, 2023",
        "url": "https://arxiv.org/abs/2307.03172",
    },
    "frugal": {
        "title": "FrugalGPT: How to Use Large Language Models While Reducing Cost and Improving Performance",
        "by": "Stanford University, 2023",
        "url": "https://arxiv.org/abs/2305.05176",
    },
    "invoices": {
        "title": "Multi-Modal Vision vs. Text-Based Parsing: Benchmarking LLM Strategies for Invoice Processing",
        "by": "Fraunhofer IAIS and Lamarr Institute, 2025",
        "url": "https://arxiv.org/abs/2509.04469",
    },
    "qwen35": {
        "title": "Qwen 3.5 9B model card",
        "by": "Published by the model’s maker, not independent",
        "url": "https://huggingface.co/Qwen/Qwen3.5-9B",
    },
    "qwen36": {
        "title": "Qwen 3.6 27B model card",
        "by": "Published by the model’s maker, not independent",
        "url": "https://huggingface.co/Qwen/Qwen3.6-27B",
    },
}

# "local" is in order of preference. The page takes the first one that fits the computer.
JOBS = [
    {
        "id": "documents",
        "label": "Load documents into an app",
        "note": "Turn invoices, forms or scans into records",
        "local": ["qwen3.5:latest", "qwen3.5:4b"],
        "cloud": "claude-haiku-5-5",
        "why": [
            ["On three sets of invoices and receipts, the 12B Gemma 3 model read more fields correctly than the 4B one: 82% against 76% on scanned invoices. So pick the larger small model if it fits.", "invoices"],
            ["Models that saw the page image did better in general than models given text converted from it: at best 93% against 64% on scanned invoices.", "invoices"],
            ["Qwen 3.5 9B scores 87.7 on reading documents and the 4B scores 86.2, so the 4B is a fair start on a small computer.", "qwen35"],
        ],
        "tip": "Try 20 of your own documents first and check every field. Even the best model in that study got some wrong.",
    },
    {
        "id": "questions",
        "label": "Answer questions from documents",
        "note": "Policies, contracts, manuals and reports",
        "local": ["qwen3.5:latest", "qwen3.5:4b"],
        "cloud": "claude-sonnet-5-6",
        "why": [
            ["Across 59 models, open ones fell well behind closed ones when a task needed the whole text or had complex instructions. The gap grew as the text got longer.", "helmet"],
            ["Models often missed facts in the middle of a long text and did best with facts at its start or end.", "middle"],
            ["Qwen 3.5 9B scores 55.2 on a long-document test and the 4B scores 50.0.", "qwen35"],
        ],
        "tip": "Give it the few pages that matter, not everything you have.",
    },
    {
        "id": "tasks",
        "label": "Run business tasks",
        "note": "Look things up and prepare changes with tools",
        "local": ["qwen3.6:27b", "qwen3.6:35b", "qwen3.5:latest", "qwen3.5:4b"],
        "cloud": "claude-haiku-5-5",
        "why": [
            ["In tests of agents on 9 benchmarks, the most costly model was among the best values on only 1. More reasoning gave equal or lower accuracy in 21 of 36 comparisons.", "hal"],
            ["Trying a cheaper model first and a stronger one only when needed matched the best single model at up to 98% lower cost.", "frugal"],
            ["Qwen 3.5 9B scores 66.1 on calling tools and the 4B scores 50.3.", "qwen35"],
        ],
        "tip": "Start with the cheaper model and move up if it gets your tasks wrong. Mellobell still asks you before a change.",
    },
    {
        "id": "code",
        "label": "Write and change code",
        "note": "Work in a repository",
        "local": ["qwen3.6:27b", "qwen3.6:35b", "qwen3.5:latest"],
        "cloud": "claude-sonnet-5-6",
        "why": [
            ["Cost and accuracy often don’t rise together in agent tests, which included coding, so start in the middle of the range.", "hal"],
            ["Qwen 3.6 27B solves 77.2% of the tasks in a well-known coding test, and the 35B solves 73.4%.", "qwen36"],
        ],
        "tip": "Move up to Claude Opus 5.6 if it gets stuck on long, hard changes.",
    },
]
GUIDE = {
    "jobs": JOBS,
    "sources": SOURCES,
    "limits": "These papers didn’t test the exact models offered here, so this is a starting point and not a ranking. Scores from a model card come from the model’s own maker.",
}
