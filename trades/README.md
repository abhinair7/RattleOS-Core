# Industries, and where AI pays in each

RattleOS isn't made for one industry. These files say how companies earn, where they lose money, and what can be done about it. The window **Where AI pays** reads them, and `engine/src/reach.rs` works out the plan. No AI is asked.

- `industries.json` has the official sectors of the United States, Canada and Mexico (NAICS 2022), the industries below them that people name most, the words people use for each, and the kinds of work that it does.
- `visits`, `makes`, `moves`, `sells`, `grows`, `books`, `cases`, `projects` and `network` are the nine kinds of work. An industry is one to three of them, so an elevator company and an HVAC company share most ideas.
- `hvac.json` is what only one industry has. `office.json` is what every company has.
- `bases.json` lists what can be connected, and how many hours that takes.

## How a plan comes out

1. Each idea says what is lost today, as numbers multiplied: visits, share that needs a second one, what a visit costs. Every number is a range until the company gives its own.
2. Each idea lists the ways to do it: a table, a fixed rule, a calculation, search, a forecast, a language model, an agent. The way with the best first year wins at the company's size, so a small company often gets a table.
3. Connections are shared. One connection can open five ideas, so the ideas are chosen together. This is solved exactly, and the tests compare it with every combination.
4. An idea is recommended when its first year comes out ahead in at least 75 of 100 cases, and when the team has the hours.
5. Each idea says how long a trial takes before the difference is more than luck.

**The ranges are judgement, not measurements.** The window says so. If you know better figures, with a source, please change them.

## Add an industry

1. Add a line to `industries.json` with its code, its title from the [official list](https://www.census.gov/naics/), the kinds of work and the words people use.
2. If something is lost there that no other industry loses, add a file like `hvac.json` and name it under `own`.
3. An idea's `first` is either an app that is there already or a sentence that the Builder knows. `tests/test_industry.py` tries every sentence, every industry and every connection.
