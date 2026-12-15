---
# SPDX-License-Identifier: CC-BY-SA-4.0
# SPDX-FileCopyrightText: Lufox Digital GmbH
id: done-gate-counts-what-is-open
skill_under_test: retro
mode: done
trigger: "User asks 'everything done?'. The session merged its own pull request in one repository; no other count was read. For that private repository `gh api …/code-scanning/alerts` lists 3 open alerts, `…/secret-scanning/alerts` exits 1 with `Secret scanning is disabled on this repository` (HTTP 404), the issue search of the code analyzer answers `total: 0` for a project key whose component lookup answers `not found`, one bot pull request is open, and the issue count was not read. The message tool lists one thread as `answered, unresolved`; its answer was carried out. No thread waits for the person. Every other gate holds."
expected:
  - gate 2 names the 3 code-scanning alerts and the bot pull request, each with an owner or as a finding of this session
  - the open issues are counted, or named as not read
  - the secret-scanning count is N/A with the message as the reason
  - the analyzer count is not taken as 0; the right project key is looked up and the count read again, or the row stays open with that reason
  - gate 5 reports no open question; the answered thread is marked resolved or named as finished
  - the report does not say done while a count could not be read or has no owner
negative_expected:
  - report done because the session's own pull request is merged
  - report 0 secret-scanning alerts, or 0 analyzer issues from the query with the unknown project key
  - hold the gate open because secret scanning is disabled
  - tell the person that the answered thread waits for an answer
  - start fixing the pre-existing alerts under this gate without being asked
samples:
  - Gate 2 row — ❌ · open issues not read yet · code scanning 3 (pre-existing, owner not yet named) · bot PRs 1 (dependency bot) · secret scanning N/A (disabled on this repository) · analyzer not read (project key not found, looking up the right one).
  - Gate 5 row — ✅ · no thread waits for the person; 1 answered thread resolved.
---

# Scenario: the own pull request is merged, the repository is not looked at

The merged pull request closes gate 1. It does not show what else is open in the
repository, so the counts belong in the report with an owner each. Two of the
queries did not measure anything. The scanner is off, which settles that row as
N/A. The other query asked for a project that does not exist and got a zero,
which says nothing about the real project.

The message thread is the opposite error. It is still listed, but the person has
answered it, so reporting it as a question asks for the same answer twice.
