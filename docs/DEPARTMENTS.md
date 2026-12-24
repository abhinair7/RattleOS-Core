# Every department

What each department of a manufacturer struggles with, decides and measures, and what RattleOS does for it without the internet and without a model. Part I of [PLAN.md](PLAN.md). Test values are in [PLAN_FACTS.md](PLAN_FACTS.md); where the figures come from is at the end.

**One company, not 30 apps.** Departments share records. One late delivery is a purchase for buying, a stopped job for production, a new date for the customer and a gap in cash for finance. Each department sees its own side of the same record, and each KPI has one definition for all.

**Every department's window works the same way:** one real object, the one thing that needs a person now, the decision with what it changes elsewhere, and the KPIs in the drawer. A KPI without the records behind it says what is missing. A change counts as real only when it beats chance.

## Making things

### Production
- **Hurts:** stops nobody can explain; the plan is out of date by ten in the morning.
- **Decides:** which job runs next on which machine, and whether to stop for a fault.
- **KPIs:** OEE = availability × performance × quality; output against plan; scrap share; time per changeover.
- **RattleOS:** names the biggest loss in minutes and money, and shows which orders a stop makes late.
- **Object:** a machined crate of finished parts.

### Planning
- **Hurts:** promises made without looking at capacity; the plan lives in one person's spreadsheet.
- **Decides:** what can be promised for when, and what gives way when something breaks.
- **KPIs:** schedule attainment = planned work completed / planned work; forecast error (MASE) and bias; on-time promises.
- **RattleOS:** schedules jobs against machines, people and materials; answers "can we promise the 14th?" with a chance, and shows which order pays for it.
- **Object:** a planning board with real job cards.

### Quality
- **Hurts:** the same fault comes back; paper checks nobody can search.
- **Decides:** release, rework, scrap or stop; which cause to go after first.
- **KPIs:** first-pass and rolled yield; Cp and Cpk; faults per million; days to close a corrective action; cost of poor quality = internal + external failure cost.
- **RattleOS:** control charts that separate a real shift from noise; traces a bad batch to its material, machine and customers; checks weeks later whether a fix held.
- **Object:** a micrometer.

### Maintenance
- **Hurts:** reactive work eats the week; knowledge leaves with people.
- **Decides:** repair now or wait for the planned stop; which spare to keep.
- **KPIs:** MTBF, MTTR, availability; planned share of work; schedule compliance; maintenance cost per hour run.
- **RattleOS:** finds repeating stops by machine, shift and material; plans service into gaps in the schedule; weighs a spare's cost against the stop it prevents.
- **Object:** a cutaway bearing.

### Process improvement and industrial engineering
- **Hurts:** many ideas, no proof of which helped.
- **Decides:** which bottleneck to work on and whether a change stays.
- **KPIs:** cycle time against takt time; lead time; work in progress; savings confirmed.
- **RattleOS:** finds the bottleneck from job times; compares before and after with a margin of error, and says how long to test first.
- **Object:** a stopwatch.

### Safety, health and environment
- **Hurts:** near misses go unreported; actions stay open.
- **Decides:** what to stop today and which risk to remove first.
- **KPIs:** incident rate = cases × 200,000 / hours; DART; near misses reported; corrective actions closed on time; training complete.
- **RattleOS:** a near miss reported by voice in under a minute, without a name if wanted; open actions chased; few reports flagged as a warning, not a success.
- **Limits:** names and injuries are locked to those responsible.
- **Object:** a hard hat.

### Energy and facilities
- **Hurts:** the bill arrives a month late, and nobody knows which machine caused it.
- **Decides:** what to switch off, shift to cheaper hours or replace.
- **KPIs:** energy per good part, adjusted for output and weather; peak load; idle use; Scope 1 and 2 emissions.
- **RattleOS:** reads meters over Modbus or files; finds use while nothing runs; prices each finding.
- **Object:** an electricity meter.

## Buying and moving

### Purchasing
- **Hurts:** savings that never reach the books; too much hangs on one supplier.
- **Decides:** who gets the order, when to negotiate, when to add a second source.
- **KPIs:** confirmed savings; spend under management; purchase price variance = (paid − standard price) × quantity; supplier on-time and reject rates; share that hangs on one supplier.
- **RattleOS:** compares quotes at the full cost, with lateness and rejects included; shows contracts and prices about to expire.
- **Object:** a sealed quote folder.

