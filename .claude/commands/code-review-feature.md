---
description: Runs parallel security and quality code 
  review for a specific Spendly feature. Pass the spec 
  name as argument e.g. /code-review-feature 03-login
allowed-tools: Read, Bash(git diff --merge-base main), Bash(git ls-files --others --exclude-standard)
---

Run the full code review pipeline for the feature 
specified in $ARGUMENTS.

If no argument is provided, stop immediately and say:
"Please provide a spec name. Usage: /code-review-feature 
<spec-name> e.g. /code-review-feature 03-login"

## Pre-flight Check

Before invoking any subagents, collect the changes:
- Run `git diff --merge-base main` for everything changed 
  since the branch left `main`: committed, staged and 
  unstaged
- Run `git ls-files --others --exclude-standard` to list 
  new files Git doesn't track yet, and read each one that 
  is text
- Combine the diff and the full contents of the new files 
  into a single diff, labelling each new file with its path

If there is no diff and there are no new files, stop 
immediately and say:
"No changes detected. Implement the feature before 
running code review."

---

## Step 1: Parallel Review

Invoke both subagents simultaneously with the same 
context. Tell both to review the combined diff they are 
given and not to rely on running `git diff` themselves, 
because it misses committed work and new files.

**spendly-security-reviewer** receives:
- The combined diff from the pre-flight check
- Spec file for context: `.claude/specs/$ARGUMENTS.md`
- Source files to reference: `app.py` and 
  `database/` directory
- Instruction: Review only the changed code for 
  security vulnerabilities. Do not comment on quality 
  or style.

**spendly-quality-reviewer** receives:
- The combined diff from the pre-flight check
- Spec file for context: `.claude/specs/$ARGUMENTS.md`
- Source files to reference: `app.py`, `database/` 
  directory, and `templates/` directory
- Instruction: Review only the changed code for quality, 
  Flask best practices, and maintainability. Do not 
  comment on security concerns.

Both subagents must run in parallel. Do not wait for 
one to finish before starting the other.

---

## Step 2: Unified Report

Once both subagents have completed, combine their 
findings into a single unified report. De-duplicate 
any overlapping findings — if both agents flagged the 
same line for different reasons, merge them into one 
finding with both perspectives noted.

Structure the combined report as:
Code Review Report — $ARGUMENTS
Security Findings
[spendly-security-reviewer output]
Quality Findings
[spendly-quality-reviewer output]
Combined Action Plan
Ordered checklist of everything that needs to be fixed,
prioritized by severity:

[Critical/High security findings first]
[Quality CHANGES REQUESTED items second]
[Medium/Low security findings third]
[Quality APPROVED WITH SUGGESTIONS items last]

Overall Verdict
APPROVED — ready to commit
APPROVED WITH SUGGESTIONS — can commit, address
suggestions in future steps
CHANGES REQUESTED — must fix before committing,
see action plan above
---

## Step 3: Ask for Approval

After presenting the unified report, ask:

"Do you want me to implement the action plan now?"

Wait for explicit user confirmation before making 
any changes. Do not touch any files until the user 
approves.

---

## Rules
- Do NOT edit any files before user approval
- Do NOT start one reviewer before the other — 
  both must run in parallel
- Do NOT skip the pre-flight diff check
- Do NOT proceed if the spec file at 
  `.claude/specs/$ARGUMENTS.md` does not exist — 
  report it and stop
- If either subagent fails or returns no output, 
  report it and do not present a partial review 
  as complete