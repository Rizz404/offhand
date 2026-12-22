# Hermes Integration

Use this after milestone M2. The commands do not exist yet, so check the prompt against the released interface first.

Offhand must be installed and configured wherever Hermes runs.

## Prompt for Hermes

```text
Connect yourself to Offhand, my command-line tool for delegating text tasks to
the local AI model on my Mac Studio.

First, run `offhand --help` and `offhand status --json`. If either fails, stop
and tell me what is missing. Do not change Offhand itself.

Add these abilities to our Telegram chat:

1. Submit: when I ask to delegate a task to Offhand, use my text as the prompt
   and my attachments as the resources.
   - Resources read together: offhand ask "<prompt>" <files> --detach --json
   - Same prompt for each file: offhand batch "<prompt>" <files> --detach --json
   - Add --edit only if I want the files changed.
   - If it is unclear whether to use ask or batch, ask me.
   Reply with the job ID.

2. Status: use `offhand status --json` or `offhand status <id> --json`, and
   summarize the state and progress.

3. Notify: check the jobs you submitted once a minute while any are unfinished.
   Tell me once when a job becomes done, partial, failed, or cancelled. Remember
   which jobs you have reported, including after you restart.

4. Results: when a job is done or partial, run `offhand pull <id> --json` and
   send me the results. Send short answers as text and other results as files.
   For edited files, include the diff. If a file is too large for Telegram,
   tell me where it is saved.

Rules:
- Accept these requests only from my Telegram account.
- Never run or open submitted or returned files as programs.
- Pass prompts and file names as separate arguments, never by building a shell
  command string.
- Always tell me about failed or skipped items. Never describe a partial job as
  complete.
- Do not cancel or retry a job unless I ask.

When finished, test with a small text file and show me the submit, status,
notification, and result steps.
```
