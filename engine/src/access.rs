//! Who has to say yes before somebody gets into a system. The whole input space is small, so the tests go through every case of it.

use serde_json::{json, Value};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Status { Active, Joining, Left }
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Level { Everyday, Sensitive, Admin }
#[derive(Clone, Copy, Debug)]
struct Case {
    status: Status,
    level: Level,
    usual: bool, // Their work normally has it.
    has: bool,
    own: bool, // The one who would say yes is the one who would get it.
    why: bool, // A reason was given.
}
#[derive(PartialEq, Eq, Debug)]
enum Verdict { Left, Has, NeedsReason, NeedsAnother, NeedsYes }

impl Case {
    /// Beyond the everyday: not what their work has, or a system that holds money, pay or the keys to the others.
    fn extra(&self) -> bool { !self.usual || self.level != Level::Everyday }
}

/// Nothing is ever given without a yes, so no verdict means "done".
fn decide(c: Case) -> Verdict {
    if c.status == Status::Left { Verdict::Left }
    else if c.has { Verdict::Has }
    else if (!c.usual || c.level == Level::Admin) && !c.why { Verdict::NeedsReason }
    else if c.own && c.extra() { Verdict::NeedsAnother }
    else { Verdict::NeedsYes }
}

pub fn run(v: &Value) -> Result<Value, String> {
    let flag = |k: &str| v[k].as_bool().ok_or(format!("{k} is missing."));
    let status = match v["status"].as_str() { Some("active") => Status::Active, Some("joining") => Status::Joining, Some("left") => Status::Left, _ => return Err("Which status?".into()) };
    let level = match v["level"].as_str() { Some("everyday") => Level::Everyday, Some("sensitive") => Level::Sensitive, Some("admin") => Level::Admin, _ => return Err("Which level?".into()) };
    let verdict = match decide(Case { status, level, usual: flag("usual")?, has: flag("has")?, own: flag("own")?, why: flag("why")? }) {
        Verdict::Left => "left", Verdict::Has => "has", Verdict::NeedsReason => "reason", Verdict::NeedsAnother => "another", Verdict::NeedsYes => "yes",
    };
    Ok(json!({"verdict": verdict}))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn every() -> Vec<Case> {
        let both = [false, true];
        let mut all = vec![];
        for status in [Status::Active, Status::Joining, Status::Left] { for level in [Level::Everyday, Level::Sensitive, Level::Admin] {
            for usual in both { for has in both { for own in both { for why in both { all.push(Case { status, level, usual, has, own, why }) } } } }
        } }
        all
    }

    #[test]
    fn every_case_keeps_the_rules() {
        assert_eq!(every().len(), 144);
        for c in every() {
            let v = decide(c);
            let open = matches!(v, Verdict::NeedsYes);
            assert!(!(open && c.status == Status::Left), "somebody who left gets nothing: {c:?}");
            assert!(!(open && c.own && c.extra()), "nobody says yes to their own extra access: {c:?}");
            assert!(!(open && !c.usual && !c.why), "what isn't usual needs a reason: {c:?}");
            assert!(!(open && c.level == Level::Admin && !c.why), "admin rights always need a reason: {c:?}");
            assert!(!(open && c.has), "{c:?}");
        }
    }
}
