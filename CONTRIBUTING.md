# Contributing and releases

This workflow applies to the public source once a release is available. Before the first release, the public branches contain documentation only.

| Branch | Purpose |
| --- | --- |
| `main` | Default integration branch and public documentation. |
| `uat` | A specific candidate for acceptance testing. Passing tests on another build does not apply here. |
| `prod` | Created with the first approved release. Points only to an approved, released commit. |

Use a short-lived `fix/*` or `feature/*` branch and a pull request. Include scope, reproduction or motivation, and evidence from relevant checks. A fix ready for review is not a release. Do not merge a community-reported fix without the maintainer's approval.

## Package ownership

Keep shared contracts and cross-race runtime here. Put race-specific integration and assets in the corresponding race mod, such as [Ratkin 3D](https://github.com/antibiotics505/1-Isorimyl-7-3D-neoratkinane).
For a change across both repositories, link the companion change and test the exact pair. At release, record both commits or tags and the supported game version; do not assume that two versions tagged independently are compatible.

## Feedback and public contributions

For bugs, link the original report when public, explain what happened and what was expected, and document how the fix was verified. Mention any game versions, configurations, or affected mods you could not test. Do not upload personal data, private assets, or unrelated build artifacts.