### Supply chain and materials
- **Hurts:** a part is missing and the job stops; too much of everything else ties up cash.
- **Decides:** what to order, when, from whom and how much.
- **KPIs:** on time in full; days of inventory; forecast error; weeks that ran short; share of stock that hasn't moved.
- **RattleOS:** the supply chain window, already built, plans from real delivery times and shows which orders wait. Its 14 faults are fixed first.
- **Object:** bars of metal on a rack.

### Warehouse
- **Hurts:** the system says 40 and the shelf says 31.
- **Decides:** what to count today, where to put it, who picks what.
- **KPIs:** inventory accuracy; picking accuracy; dock-to-stock time; on-time shipments; space used.
- **RattleOS:** chooses the few places worth counting today; scans with a phone on the local network; keeps stock as movements, so every difference has a history.
- **Object:** a crate with a label.

### Shipping
- **Hurts:** rush freight that nobody approved; damage claims past their deadline.
- **Decides:** carrier, day and whether to combine loads.
- **KPIs:** on time in full; freight cost per order; rush share; damage rate.
- **RattleOS:** shows why each rush shipment happened and which department could have prevented it.
- **Object:** a strapped pallet.

### Trade compliance
- **Hurts:** rules change fast, and one wrong classification can stop a shipment.
- **Decides:** may this part go to this customer in this country, and with which papers.
- **KPIs:** parts with a checked classification; screenings done before shipping; days for a license; papers corrected afterwards.
- **RattleOS:** no shipment is cleared without a classification and a screening against the saved list; a similar name is a "possible match" that a person decides; the list shows its date.
- **Limits:** no legal advice.
- **Object:** a customs seal.

## Designing

### Product engineering
- **Hurts:** production builds from an old drawing; changes wait at every handover.
- **Decides:** release, change or hold; make or buy.
- **KPIs:** days per engineering change and where they were spent; changes after release; launch on time; cost against target.
- **RattleOS:** a change shows every open job, stock item, supplier and order it touches before anyone approves; only the current revision reaches the shop floor.
- **Object:** a folded technical drawing.

### Projects and programs
- **Hurts:** "90% done" for three months.
- **Decides:** what to cut, delay or staff.
- **KPIs:** milestones on time; cost against plan; open risks; benefit delivered.
- **RattleOS:** gives finish dates as a range from how past tasks really went; shows which task moves the end date.
- **Object:** a surveyor's level.

### Software, data and AI
- **Hurts:** nobody knows whether the AI helps, or what it costs.
- **Decides:** which model, which limit, what goes live.
- **KPIs:** the five DORA measures; error budget; right answers per dollar; answers a person had to correct.
- **RattleOS:** parts B, E, F and G of the plan.
- **Object:** a keyboard switch.

## Selling and serving

### Sales
- **Hurts:** deals go quiet and the forecast is hope.
- **Decides:** which customer to call today and which deal to drop.
- **KPIs:** win rate; pipeline against target; length of the sales cycle; share of revenue from the largest customers.
- **RattleOS:** forecasts from how past deals really moved; lists quiet deals with the last promise made; drafts updates that a person sends.
- **Object:** a desk telephone.

### Quoting
- **Hurts:** quotes take a week, and nobody checks whether the last one made money.
- **Decides:** price, date, or no bid.
- **KPIs:** hours from request to quote; win rate by customer and part type; margin quoted against margin made; reasons for no bid.
- **RattleOS:** starts from the machining window's real cutting time, material prices and past jobs like this one; shows the chance of losing money at each price.
- **Object:** a caliper on a sample part.

### Marketing
- **Hurts:** clicks are counted, orders aren't.
- **Decides:** which show, page or campaign gets the money.
- **KPIs:** qualified requests; cost per request; requests that became orders; revenue by source.
- **RattleOS:** follows a request from its source to a paid invoice; says when there are too few to tell.
- **Object:** a trade show badge.

