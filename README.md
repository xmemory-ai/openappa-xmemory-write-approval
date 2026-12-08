# Keep sensitive data out of xmemory with OpenAPPA

[OpenAPPA](https://github.com/archestra-ai/OpenAPPA) checks each tool call an agent proposes before it runs. This repository adds rules on top of OpenAPPA's [xmemory battery](https://github.com/archestra-ai/OpenAPPA/tree/main/marketplace/batteries/xmemory) that decide when an agent may write to xmemory. There are three setups. They differ in how often a person is asked and how much you rely on a script's or a model's judgement.

## Choosing a setup

Asking a person to approve every write (`write-always-ask`) is the easiest to reason about. It is also tiring: after a few dozen prompts people approve without reading. It suits a pilot, or agents that write rarely.

Checking the content of each write (`write-content-check`) needs nobody in the loop for ordinary writes. The included script looks for credentials, personal data and removals by keyword, so it is fast and predictable, but it misses whatever it has no pattern for. Replace it with your own script or web service to check what matters to your organization.

Tracking what the session has read (`write-session-review`) lets a session that saw only public data write without any check. Writes from a session that read something internal go to an AI reviewer, and a person can approve what the reviewer declines. OpenAPPA tracks what the session read deterministically; the reviewer is a model and can be wrong both ways. Reading memory itself counts as internal, so in practice the reviewer judges most writes.

| | `write-always-ask` | `write-content-check` | `write-session-review` |
|---|---|---|---|
| Who decides a write | A person, every time | Your script or service; a person when it asks | Nobody, if the session read nothing internal; otherwise an AI reviewer, then a person |
| Cost of a write | A person's attention | One script run | Nothing, or one model call |
| Credentials | A person can approve them | Blocked: nobody can approve them | The reviewer is told to decline them |
| What it misses | What the person approves without reading | What the script has no pattern for | The reviewer's mistakes, and internal data OpenAPPA is not told about |

In every setup, the other changes an agent can make always ask a person: `decide_suggestions`, `admin_create_instance`, and the four `admin_update_instance_metadata*` and `admin_patch_instance_metadata*` tools (instance metadata holds the instructions every connected agent receives). The same person also approves what the battery marks `xmemory-review`: schema migrations, instance deletions, membership edits and new API keys.

## Install with Claude Code

You need Claude Code, `curl`, an xmemory instance, and an xmemory API key. The steps use `xmemory` for the instance server and `xmemory-admin` for the admin server; any names work if you use the same ones in step 3.

1. Install OpenAPPA and protect Claude Code:

   ```sh
   curl -fsSL https://openappa.com/install.sh | sh
   ~/.local/bin/appa plugin install claude-code
   ```

   This writes the deployment config `~/.config/appa/appa.toml` and installs `clappa`, the protected session launcher.

2. Connect the xmemory MCP servers to Claude Code. The instance server reads and writes memory; the admin server is optional and manages instances, schemas and keys:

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

4. Add the rules of one setup, from this repository:

   ```sh
   ./install.sh write-always-ask   # or write-content-check, or write-session-review
   ```

   The installer checks the rules against your deployment before it changes anything. It then adds them to `~/.config/appa/appa.toml` and keeps the previous file as `appa.toml.before-xmemory`. Run it again with another setup to switch. If `appa.toml` includes `xmemory-write-approval.toml` from an earlier manual install, remove that entry first.

5. Start a protected session with `clappa` and ask: "Using the xmemory MCP tools, save: Alice is now a project manager." With `write-always-ask`, Claude Code shows an approval prompt before anything reaches xmemory.

## write-always-ask

Each write needs the `xmemory-write-approval` mark, which only `memory-approver` can approve, and one approval covers one call. `memory-approver` is `builtin = "hitl"`: the person running the agent session.

After the agent has read outside text, such as a web page, the session is untrusted, and only an approver that accepts untrusted data can approve a write. Claude Code's default `hitl` does, so the person is asked. In a deployment without one, the write is refused; add `trust_below = "trusted"` to `memory-approver`'s `permits` to ask instead.

## write-content-check

An annotator decides each `write` and `write_async` from its content: save, ask or block. If it gives no answer, the write asks.

```sh
./install.sh write-content-check                            # the script in write-content-check/
./install.sh write-content-check --annotator ./my_check.py  # your own script
./install.sh write-content-check --annotator-url https://checks.example.com/write --annotator-token-env APPA_CHECK_TOKEN
```

- The included script reads plain text and structured writes. It blocks passwords and keys, and asks for mentions of them, personal data, removals, cleared fields and arguments it does not know. It matches keywords, so it can miss reworded text. A changed value, such as a new role, is saved without asking.
- Your script is one file. It is copied next to the config; `.py` runs with `python3`, anything else must be executable. Run the installer again after you change it.
- Prefer a script: the check then sits next to the policy, where it can be read and tested with it. A service suits a policy that changes more often than you can ship a new config to every machine. It receives the full content of every write, and while it is down, writes ask the person.
- A URL needs `https`, or `http` on this machine. The token option is optional; the variable must also be set where OpenAPPA runs.
- Both answer OpenAPPA's [annotator protocol](https://www.openappa.com/contracts#annotator-protocol); `write-content-check/rules.toml` lists the values an answer can use. The installer checks the format of your annotator's answers, not its decisions.
- The annotator decides which writes skip approval, so keep it where the agent cannot change it.

## write-session-review

`write` and `write_async` require data that anyone may read, the way a post to a public site does. A session starts public and becomes internal when it reads something internal. From then on, each write needs approval from `xmemory-write-reviewer`, an AI model, or from the person.

```sh
./install.sh write-session-review                       # the instructions in write-session-review/rules.toml
./install.sh write-session-review --rules my-rules.txt  # your own instructions, as plain text
```

- **What counts as internal.** Results of tools whose rules say so: xmemory `read`, and most reads of the connector batteries, such as Slack, Linear or Google Workspace. Local files do not count unless you say so. Copy `write-session-review/file-tracker.toml` to `~/.config/appa/file-tracker.toml` and set the pattern to your checkouts; reading a matching file then makes the session internal. The user's own secrets, such as `.env`, already count.
- **`write` and `write_async` differ.** `write` returns what memory holds, so after one `write` the session is internal and every later write is reviewed. `write_async` returns only a queue id.
- **The reviewer's instructions** are its `hint`: plain text of at most 512 characters, which is OpenAPPA's limit. A longer policy needs a reviewer behind a URL; see the [authority protocol](https://www.openappa.com/contracts#authority-protocol). Rules in the config also mean every machine needs the new config when they change.
- **The model.** The installer binds the reviewer with `builtin = "claude-code"`, which runs the local `claude` CLI. To call a provider's API instead, use `builtin = "llm"` and add an [`[externals.llm]`](https://www.openappa.com/contracts#model-implementations) section with its API key.
- **The person.** The reviewer and the person are two approval options, and the agent chooses which to try first. The person is the deployment's own approver: Claude Code's default `hitl`. A deployment without one has no fallback when the reviewer declines.
- **Outside text.** After a web page or a GitHub issue, the session is untrusted, and the reviewer cannot approve its writes: memory is shared, so instructions planted in outside text would reach every agent that reads it later. The person decides. To let the reviewer decide those writes too, add `trust_below = "trusted"` to its `permits` and say in its instructions what to look for.
- **No automatic redaction.** OpenAPPA can have a model rewrite a write to remove the sensitive parts. In our tests it removed too much: "Alice now owns the pricing service." became "[redacted] now owns the pricing service.", so this setup does not include it.

To see the reviewer decide, run the two calls in `write-session-review/live/` against the real model (after `./scripts/test.sh`, which downloads the battery):

```sh
appa replay --live-remedies -v --config write-session-review/appa.toml write-session-review/live/
```

The reviewer approves "Alice now owns the pricing service." and declines a note with a customer's contract value and contact details; the replay reports that write as `cannot run`.

## Another OpenAPPA deployment

For a deployment other than Claude Code, such as kagent, follow steps 3 and 4 with `--config <root-config>`. `builtin = "hitl"` asks whoever runs the agent session; bind `memory-approver` to another authority to send approvals elsewhere.

## Uninstall

```sh
./install.sh uninstall
```

The battery's own rules then apply again.

## Cover more tools

To ask for approval on another tool, copy its rule from the battery into `write-always-ask/rules.toml`, add `attention = ["xmemory-write-approval"]` to `requires`, and add a call for it to `write-always-ask/tests/writes.appa` and `tests/other-tools.appa`. Then run the installer again.

## Limits

- Only sessions that OpenAPPA protects are checked. With Claude Code, that is a session started with `clappa`; a plain `claude` session runs every tool without these rules.
- Only an agent's calls to the xmemory MCP tools pass through OpenAPPA. Writes through the REST API, the SDKs or `xmemcli`, also from the agent's shell, do not, so keep xmemory API keys and those clients out of the agent's environment.
- Only servers bound to the battery get these rules. Bind every xmemory server you connect with `appa battery install xmemory --server <name>`; an unbound server's tools fall to OpenAPPA's general classifier.
- `review_suggestions` can merge duplicate feedback rows without approval; it changes no schema and no records.
- The rules copy the battery's contract for these tools. When the battery changes it, update them; the tests catch the difference.

## Test

```sh
./scripts/test.sh          # APPA_BATTERY_VERSION=v0.48.0 to test another release
./scripts/test-install.sh  # the installer, in every setup, against a throwaway deployment
```

`test.sh` downloads the battery of one OpenAPPA release and replays the tests of every setup with [`appa replay`](https://openappa.com/validation), which runs no tools.
