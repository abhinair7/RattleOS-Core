"""Writes down what somebody said, once they have finished. It runs in a cell without a network, and keeps nothing.

    python final.py FOLDER_OF_THE_MODEL

On its input: a line {"size": bytes, "language": "en"} and then that many bytes of sound, 16,000 numbers of 16 bits a second.
On its output: {"ready": true} once, and then {"text": "..."} for each.
"""

import json
import os
import sys

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")
out, sys.stdout = sys.stdout, sys.stderr  # Nothing that a library prints gets between the answers.

import numpy  # noqa: E402
import torch  # noqa: E402
from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor  # noqa: E402

place = sys.argv[1]
where = "mps" if torch.backends.mps.is_available() else "cpu"
kind = torch.float16 if where == "mps" else torch.float32
words = AutoProcessor.from_pretrained(place, local_files_only=True, trust_remote_code=False)
model = AutoModelForSpeechSeq2Seq.from_pretrained(place, dtype=kind, local_files_only=True, use_safetensors=True, trust_remote_code=False).to(where).eval()


def heard(sound, language):
    given = words.apply_transcription_request(numpy.frombuffer(sound, dtype="<i2").astype("float32") / 32768, language=language, transcript_mode="clean").to(where, dtype=kind)
    with torch.inference_mode():
        said = model.generate(**given)
    return " ".join(words.decode(said, skip_special_tokens=True, audio_chunk_index=given["audio_chunk_index"])[0].split())


def say(**row):
    print(json.dumps(row), file=out, flush=True)


heard(bytes(32000), "en")  # The first one takes longest, so nobody waits for it.
say(ready=True)
while line := sys.stdin.buffer.readline(200):
    ask = json.loads(line)
    sound = sys.stdin.buffer.read(ask["size"])
    if len(sound) != ask["size"]:
        break
    say(text=heard(sound, ask["language"]))
