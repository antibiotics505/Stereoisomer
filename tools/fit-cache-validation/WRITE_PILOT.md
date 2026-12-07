# Windows 小样复验

本页归档上一轮含桌面观察的包。当前小型存储复验使用单个默认库，入口见 [STORAGE_PILOT.md](STORAGE_PILOT.md)。

将小样解压到非 C 的 NTFS 卷，例如 E 盘。需要 64 位 Windows、Python 3.11+ 和 x64 .NET 9 Runtime。下面是完整的存储对照入口，参数必须是新目录。

~~~powershell
.\Run.cmd E:\FitQA\write-01
~~~

入口校验包内文件，指定当前测试的临时目录，依次复跑空库和两份已封存的小库。两份小库各含相同的 3,951 个不同完整键，页尺寸分别为 4 KiB 和 1 KiB。每臂用同一批 64 个不同键写到 4,015 行，用新进程重复写和跨档读回；第二轮交换页尺寸启动顺序及键顺序。正常提供器使用系统 winsqlite3。用输出中的已加载模块、文件系统、频率、原始时间戳和各臂校验结果确认执行环境。空间实验的两个页尺寸都曾在 Linux 写尾门槛失败。数据取自公开求解器对生成几何的解算；玩家实际穿戴频率须另外观测。

主结果是工作目录内的 `result.json`。前台计时包住一次发布请求；后台分别记录开工、进入 SQLite COMMIT、COMMIT 成功返回、队列完成，二者可重叠。FULL 提交回执由另一进程重开校验。驱动器物理刷盘的完成时间需要硬件观测。存储进程的首像素字段为空。测试详情见 WRITE_TAIL_NATIVE.md。

## 同一命令取得游戏内结果

在已有**独立 QA 游戏构建**、固定镜头及参考图时，增加一个本机 spec 参数。这条命令先采游戏，再运行存储基准，避免两者争抢同一块盘。

~~~powershell
.\Run.cmd E:\FitQA\live-01 E:\FitQA\scene\phase.json
~~~

用包内 qa-source/core 与 qa-source/caller 的同名源构建双仓的独立测试副本；其中 WritePixelTrace.cs 和 PixelWitness.cs 须纳入编译。在新进程启动前给 FIT_WRITE_WITNESS 和 FIT_PIXEL_WITNESS 分别设置非 C 盘上尚不存在的 writes.tsv、outfits.tsv 的完整路径。测试模组和观察输出都放在测试卷。保留项目正常的程序集引用。QA 重编会改变 MVID；暖机和实测应使用同一组 QA 程序集，另行记录实际穿戴完整键的重复率。需要现有的 RimWorld 和模组资产。源文件只增加旁证，原分支的游戏及安装包没有打入探针。需要从其他提交生成对应副本时，以这两个仓库为输入运行 write_pixel_overlay.py。Linux 中两个公开托管测试宿主已分别编译和执行核心写路径及穿戴展示路径；完整 Windows 游戏双包须用实际项目编译。

采集模式还需要 VS 的 x64 C++ Developer PowerShell、Windows SDK、已安装的 Pillow 与 NumPy。先用稳定穿戴得到 old3d / target3d / native / wrong 的独立参考图，固定掩码。game-tools 目录含校准工具。屏幕坐标是未旋转 SDR 输出的物理像素。按本机情况替换以下参数，尤其是游戏 PID、人物与装备实例号。开始后聚焦人物，做一次换装，在结束前留出稳定目标帧。图像和追踪数据留在本机。

~~~json
{"record":{"gamePid":1234,"x":850,"y":450,"width":160,"height":200,"seconds":12},
 "witness":"outfits.tsv","writes":"writes.tsv","mask":"mask.png",
 "references":{"old3d":"old.png","target3d":"target.png","native":"native.png","wrong":"wrong.png"},
 "phases":[{"name":"equip","request":"auto","actor":228,"expectedItems":[403,427],
            "allowedBefore":["old3d"],"target":"target3d","endFrame":"last"}]}
~~~

已有采集时，把 record 替换成 `"capture":"已采集目录"`。若有停机时取得的另一份真实小库副本，可以另加 `"closedStore":"stopped/fits.sqlite3"`；报告增加完整键数、总行数及重复比例。预先确认它与所要研究的穿戴人群一致；关闭库才可扫描。它的分布与现场成功关联的观测数分别记录。仍在游戏里写的库不可同时用作此副本。

每个 phase 必须对应同一进程、同一游戏会话、人物、穿戴版本、装备实例、最终展示稿依赖的槽地址、完整键与格式。候选写入还要通过队列世代和后台事务验证。快速多次换装可明确指定 request、targetRequest、endFrame；遇到多个发布请求时，从 writes.tsv 选该件服装的 writeOperation。自动选择仅限一次可唯一识别的穿戴。选择首次出现时，按独立参考把 allowedBefore 设为 native。高复用或已经缓存的装备可能没有新数据事务，此时不能送入首次写验收。

game-write-window.json 单列整个捕捉窗口内有穿戴来源的全部写入，包括合并、拒收、取消和未完成数，各分位带样本数。这样只选最终可见的装备也不会漏报其他写入的尾部。game-writes.json 给出从前台写发出到第一个目标特有桌面像素、前台返回、后台 COMMIT 返回的独立耗时，及 COMMIT 调用耗时。首像素由实际 DXGI 桌面时钟和已核对的目标发布共同判定，先显示后写可得负值。它描述合成器上的首像素。桌面缺帧、遮挡、2D 闪回、错误人物或装备、取消写、错键、跨进程、缺 COMMIT 或缺水位均使复验失败。保留多次真实低复用换装的观测数及逐次原始值；单次无法估计总体尾部。WRITE_TAIL_NATIVE.md 列出存储负控。另附行级历史与认证的 Linux 证据。

用给定小样作本地工具校验时，`py -3 -B game-tools\write_pixel_controls.py --output E:\FitQA\controls.json` 会运行四组能成功和十七组必须拒绝的生成用例。这些数据仅用于验证判定逻辑。

从公开源码重建整套入口时，先用 build_write_tail.py 生成含两份种子的存储包，再执行下列命令。

~~~sh
python core/tools/fit-cache-validation/package_write_pilot.py --base storage-kit --core core --caller caller --output write-kit
~~~
