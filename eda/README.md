# 原创工程、板卡包与来源

## 官方工程与两份导出

在嘉立创 EDA 专业版 4.1.126 打开 `projects/A/FPGA-Lab-A.eprj3` 或 `projects/B/FPGA-Lab-B.eprj3`。每份目录包含一张原理图、一张 PCB 和本工程内嵌的符号、封装。首页默认加载的两份板卡在 `examples/boards/`，原始批次在 `eda/exports/A/` 与 `eda/exports/B/`。

A 的 U1.28 经 R1 控制 D1，B 的 U1.28 经 R2 控制 D2。U1.31 输出备用电平。D1 与 D2 的阳极始终分别连 LED1_ANODE 与 LED2_ANODE。两版分别从相应工程导出的 PADS 网表决定受控灯，绑定文件完全相同。15 个位号的落点逐一相同。

U1 采用 iCE40HX1K-TQ144 的 144 个实物引脚位置。时钟接具全局缓冲输入功能的 21 号脚，数字端口采用对应封装的 I/O。工程只画出了教学实验使用的引脚和电路。DS1 是有七个段输入和高有效使能的逻辑显示模块。量产所需的完整电源、去耦、配置启动、器件选型和制造规则仍须做工程设计。板卡未制造，未做电气签核。[iCE40 HX1K 引脚对照](https://github.com/KiCad/kicad-symbols/blob/master/FPGA_Lattice.lib) · [IceStorm 封装引脚数据库](https://github.com/YosysHQ/icestorm/blob/main/icebox/icebox.py)

单机复核可运行以下命令。前两个命令使用既有真实导出，不需安装编辑器。

```powershell
python eda/check_exports.py
python -m boardpack check examples/boards/A.board.zip
python eda/export_project.py eda/projects/A/FPGA-Lab-A.eprj3 eda/profiles/A.json eda/fixtures/A/bindings.json out/new-export-A
```

导出脚本会运行本地专业版会话。输出目录须是新路径。A、B 需分别导出，换修订时同步替换工程和 profile 的路径。打印错误时可查看专业版是否已启动，以及同一工程中预期的原理图页、板和 PCB 是否相互关联。官方参考包括 [CLI](https://prodocs.lceda.cn/cn/api/guide/cli.html)、[坐标 API](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_manufacturedata.getpickandplacefile.html) 与 [工程文件格式](https://github.com/easyeda/easyeda-eprj3-format)。

## 从自有工程导入

1. 在同一项目修订中打开一个 PCB 和对应的原理图页。复制 `profiles/A.json` 作为新 profile，填写板卡 ID、修订、板宽高和原点。选择三个不共线的可识别位号，给出它们在板面左下角原点、毫米制的目标坐标。第四个点可以复核前三点求得的变换。
2. 为实际工程准备绑定文件。`ports` 给出 RTL 方向、位宽和 LSB 在前的网名数组。`components` 按位号填写器件类型与功能引脚。LED 可直接接端口，也可经一颗明确指定 `seriesPins` 的电阻接端口。用 `signalPins` 标注有效电平。在原理图有同名层级网络时，导出中须保留唯一的网络标识。
3. 保留真实模型的位号放入 `modelRefs`。没有位号外观时，该位号的坐标与引脚仍可检查，界面会显示缺少外观模型。原创外观库 `field01-v1` 包含本项目的教学板器件，只在选择对应几何的工程上启用。换任意板时移除示例的 `appearance` 字段，并重新确认 `modelMatrix`。
4. 运行 `export_project.py`，按需要用 `--pcb` 及 `--sheet` 指定文档。首次校准可指定 `--raw-only`，查看原始 OBJ、坐标与 PADS 网表后，补齐 `source.json` 的模型变换，再运行 `python -m boardpack build 原始目录 新板.board.zip`。导入向导可预览几何和位号、复核端口网络并启动。
5. 菜单导出时，请从同一打开的修订分别取得整体 OBJ/MTL、贴片坐标表和原理图 PADS 网表。将文件命名为 `board.obj`、`board.mtl`、`placements.csv`、`netlist.net`，同时放入 `bindings.json` 与 `source.json`。手工方式须在 `source` 中标明菜单导出并记录编辑器版本和唯一批次 ID。已有批次的 `batch.json` 绑定原件 SHA-256。校验通过后可直接打包。

坐标支持普通 UTF-8/GB18030 CSV 及带 BOM 的 UTF-16 制表符表。X、Y 应为 Mid X / Mid Y 或中心坐标，旋转列单位为度，单位支持 mm、mil 和 in。场景坐标为 `X=x−width/2, Y=高度, Z=height/2−y`。GLB 使用本实验台的毫米场景数值。OBJ 的 `modelMatrix` 为列优先的 4×4 齐次矩阵。直接提供 GLB 时，模型应预先对齐此坐标系并内嵌所需资源。OBJ 转换支持多边形面与 MTL 的 Kd 漫反射颜色。带复杂贴图或凹多边形的模型宜先三角化并转换为自包含 GLB。

## 实测数据与外观来源

- 原始文件存于批次的 `original/`。板卡 ZIP 同时包含原始 3D 压缩包、坐标表、网表、解包的 OBJ/MTL 和 SHA-256 清单。两份导出中的原始对象均可回溯到各自的原生工程文件哈希。
- 原始 OBJ 提供板体、焊盘与丝印。显示时使用 profile 确认的整板坐标变换，为基材设置松绿色。器件体来自本项目编写的参数化模型，按真实位号坐标和旋转放置，在检查器和 manifest 中记录来源。网络连接仅从原理图网表读取。所有按键、芯片、显示器、焊盘视觉补充均为本地生成几何。
- `check_exports.py` 逐一对照原理图 PADS 端点与 PCB 焊盘赋网、导出的位号坐标和源工程的 SHA-256，并验证所有指定网络内各个焊盘之间的铜线 / 过孔连通性。独立结果见 `docs/evidence/eda-ab.json`。制造 DRC 与实际器件电气验证另行完成。
- `make_projects.py` 可重建原生 A/B 工程。`make_fixtures.py` 则生成独立解析器夹具及 `examples/boards/errors/missing-network.board.zip`。夹具单独存于 `examples/boards/fixtures/`。测试负例报告具体位号和网络，拒绝启动失败导入。
