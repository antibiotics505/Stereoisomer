# Windows 三臂快速先验

在新目录解压三臂小样。需要 x64 Windows、NTFS、Python 3.11+ 和 x64 .NET 9 运行时。下载后先将下面输出与随回执提供的**完整 ZIP** SHA-256 逐字符比对。包内 quick-kit.json 提供单文件摘要、两个程序集的生产源码指纹、UAT 双 SHA 和求解母样本标识。若要标识实际双模组安装包，分别对所安装的两个原包运行同一条 Get-FileHash，将各自摘要和已装 DLL 的摘要记到实机回执。这里的 ZIP 仅供验证工具使用。

~~~powershell
Get-FileHash .\ApparelFitCache-ThreeArm-Windows.zip -Algorithm SHA256
Expand-Archive .\ApparelFitCache-ThreeArm-Windows.zip -DestinationPath .\FitQuick
Set-Location .\FitQuick
py -3 quick_native.py --platform windows --rounds 2 --work C:\Temp\FitThreeArm01
~~~

一条命令完成六个新进程。正序为正式 UAT → 同程序 V4 → 候选 V5，反序为 V5 → V4 → UAT，每对顺序的随机种子相同。加长测试使用另一个新目录和 --rounds 8。UAT 使用其发布的逐槽文件后端与该版本的全局玩家目录。V4 和 V5 始终加载同一个 Runner.dll，两个存档根指向同一份模拟模组安装。程序检查 NTFS、操作系统和实际载入的系统 winsqlite3.dll；UAT 经原文件后端。每次都用关闭后的数据库或逐槽文件完整复制一份，工作目录独立于游戏安装。复制后 OS 页缓存未控制。firstMs 从首次构造到第一份可解码的几何，crossMs 使用同进程的新调用方实例。两个计时段都使用尚未计算地址的新槽对象；第一遍散点也各自首次计算地址，第二遍才沿用同一对象。装入见证、JSON 解析、JIT 进程启动及复制安装位于这些时钟之外。

## 相同负载及判据

每臂的初始 96 槽完全相同。64 槽取自与千万账本同规则扩展的公开 CPU 求解，每个真实存在的完整键取四个不同槽，包含面板及布片。另外 32 槽来自 4,015 个独立 CPU 求解中的 32 个独立键。程序从确定的初始安装读两遍，切换调用方实例，提交 24 个新槽，再重复发布并复开。三臂都验同一批几何原位、原始线格式和有序历史。cases/cases.json 提供选择后的完整键、原始字节文件与每行初始历史。逐槽次序保存在 raw.json 的 order。summary.json 的 byCohort 分开报告这两组的首轮与第二轮点读。两组的片段数不代表玩家衣橱的分布。

* 数据通过要求 96 个已知槽每次命中、24 个错键全部拒绝、24 次新提交、重复提交零额外打开写入端、第三个实例复开后 120 条收据的签名及有序 Recent 全部匹配。V4 的 schema 为 4，V5 为 5，V5 实际包含整数模板引用与独立内联值。程序、初始安装、平台或内容校验失败将退出，不产生通过汇总。
* 时间按前后序分别比较同一程序集的 V4 与 V5。summary.json 的 observedV5PointIncreases 列出首轮及第二轮点读 p95、p99、最大值逐项上升的顺序和原值。列表非空即记录尾延迟红项。空列表只代表这份小样未观察到回退。两轮快速测试每种顺序只有一个新进程，需保留原值；小样无法替代千万库或真实游戏帧。另列批量 ReadReceipts、首个 provider 结果、切档实例首次命中、新写、重复写、写前会话准备、CPU 及 RSS。
* Linux 仅供另行带标签的复跑。NTFS 的 allocatedBefore 使用卷的文件分配尺寸，对比的是相同 96 槽的小库。不要把小库除以样本数后外推到千万套。

## 真实首像素的观测条件

