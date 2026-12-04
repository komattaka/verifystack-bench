# 0003 Persisted state is JSON, versioned and written atomically

Status: accepted, after INC-212

## Context

In INC-212 a worker loaded a state file from a shared volume that another team could write
to. The file was a pickle, so loading it ran code of that team's choosing.

## Decision

1. Nothing jobq writes to disk or hands to another process is serialized with `pickle`,
   `marshal`, `shelve` or any other format whose loader can execute code. We use JSON
   objects in UTF-8.
2. Every such file has a top-level integer `schema_version`. A loader that meets a version
   it does not know raises `jobq.StateError` and leaves the file untouched; it never
   guesses.
3. Files are replaced atomically: write a temporary file in the same directory, then
   `os.replace` it over the target. A failure during a save leaves the previous file intact
   and no temporary file behind.

## Consequences

Types that JSON does not have (datetimes, sets, tuples, enums) are converted explicitly
and converted back by the loader, which also validates what it reads.
