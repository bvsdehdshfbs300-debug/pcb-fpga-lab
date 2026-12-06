const args = __CLI__.args;
if (!await eda.dmt_Project.waitForReady(undefined, 30000)) throw Error("工程尚未就绪");
const project = await eda.dmt_Project.getCurrentProjectInfo();
if (!project) throw Error("当前会话没有工程");
const pcbs = await eda.dmt_Pcb.getAllPcbsInfo();
const pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
const schematics = await eda.dmt_Schematic.getAllSchematicsInfo();
const choose = (items, target, type) => {
    const matches = items.filter(item => !target || item.name === target || item.uuid === target);
    if (matches.length !== 1) throw Error(type + " 需要唯一选择：" + items.map(i => i.name + "/" + i.uuid).join(", "));
    return matches[0];
};
const pcb = choose(pcbs, args.pcb, "PCB");
const page = choose(pages, args.sheet, "原理图页");
const sheet = schematics.find(s => s.uuid === page.parentSchematicUuid);
if (!sheet || sheet.parentProjectUuid !== project.uuid || pcb.parentProjectUuid !== project.uuid ||
    !pcb.parentBoardName || pcb.parentBoardName !== sheet.parentBoardName)
    throw Error("所选 PCB 和原理图需要属于同一工程的同一块板");
if (args.part === "info") return {
    editor: eda.sys_Environment.getEditorCurrentVersion(), project: project.friendlyName,
    projectUuid: project.uuid, pcbUuid: pcb.uuid, pageUuid: page.uuid, pcb: pcb.name,
    schematic: sheet.name, page: page.name, board: pcb.parentBoardName
};
const doc = args.part === "netlist" ? page : pcb;
const tab = await eda.dmt_EditorControl.openDocument(doc.uuid);
if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(doc.uuid, 30000))
    throw Error("文档未打开：" + doc.name);
await eda.dmt_EditorControl.activateDocument(tab);
const active = await eda.dmt_SelectControl.getCurrentDocumentInfo();
if (!active || active.uuid !== doc.uuid) throw Error("活动文档和目标不一致：" + doc.name);
let file;
if (args.part === "netlist") file = await eda.sch_ManufactureData.getNetlistFile("netlist", "PADS");
else if (args.part === "placements") file = await eda.pcb_ManufactureData.getPickAndPlaceFile("placements", "csv", "mm");
else if (args.part === "geometry") file = await eda.pcb_ManufactureData.get3DFile("board", "obj", ["Component Model", "Silkscreen", "Wire In Signal Layer", "Via"], "Outfit", true);
else throw Error("未知的导出资源");
if (!file || !file.size || file.size > 48 * 1024 * 1024) throw Error(args.part + " 生成失败或超过 48 MiB");
const buf = new Uint8Array(await file.arrayBuffer());
const chunks = [];
for (let pos = 0; pos < buf.length; pos += 24576)
    chunks.push(btoa(String.fromCharCode(...buf.subarray(pos, pos + 24576))));
return {name: file.name, size: buf.length, chunks};
