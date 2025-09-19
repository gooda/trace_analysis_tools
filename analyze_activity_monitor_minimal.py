#!/usr/bin/env python3
"""
最小可用的 Activity Monitor 分析脚本

输入: --trace 指向包含 Activity Monitor 的 .trace 目录
输出: --out 目录下生成单页 HTML，可视化包含:
  1) 进程 CPU 耗时(秒)降序柱状图 (基于 duration-on-core 差分)
  2) 指定进程的 CPU% 时间线
  3) 指定进程的内存时间线 (RSS、Heap)

依赖: macOS, xcrun/xctrace, Python3
"""

import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ------------------------------ Utils ------------------------------

def run_cmd(cmd: List[str], timeout: Optional[int] = None) -> Tuple[int, str, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content)


def sanitize_number(value: Optional[str]) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        try:
            return float(value.replace(',', '').strip())
        except Exception:
            return None


def seconds_from_ns(v: Optional[float]) -> Optional[float]:
    if v is None:
        return None
    try:
        return v / 1_000_000_000.0
    except Exception:
        return None


# ------------------------------ xctrace export ------------------------------

def xctrace_export_schema(trace_path: Path, schema: str) -> Optional[str]:
    code, out, err = run_cmd([
        'xcrun', 'xctrace', 'export', '--input', str(trace_path),
        '--xpath', f'//table[@schema="{schema}"]'
    ], timeout=180)
    if code != 0:
        return None
    out = out.strip()
    if not out or '<row' not in out:
        return None
    return out


# 解析遵循 xctrace 标准结构的 XML: 使用 schema 的 mnemonic 做 key
def parse_rows_with_schema(xml_text: str) -> List[Dict[str, Any]]:
    try:
        root = ET.fromstring(xml_text)
        results: List[Dict[str, Any]] = []
        for node in root.findall('.//node'):
            schema = node.find('schema')
            if schema is None:
                continue
            cols: List[str] = []
            for col in schema.findall('col'):
                mnem = col.findtext('mnemonic') or ''
                cols.append(mnem if mnem else '')

            def _prefer_numeric_text(e: ET.Element) -> str:
                txt = e.text or ''
                s = txt.strip()
                if s:
                    try:
                        float(s)
                        return s
                    except Exception:
                        pass
                return e.get('fmt') if e.get('fmt') is not None else (txt or '')

            def _extract_value(elem: ET.Element, scope_node: ET.Element) -> str:
                if elem.get('ref'):
                    ref_id = elem.get('ref')
                    ref_elem = scope_node.find(f'.//*[@id="{ref_id}"]')
                    if ref_elem is not None:
                        return _prefer_numeric_text(ref_elem)
                return _prefer_numeric_text(elem)

            for row in node.findall('row'):
                row_map: Dict[str, Any] = {}
                children = list(row)
                for idx, child in enumerate(children[:len(cols)]):
                    key = cols[idx] or child.tag
                    val = _extract_value(child, node)
                    row_map[key] = val
                # 常用字段兜底
                for tag_name in ['start-time', 'duration', 'duration-on-core', 'process', 'process-name', 'pid', 'cpu-percent']:
                    if tag_name not in row_map and row.find(tag_name) is not None:
                        c = row.find(tag_name)
                        if c is not None:
                            row_map[tag_name] = _extract_value(c, node)
                results.append(row_map)
        return results
    except ET.ParseError:
        return []


def match_process_name(row: Dict[str, Any], target: str) -> bool:
    name = None
    if 'process-name' in row and row['process-name']:
        name = str(row['process-name'])
    elif 'process' in row and row['process']:
        name = str(row['process'])
        if '(' in name:
            name = name.split('(')[0].strip()
        elif ',' in name:
            name = name.split(',')[0].strip()
    if not name:
        return False
    return target.lower() in name.lower()


# ------------------------------ Computations ------------------------------

