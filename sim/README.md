# RTL 仿真与复跑

Windows x64 发布包中的三例可用本机 Python 直接启动。每个会话持有一个由对应 RTL 编译的独立进程，按键、拨码、连续运行和单步通过同一进程的标准输入送入。运行器启动时核对清单中的 RTL、C++ 驱动和模型程序 SHA-256。工作台使用 Verilator 的两态值。

| 工程 | 操作 | 可观察结果 |
| --- | --- | --- |
| logic | 按下和松开按键 | led_o 跟随 key_i，spare_o 恒为零 |
| switch | 分别改变按键、拨码 | 两个输入相异时点灯 |
| counter | 输入抖动，然后持续按住 | 第四个稳定上升沿确认按下，count_o 加一并显示个位；持续按住只计一次；松开也需四个稳定采样 |

## 用户 RTL

Windows 使用默认的 WSL2 Ubuntu，Linux 使用原生工具。开发和验证环境为 Ubuntu 24.04、Verilator 5.020、Icarus 12.0、G++ 13。需要选择其他 WSL 发行版时设置环境变量 `PCB_LAB_DISTRO`。在 Ubuntu 终端安装工具：

```sh
sudo apt-get update
sudo apt-get install verilator iverilog g++ make
```

从 `examples/rtl/logic.v` 开始修改。当前支持单文件、同一 `top` 接口的组合或上升沿同步设计。模型编译时读取 Verilator 展开的端口表，核对名称、方向和宽度。用 UTF-8 保存文件。当前版本支持的接口如下。

| 信号 | 方向与宽度 | 约定 |
| --- | --- | --- |
| clk_i | 入，1 位 | 每周期一次上升沿；会话驱动 |
| rst_i | 入，1 位 | 高有效同步复位 |
| key_i、sw_i | 各入，1 位 | 按键与拨码 |
| led_o、spare_o | 各出，1 位 | 两路 LED 网络 |
| seg_o、digit_o | 出，7 位和 1 位 | bit0 对应 a 段，bit6 对应 g 段；单个位选，高有效 |
| count_o、stable_o | 出，4 位和 1 位 | 提供给波形检查器的计数值、消抖状态 |

新 RTL 首次运行会生成本地二进制，默认缓存于系统临时目录的 `pcb-fpga-builds`。缓存键含 RTL、运行器源码、工具版本和接口版本。受支持语法排除文件访问、系统任务、延时、外部模块引用和 DPI。请在本机使用自己信任的 RTL。

## 波形时序

1 tick 为 1 ns，完整时钟周期占 2 tick。启动时运行器在用户时间轴之前施加一次同步复位，再于 tick 0 采样。每个事件获得递增序号与开始 tick。运行器先在低相设置输入并求值，再在上升沿后采样。同一事件可推进 1–256 个周期。

记录中的 `trace_sha256` 覆盖从 tick 0 起的全部半周期。参与散列的 10 个信号按 `sim/session.py` 中 `SIGNALS` 的顺序编码，每一值占一个字节。`run.json` 同时记录 RTL、板卡和绑定哈希、工具版本、输入和每次推进的周期数。重播从复位状态按序重新求值，并分配新 run_id。

为控制内存，交互 VCD 和工作台保留最新 4096 个半周期，快照的 `history_start` 标明窗口起点。完整输入记录可重建此前状态；单次会话上限为 32768 个事件、100 万个周期。

## 黄金回归与现场回退

在仓库根目录运行以下命令。测试需要 Python 3.10 或更高版本。

```sh
python -m sim.regress --out out/regression
python -m sim.regress --batch-only --out out/batch
python -m unittest discover -s tests -p test_sim.py -v
```

第一条命令逐一运行三例，比较两个引擎在每个低相和上升沿的 10 个信号，执行场景断言，再用原输入重播并对比轨迹哈希。每个案例目录包含场景、RTL、Icarus 测试平台、两个 VCD 和运行记录。Icarus 的 VCD 包含开头 2 ns 的复位过程，因此物理时刻 2 ns 对应工作台 tick 0。

第二条命令可单独使用 Icarus 批量运行，生成真实 VCD 和保留 X/Z 的四态快照。带上 `--design counter` 可只跑消抖案例。断言失败会返回非零退出码。

## 重建 Windows 模型

在 Ubuntu 24.04 运行以下命令。实测用 Verilator 5.020-1、g++-mingw-w64-x86-64-posix 13.2.0-6ubuntu1+26.1 与 MinGW-w64 11.0.1。重新运行构建会更新三份程序和 manifest，可将 SHA-256 与发布包逐项核对。

```sh
sudo apt-get install verilator g++-mingw-w64-x86-64-posix binutils-mingw-w64-x86-64
python3 -m sim.build_windows
```

构建使用明确的输入顺序、固定随机种子并去除 PE 链接时间戳。在两个独立临时目录重建所得模型哈希一致。三份 Windows x64 可执行文件仅动态引用系统的 KERNEL32.dll 和 msvcrt.dll。设置 `PCB_LAB_FORCE_BUILD=1` 可在 Windows 上强制测试本地 Verilator 编译路径。

## 随附程序的第三方许可

模型包含 Verilator 5.020 的运行库。其上游版权归 Wilson Snyder 等贡献者，运行库可依 Artistic License 2.0 或 LGPL 3.0 分发。本包选用 Artistic License 2.0。完整许可和上游地址见 [Verilator 许可](licenses/Verilator.txt) 与 [v5.020 源码](https://github.com/verilator/verilator/tree/v5.020)。

MinGW-w64 CRT、头文件及线程库使用其各自的许可，详见 [MinGW-w64 版权声明](licenses/MinGW-w64.txt) 与 [上游源码](https://www.mingw-w64.org/)。

模型静态链接来自 GNU GCC 的运行库，其中适用文件使用 GPLv3 加 GCC Runtime Library Exception 3.1。参见 [GCC 运行库声明及例外](licenses/GCC-runtime.txt)、[GPLv3](licenses/GPL-3.txt) 与 [GCC 源码](https://gcc.gnu.org/releases.html)。
