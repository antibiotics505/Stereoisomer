# 小型存储复验

先将 FIT_QA_ARTIFACTS 明示设为一个**尚不存在的子目录**，其父目录须已存在，位于本人选择的临时位置。Windows 选择非 C 的本地 NTFS 卷；全程用同一个目录保存本次报告。没有默认盘符、安装步骤或游戏存档输入。包可以只读，包括存放在 C 盘的既有包。若 C 盘也禁止解压时写入，请直接解压到选定临时卷。在已解压包中运行一条命令。

~~~powershell
.\Run.cmd --artifacts "$env:FIT_QA_ARTIFACTS"
~~~

Windows 准备已安装的 Python 3.11+ 和 x64 .NET 9 Runtime。Run.cmd 直接调用已安装的 python.exe；可用 FIT_QA_PYTHON 指向它的完整路径。默认在 PATH 找 dotnet，可附加 --dotnet 指向其完整路径。工具用 Python -I -B -S 禁用用户环境、字节码及 site 初始化。依赖只有 Python 标准库、已封存的公开求解输出及托管测试程序集、系统 winsqlite3.dll。程序集会核对加载的 DLL 是否来自 System32。运行小样不需要 Git、SDK、网络、Pillow、NumPy、游戏程序集、桌面访问、控制窗口或管理权限。

Linux x86_64 使用 Python 3.11+、x64 .NET 9 Runtime 及系统 libsqlite3，使用同一份压缩包、同一组失败对照。显式给出该主机的临时目录参数。

~~~sh
python3 -I -B -S storage_pilot.py --artifacts "$FIT_QA_ARTIFACTS"
~~~

输入和运行时只读。Windows 入参先检查绝对路径、卷 GUID、NTFS 和重解析点，拒绝 C 的别名；子进程使用新的工作目录及临时、SQLite、CLI、诊断环境。程序不会设置卷 ACL。需要系统强制 C 只读时，请在已有只读挂载或受限账户环境运行；Windows 自身的预取、分页及终端日志不受此进程设置控制。输出需为当前用户专用目录，过程中避免其他进程替换目录。工作库在指定目录内创建，用完即删。崩溃留下的 scratch-* 也只在该目录，保留它可查故障。本机实测体积和主机边界见本次回执；没有写入玩家的模组或存档。

每次使用一个新的默认库，写入公开求解器在生成网格上算出的 64 个不同完整键（32 个面板、32 个片体）。每八个发出后由测试协调者等队列排空。新进程重发同一批，再用新的进程和存档根回读网格、完整键及逐条有序 Recent。另起独立临时库测试扣住后台事务后前台仍可发出、相同任务合流、另一任务取消并在重开后缺席。删掉成功 COMMIT 的返回时标、交换同一行前两个不同历史条目且保留原集合这两个负控均应以退出码 2 被相应断言拒绝。任一负控意外通过，整次复验失败。

result.json 记录宿主、实际 SQLite 库、页宽、64 个独立写入的有效样本量与前台返回/后台 COMMIT 分位；各阶段另有含整数时钟、队列、RSS 的 JSON。COMMIT 时点为 SQLite FULL 数据事务成功返回。firstPixelObserved=false、firstPixelTick=null；本包不测游戏、画面、首像素或玩家分布。原有双页种子、桌面环境及六轮对照已从此入口的依赖中移除。

## 上一入口的依赖核对

| 阶段 | 上一轮 cb47d87 | 本次入口 |
|---|---|---|
| 启动 | py 启动器；kit 和输出都要在非 C 的 NTFS 卷。E 只是示例 | 已安装的 python.exe，可位于 C；只有写入目标要求使用显式非 C 的 NTFS 临时目录 |
| 本地存储 | .NET 9 x64、系统 SQLite、两个各有 3,951 行的种子、公开求解样本 | 同一代运行时和原生数据库，64 个已解算输入，单个默认空库，不载入任何种子库 |
| 原始首像素 | 需要另编译的双仓 QA 探针、TSV、独立参考图；现场采集还要 C++/Windows SDK 和 DXGI | 运行包仅验证存储；结果将首像素标为空 |
| 构建 | .NET SDK、公开双仓、求解样本生成与哈希 | 开发者可重建；本地运行仅检查已封存的小包，无 restore/build |

## 公开构建复验

Linux 从冻结的公开生成器重新解算了 4,015 个有效输入。64 件入选样本的 70 个网格文件逐字节一致，槽位、收据和有序历史也一致；独立编译后，32 个帷幔样本（格式 15）的完整键发生变化。该生成器将加载的引擎程序集 MVID 计入这些键。同负载写入复验应使用封存的完整键和负载。

按回执取两仓候选。另行重编 QA 程序时，取已独立核对 ZIP SHA-256 的旧包。R12 包内的 write-kit.json 或本轮包内的 storage-kit.json 均可作为封存清单。新包带有清单及各输入 SHA-256。下面示例使用 R12 清单在 Linux 单独重编，构建临时文件放在所选构建工作卷。只用旧包的 64 项输入和清单；工作程序从两个源码仓重新编译。

~~~sh
T=core/tools/fit-cache-validation
python3 "$T/build_write_tail.py" --core core --caller caller \
  --sealed-cases "$R12/write-kit.json" --seal-sha256 38a886e03c503bba00d7c57bb1886dd48be2a64fc627d24b1c0ccb6537238abc \
  --kit sealed-worker
python3 "$T/package_storage_pilot.py" --base sealed-worker --out new-storage-kit
~~~

R13 作为输入时，改为已验包中的 storage-kit.json，使用该版本回执的清单 SHA-256。构建器检查清单、case 表及每个 body/source 的内容寻址文件名和实际字节；清单不匹配或输入被替换会在启动构建前被拒绝。两次封存应得到相同 cases/cases.json 哈希和完全相同的 blobs。保留原有 --manifest 选项供新的 4,015 项求解 sweep 选样。重新编译可能改变程序集 MVID 和完整键，接受同一运行时结果不等于重新生成了同一批完整键。运行时复验只使用包内固定输入。开发者重建需要 .NET 9 SDK、Python 及公开双仓；终端用户不需要这些构建输入。不同构建路径也可能改变 DLL 的字节哈希。

开发者可在 Linux 普通用户下用完整路径执行 `python3 -I -B -S storage_pilot_controls.py --kit /path/to/new-storage-kit --work /path/to/fresh-controls --dotnet /path/to/dotnet`，检查只读包仍能运行、缺参数/错误路径和损坏输入被拒绝。Windows 分支另会实际检验 C 盘目标被拒绝；受限账户无法创建链接时会标出该项跳过。
