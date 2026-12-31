# What Rattle OS remembers

Say "Remember that Keller wants pallets, not boxes" anywhere, and Rattle OS keeps the sentence as you said it, with its day. It comes back when somebody asks about it, and an assistant gets it when its question is about it. The window **Memory** shows everything that is kept, what has replaced what, and which facts an assistant reads for a sentence that you type.

It needs no model and no network.

## Rules

- **Nothing is kept without a yes.** A sentence that sounds like something worth keeping is offered, never taken.
- **A newer fact replaces the older one, if you say so.** "Keller moved to Akron" looks like it takes the place of "Keller is in Dayton", so Rattle OS asks. The older one stays in its history, marked as past.
- **A fact can have an end.** "We close at noon until January 3" stops counting on January 4.
- **Forgotten means gone.** The words are overwritten in every file of this computer that held them, with everything that the fact had replaced. The log keeps that a fact was forgotten, and never what it said.
- **It stays here.** No fact goes to a model elsewhere until a person switches it on for that fact.

Two limits. Backups that were made before still hold a forgotten fact, until they are deleted or run out. On a solid-state drive nobody can promise that overwritten words can't be recovered with special equipment, so the drive should be encrypted.

It isn't a calendar. It says a fact when you ask, and doesn't remind you of a task yet.

## How well it finds and forgets

Made-up companies, each with four months of remarks told one after the other, then 40 questions weeks later. A third of the questions has no answer: it was forgotten, its time has passed, or it was never told. Others wrote the sets without seeing this program. The usual way is a search that puts the most similar remarks first (BM25).

| Company | Way | The right fact first | Among those shown | Says nothing when it doesn't know | Shows something outdated or forgotten |
| --- | --- | --- | --- | --- | --- |
| Veterinary practice, the first and only run of the finished version | Rattle OS | **18 of 28** | 21 | 5 of 12 | 7 times |
| | Usual way | 13 of 28 | 21 | 0 of 12 | 18 times |
| Catering company, first run of an earlier version | Rattle OS | 14 of 28 | 15 | 6 of 12 | 5 times |
| | Usual way | 10 of 28 | 18 | 0 of 12 | 22 times |

So the gain is in what it leaves out, more than in what it finds. In 7 of 12 cases it still shows a fact where it should say that it doesn't know. It shows the fact itself with its day, and never words of its own, so a person sees that it isn't the answer.

At the veterinary practice, 3 of 3 wishes to forget found the right facts. Of 13 remarks that replaced an older one, 8 were named by themselves, and 12 stood among the three that a person can pick from.

## What didn't work

- **A fixed bar for "similar enough".** Set for one company, it was wrong for the next. Now a word that few facts have counts more, and what the question names has to be there.
- **Closeness of words from macOS** (`infra/words/alike.swift`) helps to find "supplier" for "vendor". Below a closeness of 0.55 it did more harm than good, so it isn't used there.
- **What only the world knows**, such as that the lawyers are Harrow & Vale, isn't found without a model.

## What a review found

A review after the first push found that a model elsewhere could look a private fact up, as long as no customer or supplier was kept here. That is fixed, with a test. New words for a fact that was allowed to leave stay here until a person allows them again.

## Do it again

```bash
python3 ci/memory.py
```

With a model that answers from what the memory gives it (not measured yet):

```bash
python3 ci/memory.py qwen2.5:7b
```
