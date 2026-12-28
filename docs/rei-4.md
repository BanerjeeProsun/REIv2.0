# Rei 4 roadmap

**Planning stage** · [Architecture Bible, Edition 4.0 (PDF)](Rei_Architecture_Bible_v4_0.pdf) · [Current release v3.0.0](https://github.com/BanerjeeProsun/REIv2.0/releases/tag/v3.0.0)

Rei should work where you already are in Windows. Press a key or speak, see what Rei understood, and keep working in the same application. A small indicator can expand into a choice, a preview or a result. Settings, permissions and recovery stay available on demand.

The version number on the bible identifies the design. The current package remains at 3.0.0 and the Flutter build is 3.0.0+1. There is no scheduled Rei 4 release. Every milestone below is proposed.

## How the system fits together

```mermaid
flowchart TD
    W[Windows events and device state] --> C[Scoped context]
    U[Voice, keyboard or selection] --> I[Interaction]
    C --> I
    I --> P[Interpret or ask for clarification]
    M[Approved local memory] --> P
    P -->|Answer or choice| S[Temporary surface]
    P -->|Typed proposal| A[Policy and approval]
    A -->|Authorized operation| E[Windows adapter]
    E --> V[Observe and reconcile]
    V --> S
    V --> J[Minimal local receipt]
```

Keep the existing repository and introduce one end-to-end path at a time. Retain native Windows helpers, the Python core, reusable Flutter assets and regression tests. Replace the page-driven interaction model and split task ownership out of the bridge. Benchmark Flutter against a native prototype before committing to a toolkit change.

## Milestones

| Stage | Proposed outcome | Required evidence |
| --- | --- | --- |
| M0 | Establish baseline and test the workflow | Reproducible build, fixture set, user observations and component decisions |
| M1 | One live battery check without a model | Correct reading or unavailable status, lock handling and clean shutdown |
| M2 | Open a chosen app and move a reviewed window | Stable target identity, cancellation, no duplicate effects and observed results |
| M3 | Quiet desktop surface and push-to-talk | Keyboard parity, focus retention, accessible review and bounded microphone lifetime |
| M4 | Resolve the current window and evaluate saved layouts | No silent retargeting, explicit preview and safe partial recovery |
| M5 | Consider an invitation-only pilot | Signed clean install, rollback, privacy review, performance evidence and support readiness |
| M6 | Answer questions about an explicit selection | Scoped inputs, source references and abstention when evidence is missing |
| M7 | Add chosen project memory and reviewed routines | Expiry, erase, step-level verification and recovery |
| M8 | Evaluate reminders, suggestions and optional model packs | Reliable delivery, opt-in behavior and measured resource costs |

## How work will be accepted

Each delivery card in the PDF has an automated test specification marked **A** and a hands-on check marked **H**. The tests are planned. A milestone closes only against an identified build with recorded results, limitations and a way back to the last compatible version.

The initial pilot would target Windows 11 x64, English input, a standard user account and ordinary desktop windows. The wider architecture can grow beyond that scope. Capabilities such as cloud processing, unattended actions and persistent personal memory require separate review.

The [earlier bible](Rei_Architecture_Bible_v3_1.pdf) and [release history](../CHANGELOG.md) remain available. A future prerelease will receive its own package version, release notes and tag once a tested artifact exists.