游戏请求时刻、完整结果可回绘和显示器桌面出现目标是三个不同时间点。实机使用同一次运行的请求/提交轨迹和有合成时间戳的 DXGI 捕获，共享 QPC 时基；须匹配进程、存档、pawn、装备实例和请求序号。提前冻结能区分旧完整 3D、目标 3D、原生 2D 及错误装备的参考图和人物掩码，保持角色可见且无遮挡，检查漏帧/遮挡及迟到状态。报告首个目标独有像素和整块目标首次完整两项。无宿主见证、参考不可区分或捕获缺帧时结论为待验。详见 WINDOWS_FIRST_PIXEL.md 和随证据提供的 first-pixel 源码小包。

## 从公开源码重建

准备当前两份公开候选源码和上一轮的大样本小包。令 large-kit 为大样本小包解压目录，corpus 为完整公开求解种子目录，seed-db 为该种子正常重放后关闭的 fits.sqlite3。完整种子的生成方法见同目录 CORPUS.md，生成时须与大包 kit.json 中 manifest_sha256 一致。下例在已安装 .NET 9 SDK 的构建机上运行，工作输出目录使用新路径。

~~~bash
T=core/tools/fit-cache-validation
python "$T/outfit_scale.py" --manifest "$CORPUS/manifest.json" --source-db "$SEED_DB" --work "$W/scale" --output "$W/scale.json" --compact-history --compact-receipt --tiers 8192 --samples-per-tier 768
python "$T/build_quick_native.py" --core core --caller caller --uat-core 00096011a00ba23bb57d876812c9c96cce39c1aa --uat-caller 3ab86c525808aba054471664f9f113f3bc1ee69b --large-pilot "$LARGE_KIT" --scale-corpus "$CORPUS" --scale-report "$W/scale.json" --kit "$W/quick"
~~~

构建端用两套真正的 provider 将相同 96 槽写入模拟安装，再由正式停机工具制作 V4 与 V5。大包只提供已公开的低复用样本及容量样本指纹。任何重建包均计算并发布它自己的 ZIP 摘要。

## 在本机核对衣橱复用率

停止游戏后，用能写临时文件的独立目录保存关闭且已经 checkpoint 的副本。SQLite 传主库文件，正式 UAT 传含 .fit 的目录。以下命令仅打印汇总；不需要传出键、收据、几何或存档。SQLite 行数与模板覆盖计算使用 Python 的本地 SQLite，正式三臂仍走上述 x64 受测程序。

~~~powershell
py -3 profile_closed_cache.py C:\FitQA\Copy\ClothingFitCache59\fits.sqlite3
py -3 profile_closed_cache.py C:\FitQA\UATCopy\ClothingFitCache59
~~~

excessRepeatFraction 为 (行数 − 不同完整键数) / 行数；rowsWithNonUniqueKeyFraction 为其所在键至少出现两次的行占比。前者可与千万套敏感性区间的相同字段对照。SQLite 另输出根据原始收据和停机打包规则可共享的行占比、已经存在的模板行占比、按行加权的可共享收据前缀长度。计数不扫描求解输入重新判定其当前有效性；UAT 先核已有文件的摘要、版本、epoch 与完整键。一个真实安装的这些指标仍不足以单独预测千万套最终尺寸。

## 公开 UAT 更新后的安装包证明

三臂 ZIP 的 SHA-256 为 f33b3e72910517fc9218967db65a801a34553d0a241cde90c16774cd4b2e5478。它保留了制作时的 UAT 提交标记 5126839。Ratkin UAT 后来前进至 3ab86c525808aba054471664f9f113f3bc1ee69b，变更文件为 Source/CarryWearHands.cs 和 UAT-CANDIDATE.json。实测重新签出当前 UAT 与同步候选 c62c940656b60587fc43452ffc2c85e49595d711，按原 .NET SDK 9.0.100 和编译路径重建。四个 UAT 生产源码输入、十二个候选生产源码输入、两套完整测试程序集及四份 deps/runtimeconfig 文件逐字节匹配。UAT 的 Runner.dll SHA-256 为 4acddc5ace6b0665e6e3b26bb536106cbafa88337dd418202fed7c63dc5ada28，V4/V5 共用程序集为 a51a26071e6d861764e45bc70f359847b122ee3d7a9beb7555280fa1e083a8ad。此前用该 ZIP 得到的存储小样结果仍对应这两份重编程序。完整游戏安装及 Windows 实机行为有各自的验证范围。