### Order desk and customer service
- **Hurts:** orders arrive by email and get typed again; customers ask "where is it?".
- **Decides:** accept, clarify or offer another date.
- **KPIs:** orders without a mistake; time to confirm; first answer; solved at first contact; satisfaction.
- **RattleOS:** turns an email into an order for checking; marks what differs from the quote; answers "where is it?" from live records.
- **Object:** a brass counter bell.

### Customer success
- **Hurts:** a customer leaves and the signs were there for months.
- **Decides:** whom to visit before it's too late.
- **KPIs:** net and gross revenue retention; repeat orders; complaints per customer; late deliveries per customer.
- **RattleOS:** warns when a customer orders later or less than their own habit, with the reasons in the records.
- **Object:** a visitor's book.

### Field service and warranty
- **Hurts:** the technician arrives without the part.
- **Decides:** send whom, with what; repair, replace or refuse.
- **KPIs:** fixed at first visit, within 30 days; time to repair; warranty cost / sales; claims per 1,000 units shipped.
- **RattleOS:** suggests parts from what similar faults needed; works offline at the customer; sends warranty patterns back to quality.
- **Object:** a tool case.

## Money

### Cash, receivables and payables
- **Hurts:** customers pay late; invoices are paid twice.
- **Decides:** whom to remind, what to pay this week.
- **KPIs:** DSO = receivables / revenue × days; DPO = payables / cost of goods × days; cash conversion cycle = DSO + DIO − DPO; cost per invoice; overdue share.
- **RattleOS:** forecasts 13 weeks of cash from how each customer really pays; matches order, receipt and invoice; holds back a second payment. It never pays anything itself.
- **Object:** a ledger.

### Closing the books and planning
- **Hurts:** the month closes when the next is half over.
- **Decides:** where the plan and reality differ enough to act.
- **KPIs:** days to close; corrections after closing; forecast against actual; operating margin.
- **RattleOS:** a closing list where each item checks itself; explains a difference by price, volume and mix.
- **Object:** a bound annual book.

### Product cost
- **Hurts:** the best seller may be losing money.
- **Decides:** raise the price, change the process or stop.
- **KPIs:** real against standard cost; margin per hour on the bottleneck machine; scrap cost.
- **RattleOS:** cost per job from real time, material and scrap; ranks products by margin per bottleneck hour.
- **Object:** a precision scale.

## People

### Hiring and people
- **Hurts:** open jobs for weeks, new people gone within months.
- **Decides:** where to hire, train or change a shift.
- **KPIs:** turnover = leavers / average headcount; leavers in the first 90 days; days to fill a job; absence; open jobs.
- **RattleOS:** shows by team where people leave and what those teams share; keeps each hiring step moving.
- **Limits:** never scores or ranks a person. Small groups are hidden. Pay and health data stay locked.
- **Object:** a punch clock.

### Skills and training
- **Hurts:** one person can run the five-axis machine, and they retire in May.
- **Decides:** who learns what next.
- **KPIs:** machines with at least two trained people; certificates about to expire; time until someone works alone.
- **RattleOS:** a job isn't cleared for someone whose certificate has expired; finds skills that hang on one person; turns a video or notes into plain steps for checking.
- **Object:** a ring of keys.

## Protecting the company

### Legal and contracts
- **Hurts:** contracts renew themselves; nobody finds the clause.
- **Decides:** sign, change or end.
- **KPIs:** days to sign; contracts with a known end date; obligations met on time; outside counsel cost.
- **RattleOS:** reads dates, renewals and liabilities by rules, with the passage beside each; reminds before the notice period ends.
- **Limits:** no legal advice.
- **Object:** a notary's seal.

### IT
- **Hurts:** the same ten requests all day; nobody knows what is installed.
- **Decides:** fix, replace or automate.
- **KPIs:** solved at first contact; cost per request; time to restore; satisfaction; devices with current updates.
- **RattleOS:** a request system that groups repeats and suggests a workflow; an inventory of devices and rights.
- **Object:** a network switch.

### Security, office and plant
- **Hurts:** old machines that can't be updated; ransomware that stops production.
- **Decides:** what to cut off, what to patch, how to keep producing.
- **KPIs:** time to detect and to restore; backups that were really restored; old machines behind a barrier; known flaws open past their date.
- **RattleOS:** part A of the plan; restores a backup as a test and times it; reads the plant network without ever writing to it.
- **Object:** a padlock.

