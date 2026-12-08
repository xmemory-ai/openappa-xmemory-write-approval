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
server and `xmemory-admin` for the admin server; any names work if you use the same ones in step 3.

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

3. Install the xmemory battery and bind it to the servers you added in step 2:

   ```sh
   appa battery install xmemory --server xmemory --server xmemory-admin
   ```

4. Add the approval rules, from this repository:

   ```sh
   ./install.sh write-always-ask
   ```

   The installer checks the rules against your deployment before it changes anything. It then adds them to
   `~/.config/appa/appa.toml` and keeps the previous file as `appa.toml.before-xmemory`. If `appa.toml` already
   includes `xmemory-write-approval.toml` from a manual install, remove that entry first.

5. Try it in a protected session. Start `clappa`, then ask: "Using the xmemory MCP tools, save: Alice is now a
   project manager." Claude Code shows an approval prompt for the `write` call before anything reaches xmemory. Ask
   for a second write: it asks again.

### Ask only for risky writes

`write-content-check` lets an annotator decide each `write` and `write_async` from its content: save, ask or block. The other tools still
always ask. If the annotator gives no answer, the write asks.

```sh
./install.sh write-content-check                            # the script in write-content-check/
./install.sh write-content-check --annotator ./my_check.py  # your own script
./install.sh write-content-check --annotator-url https://checks.example.com/write --annotator-token-env APPA_CHECK_TOKEN
```

- The included script reads plain text and structured writes. It blocks passwords and keys, and asks for mentions of
  them, personal data, removals, cleared fields and arguments it does not know. It matches keywords, so it can miss
  reworded text. A changed value, such as a new role, is saved without asking.
- Your script is one file. It is copied next to the config; `.py` runs with `python3`, anything else must be
  executable. Run the installer again after you change it.
- A URL needs `https`, or `http` on this machine. The service receives the full content of every write.
- The token option is optional. The variable must also be set where OpenAPPA runs.
- Both answer OpenAPPA's [annotator protocol](https://www.openappa.com/contracts#annotator-protocol);
  `write-content-check/rules.toml` lists the values an answer can use. The installer checks the format of your annotator's
  answers, not its decisions.
- The annotator decides which writes skip approval, so keep it where the agent cannot change it.

### Another OpenAPPA deployment

For a deployment other than Claude Code, such as kagent, follow steps 3 and 4 with `--config <root-config>`.
`builtin = "hitl"` asks whoever runs the agent session; bind `memory-approver` to another authority to send approvals
elsewhere.

### Uninstall

```sh
./install.sh uninstall
```

The battery's own rules then apply again.

## Cover more tools

To ask for approval on another tool, copy its rule from the battery into `write-always-ask/rules.toml`, add
`attention = ["xmemory-write-approval"]` to `requires`, and add a call for it to `write-always-ask/tests/writes.appa` and
`tests/other-tools.appa`. Then run the installer again.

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

The script downloads the battery of one OpenAPPA release and replays the tests of both modes with
[`appa replay`](https://openappa.com/validation), which runs no tools.
