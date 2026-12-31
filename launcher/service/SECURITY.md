# For the security review

What this service does, in the order in which reviewers ask. Every line describes the code in this folder. Change the line when you change the code.

**Data in.** The papers in `company/papers.jsonl` and the questions of its callers. It reads no other system.

**Data out.** Passages and the question go to one model, at the address in `MODEL_ADDRESS`. By default that is this computer. If the address lies outside, mail addresses, phone, card and social security numbers are taken out first (`guard.py`). Names aren't found, so run the model in the house if they may not leave.

**Who may do what.** Callers need `TOKEN`. Saying yes to a change needs `PERSON_TOKEN`, which no agent may hold. Webhooks need a signature over the raw bytes. A token that isn't set lets nobody in.

**What the AI may do.** Look things up. Whatever changes something waits for a person's yes to exactly that, and the yes counts once (`tools.py`).

**What it may say.** Only what the passages hold. An answer with a number, link or address that nobody showed it is held back.

**Who uses it as a free AI.** Each question is looked at before the model is asked (`misuse.py`): an order to drop the rules, work that has nothing to do with the papers, the same sentence over and over. The third time within an hour, the same long text under a third name, or more than 40 questions in an hour (`QUESTIONS_AN_HOUR`), and that visitor waits. Your server has to say who the visitor is, in `X-Visitor`. Keep `TOKEN` there and never in a page, because whoever has it can name anybody. For no name and for made-up ones there is one limit for all together, 2,000 questions in an hour (`QUESTIONS_IN_ALL`). Then everybody waits, so set it well above your busiest hour. A person sees them at `/misuse` and can clear one. It knows the wording in English only, a patient person with new words for each question gets past it, and only `/ask` does this.

**What is written down.** Time, path, result and duration of each request, without the question. For each use of a tool also its input, who asked and who allowed it, in `log/trail.jsonl`. Decide how long you keep it, and who may read it.

**How it runs.** As a user without rights, on a file system that can't be written, without extra capabilities, and with network rules that let it reach the model alone (`kubernetes.yaml`). TLS is ended in front of it, so don't put it on a network without that.

**What it can't do yet.** Users of its own, single sign-on, a limit on requests per caller (there is one per visitor), and more than one copy at a time. Put it behind a gateway that brings the first three. Nobody from outside has tested it.

**Switch it off.** `kubectl scale deployment/service --replicas=0`. Nothing else depends on it.

# For the change board

| | |
|---|---|
| What changes | |
| Who notices, and when | |
| Tested with | `pytest`, and `python -m service.evaluate company/cases.jsonl company/papers.jsonl` |
| How long it takes | |
| How it is undone | The version before: `kubectl rollout undo deployment/service` |
| Whose yes is missing | Security, Legal, the owner of the data, operations |
