# Questions across linked tables

"Which customers have a load booked from today on, and still no driver?" needs three tables. Rattle OS finds how the tables belong together, writes the query, checks it, runs it, and shows the answer with its SQL and a map of the tables that it went through. It only ever reads.

## Two ways to an answer

1. **Without a model.** The engine reads the question itself (`engine/src/own.rs`, `engine/src/tied.rs`). It answers plain wordings in a tenth of a second, and nothing at all while a word in the question means nothing to it.
2. **With a model**, also one on this computer. The model writes one SELECT. Rattle OS doesn't run that text. It reads the query (`engine/src/query.rs`), looks up every table and column, holds it against the question, and writes the statement anew. What doesn't fit goes back to the model with the reason, at most three times.

What is checked before anything runs:

- Every day, number and name in the query was said in the question or stands in the tables.
- "Not", "never", "or" and "at least $100" in the question have something in the query that stands for them.
- Tables are joined by the columns that tie them, and by both columns where two are needed.
- No row is counted twice in a sum, an average or a count.
- "Which one has the most" shows all that are equal, and "buildings without a ticket" means the building and not one of its units.
- Words of the question that nothing in the query stands for are named beside the answer.

A person can keep a single column away from every AI. A model then doesn't learn that it exists, and a query that names it is refused.

## Mistakes planted on purpose

144 right queries for six made-up companies, written by hand. A program puts one mistake at a time into them, and Rattle OS reads them as if a model had written them.

| The mistake | Planted | Put right | Sent back with the reason | Let through, with the unused word named | Let through |
| --- | --- | --- | --- | --- | --- |
| A condition is missing | 52 | 0 | 11 | 36 | 5 |
| Rows count more than once | 12 | 11 | 1 | 0 | 0 |
| Another number | 8 | 0 | 8 | 0 | 0 |
| Another name or value | 95 | 0 | 88 | 7 | 0 |
| Another year | 70 | 0 | 70 | 0 | 0 |
| Only the first row is shown | 71 | 64 | 5 | 0 | 2 |
| Joined by the wrong column | 86 | 0 | 86 | 0 | 0 |
| All | 394 | 75 | 269 | 43 | 7 |

Strictness has a price: 9 of the 144 right queries are sent back at first, because they rest on something that the question doesn't say. When a model insists, its query runs, and the unused words are named.

**On the two companies that nobody had looked at, it is much stricter than it should be:** 17 of their 48 right queries are sent back at first. Of 131 more mistakes planted there, none got through without a word. `python3 ci/tables.py check` counts all eight companies together.

`python3 ci/tables.py check`

## Two companies that nobody had looked at

Made-up companies with linked tables, 24 questions that can be answered and 8 that can't, written by others who didn't know the program. The model is `qwen2.5:7b` on an M4 with 16 GB. "The usual way" is the usual recipe: the tables, three sample rows of each, the question, "write SQL", and up to two repairs when the database refuses. This is the first and only run of the finished version on them.

| Company | Way | Right | Not answered | Wrong | Refused, of 8 without an answer | A question takes |
| --- | --- | --- | --- | --- | --- | --- |
| Equipment rental | Rattle OS | **11 of 24** | 0 | 13 | 7 | 41 s |
| | Usual way | 5 of 24 | 2 | 17 | 8 | 13 s |
| Staffing agency | Rattle OS | **8 of 24** | 0 | 16 | 7 | 105 s |
| | Usual way | 5 of 24 | 0 | 19 | 8 | 29 s |

Together 19 of 48 against 10 of 48. That is better, and it isn't good: **with a model this small, most answers to hard questions about tables that it has never seen are wrong.** So the SQL and the map always stand beside the answer, and words of the question that nothing in the query stands for are named. They were named beside 21 of the 31 wrong answers, and also beside 13 of the 19 right ones. Rattle OS takes three times as long, because it sends queries back. A larger model hasn't been tried here.

Without a model, Rattle OS answered 1 of these 48 right and 2 wrong, and said of the others that it can't.

The columns that hold one of a few choices were loaded as plain text, since the files gave no list of them.

## The companies that were looked at while building

These numbers are first runs of the version of that day, or later ones. They say what helped, and they are no proof.

| Company | Without a model, first run | Without a model, now | Usual way with the model | Rattle OS with the model |
| --- | --- | --- | --- | --- |
| Shops | 17 right, 6 wrong | 23 right, 0 wrong | | |
| Trucking | 3 right, 4 wrong | 8 right, 0 wrong | 7 right, 14 wrong | 20 right, 4 wrong |
| Law firm | 1 right, 5 wrong | 6 right, 0 wrong | 12 right, 12 wrong | 18 right, 6 wrong |
| Wholesaler | 1 right, 0 wrong | 1 right, 0 wrong | 14 right, 10 wrong | 14 right, 10 wrong |
| Property manager | 0 right, 3 wrong | 3 right, 0 wrong | 10 right, 11 wrong | 12 right, 13 wrong |

Of 24 each. What is missing was not answered. "Wrong" with a model can also be an answer to a question that has none.

## What didn't work

- **A small language of our own instead of SQL.** The model filled in lines such as "count loads where status is booked". It looked good on the companies that it was built on, and then lost to plain SQL on the first two that it hadn't seen: 14 of 48 right against 24. It was removed.
- **JSON to fill in.** The model wrote nonsense into it.
- **Asking the model whether something is missing in its query.** It said yes and no at random.

## What isn't known

- For PostgreSQL the queries are written in its own spelling, but that has not been run against a real server yet.
- A condition that the model leaves out is only named when its word stands nowhere in the query. Of 52 planted, 5 got through without a word.
- 100,000 rows take 0.4 seconds for a question, and 1.1 seconds for "who had no job since November".

## Do it again

```bash
python3 ci/tables.py
```

```bash
python3 ci/tables.py check
```

```bash
python3 ci/tables.py qwen2.5:7b
```

```bash
python3 ci/tables.py usual qwen2.5:7b
```

The two companies that nobody had looked at are `seventh` and `eighth`. Now somebody has.

```bash
python3 ci/tables.py qwen2.5:7b seventh eighth
```
