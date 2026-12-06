# 画完就跑 · PCB → FPGA 虚拟实验台

同一份 RTL，为什么改个版就亮了另一颗灯？打开工作台，按住 SW1，A 版的 D1 亮。切换到 B 版，工作台重放相同输入，这次亮的是 D2。点击灯可以沿串联电阻回到嘉立创导出的网络，拖动波形可以查看那一拍的按键与输出。

**Windows x64 解压后双击「启动实验台.cmd」即可运行三个案例。** 发布包包含 Python、三个由 Verilator 编译的原生模型和网页资源。运行内置案例时可以断网。[下载 Windows 版](https://github.com/bvsdehdshfbs300-debug/pcb-fpga-lab/releases/latest) · [看 68 秒实录](https://github.com/bvsdehdshfbs300-debug/pcb-fpga-lab/raw/refs/heads/main/docs/evidence/演示.mp4) · [验收记录](docs/验收记录.md)

![工作台中的实物比例 PCB、器件检查器和同步波形](docs/evidence/workbench.png)

## 第一次打开

1. 解压全部文件并启动。浏览器会打开本机端口，关闭启动窗口即可结束服务。
2. 在「按键点灯」中按住、松开板上的 SW1。点击 **改线对照**，选择相同 tick，比较两块板上 D1、D2 的实际状态。弹窗会分别运行 A/B 模型并核对输入、绑定、RTL 和轨迹。
3. 选择 D1 或 D2，点击检查器里的网表原文。在 A 版可以从 D1.A 沿 LED1_ANODE、R1、LED_OUT 追到 led_o。B 版的 LED_OUT 经过 R2 到达 D2.A。
4. 切换到「消抖」案例，注入抖动，查看 key_i、stable_o 和 count_o。连续四个相同的上升沿采样才确认新的按键状态。暂停后拖游标可查历史，「从此续跑」会重建输入前缀并另开会话。
5. 点「记录 → 保存完整实验 ZIP」。助教在另一份工作台里打开「记录」，选择存档，先可查看 RTL，再点「运行此存档并核对波形」。板卡、绑定、RTL、输入事件和 VCD 随实验移交，工具会重新计算并比较轨迹。

## 三个可操作的实验

| 案例 | 怎么试 | 应看到什么 |
| --- | --- | --- |
| 按键点灯 | 按下与松开 SW1，在 A/B 之间切换 | led_o 的波形相同，被驱动的灯从 D1 换为 D2 |
| 拨码真值表 | 依次改变 SW1 与 SW2 | 只有一个输入为 1 时，led_o 为 1 |
| 消抖与七段显示 | 注入抖动后保持按下，再释放 | 第四个稳定采样后只计数一次，七段按 seg_o 和 digit_o 显示 |

三个实验都使用持续运行的 RTL 进程。鼠标操作发送输入到已有模型。一次完整时钟占两个 1 ns 的 tick，网页把逻辑时间按适合人眼的速度呈现。这里使用 Verilator 两态采样。波形保留最近 4096 个半周期，完整输入记录保存在存档中。[RTL 与场景断言](examples/rtl/) · [仿真接口](sim/README.md)

## 接入自己的设计

- **已有板卡包**：点「导入板卡」，查看校验结果、热点和端口映射，确认后运行。故障示例可从错误目录取用。[板卡包与故障样本](examples/boards/)
- **从嘉立创工程开始**：在专业版打开对应 .eprj3，使用同一工程、同一块板导出原理图 PADS 网表、毫米坐标与整板 OBJ。项目提供同批次 CLI 导出器、手动导出流程，以及 A/B 工程、模型来源和坐标配置。[EDA 工程与操作步骤](eda/README.md)
- **更换 RTL**：在「配置」展开源码编辑器。当前运行器支持文档列出的单文件 top 端口和同步 RTL 子集。Windows 自定义编译使用 WSL2 Ubuntu、Verilator、g++ 和 make；Icarus 用于独立的批量回归。第一次可从现有案例改一行逻辑，再观察波形与灯如何一起变化。[工具链、接口与构建](sim/README.md)

板面、铜线和焊盘来自真实专业版导出。芯片、按钮和显示器使用按导出坐标放置的原创外观。原生工程中的 U1 采用 iCE40HX1K-TQ144 封装，本版供逻辑教学使用；板卡未经制造和电气签核。

## 从源码启动与复核

Windows x64 上已有 Python 3.10+ 时，可用以下命令从源码运行。Linux 的依赖见仿真说明。

```sh
python -X utf8 lab.py --open --port 0
python -X utf8 eda/check_exports.py
python -X utf8 -m unittest discover -s tests -v
```

完整测试需要 Verilator 和 Icarus。下载包使用随包运行时。校验文件列出下载包 SHA-256，发布页另附最终解压验收报告。[离线打包与校验](docs/离线发布.md) · [第三方组件](THIRD_PARTY.md)
