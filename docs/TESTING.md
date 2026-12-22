# Testing

Tests use Python's `unittest` and a fake model server, so most of them need neither a Mac nor a model.

```sh
python -m unittest
```

## Automated tests

| Area | Must prove |
|---|---|
| State | An interrupted write does not corrupt a job |
| Resume | Finished items are not requested again |
| Upload | A partial upload is never picked up |
| Failures | Empty, cut-off, slow, and failed replies are handled |
| Report | Every item is done, failed, or skipped |
| Edit | Input stays identical, and the diff matches the output |
| Archives | Path traversal, links, and oversized content are rejected |
| Splitting | Unchanged parts join back into the exact original |
| Presets | Missing keys and changed timestamps or control codes are detected |
| Paths | Spaces, Unicode, and Windows separators work |

## Manual checks on real hardware

1. Submit from Windows, disconnect, then pull the result.
2. Restart the worker during a job.
3. Stop LM Studio during a job, then start it again.
4. Reboot the Mac with a job in the queue.
5. Confirm that reasoning is off: the reply reports zero reasoning tokens.

## Benchmark

Use the same input, model, prompt goal, and settings on both routes. Record total time, token counts, failures, and output quality. Run each route several times, and keep warm and cold model starts separate. Do not publish a speed claim before this is done.
