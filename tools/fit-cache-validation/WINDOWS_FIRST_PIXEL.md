# Windows 首像素与旧帧校准

使用 Windows 10/11 的 x64 Developer PowerShell（Visual Studio C++ 工具链和 Windows SDK）、Python 3、Tk、Pillow 和 NumPy。测试窗口及游戏使用未旋转的 SDR 物理输出。采集程序仅保留指定人物区域。实机照片、游戏程序集、存档、屏幕数据和 TSV 都留在本机。压缩包只提供公开源码和脚本。

**一、先校准。** 在空目录解压，关闭覆盖层，允许图形测试窗口保持前景，在主监视器上运行。第一条也可在 Linux CI 运行，第二条真正构建并穿过 Windows SDK、DXGI 和桌面合成器。任一条失败都保留本地输出查原因。

~~~powershell
py -3 -m pip install Pillow numpy
py -3 first_pixel.py --self-test --output ci-controls.json
py -3 calibrate_first_pixel.py --out C:\FitQA\calibration-01
~~~

校准先显示旧色和目标色，必须通过。第二段将同旧色的小窗口盖在同一坐标，仅看像素会漏掉；必须因 Z 序遮挡失败。校准只验证工具链。固件覆盖面、游戏内绘制的界面或只持续于两次检查之间的遮挡仍需人工核对，任何未知像素或缺帧均使转场无法验收。

**二、跑实际配对。** 将包内 `qa-source\Clothing59.cs` 与 `qa-source\PixelWitness.cs` 用在一份独立 QA 调用方构建中，前者替换同名源，后者加入项目。对其他提交用 `py -3 pixel_witness.py --caller 调用方仓库 --out 新目录` 生成它自己版本的两份源。使用与正常构建相同的游戏、装备实例、摄像机及独立临时模组目录。给每次游戏进程新建一个输出路径，并在**启动游戏以前**设置环境变量。

~~~powershell
$env:FIT_PIXEL_WITNESS = 'C:\FitQA\outfits-run01.tsv'
# 从这个 PowerShell 启动实际测试游戏，让进程继承环境变量。
Get-Process RimWorldWin64 | Select-Object Id,MainWindowTitle
.\capture_first_pixel.ps1 -OutputDirectory C:\FitQA\rapid-01 -GameProcessId 1234 -X 850 -Y 450 -Width 160 -Height 200 -Seconds 15
~~~

换成真实游戏 PID 与本机物理坐标，采集开始后聚焦游戏。保留整个人、头饰、旧和新装备均可判别的区域；游戏保持相同姿势。分开采集稳定的原生2D、上次合法3D、目标3D及错误/迟到装备作独立参考，再采集 A→B→C、取消B、切档、无旧帧首次出现，最后多开一秒供宿主写出水位。每组额外做一次故意盖窗、一次错误装备和一次选择旧 request 的反控。参考和掩码须先固定。

~~~powershell
py -3 first_pixel.py --capture C:\FitQA\ref-old --extract 5 --output old3d.png
py -3 first_pixel.py --capture C:\FitQA\ref-native --extract 3 --output native.png
py -3 first_pixel.py --capture C:\FitQA\ref-final --extract 6 --output target3d.png
py -3 first_pixel.py --capture C:\FitQA\ref-wrong --extract 4 --output wrong.png
py -3 first_pixel.py --capture C:\FitQA\rapid-01 --full-mask --output mask.png
py -3 first_pixel.py --capture C:\FitQA\rapid-01 --spec audit.json --output result.json
~~~

把此次本地 TSV、四张参考 PNG 和 mask 放到 audit.json 的相对路径下。先从游戏核对 pawn 和装备实例 ID，再从 TSV 选目标 request。将下例的假 ID 换成真实值；`endFrame` 是该转场审定的最后一个采集帧。对于切档或第一次出现没有可沿用的 3D，将 `allowedBefore` 置为 `["native"]`。撤消后若刚显示的 A 保持合法则用 `["old3d"]`。

~~~json
{"witness":"outfits-run01.tsv","mask":"mask.png","channelTolerance":0,
 "references":{"old3d":"old3d.png","native":"native.png","target3d":"target3d.png","wrong":"wrong.png"},
 "phases":[{"name":"rapid","request":12,"targetRequest":17,"actor":228,"expectedItems":[403,427],
            "endFrame":84,"allowedBefore":["old3d"],"target":"target3d"}]}
~~~

`firstTargetPixelMs` 是从实际请求开始到目标特有像素首次出现的桌面合成时间，`firstCompleteMs` 是整块判别区域首次成为完整目标的时间。提前出现正确截图、挂着旧发布、不同进程/存档/装备、在一个窗口采集中换 PID、目标无法和旧图分辨、受保护/积帧/未出现新画面、后续退回旧状态，均不能取得验证通过。缺失实际宿主旁证时可显式选 `--pixels-only` 并提供 phase 的 `eventQpc`，最终通过状态为 null。该入口不声称测量物理面板发光时间。
