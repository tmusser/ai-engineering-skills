# Command Evidence Capture

Use the optional capture command when you want observed process evidence rather
than manually transcribing the command and exit status. It is not a new workflow
stage or a replacement for acceptance criteria, verification or human judgment.

From the repository where the work is being verified:

```bash
python /path/to/ai-engineering-skills/scripts/aes.py capture \
  --check export-test --criterion AC-2 -- python -m unittest tests.test_export
```

The explicit command after `--` runs once in the caller's working directory.
Arguments are passed directly to the subprocess, without requesting a shell.
Standard input is closed; merged stdout and stderr are hashed as bytes rather
than retained or printed. Interactive commands are not supported. The tool does
not impose a timeout or restrict the child process's permissions; only run
commands you are authorized to execute.

The command requires a Git workspace with a resolvable HEAD. Before and after
execution it records the commit and the existing verification freshness workspace
fingerprint. The default excluded artifact is root-relative `VERIFY.md`; use
`--verify` only for the actual alternative verification artifact. Use a
non-placeholder unique `--check` ID, or omit it to use the supplied criterion ID.
A criterion is optional if a check ID is supplied.

## Output

Standard output contains a complete schema-v1 JSON envelope with one check. The
existing schema is unchanged. Duration in milliseconds, SHA-256 of merged output,
output byte count, and pre/post workspace anchors appear in the check's evidence
string. Command text is a POSIX-style display representation of the actual argv,
not a portable shell script.

Review the check and use the optional importer below, or copy it into the
existing structured verification evidence section of VERIFY.md, merging into
the existing checks array rather than replacing other evidence. The capture
tool does not write or stamp workflow artifacts, create a raw log, or claim
that a criterion was actually covered. If saving JSON
for later review, redirect it to a path outside the repository so the output
itself does not affect the workspace fingerprint.

| Outcome | Record status | Process exit |
| --- | --- | --- |
| Child exits zero; both workspace anchors match | PASS | 0 |
| Child exits nonzero | FAIL | Child exit code, or 128 plus signal number |
| Child exits zero; workspace changed or post-state unavailable | REVIEW_REQUIRED | 3 |
| Invalid input or unavailable pre-state | No record | 2 |
| Launch or output capture failure | No record | 127 |
| Interrupted during child execution | No record | 130 |

A child failure takes precedence over a workspace change. The wrapper does not
roll back changes made by the command. A failed command's own exit code can
overlap a wrapper exit code; inspect whether a record was emitted and its status.

## Import captured evidence (optional)

Save capture output outside the Git workspace, then preview the proposed change:

```bash
python /path/to/ai-engineering-skills/scripts/aes.py capture \
  --check export-test --criterion AC-2 -- python -m unittest tests.test_export \
  > /tmp/export-check.json
python /path/to/ai-engineering-skills/scripts/aes.py import-evidence /tmp/export-check.json
```

Inspect the diff (including command arguments for secrets). To append the record:

```bash
python /path/to/ai-engineering-skills/scripts/aes.py import-evidence /tmp/export-check.json --apply
```

The importer requires an existing VERIFY.md. Supply the same `--verify PATH`
to capture and import when using an alternative repository-relative artifact.
Both captured workspace fingerprints and both commit IDs must match the live
workspace, and the excluded verification path must match exactly. A stable
failed command is appended as FAIL, not converted to PASS. A changed or
unavailable capture workspace requires a rerun before import.

The default is read-only, and apply repeats validation before atomically
replacing the verification file. Existing records and surrounding prose are
preserved; duplicate IDs (even identical records), ambiguous sections,
malformed JSON, and placeholder records require review rather than replacement.
Previously imported capture records must also match live anchors before another
record can be appended; reconcile stale records deliberately before retrying.
For a new VERIFY.md based on the template, remove the example placeholder JSON
section before first import. If no structured section exists, the importer
appends one: review existing legacy evidence separately because downstream
tools prefer structured records when present.

Exit 0 means a preview was produced or the requested append succeeded; it does
not mean the command passed or the task is verified. Exit 3 means
REVIEW_REQUIRED and no import occurred; invalid CLI arguments return 2.
Use a single writer and a quiescent workspace. Atomic replacement avoids a
partially written document, not concurrent-writer races.

The importer does not rerun commands, authenticate capture JSON, revalidate
non-capture checks, resolve acceptance coverage, stamp freshness, or change
overall verification status. Reconcile older evidence and run the normal gates
before declaring completion. A matching capture fingerprint is not a signature.

## Claim and information boundaries

- PASS means the observed child exited zero and both measured workspace anchors
  matched. It does not establish assertion quality, actual acceptance coverage,
  or the absence of transient changes.
- The existing fingerprint excludes the verification artifact and ignored files
  and cannot capture external services, environment variables, or all filesystem
  state. No attestation or tamper-proof provenance is claimed.
- The digest is of the bytes captured from the combined streams, not a retained
  log or proof of the meaning of the output. Concurrent output ordering can vary.
- Command arguments are included in the record. Never put secrets in arguments;
  review evidence before sharing it. The child still has normal environment and
  filesystem access. The wrapper is not a sandbox or a secret scanner.

Run the existing verification and freshness gates as usual after reviewing and
merging the record. See [PR evidence summary](pr-evidence-summary.md) for how
structured evidence is consumed.
