---
id: ae6xvjl5
date: 2026-12-29
kind: adr
status: accepted
tags: [adr, puredarwin]
---
# Keep the Niltempus desktop on PureDarwin

## Decision

Accepted on 29 December 2026 for disposable desktop development.

Run the [Niltempus profile](../../../profiles/desktop.kdl) on Sophia with
Hagia for layout, Bemenu for launching applications and Lom for the panel.
Keep the scroller layout and familiar bindings. Adapt the parts that assume
Linux, starting with a disposable ARM64 guest on an Apple silicon Mac.

Treat PureDarwin applications as a separate compatibility question. Try one
AppKit application through Sophia's X11 server before investing in another
display backend. Keep Argon available in a separate image as a reference
for guest input, application behaviour and display problems.

## Why keep these components?

A user should be able to press Super+L and get the same column movement
on either system. Hagia already implements that policy over Sophia's WM
files. A first demonstration can use two synthetic surfaces while work
on application and shell pixels continues independently.

[Argon starts its own Wayland compositor and window manager](https://github.com/PureDarwin/PureDarwin/blob/main/src/Userspace/Argon/argon-session/argon-session).
Using its Dock or menu bar as trusted Sophia components would require
adapting their lifecycle, input and access to application information.
Sway also supplies a compositor. An Xfce panel might draw as an X11 client,
but drawing a window alone gives it no Sophia shell grant or reserved edge.
Choose one of those desktops if reproducing its user experience becomes
the goal. None removes the need for Sophia's Darwin Session and display
support.

## Consequences

Niltempus owns the guest profile, component builds and tests combining
these clients. Each client owns its platform fixes. Sophia owns generic
Session, Engine, input and presentation support. Keep authority in Session,
application identity out of the WM, and platform APIs outside Engine.
Use the existing shared 9P core. Any public contract change requires
matching C and Rust SDK changes in their own repositories.

The costs include a portable Hagia build, an authenticated Darwin launch,
and a usable CPU presentation path for shell components. The installed
Linux profile remains unchanged. Revisit the choice if a real client trial
shows that a required desktop function cannot be provided under these
contracts.

## Related work

The [implementation plan](../plans/qv6bqrkv-bring-niltempus-to-puredarwin.md)
defines the first proof and later decisions. The [starting evidence](../investigations/uykok5x2-puredarwin-desktop-starting-evidence.md)
separates completed experiments from planned integration. This decision
does not change the supported release targets.
