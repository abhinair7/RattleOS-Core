"""Better hearing, for an owner who wants it. How it comes and where it runs is in specialist.py.

Apple's words show while somebody speaks. When they have finished, this model writes the final text, and the company's own names are
put right. Where Apple's recognizer isn't there, as on a small ARM Linux computer, this model does all the hearing by itself. On 72 recordings of computer voices it got 1.5 words of 100 wrong in a quiet room and 4.1 in a loud office, where Apple's
got 8.5 and 17.8. If it is slow or stops, Apple's words stand where there are any.
"""

from pathlib import Path
import re

from .specialist import Specialist

TOLD = {"id": "hearing", "drawer": None, "rows": [], "how": "", "asks": []}
ASKED = re.compile(r"(?i)(?:please )?(?:(?:can|could|would) you )?(?:hear(?: me)? better|listen better|improve (?:your|the) (?:hearing|listening|speech recognition)|(?:use|get|install|download|switch to|turn on) (?:a |the )?(?:better|best) (?:hearing|listening|ears|speech (?:model|recognition)|voice (?:model|recognition)))(?: please)?[.!?]*"
                   r"|(?:why )?(?:do(?:n.t| not)|did(?:n.t| not)|can(?:.t|not)|never) you (?:hear|understand) me(?: (?:well|right|properly|correctly))?[.!?]*|you (?:do(?:n.t| not)|did(?:n.t| not)|can(?:.t|not)|never|keep) (?:hear|mishear|mishearing)(?:ing)?(?: me)?(?: (?:well|right|properly|correctly))?[.!?]*|you misheard(?: me)?(?: again)?[.!?]*"
                   r"|(?:please )?(?:can you |could you )?(?:use|get|install|download|switch to) (?:open ?ai.s )?whisper(?: (?:for|to) .{1,30})?[.!?]*|(?:turn off|remove|delete) (?:the )?better (?:hearing|ears)[.!?]*")


def asked(text):
    return {**TOLD, "say": "I’ll show you.", "more": "", "specialist": "hearing"} if ASKED.fullmatch(" ".join(str(text).split())) else None


class Better(Specialist):
    KEY, NAME, LICENCE = "hearing", "Cohere Transcribe 2 Nano", "Apache 2.0"
    FROM = "https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano/resolve/d99838e261282b5198596c33d7a106ca66230ff0/"
    FILES = {  # Its size, and what its bytes have to add up to.
        "config.json": (1936, "257e3681520efc671c34dc065cb04efdb93cb0688ace7654ea2662e5ee506d95"),
        "generation_config.json": (250, "66f1c7bee7c16a0ec29b660a9c178693aa3aebc527b5b49491eae5485f947bf4"),
        "processor_config.json": (1187, "c6b8badb39b4621af0348edf9c2fca088ff178d8b6e664933c5023ced493b773"),
        "special_tokens_map.json": (4086, "d385b32b139031cd70ae6d5010b6ad47803e4e5e672418a8e2a10353eddb09bf"),
        "tokenizer.json": (1816684, "e1d0e811976d86979b8d4320d26b52c626b45588b1d9bb39846613bdb054fee5"),
        "tokenizer_config.json": (4238, "9acb489676f6933e83f121cb0974d1f055b283dca5b7bf7c99cc647c7942abc3"),
        "chat_template.jinja": (1921, "54a355aeca36937a3152140f93316847497717c68bdcbd534ec0db154812746c"),
        "model.safetensors": (912147414, "4b59b6cec716eb988ac7e2e519293d42c5ddd6c615f58914849508f6d2bedc14"),
    }
    PROGRAM = Path(__file__).resolve().parents[1] / "infra/voice/final.py"
    MEMORY, ROOM = 16 * 2**30, 4 * 10**9
    ALSO = {"linux_arm64": 7 * 2**30}  # A small board has no desktop to feed, so it needs less than a Mac.
    SPEAKS = {"ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh"}

    def final(self, sound, language, seconds=None):
        """The words of a whole recording, or None if Apple's have to do."""
        language = str(language)[:2].lower()
        if language not in self.SPEAKS or len(sound) < 3200:
            return None
        text = (self.ask({"language": language}, sound, seconds or 1.5 + len(sound) / 32000 * 0.1) or {}).get("text")
        return text.strip() if isinstance(text, str) and text.strip() else None
