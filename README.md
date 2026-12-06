# Stereoisomer

Stereoisomer is a shared RimWorld runtime for race mods that render pawns in 3D. It is a dependency, not a race mod; each supported race mod supplies its own integration and assets.

## Companion mod

[1-Isorimyl-7-(3D)-neoratkinane (Ratkin 3D)](https://github.com/antibiotics505/1-Isorimyl-7-3D-neoratkinane) uses Stereoisomer. They are distributed separately; the matching versions will be listed at release.

## Release and feedback

There is no downloadable production release here yet. Installation, version compatibility, and documented extension points will be published with the first release.

When reporting a shared-runtime issue, include the game version, the Stereoisomer version, the dependent race mod and its version, and the shortest reproduction you have.

See [Contributing and releases](CONTRIBUTING.md) for the branch workflow and package ownership.

## UAT source snapshot

This branch contains the public runtime source snapshot paired with the current test build. See [candidate fingerprints](UAT-CANDIDATE.json). The GitHub snapshot is not an installable mod and does not include the complete build inputs, third-party game assemblies, model assets, or private verification tools. The packaging receipt identifies internal test binaries; it does not certify a build from this public checkout.

This is not the first production release.
