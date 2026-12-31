# Lines of work, and where AI pays in each

Rattle OS isn't made for one industry. These files say what companies do today, where they lose money, and what can be done about it. The window **Where AI pays** reads them, and `engine/src/reach.rs` works out the plan. No AI is asked.

- `fields/` sorts companies by what they do in 2026: 16 fields with 135 lines of work. A company has one or several, such as refrigeration and cooling for data centers. Each says what changed, what helps today, what could come next, and what is missing for that.
- `industries.json` has the official sectors of the United States, Canada and Mexico (NAICS 2022), and the industries below them that people name most. Banks, insurers and offices ask for this code. It has no line for running AI, and neither does the [proposal for 2027](https://www.govinfo.gov/content/pkg/FR-2026-07-13/pdf/2026-14086.pdf).
- `visits`, `makes`, `moves`, `sells`, `grows`, `books`, `cases`, `projects` and `network` are the nine ways of working. A line of work has one to four of them, so an elevator company and an HVAC company share many ideas.
- `office.json` is what every company has.
- `bases.json` lists what can be connected, and how many hours that takes.

## How a plan comes out

1. Each idea says what is lost today, as numbers multiplied: visits, share that needs a second one, what a visit costs. Every number is a range until the company gives its own.
2. Each idea lists the ways to do it: a table, a fixed rule, a calculation, search, a forecast, a language model, an agent. The way with the best first year wins at the company's size, so a small company often gets a table.
3. Connections are shared. One connection can open five ideas, so the ideas are chosen together. This is solved exactly, and the tests compare it with every combination.
4. An idea brings nothing before it runs. So the plan is the set that brings most in the team's first year, in the order that brings it soonest. In the tests it reaches at least 99.9% of what the best of all possible sets brings.
5. An idea is recommended when its first year comes out ahead in at least 75 of 100 cases. What the law asks stays in the list even if it only costs.
6. Each idea says how long a trial takes before the difference is more than luck.

**The ranges are judgement, not measurements.** The window says so. If you know better figures, with a source, please change them.

## Add a line of work

1. Add it to the file of its field in `fields/`: `name`, what it `does`, what is different `now` with its `source`, the `words` people say, the official `code`, its `kinds` of work, its `ideas`, and what comes `next`: `what`, and `until` when it is missing. Without a source the window says that it is our own view.
2. `usual` lists the official codes for which this line is taken when a company names only its industry.
3. Between two words, `*` means that both stand in one clause: `install*charger` is in "we install and repair chargers".
4. If something is lost there that no other line loses, add an idea to the same file. Its `first` is either an app that is there already or a sentence that the Builder knows. What the law asks goes into `must`, with its `law`: a name and a link.
5. `tests/test_industry.py` tries every line, every industry, every sentence and every connection.
