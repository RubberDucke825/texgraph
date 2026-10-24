#!/bin/sh
# Fail if the files that would be published contain private strings.
#
#   sh tools/check_public.sh
#
# Scans every tracked file plus untracked files that are not git-ignored (so it also
# catches what `git add -A` would pick up). Exits 1 and prints file:line: excerpt for
# each hit.
#
# Built-in checks (generic, safe to publish):
#   - home-directory paths (/Users/<name>/, /home/<name>/) and Desktop/School
#   - personal-looking e-mail addresses (gmail, outlook, ...)
#   - "QuantBook" outside the files listed in QUANTBOOK_ALLOWED
#   - the private book's title in the committed dev mock frontend/public/data/book.html
# Private checks (your name, e-mail, ...): one extended regex per line, matched
# case-insensitively, in the file named by $TEXGRAPH_PRIVATE_PATTERNS, default
# .git/info/private-patterns. That file lives inside .git and is never pushed.
set -u

cd "$(git rev-parse --show-toplevel)" || exit 2

# Files allowed to mention QuantBook: docs, and the tests that read TEXGRAPH_QUANTBOOK.
QUANTBOOK_ALLOWED='
docs/
tests/acceptance/conftest.py
tests/acceptance/oracle.py
tests/acceptance/test_quantbook.py
tests/parser/test_quantbook.py
tests/parser/test_generality.py
'
MOCK=frontend/public/data/book.html
MOCK_FORBIDDEN='Measure-Theoretic Probability'
PRIVATE=${TEXGRAPH_PRIVATE_PATTERNS:-$(git rev-parse --git-dir)/info/private-patterns}

tmp=$(mktemp -d) || exit 2
trap 'rm -rf "$tmp"' EXIT
# existing, non-binary files only (index entries deleted on disk are skipped)
git ls-files -z -co --exclude-standard | xargs -0 sh -c 'for f; do [ -f "$f" ] && printf "%s\n" "$f"; done' sh \
  | grep -v -x 'tools/check_public.sh' > "$tmp/files"   # its own regexes would match
tr '\n' '\0' < "$tmp/files" > "$tmp/files0"

fail=0
# scan <label> <grep flags> <regex> [allowlist]
scan() {
  label=$1 flags=$2 re=$3 allow=${4:-}
  ci=; case $flags in *i*) ci=1 ;; esac
  # whole matching lines, then a 100-char excerpt around the first match (lines can be megabytes)
  xargs -0 grep -HnI $flags -e "$re" < "$tmp/files0" 2>/dev/null \
    | awk -v re="$re" -v ci="$ci" '{
        p = index($0, ":"); q = p + index(substr($0, p + 1), ":")
        s = substr($0, q + 1); t = s; r = re
        if (ci) { t = tolower(s); r = tolower(re) }
        if (match(t, r)) s = substr(s, (RSTART > 50 ? RSTART - 50 : 1), RLENGTH + 100)
        print substr($0, 1, q) " " s
      }' > "$tmp/hits"
  if [ -n "$allow" ]; then
    printf '%s\n' "$allow" | sed '/^$/d' > "$tmp/allow"
    awk -F: 'NR == FNR { a[NR] = $0; n = NR; next }
             { for (i = 1; i <= n; i++) if (index($1, a[i]) == 1) next; print }' "$tmp/allow" "$tmp/hits" \
      > "$tmp/hits2" && mv "$tmp/hits2" "$tmp/hits"
  fi
  if [ -s "$tmp/hits" ]; then
    fail=1
    printf '\n== %s (%s)\n' "$label" "$(wc -l < "$tmp/hits" | tr -d ' ') hits"
    cat "$tmp/hits"
  fi
}

scan 'home-directory path' -E '(/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|Desktop/School)'
scan 'personal e-mail address' -Ei '[A-Za-z0-9._%+-]+@(gmail|googlemail|outlook|hotmail|live|yahoo|icloud|me|qq|163)\.com'
scan 'QuantBook outside the allowed files' -E 'QuantBook' "$QUANTBOOK_ALLOWED"

if [ -f "$MOCK" ] && grep -q -F "$MOCK_FORBIDDEN" "$MOCK"; then
  fail=1
  printf '\n== %s is a parse of the private book (contains "%s"); regenerate it from examples/sample-book\n' \
    "$MOCK" "$MOCK_FORBIDDEN"
fi

if [ -f "$PRIVATE" ]; then
  while IFS= read -r re || [ -n "$re" ]; do
    case $re in ''|'#'*) continue ;; esac
    scan "private pattern from $PRIVATE" -Ei "$re"
    # the identity the next commit will carry is published too
    for who in GIT_AUTHOR_IDENT GIT_COMMITTER_IDENT; do
      if git var "$who" 2>/dev/null | grep -qEi -e "$re"; then
        printf '\nWARNING: %s matches a private pattern; set user.name/user.email (e.g. the GitHub noreply address) before committing\n' "$who"
      fi
    done
  done < "$PRIVATE"
else
  printf 'note: %s not found; only the built-in checks ran. Put your name and e-mail there, one regex per line.\n' "$PRIVATE"
fi

if [ "$fail" -ne 0 ]; then
  printf '\ncheck_public: FAILED (%s files scanned)\n' "$(wc -l < "$tmp/files" | tr -d ' ')"
  exit 1
fi
printf 'check_public: OK (%s files scanned)\n' "$(wc -l < "$tmp/files" | tr -d ' ')"