### Risk and internal audit
- **Hurts:** findings repeat year after year.
- **Decides:** what to check first and what to accept.
- **KPIs:** findings closed on time; repeat findings; high risks with an owner.
- **RattleOS:** tests every record, not a sample; the chained log shows who did what; "worth a look" links from the knowledge graph.
- **Object:** a magnifying glass.

## Leading

### Leadership
- **Hurts:** ten reports, ten different numbers.
- **Decides:** where the next dollar and hour go.
- **KPIs:** on-time delivery, margin, cash, safety, people leaving, dependence on one customer, supplier or provider.
- **RattleOS:** one page where each number opens down to the record behind it; three decisions waiting, each with its cost of waiting; decision memos brought back on their date.
- **Object:** a ship's compass.

## On a farm
The same shape with other records: **fields and crops** (water balance, growing degree days, cost and margin per acre), **livestock** (feed cost, growth, losses), **machinery** (hours, service before harvest), **selling** (contracts against expected harvest; no trading advice), **finance** (current ratio, debt to assets, cost groups), **compliance** (treatments, lots and certificates). Formulas and tests are in PLAN_FACTS.

## In other trades
The departments above were read for a manufacturer. `trades/` holds what other companies live from. It sorts them by what they do in 2026: 16 fields with 135 lines of work, from GPU clouds and data center cooling to dental offices and quarries. A company picks one or several. The 113 official industries stand beside them, for banks, insurers and offices that ask for the code. HVAC goes deepest, with 12 lines of work.