def compute_cpu_time_ranking(am_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """按进程聚合 duration-on-core 的时间差，得到本区间 CPU 耗时(秒)。"""
    items: List[Tuple[str, float, Optional[float]]] = []  # (proc_name, t_sec, cpu_time_ns)
    for r in am_rows:
        t = seconds_from_ns(sanitize_number(r.get('start-time')))
        if t is None:
            continue
        # 进程名
        name = None
        if r.get('process-name'):
            name = str(r['process-name'])
        elif r.get('process'):
            name = str(r['process']).split('(')[0].strip()
        if not name:
            continue
        cpu_ns = sanitize_number(r.get('duration-on-core'))
        items.append((name, t, cpu_ns))

    # 按进程/时间排序，做相邻差分
    from collections import defaultdict
    last: Dict[str, Tuple[float, Optional[float]]] = {}
    agg_ns: Dict[str, float] = defaultdict(float)
    for name, t, cpu_ns in sorted(items, key=lambda x: (x[0], x[1])):
        if name in last:
            last_t, last_ns = last[name]
            if last_ns is not None and cpu_ns is not None and t > last_t:
                delta = cpu_ns - last_ns
                if delta > 0:
                    agg_ns[name] += delta
        last[name] = (t, cpu_ns)

    result: List[Dict[str, Any]] = []
    for name, total_ns in agg_ns.items():
        result.append({
            'process': name,
            'cpu_time_s': round(seconds_from_ns(total_ns) or 0.0, 6)
        })
    result.sort(key=lambda x: x['cpu_time_s'], reverse=True)
    return result


def build_process_cpu_percent_timeline(am_rows: List[Dict[str, Any]], proc_name: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for r in am_rows:
        if not match_process_name(r, proc_name):
            continue
        t = seconds_from_ns(sanitize_number(r.get('start-time')))
        if t is None:
            continue
        cpu_percent = sanitize_number(r.get('cpu-percent'))
        if cpu_percent is None:
            cpu_percent = sanitize_number(r.get('cpu-total-load'))
        out.append({'time_s': round(t, 6), 'cpu_percent': cpu_percent})
    out.sort(key=lambda x: x['time_s'])
    return out


def build_process_memory_timeline(am_rows: List[Dict[str, Any]], proc_name: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for r in am_rows:
        if not match_process_name(r, proc_name):
            continue
        t = seconds_from_ns(sanitize_number(r.get('start-time')))
        if t is None:
            continue
        rss = sanitize_number(r.get('memory-resident-size'))
        heap = None
        for k in ['memory-real-private', 'heap', 'heap-size', 'malloc-allocated']:
            if k in r and r[k] not in (None, ''):
                heap = sanitize_number(r.get(k))
                break
        out.append({'time_s': round(t, 6), 'rss_bytes': rss, 'heap_bytes': heap})
    out.sort(key=lambda x: x['time_s'])
    return out


# ------------------------------ HTML ------------------------------

def html_page(title: str,
              cpu_rank_labels: List[str], cpu_rank_values: List[float],
              cpu_timeline_points: List[Tuple[float, Optional[float]]],
              mem_rss_points: List[Tuple[float, Optional[float]]],
              mem_heap_points: List[Tuple[float, Optional[float]]]) -> str:
    labels_js = ",".join([json.dumps(l) for l in cpu_rank_labels])
    values_js = ",".join(["null" if v is None else str(float(v)) for v in cpu_rank_values])
    cpu_line_js = ",".join([f"{{x:{t:.6f},y:{'null' if v is None else float(v)}}}" for t, v in cpu_timeline_points])
    rss_js = ",".join([f"{{x:{t:.6f},y:{'null' if v is None else float(v)}}}" for t, v in mem_rss_points])
    heap_js = ",".join([f"{{x:{t:.6f},y:{'null' if v is None else float(v)}}}" for t, v in mem_heap_points])
    # 预渲染静态表格 (离线回退)
    rank_rows_html = "\n".join([
        f"<tr><td>{i+1}</td><td>{cpu_rank_labels[i]}</td><td>{cpu_rank_values[i]:.6f}</td></tr>"
        for i in range(len(cpu_rank_labels))
    ])
    cpu_rows_html = "\n".join([
        f"<tr><td>{t:.6f}</td><td>{'' if (v is None) else f'{float(v):.6f}'}</td></tr>"
        for t, v in cpu_timeline_points
    ])
    mem_rows_html = "\n".join([
        f"<tr><td>{t:.6f}</td><td>{'' if (rss is None) else f'{float(rss):.6f}'}</td><td>{'' if (heap is None) else f'{float(heap):.6f}'}</td></tr>"
        for (t, rss), (_, heap) in zip(mem_rss_points, mem_heap_points)
    ])
    return f"""
<!doctype html>
<html>
<head>
  <meta charset=\"utf-8\" />
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\" />
  <title>{title}</title>
  <script src=\"https://cdn.jsdelivr.net/npm/chart.js\"></script>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, Helvetica, Arial, sans-serif; margin: 0; padding: 20px; background: #f6f7fb; }}
    .container {{ max-width: 1280px; margin: 0 auto; }}
    h1 {{ font-size: 22px; margin: 0 0 16px; }}
    .card {{ background: #fff; border-radius: 12px; padding: 16px; margin: 16px 0; box-shadow: 0 2px 8px rgba(0,0,0,0.06); }}
    .chart {{ height: 440px; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 13px; }}
    th, td {{ border-bottom: 1px solid #eceff4; padding: 8px 10px; text-align: left; }}
    th {{ background: #f3f4f6; }}
    .muted {{ color: #6b7280; font-size: 12px; }}
  </style>
  </head>
  <body>
    <div class=\"container\">
      <h1>{title}</h1>

      <div class=\"card\">
        <h3>进程 CPU 耗时(秒) - 降序</h3>
        <canvas id=\"rank\" class=\"chart\"></canvas>
        <div class=\"muted\">若图表未加载，下面的表格提供离线数据回退</div>
        <table>
          <thead><tr><th>#</th><th>Process</th><th>CPU Time (s)</th></tr></thead>
          <tbody>
{rank_rows_html}
          </tbody>
        </table>
      </div>

      <div class=\"card\">
        <h3>CPU 占用率时间线</h3>
        <canvas id=\"cpu\" class=\"chart\"></canvas>
        <div class=\"muted\">若图表未加载，可查看下表</div>
        <table>
          <thead><tr><th>Time (s)</th><th>CPU %</th></tr></thead>
          <tbody>
{cpu_rows_html}
          </tbody>
        </table>
      </div>

      <div class=\"card\">
        <h3>内存时间线 (MiB)</h3>
        <canvas id=\"mem\" class=\"chart\"></canvas>
        <div class=\"muted\">若图表未加载，可查看下表</div>
        <table>
          <thead><tr><th>Time (s)</th><th>RSS (MiB)</th><th>Heap (MiB)</th></tr></thead>
          <tbody>
{mem_rows_html}
          </tbody>
        </table>
      </div>
    </div>

    <script>
      // 柱状图: 进程 CPU 耗时
      new Chart(document.getElementById('rank').getContext('2d'), {{
        type: 'bar',
        data: {{
          labels: [{labels_js}],
          datasets: [{{
            label: 'CPU Time (s)',
            data: [{values_js}],
            backgroundColor: 'rgba(77,150,255,0.85)',
            borderColor: 'rgba(77,150,255,1)',
            borderWidth: 1
          }}]
        }},
        options: {{ indexAxis: 'y', responsive: true, maintainAspectRatio: false,
          scales: {{ x: {{ title: {{ display: true, text: 'Seconds' }} }}, y: {{ ticks: {{ autoSkip: false }} }} }},
          plugins: {{ legend: {{ display: false }} }} }}
      );

      // 折线: CPU 占用率
      new Chart(document.getElementById('cpu').getContext('2d'), {{
        type: 'line',
        data: {{ datasets: [{{ label: 'CPU %', data: [{cpu_line_js}], borderColor: '#FF6B6B', fill: false, tension: 0.1 }}] }},
        options: {{ parsing: false, responsive: true, maintainAspectRatio: false,
          scales: {{ x: {{ type: 'linear', title: {{ display: true, text: 'Time (s)' }} }}, y: {{ title: {{ display: true, text: 'CPU %' }} }} }},
          plugins: {{ legend: {{ position: 'bottom' }} }} }}
      );

      // 折线: 内存 (MiB)
      new Chart(document.getElementById('mem').getContext('2d'), {{
        type: 'line',
        data: {{ datasets: [
          {{ label: 'RSS MiB', data: [{rss_js}], borderColor: '#4D96FF', fill: false, tension: 0.1 }},
          {{ label: 'Heap MiB', data: [{heap_js}], borderColor: '#6BCB77', fill: false, tension: 0.1 }}
        ] }},
        options: {{ parsing: false, responsive: true, maintainAspectRatio: false,
          scales: {{ x: {{ type: 'linear', title: {{ display: true, text: 'Time (s)' }} }}, y: {{ title: {{ display: true, text: 'MiB' }} }} }},
          plugins: {{ legend: {{ position: 'bottom' }} }} }}
      );
    </script>
  </body>
</html>
"""


# ------------------------------ Main ------------------------------

def main():
    p = argparse.ArgumentParser(description='Minimal Activity Monitor visualizer')
    p.add_argument('--trace', required=True, help='Path to .trace directory')
    p.add_argument('--out', required=False, default='./results/minimal_activity_report', help='Output directory')
    p.add_argument('--process', required=False, default='neteasemusic', help='Target process name')
    p.add_argument('--top-n', type=int, default=50, help='Top N processes in CPU time ranking')
    args = p.parse_args()

    trace_path = Path(args.trace)
    out_dir = Path(args.out)
    ensure_dir(out_dir)

    # 仅导出 Activity Monitor 相关 schema
    schemas = ['activity-monitor-process-live', 'sysmon-process']
    all_rows: List[Dict[str, Any]] = []

    for s in schemas:
        xml_text = xctrace_export_schema(trace_path, s)
        if not xml_text:
            continue
        write_text(out_dir / f'{s}_data.xml', xml_text)
        rows = parse_rows_with_schema(xml_text)
        all_rows.extend(rows)

    if not all_rows:
        print('No Activity Monitor rows exported. Check trace content.')
        sys.exit(2)

    # 1) CPU 耗时排行
    rank_rows = compute_cpu_time_ranking(all_rows)
    rank_top = rank_rows[: max(1, args.top_n)]
    rank_labels = [r['process'] for r in rank_top]
    rank_values = [r['cpu_time_s'] for r in rank_top]

    # 2) 指定进程 CPU% 时间线
    cpu_timeline = build_process_cpu_percent_timeline(all_rows, args.process)
    cpu_points = [(r['time_s'], r.get('cpu_percent')) for r in cpu_timeline]

    # 3) 指定进程 内存时间线
    mem_timeline = build_process_memory_timeline(all_rows, args.process)
    rss_points = [(r['time_s'], (r['rss_bytes'] / (1024*1024) if r.get('rss_bytes') else None)) for r in mem_timeline]
    heap_points = [(r['time_s'], (r['heap_bytes'] / (1024*1024) if r.get('heap_bytes') else None)) for r in mem_timeline]

    # 输出 HTML 单页
    page = html_page(
        title=f'Activity Monitor - {args.process}',
        cpu_rank_labels=rank_labels,
        cpu_rank_values=rank_values,
        cpu_timeline_points=cpu_points,
        mem_rss_points=rss_points,
        mem_heap_points=heap_points,
    )
    out_html = out_dir / 'activity_monitor_report.html'
    write_text(out_html, page)

    # 附加: 提供可用进程名单
    processes = sorted({
        (r.get('process-name') or (str(r.get('process')).split('(')[0].strip() if r.get('process') else ''))
        for r in all_rows
    } - {''})
    write_text(out_dir / 'available_processes.txt', "\n".join(processes))

    # 汇总
    write_text(out_dir / 'SUMMARY.json', json.dumps({
        'trace': str(trace_path),
        'process': args.process,
        'outputs': ['activity_monitor_report.html', 'available_processes.txt']
    }, indent=2, ensure_ascii=False))

    print('Done ->', out_html)


if __name__ == '__main__':
    main()


