# When something is wrong

Stop the harm first, then look for the cause. Write down the time of each step.

| What you see | Look here | Do this |
|---|---|---|
| No answer at all | `kubectl get pods -l app=service`, then `kubectl logs --previous deployment/service` | `kubectl rollout undo deployment/service` if it began with a release |
| "The model doesn't answer right now" | Whether the address in `MODEL_ADDRESS` answers | Nothing is lost. People get the places in the papers until the model is back |
| "The papers don't say" far more often | `python -m service.evaluate company/cases.jsonl company/papers.jsonl` | If fewer are found than before, take yesterday's papers back and read what changed |
| Many answers are held back | The same with `--model`, and look for "held back" | The model changed, or a paper tells it to say something. Go back to the old model, and read the newest papers |
| 401 for everybody | Whether `TOKEN` is set, and the same on both sides | Set it again. The service never lets anybody in without one |
| A change was allowed that shouldn't have been | `log/trail.jsonl`: who asked, who allowed it, and when | Undo it in the system where it happened, and give that person a new token |
| Customers say they have to wait for an hour | `/misuse` with `PERSON_TOKEN`: who, and why | Clear them at `/misuse/clear`. If it happens often, raise `QUESTIONS_AN_HOUR`. If everybody waits, the log says that the chat reached its limit: raise `QUESTIONS_IN_ALL`, or find who fills it |
| Something new makes trouble | `flags.json` | Set its number to 0. It counts at once |

**Wake somebody up when** `/health` fails for five minutes, or a change was allowed that nobody can explain. Everything else can wait for the morning.

**Afterwards**, within a week: what happened, when it was noticed, why it wasn't noticed earlier, and one thing that will catch it next time. No names.

| Who | Name | Reached at |
|---|---|---|
| Owns the service | | |
| Owns the papers | | |
| Decides at night | | |
