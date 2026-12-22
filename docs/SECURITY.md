# Security

These are design requirements. They are implemented, and the archive and upload rules are covered by tests. There has been no independent security review.

## Trust model

Offhand serves one owner. Anyone with SSH access to the worker account can submit jobs and read their contents. Submitted files and model output are both treated as untrusted data.

## Rules

1. **No execution.** Never run, import, build, or open submitted files with another program. Remove executable permissions from extracted files.
2. **No model-controlled paths.** The runner chooses every output path.
3. **Safe archives.** Reject absolute paths, `..`, links, and special files. Limit file count, total extracted size, and compression ratio. Nested archives are skipped.
4. **No public port.** Remote access uses SSH over Tailscale, and LM Studio is called through `localhost`.
5. **No shell strings.** Pass subprocess arguments as lists, and send prompts as data instead of SSH command text.
6. **Private storage.** Job folders and config are readable only by the owner.
7. **No secrets in jobs or logs.** The API token stays in the worker config. Logs do not include prompts or file contents.

## Remaining risks

- Text inside a file can influence the model's answer. With no tools, it cannot make the model act, but the result may still be wrong or misleading.
- Generated code may be unsafe. Review the diff before using or running it.
- Submitted files remain on the Mac for 7 days after a job finishes.

## Public repository

Do not commit real job data, tokens, private hostnames, or personal paths. Examples and tests use invented data.
