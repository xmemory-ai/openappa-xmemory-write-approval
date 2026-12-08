# xmemory write approval for OpenAPPA

An [OpenAPPA](https://github.com/archestra-ai/OpenAPPA) policy add-on that asks a person to approve every xmemory memory
write an agent makes. It builds on the
[xmemory battery](https://github.com/archestra-ai/OpenAPPA/tree/main/marketplace/batteries/xmemory) and changes
nothing else in it.

## What it does

- Every tool that changes memory, schema decisions or instances needs the `xmemory-write-approval` mark, so each
  call waits for approval. One approval covers one call. The tools are `write`, `write_async`, `decide_suggestions`,
  `admin_create_instance`, and the four `admin_update_instance_metadata*` and `admin_patch_instance_metadata*` tools
  (metadata includes the owner instructions every connected agent receives). Each keeps the battery's rules:
  trusted input, readable by `internal`.
- `memory-approver` approves that mark and the battery's `xmemory-review` mark, so schema migrations, instance
  deletions, membership edits and new API keys go to the same person.
- After the agent has read outside text, a write is refused. To let a person approve those writes too, add
  `trust_below = "trusted"` to the approver's `permits`.
- `builtin = "hitl"` asks the person running the agent session.

## Install with Claude Code

You need Claude Code, `curl`, an xmemory instance, and an xmemory API key. The steps use `xmemory` for the instance
server and `xmemory-admin` for the admin server; any names work if you use the same ones in step 5.

1. Install OpenAPPA and protect Claude Code:

   ```sh
   curl -fsSL https://openappa.com/install.sh | sh
   ~/.local/bin/appa plugin install claude-code
   ```

   This writes the deployment config `~/.config/appa/appa.toml` and installs `clappa`, the protected session
   launcher.

2. Connect the xmemory MCP servers to Claude Code. The instance server reads and writes memory; the admin server is
   optional and manages instances, schemas and keys:

   ```sh
   claude mcp add --transport http xmemory https://mcp.xmemory.ai/instance/<instance-id> \
     --header "Authorization: Bearer $XMEM_API_KEY"
   claude mcp add --transport http xmemory-admin https://mcp.xmemory.ai/admin \
     --header "Authorization: Bearer $XMEM_API_KEY"
   ```

3. Copy the approval rules next to the deployment config:

   ```sh
   cp write-always-ask/rules.toml ~/.config/appa/xmemory-write-approval.toml
   ```

4. Open `~/.config/appa/appa.toml` and add `"xmemory-write-approval.toml"` to the end of the `include` list on its
   first line:

   ```toml
   include = ["batteries/file-tracker/appa.toml", "batteries/coding/appa.toml", "batteries/claude-code/appa.toml", "xmemory-write-approval.toml"]
   ```

5. Install the xmemory battery and bind it to both servers:

   ```sh
   appa battery install xmemory --server xmemory --server xmemory-admin
   ```

   The installer adds `"batteries/xmemory/appa.toml"` to the end of `include`, after the approval rules, and maps
   the server names under `[aliases.mcp]`. Bind only the servers you added in step 2.

   **The order matters.** The first rule for a tool wins. If `xmemory-write-approval.toml` comes after
   `batteries/xmemory/appa.toml`, its rules are ignored and writes run without approval. If the battery was
   installed before step 4, move the approval file in front of it by hand.

6. Check the installed deployment. From this repository:

   ```sh
   appa replay --config ~/.config/appa/appa.toml write-always-ask/tests/writes.appa
   ```

   It must end with `1 file: 1 ok`. A line such as `got allow, want authority memory-approver` means the include
   order is wrong.

7. Try it in a protected session. Start `clappa`, then ask: "Using the xmemory MCP tools, save: Alice is now a
   project manager." Claude Code shows an approval prompt for the `write` call before anything reaches xmemory. Ask
   for a second write: it asks again.

### Another OpenAPPA deployment

For a deployment other than Claude Code, such as kagent, follow steps 3 to 6 with that deployment's root config:
copy the file next to it, add it to `include`, run `appa battery install xmemory --config <root-config> --server ...`,
and replay with `--config <root-config>`. `builtin = "hitl"` asks whoever runs the agent session; bind
`memory-approver` to another authority to send approvals elsewhere.

### Uninstall

Remove `"xmemory-write-approval.toml"` from `include` and delete the file. The battery's own rules then apply
again.

## Cover more tools

To ask for approval on another tool, copy its rule from the battery into `write-always-ask/rules.toml`, add
`attention = ["xmemory-write-approval"]` to `requires`, and add a call for it to `write-always-ask/tests/writes.appa`.

## Limits

- Only sessions that OpenAPPA protects are checked. With Claude Code, that is a session started with `clappa`; a plain
  `claude` session runs every tool without these rules.
- Only an agent's calls to the xmemory MCP tools pass through OpenAPPA. Writes through the REST API, the SDKs or
  `xmemcli`, also from the agent's shell, do not, so keep xmemory API keys and those clients out of the agent's
  environment.
- Only servers bound to the battery get these rules. Bind every xmemory server you connect with
  `appa battery install xmemory --server <name>`; an unbound server's tools fall to OpenAPPA's general classifier.
- `review_suggestions` can merge duplicate feedback rows without approval; it changes no schema and no records.
- After the agent has read outside text, or created an API key, a write is refused instead of asked.
- The rules copy the battery's contract for these tools. When the battery changes it, update this file; the tests
  catch the difference.

## Test

```sh
./scripts/test.sh  # APPA_BATTERY_VERSION=v0.49.0 to test another release
```

The script downloads the battery of one OpenAPPA release and replays `write-always-ask/tests/` with
[`appa replay`](https://openappa.com/validation), which runs no tools. Step 6 above runs the same check against an
installed deployment.
