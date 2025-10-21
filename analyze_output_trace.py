#!/usr/bin/env python3
"""
单文件多-Instrument 组合分析工具

输入: 一个包含 Activity Monitor、Core Animation FPS、Time Profiler、Hitches 的 .trace 文件
输出: 在指定目录生成所需的 CSV 与 HTML 可视化，覆盖以下需求:
 1) 活跃进程列表(按平均 CPU% 降序)
 2) FPS 与 GPU 占用率时间线
 3) 进程 neteasemusic 的 CPU% 时间线
 4) 进程 neteasemusic 的内存时间线(rss、heap)
 5) 进程 neteasemusic 的卡顿(Hitches)时间线
 6) 进程 neteasemusic 的线程 CPU 时间 与 IO 差值排行

依赖: macOS 上的 xcrun/xctrace, Python 3.x
"""

import argparse
import json
import os
import shlex
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


# ------------------------------ CLI & Constants ------------------------------

CORE_ANIM_FPS_SCHEMAS = [
    "core-animation-fps-estimate",   # 含 fps, device-utilization(%)
    "graphics-statistic"             # 备选/附加图形统计
]

ACTIVITY_MONITOR_SCHEMAS = [
    "activity-monitor-process-live", # 进程级: cpu-percent、memory-*
    "sysmon-process"                  # 进程级: 备选字段
]

HITCHES_SCHEMAS = [
    "hitches-summary",
    "hitches-lifetime-interval",
    "hitches-render-interval",
    "hitches-ui-interval",
]

TIME_PROFILER_SCHEMAS = [
    "time-profile"                    # 可能用于线程聚合(可选)
]

OUTPUT_DIR_DEFAULT = "./output_trace_analysis"


# ------------------------------ Utilities ------------------------------------

