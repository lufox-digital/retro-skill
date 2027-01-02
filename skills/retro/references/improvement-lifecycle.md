<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
<!-- SPDX-FileCopyrightText: Lufox Digital GmbH -->
# Evidence-backed improvements

Keep direct authorized fixes lightweight. For a recurring problem, create a
private candidate outside Git. Pass the following arguments to improvement.py
using a trusted Python 3.11+ interpreter. The CLI only updates the journal.

```text
FILE observed SESSION_REFERENCE --id IMP-42 --finding FINDING.json
FILE duplicate SECOND_SESSION
FILE triaged DECISION
FILE proposed PATCH_REFERENCE
FILE validating TEST_PLAN
FILE validated RUN --suite SUITE --repo CHECKOUT
FILE integrated MERGE_REFERENCE --suite SUITE --repo CHECKOUT
FILE observing FOLLOW_UP
FILE inconclusive STUDY --outcome MEASUREMENT.json
```

The optional finding contains the existing observation, hypothesis, acceptance,
follow_up and targets. Each target has repository and baseline_revision.
For multiple repositories, use children with the linked candidate IDs, one
per target. Consolidate the parent at triage using the child references.
Validate each child against its own source repository. Configure LUFOX_SKILL_REPO on the trusted host to point to a skill-repo checkout that exports `suite_result` from validate-agent-evidence.py.
Use [revision a379ee0](https://github.com/lufox-digital/skill-repo-skill/commit/a379ee0b0c4b4e10f53558195f3032782e04a943) or a compatible successor.
Use a private directory (mode 0700) for candidates, findings and outcomes.
Set LUFOX_STATE_DIR to this directory or use ~/.local/state/lufox. Check the actual merge in the
forge before advancing to integrated. A checkout alone cannot prove a merge.
Any new patch returns to proposed. Blocked runs may retry validation.
Triage can end in rejected or consolidated. Retire effective changes when
their cost outweighs usefulness. The schema lives in schemas/improvement.schema.json.

For outcome and audit compare every eligible opportunity. The measurement
has candidate, head, at (Unix seconds after integration), result, measurement
and opportunities. Each opportunity records eligible, available, applied,
benefit, regression and recurred booleans, model, environment and cost_delta.
Record costs on the same basis. Classify no opportunity or uncertain benefit
as inconclusive. Record a demonstrated regression as regressed and return to
proposed. Effective needs later evidence of benefit. Differences in model,
configuration or task mix can explain an apparent improvement. Report these
confounders and keep causality unproven.