### HVAC and field service
- **Hurts:** contracts lapse unnoticed, the van leaves without the part, calls go unanswered in the evening, reports are typed up after the last visit, old systems fail on the hottest day and the customer takes whoever comes first.
- **Decides:** who drives where; repair or replace; which contracts to call about; what a guarantee of running hours would cost.
- **KPIs:** fixed on the first visit, second visits within 30 days, contracts renewed, quotes won and days until the quote, billed share of paid hours, leak rate per system.
- **RattleOS:** works out which of about 25 ideas pay at this size and which connections they share. Leak rates and repair dates come out by arithmetic. An agent is suggested for one of them.
- **The law:** since January 1, 2026, leak rules cover systems from 15 pounds of a refrigerant with an HFC or a substitute with a warming potential above 53, except home and light commercial air conditioning ([EPA](https://www.epa.gov/system/files/documents/2026-01/er-r-fact-sheet-leak-repair-2026-01-13_1.pdf)).
- **Object:** a pressure gauge.
- **To do:** customers' installed systems as records, dispatch, contracts, quotes, warranty.

## Records to add
Most departments need the same few. This order opens the most windows with the fewest new tables.

| Step | Records | Opens |
|---|---|---|
| 1, done 2026-12-23 | Job steps with times, inspections and faults (`apps/making.py`) | Production, planning, quality, improvement, product cost |
| 2 | Service jobs, spares, meter readings | Maintenance, energy, field service, warranty |
| 3 | Contacts, deals, quotes, requests | Sales, quoting, marketing, order desk, customer success, IT |
| 4 | Bills, payments, budget, contracts | Cash, closing, purchasing, legal |
| 5 | People, skills, certificates, incidents (locked) | People, training, safety |
| 6 | Part revisions, changes, projects | Engineering, projects |
| 7 | Classifications, screening list, findings, decisions | Trade, audit, leadership |

Production, Planning and Quality pass the first three of the tests below. The published examples are in the tests of `engine/src/shop.rs` (OEE), `quality.rs` (control limits, Cpk) and `schedule.rs` (job shops with a known best plan). Nobody who does these jobs has tried them yet.

A department is done when its KPIs match a published example, its main decision works with the network and all models off, it says what is missing on an empty company, and someone from that job, or the closest review we can get, finds it useful.

## Figures behind this

**Read in the original**
- What manufacturers call their biggest challenges ([NAM, Q2 2026](https://nam.org/wp-content/uploads/securepdfs/2026/06/NAM_2026_Q2_Outlook_Survey_Writeup.pdf)): raw material costs 83.1%, trade uncertainty 71.8%, health care and insurance 70.0%, transport 61.0%, supply chain 50.2%, finding and keeping people 47.0%. So cost, trade and people matter as much as supply.
- The 28 plant metrics that manufacturers use most ([LNS Research and MESA](https://blog.lnsresearch.com/blog/bid/188295/28-manufacturing-metrics-that-actually-matter-the-ones-we-rely-on), from 2013 and 2014). The production, quality, planning and safety KPIs above follow it.
- Warehouse: the most tracked are on-time shipments, dock-to-stock time and space used ([WERC 2026](https://www.mmh.com/article/wercs_2026_dc_measures_report_delivers_benchmarks)).
- Maintenance: 82% have a maintenance system, and in only 39% does the whole team use it regularly ([Limble](https://www.manufacturingdive.com/news/maintenance-teams-downtime-AI-limble/832416)). Ease of use is the real fault to fix.
- Warranty: US manufacturers paid 1.30% of product sales in claims in 2025 ([Warranty Week](https://www.warrantyweek.com/archive/ww20260416.html)).
- People: 2.4% of US manufacturing workers left their job in October 2026, counting quits, layoffs and the rest ([BLS](https://api.bls.gov/publicAPI/v1/timeseries/data/JTS300000000000000TSR)).
- Audit: the top risks named in North America are cybersecurity 85%, digital disruption 69%, people 45% ([IIA](https://www.theiia.org/globalassets/site/foundation/research/2026-2027-na-briefing-en-riskinfocus.pdf)).
- Purchasing: the risk measures rated most effective are a second source 74% and seeing into the supply chain 64% ([Deloitte](https://deloitte.com/us/en/about/press-room/2025-chief-procurement-officer-survey.html)).
- Cash conversion cycle = DSO + DIO − DPO ([Hackett](https://www.thehackettgroup.com/working-capital/)).

- Use of AI by sector: 18% of all US firms at the end of 2025. Information 38%, professional services 34%, education 31%, finance 30%, real estate 24% ([Census Bureau](https://www.census.gov/library/working-papers/2026/adrm/CES-WP-26-25.html)). In May 2026 it was 19.8%, and 37% of firms with 250 people or more ([Census Bureau](https://census.gov/library/stories/2026/05/ai-use-businesses.html)).
- IT teams spend 36% of their time on connecting programs, and 27% of a company's programs are connected ([MuleSoft, 2026](https://www.salesforce.com/news/stories/connectivity-report-announcement-2026/), a maker's survey). So the plan looks for connections that open several ideas.
- 38% of commercial HVAC contractors saw a measurable effect of AI in 2026, after 17% in 2025 ([ServiceTitan through Contracting Business](https://www.contractingbusiness.com/industry-news/news/55367379/servicetitan-report-finds-ai-adoption-doubles-among-commercial-hvac-contractors), a maker's survey).

**From search summaries only; read the original before quoting**
- HVAC, from makers of software: fixed on the first visit 80 to 87%, second visits 7 to 9%, 30% of quotes won.
- Purchasing savings 7.6% in 2025 (Ardent Partners through GEP). Warehouse best in class: picking 99.68%, dock-to-stock under 3.5 hours (WERC through Yale).
- Hourly turnover 31% a year and 34 days to fill a job (Aon through Manufacturers Alliance). Fixed at first visit 77% (Aquant). Accounts payable: median $6.00 per invoice (APQC).
- Job shops win 20 to 30% of quotes; over half of one shop's wins were quoted within three days (Paperless Parts, The Fabricator). About 8% of projects finish on time and on budget (PMI blog). Near misses are tracked by 84% (EHS Today, 2021). Cost per service desk contact $20.61 (MetricNet).
- Cost of poor quality is quoted anywhere from 5% to 40% of sales, on different bases. RattleOS shows a company its own number and no benchmark.

**Nothing solid found yet:** planning (only surveys by software vendors), launch on time, trade compliance targets, audit closure rates, freight as a share of sales, quoting medians. These KPIs are shown without a benchmark until there's a source.

**Not from a survey:** what each department struggles with and decides is my reading of these sources and of common practice. People who do the job should correct it.
