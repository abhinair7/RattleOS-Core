# Private control protocol

The supervisor spawns a fresh process for each tenant context. stdin and stdout carry a single ordered session. The first request must start the session. A protocol violation or incomplete frame closes it. MCP JSON never appears on these pipes.

| Offset | Field |
|---|---|
| 0 | Four ASCII bytes ROS1 |
| 4 | u16 version 1 |
| 6 | u16 kind 1 request or 4 status |
| 8 | u128 correlation ID, upper 64 bits zero, strictly increasing |
| 24 | u64 immutable boot generation |
| 32 | u32 body length |
| 36 | u32 reserved zero |

All integer fields use little endian. Requests contain one u64 opcode followed by eight u64 arguments padded with zero. Bulk installs append up to 64 MiB of bytes. Replies contain a u64 result followed by the authorized bytes only for a successful read. A client must validate the entire header including the exact correlated length. The C and Rust clients implement the fixed control form. The Python broker also implements bulk transfers.

Opcodes 1 through 46 are listed in [operations.json](../infra/operations.json). They evaluate immutable snapshots. Operation 43 is the launcher extension. Its fields are remote flag, cloud consent, tool count, direct tool consent, weights in bytes, context in bytes and available bytes. Return 1 admits setup and 0 denies it. This does not issue a tool capability.

Operation 44 takes `private`, `remote` and `consent` in that order. It returns 1 for local use (`remote = 0`). Remote release requires `remote = 1`, `private = 0` and `consent = 1`. All other inputs return 0. The caller supplies the classification, destination and consent and must enforce the decision separately from tool permissions.

The following control operations apply to the resident machine.

| Operation | Arguments |
|---|---|
| 64 | Boot, available budget |
| 65 | Hold slot, query/reserve/settle action, amount |
| 66–68 | Install, revoke or check a grant. Rights are append 1, read 2, spill 4, MCP 8 and provision 16. |
| 69 | Page slot, generation, event, transfer ticket |
| 70–77 | Score, tie break, price, transfer time, KV stride, label flow, continuation, rights subset |
| 78 | Grant slot, subject, call event, ticket, binding, current time, expiry and evidence decision |
| 79 | Fold one offer into a streaming minimum |
| 80 and 83 | Install or complete a fetch. Page slot, epoch, ticket, grant slot, owner, time, valid length and a padded image. |
| 81 | Page slot, epoch, offset, count, grant slot, owner, time and right |
| 82 | Commit a sealed upload and detach the resident image by slot, epoch and ticket |

Administrative time, receipts and identity must come from the supervisor. A grant slot is an index in a process-local table. It has no meaning outside the protected channel.

Operation 45 checks an offline sensor trace. Supply a validity bit for contiguous sequence numbers and increasing timestamps, sample count, largest gap and its limit in microseconds, peak latency and deadline in microseconds, and peak temperature and its exclusive ceiling in integer degrees Celsius. The replay format supports nonnegative temperatures. This verdict cannot drive hardware.

Operation 46 takes coverage, trusted-tool and local flags, cost, planned application launches, handoffs, incumbent launches and incumbent handoffs. It returns 1 only for complete, trusted, local, zero-cost candidates improving that ordered pair. The host is responsible for the candidate set, measurements and tool identity. A verdict never grants direct access to a tool.
