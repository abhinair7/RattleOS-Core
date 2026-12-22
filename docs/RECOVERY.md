# Recovery and reconciliation

Use one durable journal per tenant and one supervisor at a time. Hold exclusive ownership while calling Journal.recover. Prevent concurrent dispatch, fence the former worker and restore a monotone boot epoch from independently protected storage. Terminate the old policy process. Never reuse its grants, outstanding IPC IDs or in-memory pages.

| Last durable event | Recovery behavior |
|---|---|
| Reserved, no intent | Cancel the reservation and release its hold. |
| Released model request | Preserve the full hold as unknown. Reconcile the provider receipt before charging once. |
| Released tool call | Record unknown and withhold output. Never automatically retry an effect. |
| Partial upload or fetch | Keep the prior committed image when the process survives. Discard unauthenticated staging. |
| Lost process | Volatile mappings are unavailable. Only independently retained authenticated checkpoints can support resumption. |
| Pending resource creation | Inspect the exact provider ID and generation. Retain cost and capacity claims until authoritative closure. |
| Missing key counter history | Disable the key. Provision fresh material after dependent objects are retired. |

Reserve amounts include previous outstanding holds and settled charges. Stop if the recovered total exceeds budget. A missing or corrupt journal cannot authorize a clean boot. Keep anti-rollback history outside the volume that can be restored from backup.

Checkpoint migration uses a serialized SQLite compare-and-set behind a single broker. It requires signed evidence of fencing, a live destination, matching output cursor and reconciled effects. External workers and effect sinks must independently reject stale epochs. No distributed consensus service is included. Retain earlier backing objects while a checkpoint still references them and clean up orphan objects through a separately authorized storage process.
