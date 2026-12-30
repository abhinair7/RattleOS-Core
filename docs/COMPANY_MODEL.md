# Company model preview

Open Start → Models → Company model in the sample company. Try a fictional handoff and approve the test. “Review stock” predicts “before” because two lines use that continuation. Change one to “Review stock after booking” and test again. With the default minimum of two the prediction disappears. The source lines are still available for review.

The desktop sends explicitly submitted text and optional Start menu app IDs to the local Rust engine over the authenticated desktop API. The model does not read inboxes, keys, prompts, company tables or background windows. It has no tools or network access. Work in one company per tab. Refresh to discard the session before handing the device to anyone else. Turning off app learning clears visits. Forget clears visits, examples, query and settings. No trained company weights are packaged.

## Change the model

Edit [company.rs](../engine/src/company.rs) and [the view](../launcher/page/company_model.js). Run `cargo test --manifest-path engine/Cargo.toml company::` and rebuild the engine before testing the desktop. The command `rattleos-engine company` reads JSON on stdin with approved and query strings, an events array of app IDs, depth 1–5 and support 2–10. It returns next, word, sources, seen, hits and baseline. Sources are one-based line numbers and cosine similarities of normalized sparse word counts. Scores are similarities, never probabilities. Synonyms without shared tokens can miss.

The variable-order language model counts continuations, backs off to shorter suffixes and abstains on insufficient support or unresolved ties. A line boundary cannot become a suggested word. App choices use the same algorithm over the last 160 direct Start menu and desktop icon selections. Each prefix predicts the following app before seeing it. The baseline chooses the most frequent past app, breaking ties by lexicographically last app ID. Reported hits cover only steps the sequence model predicted. Tuning replays the same history, so these are exploratory counts, not independent validation. No result grants permissions or executes a workflow.

This is a small statistical model. It has no pretrained transformer, dense encoder or tabular foundation model. Treat drafts as suggestions. A future company-wide deployment needs independent tenant identities, an approved dataset, retention controls and an untouched evaluation period.
