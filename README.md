# xmemory write approval for OpenAPPA

An [OpenAPPA](https://github.com/archestra-ai/OpenAPPA) policy add-on that asks a person to approve every xmemory memory
write an agent makes. It builds on the
[xmemory battery](https://github.com/archestra-ai/OpenAPPA/tree/main/marketplace/batteries/xmemory) and changes
nothing else in it.

## What it does

- `write` and `write_async` keep the battery's rules (trusted input, readable by `internal`) and also need the
  `xmemory-write-approval` mark, so each call waits for approval. One approval covers one call.
- `memory-approver` approves that mark and the battery's `xmemory-review` mark, so schema migrations and instance
  deletions go to the same person.
- After the agent has read outside text, a write is refused. To let a person approve those writes too, add
  `trust_below = "trusted"` to the approver's `permits`.
- `builtin = "hitl"` asks the person running the agent session.

## Install

1. Set up OpenAPPA and the xmemory battery: `appa battery install xmemory --server <instance-server> --server <admin-server>`.
2. Copy `xmemory-write-approval.toml` next to the deployment's root config (`~/.config/appa/appa.toml` for Claude Code).
3. Add it to the root config's `include`, **before** the battery:

   ```toml
   include = ["xmemory-write-approval.toml", "batteries/xmemory/appa.toml"]
   ```

   The first rule for a tool wins, so placed after the battery it does nothing. Check the order again after each
   `appa battery install`.

To cover more tools, such as `decide_suggestions` or the `admin_*_instance_metadata*` tools, copy their rules from
the battery into this file and add `attention = ["xmemory-write-approval"]` to `requires`.

## Limits

- Only an agent's calls to the xmemory MCP tools pass through OpenAPPA. Writes through the REST API, the SDKs or
  `xmemcli` do not.
- The rules copy the battery's contract for these tools. When the battery changes it, update this file; the tests
  catch the difference.

## Test

```sh
./scripts/test.sh  # APPA_BATTERY_VERSION=v0.49.0 to test another release
```

The script downloads the battery of one OpenAPPA release and replays `tests/` with
[`appa replay`](https://openappa.com/validation), which runs no tools.
