# Stereoisomer: shared runtime and consumer boundary

Stereoisomer owns behavior that more than one 3D race can use. The consumer owns species selection, asset references, skeleton and mount data, author configuration and its UI. The shared package must not import Ratkin classes, assets or rules for individual item names. Ratkin is a consumer, not a privileged runtime path.

## Source and contracts

- [Consumer contract manifest](https://github.com/antibiotics505/Stereoisomer/blob/uat/SharedCore/Contracts/ConsumerContractsV1.json): figure registration and ownership, apparel slots and fitting, preview capture, and fit-cache storage primitives.
- [Behavior contract manifest](https://github.com/antibiotics505/Stereoisomer/blob/uat/SharedCore/Contracts/BehaviorContractsV1.json): apparel contact policies, hand visibility, idle motion, inventory mounts and pose diagnostics.
- [Shared source](https://github.com/antibiotics505/Stereoisomer/tree/uat/SharedCore/Source) and [the consuming Ratkin design](https://github.com/antibiotics505/1-Isorimyl-7-3D-neoratkinane/blob/main/docs/design/architecture.md).

Manifests pin signatures used by the paired project; a public C# signature is not, by itself, a supported third-party plug-in promise. In particular, the registration used to wire a race into the framework is not an end-user modder API. Existing Ratkin add-ons should use the documented Ratkin facade. Cache files, host hooks and diagnostics can change between candidates.

## Design and acceptance

| Responsibility | Shared behavior |
| --- | --- |
| Rendering | Only the owner should submit the pawn’s 3D render. Leave unregistered pawns on the host path. Release state correctly across map, preview, and lifetime changes. |
| Slots and fitting | Distinguish slot occupancy from garment coverage and materials. Reuse an existing slot when its semantics suffice. Extensible rules must not depend on specific garments, body names or race IDs. Later layers should use the resolved shape of earlier layers. This is a design goal, not a claim that every multi-slot case is certified. |
| Pose and mounting | Keep attachment and visibility rules reusable while consumers provide assets and poses. Preserve native gameplay ownership and make held-to-stowed transfers visually coherent. |
| Preview and caching | Reuse the render path without relying on a live map for previews. Validate fits against their actual inputs; test menu-generated results across restart and native equip before making performance claims. |

For shared changes, check the owning package before editing; then test the exact Stereoisomer and Ratkin pair, including original behavior for a nonconsumer. Changes to author contracts require a compatibility check. See [release and branch rules](../CONTRIBUTING.md).
