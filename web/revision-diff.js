/** Compare the electrical endpoints of two validated board packages. */
export function changes(before, after) {
  const nets = new Set([...Object.keys(before), ...Object.keys(after)]);
  const rows = [];
  for (const net of [...nets].sort()) {
    const oldPins = new Set(Object.hasOwn(before, net) ? before[net] : []);
    const newPins = new Set(Object.hasOwn(after, net) ? after[net] : []);
    const removed = [...oldPins].filter(p => !newPins.has(p)).sort();
    const added = [...newPins].filter(p => !oldPins.has(p)).sort();
    if (removed.length || added.length) rows.push({ net, removed, added });
  }
  return rows;
}

function excerpt(source, net) {
  const lines = source.split(/\r?\n/);
  const start = lines.findIndex(line => /^\*SIGNAL\*\s+/i.test(line.trim()) &&
    line.trim().replace(/^\*SIGNAL\*\s+/i, '').trim() === net);
  if (start < 0) return '此版本无此网络';
  let end = start + 1;
  while (end < lines.length && !lines[end].trimStart().startsWith('*')) end++;
  return lines.slice(start, end).map((line, i) => String(start + i + 1) + '  ' + line).join('\n').trimEnd();
}

export function revisionDiff(container, current, api, node) {
  const body = node('div', null, 'modal-inner revision-diff');
  const versions = [current, null];
  const labels = ['基准版', '对照版'];
  const group = node('div', null, 'compare-cards');
  const result = node('div');
  result.setAttribute('aria-live', 'polite');
  body.append(group, result);
  container.append(body);
  function identity(pkg) {
    return pkg.manifest.boardId + ' · ' + pkg.manifest.revision;
  }
  function draw() {
    result.replaceChildren();
    if (versions.some(p => !p)) {
      result.append(node('p', '选择两份板卡包后显示发生变化的网络和引脚。', 'empty'));
      return;
    }
    const [before, after] = versions;
    const rows = changes(before.board.nets, after.board.nets);
    if (before.manifest.boardId !== after.manifest.boardId)
      result.append(node('p', '板卡 ID 不同，以下依照相同网名和引脚编号对照。', 'model-warn'));
    result.append(node('h3', rows.length ? rows.length + ' 个网络发生变化' : '两版网络与引脚连接相同'));
    const sources = [null, null];
    for (const row of rows) {
      const detail = node('details');
      const heading = node('summary', row.net);
      const delta = node('span', [
        row.removed.length ? '移出 ' + row.removed.join('、') : '',
        row.added.length ? '接入 ' + row.added.join('、') : ''
      ].filter(Boolean).join('  /  '), 'delta');
      const original = node('div');
      heading.append(delta);
      detail.append(heading, original);
      result.append(detail);
      detail.ontoggle = async () => {
        if (!detail.open || original.hasChildNodes()) return;
        for (const [index, pkg] of [before, after].entries()) {
          const value = node('pre', '读取中…');
          original.append(node('strong', labels[index] + ' · ' + identity(pkg)), value);
          try {
            if (!sources[index]) {
              sources[index] = await fetch('/api/boards/' + encodeURIComponent(pkg.id) + '/sources/netlist')
                .then(response => {
                  if (!response.ok) throw new Error('网表读取失败');
                  return response.text();
                });
            }
            value.textContent = excerpt(sources[index], row.net);
          } catch (e) { value.textContent = e.message; }
        }
      };
    }
  }
  labels.forEach((label, index) => {
    const card = node('label', null, 'revision-file');
    const field = node('input');
    field.type = 'file';
    field.accept = '.zip';
    field.setAttribute('aria-label', label + '板卡包');
    const status = node('small', versions[index] ? identity(versions[index]) : '选择板卡包');
    let generation = 0;
    field.onchange = async () => {
      const generationAtStart = ++generation;
      versions[index] = null;
      draw();
      const file = field.files[0];
      status.textContent = file ? '正在校验…' : '选择板卡包';
      if (!file) return;
      try {
        const pkg = await api('/boards', file);
        if (generation !== generationAtStart) return;
        versions[index] = pkg;
        status.textContent = identity(pkg);
        draw();
      } catch (e) {
        if (generation === generationAtStart) status.textContent = e.message;
      }
    };
    card.append(node('strong', label), status, field);
    group.append(card);
  });
  draw();
}
