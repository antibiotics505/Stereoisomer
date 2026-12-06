# Windows 原生 SQLite 小样

解压公开生成的 pilot 压缩包，在该目录运行。需要 64 位 Windows、NTFS、Python 3.11 或更新版以及 x64 .NET 9 运行时。输出目录必须尚不存在。程序校验包内 SHA-256、卷格式和实际载入的系统 winsqlite3.dll 路径。每臂在输出目录下建立私有模拟安装，原游戏安装无需参与。

~~~powershell
py -3 native_pilot.py --platform windows --rounds 4 --work C:\Temp\FitPilot01
~~~

每种负载依次运行上轮核心 V4、新核心 V4、新核心按重复量选用的停机布局（有可用模板时为 V5，全独立键时保留 V4），再反向运行。每臂单独重启进程。同一轮打乱样本的种子相同。进程首个 provider 结果含构造和首次读的 JIT；复制数据库会影响系统页缓存。两个模拟存档共享同一安装。在实际调用方校验每个面板/布片的输出字节、收据和有序写时历史，测量已有行点读、新槽发布及其重复发布。汇总单位为毫秒。几何点读含还原；单条收据计时含点页查询和解码。全体逐条历史通过批量公开接口复核新写。内存和 CPU 为整个工作进程，不能归到单帧。目录中保留了原始分布、每臂顺序以及关闭后的 NTFS 分配；20 ms 文件采样只给 WAL/SHM 峰值下界。

expanded 与千万扩容共用相同公开求解种子、造数规则和逐套变动历史。independent 另外包含独立生成网格的公开真实求解。kit.json 给出种子摘要、源码指纹和扩容设置。小样用于检验 API、Windows 动态库、NTFS 分配和本机点读开销。游戏调度、游戏真实首像素及玩家分布需要在 RimWorld 中测量。

源码构建入口为 build_native_pilot.py --help。Linux 对照明确传 --platform linux，保留原生库路径和运行时版本。输出 summary.json 中每项为最近秩 p50/p95/p99/最大值。新进程首读只有每轮一个样本，应同时查看逐轮原值。点读工作集是固定的抽样行，不代表整库随机热集。

另开一个未存在的临时目录运行只读安装小样。驱动校验相同 kit 的指纹，以当前 Windows 用户的真实 NTFS DACL 拒绝写入、创建和删除，并实测拒绝有效。它只处理自建安装，完成后恢复 DACL，删除模拟安装和两个空的玩家目录，留下 readonly.json。三种布局分别保留活动写入端静置时复制的主库、WAL 与 SHM，仅保留已关闭的主库，或使用空安装。每个玩家目录都检查所读几何的原始位、逐条收据的有序历史，以及新槽发布确实失败。既有数据库原生拒读会记录 SQLite 错误并报告 unavailable；已知行静默未命中会使小样失败。Linux 可用普通用户和 --platform linux 取得 POSIX 权限对照。

~~~powershell
py -3 readonly_pilot.py --platform windows --work C:\Temp\FitReadonly01
~~~
