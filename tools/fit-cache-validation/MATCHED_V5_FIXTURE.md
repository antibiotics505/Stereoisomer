# 同库配对与跨完整键负载账本

从 4,015 个独立公开 CPU 求解中按格式分层，固定种子取 512 个原件。每件生成 4 个等宽的合法槽位上下文，由真实缓存写入方逐条提交。抽查的两行有各自的完整键和槽地址，头部签名、支持标志、记录长度及当时的有序历史一致，收据字节仅在上下文的一个字符上有差异。完全相同的非空收据解码成同一槽，两种物理行需要两个合法槽。每对的主数据、可选基底和历史均引用相同物理对象。另一完整键配同一份计算结果是一种存储布局对照，游戏实际会产生多少相同结果还需实机样本。

生产写入方在默认布局创建 2,048 行，经停机工具压实到 V5，保留所有对象、行认证和菜单。每种原件的三个槽共享完整键，维护时进模板，一个等几何槽用单独完整键，保持内联。计时只读其中一对，额外两个模板槽让维护工具自行选择模板。模板/内联上下文标签的选择和写入次序分别打乱。两个读组各包含 256 个带基底的格式 5、200 个带基底的格式 15 和 56 个无基底的格式 15。两次独立造出的完整库均为 2,646,016 B，SHA-256 为 01ca60c8a3f176d1d02dc84e4960511a228d375b60e241cdd00aa6600edb3762。配对清单 SHA-256 为 b2880812e7b6bc4ee14d9f2216b42a4e6f8ec3cd12234986eb0ec11dd46652d3。

真实提供方重开验证 2,048 份面板位置/法线或布片完整线格式，每份有序 Recent 与预期等值。还原每份主体及所有存在的基底，与原求解样本逐字节相等。错键交换 1,024 次均拒绝。每个槽上的错纪元和错格式均拒绝。对复制品中的内联行和模板行分别移入另一行的有效认证，两条目标行均拒绝且收据消失，另外两条正常孪生行仍能命中。另将已合法存在但内容不同的历史替换到第三条行，旧认证也拒绝。故意要求完好行产生拒绝时检查器实际失败。本试验中的授权指完整键、槽与纪元的命中资格。实际文件系统访问控制需独立测试。

## 相同内容在低键复用下的实际存储

另以原始 4,015 个不同的实际键通过现行 C# 提供方读取。按求解器导出的完整位置和法线字节分组得到 3,869 种结果，重复余项 146 个。每组只有一种格式、一个原始归一化主体及同一对已存主体/基底 ID。按完整归一化主体分组也得到 3,869 种，所有实际保存的基底对应 5 种内容和 5 个物理对象。完整面板、重构后的布片头及余下全部数据、逐条历史均校验通过。公开模拟体型的数据不包含玩家衣橱的频率。

| 角色 | 行引用数 | 不同包 | 实际包内容 B | 各引用包长求和 B | 既有共享省下的重复包内容 B |
|---|---:|---:|---:|---:|---:|
| 主体 | 4,015 | 3,869 | 13,688,239 | 13,963,113 | 274,874 |
| 基底 | 3,644 | 5 | 22,455 | 15,690,165 | 15,667,710 |
| 历史 | 4,015 | 4,015 | 401,697 | 401,697 | 0 |

原低复用闭库 ext4 分配为 16,723,968 B。引用包长求和与实际唯一包长之差是既有重复内容节省。本轮新增磁盘释放为零。不同完整网格间的局部组件、近似相等、其他模组和未来负载应分别测量。

另在当前公开首方入口重新求解面板和布片。只加入不改变网格的外层定义，两个真实输入各自产生新完整键和独立行认证。面板两次的 3,072 B 顶点/法线完全相同，引用一个 48 B 主包和一个 195 B 基底。布片两次的 4,608 B 顶点/法线完全相同，引用一个 3,666 B 主包。每个新键首次发布一次，下一存档零补写。源码指纹和观测见 writer-identity.json、cross-key-packets.json、matched-fixture.json。

## 从两仓公开检出复跑

以下在 Linux、Python 3.11+、.NET 9 SDK 下使用新临时目录。已有公开求解导出时可直接使用现成 sweep/manifest.json 及其中引用的 blobs。storage_corpus.py 固定其历史公开求解器版本并在测试目录生成 4,015 行。writer_key_reuse.py 使用当前检出的实际求解器和键路径。

~~~bash
T=core/tools/fit-cache-validation
M=core/tools/fit-cache-maintenance
W=$(mktemp -d)
mkdir "$W/out"
python "$T/storage_corpus.py" --core core --caller caller --candidate --sweep 2240 --output-dir "$W/source"
S="$W/source/sweep"
python "$T/matched_fixture.py" --core core --caller caller --manifest "$S/manifest.json" \
  --work "$W/paired" --output "$W/out/matched-fixture.json"
python "$T/writer_key_reuse.py" --core core --caller caller --work "$W/writers" --output "$W/out/writer-identity.json"
mkdir -p "$W/low/ClothingFitCache59"
cp "$S/replay/candidate/direct/install/ClothingFitCache59/fits.sqlite3" "$W/low/ClothingFitCache59/fits.sqlite3"
python "$M/compact_store.py" "$W/low/ClothingFitCache59/fits.sqlite3" --layout prefix4
python "$T/cross_key_packets.py" --manifest "$S/manifest.json" --database "$W/low/ClothingFitCache59/fits.sqlite3" \
  --fixture-work "$W/paired" --writer-work "$W/writers" --writer-report "$W/out/writer-identity.json" \
  --output "$W/out/cross-key-packets.json"
~~~

使用 "$W/paired" 作为混合库的点读与 I/O 控制输入。文件分配和页缓存会随环境而变。本轮尚待 Windows、NTFS 及 RimWorld 实机读。