def run_cmd(cmd: List[str], timeout: Optional[int] = None) -> Tuple[int, str, str]:
    """Run a command and return (returncode, stdout, stderr)."""
    proc = subprocess.run(cmd, capture_output=True, encoding='utf-8', errors='replace', timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


def xctrace_export_toc(trace_path: Path) -> Optional[str]:
    code, out, err = run_cmd([
        "xcrun", "xctrace", "export", "--input", str(trace_path), "--toc"
    ], timeout=60)
    if code != 0:
        return None
    return out


def discover_schemas(trace_path: Path) -> List[str]:
    """Discover all table schemas present in the trace using --toc."""
    toc_xml = xctrace_export_toc(trace_path)
    if not toc_xml:
        return []
    try:
        root = ET.fromstring(toc_xml)
        schemas: List[str] = []
        for table in root.findall('.//table'):
            schema = table.get('schema')
            if schema:
                schemas.append(schema)
        # 去重，保持顺序
        seen = set()
        ordered = []
        for s in schemas:
            if s not in seen:
                seen.add(s)
                ordered.append(s)
        return ordered
    except ET.ParseError:
        return []


def xctrace_export_schema(trace_path: Path, schema: str) -> Optional[str]:
    """Export a single schema as XML, return xml text or None if failed/empty."""
    code, out, err = run_cmd([
        "xcrun", "xctrace", "export",
        "--input", str(trace_path),
        "--xpath", f'//table[@schema="{schema}"]'
    ], timeout=180)
    if code != 0:
        return None
    out = out.strip()
    if not out:
        return None
    # 简单检查是否包含 row
    if "<row" not in out:
        return None
    return out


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
        # 尝试移除逗号/空格
        try:
            return float(value.replace(',', '').strip())
        except Exception:
            return None


def _build_id_value_map(root: ET.Element) -> Dict[str, str]:
    """索引整棵树内含 id 的元素 -> 字符串值(fmt 优先)。"""
    id_map: Dict[str, str] = {}
    for elem in root.findall('.//*'):
        elem_id = elem.get('id')
        if not elem_id:
            continue
        val = elem.get('fmt') if elem.get('fmt') is not None else (elem.text or "")
        # 记录为字符串
        id_map[elem_id] = val
    return id_map


def extract_row_dict_with_refs(row_elem: ET.Element, id_map: Dict[str, str]) -> Dict[str, Any]:
    """将 <row> 转为平铺 dict，支持通过 ref 解引用到 id 值。"""
    out: Dict[str, Any] = {}
    for child in row_elem:
        key = child.tag
        if child.get('ref'):
            ref_id = child.get('ref')
            out[key] = id_map.get(ref_id or "", "")
        else:
            out[key] = child.get('fmt') if child.get('fmt') is not None else (child.text or "")
    return out


def parse_rows(xml_text: str) -> List[Dict[str, Any]]:
    try:
        root = ET.fromstring(xml_text)
        id_map = _build_id_value_map(root)
        rows: List[Dict[str, Any]] = []
        for row in root.findall('.//row'):
            rows.append(extract_row_dict_with_refs(row, id_map))
        return rows
    except ET.ParseError:
        return []


def parse_rows_with_schema(xml_text: str) -> List[Dict[str, Any]]:
    """将导出 XML 中的列按 schema 的 col 顺序映射为 mnemonic 命名的字段。
    适用于 xctrace export 的标准结构: <node><schema>...<col>...</schema><row>...</row>...</node>
    """
    try:
        root = ET.fromstring(xml_text)
        results: List[Dict[str, Any]] = []
        for node in root.findall('.//node'):
            schema = node.find('schema')
            if schema is None:
                continue
            # 收集列的助记符
            cols: List[str] = []
            for col in schema.findall('col'):
                mnem = col.findtext('mnemonic') or ''
                cols.append(mnem if mnem else '')

            # 行: 使用与列相同的索引顺序映射
            # 注意: 行内元素数量可能与列数不同; 仅映射前 min(len(children), len(cols)) 个
            def _extract_value(elem: ET.Element, scope_node: ET.Element) -> str:
                # 优先使用原始数值(elem.text)；若为空或非数值，再退回 fmt
                def _prefer_numeric_text(e: ET.Element) -> str:
                    txt = e.text or ""
                    if txt is not None:
                        s = txt.strip()
                        if s:
                            try:
                                float(s)
                                return s
                            except Exception:
                                pass
                    # 回退到 fmt 或空串
                    return e.get('fmt') if e.get('fmt') is not None else (txt or "")

                # 处理引用的情况
                if elem.get('ref'):
                    ref_id = elem.get('ref')
                    ref_elem = scope_node.find(f'.//*[@id="{ref_id}"]')
                    if ref_elem is not None:
                        return _prefer_numeric_text(ref_elem)
                    # 找不到引用则退回自身
                    return _prefer_numeric_text(elem)
                # 非引用，直接提取
                return _prefer_numeric_text(elem)
            for row in node.findall('row'):
                row_map: Dict[str, Any] = {}
                children = list(row)
                for idx, child in enumerate(children[:len(cols)]):
                    key = cols[idx] or child.tag
                    val = _extract_value(child, node)
                    row_map[key] = val
                # 追加常用原始标签(若存在)
                for tag_name in ['start-time', 'duration', 'duration-on-core', 'process', 'process-name', 'pid']:
                    if tag_name not in row_map and row.find(tag_name) is not None:
                        c = row.find(tag_name)
                        if c is not None:
                            # 正确处理 ref，优先使用原始数值文本
                            row_map[tag_name] = _extract_value(c, node)
                results.append(row_map)
        return results
    except ET.ParseError:
        return []


def match_process_name(row: Dict[str, Any], target: str) -> bool:
    """粗略匹配进程名。优先使用 process-name 字段，否则从 process 字段中提取。"""
    name = None
    if 'process-name' in row and row['process-name']:
        name = str(row['process-name'])
    elif 'process' in row and row['process']:
        # 常见格式: "MyApp (1234)" 或 "MyApp, pid: 1234"
        name = str(row['process'])
        # 去除 pid 信息，保留开头的名字片段
        if '(' in name:
            name = name.split('(')[0].strip()
        elif ',' in name:
            name = name.split(',')[0].strip()
    if not name:
        return False
    return target.lower() in name.lower()


def seconds_from_ns(v: Optional[float]) -> Optional[float]:
    if v is None:
        return None
    # xctrace 导出常见为纳秒
    try:
        return v / 1_000_000_000.0
    except Exception:
        return None


# ------------------------------ Analysis Steps --------------------------------

def step_active_process_cpu(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """1) 活跃进程列表，按平均 CPU% 降序。
    优先使用现成的 cpu-percent；若缺失，则用 delta(duration-on-core)/delta(time) 估算。
    """
    # 先尝试直接使用 cpu-percent
    direct: Dict[str, List[float]] = {}
    for r in rows:
        cpu_percent = sanitize_number(r.get('cpu-percent'))
        if cpu_percent is None:
            continue
        name = None
        if r.get('process-name'):
            name = str(r['process-name'])
        elif r.get('process'):
            name = str(r['process']).split('(')[0].strip()
        if not name:
            name = "Unknown"
        direct.setdefault(name, []).append(cpu_percent)

    if direct:
        result: List[Dict[str, Any]] = []
        for name, values in direct.items():
            avg_cpu = sum(values) / len(values)
            result.append({'process': name, 'avg_cpu_percent': round(avg_cpu, 3), 'samples': len(values)})
        result.sort(key=lambda x: x['avg_cpu_percent'], reverse=True)
        return result

    # 回退：基于累计 CPU 时间差分
    items: List[Tuple[float, str, Optional[float]]] = []  # (time_s, process, cpu_time_ns)
    for r in rows:
        t = seconds_from_ns(sanitize_number(r.get('start-time')))
        if t is None:
            continue
        name = None
        if r.get('process-name'):
            name = str(r['process-name'])
        elif r.get('process'):
            name = str(r['process']).split('(')[0].strip()
        if not name:
            continue
        cpu_ns = sanitize_number(r.get('duration-on-core'))
        items.append((t, name, cpu_ns))

    # 对每个进程按时间排序，计算相邻样本的 delta
    from collections import defaultdict
    last_by_proc: Dict[str, Tuple[float, Optional[float]]] = {}
    agg_pct: Dict[str, List[float]] = defaultdict(list)
    for t, name, cpu_ns in sorted(items, key=lambda x: (x[1], x[0])):
        if name in last_by_proc:
            last_t, last_cpu_ns = last_by_proc[name]
            if last_cpu_ns is not None and cpu_ns is not None and t > last_t:
                delta_cpu = max(0.0, cpu_ns - last_cpu_ns)
                delta_t = t - last_t
                pct = (delta_cpu / (delta_t * 1_000_000_000.0)) * 100.0
                agg_pct[name].append(pct)
        last_by_proc[name] = (t, cpu_ns)

    result: List[Dict[str, Any]] = []
    for name, values in agg_pct.items():
        if not values:
            continue
        avg_cpu = sum(values) / len(values)
        result.append({'process': name, 'avg_cpu_percent': round(avg_cpu, 3), 'samples': len(values)})
    result.sort(key=lambda x: x['avg_cpu_percent'], reverse=True)
    return result


def step_fps_gpu_timeline(rows_fps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """2) FPS 与 GPU 占用率时间线。
    输入: core-animation-fps-estimate rows
    输出: [ {time_s, fps, gpu_util_percent} ]
    """
    timeline: List[Dict[str, Any]] = []
    for r in rows_fps:
        start = seconds_from_ns(sanitize_number(r.get('start-time')))
        duration = seconds_from_ns(sanitize_number(r.get('duration')))
        fps = sanitize_number(r.get('fps'))
        gpu_util = sanitize_number(r.get('percent')) or sanitize_number(r.get('device-utilization'))
        if start is None:
            # 某些导出使用 interval/period 字段
            start = seconds_from_ns(sanitize_number(r.get('interval')))
            duration = seconds_from_ns(sanitize_number(r.get('period')))
        if start is None:
            continue
        timeline.append({
            'time_s': round(start, 6),
            'duration_s': round(duration or 0.0, 6),
            'fps': fps,
            'gpu_util_percent': gpu_util
        })
    timeline.sort(key=lambda x: x['time_s'])
    return timeline


def compute_fps_from_swaps(rows_swaps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """根据 display-surface-swap 的相邻帧时间差估算 FPS。"""
    points: List[Tuple[float, float]] = []
    for r in rows_swaps:
        t = seconds_from_ns(sanitize_number(r.get('start-time')))
        if t is not None:
            points.append((t, 1.0))
    points.sort(key=lambda x: x[0])
    timeline: List[Dict[str, Any]] = []
    for i in range(1, len(points)):
        dt = points[i][0] - points[i-1][0]
        if dt > 0:
            fps = 1.0 / dt
            timeline.append({'time_s': round(points[i][0], 6), 'duration_s': round(dt, 6), 'fps': round(fps, 3), 'gpu_util_percent': None})
    return timeline


def step_process_cpu_timeline(rows_proc: List[Dict[str, Any]], proc_name: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for r in rows_proc:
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


def step_process_memory_timeline(rows_proc: List[Dict[str, Any]], proc_name: str) -> List[Dict[str, Any]]:
    """4) 进程内存(rss、heap)时间线。
    rss: 使用 memory-resident-size (Bytes)
    heap: 优先 memory-real-private (Bytes)，若无则留空
    """
    out: List[Dict[str, Any]] = []
    for r in rows_proc:
        if not match_process_name(r, proc_name):
            continue
        t = seconds_from_ns(sanitize_number(r.get('start-time')))
        if t is None:
            continue
        rss = sanitize_number(r.get('memory-resident-size'))
        heap = None
        # 兼容不同列命名
        for k in ['memory-real-private', 'heap', 'heap-size', 'malloc-allocated']:
            if k in r and r[k] not in (None, ""):
                heap = sanitize_number(r.get(k))
                break
        out.append({
            'time_s': round(t, 6),
            'rss_bytes': rss,
            'heap_bytes': heap
        })
    out.sort(key=lambda x: x['time_s'])
    return out


def step_process_hitches_timeline(rows_list: List[List[Dict[str, Any]]], proc_name: str) -> List[Dict[str, Any]]:
    """5) 进程卡顿时间线。合并多个 hitches 表。"""
    out: List[Dict[str, Any]] = []
    for rows in rows_list:
        for r in rows:
            if not match_process_name(r, proc_name):
                # 某些 hitches 表可能无进程列，则不过滤
                if ('process' in r) or ('process-name' in r):
                    continue
            t = seconds_from_ns(sanitize_number(r.get('start-time')))
            if t is None:
                t = seconds_from_ns(sanitize_number(r.get('interval')))
            duration = seconds_from_ns(sanitize_number(r.get('duration')))
            if t is None or duration is None:
                continue
            out.append({
                'time_s': round(t, 6),
                'duration_s': round(duration, 6)
            })
    out.sort(key=lambda x: x['time_s'])
    return out


def step_thread_cpu_and_io(
    rows_candidates: List[List[Dict[str, Any]]], proc_name: str
) -> List[Dict[str, Any]]:
    """6) 线程 CPU 时间与 IO 差值排行。
    策略:
      - 在可用的 thread-info / cpu-state / time-profile 行中，按线程聚合 duration-on-core/cputime
      - IO 差值: 若有 per-thread 的 disk-bytes-*, 聚合差值；否则留空
    返回: [ {thread, cpu_time_s, io_delta_bytes} ]
    """
    cpu_by_thread: Dict[str, float] = {}
    io_by_thread: Dict[str, float] = {}

    thread_keys = [
        'thread', 'thread-id', 'thread-name'
    ]
    cpu_time_keys = [
        'duration-on-core', 'cputime'
    ]
    io_read_keys = ['disk-bytes-read', 'io-bytes-read']
    io_write_keys = ['disk-bytes-written', 'io-bytes-written']

    def get_thread_key(r: Dict[str, Any]) -> Optional[str]:
        for k in thread_keys:
            if r.get(k):
                return str(r[k])
        return None

    for rows in rows_candidates:
        for r in rows:
            # 限定进程
            if not match_process_name(r, proc_name):
                # 若无进程字段，则无法过滤，跳过
                if ('process' in r) or ('process-name' in r):
                    continue
            th = get_thread_key(r)
            if not th:
                continue
            # CPU time 累加
            cpu_ns: Optional[float] = None
            for ck in cpu_time_keys:
                v = sanitize_number(r.get(ck))
                if v is not None:
                    cpu_ns = (cpu_ns or 0.0) + v
            if cpu_ns is not None:
                cpu_by_thread[th] = cpu_by_thread.get(th, 0.0) + cpu_ns

            # IO 差值(若可用)
            io_delta = 0.0
            has_io = False
            for rk in io_read_keys:
                v = sanitize_number(r.get(rk))
                if v is not None:
                    io_delta += v
                    has_io = True
            for wk in io_write_keys:
                v = sanitize_number(r.get(wk))
                if v is not None:
                    io_delta += v
                    has_io = True
            if has_io:
                io_by_thread[th] = io_by_thread.get(th, 0.0) + io_delta

    result: List[Dict[str, Any]] = []
    for th, cpu_ns in cpu_by_thread.items():
        cpu_s = seconds_from_ns(cpu_ns) or 0.0
        io_bytes = io_by_thread.get(th)
        result.append({
            'thread': th,
            'cpu_time_s': round(cpu_s, 6),
            'io_delta_bytes': None if io_bytes is None else int(io_bytes)
        })

    result.sort(key=lambda x: x['cpu_time_s'], reverse=True)
    return result


# ------------------------------ HTML Helpers ---------------------------------

def html_line_chart(title: str, series: List[Tuple[str, List[Tuple[float, Optional[float]]]]]) -> str:
    """生成简单的 Chart.js 折线图 HTML。
    series: [ (label, [(x, y), ...]), ... ]
    """
    datasets_js = []
    colors = [
        '#FF6B6B', '#4D96FF', '#6BCB77', '#F7B267', '#845EC2', '#00C9A7'
    ]
    for idx, (label, points) in enumerate(series):
        color = colors[idx % len(colors)]
        data_js = ",".join([f"{{x:{x:.6f},y:{'null' if y is None else float(y)}}}" for x, y in points])
        datasets_js.append(
            f"{{label: {json.dumps(label)}, data: [{data_js}], borderColor: '{color}', fill: false, tension: 0.1}}"
        )
    datasets_str = ",".join(datasets_js)

    return f"""
<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{title}</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, Helvetica, Arial, sans-serif; padding: 20px; }}
    h1 {{ font-size: 20px; margin: 0 0 10px; }}
    .chart {{ height: 420px; }}
  </style>
  </head>
  <body>
    <h1>{title}</h1>
    <canvas id="c" class="chart"></canvas>
    <script>
      const ctx = document.getElementById('c').getContext('2d');
      new Chart(ctx, {{
        type: 'line',
        data: {{ datasets: [{datasets_str}] }},
        options: {{
          parsing: false,
          scales: {{
            x: {{ type: 'linear', title: {{ display: true, text: 'Time (s)' }} }},
            y: {{ title: {{ display: true, text: 'Value' }} }}
          }},
          plugins: {{ legend: {{ position: 'bottom' }} }}
        }}
      }});
    </script>
  </body>
</html>
"""


# 新增: 简单柱状图 HTML 生成
def html_bar_chart(title: str, labels: List[str], dataset_label: str, data: List[Optional[float]], y_axis_title: str = "Value") -> str:
    safe_labels = [json.dumps(l) for l in labels]
    # 用 null 占位 None，Chart.js 会自动跳过
    data_js = ",".join(["null" if (v is None) else str(float(v)) for v in data])
    labels_js = ",".join(safe_labels)
    return f"""
<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{title}</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, Helvetica, Arial, sans-serif; padding: 20px; }}
    h1 {{ font-size: 20px; margin: 0 0 10px; }}
    .chart {{ height: 520px; }}
    .wrapper {{ max-width: 1280px; }}
  </style>
  </head>
  <body>
    <div class="wrapper">
      <h1>{title}</h1>
      <canvas id="c" class="chart"></canvas>
    </div>
    <script>
      const ctx = document.getElementById('c').getContext('2d');
      new Chart(ctx, {{
        type: 'bar',
        data: {{
          labels: [{labels_js}],
          datasets: [{{
            label: {json.dumps(dataset_label)},
            data: [{data_js}],
            backgroundColor: 'rgba(77,150,255,0.8)',
            borderColor: 'rgba(77,150,255,1)',
            borderWidth: 1
          }}]
        }},
        options: {{
          indexAxis: 'y',
          responsive: true,
          maintainAspectRatio: false,
          scales: {{
            x: {{ title: {{ display: true, text: {json.dumps(y_axis_title)} }} }},
            y: {{ ticks: {{ autoSkip: false, maxRotation: 0, minRotation: 0 }} }}
          }},
          plugins: {{ legend: {{ display: true, position: 'bottom' }} }}
        }}
      }});
    </script>
  </body>
</html>
"""


# ------------------------------ Main Flow ------------------------------------

def save_csv(path: Path, rows: List[Dict[str, Any]], header: Optional[List[str]] = None) -> None:
    import csv
    ensure_dir(path.parent)
    if not rows:
        write_text(path, "")
        return
    if header is None:
        # 取并集保持顺序
        keys: List[str] = []
        for r in rows:
            for k in r.keys():
                if k not in keys:
                    keys.append(k)
        header = keys
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main():
    parser = argparse.ArgumentParser(description="Analyze a multi-instrument trace into CSV/HTML outputs")
    parser.add_argument('--trace', required=True, help='Path to .trace (directory)')
    parser.add_argument('--out', default=OUTPUT_DIR_DEFAULT, help='Output directory')
    parser.add_argument('--process', default='neteasemusic', help='Target process name (default: neteasemusic)')
    args = parser.parse_args()

    trace_path = Path(args.trace)
    if not trace_path.exists():
        print(f"⚠️ Trace not found, will fall back to existing XML in out dir: {trace_path}")

    out_dir = Path(args.out)
    ensure_dir(out_dir)
    print(f"🔎 Discover schemas...")
    schemas: List[str] = []
    if trace_path.exists():
        schemas = discover_schemas(trace_path)
    print(f"  Found {len(schemas)} schemas via trace")

    # Export required schemas if present
    exported: Dict[str, List[Dict[str, Any]]] = {}

    def try_export(schema: str) -> List[Dict[str, Any]]:
        xml_text: Optional[str] = None
        # 优先从 trace 导出
        if schemas and (schema in schemas):
            xml_text = xctrace_export_schema(trace_path, schema)
        # 若导出失败/无 trace，尝试从已有 out_dir 读取
        if not xml_text:
            existing = out_dir / f"{schema}_data.xml"
            if existing.exists():
                try:
                    xml_text = existing.read_text(encoding='utf-8')
                except Exception:
                    xml_text = None
        if not xml_text:
            return []
        # 优先尝试严格列映射解析，否则退回通用解析
        rows = parse_rows_with_schema(xml_text)
        if not rows:
            rows = parse_rows(xml_text)
        # 将文本写回(统一输出)
        write_text(out_dir / f"{schema}_data.xml", xml_text)
        return rows

    # Activity Monitor
    am_rows_all: List[Dict[str, Any]] = []
    for s in ACTIVITY_MONITOR_SCHEMAS:
        am_rows_all.extend(try_export(s))

    # Core Animation FPS
    fps_rows: List[Dict[str, Any]] = []
    for s in CORE_ANIM_FPS_SCHEMAS:
        fps_rows.extend(try_export(s))

    # Hitches
    hitches_rows_list: List[List[Dict[str, Any]]] = []
    for s in HITCHES_SCHEMAS:
        rows = try_export(s)
        if rows:
            hitches_rows_list.append(rows)

    # Time Profiler (可选, 用于线程补充)
    tp_rows: List[Dict[str, Any]] = []
    for s in TIME_PROFILER_SCHEMAS:
        tp_rows.extend(try_export(s))

    # ---------------- 1) 活跃进程 CPU 排行 ----------------
    print("✅ Step1: Active process CPU ranking...")
    rank_rows = step_active_process_cpu(am_rows_all)
    save_csv(out_dir / 'active_process_cpu_ranking.csv', rank_rows, header=['process', 'avg_cpu_percent', 'samples'])
    # HTML 可视化（Top N，避免过长）
    if rank_rows:
        top_n = 50
        labels = [r['process'] for r in rank_rows[:top_n]]
        values = [r.get('avg_cpu_percent') for r in rank_rows[:top_n]]
        write_text(out_dir / 'active_process_cpu_ranking.html', html_bar_chart('Active Processes by Avg CPU %', labels, 'Avg CPU %', values, 'Avg CPU %'))

    # 输出可用进程名，便于校验
    processes = sorted({
        (r.get('process-name') or (str(r.get('process')).split('(')[0].strip() if r.get('process') else ''))
        for r in am_rows_all
    } - {''})
    write_text(out_dir / 'available_processes.txt', "\n".join(processes))

    # ---------------- 2) FPS/GPU 时间线 --------------------
    print("✅ Step2: FPS & GPU utilization timeline...")
    fps_timeline = step_fps_gpu_timeline(fps_rows)
    save_csv(out_dir / 'fps_gpu_timeline.csv', fps_timeline, header=['time_s', 'duration_s', 'fps', 'gpu_util_percent'])
    # HTML
    fps_series = [
        ("FPS", [(r['time_s'], r.get('fps')) for r in fps_timeline]),
        ("GPU %", [(r['time_s'], r.get('gpu_util_percent')) for r in fps_timeline])
    ]
    write_text(out_dir / 'fps_gpu_timeline.html', html_line_chart('FPS & GPU Utilization Timeline', fps_series))

    # ---------------- 3) 进程 CPU 时间线 -------------------
    print(f"✅ Step3: Process CPU timeline ({args.process})...")
    proc_cpu_timeline = step_process_cpu_timeline(am_rows_all, args.process)
    # 若为空，回退用 time-profile 估算
    if not proc_cpu_timeline and tp_rows:
        # 以 0.2s 窗口做采样占比估算
        bins: Dict[float, Dict[str, int]] = {}
        for r in tp_rows:
            if not r.get('sample-time') and r.get('time'):
                r['sample-time'] = r['time']
            t = seconds_from_ns(sanitize_number(r.get('sample-time')))
            if t is None:
                continue
            b = round((t // 0.2) * 0.2, 1)
            d = bins.setdefault(b, {'proc': 0, 'all': 0})
            d['all'] += 1
            if match_process_name(r, args.process):
                d['proc'] += 1
        proc_cpu_timeline = [
            {'time_s': b, 'cpu_percent': (v['proc'] / v['all'] * 100.0 if v['all'] else 0.0)}
            for b, v in sorted(bins.items())
        ]
    save_csv(out_dir / f'{args.process}_cpu_timeline.csv', proc_cpu_timeline, header=['time_s', 'cpu_percent'])
    write_text(out_dir / f'{args.process}_cpu_timeline.html', html_line_chart(f'CPU Timeline - {args.process}', [("CPU %", [(r['time_s'], r.get('cpu_percent')) for r in proc_cpu_timeline])]))

    # ---------------- 4) 进程内存时间线 --------------------
    print(f"✅ Step4: Process Memory timeline ({args.process})...")
    proc_mem_timeline = step_process_memory_timeline(am_rows_all, args.process)
    save_csv(out_dir / f'{args.process}_memory_timeline.csv', proc_mem_timeline, header=['time_s', 'rss_bytes', 'heap_bytes'])
    # 转换为 MiB 显示
    rss_series = [(r['time_s'], (r['rss_bytes'] / (1024*1024) if r.get('rss_bytes') else None)) for r in proc_mem_timeline]
    heap_series = [(r['time_s'], (r['heap_bytes'] / (1024*1024) if r.get('heap_bytes') else None)) for r in proc_mem_timeline]
    write_text(out_dir / f'{args.process}_memory_timeline.html', html_line_chart(f'Memory Timeline - {args.process}', [("RSS MiB", rss_series), ("Heap MiB", heap_series)]))

    # ---------------- 5) 进程 Hitches 时间线 ---------------
    print(f"✅ Step5: Process Hitches timeline ({args.process})...")
    hitches_timeline = step_process_hitches_timeline(hitches_rows_list, args.process)

    # 若 FPS 为空，回退使用 display-surface-swap 计算
    if not fps_timeline:
        swap_rows = try_export('display-surface-swap')
        if swap_rows:
            fps_timeline = compute_fps_from_swaps(swap_rows)
            save_csv(out_dir / 'fps_gpu_timeline.csv', fps_timeline, header=['time_s', 'duration_s', 'fps', 'gpu_util_percent'])
            write_text(out_dir / 'fps_gpu_timeline.html', html_line_chart('FPS Timeline (from display-surface-swap)', [("FPS", [(r['time_s'], r.get('fps')) for r in fps_timeline])]))
    save_csv(out_dir / f'{args.process}_hitches_timeline.csv', hitches_timeline, header=['time_s', 'duration_s'])
    write_text(out_dir / f'{args.process}_hitches_timeline.html', html_line_chart(f'Hitches Timeline - {args.process}', [("Hitch Duration (s)", [(r['time_s'], r.get('duration_s')) for r in hitches_timeline])]))

    # ---------------- 6) 线程 CPU & IO 排行 ----------------
    print(f"✅ Step6: Thread CPU/IO ranking ({args.process})...")
    thread_rows_sources: List[List[Dict[str, Any]]] = []
    # 优先从已导出的通用 thread-info / cpu-state / time-profile 中取
    # 这些 schema 是否存在由 try_export 决定
    for schema_name in ['thread-info', 'cpu-state', 'cpu-narrative']:
        rows = try_export(schema_name)
        if rows:
            thread_rows_sources.append(rows)
    if tp_rows:
        thread_rows_sources.append(tp_rows)

    thread_rank = step_thread_cpu_and_io(thread_rows_sources, args.process)
    # 若基于 duration-on-core 无法计算，则用 time-profile 的样本数近似
    if not thread_rank and tp_rows:
        from collections import Counter
        cnt = Counter()
        for r in tp_rows:
            if match_process_name(r, args.process):
                th = r.get('thread') or r.get('thread-name') or r.get('thread-id')
                if th:
                    cnt[str(th)] += 1
        thread_rank = [{'thread': th, 'cpu_time_s': None, 'io_delta_bytes': None, 'samples': n} for th, n in cnt.most_common()]
        # 保存包含 samples 的扩展列
        save_csv(out_dir / f'{args.process}_thread_cpu_io_ranking.csv', thread_rank, header=None)
    else:
        save_csv(out_dir / f'{args.process}_thread_cpu_io_ranking.csv', thread_rank, header=['thread', 'cpu_time_s', 'io_delta_bytes'])

    # 线程排行 HTML 可视化
    if thread_rank:
        top_n = 50
        # 优先基于 CPU 时间作图；若不可用，退回 samples
        has_cpu_time = any((tr.get('cpu_time_s') is not None) for tr in thread_rank)
        labels = []
        values: List[Optional[float]] = []
        if has_cpu_time:
            for r in thread_rank[:top_n]:
                labels.append(str(r.get('thread', 'Unknown')))
                values.append(r.get('cpu_time_s'))
            title = f"Thread CPU Time Ranking - {args.process}"
            y_title = "CPU Time (s)"
            dataset_label = "CPU Time (s)"
        else:
            for r in thread_rank[:top_n]:
                labels.append(str(r.get('thread', 'Unknown')))
                values.append(float(r.get('samples', 0)))
            title = f"Thread Sample Count Ranking - {args.process}"
            y_title = "Samples"
            dataset_label = "Samples"
        write_text(out_dir / f'{args.process}_thread_cpu_io_ranking.html', html_bar_chart(title, labels, dataset_label, values, y_title))

    # 汇总说明
    summary = {
        'trace': str(trace_path),
        'process': args.process,
        'outputs': [
            'active_process_cpu_ranking.csv',
            'fps_gpu_timeline.csv', 'fps_gpu_timeline.html',
            f'{args.process}_cpu_timeline.csv', f'{args.process}_cpu_timeline.html',
            f'{args.process}_memory_timeline.csv', f'{args.process}_memory_timeline.html',
            f'{args.process}_hitches_timeline.csv', f'{args.process}_hitches_timeline.html',
            f'{args.process}_thread_cpu_io_ranking.csv'
        ]
    }
    write_text(out_dir / 'SUMMARY.json', json.dumps(summary, indent=2, ensure_ascii=False))
    print("🎉 Done. See:", out_dir)


if __name__ == '__main__':
    main()


