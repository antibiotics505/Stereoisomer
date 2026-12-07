# Contributing and releases

This workflow applies to the public source once a release is available. Before the first release, `main` contains public documentation; `uat` carries the approved public source snapshots. Neither is an installable release.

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

## Updating the branches

- **First candidate:** wait for both packages to be built and their identities and acceptance evidence to be checked. Put the approved public export in `uat` only. A GitHub UAT upload is not a production GitHub Release or a Steam Workshop publication.
- **Normal updates:** use a short-lived branch and pull request into `main`. Record the owning package, what changed, which checks ran and any compatibility impact. Cut a UAT candidate from a specific approved integration snapshot, never from uncommitted local files.
- **Candidate identity:** retain a release record with the supported RimWorld version, the tested build and package hashes, the two public source commits, and any difference between the public export and the build inputs. Do not claim that a public checkout can reproduce a binary until that has been verified.
- **Promotion:** after acceptance of the exact paired candidate and maintainer approval, advance `prod` and tag each approved version. Never put an unaccepted candidate or future changes on `prod`. Do not rewrite shared branch history or released tags. Revert with a new commit when needed.
- **Workshop feedback:** reproduce against the reported release when possible. Keep a small verified fix on its own review branch with regression evidence. Do not merge or publish it before maintainer approval. After an approved release hotfix, merge it back to the normal development line.
- **Public export:** start from a clean export, not a push of private Git history. Review the staged file list and redistribution rights. Keep credentials, player data, test evidence, prerelease model-production tools, intermediate assets and unapproved third-party files out of every public branch, including `uat`.
