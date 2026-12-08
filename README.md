# 画完就跑 · PCB / RTL 联调台

**嘉立创 × 地瓜丸**　将嘉立创 EDA 导出的板卡与本地 RTL 仿真接在一起。导入板卡包即可按位号检查引脚和网络，也可以选择两份修订，找出哪些引脚改了连接。画完就跑是地瓜丸 FPGA 教学平台的独立衍生工具。

**Windows x64 解压后双击「启动联调台.cmd」。** 内置模型、Python 和网页资源均随包提供。已有 v1.0 存档可直接在顶栏「打开存档」中恢复。[下载 Windows 版](https://github.com/bvsdehdshfbs300-debug/pcb-fpga-lab/releases/latest) · [看操作实录](https://github.com/bvsdehdshfbs300-debug/pcb-fpga-lab/raw/refs/heads/main/docs/evidence/演示.mp4) · [验收记录](docs/验收记录.md)

![联调台、板卡检查器与同步波形](docs/evidence/workbench.png)

## 从工程开始

1. 点「导入板卡包」，确认热点和端口映射后运行。点任一器件，可以直接查看相应网表与坐标原文。
2. 点「修订对比」，选择基准版与对照版。工具按网名比较引脚集合，列出新增、移除或更换的连接。展开某个网络即可读到两份 PADS 导出的原文和行号。这个对比可独立于仿真运行。
3. 需要观察逻辑响应时，选择 RTL 设计，操作板上输入，暂停或单步核对波形。「A/B 示例」提供一组可复现的改线工程。
4. 通过「记录 → 保存完整存档 ZIP」移交板卡、绑定、RTL 与输入事件。接收者点「打开存档」预览、运行，并核对重放轨迹。

![两版 PCB 的网表引脚对比](docs/evidence/revision-diff.png)

## 内置联调示例

| 案例 | 怎么试 | 应看到什么 |
| --- | --- | --- |
| 按键点灯 | 按下与松开 SW1，在 A/B 之间切换 | led_o 的波形相同，被驱动的灯从 D1 换为 D2 |
| 拨码真值表 | 依次改变 SW1 与 SW2 | 只有一个输入为 1 时，led_o 为 1 |
| 消抖与七段显示 | 注入抖动后保持按下，再释放 | 第四个稳定采样后只计数一次，七段按 seg_o 和 digit_o 显示 |

三个设计都使用持续运行的 RTL 进程。鼠标操作发送输入到已有模型。一次完整时钟占两个 1 ns 的 tick，网页把逻辑时间按适合人眼的速度呈现。这里使用 Verilator 两态采样。波形保留最近 4096 个半周期，完整输入记录保存在存档中。[RTL 与场景断言](examples/rtl/) · [仿真接口](sim/README.md)

## 接入自己的设计

- **已有板卡包**：点「导入板卡」，查看校验结果、热点和端口映射，确认后运行。故障示例可从错误目录取用。[板卡包与故障样本](examples/boards/)
- **从嘉立创工程开始**：在专业版打开对应 .eprj3，使用同一工程、同一块板导出原理图 PADS 网表、毫米坐标与整板 OBJ。项目提供同批次 CLI 导出器、手动导出流程，以及 A/B 工程、模型来源和坐标配置。[EDA 工程与操作步骤](eda/README.md)
- **更换 RTL**：在「配置」展开源码编辑器。当前运行器支持文档列出的单文件 top 端口和同步 RTL 子集。Windows 自定义编译使用 WSL2 Ubuntu、Verilator、g++ 和 make；Icarus 用于独立的批量回归。第一次可从现有案例改一行逻辑，再观察波形与灯如何一起变化。[工具链、接口与构建](sim/README.md)

板面、铜线和焊盘来自真实专业版导出。芯片、按钮和显示器使用按导出坐标放置的原创外观。原生工程中的 U1 采用 iCE40HX1K-TQ144 封装，随包参考板用于数字逻辑联调。板卡未经制造和电气签核。

## 从源码启动与复核

Windows x64 上已有 Python 3.10+ 时，可用以下命令从源码运行。Linux 的依赖见仿真说明。

```sh
python -X utf8 lab.py --open --port 0
python -X utf8 eda/check_exports.py
python -X utf8 -m unittest discover -s tests -v
```

完整测试需要 Verilator 和 Icarus。下载包使用随包运行时。校验文件列出下载包 SHA-256，发布页另附最终解压验收报告。[离线打包与校验](docs/离线发布.md) · [第三方组件](THIRD_PARTY.md)
