# 第三方组件与数据来源

| 随包组件 | 用途与来源 | 许可文件 |
| --- | --- | --- |
| CPython 3.13.11 Windows embeddable x64 | 微软 Windows 上的本地服务和打包工具使用官方 Python 运行时，发布包从固定 SHA-256 的官方压缩包解出。 | 官方嵌入包和展开后的 runtime/LICENSE.txt，见[打包说明](docs/离线发布.md) |
| Three.js 0.160.1 | 随网页离线提供 WebGL 渲染、模型加载与视角控制。 | [MIT License](web/vendor/THREE-LICENSE.txt) |
| Verilator 5.020 与编译器运行库 | 将原创 RTL 编译为三个 Windows x64 模型。交互时保持模型进程；Icarus 独立生成黄金波形。 | [原生模型的许可文件](sim/licenses/) · [构建命令](sim/README.md) |

A/B 原理图、教学板封装、参数化器件外观、RTL 案例和工作台实录均在本项目中制作。PCB 板体、铜线、焊盘和丝印由嘉立创专业版导出。第三方桌面 EDA 客户端由其供应商分发，版本与导出方式见 [EDA 说明](eda/README.md)。

联调台品牌栏使用嘉立创网站图标和地瓜丸 FPGA 平台原有吉祥物图标。两个图标随包本地加载。[嘉立创图标来源](https://static.jlc.com/web-assets/prod/portal/favicon.ico) · [地瓜丸图标来源](https://dgwfpga.cn/favicon-mascot.png)
