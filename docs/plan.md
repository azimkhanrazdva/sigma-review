# Plan

**Goal:** a reviewer of a Sigma rule sees the effect of a change and not only its lines.

- [x] **1. Script** (`review.py`): find the changed rules, run the three tools, write one report.
- [x] **2. Only what is new**: compare with the commit where the branch began, and leave out old exclusions.
- [x] **3. Action** (`action.yml`): inputs go to the script as environment variables, never into the shell text.
- [x] **4. Tests**: small git repositories, and the action itself in CI, once passing and once stopping the job.

## Later

- A comment in the pull request that is updated with each push.
