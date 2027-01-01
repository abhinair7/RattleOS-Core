//! Answers a question from the company's records, without any AI model.
//!
//! The rule that keeps it honest: every word of the question has to mean something here. Each kind of record knows its own words
//! ("unpaid" and "due" for an invoice, "down" for a machine). A kind of record that leaves one word unexplained doesn't answer. If
//! none explains them all, nothing is answered, and the question goes on to the documents. So "How many orders does Nimbus have?"
//! gets no number when nobody called Nimbus is known, instead of the number of all orders.
//!
//! What was understood is said together with the answer, and if two readings are equally good, both are given.
use crate::{base, words::stem};
use serde_json::{Value, json};
use std::cell::RefCell;
use std::collections::{BTreeMap, HashMap, HashSet};
use std::io::Write;
use std::rc::Rc;
use std::sync::OnceLock;

#[derive(Clone, Default)]
struct Row {
    id: i64,
    name: String,
    links: Vec<(&'static str, i64)>,
    flags: Vec<&'static str>,
    nums: Vec<(&'static str, f64)>,
    days: Vec<(&'static str, i64)>,
    text: Vec<(&'static str, String)>,
}
impl Row {
    fn num(&self, k: &str) -> f64 { self.nums.iter().find(|n| n.0 == k).map_or(0.0, |n| n.1) }
    fn day(&self, k: &str) -> Option<i64> { self.days.iter().find(|n| n.0 == k).map(|n| n.1) }
    fn text(&self, k: &str) -> &str { self.text.iter().find(|n| n.0 == k).map_or("", |n| &n.1) }
    fn is(&self, flag: &str) -> bool { self.flags.contains(&flag) }
    fn link(&self, to: &str) -> impl Iterator<Item = i64> + '_ { let to = to.to_string(); self.links.iter().filter(move |l| l.0 == to).map(|l| l.1) }
}
type Known = HashMap<&'static str, Vec<Row>>;

/// One kind of record, and the words that people use about it.
///
/// Effects of a phrase: `+x` only those that are x, `-x` only those that aren't, `#x` the number x is meant, `@x` the date x is
/// meant, `~x` the words x are asked for, `.` this kind of record is meant.
struct Spec {
    id: &'static str,
    one: &'static str,
    many: &'static str,
    topic: &'static str,
    /// Other records that each of these belongs to, and the word between them.
    kin: &'static [(&'static str, &'static str)],
    /// What "who" and "what" mean here.
    who: &'static str,
    what: &'static str,
    /// The number of pieces, the amount of money, and the date, if the question names none.
    unit: &'static str,
    sum: &'static str,
    day: &'static str,
    phrases: &'static [(&'static str, &'static str)],
    /// The columns of the list under an answer.
    show: &'static [(&'static str, &'static str)],
    window: &'static str,
}

const SPECS: [Spec; 18] = [
    Spec { id: "customers", one: "customer", many: "customers", topic: "customer|client|account|buyer|company|firm", kin: &[], who: "customers", what: "customers", unit: "", sum: "", day: "",
        phrases: &[("we have to pay|we need to pay|we must pay|get|got", "!"), ("place|placed", ""), ("zero balance|no balance|no debt|owe nothing|nothing to pay|paid up|no open invoice|not owe|not owe anything", "-owes"), ("owe|owe money|debt|balance|open balance|outstanding|outstanding balance|not paid|not pay|to pay|have to pay|need to pay|still owe|suppose to pay|due to pay|money due", "+owes #owes"), ("contact|contact person|contact name|person|point of contact|main contact|contact at|reach out|speak to|talk to|speak with|talk with", "~contact"), ("email|mail|email address|mail address|contact email", "~email"), ("phone|phone number|telephone|telephone number|call|reach|contact number|contact phone|phone no|mobile|mobile number|cell|cell phone", "~phone"), ("contact detail|contact data", "~contact ~email ~phone"), ("work for|work at", "~name")],
        show: &[("Contact", "contact"), ("Orders", "orders"), ("Owes", "owes")], window: "customers" },
    Spec { id: "products", one: "product", many: "products", topic: "product|item|article|finished product|finished good|end product", kin: &[], who: "", what: "products", unit: "stock", sum: "price", day: "",
        phrases: &[("sell", ""), ("price|list price|sale price|unit price|price per unit|price per piece|unit cost|cost|sell for|charge|expensive|cheap|how much be", "#price"), ("in stock|on stock|stock|on hand|on shelf|left|available|inventory|stock level|in warehouse|storage|in storage|stock count|count in stock|stock quantity|quantity in stock|quantity available|on the shelf", "#stock"), ("have|got|get|quantity|amount|number|count", "?stock"),
            ("low|low stock|low on stock|low in stock|running low|run low|running out|run out|about to run out|below reorder level|under reorder level|below reorder point|need reorder|reorder|short|short on stock|low on|low inventory|need restock|restock|need to restock|refill|need to refill|replenish|need to reorder|need reordering", "+low ."),
            ("out of stock|sold out|none left|not in stock", "+out"), ("reorder level|reorder point|minimum stock|minimum|safety stock", "#reorder"),
            ("value|worth", "#value"), ("stock value|value of stock|stock worth|inventory value|value of inventory|stock be worth|inventory worth", "#value ."), ("enough|have enough|enough stock", "-low ."), ("sku|code|article number|part number|product code|product number", "~sku"), ("minimum order|minimum quantity|on order", "!")],
        show: &[("In stock", "stock"), ("Reorder at", "reorder"), ("Price", "price")], window: "stock" },
    Spec { id: "orders", one: "order", many: "orders", topic: "order|sale order", kin: &[("customers", "of"), ("products", "with")], who: "customers", what: "orders", unit: "", sum: "total", day: "day",
        phrases: &[("open|pending|waiting|unshipped|not ship|to ship|unfulfilled|backlog|undelivered|not deliver|not go out|not gone out|not sent|not leave|not left|in progress|still to go|order book|unfinished|not close|not closed|not complete|not completed|not finish|not finished|not done|unprocessed|outstanding", "+open"),
            ("late|overdue|behind|behind schedule|delayed|past due|past due date|past deadline|miss deadline|missed deadline", "+late"), ("due|wanted by|wanted|needed by|promised|deadline|due date", "@due +open"),
            ("shipped|sent|sent out|delivered|gone out|go out|fulfilled|dispatched|completed|went out|left", "+shipped @shipped"), ("backlog|order book", "+open ."), ("cancel|cancelled|canceled|called off", "+cancelled"),
            ("without invoice|no invoice|not invoice|not invoiced|uninvoiced|not bill|not billed|without bill|unbilled|not have invoice|no invoice be issue|not have invoice attach|not have invoice issue|no invoice attach|no invoice yet", "+uninvoiced"), ("=invoiced|=billed|with invoice", "+invoiced"),
            ("place|placed|come in|came in|take|taken|receive|received|new|make|made|dated|start|started", "@day"), ("worth|value|total|amount|revenue|turnover|spend|spent|big|large|sum|cost", "#total"), ("status|state", "~state"), ("order date|date of order", "@day ^ ."), ("ship date|shipping date", "@shipped ^"), ("in order|inside order|on order|being made|being built|being produced", "!"),
            ("how long wait|how long open|age|old|how old", "#age +open")],
        show: &[("Customer", ">customers"), ("Placed", "day"), ("Wanted by", "due"), ("", "state"), ("Total", "total")], window: "orders" },
    Spec { id: "invoices", one: "invoice", many: "invoices", topic: "invoice|bill|billing", kin: &[("customers", "to"), ("orders", "for")], who: "customers", what: "invoices", unit: "", sum: "total", day: "day",
        phrases: &[("due for payment|due to be paid|payment due|due payment|payment be due", "@due ."), ("overdue payment|late payment|payment overdue|payment late", "+overdue ."), ("unpaid balance|remaining balance|remaining amount|remaining amount due|outstanding balance|unpaid amount|open balance|left to be paid|left to pay|outstanding amount|open amount|amount outstanding|amount due|amount open", "+unpaid #total ."), ("outstanding payment|open payment|payment outstanding|not make payment|not make their payment|missing payment|payment missing", "+unpaid ."), ("we have to pay|we need to pay|we must pay", "!"), ("unpaid|open|outstanding|not pay|not paid|owe|owe money|pending|unsettled|not settled|waiting for payment|to be paid|await payment|receivable|account receivable|in receivable", "+unpaid"), ("owe|owe money|receivable|account receivable|not paid", "+unpaid ."),
            ("overdue|late|past due|past due date|past their due date|behind|behind on payment|late with payment", "+overdue"), ("overdue|behind on payment|past due", "+overdue ."),
            ("unpaid|outstanding|unsettled|still owe", "+unpaid ."), ("wait for", "+unpaid"), ("money", "#total ."), ("to pay|have to pay|need to pay|must pay", "+unpaid ."), ("paid late|pay late|late paying|not paid on time|not pay on time|paid too late", "+slow ."), ("day to pay|take to pay|how long take to pay|long to pay|how long to pay", "+paid #paying ."), ("status|state", "~state"), ("paid|settled|pay|payment|receive|=received|come in|came in|collect|collected|payment received|clear|cleared", "+paid @paid ."), ("received from customer|collect|collected|payment", "+paid @paid ."),
            ("due|payable|fall due|fell due|come due|come up|coming up", "@due ."), ("due date|payment date|date due", "@due ^"), ("sent|issue|issued|write|written|wrote|create|raise|raised|dated|new|sent out", "@day"), ("invoiced|billed", "@day #total ."),
            ("revenue|turnover|income|earnings|proceeds", "@day #total ."), ("amount|total|value|worth|big|large|sum|cost|high|expensive", "#total"), ("how many day overdue|how many day late|how long overdue|day overdue|day late", "#late +overdue"), ("tax", "#tax")],
        show: &[("Customer", ">customers"), ("Date", "day"), ("Due", "due"), ("", "state"), ("Total", "total")], window: "invoices" },
    Spec { id: "sold", one: "order line", many: "order lines", topic: "sale", kin: &[("customers", "to"), ("products", "of"), ("orders", "in")], who: "customers", what: "products", unit: "quantity", sum: "amount", day: "day",
        phrases: &[("bring in|brought in|generate|generated|earn|earned|make us", "#amount ."), ("being made|being built|being produced", "!"), ("sell|sold|buy|bought|order|ordered|purchase|purchased|selling|best selling|bestseller|get|got|content|item include", "."), ("ordered", "@day ."), ("unit|piece|quantity|part|copy|time", "?quantity"), ("ship|shipped|sent|delivered", "+shipped @shipped ."), ("to ship|left to ship|to deliver|to send|to be ship", "+open ."), ("open|not shipped|not ship|backlog|unshipped", "+open"),
            ("revenue|turnover|worth|value|money|amount|total|expensive", "#amount"), ("popular", "#quantity ."), ("on order", "+open ."), ("in|on|contain|consist of|include|part of", ".")],
        show: &[("Product", ">products"), ("Pieces", "quantity"), ("Order", ">orders"), ("Customer", ">customers"), ("Amount", "amount")], window: "orders" },
    Spec { id: "machines", one: "machine", many: "machines", topic: "machine|equipment|machinery|station", kin: &[], who: "", what: "machines", unit: "", sum: "", day: "",
        phrases: &[("stop|stopped|down|broken|broke|broke down|broken down|not run|not running|not work|not working|out of order|stand still|standing still|halted|faulty|offline|out of service|out of action|out|have problem|problem|trouble|halt|paused|pause|inactive|out of operation|out of use|stop working|stopped working", "+stopped"),
            ("run|running|work|working|busy|in use|producing|active|operating|up|up and running|operational|on|in operation|in service|switched on|turned on", "+running"), ("free|idle|available|nothing to do|without job|no job|unused|not in use|not busy|spare|have nothing to do|doing nothing|not be use|not use|not used|sit|sitting|sit there do nothing|sit do nothing", "+free"),
            ("how often|how many time", "!"), ("do we", "."), ("job|make|making|do|doing|work on|working on|produce|producing|busy with|run on|current job|process|processed|processing|be process|run now|go on|going on|happen|happening", "~job"), ("kind|type|sort|for", "~kind"), ("why stopped|why stop|why down|why not running|why not run|why not work|why not working|why broken|why stand still|why standing still|reason stopped|what wrong with|wrong with|what wrong|cause|what issue with|issue with|what the issue|what issue|issue", "~stopped +stopped"), ("why|reason", "~stopped"),
            ("status|state|how", "~state"), ("since|since when|how long", "@since")],
        show: &[("Does", "kind"), ("", "state")], window: "production" },
    Spec { id: "works", one: "job", many: "jobs", topic: "job|work order|production order|production job|workorder", kin: &[("products", "for"), ("machines", "on")], who: "", what: "works", unit: "quantity", sum: "", day: "due",
        phrases: &[("open|unfinished|run|running|current|active|ongoing|not finish|not finished|not done|in progress|in production|going on|planned|not complete|not completed|left to do|to do|outstanding", "+open"), ("in production|in progress|being made|being produced|being built|be making|be producing|be building", "+open ."), ("status|state", "~state"),
            ("late|overdue|behind|behind schedule|delayed|past due|past due date|past deadline|past their deadline|miss deadline|miss their deadline|missed deadline|missed their deadline", "+late"), ("finish|finished|done|complete|completed|closed", "+done @finished"), ("due|need by|deadline", "@due"), ("due date|date due", "@due ^"),
            ("scrap|reject|waste|bad|scrap part", "#scrap"), ("good|good part|made|produced|make", "#good"), ("piece|unit|quantity|big|large|part", "?quantity"), ("left|remaining|remain|missing|to go|still to make|to make|leave to make|left to make|to be make", "#left +open")],
        show: &[("Product", ">products"), ("Machine", ">machines"), ("Good", "good"), ("Of", "quantity"), ("Due", "due"), ("", "state")], window: "production" },
    Spec { id: "stops", one: "stop", many: "stops", topic: "stop|stoppage|breakdown|outage|standstill|interruption|downtime", kin: &[("machines", "of")], who: "", what: "reasons", unit: "", sum: "minutes", day: "began",
        phrases: &[("downtime|down time|lost|time lost|lost time|down|stand still|standing still|out|out of service|out of order|inactive|stay down|not work|not working|not run|not running|out of operation", "#minutes ."), ("long|how long|minute|hour|time|last|take|duration|total downtime", "#minutes"), ("stopped|break down|broke down|broken down|fail|failed|halt|halted|halts|pause|paused|stop working|stopped working", "."),
            ("begin|began|start|started|happen|happened", "@began"), ("because of|because|cause by|caused by|due to|from", ""), ("open|current|ongoing|active", "+open"), ("reason|cause|why", "~reason")],
        show: &[("Machine", ">machines"), ("Reason", "reason"), ("Day", "began"), ("Lost", "minutes")], window: "production" },
    Spec { id: "made", one: "piece made", many: "pieces made", topic: "", kin: &[("products", "of")], who: "", what: "products", unit: "good", sum: "good", day: "day",
        phrases: &[("make of|made of|make from|made from|being made|being produced|being built|be making|be producing|be building", "!"), ("make|made|produce|produced|build|built|manufacture|manufactured|assemble|assembled|finished|output|production", "."), ("scrap|scrapped|waste|wasted|throw away|thrown away|scrap part|scrap piece|scrap output|output scrap", "#scrap ."), ("piece|unit|part|quantity|product|amount", "?good")],
        show: &[("Product", ">products"), ("Day", "day"), ("Good", "good"), ("Scrap", "scrap")], window: "production" },
    Spec { id: "faults", one: "fault", many: "faults", topic: "fault|defect|flaw|quality problem|quality issue", kin: &[("products", "in"), ("machines", "on")], who: "", what: "reasons", unit: "pieces", sum: "", day: "day",
        phrases: &[("piece|unit|part", "?pieces"), ("reworked|rework|redo|redone|repaired", "+reworked ."), ("came back|come back|sent back|send back|return|returned|returned by customer|complain|complained", "+returned ."), ("complaint", "+returned ."), ("happen|happened|find|found|notice|noticed|note|noted|occur", "@day"), ("because of|because|cause by|caused by|due to|from|with|call|called", ""), ("cause|causes|have", "."), ("kind|type|reason", "~reason")],
        show: &[("Product", ">products"), ("Machine", ">machines"), ("Day", "day"), ("Pieces", "pieces"), ("Became", "state")], window: "quality" },
    Spec { id: "steps", one: "step", many: "steps", topic: "step|operation|process step|work step|production step|routing", kin: &[("products", "for"), ("machines", "on")], who: "", what: "steps", unit: "", sum: "", day: "",
        phrases: &[("make|made|build|built|produce|produced|take|need|go through|done|run|be make|how", ".")],
        show: &[("Product", ">products"), ("Machine", ">machines"), ("A piece takes", "state")], window: "production" },
    Spec { id: "suppliers", one: "supplier", many: "suppliers", topic: "supplier|vendor|company|firm", kin: &[], who: "suppliers", what: "suppliers", unit: "", sum: "", day: "",
        phrases: &[("contact|contact person|contact name|person|point of contact|main contact|contact at|reach out|speak to|talk to|speak with|talk with", "~contact"), ("email|mail|email address|mail address|contact email", "~email"), ("phone|phone number|telephone|telephone number|call|reach|contact number|contact phone|phone no|mobile|mobile number|cell|cell phone", "~phone"), ("contact detail|contact data", "~contact ~email ~phone"), ("work for|work at", "~name")], show: &[("Contact", "contact"), ("Email", "email"), ("Open purchases", "open")], window: "supply" },
    Spec { id: "materials", one: "material", many: "materials", topic: "material|raw material|part|component|purchased part", kin: &[], who: "", what: "materials", unit: "stock", sum: "cost", day: "",
        phrases: &[("price|unit price|price per unit|unit cost|cost per unit|cost|expensive|cheap|how much be", "#cost"), ("buy|use", ""), ("in stock|on stock|stock|on hand|on shelf|left|available|inventory|stock level|in warehouse|storage|in storage|stock count|count in stock|stock quantity|quantity in stock|quantity available|on the shelf", "#stock"), ("have|got|get|quantity|amount|number|count", "?stock"),
            ("low|low stock|low on stock|low in stock|running low|run low|running out|run out|about to run out|below reorder level|under reorder level|below reorder point|need reorder|reorder|need order|to order|short|short on stock|low on|low inventory|need restock|restock|need to restock|refill|need to refill|replenish|need to reorder|need reordering", "+low ."), ("out of stock|none left|not in stock", "+out"),
            ("reorder level|reorder point|minimum stock|minimum|safety stock", "#reorder"), ("on order|coming|come in|on way|on its way|on their way|=ordered|in transit", "#coming +coming ."), ("minimum order|least order|smallest order", "!"), ("value|worth", "#value"), ("stock value|value of stock|stock worth|inventory value|value of inventory|stock be worth|inventory worth", "#value ."), ("enough|have enough|enough stock", "-low ."),
            ("code|article number|part number|material number|material code", "~code")],
        show: &[("In stock", "stock"), ("Reorder at", "reorder"), ("On order", "coming"), ("Cost", "cost")], window: "supply" },
    Spec { id: "offers", one: "offer", many: "offers", topic: "offer|price list|quote", kin: &[("suppliers", "from"), ("materials", "for")], who: "suppliers", what: "materials", unit: "", sum: "price", day: "",
        phrases: &[("from us|by us", "!"), ("product|item|goods|product line|line", ""), ("sell|supply|offer|provide|deliver|make|buy from|get from|buy|get|source|come from|carry|have|bring|order", "."), ("price|unit price|cost|charge|cheap|expensive|ask for", "#price"), ("where", "@who ."), ("fast|quick|slow|lead time|how long|long|day|take|quickly|delivery time|deliver|ship|ship out|shipping time|turnaround", "#days ."),
            ("on order", "!"), ("minimum|minimum order|least order|minimum order quantity|smallest order|moq", "#least ."), ("pack|pack size|per pack|in pack", "#pack .")],
        show: &[("Supplier", ">suppliers"), ("Material", ">materials"), ("Price", "price"), ("Days", "days"), ("At least", "least")], window: "supply" },
    Spec { id: "recipes", one: "part of a product", many: "parts of products", topic: "recipe|bill of material|bom|ingredient|part list|parts list", kin: &[("products", "in"), ("materials", "with")], who: "", what: "materials", unit: "quantity", sum: "quantity", day: "",
        phrases: &[("need|use|used|require|required|contain|go into|goes into|made of|made from|make of|consist of|take|inside|be in|go in|need for|used in|used for|need to make|need to build|to make|to build|make|build|component|building block|make up|go into build|go into building|rely on|depend on", "."), ("part|piece|unit|quantity|component", "?quantity"), ("in|per|one|each|single", "")],
        show: &[("Product", ">products"), ("Material", ">materials"), ("Each takes", "quantity")], window: "supply" },
    Spec { id: "purchases", one: "purchase order", many: "purchase orders", topic: "purchase order|purchase|po|pos|supplier order|material order|order to supplier|order with supplier", kin: &[("suppliers", "from"), ("materials", "with")], who: "suppliers", what: "purchases", unit: "", sum: "total", day: "day",
        phrases: &[("from us|by us", "!"), ("being made|being built|being produced", "!"), ("open|pending|outstanding|waiting|wait for|on way|coming|not arrive|not arrived|not receive|not received|not come|not deliver|not delivered|undelivered|in transit|expected|on order", "+open"),
            ("not arrive on time|not come on time|not deliver on time|came late|come late|arrive late|deliver late", "+tardy"), ("late|overdue|delayed|past due|behind|not on time|behind schedule", "+late"), ("=received|=arrived|came|complete|completed|=delivered|came in", "+received @last"), ("status|state", "~state"), ("cancel|cancelled|canceled", "+cancelled"),
            ("order from|order at|order with|buy from|bought from|buy|bought|order", "@day ."), ("place|placed|make|made|sent|new|dated", "@day"), ("total|value|worth|cost|big|large|amount|sum|money", "#total"), ("where", "@who ."), ("spend|spent|spend on material|spent on material|spend with|spend on|expense|expenses|spending|expenditure|pay|paid|shell out|pay to", "@day #total ."), ("due|expect|arrive|come|turn up", "@due"), ("due date|date due|delivery date|arrival date|eta", "@due ^"), ("minimum order|minimum quantity|least order|small order|smallest order", "!")],
        show: &[("Supplier", ">suppliers"), ("Placed", "day"), ("Due", "due"), ("", "state"), ("Total", "total")], window: "supply" },
    Spec { id: "deliveries", one: "delivery", many: "deliveries", topic: "delivery|shipment|parcel|consignment", kin: &[("suppliers", "from"), ("materials", "of"), ("purchases", "in")], who: "suppliers", what: "materials", unit: "quantity", sum: "value", day: "due",
        phrases: &[("from us|by us", "!"), ("open|pending|outstanding|waiting|wait for|on way|coming|not arrive|not arrived|not receive|not received|not come|undelivered|in transit|expected|on order|expect|come|missing", "+open"), ("arrive|come|expect|come in|on way|wait for|waiting for|arriving|coming|turn up|show up", "+open @due ."),
            ("late|overdue|delayed|past due|behind|not on time|behind schedule", "+late"), ("deliver late|came late|come late|arrive late|not arrive on time|not come on time|not deliver on time", "+tardy ."), ("late with|late deliver", "+late ."), ("=received|receive|=arrived|came|came in|=delivered|got|get", "+received @last ."), ("spend|spent|spent on|spend on", "#value @day ."), ("due", "@due +open"), ("due date|date due|delivery date|arrival date|eta", "@due +open ^ ."),
            ("bad|reject|rejected|defective|faulty|scrap|return|returned|bad piece|bad part|bad material|rejected part|defective part|part be reject|part reject|piece be reject|material be reject", "#bad @last ."), ("money", "!"), ("piece|unit|quantity|much", "?quantity"), ("supply|supplied|bring|brought|sent|deliver", "."), ("worth|value", "#value")],
        show: &[("Material", ">materials"), ("Pieces", "quantity"), ("Supplier", ">suppliers"), ("Due", "due"), ("", "state")], window: "supply" },
    Spec { id: "decisions", one: "decision", many: "decisions", topic: "decision|decide", kin: &[], who: "", what: "decisions", unit: "", sum: "", day: "day",
        phrases: &[("due|to check|to be check|for review|to review|need check|need review|need to be check|check|review|ready", "+to-check"), ("open|run|running|tried|being try|pending|active", "+running"), ("checked|reviewed|closed", "+checked @checked"), ("make|made|take|took|write down", "@day"), ("about|on", ""), ("keep|kept", "+kept"), ("drop|dropped", "+dropped"), ("change|changed", "+changed")],
        show: &[("Decided", "day"), ("Check on", "check"), ("", "state")], window: "reports" },
];

/// Where every kind of record can be asked about the people behind it.
const PEOPLE: [&str; 2] = ["customers", "suppliers"];
const MONEY: [&str; 7] = ["total", "price", "cost", "owes", "amount", "value", "tax"];
pub(crate) const FILLER: &str = "being current suppose get got detail information info data overview different various distinct anything something everything nothing usually normally of on in at to for from by with and our we us you me my i it its their they them there that which this be do have so far what kind about any all total altogether together together's dollar usd money euro eur \
    record system company business overall each one ones number other than who are";
/// What people say before and after a question. The longer ones come first.
pub(crate) const LEADS: &str = "can you tell me|could you tell me|can you show me|could you show me|can you give me|could you give me|can you provide me with|could you provide me with|can you provide|could you provide|provide me with|provide|can you check if|could you check if|can you check|could you check|check if|check whether|check|can you list|could you list|can you find|could you find|can you explain|could you explain|explain|look up|look for|looking for|i be looking for|be it the case that|can you|could you|tell me|i want to know|i need to know|need to know|i need|need|do you know if|do you know|i would like to know|i wonder|i be wondering|wondering|let me know|remind me|any idea|a list of|list of|hey|hi|hello|ok|so|and";
const TAILS: &str = "need detail|need the detail|need more detail|need info|need more info|can you list them|could you list them|can you tell me why|could you tell me why|can you tell me about it|can you tell me|could you tell me|can you give me that|is what i need to know|is what i want to know|got it|any idea|anyway|do you know|please list|can you list|please|thanks|thank you|in total";
const DOING: &str = "ship send cancel delete remove pay buy add create make write restart start set change update edit move mark close reopen approve reject receive deliver reserve print export import rename";
pub(crate) const SOFT: &str = "entire whole exact our its their your my his her the a an yet already been still currently now please just ever actually really right also most_ moment present currently exactly so_ then here well";
const WEEK: [&str; 7] = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
pub(crate) const MONTHS: [&str; 12] = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];
const NUMBERS: [&str; 21] = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"];

/// One word of the question: as it was written, and its stem.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct Word { pub raw: String, pub stem: String, pub money: bool, pub sign: bool }

/// Verbs whose forms differ too much for a rule.
fn form(word: &str) -> String {
    let same = match word {
        "is" | "are" | "was" | "were" | "be" | "am" => "be",
        "do" | "does" | "did" => "do",
        "has" | "have" | "had" => "have",
        "owes" | "owed" | "owing" | "owe" => "owe",
        "monthly" => "month",
        "weekly" => "week",
        "yearly" | "annual" => "year",
        "daily" => "day",
        _ => return stem(word),
    };
    same.into()
}

/// "Between now and the end of February" runs from today until the February that comes.
pub(crate) fn from_now(text: &str) -> String {
    let mut text = text.to_lowercase();
    for (now, then) in [("between now and ", "from today until "), ("from now until ", "from today until "), ("from now to ", "from today until "), ("from now till ", "from today until ")] { text = text.replace(now, then) }
    for first in ["until", "till", "by", "before"] { for end in ["the end of ", "end of "] { let (long, first) = (format!("{first} {end}"), if first == "before" { "by" } else { first });
        while let Some(i) = text.find(&long) { let rest = text[i + long.len()..].trim_start_matches("the ").to_string(); let unit = ["week", "month", "quarter", "year"].iter().any(|u| rest.split(|c: char| !c.is_alphanumeric()).next() == Some(u)); text = format!("{}{first} {}{rest}", &text[..i], if unit { "this " } else { "" }) }
    } }
    text
}

pub(crate) fn split(text: &str) -> Vec<Word> {
    let mut text = text.to_lowercase().replace(['’', '‘'], "'").replace("won't", "not").replace("can't", "can not").replace("cannot", "can not").replace("e-mail", "email");
    for (short, long) in [("n't", " not"), ("what's", "what is"), ("who's", "who is"), ("where's", "where is"), ("how's", "how is"), ("when's", "when is"), ("that's", "that is"), ("it's", "it is"), ("there's", "there is"), ("'s", ""), ("s'", "s"), ("we've", "we have"), ("'ve", " have"), ("'re", " are"), ("'ll", " will")] {
        text = text.replace(short, long);
    }
    for money in ["dollars", "euros", "pounds", "bucks"] { text = text.replace(&format!("how many {money}"), "how much money"); }
    let mut out: Vec<Word> = vec![];
    for piece in text.split(|c: char| c.is_whitespace() || "()?!;:\"“”/".contains(c)) {
        let sign = piece.starts_with('#');
        let piece = piece.trim_matches(|c: char| ".,'-#".contains(c));
        if piece.is_empty() { continue }
        let money = piece.starts_with(['$', '€', '£']);
        let bare = piece.trim_start_matches(['$', '€', '£']).replace(',', "");
        if base::days(&bare).is_some() || bare.trim_end_matches(['k', 'm']).parse::<f64>().is_ok() { out.push(Word { stem: bare.clone(), raw: bare, money, sign }); continue }
        for part in piece.split(|c: char| !c.is_alphanumeric()).filter(|p| !p.is_empty()) {
            let part = match part { "doesnt" | "dont" | "didnt" | "hasnt" | "havent" | "isnt" | "arent" | "wasnt" | "werent" => "not", "whats" | "waht" | "whta" => "what", "whos" => "who", "wich" | "whcih" | "wihch" | "whihc" => "which", "hwo" => "how", "goods" => "products", "cash" | "funds" => "money", "leftover" => "left", "qtr" => "quarter", "inv" | "invs" => "invoice", "amt" => "amount", "qty" => "quantity", "yr" => "year", "cust" | "custs" => "customers", "pls" | "plz" => "please", "nr" | "num" => "number", p => p };
            if !SOFT.split(' ').any(|s| s == part) { out.push(Word { raw: part.into(), stem: form(part), money: false, sign: false }) }
        }
    }
    out
}

pub(crate) fn stems(text: &str) -> Vec<String> { split(text).into_iter().map(|w| w.stem).collect() }
/// The same for words of this file, which never change.
fn phrase(text: &'static str) -> Rc<Vec<String>> {
    thread_local! { static KNOWN: RefCell<HashMap<&'static str, Rc<Vec<String>>>> = RefCell::default(); }
    KNOWN.with(|k| k.borrow_mut().entry(text).or_insert_with(|| Rc::new(stems(text))).clone())
}

/// A number, with "10k", "2 million" and small ones in words. Returns how many words it took.
pub(crate) fn number(w: &[Word]) -> Option<(f64, usize)> {
    let first = w.first()?;
    let (n, scale) = if let Some(i) = NUMBERS.iter().position(|n| *n == first.raw) { (i as f64, 1.0) }
        else if let Ok(n) = first.raw.parse::<f64>() { (n, 1.0) }
        else if let Some(n) = first.raw.strip_suffix('k').and_then(|n| n.parse::<f64>().ok()) { (n, 1e3) }
        else if let Some(n) = first.raw.strip_suffix('m').and_then(|n| n.parse::<f64>().ok()) { (n, 1e6) }
        else { return None };
    if !n.is_finite() || !(0.0..1e12).contains(&n) { return None }
    match w.get(1).map(|w| w.raw.as_str()) { Some("thousand") => Some((n * 1e3, 2)), Some("million") => Some((n * 1e6, 2)), _ => Some((n * scale, 1)) }
}

/// Days from one to another, both of them included. `ahead` is what it means for a date that lies ahead: "due in January".
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct Span { pub from: i64, pub to: i64, pub ahead: Option<(i64, i64)>, pub words: String }

pub(crate) fn civil(day: i64) -> (i64, i64, i64) {
    let d = crate::supply::date(day);
    (d[..4].parse().unwrap(), d[5..7].parse().unwrap(), d[8..].parse().unwrap())
}
pub(crate) fn first(year: i64, month: i64) -> i64 {
    let (y, m) = (year + (month - 1).div_euclid(12), (month - 1).rem_euclid(12) + 1);
    base::days(&format!("{y:04}-{m:02}-01")).unwrap_or(0)
}
pub(crate) fn say(day: i64, today: i64) -> String {
    let (y, m, d) = civil(day);
    let name = &MONTHS[m as usize - 1][..3];
    let name = name[..1].to_uppercase() + &name[1..];
    if y == civil(today).0 { format!("{name} {d}") } else { format!("{name} {d}, {y}") }
}

/// The day of a month as it is counted: "9th" and "ninth" are 9.
pub(crate) fn nth(word: &str) -> Option<i64> {
    const SMALL: [&str; 19] = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth", "eighteenth", "nineteenth"];
    let small = |w: &str| SMALL.iter().position(|s| *s == w).map(|n| n as i64 + 1);
    let said = || match word { "twentieth" => Some(20), "thirtieth" => Some(30), "thirty-first" => Some(31), _ => word.strip_prefix("twenty-").and_then(small).filter(|n| *n < 10).map(|n| 20 + n).or_else(|| small(word)) };
    ["st", "nd", "rd", "th"].iter().find_map(|end| word.strip_suffix(end)).and_then(|n| n.parse().ok()).filter(|d| (1..=31).contains(d)).or_else(said)
}

/// One day or a month: "2026-12-11", "december 11", "11 dec 2026", "november", "november 2025", "2026".
pub(crate) fn date(w: &[Word], today: i64) -> Option<(Span, usize)> {
    let raw = |i: usize| w.get(i).map(|w| w.raw.as_str());
    let year = |i: usize| raw(i).filter(|r| r.len() == 4).and_then(|r| r.parse::<i64>().ok()).filter(|y| (1990..2100).contains(y));
    let month = |i: usize| raw(i).and_then(|r| MONTHS.iter().position(|m| *m == r || r.len() >= 3 && r != "mar" && r != "may" && m.starts_with(r) && (r.len() == 3 || r == "sept") || r == "mar" && *m == "march" || r == "may" && *m == "may")).map(|m| m as i64 + 1);
    let day = |i: usize| raw(i).map(|r| r.trim_end_matches("st").trim_end_matches("nd").trim_end_matches("rd").trim_end_matches("th")).and_then(|r| r.parse::<i64>().ok()).filter(|d| (1..=31).contains(d));
    let one = |d: i64, n| Some((Span { from: d, to: d, ahead: None, words: format!("on {}", say(d, today)) }, n));
    if let Some(d) = raw(0).and_then(base::days) { return one(d, 1) }
    if let Some(y) = year(0) { return Some((Span { from: first(y, 1), to: first(y + 1, 1) - 1, ahead: None, words: format!("in {y}") }, 1)) }
    let (now, this, _) = civil(today);
    let exact = |m: i64, d: i64, y: Option<i64>, n: usize| {
        let of = |y: i64| base::days(&format!("{y:04}-{m:02}-{d:02}"));
        let day = match y { Some(y) => of(y)?, None => { let d = of(now)?; if d > today { of(now - 1)? } else { d } } };
        let ahead = if y.is_none() { of(now).map(|d| if d >= today { d } else { of(now + 1).unwrap_or(d) }).map(|d| (d, d)) } else { None };
        Some((Span { from: day, to: day, ahead, words: format!("on {}", say(day, today)) }, n))
    };
    // "The 20th of November."
    if let (Some(d), Some(m), Some("of")) = (raw(0).and_then(nth), month(2), raw(1)) { return exact(m, d, year(3), if year(3).is_some() { 4 } else { 3 }) }
    if let (Some(d), Some(m)) = (day(0), month(1)) { return exact(m, d, year(2), if year(2).is_some() { 3 } else { 2 }) }
    if let Some(q) = raw(0).and_then(|r| r.strip_prefix('q')).and_then(|r| r.parse::<i64>().ok()).filter(|q| (1..=4).contains(q)) {
        let of = |y: i64| (first(y, 3 * q - 2), first(y, 3 * q + 1) - 1);
        let y = year(1).unwrap_or(if of(now).0 > today { now - 1 } else { now });
        let ahead = if year(1).is_none() { Some(if of(now).1 < today { of(now + 1) } else { of(now) }) } else { None };
        return Some((Span { from: of(y).0, to: of(y).1, ahead, words: format!("in the {} quarter of {y}", ["first", "second", "third", "fourth"][q as usize - 1]) }, 1 + usize::from(year(1).is_some())));
    }
    // "Friday" is the last one, or the next one for what lies ahead.
    if let Some(n) = raw(0).map(|r| r.trim_end_matches('s')).and_then(|r| WEEK.iter().position(|d| *d == r || r.len() >= 3 && d.starts_with(r) && !matches!(r, "sun" | "sat"))) {
        let (back, on) = ((today + 3 - n as i64).rem_euclid(7), (n as i64 - today - 3).rem_euclid(7));
        return Some((Span { from: today - back, to: today - back, ahead: Some((today + on, today + on)), words: format!("on {}", say(today - back, today)) }, 1));
    }
    let m = month(0)?;
    if let Some(d) = day(1).filter(|_| year(1).is_none()) { return exact(m, d, year(2), if year(2).is_some() { 3 } else { 2 }) }
    let name = MONTHS[m as usize - 1];
    let name = name[..1].to_uppercase() + &name[1..];
    let y = year(1).unwrap_or(if m > this { now - 1 } else { now });
    let next = if m < this { now + 1 } else { now };
    let ahead = if year(1).is_none() { Some((first(next, m), first(next, m + 1) - 1)) } else { None };
    Some((Span { from: first(y, m), to: first(y, m + 1) - 1, ahead, words: format!("in {name} {y}") }, 1 + usize::from(year(1).is_some())))
}

/// A stretch of time in words. A week starts on Monday.
pub(crate) fn span(w: &[Word], today: i64) -> Option<(Span, usize)> {
    let raw = |i: usize| w.get(i).map_or("", |w| w.raw.as_str());
    let make = |from: i64, to: i64, words: String, n: usize| Some((Span { from, to, ahead: None, words }, n));
    let lead = usize::from(matches!(raw(0), "in" | "during" | "over" | "within" | "for" | "on" | "at" | "from" | "of"));
    let (year, month, _) = civil(today);
    let monday = today - (today + 3).rem_euclid(7);
    let quarter = (month - 1) / 3 * 3 + 1;
    match raw(0) {
        "today" => return make(today, today, "today".into(), 1),
        "yesterday" => return make(today - 1, today - 1, "yesterday".into(), 1),
        "tomorrow" => return make(today + 1, today + 1, "tomorrow".into(), 1),
        "since" | "after" | "from" | "before" | "until" | "till" | "by" | "between" => {
            let after = usize::from(raw(1) == "start" || raw(1) == "beginning") * 2;
            if let Some((a, n)) = date(&w[1.min(w.len())..], today).or_else(|| span(&w[1.min(w.len())..], today).filter(|_| matches!(raw(1), "last" | "yesterday" | "today" | "this" | "tomorrow"))) {
                if matches!(raw(0), "from" | "between") {
                    if matches!(raw(1 + n), "to" | "until" | "till" | "and" | "through") {
                        let (b, m) = date(&w[2 + n..], today).or_else(|| span(&w[2 + n..], today).filter(|_| matches!(raw(2 + n), "today" | "this" | "next")))?;
                        let end = if a.from == today { b.ahead.map_or(b.to, |x| x.1) } else { b.to };
                        return make(a.from, end, format!("from {} to {}", say(a.from, today), say(end, today)), 2 + n + m);
                    }
                    if raw(0) == "between" { return None }
                }
                return match raw(0) {
                    "since" | "from" => make(a.from, i64::MAX, format!("since {}", say(a.from, today)), 1 + n),
                    "after" => make(a.to + 1, i64::MAX, format!("after {}", say(a.to, today)), 1 + n),
                    "before" => make(i64::MIN, a.ahead.filter(|_| a.from == a.to).unwrap_or((a.from, 0)).0 - 1, format!("before {}", say(a.from, today)), 1 + n),
                    _ => make(i64::MIN, a.ahead.unwrap_or((a.from, a.to)).1, format!("until {}", say(a.ahead.unwrap_or((a.from, a.to)).1, today)), 1 + n),
                };
            }
            if after > 0 { return None }
        }
        _ => {}
    }
    let i = lead;
    if raw(i) == "today" && lead == 1 && raw(0) != "of" { return make(today, today, "today".into(), 2) }
    let turn = match raw(i) { "this" | "current" => 0, "last" | "previous" | "past" => -1, "next" | "coming" => 1, _ => {
        if let Some((n, used)) = number(&w[i.min(w.len())..]) {  // "in 7 days"
            if raw(0) == "in" && matches!(form(raw(i + used)).as_str(), "day" | "week") {
                let d = today + n as i64 * if form(raw(i + used)) == "week" { 7 } else { 1 };
                return make(today, d, format!("until {}", say(d, today)), i + used + 1);
            }
        }
        if !matches!(raw(0), "in" | "during" | "on" | "for" | "of" | "from" | "at") && date(w, today).is_some() { return date(w, today) }
        return date(&w[lead..], today).map(|(s, n)| (s, n + lead));
    } };
    if let Some((n, used)) = number(&w[i + 1..]) {
        let n = n as i64;
        let (long, called) = match form(raw(i + 1 + used)).as_str() { "day" => (n, "days"), "week" => (n * 7, "weeks"), "month" => (0, "months"), "hour" => return None, _ => return None };
        if !(1..=3650).contains(&n) || turn == 0 { return None }
        let (y, m, d) = civil(today);
        let back = |m: i64| (first(y, m) + d - 1).min(first(y, m + 1) - 1);
        let (from, to) = match (turn, long) { (-1, 0) => (back(m - n) + 1, today), (-1, l) => (today - l + 1, today), (_, 0) => (today, back(m + n)), (_, l) => (today, today + l) };
        return make(from, to, if turn < 0 { format!("in the last {n} {called}") } else { format!("in the next {n} {called}") }, i + 2 + used);
    }
    let words = ["last", "this", "next"][(turn + 1) as usize];
    match form(raw(i + 1)).as_str() {
        "week" => make(monday + 7 * turn, monday + 7 * turn + 6, format!("{words} week"), i + 2),
        "month" => make(first(year, month + turn), first(year, month + turn + 1) - 1, format!("{words} month"), i + 2),
        "quarter" => make(first(year, quarter + 3 * turn), first(year, quarter + 3 * turn + 3) - 1, format!("{words} quarter"), i + 2),
        "year" => make(first(year + turn, 1), first(year + turn + 1, 1) - 1, format!("{words} year"), i + 2),
        day if raw(i + 1) != "march" && raw(i + 1) != "may" && WEEK.contains(&day) || WEEK.contains(&raw(i + 1)) => {
            let n = WEEK.iter().position(|d| *d == raw(i + 1) || *d == day)? as i64;
            let d = match raw(i) { "next" | "coming" => today + (n - today - 4).rem_euclid(7) + 1, "this" => monday + n, "last" | "previous" | "past" => today - 1 - (today + 2 - n).rem_euclid(7), _ => return None };
            make(d, d, format!("on {}", say(d, today)), i + 2)
        }
        _ if raw(i) == "last" && raw(i + 1).len() > 3 => { let (s, n) = date(&w[i + 1..], today)?; Some((s, n + i + 1)) }
        _ => None,
    }
}

// ---------------------------------------------------------------------------------------------------------------- the records

fn list<'a>(v: &'a Value, k: &str) -> &'a [Value] { v[k].as_array().map_or(&[], Vec::as_slice) }
fn int(v: &Value, k: &str) -> i64 { v[k].as_i64().unwrap_or(0) }
fn real(v: &Value, k: &str) -> f64 { v[k].as_f64().unwrap_or(0.0) }
fn words(v: &Value, k: &str) -> String { v[k].as_str().unwrap_or("").to_string() }
fn on(v: &Value, k: &str) -> Option<i64> { v[k].as_str().and_then(|s| s.get(..10)).and_then(base::days) }
fn minutes(text: &str) -> Option<i64> {
    let (h, m) = (text.get(11..13)?.parse::<i64>().ok()?, text.get(14..16)?.parse::<i64>().ok()?);
    Some(base::days(text.get(..10)?)? * 1440 + h * 60 + m)
}
fn some(pairs: Vec<(&'static str, Option<i64>)>) -> Vec<(&'static str, i64)> { pairs.into_iter().filter_map(|(k, v)| v.map(|v| (k, v))).collect() }
fn flags(pairs: &[(&'static str, bool)]) -> Vec<&'static str> { pairs.iter().filter(|p| p.1).map(|p| p.0).collect() }

/// Of something whose stock nobody has entered. That isn't a stock of zero.
const UNTOLD: &str = "nobody has entered how many there are";

fn load(v: &Value, today: i64, now: i64) -> Known {
    let name_of = |table: &str| list(v, table).iter().map(|r| (int(r, "id"), words(r, "name"))).collect::<HashMap<i64, String>>();
    let (customers, products, machines, suppliers, materials) = (name_of("customers"), name_of("products"), name_of("machines"), name_of("suppliers"), name_of("materials"));
    let called = |m: &HashMap<i64, String>, id: i64| m.get(&id).cloned().unwrap_or_default();
    let mut all = Known::new();

    let mut totals: HashMap<i64, f64> = HashMap::new();
    let mut inside: HashMap<i64, Vec<i64>> = HashMap::new();
    for l in list(v, "lines") {
        *totals.entry(int(l, "sale")).or_default() += real(l, "quantity") * real(l, "price");
        inside.entry(int(l, "sale")).or_default().push(int(l, "product"));
    }
    let billed: HashSet<i64> = list(v, "invoices").iter().map(|i| int(i, "sale")).collect();
    let orders: HashMap<i64, &Value> = list(v, "orders").iter().map(|o| (int(o, "id"), o)).collect();
    all.insert("orders", list(v, "orders").iter().map(|o| {
        let (id, who, status) = (int(o, "id"), int(o, "customer"), words(o, "status"));
        let mut links = vec![("customers", who)];
        links.extend(inside.get(&id).into_iter().flatten().map(|p| ("products", *p)));
        let state = match (status.as_str(), on(o, "shipped")) { ("shipped", Some(d)) => format!("shipped on {}", say(d, today)), ("open", _) if on(o, "due").is_some_and(|d| d < today) => "late".into(), (s, _) => s.into() };
        Row { id, name: format!("Order {} for {}", match o["reference"].as_str() { Some(r) if !r.is_empty() => r.to_string(), _ => id.to_string() }, called(&customers, who)), links, days: some(vec![("day", on(o, "day")), ("shipped", on(o, "shipped")), ("due", on(o, "due"))]),
            flags: flags(&[("open", status == "open"), ("late", status == "open" && on(o, "due").is_some_and(|d| d < today)), ("shipped", status == "shipped"), ("cancelled", status == "cancelled"), ("uninvoiced", status != "cancelled" && !billed.contains(&id)), ("invoiced", billed.contains(&id))]),
            nums: vec![("total", totals.get(&id).copied().unwrap_or(0.0)), ("age", on(o, "day").filter(|_| status == "open").map_or(0, |d| today - d) as f64)], text: vec![("state", state)] }
    }).collect());
    all.insert("sold", list(v, "lines").iter().filter_map(|l| {
        let o = orders.get(&int(l, "sale"))?;
        let status = words(o, "status");
        Some(Row { id: int(l, "id"), name: format!("{} in order {}", called(&products, int(l, "product")), int(l, "sale")), links: vec![("customers", int(o, "customer")), ("products", int(l, "product")), ("orders", int(l, "sale"))],
            days: some(vec![("day", on(o, "day")), ("shipped", on(o, "shipped"))]), flags: flags(&[("open", status == "open"), ("shipped", status == "shipped"), ("cancelled", status == "cancelled")]),
            nums: vec![("quantity", real(l, "quantity")), ("amount", real(l, "quantity") * real(l, "price"))], text: vec![] })
    }).collect());
    let mut owes: HashMap<i64, f64> = HashMap::new();
    let mut ordered: HashMap<i64, f64> = HashMap::new();
    for o in orders.values() { *ordered.entry(int(o, "customer")).or_default() += 1.0 }
    all.insert("invoices", list(v, "invoices").iter().map(|i| {
        let (id, due, paid) = (int(i, "id"), on(i, "due"), on(i, "paid"));
        let who = orders.get(&int(i, "sale")).map_or(0, |o| int(o, "customer"));
        let late = paid.is_none() && due.is_some_and(|d| d < today);
        if paid.is_none() { *owes.entry(who).or_default() += real(i, "total") }
        let state = match paid { Some(d) => format!("paid on {}", say(d, today)), None if late => "overdue".into(), None => "unpaid".into() };
        Row { id, name: format!("Invoice {id} to {}", called(&customers, who)), links: vec![("customers", who), ("orders", int(i, "sale"))], days: some(vec![("day", on(i, "day")), ("due", due), ("paid", paid)]),
            flags: flags(&[("unpaid", paid.is_none()), ("overdue", late), ("paid", paid.is_some()), ("slow", paid.zip(due).is_some_and(|(p, d)| p > d))]), nums: vec![("paying", paid.zip(on(i, "day")).map_or(0, |(p, d)| p - d) as f64), ("total", real(i, "total")), ("tax", real(i, "tax")), ("late", if late { today - due.unwrap_or(today) } else { 0 } as f64)], text: vec![("state", state)] }
    }).collect());
    all.insert("customers", list(v, "customers").iter().map(|c| {
        let owe = owes.get(&int(c, "id")).copied().unwrap_or(0.0);
        Row { id: int(c, "id"), name: words(c, "name"), flags: flags(&[("owes", owe > 0.0)]), nums: vec![("owes", owe), ("orders", ordered.get(&int(c, "id")).copied().unwrap_or(0.0))],
            text: vec![("contact", words(c, "contact")), ("email", words(c, "email")), ("phone", words(c, "phone")), ("name", words(c, "name"))], ..Row::default() }
    }).collect());
    all.insert("products", list(v, "products").iter().map(|p| {
        let (stock, reorder, told) = (real(p, "stock"), real(p, "reorder"), p["counted"].as_i64() != Some(0));
        Row { id: int(p, "id"), name: words(p, "name"), flags: flags(&[("low", told && stock <= reorder), ("out", told && stock <= 0.0), ("untold", !told), ("there", stock > 0.0)]), nums: vec![("stock", stock), ("reorder", reorder), ("price", real(p, "price")), ("value", stock * real(p, "price"))], text: vec![("sku", words(p, "sku")), ("level", if told { format!("{} in stock, reorder at {}", commas(stock), commas(reorder)) } else { UNTOLD.into() })], ..Row::default() }
    }).collect());

    all.insert("works", list(v, "jobs").iter().map(|j| {
        let (id, due, done) = (int(j, "id"), on(j, "due"), on(j, "finished"));
        let late = done.is_none() && due.is_some_and(|d| d < today);
        let left = if done.is_some() { 0.0 } else { (real(j, "quantity") - real(j, "good")).max(0.0) };
        let state = match done { Some(d) => format!("finished on {}", say(d, today)), None if late => "late".into(), None => "open".into() };
        Row { id, name: format!("Job {id}, {} on {}", called(&products, int(j, "product")), called(&machines, int(j, "machine"))), links: vec![("products", int(j, "product")), ("machines", int(j, "machine"))], days: some(vec![("due", due), ("finished", done)]),
            flags: flags(&[("open", done.is_none()), ("late", late), ("done", done.is_some())]), nums: vec![("quantity", real(j, "quantity")), ("good", real(j, "good")), ("scrap", real(j, "scrap")), ("left", left)], text: vec![("state", state)] }
    }).collect());
    all.insert("machines", list(v, "machines").iter().map(|m| {
        let (status, reason) = (words(m, "status"), words(m, "stopped"));
        let job = m["job"].as_object().map_or("nothing at the moment".into(), |j| format!("{}, {} of {} done", j["product"].as_str().unwrap_or(""), j["good"], j["quantity"]));
        let since = on(m, "since").map_or(String::new(), |d| format!(" since {}", if d == today { words(m, "since").get(11..16).unwrap_or("today").into() } else { say(d, today) }));
        let state = if status == "stopped" { format!("stopped{since}: {reason}") } else { status.clone() };
        Row { id: int(m, "id"), name: words(m, "name"), days: some(vec![("since", on(m, "since"))]), flags: flags(&[("stopped", status == "stopped"), ("running", status == "running"), ("free", status == "free")]),
            text: vec![("kind", words(m, "kind")), ("state", state), ("job", job), ("stopped", reason)], ..Row::default() }
    }).collect());
    all.insert("stops", list(v, "stops").iter().map(|s| {
        let began = s["began"].as_str().and_then(minutes);
        let ended = s["ended"].as_str().and_then(minutes);
        Row { id: int(s, "id"), name: format!("{} on {}, {}", called(&machines, int(s, "machine")), on(s, "began").map_or(String::new(), |d| say(d, today)), words(s, "reason").to_lowercase()), links: vec![("machines", int(s, "machine"))], days: some(vec![("began", on(s, "began"))]), flags: flags(&[("open", ended.is_none())]),
            nums: vec![("minutes", began.map_or(0, |b| ended.unwrap_or(now) - b).max(0) as f64)], text: vec![("reason", words(s, "reason"))] }
    }).collect());
    all.insert("made", list(v, "made").iter().map(|m| Row { id: int(m, "id"), name: called(&products, int(m, "product")), links: vec![("products", int(m, "product"))], days: some(vec![("day", on(m, "day"))]), nums: vec![("good", real(m, "good")), ("scrap", real(m, "scrap"))], ..Row::default() }).collect());

    all.insert("faults", list(v, "faults").iter().map(|f| {
        let (kind, outcome) = (words(f, "kind"), words(f, "outcome"));
        let mut links = vec![("products", int(f, "product"))];
        if !f["machine"].is_null() { links.push(("machines", int(f, "machine"))) }
        Row { id: int(f, "id"), name: kind.clone(), links, days: some(vec![("day", on(f, "day"))]), flags: flags(&[("reworked", outcome == "rework"), ("scrapped", outcome == "scrap"), ("returned", outcome == "customer")]),
            nums: vec![("pieces", real(f, "pieces"))], text: vec![("reason", kind), ("state", match outcome.as_str() { "rework" => "reworked", "scrap" => "scrapped", _ => "came back" }.into())] }
    }).collect());
    all.insert("steps", list(v, "steps").iter().map(|s| Row { id: int(s, "id"), name: words(s, "name"), links: vec![("products", int(s, "product")), ("machines", int(s, "machine"))], nums: vec![("place", real(s, "place"))],
        text: vec![("state", format!("{} min", commas((real(s, "each") / 6.0).round() / 10.0)))], ..Row::default() }).collect());

    let units: HashMap<i64, String> = list(v, "materials").iter().map(|m| (int(m, "id"), words(m, "unit"))).collect();
    let came: HashMap<i64, &Value> = list(v, "receipts").iter().map(|r| (int(r, "line"), r)).collect();
    let bought: HashMap<i64, &Value> = list(v, "purchases").iter().map(|p| (int(p, "id"), p)).collect();
    let mut coming: HashMap<i64, f64> = HashMap::new();
    let mut waiting: HashMap<i64, f64> = HashMap::new();
    for p in bought.values().filter(|p| words(p, "status") == "open") { *waiting.entry(int(p, "supplier")).or_default() += 1.0 }
    let deliveries: Vec<Row> = list(v, "purchase_lines").iter().filter_map(|l| {
        let p = bought.get(&int(l, "purchase"))?;
        let got = came.get(&int(l, "id"));
        let (good, bad, last) = got.map_or((0.0, 0.0, None), |g| (real(g, "good"), real(g, "bad"), on(g, "last")));
        let (status, due, quantity) = (words(p, "status"), on(l, "due"), real(l, "quantity"));
        let left = if status == "open" { (quantity - good).max(0.0) } else { 0.0 };
        let late = left > 0.0 && due.is_some_and(|d| d < today);
        *coming.entry(int(l, "material")).or_default() += left;
        let state = if status == "cancelled" { "cancelled".into() } else if late { "late".into() } else if left > 0.0 { "on its way".into() } else { last.map_or("received".into(), |d| format!("received on {}", say(d, today))) };
        Some(Row { id: int(l, "id"), name: format!("{} from {}", called(&materials, int(l, "material")), called(&suppliers, int(p, "supplier"))), links: vec![("suppliers", int(p, "supplier")), ("materials", int(l, "material")), ("purchases", int(l, "purchase"))],
            days: some(vec![("due", due), ("last", last), ("day", on(p, "day"))]), flags: flags(&[("open", left > 0.0), ("late", late), ("tardy", late || status != "cancelled" && last.zip(due).is_some_and(|(l, d)| l > d)), ("received", status != "cancelled" && left == 0.0 && last.is_some()), ("cancelled", status == "cancelled")]),
            nums: vec![("quantity", quantity), ("left", left), ("bad", bad), ("value", quantity * real(l, "price"))], text: vec![("state", state), ("unit", units.get(&int(l, "material")).cloned().unwrap_or_default())] })
    }).collect();
    let mut parts: BTreeMap<i64, Vec<&Row>> = BTreeMap::new();
    for d in &deliveries { for p in d.link("purchases") { parts.entry(p).or_default().push(d) } }
    all.insert("purchases", list(v, "purchases").iter().map(|p| {
        let (id, status) = (int(p, "id"), words(p, "status"));
        let mine = parts.get(&id).map_or(&[][..], Vec::as_slice);
        let late = mine.iter().any(|d| d.is("late"));
        let due = mine.iter().filter(|d| status != "open" || d.is("open")).filter_map(|d| d.day("due")).min();
        let mut links = vec![("suppliers", int(p, "supplier"))];
        links.extend(mine.iter().flat_map(|d| d.link("materials")).map(|m| ("materials", m)));
        Row { id, name: format!("Purchase order {id} from {}", called(&suppliers, int(p, "supplier"))), links, days: some(vec![("day", on(p, "day")), ("due", due), ("last", mine.iter().filter_map(|d| d.day("last")).max())]),
            flags: flags(&[("open", status == "open"), ("late", late), ("tardy", mine.iter().any(|d| d.is("tardy"))), ("received", status == "received"), ("cancelled", status == "cancelled")]), nums: vec![("total", mine.iter().map(|d| d.num("value")).sum())], text: vec![("state", if late { "late".into() } else { status })] }
    }).collect());
    all.insert("deliveries", deliveries);
    all.insert("suppliers", list(v, "suppliers").iter().map(|s| Row { id: int(s, "id"), name: words(s, "name"), nums: vec![("open", waiting.get(&int(s, "id")).copied().unwrap_or(0.0))],
        text: vec![("contact", words(s, "contact")), ("email", words(s, "email")), ("phone", words(s, "phone")), ("name", words(s, "name"))], ..Row::default() }).collect());
    all.insert("materials", list(v, "materials").iter().map(|m| {
        let (stock, reorder, told) = (real(m, "stock"), real(m, "reorder"), m["counted"].as_i64() != Some(0));
        Row { id: int(m, "id"), name: words(m, "name"), flags: flags(&[("low", told && stock <= reorder), ("out", told && stock <= 0.0), ("untold", !told), ("coming", coming.get(&int(m, "id")).is_some_and(|c| *c > 0.0)), ("there", stock > 0.0)]), text: vec![("code", words(m, "code")), ("level", if told { format!("{} {} in stock, reorder at {}", commas(stock), words(m, "unit"), commas(reorder)) } else { UNTOLD.into() })],
            nums: vec![("stock", stock), ("reorder", reorder), ("cost", real(m, "cost")), ("coming", coming.get(&int(m, "id")).copied().unwrap_or(0.0)), ("value", stock * real(m, "cost"))], ..Row::default() }
    }).collect());
    all.insert("offers", list(v, "offers").iter().enumerate().map(|(i, o)| Row { id: i as i64, name: format!("{} from {}", called(&materials, int(o, "material")), called(&suppliers, int(o, "supplier"))), links: vec![("suppliers", int(o, "supplier")), ("materials", int(o, "material"))],
        nums: vec![("price", real(o, "price")), ("days", real(o, "days")), ("least", real(o, "least")), ("pack", real(o, "pack"))], ..Row::default() }).collect());
    all.insert("recipes", list(v, "recipes").iter().enumerate().map(|(i, r)| Row { id: i as i64, name: format!("{} in {}", called(&materials, int(r, "material")), called(&products, int(r, "product"))), links: vec![("products", int(r, "product")), ("materials", int(r, "material"))],
        nums: vec![("quantity", real(r, "quantity"))], text: vec![("unit", units.get(&int(r, "material")).cloned().unwrap_or_default())], ..Row::default() }).collect());
    all.insert("decisions", list(v, "decisions").iter().map(|d| {
        let state = words(d, "state");
        Row { id: int(d, "id"), name: words(d, "title"), days: some(vec![("day", on(d, "day")), ("check", on(d, "check_on")), ("checked", on(d, "checked"))]),
            flags: flags(&[("to-check", state == "due"), ("running", state == "running"), ("checked", state == "checked"), ("kept", d["verdict"] == "keep"), ("changed", d["verdict"] == "change"), ("dropped", d["verdict"] == "drop")]),
            text: vec![("title", words(d, "title")), ("state", match state.as_str() { "due" => "to be checked now".into(), "running" => "being tried".into(), s => s.to_string() })], ..Row::default() }
    }).collect());
    all
}

/// Every way in which a record is called: its whole name, the person there, its number in the shop.
struct Name { table: &'static str, id: i64, stems: Vec<String>, whole: bool }

fn names(known: &Known) -> Vec<Name> {
    let mut out = vec![];
    for table in ["customers", "suppliers", "products", "materials", "machines"] {
        for r in known.get(table).into_iter().flatten() {
            let mut add = |text: &str, whole| { let stems = stems(text); if !stems.is_empty() { out.push(Name { table, id: r.id, stems, whole }) } };
            add(&r.name, false);
            for k in ["contact", "email", "sku", "code"] { add(r.text(k), true) }
        }
    }
    out
}

/// The records that the words from here on name, for the longest run of words that names any. A firm is known by its first words, a
/// thing by any of its words.
fn called(w: &[Word], names: &[Name], common: &HashSet<String>) -> Option<(usize, Vec<(&'static str, Vec<i64>)>)> {
    for n in (1..=w.len().min(8)).rev() {
        let run: Vec<&str> = w[..n].iter().map(|w| w.stem.as_str()).collect();
        let mut found: Vec<(&'static str, Vec<i64>)> = vec![];
        let mut exact: Vec<&'static str> = vec![]; // Where a firm is called just that. "Acme" is then Acme, and not Acme Europe too.
        for name in names {
            let whole = name.stems.len() == n && name.stems.iter().zip(&run).all(|(a, b)| a == b);
            let firm = PEOPLE.contains(&name.table);
            let at = if whole { Some(0) } else if name.whole { None } else { name.stems.windows(n).position(|s| s.iter().zip(&run).all(|(a, b)| a == b)).or_else(|| if !firm && n > 1 && n <= name.stems.len() && run.iter().enumerate().all(|(i, r)| name.stems.iter().any(|s| s == r) && !run[..i].contains(r)) { Some(1) } else { None }) };
            // "Meridian Systems" isn't Meridian Satellites. Elsewhere "system" says nothing, but right after a firm's first words it names another firm.
            let another = firm && !whole && w.get(n).is_some_and(|next| next.stem == "system" && !name.stems.contains(&next.stem));
            let strong = run.iter().any(|r| r.chars().count() >= 4 && r.chars().any(char::is_alphabetic) && (n > 1 || !common.contains(*r)));
            if firm && whole && !exact.contains(&name.table) { exact.push(name.table); found.retain(|f| f.0 != name.table) }
            if at.is_some_and(|at| whole || strong && (!firm || at == 0) && !another && !exact.contains(&name.table)) {
                match found.iter_mut().find(|f| f.0 == name.table) { Some(f) => if !f.1.contains(&name.id) { f.1.push(name.id) }, None => found.push((name.table, vec![name.id])) }
            }
        }
        if !found.is_empty() { return Some((n, found)) }
    }
    None
}

// --------------------------------------------------------------------------------------------------------------- the question

#[derive(Clone, Copy, Debug, PartialEq)]
enum Want { Count, Sum, Average }

/// The most or least of something. `hint` are the numbers or dates it can be about, by the word that was used.
#[derive(Clone, Debug)]
struct Best { most: bool, hint: &'static [&'static str], date: bool, next: bool, n: usize, many: bool, rows: bool }

#[derive(Clone, Debug, Default)]
struct Query {
    want: Option<Want>,
    best: Option<Best>,
    names: Vec<(&'static str, Vec<i64>)>,
    /// Words that the reason of a stop has to have.
    like: Vec<(String, String)>, // As it is looked up, and as it was typed.
    flags: Vec<(&'static str, bool)>,
    period: Option<(Span, Option<&'static str>)>,
    over: Option<(bool, f64, &'static str)>,
    having: Option<(bool, f64, Option<&'static str>)>,
    /// Whether the number in `over` counts too, as in "at least".
    edge: bool,
    currency: String,
    measure: Option<&'static str>,
    date: Option<&'static str>,
    text: Vec<&'static str>,
    asked: Option<&'static str>,
    group: bool,
    pieces: bool,
    none: bool,
    when: bool,
    check: bool,
    what: bool,
    total: bool,
    own: bool,
    verb: bool,
    cost: usize,
}

/// The words of a phrase. "=arrived" is only that form, "arrive" is every form that has no phrase of its own.
struct Lexicon { phrases: Vec<(Vec<String>, &'static str)>, topic: Vec<Vec<String>>, kin: Vec<(&'static str, Vec<Vec<String>>)> }

fn cut(text: &str) -> Vec<Vec<String>> {
    let mut all: Vec<Vec<String>> = text.split('|').map(stems).filter(|s| !s.is_empty()).collect();
    all.sort_by_key(|s| std::cmp::Reverse(s.len()));
    all
}
fn spec(id: &str) -> Option<&'static Spec> { SPECS.iter().find(|s| s.id == id) }

impl Lexicon {
    fn new(s: &'static Spec) -> Self {
        let mut phrases: Vec<(Vec<String>, &'static str)> = vec![];
        for (texts, effect) in s.phrases {
            phrases.extend(texts.split('|').map(|t| (if t.starts_with('=') { vec![t.to_string()] } else { stems(t) }, *effect)).filter(|p| !p.0.is_empty()));
        }
        phrases.sort_by_key(|p| std::cmp::Reverse((p.0.len(), p.0[0].starts_with('='))));
        Lexicon { phrases, topic: cut(s.topic), kin: s.kin.iter().map(|k| (k.0, cut(spec(k.0).map_or("", |s| s.topic)))).collect() }
    }
}

fn starts(w: &[Word], p: &[String]) -> bool { w.len() >= p.len() && p.iter().zip(w).all(|(a, b)| a.strip_prefix('=').map_or(*a == b.stem, |a| a == b.raw)) }
fn any(w: &[Word], all: &[Vec<String>]) -> Option<usize> { all.iter().find(|p| starts(w, p)).map(Vec::len) }

/// Words that have the same meaning for every kind of record.
const BEST: [(&str, bool, &[&str], bool); 18] = [
    ("most expensive|priciest|dearest", true, &["price", "cost"], false), ("least expensive|cheapest", false, &["price", "cost"], false),
    ("most recent|latest|newest|last|most recently|last time", true, &[], true), ("oldest|earliest|first|longest wait|wait longest|waiting longest|longest open|open longest|long wait", false, &[], true),
    ("most overdue|longest overdue", true, &["late"], false), ("longest|slowest", true, &["minutes", "days", "age", "late"], false), ("shortest|fastest|quickest", false, &["minutes", "days"], false),
    ("best selling|best seller|bestseller|bestselling|most popular|top seller|top selling|biggest seller|big seller", true, &["quantity"], false), ("worst selling|slowest selling|least popular|worst seller", false, &["quantity"], false), ("most often|most frequently|most frequent|most common", true, &["times"], false), ("least often|least frequently", false, &["times"], false),
    ("most|highest|biggest|largest|greatest|top|best|main|maximum|max|principal|primary|leading|priciest", true, &[], false), ("least|lowest|smallest|fewest|minimum|tiniest|littlest", false, &[], false),
    ("most much", true, &[], false), ("high", true, &[], false), ("big", true, &[], false), ("next|soonest", false, &[], true), ("oldest open", false, &[], true),
];

fn has(s: &Spec, num: &str) -> bool { s.unit == num || s.sum == num || s.show.iter().any(|c| c.1 == num) || s.phrases.iter().any(|p| p.1.split(' ').any(|e| e.strip_prefix('#') == Some(num))) }

/// Reads the question as one about this kind of record. The error is the words that mean nothing to it.
fn read(s: &'static Spec, w: &[Word], lex: &Lexicon, names: &[Name], common: &HashSet<String>, reasons: &HashMap<&'static str, HashSet<String>>, today: i64, given_now: bool) -> Result<Query, Vec<usize>> {
    let (mut q, mut missed) = (Query::default(), vec![]);
    // Whether the next kind of record that is named is the one asked for.
    let (mut focus, mut plain, mut not) = (true, true, false);
    let past = w.iter().any(|x| matches!(x.raw.as_str(), "was" | "were" | "fell" | "came"));
    let (mut weak, mut most, mut either, mut few_) = (None, false, false, None);
    let now_ = given_now;
    let mut i = 0;
    if w.first().is_some_and(|x| matches!(x.stem.as_str(), "be" | "do" | "have" | "any")) && !w.iter().any(|x| matches!(x.raw.as_str(), "how" | "what" | "which")) || starts(w, &phrase("are there")) { q.check = true }
    while i < w.len() {
        let rest = &w[i..];
        let raw = rest[0].raw.as_str();
        let next = |n: usize| rest.get(n).map_or("", |w| w.stem.as_str());
        let kin = |t: &str| t == s.id || s.kin.iter().any(|k| k.0 == t);
        let name = called(rest, names, common).map(|(n, f)| (n, f.into_iter().filter(|f| kin(f.0)).collect::<Vec<_>>())).filter(|f| !f.1.is_empty());

        if matches!(raw, "not" | "never" | "no" | "without" | "nothing") && !lex.phrases.iter().any(|p| starts(rest, &p.0)) {
            not = true;
            i += 1;
            continue;
        }
        if rest[0].sign { if let Ok(id) = raw.parse::<i64>() {
            let of = if matches!(s.id, "orders" | "invoices" | "works" | "purchases") && q.own { s.id } else if s.kin.iter().any(|k| k.0 == "orders") { "orders" } else if s.id == "orders" { s.id } else { return Err(vec![i]) };
            q.names.push((of, vec![id]));
            q.verb |= of != s.id && s.id == "sold";
            i += 1;
            focus = false;
            continue;
        } }
        if raw == "or" && q.check && !q.flags.is_empty() && !s.show.is_empty() && s.show.iter().any(|c| c.1 == "state") { either = true; i += 1; continue }
        // Questions, one at a time.
        if raw == "how" && q.want.is_some() && matches!(next(1), "many" | "much") { return Err(vec![i]) }
        let count = ["how many time", "how many", "number of", "count of", "count", "how often", "how frequently"].iter().find(|p| starts(rest, &phrase(p)));
        if let Some(p) = count.filter(|_| !(raw == "how" && matches!(next(2), "hour" | "minut" | "minute" | "day"))).filter(|p| q.want.is_none() && !lex.phrases.iter().any(|x| x.0.len() > 2 && starts(rest, &x.0)) || **p == "how many") {
            i += phrase(p).len();
            if q.best.is_none() || p.len() > 5 { q.want = Some(Want::Count) }
            q.pieces = called(&w[i.min(w.len())..], names, common).is_some_and(|c| c.1.iter().any(|f| kin(f.0) && !PEOPLE.contains(&f.0) && f.0 != "machines"));
            if matches!(w.get(i).map(|w| w.stem.as_str()), Some("unit" | "piece" | "pc")) { q.pieces = true; i += 1 }
            focus = true;
            continue;
        }
        if raw == "how" && next(1) == "many" && matches!(next(2), "hour" | "minut" | "minute" | "day") && !lex.phrases.iter().any(|x| x.0.len() > 2 && starts(rest, &x.0)) { q.want = Some(Want::Sum); i += 2; continue }
        if raw == "how" && matches!(next(1), "big" | "large" | "high") { q.want = Some(Want::Sum); i += 2; continue }
        if raw == "how" && next(1) == "much" && !lex.phrases.iter().any(|x| x.0.len() > 2 && starts(rest, &x.0)) {
            i += 2;
            q.want = Some(Want::Sum);
            q.pieces = called(&w[i.min(w.len())..], names, common).is_some_and(|c| c.1.iter().any(|f| kin(f.0) && !PEOPLE.contains(&f.0)));
            continue;
        }
        if matches!(raw, "average" | "mean" | "typical" | "typically" | "avg") { q.want = Some(Want::Average); i += 1; continue }
        if raw == "when" || matches!(raw, "what" | "which") && matches!(next(1), "date" | "day" | "time") { q.when = true; i += if raw == "when" { 1 } else { 2 }; continue }
        if matches!(raw, "which" | "what" | "list" | "show" | "give" | "tell" | "display" | "see" | "find" | "name" | "names") && !(raw.starts_with("name") && i > 0) {
            q.what |= raw == "what";
            focus = true;
            i += 1;
            // "Which 3 customers bring in the most"
            if let Some((n, used)) = w.get(i).filter(|w| !w.sign && !w.money).and_then(|_| number(&w[i..])).filter(|(n, used)| *n >= 1.0 && *n <= 100.0 && w.get(i + used).is_some_and(|x| x.raw.ends_with('s'))) { few_ = Some((n as usize, i)); i += used }
            continue;
        }
        // "Our three biggest customers" says how many before it says which.
        if let Some((n, used)) = w.get(i).filter(|w| !w.sign && !w.money).and_then(|_| number(&w[i..])).filter(|(n, used)| *n >= 2.0 && *n <= 100.0 && BEST.iter().any(|b| b.0.split('|').any(|p| w.get(i + used).is_some_and(|x| x.raw == p) || p.contains(' ') && starts(&w[i + used..], &phrase(p))))) {
            few_ = Some((n as usize, i));
            i += used;
            continue;
        }
        if matches!(raw, "who" | "whom" | "whose") {
            if s.who.is_empty() { missed.push(i) } else if s.who != s.id { q.asked = Some(s.who) } else { q.own = true }
            i += 1;
            continue;
        }
        if matches!(raw, "total" | "sum" | "altogether" | "overall" | "combined") { q.total = true; i += 1; continue }
        // The most and the least. "Last month" is a time, so times come first.
        let time = span(rest, today);
        let superlative = BEST.iter().flat_map(|b| b.0.split('|').map(move |p| (phrase(p), p, b))).filter(|(p, t, _)| starts(rest, p) && (p.len() > 1 || raw == *t)).max_by_key(|(p, _, _)| p.len());
        if let Some((p, _, b)) = superlative.filter(|(p, _, _)| q.best.is_none() && time.is_none() && !lex.phrases.iter().any(|x| x.0.len() > p.len() && starts(rest, &x.0))) {
            if !b.2.is_empty() && b.2[0] != "times" && !b.2.iter().any(|h| has(s, h)) { return Err(vec![i]) }
            if p.iter().any(|x| x == "wait" || x == "open") { if let Some(f) = s.phrases.iter().flat_map(|p| p.1.split(' ')).find(|e| matches!(*e, "+open" | "+unpaid")) { q.flags.push((&f[1..], true)) } }
            i += p.len();
            let some = w.get(i).filter(|w| w.raw.parse::<usize>().is_ok() || NUMBERS.contains(&w.raw.as_str())).and_then(|_| number(&w[i..])).map(|(n, used)| (n as usize, used));
            if let Some((_, used)) = some { i += used }
            q.best = Some(Best { most: b.1, hint: b.2, date: b.3, next: raw == "next" || raw == "soonest", n: some.map(|s| s.0).or(few_.map(|f| f.0)).map_or(1, |n| n.clamp(1, 100)), many: some.is_some() || few_.is_some(), rows: false });
            // "The most star trackers" counts pieces, "the most stops" counts stops.
            if !b.3 && b.2.is_empty() && called(&w[i.min(w.len())..], names, common).is_some_and(|c| c.1.iter().any(|f| kin(f.0) && !PEOPLE.contains(&f.0) && f.0 != "machines")) { q.pieces = true }
            most = p.len() == 1 && matches!(raw, "most" | "fewest" | "least");
            focus = true;
            continue;
        }
        // More or less than a number.
        let more = [("more than", true), ("more expensive than", true), ("worth more than", true), ("in excess of", true), ("beyond", true), ("over", true), ("above", true), ("at least", true), ("bigger than", true), ("large than", true), ("larger than", true), ("high than", true), ("higher than", true), ("exceed", true), ("great than", true), ("greater than", true), ("long than", true), ("longer than", true), ("old than", true), ("older than", true),
            ("less than", false), ("less expensive than", false), ("worth less than", false), ("few than", false), ("fewer than", false), ("under", false), ("below", false), ("at most", false), ("up to", false), ("small than", false), ("smaller than", false), ("cheaper than", false), ("cheap than", false)];
        if let Some((p, over)) = more.iter().find(|m| starts(rest, &phrase(m.0))) {
            let from = phrase(p).len();
            // "At least three" takes in three. Everything here is counted in whole pieces, cents, days or minutes, so half of one decides it.
            let edge = match *p { "at least" => -0.5, "at most" | "up to" => 0.5, _ => 0.0 };
            q.edge = edge != 0.0;
            if let Some((n, used)) = number(&rest[from.min(rest.len())..]) {
                let end = i + from + used;
                let unit = w.get(end).map_or("", |w| w.stem.as_str());
                let (column, scale) = match unit { "day" => (["late", "age", "days"].into_iter().find(|c| has(s, c)), 1.0), "week" => (["late", "age", "days"].into_iter().find(|c| has(s, c)), 7.0), "minut" | "minute" => (Some("minutes").filter(|c| has(s, c)), 1.0), "hour" => (Some("minutes").filter(|c| has(s, c)), 60.0), _ => (None, 1.0) };
                if matches!(unit, "day" | "week" | "minut" | "minute" | "hour") {
                    let Some(c) = column else { return Err(vec![end]) };
                    q.over = Some((*over, n * scale + edge, c));
                    i = end + 1;
                } else if !rest[from].money && (0..=2).take_while(|k| w.get(end + k).is_some_and(|x| number(&w[end + k..]).is_none() && !matches!(x.raw.as_str(), "and" | "or" | "in" | "for" | "from" | "to"))).any(|k| any(&w[end + k..], &lex.topic).is_some()) { q.having = Some((*over, n + edge, None)); i = end }
                else if let Some((k, long)) = lex.kin.iter().filter(|_| !rest[from].money).find_map(|k| any(&w[end.min(w.len())..], &k.1).map(|n| (k.0, n))) { q.having = Some((*over, n + edge, Some(k))); q.verb = true; i = end + long }
                else { q.over = Some((*over, if rest[from].money || MONEY.contains(&s.sum) { n * 100.0 } else { n } + edge, "")); i = end + usize::from(matches!(unit, "piece" | "unit" | "dollar" | "usd" | "euro" | "eur")) }
                continue;
            }
        }
        // Names of two words and more, then times, then the words of this kind of record.
        let long = lex.phrases.iter().find(|p| starts(rest, &p.0) && !(p.1 != "!" && p.0.len() > 1 && p.0.last().is_some_and(|l| l == "order") && w.get(i + p.0.len()).is_some_and(|x| x.raw.parse::<i64>().is_ok())));
        if let Some((n, found)) = name.as_ref().filter(|n| n.0 > 1 && long.is_none_or(|l| l.0.len() <= n.0)) {
            q.names.extend(found.iter().cloned().take(1));
            i += n;
            focus = false;
            continue;
        }
        if let Some((t, n)) = time.filter(|t| long.is_none_or(|l| l.0.len() <= t.1)) {
            if q.period.is_some() { return Err(vec![i]) }
            q.period = Some((t, q.date));
            i += n;
            continue;
        }
        let topic = any(rest, &lex.topic).filter(|n| long.is_none_or(|l| l.0.len() <= *n));
        if let Some(n) = topic {
            // "What did they order?" asks for the things, not for the orders.
            if focus { q.what = false } else if q.what && plain { q.cost += 2 }
            q.own = true;
            i += n;
            plain = false;
            // "The most late deliveries" counts deliveries.
            if most { if let Some(b) = &mut q.best { b.rows = true } most = false }
            let skip = usize::from(w.get(i).is_some_and(|w| matches!(w.raw.as_str(), "number" | "no" | "nr" | "id")));
            let mut ids = vec![];
            while let Some(id) = w.get(i + skip * usize::from(ids.is_empty())).and_then(|w| w.raw.parse::<i64>().ok()) { ids.push(id); i += 1 + skip * usize::from(ids.len() == 1) }
            if !ids.is_empty() { q.names.push((s.id, ids)) }
            if not { if q.asked.is_none() { return Err(vec![i - 1]) } q.none = true; not = false }
            if focus && w.get(i).is_some() { q.asked = q.asked.or(Some(s.id)) }
            focus = false;
            continue;
        }
        if let Some((k, n)) = lex.kin.iter().find_map(|k| any(rest, &k.1).map(|n| (k.0, n))) {
            let n = n + usize::from(w.get(i + n).is_some_and(|w| matches!(w.raw.as_str(), "number" | "no" | "id")) && w.get(i + n + 1).is_some_and(|w| w.raw.parse::<i64>().is_ok()));
            let id = w.get(i + n).and_then(|w| w.raw.parse::<i64>().ok());
            if let Some(id) = id { q.names.push((k, vec![id])); i += n + 1; focus = false; continue }
            // "Unpaid invoices and open orders" are two questions.
            if (1..=2).any(|b| i >= b && w[i - b].raw == "and") { return Err(vec![i]) }
            // "Customer orders" are orders. "Which customer ordered" asks for the customer.
            if !w[i].raw.ends_with('s') && !(i > 0 && matches!(w[i - 1].raw.as_str(), "which" | "what" | "per" | "by" | "each" | "every")) && w.get(i + n).is_some_and(|x| !x.raw.ends_with("ed")) && any(&w[i + n..], &lex.topic).is_some() { i += n; continue }
            if long.is_none() {
                let by = i > 0 && matches!(w[i - 1].raw.as_str(), "per" | "by" | "each" | "every");
                let beside = called(&w[(i + n).min(w.len())..], names, common).is_some_and(|c| c.1.iter().any(|f| f.0 == k)) || i > 0 && !q.names.is_empty() && q.names.last().unwrap().0 == k && !focus;
                if beside { i += n; continue }
                if by { q.group = true; q.asked = Some(k) } else if focus && q.asked.is_none() { q.asked = Some(k); if q.what { q.what = false } } else if q.asked != Some(k) { q.cost += 1 }
                if by && q.want.is_none() { q.want = Some(if s.sum.is_empty() { Want::Count } else { Want::Sum }) }
                i += n;
                focus = false;
                continue;
            }
        }
        if let Some((n, effect)) = long.map(|l| (l.0.len(), l.1)) {
            // The same word can mean several things here, as "owe" does: a state and what it is about.
            let all: Vec<&str> = lex.phrases.iter().filter(|p| p.0.len() == n && starts(rest, &p.0) && p.0[0].starts_with('=') == long.is_some_and(|l| l.0[0].starts_with('='))).map(|p| p.1).collect();
            let all = if all.len() > 1 && all.iter().any(|e| e.contains('.')) { all } else { vec![effect] };
            for e in all.join(" ").split(' ').filter(|e| !e.is_empty()) {
                let of = SPECS.iter().flat_map(|s| s.phrases).flat_map(|p| p.1.split(' ')).find(|x| *x == e).unwrap_or("");
                match e.as_bytes()[0] {
                    b'+' if past && effect.starts_with("@due") => {}
                    b'+' => { let f = (&of[1..], !not); if !q.flags.contains(&f) { q.flags.push(f) } }
                    b'!' => return Err(vec![i]),
                    b'^' => q.when = true,
                    b'-' => q.flags.push((&of[1..], false)),
                    b'@' if of == "@who" => q.asked = Some(s.who),
                    // "The cheapest one available" asks for a price, of what is there.
                    b'#' if of == "#stock" && q.best.as_ref().is_some_and(|b| b.hint.contains(&"price")) => if !q.flags.contains(&("there", true)) { q.flags.push(("there", true)) },
                    b'#' if q.measure.is_none() => { most = false; q.measure = Some(&of[1..]) }
                    b'?' => weak = Some(&of[1..]),
                    b'#' => if q.measure.is_none() || q.measure == Some(&of[1..]) { q.measure = Some(&of[1..]) },
                    b'@' => { q.date = Some(&of[1..]); if let Some((_, c @ None)) = &mut q.period { *c = q.date } }
                    b'~' => if !q.text.contains(&&of[1..]) { q.text.push(&of[1..]) },
                    _ => { q.verb = true; if not && !all.iter().any(|e| e.contains('+')) { if q.asked.is_none() { return Err(vec![i]) } q.none = true } }
                }
            }
            if not && !effect.contains('+') && !q.none { return Err(vec![i]) }
            not = false;
            i += n;
            continue;
        }
        if let Some((n, found)) = name {
            q.names.extend(found.into_iter().take(1));
            i += n;
            focus = false;
            continue;
        }
        if matches!(raw, "per" | "by" | "each" | "every") || FILLER.split_whitespace().any(|f| f == raw || f == rest[0].stem) { i += 1; continue }
        if reasons.get(s.id).is_some_and(|r| r.contains(&rest[0].stem)) { q.like.push((rest[0].stem.clone(), rest[0].raw.clone())); i += 1; continue }
        missed.push(i);
        i += 1;
    }
    if not { missed.push(w.len() - 1) }
    if let Some((_, at)) = few_ { if q.best.is_none() { missed.push(at) } }
    // Money isn't counted in pieces.
    if !MONEY.iter().any(|m| has(s, m)) { missed.extend(w.iter().position(|x| x.raw == "money")) }
    if either { q.flags.clear(); q.text = vec!["state"]; q.date = None }
    if !missed.is_empty() { return Err(missed) }
    let mine = q.names.iter().any(|n| n.0 == s.id);
    if q.asked == Some(s.id) { q.asked = None }
    // The biggest customer is the one who ordered most, the biggest supplier the one we bought most from, the cheapest the one who offers least.
    if let Some(b) = q.best.as_ref().filter(|b| !b.date && q.asked.is_some_and(|a| a != s.id)) { if b.hint.is_empty() && matches!(s.id, "orders" | "purchases") || !b.hint.is_empty() && s.id == "offers" { q.verb = true } }
    if s.id == "decisions" && (q.when || q.period.is_some()) && q.flags.iter().any(|f| f.0 == "to-check") { q.flags.clear(); q.date = Some("check") }
    let named = |t: &str| q.names.iter().any(|n| n.0 == t);
    match s.id {
        // What was sold most is what most pieces were sold of, unless money is asked for.
        "sold" if q.best.as_ref().is_some_and(|b| b.hint == ["quantity"]) || q.measure == Some("amount") && (named("products") || q.asked == Some("products")) || q.asked == Some("customers") && named("products") => q.verb = true,
        "offers" if named("suppliers") && named("materials") && q.measure.is_some() => q.verb = true,
        // "Which machines are stopped" asks how they are now, not about each stop there was.
        "stops" if q.asked == Some("machines") && q.period.is_none() && q.best.is_none() && q.want.is_none() && w.iter().any(|x| matches!(x.raw.as_str(), "is" | "are")) => return Err(vec![]),
        "stops" if q.want.is_none() && q.best.is_none() && !q.group && q.asked.is_none() && w.iter().any(|x| x.raw == "downtime") => q.want = Some(Want::Sum),
        // The most downtime is the most time, not the most stops.
        "stops" if q.measure.is_none() && q.best.as_ref().is_some_and(|b| b.hint.is_empty() && !b.date) && w.iter().any(|x| x.raw == "downtime") => { q.measure = Some("minutes"); if let Some(b) = &mut q.best { b.rows = false } }
        // What isn't finished by its deadline is late, and not only open.
        "works" if !q.when && w.iter().any(|x| x.stem.starts_with("deadlin")) && w.iter().any(|x| x.raw == "not") => for f in &mut q.flags { if matches!(*f, ("open", true) | ("done", false)) { *f = ("late", true) } },
        // How long, or how often, machines stood still asks for the time or the stops, not for the machines.
        "stops" if q.asked == Some("machines") && q.best.is_none() && !q.group && !w.iter().any(|x| matches!(x.raw.as_str(), "which" | "what")) && (starts(w, &phrase("how long")) || starts(w, &phrase("how many time")) || starts(w, &phrase("how often"))) => { q.asked = None; if q.want.is_none() { q.want = Some(Want::Sum) } }
        // "How is the star tracker" doesn't ask how it is made.
        "steps" if w.iter().any(|x| x.raw == "how") && !matches!(q.want, Some(Want::Count)) && !(named("products") && w.iter().any(|x| matches!(x.raw.as_str(), "made" | "make" | "built" | "build" | "produced" | "produce"))) => return Err(vec![]),
        "made" if q.what && q.want.is_none() && w.iter().any(|x| x.raw == "output") => q.want = Some(Want::Sum),
        "recipes" if matches!(q.want, None | Some(Want::Count)) && q.asked.is_none() && q.best.is_none() && named("products") && !named("materials") => { (q.asked, q.want, q.pieces, weak) = (Some("materials"), None, false, None) }
        "offers" if !named("suppliers") && w.iter().any(|x| matches!(x.stem.as_str(), "product" | "item" | "good" | "line")) => return Err(vec![]),
        "works" if q.asked == Some("machines") && named("products") => { q.verb = true; if q.flags.is_empty() { q.flags.push(("open", true)) } }
        "offers" | "recipes" if q.asked.is_some_and(|a| s.kin.iter().any(|k| k.0 != a && named(k.0))) && q.period.is_none() => q.verb = true,
        _ => {}
    }
    if s.id == "sold" && q.measure.is_none() && q.best.as_ref().is_some_and(|b| !b.date && !b.rows) { q.measure = Some(if q.asked == Some("customers") && !named("products") { "amount" } else { "quantity" }) }
    // An order's total isn't the money of one product in it. The sales and deliveries know that.
    let thing = match s.id { "orders" => "products", "purchases" => "materials", _ => "" };
    if !thing.is_empty() && (named(thing) || q.asked == Some(thing)) && (matches!(q.want, Some(Want::Sum | Want::Average)) || q.measure.is_some() || q.best.as_ref().is_some_and(|b| !b.date && !b.rows)) { return Err(vec![]) }
    // Over some weeks, or to say who is late most, those that have come by now count too.
    if matches!(s.id, "deliveries" | "purchases") && (q.period.is_some() || q.group || q.best.as_ref().is_some_and(|b| b.rows || b.hint == ["times"])) { for f in &mut q.flags { if f.0 == "late" { f.0 = "tardy" } } }
    if q.measure.is_some_and(|m| matches!(m, "paying" | "late" | "age" | "days")) && matches!(q.want, None | Some(Want::Sum)) && q.best.is_none() && !mine { q.want = Some(Want::Average) }
    if !q.flags.is_empty() && q.period.is_none() && now_ && matches!(s.id, "made" | "sold") || now_ && s.id == "made" { return Err(vec![]) }
    // "Which reaction wheel" among one asks for nothing.
    if q.asked.is_some_and(|a| q.names.iter().any(|n| n.0 == a && n.1.len() == 1)) { return Err(vec![]) }
    let bare = mine && s.kin.is_empty() && q.names.len() == 1 && q.asked.is_none();
    // "How many products are in stock" counts the products of which something is there.
    if q.own && s.unit == "stock" && q.measure == Some("stock") && q.names.is_empty() && q.over.is_none() && (q.want == Some(Want::Count) && !q.pieces || q.want.is_none() && q.best.is_none()) { q.measure = None; q.flags.push(("there", true)) }
    if !(bare || q.own || q.verb || mine && (q.want.is_some() || q.measure.is_some() || !q.flags.is_empty() || !q.text.is_empty() || q.when)) { return Err(vec![]) }
    if q.pieces && (s.unit.is_empty() || q.measure.is_some_and(|m| MONEY.contains(&m) && s.unit != "stock")) || s.id == "machines" && q.want == Some(Want::Count) && mine { return Err(vec![]) }
    q.measure = q.measure.or(weak);
    // Of someone who is named the number is meant, also when it is nothing.
    if mine && q.measure.is_some() { q.flags.retain(|f| !matches!(f.0, "owes" | "coming")) }
    if q.asked.is_none() && q.what && s.what != s.id && !mine && q.text.is_empty() && q.want.is_none() && !q.when { q.asked = Some(s.what) }
    if !q.own && !mine && q.asked.is_none() && s.kin.is_empty() { q.cost += 1 }
    if !q.own && !mine { q.cost += 1 }
    if q.what && !q.own && !mine && s.what == s.id && !s.kin.is_empty() { q.cost += 1 }
    // "Due this week" is about what still has to be paid.
    if q.date == Some("due") && s.id == "invoices" && !q.when && !past && !q.names.iter().any(|n| n.0 == s.id) && q.flags.is_empty() { q.flags.push(("unpaid", true)) }
    if q.total && q.want.is_none() { q.want = Some(if q.measure.is_none() && s.sum.is_empty() { Want::Count } else { Want::Sum }) }
    // "Today" with something that is still so means now.
    if let Some((t, c)) = &q.period {
        let state = q.flags.iter().any(|f| matches!(f.0, "open" | "late" | "overdue" | "unpaid" | "stopped" | "running" | "free" | "low" | "out" | "owes"));
        let column = c.or(q.date).unwrap_or(s.day);
        if s.id == "machines" && !w.iter().any(|x| x.stem == "be") { return Err(vec![]) }
        if t.words == "today" && c.is_none() && q.date.is_none() && (state || s.day.is_empty() || s.id == "machines") { q.period = None }
        else if column.is_empty() || s.id == "machines" { return Err(vec![]) }
        else if q.flags.iter().any(|f| f.0 == "shipped") && column == "day" { return Err(vec![]) }
    }
    if let Some((_, _, c)) = &mut q.over { if c.is_empty() {
        let m = q.measure.unwrap_or(if s.sum.is_empty() { s.unit } else { s.sum });
        if m.is_empty() { return Err(vec![]) }
        if !MONEY.contains(&m) && MONEY.contains(&s.sum) { q.over.as_mut().unwrap().1 /= 100.0 }
        q.over.as_mut().unwrap().2 = m;
        if q.want.is_none() { q.measure = None }
    } }
    // The most what? A price isn't meant unless somebody says so.
    if s.kin.is_empty() && q.measure.is_none() && q.best.as_ref().is_some_and(|b| !b.date && b.hint.is_empty()) { return Err(vec![]) }
    if let Some(b) = &q.best { if b.date && q.date.unwrap_or(s.day).is_empty() { return Err(vec![]) } }
    if q.when && q.date.unwrap_or(s.day).is_empty() { return Err(vec![]) }
    // What is paid next week isn't paid yet.
    if q.date == Some("paid") && q.period.as_ref().is_some_and(|p| p.0.from > today) { q.date = Some("due"); q.flags.retain(|f| f.0 != "paid"); q.flags.push(("unpaid", true)); if let Some(p) = &mut q.period { p.1 = None } }
    // What is due lies ahead, so "Friday" is the next one. Of two Januaries it is the nearer one, and which year is said.
    let on = q.date.unwrap_or(s.day);
    if let Some((t, c)) = &mut q.period { if matches!(c.unwrap_or(on), "due" | "check") { if let Some((a, b)) = t.ahead.take().filter(|(a, _)| !past && ((a - t.from) == 7 || (a - today).max(0) <= (today - t.to).max(0))) {
        // A month or a quarter keeps its name, in the other year.
        t.words = if a == b { format!("on {}", say(a, today)) } else { format!("{}{}", &t.words[..t.words.len() - 4], civil(a).0) };
        (t.from, t.to) = (a, b);
    } } }
    Ok(q)
}

// ----------------------------------------------------------------------------------------------------------------- the answer

struct Say<'a> { currency: &'a str, today: i64, units: HashMap<i64, String> }
fn commas(n: f64) -> String {
    let whole = format!("{:.0}", n.abs().trunc());
    let mut out = String::new();
    for (i, c) in whole.chars().enumerate() { if i > 0 && (whole.len() - i) % 3 == 0 { out.push(',') } out.push(c) }
    format!("{}{out}", if n < 0.0 { "-" } else { "" })
}
impl Say<'_> {
    fn num(&self, k: &str, n: f64) -> String {
        if MONEY.contains(&k) {
            let cents = (n.round() as i64).rem_euclid(100);
            let whole = commas((n.round() / 100.0).trunc());
            let text = if cents == 0 { whole } else { format!("{whole}.{cents:02}") };
            return if self.currency == "USD" { format!("${text}") } else { format!("{} {text}", self.currency) };
        }
        let plain = if (n - n.round()).abs() < 0.05 { commas(n.round()) } else { format!("{}.{}", commas(n.trunc()), ((n.abs().fract() * 10.0).round() as i64).min(9)) };
        match k {
            "minutes" if n >= 600.0 => format!("{} hours ({plain} minutes)", commas((n / 60.0).round())),
            "minutes" => format!("{plain} minutes"),
            "days" | "age" | "late" | "paying" => format!("{plain} {}", if n == 1.0 { "day" } else { "days" }),
            _ => plain,
        }
    }
    fn cell(&self, r: &Row, k: &str, known: &Known) -> Value {
        if let Some(t) = k.strip_prefix('>') {
            let all: Vec<&str> = r.link(t).filter_map(|id| known[t].iter().find(|x| x.id == id)).map(|x| x.name.as_str()).collect();
            return json!(if t == "orders" || t == "purchases" { r.link(t).map(|i| i.to_string()).collect::<Vec<_>>().join(", ") } else { all.join(", ") });
        }
        if let Some(d) = r.day(k) { return json!(say(d, self.today)) }
        if let Some(n) = r.nums.iter().find(|n| n.0 == k) { return json!(self.num(k, n.1)) }
        json!(r.text(k))
    }
}

/// "6 unpaid invoices to Kestrel Drones in December".
fn noun(s: &Spec, q: &Query, n: Option<usize>, known: &Known) -> String {
    let (mut before, mut after) = (vec![], vec![]);
    let column = q.period.as_ref().map(|p| p.1.or(q.date).unwrap_or(s.day));
    for (f, yes) in &q.flags {
        if *yes && (column == Some(f) || matches!((*f, column), ("received", Some("last")) | ("done", Some("finished")))) { continue }
        let text = match *f { "low" => "at or below their reorder level", "out" => "out of stock", "uninvoiced" => "without an invoice", "invoiced" => "with an invoice", "owes" => "with something to pay", "slow" => "paid late", "returned" => "that came back", "tardy" => "that came late or still haven’t come", "coming" => "on order", "there" => "in stock", "done" => "finished", "to-check" => "to be checked now", "running" if s.id == "decisions" => "still being tried", f => f };
        if matches!(*f, "low" | "out" | "uninvoiced" | "invoiced" | "owes" | "coming" | "there" | "slow" | "tardy" | "to-check" | "returned") || s.id == "decisions" { after.push(if *yes { format!(" {text}") } else { format!(" that aren’t {text}") }) } else { before.push(if *yes { text.to_string() } else { format!("not {text}") }) }
    }
    let called = |t: &str, ids: &[i64]| {
        let all: Vec<String> = ids.iter().map(|id| if spec(t).is_some_and(|s| matches!(s.id, "orders" | "purchases" | "invoices" | "works")) { format!("{} {id}", spec(t).unwrap().one) } else { known.get(t).into_iter().flatten().find(|r| r.id == *id).map_or(format!("{id}"), |r| r.name.clone()) }).collect();
        if all.len() > 4 { format!("any of {} {}", all.len(), spec(t).map_or("records", |s| s.many)) } else { any_of(&all, "or") }
    };
    for (t, ids) in &q.names {
        after.push(if *t == s.id { format!(" {}", if matches!(s.id, "orders" | "purchases" | "invoices" | "works") { any_of(&ids.iter().map(i64::to_string).collect::<Vec<_>>(), "or") } else { format!("called {}", called(t, ids)) }) }
            else { format!(" {} {}", s.kin.iter().find(|k| k.0 == *t).map_or("of", |k| k.1), called(t, ids)) });
    }
    if !q.like.is_empty() { after.push(format!(" {} “{}”", if s.id == "stops" { "because of" } else if s.id == "faults" { "called" } else { "about" }, q.like.iter().map(|w| w.1.as_str()).collect::<Vec<_>>().join(" "))) }
    if let Some((over, x, c)) = &q.over {
        let say = Say { currency: &q.currency, today: 0, units: HashMap::new() };
        let (word, x) = match (q.edge, *over) { (true, true) => ("of at least", x.ceil()), (true, false) => ("of at most", x.floor()), (false, true) => ("over", *x), (false, false) => ("under", *x) };
        let word = if matches!(*c, "late" | "age") { word.trim_start_matches("of ") } else { word };
        let what = match *c { "late" => " overdue", "age" => " old", "days" | "minutes" => "", c if MONEY.contains(&c) => "", c => c };
        let gap = if what.is_empty() || what.starts_with(' ') { "" } else { " " };
        if *c == "stock" { after.push(format!(" with {} {} in stock", word.trim_start_matches("of "), say.num(c, x))) } else { after.push(format!(" {word} {}{gap}{what}", say.num(c, x))) }
    }
    if let Some((t, _)) = &q.period {
        let verb = match column { Some("due") => " due", Some("paid") => " paid", Some("shipped") => " shipped", Some("finished") => " finished", Some("last") => " received", Some("day") if s.id == "deliveries" => " ordered", _ => "" };
        after.push(format!("{verb} {}", t.words));
    }
    let count = n.map_or(String::new(), |n| if n == 0 { "no ".into() } else { format!("{} ", commas(n as f64)) });
    format!("{count}{}{}{}", if before.is_empty() { String::new() } else { before.join(" ") + " " }, if n == Some(1) { s.one } else { s.many }, after.concat())
}
/// "7 pieces of Star tracker made in November 2026".
fn pieces(s: &Spec, q: &Query, n: &str, k: &str, known: &Known) -> Option<String> {
    let done = match (s.id, k) { ("made", "good") => ("pieces", " made"), ("made", "scrap") => ("pieces", " scrapped"), ("sold", "quantity") => ("pieces", if q.flags.contains(&("shipped", true)) { " shipped" } else if q.flags.contains(&("open", true)) { " still to ship" } else { " sold" }), _ => return None };
    let of = |things: bool| q.names.iter().filter(move |x| (x.0 == "products") == things).cloned().collect::<Vec<_>>();
    let plain = Query { names: of(true), ..Query::default() };
    let rest = Query { names: of(false), period: q.period.as_ref().map(|p| (p.0.clone(), Some(s.day))), ..Query::default() };
    let tail = |q: &Query| noun(s, q, None, known).replacen(s.many, "", 1);
    Some(format!("{n} {}{}{}{}.", done.0, tail(&plain), done.1, tail(&rest)))
}
fn any_of(all: &[String], and: &str) -> String {
    match all { [] => String::new(), [one] => one.clone(), [first @ .., last] => format!("{} {and} {last}", first.join(", ")) }
}
fn capital(text: &str) -> String { let mut c = text.chars(); c.next().map_or(String::new(), |f| f.to_uppercase().collect::<String>() + c.as_str()) }
/// Up to eight in full, or the first five and how many more.
fn few(all: &[String]) -> String { if all.len() > 8 { format!("{} and {} more", all[..5].join(", "), all.len() - 5) } else { any_of(all, "and") } }

fn label(k: &str) -> &'static str {
    match k { "stock" => " in stock", "coming" => " on order", "scrap" => " scrapped", "good" => " good", "left" => " still to go", "quantity" => " pieces", "bad" => " rejected", "late" => " late", "least" => " at least", "pack" => " in a pack", "open" => " open purchase orders", "paying" => " until paid", "orders" => " orders", "reorder" => " is the reorder level", _ => "" }
}

struct Answer { text: String, value: Option<f64>, list: Vec<Value>, columns: Vec<&'static str>, of: usize, find: String }

fn answer(s: &'static Spec, q: &Query, known: &Known, say_: &Say) -> Option<Answer> {
    let today = say_.today;
    let holds = |r: &Row, skip_flags: bool| {
        q.names.iter().all(|(t, ids)| if *t == s.id { ids.contains(&r.id) } else { r.link(t).any(|l| ids.contains(&l)) })
            && (skip_flags || q.flags.iter().all(|(f, yes)| r.is(f) == *yes))
            && q.period.as_ref().is_none_or(|(t, c)| {
                let c = c.or(q.date).unwrap_or(s.day);
                r.day(c).is_some_and(|d| (t.from..=t.to).contains(&d))
            })
            && (q.like.is_empty() || { let has = stems(r.text(if s.id == "decisions" { "title" } else { "reason" })); q.like.iter().all(|w| has.contains(&w.0)) })
            && q.over.is_none_or(|(over, x, c)| if over { r.num(c) > x } else { r.num(c) < x })
            // What was called off doesn't count, unless it is asked for.
            && (!r.is("cancelled") || q.flags.iter().any(|f| f.0 == "cancelled") || q.names.iter().any(|n| n.0 == s.id))
    };
    // A number that no record has.
    if let Some((t, ids)) = q.names.iter().find(|(t, ids)| !ids.iter().any(|id| known.get(t).is_some_and(|k| k.iter().any(|r| r.id == *id)))) {
        return Some(Answer { text: format!("There is no {} {}.", spec(t)?.one, any_of(&ids.iter().map(i64::to_string).collect::<Vec<_>>(), "or")), value: None, list: vec![], columns: vec![], of: 0, find: String::new() });
    }
    let mut rows: Vec<&Row> = known.get(s.id)?.iter().filter(|r| holds(r, false)).collect();
    let column = q.date.unwrap_or(s.day);
    if let Some(b) = q.best.as_ref().filter(|b| b.next) { let _ = b; if rows.iter().any(|r| r.day(column).is_some_and(|d| d >= today)) { rows.retain(|r| r.day(column).is_some_and(|d| d >= today)) } }
    // What nobody has entered isn't none, and it isn't zero either.
    let mut note = String::new();
    let shelf = matches!(s.id, "products" | "materials") && (q.pieces || matches!(q.measure, Some("stock" | "value")) || q.flags.iter().any(|f| matches!(f.0, "low" | "out" | "there")) || q.best.as_ref().is_some_and(|b| b.hint.iter().any(|h| *h == "stock")));
    let late = s.id == "orders" && q.flags.iter().any(|f| *f == ("late", true));
    if shelf || late {
        let gap = |r: &&Row| if late { r.is("open") && r.day("due").is_none() } else { r.is("untold") };
        let all: Vec<&Row> = known[s.id].iter().filter(|r| holds(r, true) && (!late || r.is("open"))).collect();
        let none = all.iter().filter(|r| gap(r)).count();
        rows.retain(|r| !gap(r));
        if none > 0 && none == all.len() {
            // How many kinds there are is known all the same, even if nobody has counted a single one of them.
            if !late && !q.pieces && q.names.is_empty() && q.best.is_none() && q.want == Some(Want::Count) && q.flags.is_empty() {
                return Some(Answer { text: format!("{} {}. Nobody has entered how many there are of {}.", commas(none as f64), if none == 1 { s.one } else { s.many }, if none == 1 { "it" } else { "each" }), value: Some(none as f64), list: vec![], columns: vec![], of: none, find: String::new() });
            }
            return Some(Answer { text: match (late, none) {
                (true, 1) => "The open order doesn’t say when it was promised, so I can’t tell whether it is late.".into(), (true, n) => format!("None of the {} open orders says when it was promised, so I can’t tell which are late.", commas(n as f64)),
                (_, 1) => format!("Nobody has entered how many {} there are.", all[0].name), (_, n) if q.names.is_empty() => format!("Nobody has entered any stock yet, for none of the {} {}.", commas(n as f64), s.many), _ => "Nobody has entered how many of these there are.".into() }, value: None, list: vec![], columns: vec![], of: 0, find: String::new() });
        }
        if none > 0 { note = if late { format!(" {} more {} when {} promised.", commas(none as f64), if none == 1 { "open order doesn’t say" } else { "open orders don’t say" }, if none == 1 { "it was" } else { "they were" }) } else { format!(" Nobody has entered the stock of {} {}.", commas(none as f64), if none == 1 { s.one.to_string() } else { format!("other {}", s.many) }) } }
    }
    if known[s.id].is_empty() || s.id == "customers" && q.flags.iter().any(|f| f.0 == "owes") && known["invoices"].is_empty() {
        let (many, more) = match s.id { "sold" => ("orders", ""), "customers" if !known["customers"].is_empty() => ("invoices", ", so I can’t say who owes you money"), "orders" | "invoices" | "products" | "materials" | "customers" | "suppliers" => (s.many, ""), "purchases" | "deliveries" | "offers" | "recipes" | "steps" if q.own => (s.many, ""), "deliveries" | "offers" | "recipes" | "steps" => return None, _ => ("", "") };
        if !many.is_empty() { return Some(Answer { text: format!("No {many} are in the records yet{more}."), value: None, list: vec![], columns: vec![], of: 0, find: String::new() }) }
    }
    let done = |text: String, value: Option<f64>, rows: &[&Row]| {
        let text = text + &note;
        let text = ["pieces", "minutes", "days", "order lines", "stops", "deliveries"].iter().fold(format!(" {text}"), |t, many| t.replace(&format!(" 1 {many}"), &format!(" 1 {}", many.strip_suffix("ies").map_or(many[..many.len() - 1].to_string(), |m| m.to_string() + "y")))).trim_start().to_string();
        let find = q.names.iter().filter(|n| n.1.len() == 1 && known.contains_key(n.0)).find_map(|n| known[n.0].iter().find(|r| r.id == n.1[0]).filter(|_| PEOPLE.contains(&n.0) || matches!(n.0, "products" | "materials" | "machines")).map(|r| r.name.clone())).unwrap_or_default();
        let named = !matches!(s.id, "sold" | "made" | "offers" | "recipes" | "deliveries" | "stops" | "works" | "faults" | "steps");
        let mut columns: Vec<&'static str> = s.show.iter().filter(|c| !(named && c.1 == ">customers" || named && c.1 == ">suppliers")).map(|c| c.0).collect();
        if named { columns.insert(0, "") }
        let list = rows.iter().take(50).map(|r| {
            let mut cells: Vec<Value> = s.show.iter().filter(|c| !(named && (c.1 == ">customers" || c.1 == ">suppliers"))).map(|c| say_.cell(r, c.1, known)).collect();
            if named { cells.insert(0, json!(r.name)) }
            json!(cells)
        }).collect();
        Some(Answer { text, value, list, columns, of: rows.len(), find })
    };
    let nothing = |rows: &[&Row]| done(capital(&noun(s, q, Some(0), known)) + ".", Some(0.0), rows);
    let unit = |r: &Row, k: &str| if s.id == "materials" { let u = say_.units.get(&r.id).map_or("pieces", String::as_str); if matches!(k, "stock" | "reorder" | "coming") { format!(" {u}") } else { String::new() } } else { String::new() };

    // One fact about a record: a phone number, a job, the reason of a stop.
    if !q.text.is_empty() && !matches!(s.id, "stops" | "faults") {
        if rows.is_empty() { return if q.flags.is_empty() { nothing(&rows) } else {
            let all: Vec<&Row> = known[s.id].iter().filter(|r| holds(r, true)).collect();
            done(all.iter().map(|r| format!("{} is {}.", r.name, r.text("state"))).collect::<Vec<_>>().join(" "), None, &all) } }
        if q.want.is_some() || q.best.is_some() { return None }
        if q.text == ["name"] { return done(rows.iter().take(8).map(|r| format!("{}. The contact is {}", r.name, r.text("contact"))).collect::<Vec<_>>().join(". ") + ".", None, &rows) }
        let facts: Vec<String> = rows.iter().take(8).map(|r| {
            let all: Vec<String> = q.text.iter().map(|k| if r.text(k).is_empty() { format!("no {} is written down", if *k == "stopped" { "reason" } else { k }) } else { r.text(k).to_string() }).collect();
            format!("{}: {}", r.name, all.join(", "))
        }).collect();
        return done(facts.join(". ") + ".", None, &rows);
    }
    let by_reason = matches!(s.id, "stops" | "faults") && (!q.text.is_empty() || q.asked == Some("reasons"));
    let asked = q.asked.filter(|a| *a != s.id && *a != "reasons");
    let measure = q.measure.filter(|m| has(s, m)).or(q.best.as_ref().and_then(|b| b.hint.iter().copied().find(|h| has(s, h))));
    let main = if q.pieces && !s.unit.is_empty() { s.unit } else { measure.unwrap_or(if s.sum.is_empty() { s.unit } else { s.sum }) };
    // Metres and pieces can't be added up.
    let same = |rows: &[&Row]| rows.windows(2).all(|r| r[0].text("unit") == r[1].text("unit"));
    let total = |rows: &[&Row], k: &str| rows.iter().map(|r| r.num(k)).sum::<f64>();

    if s.id == "deliveries" && matches!(main, "bad" | "quantity" | "left") && asked.is_some_and(|a| a != "materials") && !same(&rows) {
        if main != "bad" { return None }
        // How often instead of how many.
        rows.retain(|r| r.num("bad") > 0.0);
        let mut each: BTreeMap<i64, f64> = BTreeMap::new();
        for r in &rows { for l in r.link(asked?) { *each.entry(l).or_default() += 1.0 } }
        let top = each.values().copied().fold(0.0, f64::max);
        let names: Vec<String> = known[asked?].iter().filter(|r| top > 0.0 && each.get(&r.id) == Some(&top)).map(|r| r.name.clone()).collect();
        if names.is_empty() || q.best.as_ref().is_none_or(|b| !b.most) { return None }
        return done(format!("{}: something was rejected in {} deliveries.", few(&names), commas(top)), Some(top), &rows);
    }
    if s.id == "deliveries" && asked.is_none() && q.want.is_some() && matches!(main, "bad" | "quantity" | "left") && (q.pieces || measure.is_some()) && !same(&rows) {
        let mut each: BTreeMap<&str, (f64, &str)> = BTreeMap::new();
        for r in &rows { for l in r.link("materials") { if let Some(m) = known["materials"].iter().find(|m| m.id == l) { let e = each.entry(&m.name).or_insert((0.0, r.text("unit"))); e.0 += r.num(main) } } }
        let all: Vec<String> = each.iter().filter(|e| e.1.0 > 0.0).map(|(n, (x, u))| format!("{} {u} of {n}", commas(*x))).collect();
        return done(if all.is_empty() { format!("Nothing{} in {}.", label(main).replace(" pieces", ""), noun(s, q, Some(rows.len()), known)) } else { format!("{}{}.", few(&all), if main == "bad" { " rejected" } else { "" }) }, None, &rows);
    }

    // Records that nothing belongs to: customers without an order.
    if q.none {
        let table = asked?;
        let with: HashSet<i64> = rows.iter().flat_map(|r| r.link(table).collect::<Vec<_>>()).collect();
        let left: Vec<String> = known[table].iter().filter(|r| !with.contains(&r.id)).map(|r| r.name.clone()).collect();
        let t = spec(table)?;
        let plain = Query { period: q.period.clone(), flags: q.flags.clone(), date: q.date, names: q.names.clone(), ..Query::default() };
        let lacks = noun(s, &plain, None, known).replace("order lines", "sales");
        let head = format!("{} {} without {lacks}", commas(left.len() as f64), if left.len() == 1 { t.one } else { t.many });
        return done(if left.is_empty() { format!("No {} without {lacks}.", t.many) } else { format!("{head}: {}.", few(&left)) }, Some(left.len() as f64), &[]);
    }
    // Added up for each customer, product, machine or reason.
    if asked.is_some() || by_reason {
        let mut each: BTreeMap<String, Vec<&Row>> = BTreeMap::new();
        for r in &rows {
            if by_reason { each.entry(r.text("reason").into()).or_default().push(r); continue }
            let t = asked?;
            let mut seen = HashSet::new();
            for id in r.link(t) { if seen.insert(id) {
                let name = if matches!(t, "orders" | "purchases") { format!("{} {id}", capital(spec(t).unwrap().one)) } else { known[t].iter().find(|x| x.id == id).map(|x| x.name.clone()).unwrap_or_default() };
                if !name.is_empty() { each.entry(name).or_default().push(r) }
            } }
        }
        if let Some(t) = asked.filter(|t| q.best.as_ref().is_some_and(|b| !b.most && !b.date && b.hint.iter().all(|h| matches!(*h, "quantity" | "times"))) && q.names.is_empty() && !matches!(*t, "orders" | "purchases")) {
            for r in &known[t] { each.entry(r.name.clone()).or_default(); }
        }
        if let Some((over, n, of)) = q.having { each.retain(|_, r| { let c = match of { Some(t) => r.iter().flat_map(|r| r.link(t).collect::<Vec<_>>()).collect::<HashSet<_>>().len(), None => r.len() } as f64; if over { c > n } else { c < n } }) }
        let times = q.best.as_ref().is_some_and(|b| b.rows || b.hint == ["times"]) || q.group && q.want == Some(Want::Count) && !q.pieces || main.is_empty();
        let worth = |r: &[&Row]| if times { r.len() as f64 } else if q.want == Some(Want::Average) { total(r, main) / r.len().max(1) as f64 } else { total(r, main) };
        let told = |n: f64| if times { format!("{} {}", commas(n), if n == 1.0 { s.one } else { s.many }) } else { say_.num(main, n) + label(main) };
        let mut all: Vec<(&String, &Vec<&Row>, f64)> = each.iter().map(|(k, r)| (k, r, worth(r))).collect();
        if all.is_empty() { return nothing(&rows) }
        if let Some(b) = &q.best {
            if b.date {
                // Who came last.
                let find = |r: &[&Row]| r.iter().filter_map(|r| r.day(column)).fold(None, |a: Option<i64>, d| Some(a.map_or(d, |a| if b.most { a.max(d) } else { a.min(d) })));
                let best = all.iter().filter_map(|a| find(a.1).map(|d| (a.0, d))).fold(None, |a: Option<(Vec<&String>, i64)>, (k, d)| match a { None => Some((vec![k], d)), Some((mut v, x)) if x == d => { v.push(k); Some((v, x)) } Some((_, x)) if (d > x) == b.most => Some((vec![k], d)), a => a })?;
                let mine: Vec<&Row> = rows.iter().filter(|r| r.day(column) == Some(best.1)).copied().collect();
                return done(format!("{}, on {}.", few(&best.0.into_iter().cloned().collect::<Vec<_>>()), say(best.1, today)), None, &mine);
            }
            all.sort_by(|a, b_| if b.most { b_.2.total_cmp(&a.2) } else { a.2.total_cmp(&b_.2) }.then(a.0.cmp(b_.0)));
            let n = if b.n > 1 || b.many { b.n } else { 1 };
            let edge = all[n.min(all.len()) - 1].2;
            let top: Vec<_> = all.iter().take_while(|a| if b.most { a.2 >= edge } else { a.2 <= edge }).collect();
            let mine: Vec<&Row> = top.iter().flat_map(|a| a.1.iter().copied()).collect();
            // What was counted is said as well: money from orders isn't money from invoices.
            let full = |a: &(&String, &Vec<&Row>, f64)| if times { format!("{} with {}", a.0, noun(s, q, Some(a.1.len()), known)) } else { format!("{} with {} in {}", a.0, told(a.2), noun(s, q, Some(a.1.len()), known)) };
            return done(few(&top.iter().map(|a| if top.len() > 3 { format!("{} with {}", a.0, told(a.2)) } else { full(a) }).collect::<Vec<_>>()) + ".", Some(top[0].2), &mine);
        }
        let mine: Vec<&Row> = { let mut seen = HashSet::new(); all.iter().flat_map(|a| a.1.iter().copied()).filter(|r| seen.insert(r.id)).collect() };
        if q.group || q.want == Some(Want::Average) {
            all.sort_by(|a, b| b.2.total_cmp(&a.2).then(a.0.cmp(b.0)));
            return done(few(&all.iter().map(|a| format!("{} {}", a.0, told(a.2))).collect::<Vec<_>>()) + ".", None, &mine);
        }
        let kind = asked.and_then(spec);
        if q.want == Some(Want::Count) && !q.pieces {
            let n = all.len();
            return done(format!("{} {}: {}.", commas(n as f64), kind.map_or("reasons", |k| if n == 1 { k.one } else { k.many }), few(&all.iter().map(|a| a.0.clone()).collect::<Vec<_>>())), Some(n as f64), &mine);
        }
        if q.want.is_none() {
            let pieces = matches!(s.id, "recipes" | "sold" | "deliveries") && all.len() <= 8 && s.unit == "quantity" && !matches!(asked, Some("customers" | "suppliers")) && all.iter().all(|a| same(a.1));
            let price = s.id == "offers" && all.len() <= 8 && all.iter().all(|a| a.1.len() == 1);
            all.sort_by(|a, b| if s.id == "offers" { a.2.total_cmp(&b.2) } else { b.2.total_cmp(&a.2) }.then(a.0.cmp(b.0)));
            let text = few(&all.iter().map(|a| if pieces { format!("{} ({}{})", a.0, say_.num("quantity", total(a.1, "quantity")), Some(a.1[0].text("unit")).filter(|u| (1..=2).contains(&u.len())).map_or(String::new(), |u| format!(" {u}"))) } else if price { format!("{} for {} in {}", a.0, say_.num("price", a.1[0].num("price")), say_.num("days", a.1[0].num("days"))) } else { a.0.clone() }).collect::<Vec<_>>());
            return done(if all.len() > 8 { format!("{} {}: {text}.", all.len(), kind.map_or("reasons", |k| k.many)) } else { text + "." }, Some(all.len() as f64), &mine);
        }
    }
    if q.having.is_some() { return None }

    let title = |r: &Row| r.name.clone();
    if let Some(b) = &q.best {
        if rows.is_empty() { return nothing(&rows) }
        let key = |r: &&Row| if b.date { r.day(column).map(|d| d as f64) } else if main.is_empty() { None } else { Some(r.num(main)) };
        if !b.date && main.is_empty() || b.rows && !b.date { return None }
        let mut all: Vec<(&Row, f64)> = rows.iter().filter_map(|r| key(r).map(|k| (*r, k))).collect();
        if all.is_empty() { return None }
        all.sort_by(|x, y| if b.most { y.1.total_cmp(&x.1) } else { x.1.total_cmp(&y.1) }.then(if b.most { y.0.id.cmp(&x.0.id) } else { x.0.id.cmp(&y.0.id) }));
        let edge = all[b.n.min(all.len()) - 1].1;
        // Things that are equal go together. Of dates, the one that was written down last.
        let top: Vec<(&Row, f64)> = if b.date && b.n == 1 && s.id != "purchases" && s.id != "deliveries" && b.most { all.into_iter().take(1).collect() } else { all.into_iter().take_while(|a| if b.most { a.1 >= edge } else { a.1 <= edge }).collect() };
        let mine: Vec<&Row> = top.iter().map(|t| t.0).collect();
        let asks = measure.filter(|m| b.date && *m != main || b.date && q.measure.is_some()).unwrap_or(main);
        let text = few(&top.iter().map(|(r, k)| if b.date {
            let more = if !s.sum.is_empty() || q.measure.is_some() { let n = r.num(asks); if n != 0.0 { format!(", {}{}", say_.num(asks, n), label(asks)) } else { String::new() } } else { String::new() };
            format!("{} {}{more}", title(r), dated(column, *k as i64, today)) } else { format!("{}: {}{}{}", title(r), say_.num(main, *k), unit(r, main), if unit(r, main).is_empty() || main != "stock" { label(main) } else { " in stock" }) }).collect::<Vec<_>>());
        return done(text + ".", Some(top[0].1), &mine);
    }
    if q.when {
        rows.retain(|r| r.day(column).is_some());
        if rows.is_empty() { return nothing(&rows) }
        rows.sort_by_key(|r| if column == "due" { r.day(column) } else { r.day(column).map(|d| -d) });
        return done(few(&rows.iter().map(|r| format!("{} {}", title(r), dated(column, r.day(column).unwrap_or(0), today))).collect::<Vec<_>>()) + ".", None, &rows);
    }
    // Names in their order; what waits, the oldest first; everything else, the newest first.
    if s.id == "steps" { rows.sort_by_key(|r| (r.link("products").next(), r.num("place") as i64)) }
    else if s.kin.is_empty() { rows.sort_by(|a, b| a.name.cmp(&b.name)) }
    else if column == "due" || q.flags.iter().any(|f| matches!(f.0, "open" | "unpaid" | "overdue" | "late") && f.1) { rows.sort_by_key(|r| (r.day(if r.day("due").is_some() { "due" } else { column }), r.id)) }
    else { rows.sort_by_key(|r| (std::cmp::Reverse(r.day(column)), std::cmp::Reverse(r.id))) }

    let one = q.names.iter().any(|n| n.0 == s.id);
    if let Some(m) = q.measure.filter(|m| q.check && q.want.is_none() && one && has(s, m) && rows.len() == 1) {
        let n = rows[0].num(m);
        return done(format!("{} {}: {}{}{}.", if n > 0.0 { "Yes." } else { "No." }, title(rows[0]), say_.num(m, n), unit(rows[0], m), label(m)), Some(n), &rows);
    }
    if q.check && q.want.is_none() {
        if q.flags.is_empty() && q.measure.is_none() { return if rows.is_empty() { done(format!("No. {}.", capital(&noun(s, q, Some(0), known))), Some(0.0), &rows) } else { done(format!("Yes. {}.", capital(&noun(s, q, Some(rows.len()), known))), Some(rows.len() as f64), &rows) } }
        let all: Vec<&Row> = known[s.id].iter().filter(|r| holds(r, true)).collect();
        if (one || !q.names.is_empty()) && !all.is_empty() && !q.flags.is_empty() {
            let answer = if rows.len() == all.len() { "Yes.".to_string() } else if rows.is_empty() { "No.".into() } else { format!("{} of {}.", rows.len(), all.len()) };
            let shown: Vec<&Row> = if rows.is_empty() { all.clone() } else { rows.clone() };
            let state = |r: &Row| if r.text("state").is_empty() { format!("{}: {}", r.name, r.text("level")) } else { format!("{} is {}", r.name, r.text("state")) };
            return done(format!("{answer} {}.", few(&shown.iter().map(|r| state(r)).collect::<Vec<_>>())), Some(rows.len() as f64), &shown);
        }
        return if rows.is_empty() { done(format!("No. {}.", capital(&noun(s, q, Some(0), known))), Some(0.0), &rows) } else { done(format!("Yes. {}.", capital(&noun(s, q, Some(rows.len()), known))), Some(rows.len() as f64), &rows) };
    }
    if rows.is_empty() { return nothing(&rows) }
    // A number of one record, or of a few that are named.
    let asks = q.measure.or(if q.pieces && !s.unit.is_empty() { Some(s.unit) } else if q.want == Some(Want::Sum) && one && !s.sum.is_empty() { Some(s.sum) } else { None });
    let flat = matches!(s.id, "offers" | "recipes");
    let asks = asks.or(if flat { q.measure.or(Some(main)) } else { None });
    if flat && rows.len() > 8 { return None }
    if let Some(m) = asks.filter(|m| has(s, m) && (one || flat || s.kin.is_empty() && !q.names.is_empty()) && rows.len() <= 8) {
        let text = rows.iter().map(|r| format!("{}: {}{}{}", title(r), say_.num(m, r.num(m)), unit(r, m), label(m))).collect::<Vec<_>>().join(". ");
        return done(text + ".", Some(total(&rows, m)), &rows);
    }
    // The amount beside a number of orders. An order's total isn't what one of its products cost.
    let money = if MONEY.contains(&s.sum) && (s.id == "sold" || matches!(s.id, "orders" | "invoices" | "purchases") && !q.names.iter().any(|n| matches!(n.0, "products" | "materials"))) { format!(" Together {}.", say_.num(s.sum, total(&rows, s.sum))) } else { String::new() };
    match q.want {
        Some(Want::Count) if q.pieces || asks.is_some_and(|m| m == s.unit && !s.unit.is_empty() || matches!(m, "scrap" | "left" | "good" | "bad")) => {
            let m = asks.filter(|m| has(s, m)).unwrap_or(s.unit);
            if m.is_empty() { return None }
            let n = total(&rows, m);
            // "How many products do we have" may mean either, so both are said. Meters and pieces don't add up.
            if s.unit == "stock" && m == "stock" && q.own && !q.pieces && q.names.is_empty() {
                let head = capital(&noun(s, q, Some(rows.len()), known));
                return done(if s.id == "materials" { format!("{head}.") } else { format!("{head}, {} pieces in stock.", commas(n)) }, Some(rows.len() as f64), &rows);
            }
            if let Some(text) = pieces(s, q, &say_.num(m, n), m, known) { return done(text, Some(n), &rows) }
            let label = if label(m).is_empty() { " pieces" } else { label(m) };
            done(format!("{}{label} in {}.", say_.num(m, n), noun(s, q, Some(rows.len()), known)), Some(n), &rows)
        }
        Some(Want::Count) => {
            done(format!("{}.{money}", capital(&noun(s, q, Some(rows.len()), known))), Some(rows.len() as f64), &rows)
        }
        Some(w @ (Want::Sum | Want::Average)) => {
            if main.is_empty() || matches!(main, "price" | "cost") && w == Want::Sum && rows.len() > 1 { return None }
            let n = total(&rows, main);
            if let Some(text) = pieces(s, q, &say_.num(main, n), main, known).filter(|_| w == Want::Sum) { return done(text, Some(n), &rows) }
            let (n, words) = if w == Want::Average { (n / rows.len() as f64, " on average") } else { (n, "") };
            done(format!("{}{}{words} in {}.", say_.num(main, n), label(main), noun(s, q, Some(rows.len()), known)), Some(n), &rows)
        }
        None if one && rows.len() == 1 => {
            let r = rows[0];
            let known_as = if r.text("level").is_empty() { r.text("state") } else { r.text("level") };
            let facts: Vec<String> = s.show.iter().filter(|c| !c.1.starts_with('>') && !matches!(c.1, "state" | "kind" | "stock" | "reorder")).filter_map(|c| { let v = say_.cell(r, c.1, known); let v = v.as_str()?.to_string(); if v.is_empty() { None } else { Some(format!("{} {v}", c.0.to_lowercase())) } }).collect();
            done(format!("{}: {}.", r.name, std::iter::once(known_as.to_string()).filter(|t| !t.is_empty()).chain(facts).collect::<Vec<_>>().join(", ")), None, &rows)
        }
        None => {
            if let Some(m) = q.measure.filter(|m| has(s, m) && (!s.kin.is_empty() || *m == "value")) {
                let n = total(&rows, m);
                if let Some(text) = pieces(s, q, &say_.num(m, n), m, known) { return done(text, Some(n), &rows) }
                return done(format!("{}{} in {}.", say_.num(m, n), label(m), noun(s, q, Some(rows.len()), known)), Some(n), &rows);
            }
            // Who owes the most stands first, and the sum is said.
            let debts = rows.len() > 1 && q.flags.iter().any(|f| f.0 == "owes" && f.1);
            let mut rows = rows;
            if debts { rows.sort_by(|a, b| b.num("owes").total_cmp(&a.num("owes"))) }
            // The same fault again and again is said once, with how often.
            let mut names: Vec<String> = vec![];
            for t in rows.iter().map(|r| title(r)) { if s.id != "faults" || !names.contains(&t) { names.push(t) } }
            if s.id == "faults" { for t in &mut names { let n = rows.iter().filter(|r| title(r) == *t).count(); if n > 1 { t.push_str(&format!(", {n} times")) } } }
            let mut head = noun(s, q, Some(rows.len()), known);
            if debts { head.push_str(&format!(", {} in all", say_.num("owes", total(&rows, "owes")))) }
            // Five names out of ninety say little. How many and how much says more, and the list stands beneath.
            if rows.len() > 8 && !money.is_empty() { return done(format!("{}.{money}", capital(&head)), Some(rows.len() as f64), &rows) }
            // A list of sales without what it comes to leaves the adding up to whoever reads it.
            let comes = if rows.len() == 1 { money.replacen(" Together", " Worth", 1) } else { money.clone() };
            done(format!("{}: {}.{comes}", capital(&head), few(&names)), Some(rows.len() as f64), &rows)
        }
    }
}

fn dated(column: &str, day: i64, today: i64) -> String {
    let verb = match column { "due" if day < today => "was due", "due" => "is due", "paid" => "was paid", "shipped" => "was shipped", "finished" => "was finished", "last" => "came", "since" => "since", "check" => "is to be checked", _ => "" };
    let day = if day == today { "today".into() } else { say(day, today) };
    if verb.is_empty() { format!("on {day}").replace("on today", "today") } else if verb == "since" { format!("since {day}") } else { format!("{verb} on {day}").replace("on today", "today") }
}

/// How many letters have to change to get from one word to the other, two that changed places counted once.
pub(crate) fn apart(a: &str, b: &str) -> usize {
    let (a, b): (Vec<char>, Vec<char>) = (a.chars().collect(), b.chars().collect());
    let mut d = vec![vec![0usize; b.len() + 1]; a.len() + 1];
    for (i, row) in d.iter_mut().enumerate() { row[0] = i }
    for (j, x) in d[0].iter_mut().enumerate() { *x = j }
    for i in 1..=a.len() { for j in 1..=b.len() {
        d[i][j] = (d[i - 1][j] + 1).min(d[i][j - 1] + 1).min(d[i - 1][j - 1] + usize::from(a[i - 1] != b[j - 1]));
        if i > 1 && j > 1 && a[i - 1] == b[j - 2] && a[i - 2] == b[j - 1] { d[i][j] = d[i][j].min(d[i - 2][j - 2] + 1) }
    } }
    d[a.len()][b.len()]
}

/// The records as they are read once, for as many questions as come.
struct Held { now: i64, known: Known, names: Vec<Name>, reasons: HashMap<&'static str, HashSet<String>> }

fn hold(given: &Value, now: i64) -> Held {
    let known = load(given, now.div_euclid(1440), now);
    let reasons: HashMap<&'static str, HashSet<String>> = [("stops", "reason"), ("faults", "reason"), ("decisions", "title")].into_iter().map(|(t, k)| (t, known[t].iter().flat_map(|r| stems(r.text(k))).filter(|w| w.len() > 2).collect())).collect();
    Held { now, names: names(&known), known, reasons }
}

pub fn run(given: &Value) -> Result<Value, String> {
    one(given, given, &hold(given, given["now"].as_str().and_then(minutes).ok_or("The time is missing.")?))
}

/// The first line holds the records, and each line after it a question and the time. So a question costs what it takes to answer it, and
/// not what it takes to read a company again. It ends when whoever started it goes.
pub fn stay() -> Result<Value, String> {
    let mut lines = std::io::stdin().lines();
    let mut next = || lines.next().map(|l| l.map_err(|e| e.to_string()).and_then(|l| serde_json::from_str::<Value>(&l).map_err(|e| format!("The request can't be read: {e}"))));
    let given = next().ok_or("The records are missing.")??;
    let mut held = hold(&given, given["now"].as_str().and_then(minutes).ok_or("The time is missing.")?);
    while let Some(asked) = next() {
        let said = asked.and_then(|asked| {
            let now = asked["now"].as_str().and_then(minutes).ok_or("The time is missing.")?;
            if now != held.now { held = hold(&given, now) } // How long a machine has been still depends on the minute.
            one(&given, &asked, &held)
        });
        let mut out = std::io::stdout().lock();
        writeln!(out, "{}", said.unwrap_or_else(|why| json!({"error": why}))).and_then(|_| out.flush()).map_err(|e| e.to_string())?;
    }
    Ok(json!({"answers": [], "missed": []}))
}

fn one(given: &Value, asked: &Value, held: &Held) -> Result<Value, String> {
    let mut whole = reading(given, asked, held)?;
    // "Who owes us, and how much of it is overdue?" asks for two things. Read as one, only the narrower is said.
    let lower = asked["question"].as_str().unwrap_or("").to_lowercase();
    if let Some(at) = [" and how much of ", " and how many of "].iter().find_map(|p| lower.find(p)) {
        let mut wider = asked.clone();
        wider["question"] = json!(lower[..at].trim_end_matches(','));
        let wider = reading(given, &wider, held)?;
        if let (Some(all), Some(part)) = (wider["answers"][0]["text"].as_str(), whole["answers"][0]["text"].as_str()) {
            if all != part { whole["answers"][0]["text"] = json!(format!("{all} {part}")) }
        }
    }
    Ok(whole)
}

fn reading(given: &Value, asked: &Value, held: &Held) -> Result<Value, String> {
    let question = asked["question"].as_str().filter(|q| q.chars().count() <= 1000).ok_or("Ask a question of at most 1,000 characters.")?;
    let Held { now, known, names, reasons } = held;
    let today = now.div_euclid(1440);
    let say_ = Say { currency: given["currency"].as_str().unwrap_or("USD"), today, units: list(given, "materials").iter().map(|m| (int(m, "id"), words(m, "unit"))).collect() };
    // "In the last week" are seven days, "last week" is the week before this one.
    let mut asked = question.to_lowercase();
    for (words, n) in [("week", 7), ("month", 30), ("quarter", 90), ("year", 365)] { for lead in ["in the last", "over the last", "during the last", "within the last", "in the past", "over the past", "during the past", "the past", "past"] { asked = asked.replace(&format!("{lead} {words}"), &format!("in the last {n} days")) } }
    // Words around a question, or another way to say the same. Whole words only.
    asked = format!(" {} ", asked.split_whitespace().map(|x| x.trim_end_matches(['?', '!', '.', ';', ':'])).filter(|x| !x.is_empty()).collect::<Vec<_>>().join(" "));
    // Somebody's number, with nothing after it, is the one to call.
    for s in ["'s number ", "’s number "] { if asked.ends_with(s) { asked = asked.replace(s, "'s phone number ") } }
    for (from, to) in [(" ytd", " this year"), (" mtd", " this month"), (" unsold ", " never sold "), (" in terms of ", " by "), (" based on ", " by "), (" grand total ", " total "), (" placed any ", " any "), (" every single ", " every "), (" shut down ", " stopped "), (" related to ", " of "), (" associated with ", " of "), (" belongs to ", " of "), (" belong to ", " of "), (" from cheapest to most expensive", " "), (" sorted by price", " "), (" getting here ", " arriving "), (" get here ", " arrive "), (" be here ", " arrive ")] { asked = asked.replace(from, to) }
    // What we placed is a purchase, and what was brought in arrived. What is being made isn't made yet.
    for (from, to) in [(" orders we placed ", " purchase orders placed "), (" order we placed ", " purchase order placed "), (" orders did we place ", " purchase orders placed "), (" orders have we placed ", " purchase orders placed "), (" was brought in ", " arrived "), (" were brought in ", " arrived "), (" got brought in ", " arrived "),
        (" being manufactured ", " being made "), (" being assembled ", " being made "), (" customer revenue ", " revenue by customer "), (" customer sales ", " sales by customer "), (" product sales ", " sales by product "), (" customer payment amount ", " total payments "), (" payment amount ", " total payments "), (" amount of payments ", " total payments "), (" customer payments ", " payments "),
        (" received more than ", " has more than "), (" received at least ", " has at least "), (" a breakdown of ", " "), (" the breakdown of ", " "), (" breakdown by ", " by "), (" breakdown of ", " "), (" wanna know ", " tell me "), (" wanna ", " want to "), (" gimme ", " give me ")] { asked = asked.replace(from, to) }
    if [" revenue by ", " sales by "].iter().any(|a| asked.contains(a)) { asked = asked.replace(" breakdown ", " ") }
    if asked.contains(" worth ") { asked = asked.replace(" how much is ", " what is ").replace(" how much are ", " what is ") }
    if !asked.contains(" most ") { for (from, to) in [(" what have we spent ", " how much have we spent "), (" what did we spend ", " how much did we spend "), (" what do we spend ", " how much do we spend ")] { asked = asked.replace(from, to) } }
    // "Typically" asks for an average only beside a number.
    if ![" how ", " average ", " amount ", " value ", " total ", " number "].iter().any(|a| asked.contains(a)) { asked = asked.replace(" typically ", " usually ") }
    // "Two or more" is at least two.
    for (after, before) in [(" or more ", "at least"), (" or fewer ", "at most"), (" or less ", "at most")] { if let Some(at) = asked.find(after) { if let Some(word) = asked[..at].rfind(' ') { if number(&split(&asked[word..at])).is_some() { asked = format!("{} {before}{} {}", &asked[..word], &asked[word..at], &asked[at + after.len()..]) } } } }
    // "Parts that were rejected" are rejected parts.
    for that in [" that ", " which "] { for be in ["were", "was", "are", "is", "have been", "has been"] { if asked.find(&format!("{that}{be} ")).is_some_and(|at| at > 0 && !asked[..at].trim_end().ends_with(',')) { asked = asked.replace(&format!("{that}{be} "), &format!(" {be} ")) } } }
    for m in MONTHS { asked = asked.replace(&format!("{m} of 20"), &format!("{m} 20")) }
    if [" arrive", " come", " due", " deliver"].iter().any(|a| asked.contains(a)) { asked = asked.replace(" when will ", " when does ") }
    if let Some(at) = asked.find(" onwards").or_else(|| asked.find(" onward")) { if let Some(from) = asked[..at].rfind(" from ") { asked = format!("{} since {}{}", &asked[..from], &asked[from + 6..at], asked[at..].trim_start_matches(" onwards").trim_start_matches(" onward")) } }
    let mut w = split(&asked);
    // "Did it arrive" is about what has arrived.
    if w.iter().any(|x| x.raw == "did") { for x in &mut w { if let "arrive" | "receive" | "deliver" = x.raw.as_str() { x.raw = x.raw.trim_end_matches('e').to_string() + "ed" } } }
    // "Can you tell me" asks nothing by itself, before the question or after it.
    'more: loop {
        for start in LEADS.split('|') {
            let p = phrase(start);
            if !p.is_empty() && w.len() > p.len() && starts(&w, &p) && !(start == "need" && w[1].raw == "to") { w.drain(..p.len()); continue 'more }
        }
        for end in TAILS.split('|') {
            let p = phrase(end);
            if !p.is_empty() && w.len() > p.len() + 1 && starts(&w[w.len() - p.len()..], &p) {
                w.truncate(w.len() - p.len());
                if end.ends_with("why") && !w.iter().any(|x| x.raw == "why") { w.insert(0, Word { raw: "why".into(), stem: form("why"), money: false, sign: false }) }
                continue 'more
            }
        }
        break;
    }
    if w.is_empty() { return Ok(json!({"answers": [], "missed": []})) }
    // What we owe others isn't in the records. It may not be mixed up with what others owe us.
    if w.windows(2).any(|p| p[0].raw == "we" && p[1].raw == "owe") { return Ok(json!({"answers": [], "missed": ["owe"]})) }
    // "Ship order 47" asks for a change. That isn't a question, and no answer may look as if it was done.
    if w.len() > 1 && (DOING.split(' ').any(|d| d == w[0].raw) || w[0].raw == "stop" && !matches!(form(&w[1].raw).as_str(), "reason" | "time" | "history" | "list")) {
        return Ok(json!({"answers": [], "missed": [w[0].raw]}));
    }
    // The words that mean something here are the same for each question.
    static WORDS: OnceLock<(Vec<Lexicon>, HashSet<String>)> = OnceLock::new();
    let (lexicons, common) = WORDS.get_or_init(|| {
        let lexicons: Vec<Lexicon> = SPECS.iter().map(Lexicon::new).collect();
        let mut common: HashSet<String> = FILLER.split_whitespace().map(form).chain(BEST.iter().flat_map(|b| stems(&b.0.replace('|', " ")))).collect();
        for l in &lexicons { common.extend(l.phrases.iter().flat_map(|p| p.0.iter().cloned()).chain(l.topic.iter().flatten().cloned())) }
        (lexicons, common)
    });

    let given_now = ["now", "currently", "at the moment", "right now"].iter().any(|n| question.to_lowercase().contains(n));
    let mut found: Vec<(usize, Answer, &'static Spec)> = vec![];
    let mut missed: Option<Vec<usize>> = None;
    let mut read_as = vec![];
    for turn in 0..2 {
        for (s, lex) in SPECS.iter().zip(lexicons) {
            match read(s, &w, lex, names, common, reasons, today, given_now) {
                Ok(mut q) => if let Some(a) = { q.currency = say_.currency.into(); answer(s, &q, known, &say_) } { found.push((q.cost, a, s)) },
                Err(m) => if missed.as_ref().is_none_or(|x| x.is_empty() || !m.is_empty() && m.len() < x.len()) { missed = Some(m) },
            }
        }
        if !found.is_empty() || turn == 1 { break }
        // A word that means nothing may be one that was typed wrong.
        let Some(m) = missed.clone().filter(|m| !m.is_empty() && m.len() <= 2) else { break };
        let vocabulary: HashSet<&String> = common.iter().chain(names.iter().flat_map(|n| &n.stems)).filter(|v| v.chars().count() >= 4 && v.chars().all(char::is_alphabetic)).collect();
        for i in m {
            let long = w[i].raw.chars().count();
            let may = if long >= 10 { 2 } else if long >= 5 { 1 } else { 0 };
            let mut near: Vec<(usize, &String)> = vocabulary.iter().map(|v| (apart(&w[i].stem, v), *v)).filter(|(d, v)| *d > 0 && *d <= may && v.chars().next() == w[i].stem.chars().next()).collect();
            near.sort();
            if vocabulary.contains(&w[i].stem) { continue }
            if near.is_empty() || near.len() > 1 && near[0].0 == near[1].0 { return Ok(json!({"answers": [], "missed": [w[i].raw]})) }
            // What is shown is a whole word, not the stem that was compared.
            let texts = SPECS.iter().flat_map(|s| std::iter::once(s.topic).chain(s.phrases.iter().map(|p| p.0))).chain(BEST.iter().map(|b| b.0)).chain([FILLER]);
            let known_as = |text: &str| text.split(|c: char| !c.is_alphabetic()).find(|p| form(&p.to_lowercase()) == *near[0].1).map(str::to_string);
            let whole = texts.into_iter().find_map(known_as).or_else(|| known.values().flatten().find_map(|r| known_as(&r.name))).unwrap_or_else(|| near[0].1.clone());
            read_as.push(json!([w[i].raw, whole]));
            w[i].stem = near[0].1.clone();
            w[i].raw = near[0].1.clone();
        }
    }
    found.sort_by_key(|f| f.0);
    let least = found.first().map_or(0, |f| f.0);
    found.retain(|f| f.0 == least);
    // What isn't there says little beside what is.
    if found.iter().any(|f| f.1.of > 0) { found.retain(|f| f.1.of > 0) }
    let mut answers: Vec<Value> = vec![];
    let mut said = HashSet::new();
    for (_, a, s) in &found {
        if a.value.is_some_and(|v| !said.insert(format!("{v:.2}"))) || !said.insert(a.text.clone()) { continue }
        answers.push(json!({"text": a.text, "value": a.value, "columns": a.columns.iter().enumerate().map(|(i, c)| match (*c, i) { ("", 0) => capital(s.one), ("", _) => "State".into(), (c, _) => c.to_string() }).collect::<Vec<_>>(), "rows": a.list, "of": a.of, "window": s.window, "kind": s.id, "find": a.find}));
    }
    let missed: Vec<&str> = if answers.is_empty() { missed.unwrap_or_default().iter().map(|i| w[*i].raw.as_str()).collect() } else { vec![] };
    answers.truncate(2);
    Ok(json!({"answers": answers, "missed": missed, "read": read_as}))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn company() -> Value {
        json!({"now": "2026-12-23T03:00", "currency": "USD",
            "customers": [{"id": 1, "name": "Kestrel Drones", "contact": "Nina Falk", "email": "nina@kestrel.example", "phone": "555 0100"}, {"id": 2, "name": "Polar Ground Stations", "contact": "Ivo Lind", "email": "ivo@polar.example", "phone": "555 0101"}],
            "products": [{"id": 1, "sku": "ST-100", "name": "Star tracker", "price": 1200000, "stock": 4, "reorder": 2}, {"id": 2, "sku": "SS-20", "name": "Sun sensor", "price": 80000, "stock": 0, "reorder": 5}],
            "orders": [{"id": 7, "customer": 1, "day": "2026-12-21", "status": "open", "shipped": null}, {"id": 8, "customer": 2, "day": "2026-11-30", "status": "shipped", "shipped": "2026-12-04"}, {"id": 9, "customer": 2, "day": "2026-12-18", "status": "cancelled", "shipped": null}],
            "lines": [{"id": 1, "sale": 7, "product": 1, "quantity": 2, "price": 1200000}, {"id": 2, "sale": 8, "product": 2, "quantity": 10, "price": 80000}, {"id": 3, "sale": 9, "product": 2, "quantity": 99, "price": 80000}],
            "invoices": [{"id": 3, "sale": 8, "day": "2026-12-04", "due": "2027-01-03", "tax": 0, "total": 800000, "paid": null}],
            "machines": [], "jobs": [], "stops": [], "made": [], "suppliers": [], "materials": [], "offers": [], "recipes": [], "purchases": [], "purchase_lines": [], "receipts": [], "decisions": [], "faults": [], "steps": []})
    }
    #[test]
    fn a_number_may_come_first_and_two_things_may_be_asked_at_once() {
        assert_eq!(said("our two biggest customers"), said("top 2 customers"));
        let (all, both) = (said("Who owes us money?"), said("Who owes us money, and how much of it is overdue?"));
        assert!(both[0].starts_with(&all[0]) && both[0][all[0].len()..].contains("overdue"), "{all:?} {both:?}");
    }
    #[test]
    fn another_firm_with_the_same_first_word_is_not_answered_for() {
        assert!(!said("who is the contact at Polar?").is_empty());
        assert_eq!(said("what is Polar's number?"), said("what is the phone number of Polar?"));
        assert!(said("who is the contact at Polar Systems?").is_empty(), "{:?}", said("who is the contact at Polar Systems?"));
    }
    fn said(question: &str) -> Vec<String> {
        let mut c = company();
        c["question"] = json!(question);
        run(&c).unwrap()["answers"].as_array().unwrap().iter().map(|a| a["text"].as_str().unwrap().to_string()).collect()
    }

    #[test]
    fn each_turn_of_phrase_for_time_means_the_right_days() {
        let today = base::days("2026-12-23").unwrap();  // A Wednesday.
        for (text, from, to) in [
            ("today", "2026-12-23", "2026-12-23"), ("yesterday", "2026-12-22", "2026-12-22"), ("this week", "2026-12-21", "2026-12-27"), ("last week", "2026-12-14", "2026-12-20"), ("next week", "2026-12-28", "2027-01-03"),
            ("in the last 7 days", "2026-12-17", "2026-12-23"), ("this month", "2026-12-01", "2026-12-31"), ("last month", "2026-11-01", "2026-11-30"), ("next month", "2027-01-01", "2027-01-31"), ("this quarter", "2026-10-01", "2026-12-31"), ("last quarter", "2026-07-01", "2026-09-30"),
            ("last year", "2025-01-01", "2025-12-31"), ("in november", "2026-11-01", "2026-11-30"), ("in march 2024", "2024-03-01", "2024-03-31"), ("february 2024", "2024-02-01", "2024-02-29"), ("on december 11", "2026-12-11", "2026-12-11"), ("11 dec 2025", "2025-12-11", "2025-12-11"), ("2026-12-01", "2026-12-01", "2026-12-01"),
            ("on monday", "2026-12-21", "2026-12-21"), ("on wednesday", "2026-12-23", "2026-12-23"), ("on friday", "2026-12-18", "2026-12-18"), ("last wednesday", "2026-12-16", "2026-12-16"), ("last monday", "2026-12-21", "2026-12-21"), ("next wednesday", "2026-12-30", "2026-12-30"), ("next friday", "2026-12-25", "2026-12-25"), ("this sunday", "2026-12-27", "2026-12-27"),
            ("from december 1 to december 5", "2026-12-01", "2026-12-05"), ("in the last 3 months", "2026-09-24", "2026-12-23"),
        ] {
            let words = split(text);
            let (s, used) = span(&words, today).unwrap_or_else(|| panic!("{text}"));
            assert_eq!((s.from, s.to, used), (base::days(from).unwrap(), base::days(to).unwrap(), words.len()), "{text}");
        }
        // Each day of some years comes back from its own words, and "on" a weekday is never more than six days ago.
        for day in today..today + 1500 {
            let (s, _) = span(&split(&format!("on {}", say(day - 1, day))), day).unwrap();
            assert_eq!((s.from, s.to), (day - 1, day - 1));
            for name in WEEK {
                let (s, _) = span(&split(&format!("on {name}")), day).unwrap();
                let ahead = s.ahead.unwrap().0;
                assert!((day - 6..=day).contains(&s.from) && (day..=day + 6).contains(&ahead) && (ahead - s.from) % 7 == 0);
            }
        }
    }

    #[test]
    fn what_was_called_off_does_not_count_and_dates_ahead_are_named_rightly() {
        assert_eq!(said("how many orders"), ["2 orders. Together $32,000."]);
        assert_eq!(said("orders of Polar Ground Stations"), ["1 order of Polar Ground Stations: Order 8 for Polar Ground Stations. Worth $8,000."]);
        assert_eq!(said("invoices due in january"), ["1 unpaid invoice due in January 2027: Invoice 3 to Polar Ground Stations. Worth $8,000."]);
        assert!(said("invoices due in january 2026")[0].starts_with("No "));
        assert_eq!(said("cancelled orders").len(), 1);
    }

    #[test]
    fn a_word_that_means_nothing_here_is_never_passed_over() {
        for question in ["how many purple orders", "orders of Kestrel Boats in Norway", "unpaid invoices from the moon", "who signed order 7", "order 7 and the weather", "average height of our customers", "ship order 7", "delete invoice 3"] {
            assert!(said(question).is_empty(), "{question}: {:?}", said(question));
        }
        assert_eq!(said("kestrl drones email"), said("kestrel drones email"));
    }

    #[test]
    fn no_question_can_break_it() {
        let words: Vec<&str> = SPECS.iter().flat_map(|s| s.topic.split(['|', ' ']).chain(s.phrases.iter().flat_map(|p| p.0.split(['|', ' '])))).chain(FILLER.split(' ')).chain(BEST.iter().flat_map(|b| b.0.split(['|', ' '])))
            .chain(["kestrel", "drones", "star", "tracker", "7", "#8", "$5", "2026", "december", "31", "0", "99999999999999999999", "-1", "1e400", "nan", "and", "or", "not", "without", "last", "next", "between", "since", "over", "more", "than", "é", "数", "?", "'s", "friday", "week"]).collect();
        let mut seed = 7u64;
        let mut next = |n: usize| { seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); (seed >> 33) as usize % n };
        let mut c = company();
        for _ in 0..20_000 {
            let question = (0..1 + next(9)).map(|_| words[next(words.len())]).collect::<Vec<_>>().join(" ");
            c["question"] = json!(question);
            let first = run(&c).unwrap_or_else(|e| panic!("{question}: {e}"));
            assert!(first["answers"].as_array().is_some_and(|a| a.len() <= 2), "{question}");
        }
    }
}
