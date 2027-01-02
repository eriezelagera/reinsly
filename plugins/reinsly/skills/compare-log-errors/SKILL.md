---
name: compare-log-errors
description: Compare log error counts with earlier evidence, including ERROR CODE and ERROR error_type=CODE records. Skip unrelated file reads.
---

# Compare log errors

Use the shell to read shared files from this plugin’s root (the parent of the installed `skills` directory). Read and follow `references/boundaries.md`. Read the previous summary and identify the exact time window, severity and source to compare.

1. Search the whole authorized window. When allowed by project harness settings, use the bundled launcher (`bin/reinsly`) with the actual uppercase code and previous count for a histogram and signed change on stable UTF-8 files. Both `ERROR TIMEOUT` and `ERROR error_type=TIMEOUT` count as TIMEOUT.

   ```sh
   reinsly compare-log-errors application.log --type TIMEOUT --previous 4
   ```

   For single-space records, this fallback matches both forms and groups the second field by code. Adapt it for other formats.

   ```sh
   rg -c '^ERROR ' application.log
   rg '^ERROR ' application.log | cut -d ' ' -f2 | cut -d= -f2 | sort | uniq -c
   rg -n --max-columns 240 '^ERROR ' application.log | head -40
   ```

2. For large aggregations, consider the approved provider's `ctx_execute` or `ctx_batch` if exposed and permitted for that input. Return counts by type and bounded redacted examples. Otherwise stream locally when allowed. For repeated questions, reuse a scoped `ctx_search` result or `ctx_index` sanitized evidence once. Search hits alone cannot establish totals.
3. Check completion and exit status separately from samples. Report previous, current and delta (current minus previous), recurrences and gaps. Distinguish zero matches from incomplete input.
