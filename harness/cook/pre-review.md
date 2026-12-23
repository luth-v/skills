# Cook pre-review

The handoff is a **proposal**: nothing is built yet. Read anywhere you need to;
write only the handoff.

## Pass 1: verify the facts

Take every entry in `## Claims`, plus any fact the plan rests on that the list
misses. Go to the source: this repo, sibling repos, tickets, vendor docs,
production logs and metrics (read-only). Measure a count, rate, or size, and
look at the peak where an average would hide it.

Mark each claim:

- `confirmed`, with what shows it (`path:line`, command, doc name, query);
- `wrong`, with what is true instead;
- `unchecked`, with why.

The production database needs the user's yes: write the read-only query you want
under `### Needs the user`. Numbers and rows from production go under
`### Private evidence`, which is never published; elsewhere, refer to them
without the values.

## Pass 2: stress the design

Load `/thermo-nuclear-code-quality-review` and turn it on the proposal. Then ask
one deep-module question of it: does the new behaviour sit behind one small
interface, or does it leak into every caller?

Also stress-test `## Verification plan`: confirm the tier (`T0`–`T3` per
`~/.agents/AGENTS.md`) fits the risk, verify concrete interactive changed
scenarios (happy + error) and at least one untouched sibling/flag-off neighbor
are named, and confirm it uses isolated local infra (flagging any missing local
runner as an expected `UNVERIFIED` gap rather than pointing at remote dev/staging).

## Rewrite the handoff

Put what you found into the plan itself: the builder reads only the handoff. A
`## Scope` section outranks you: what falls outside it goes under
`### Seen, not acted on`.

Each call you made that a person might make differently goes under
`### Assumed decisions`: what you chose, the alternative, and why.

## Gate

`### Needs the user` holds only open questions of these four kinds:

- a key fact is wrong enough to change the approach, or can't be checked;
- people using it would see something nobody agreed to;
- the choice is hard to undo, or changes data or money;
- another team is affected.

A blocker you could settle in the plan is settled, not asked. Start the section
with one line saying what changes for users. Write each question in plain words
with your recommendation.

End your reply and the handoff with exactly `GATE: ASK` when that section has a
question, else `GATE: CONTINUE`.
