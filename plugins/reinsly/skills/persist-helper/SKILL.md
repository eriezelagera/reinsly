---
name: persist-helper
description: Handle repeated operations across inputs or prompts. Privately test and reuse one command, then ask at task end before saving it for future sessions. Skip simple one-offs.
---

# Persist a helper

Use the shell to read shared files from this plugin’s root (the parent of the installed `skills` directory). Read and follow `references/boundaries.md` and the helper convention (`references/persisted-helpers.md`). Check project harness settings before discovery or adoption. Skip disabled or excluded helpers.

1. Match repeated intent across prompts or commands in the available context. Reuse an applicable approved command first. Check the private `reinsly-declined.txt` before proposing work. Skip declined operations even under another name. For worthwhile new work, explain the benefit and proposed location without interrupting the task.
2. Require a filename stem matching `[a-z][a-z0-9_-]{0,63}` for exclusion before offering adoption. Use a fresh `mktemp -d` directory for each draft or patch. Never open another task’s draft during discovery. Test success and failure with synthetic inputs before the third equivalent operation or up front for a batch. Run the same tested draft on remaining authorized inputs in this task. Leave active files and discovery guidance unchanged. In read-only or planning work only recommend changes.
3. Deliver the task result first. The proposed usage entry itself must tell future sessions to check `.reinsly/config.toml` before running the command and skip it when `harness.enabled=false` or `harness.exclude` contains its exact ID. Explain the local decline record, then ask one question about adopting the tested draft and entry. On explicit decline, record only the ID once under the private storage rules. Silence means no action.
4. On explicit confirmation, recheck the draft, destination, permissions and project rules. Install the confirmed change, verify it and record when and how to use it in repository guidance. Never infer permission to publish or run future side effects.
