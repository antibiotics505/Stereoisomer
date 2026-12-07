# Stereoisomer

A shared RimWorld 1.7 framework for race mods that use 3D pawn models. Stereoisomer provides runtime behavior; each race mod supplies its own characters, assets, and presentation. The framework does not add a race or replace pawns on its own.

[简体中文](#简体中文) · [日本語](#日本語) · [한국어](#한국어) · [Ratkin 3D](https://github.com/antibiotics505/1-Isorimyl-7-3D-neoratkinane)

## What it provides

- **3D pawn rendering.** Coordinates which renderer owns a pawn and where it should return to the game’s normal rendering path.
- **Apparel fitting and layering.** Uses declared slots and layers to fit supported clothing to the body and neighboring layers. Race mods provide the actual meshes and data.
- **Shared equipment and animation rules.** Provides reusable equipment attachment, contact, hand visibility and motion behavior so race mods can customize presentation without duplicating the runtime.
- **Preview support and fit-cache infrastructure.** Provides preview capture and storage primitives. The consumer mod decides how these surface in its UI; do not depend on a particular cache format.

## Install and develop

Requires **Harmony, IsoRim Waylith and IsoRim Project Z**. Load those before Stereoisomer, then load your consuming race mod. See the [exact dependency declarations](https://github.com/antibiotics505/Stereoisomer/blob/uat/About/About.xml). The [UAT source snapshot](https://github.com/antibiotics505/Stereoisomer/tree/uat) is for testing and reference, not an installable production release.

[Shared contracts and design](docs/architecture.md) · [Contributing and branch rules](CONTRIBUTING.md) · [Ratkin example and modder guide](https://github.com/antibiotics505/1-Isorimyl-7-3D-neoratkinane/blob/main/docs/modding-guide.md)

Report bugs or suggestions in GitHub Issues or at **stereoisomer505@gmail.com**. Include the game version, both mod versions, load order and steps to reproduce.

## 简体中文

Stereoisomer 是 RimWorld 1.7 种族 3D 化模组的共用前置，提供 3D 渲染、服装贴合与叠穿、装备挂载与动作配合，以及预览和适配缓存的基础设施。它不添加种族或模型；拉特金等种族模组自行提供资产和界面。安装时先加载 Harmony、IsoRim Waylith 和 IsoRim Project Z，再加载 Stereoisomer 与使用它的种族模组。

## 日本語

RimWorld 1.7 の種族 3D 化 MOD 向けの共通フレームワークです。3D 描画、衣服のフィットと重ね着、装備の取り付け、動作およびプレビューの基盤を提供します。種族やモデルは同梱しません。Harmony、IsoRim Waylith、IsoRim Project Z が必要です。

## 한국어

RimWorld 1.7 종족 3D 모드용 공용 프레임워크입니다. 캐릭터 렌더링, 의상 맞춤과 레이어, 장비 장착, 동작 및 미리보기 기능의 기반을 제공합니다. 종족이나 모델을 추가하지 않습니다. Harmony, IsoRim Waylith, IsoRim Project Z가 필요합니다.
