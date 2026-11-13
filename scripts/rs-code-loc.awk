# scripts/rs-code-loc.awk — Rust "code LOC" for the size ratchet (TD-0518).
# Counts every line EXCEPT a `#[cfg(test)]` attribute and the braced item it
# guards (Rust keeps unit tests in the same file; they should not eat the budget).
# Shared by scripts/lint-guardrails.sh and scripts/ci/tests/test_code_health_guardrails.py.
# count lines excluding #[cfg(test)] items (attribute + following braced item)
{
  if (skip) {
    n = gsub(/\{/, "{"); m = gsub(/\}/, "}"); depth += n - m
    if (opened == 0 && n > 0) opened = 1
    if (opened && depth <= 0) { skip = 0 }
    next
  }
  if ($0 ~ /^[[:space:]]*#\[cfg\(test\)\][[:space:]]*$/) { skip = 1; depth = 0; opened = 0; next }
  count++
}
END { print count + 0 }
