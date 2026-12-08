# Cook with a locked prototype

A prototype is **locked** once the user approved how it looks: a prototype in the
app, or a mock shown in the thread. It is then the spec for what people see:
**keep the look, rewrite the wiring**. For the look, this outranks "throwaway"
and "rewrite it properly" in `/prototype`.

Each agent follows its own part.

## Handoff (parent)

A stage sees only what the handoff points at, so save the prototype first, with
its screenshots in a folder named after the handoff:

- a prototype in the app: committed on a throwaway branch; note the commit, the
  winning variant, and how to run it;
- a mock: its HTML file, in that folder;
- either way: a screenshot of every screen and state the user approved.

Then add `## Locked prototype` right under the task, with those paths and a
`### May differ` list: the changes the user agreed to, and the prototype's own
scaffolding (variant switcher, dev bar). Done when someone who never saw the
thread could tell what each screen must look like.

## Pre-review

Trace every value and control on the screenshots to real data. What has nothing
behind it goes into the plan as work to add. A plan that would change a locked
screen, for any reason, is a question under `### Needs the user`.

## Build and fix

Start from the prototype's own screens: carry over layout, components, styles,
and wording. Replace its fake data and stubbed state with real code, to the
repo's standards, including the loading, empty, and error states.

When the real data or API can't feed something on screen, add what is missing.
When that is more than this task should take on, stop and report it as an open
question. The screen stays as locked until the user agrees to a change.

## Review

Run the build and screenshot the same screens and states at the same size, with
fake or local data, into the same folder. Compare each pair by eye and list it
under `### Prototype fidelity` as `match`, `differs` (what), or `not compared`
(why). Each difference missing from `### May differ` is also a `### Spec`
finding.

## Report (parent)

Show the user each prototype screenshot beside the built one, and name every
screen that still differs or was not compared.
