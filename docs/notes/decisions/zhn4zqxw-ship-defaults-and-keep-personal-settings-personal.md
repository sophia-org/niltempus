---
id: zhn4zqxw
date: 2027-01-01
kind: adr
status: accepted
tags: [adr]
---
# Ship defaults and keep personal settings personal

## Context

The [desktop profile](../../../profiles/desktop.kdl) names one computer's
monitors and graphics cards, one home directory and one browser. The
[protected login](../../../tools/pull-login/README.md) is compiled for one
account on Void. On a laptop the profile falls back to a single screen and the
wallpaper image does not show.

## Decision

Niltempus ships settings that suit any computer and user. Each user's choices
live in `~/.config/sophia/desktop.kdl`. Any tool may write that file, including
a dotfile manager with a section for each machine. Niltempus does not depend on
one.

Three rules apply to the personal file.

- It changes only what it mentions. Everything else follows the release.
- It cannot grant a permission, start a new component or open a device.
- A mistake in it never prevents a login.

Click to focus and a solid bar are the defaults. The first systemd distribution
is Arch.

## Alternatives

A profile for each computer needs no Sophia change, but every computer then
needs its own release and review. Letting the personal file replace the whole
profile would let any program that can write a dotfile give itself access.

## Consequences

Sophia's reader for this file accepts only wallpaper today and has to grow. The
existing two-monitor desktop must move its settings into a personal file
before a release drops them.

## Acceptance and connections

niltempus accepted the direction, the two defaults and the scope of Void plus
one systemd distribution on 1 January 2027, and approved
[the plan](../plans/utb3z9do-make-niltempus-installable-by-anyone.md). Arch was proposed in that plan.
