#!/usr/bin/env python3
"""
增强版线程 CPU 时间分析器
支持 JSON 导出和 HTML 可视化
"""

import xml.etree.ElementTree as ET
from collections import defaultdict, Counter
from dataclasses import dataclass
from typing import Dict, List, Optional
import json
import os

@dataclass
class ThreadSample:
    """线程样本数据"""
    sample_time: float  # 采样时间（秒）
    thread_name: str    # 线程名称
    process_name: str   # 进程名称
    core: int          # CPU 核心
    weight: float      # 权重（毫秒）
    stack_frames: List[str]  # 调用栈


class EnhancedThreadCPUAnalyzer:
    """增强版线程 CPU 分析器"""
    
    def __init__(self, time_profile_file: str):
        self.time_profile_file = time_profile_file
        self.samples: List[ThreadSample] = []
        self.thread_stats: Dict[str, Dict] = defaultdict(lambda: {
            'total_time': 0.0,
            'sample_count': 0,
            'process_name': '',
            'cores_used': set(),
            'stack_frames': Counter()
        })
        # 存储引用映射
        self.ref_map: Dict[str, ET.Element] = {}
        
    def parse_time_profile(self):
        """解析 time_profile 数据"""
        print(f"解析文件: {self.time_profile_file}")
        
        try:
            tree = ET.parse(self.time_profile_file)
            root = tree.getroot()
            
            # 首先构建引用映射
            self._build_ref_map(root)
            
            # 查找所有 row 元素
            rows = root.findall(".//row")
            print(f"找到 {len(rows)} 个样本行")
            
            for i, row in enumerate(rows):
                sample = self._parse_row(row)
                if sample:
                    self.samples.append(sample)
                    
                    # 更新线程统计
                    thread_key = f"{sample.thread_name} ({sample.process_name})"
                    self.thread_stats[thread_key]['total_time'] += sample.weight
                    self.thread_stats[thread_key]['sample_count'] += 1
                    self.thread_stats[thread_key]['process_name'] = sample.process_name
                    self.thread_stats[thread_key]['cores_used'].add(sample.core)
                    
                    # 统计调用栈
                    if sample.stack_frames:
                        top_frame = sample.stack_frames[0]
                        self.thread_stats[thread_key]['stack_frames'][top_frame] += 1
                    
                    if (i + 1) % 100 == 0:
                        print(f"  已解析 {i + 1} 个样本...")
            
            print(f"解析完成，共 {len(self.samples)} 个有效样本")
            
        except Exception as e:
            print(f"解析失败: {e}")
            raise
    
    def _build_ref_map(self, root: ET.Element):
        """构建引用映射表"""
        print("构建引用映射表...")
        
        # 遍历所有元素，记录有 id 属性的元素
        for elem in root.iter():
            elem_id = elem.get('id')
            if elem_id:
                self.ref_map[elem_id] = elem
        
        print(f"找到 {len(self.ref_map)} 个引用元素")
    
    def _resolve_ref(self, elem: ET.Element) -> ET.Element:
        """解析引用元素"""
        ref_id = elem.get('ref')
        if ref_id and ref_id in self.ref_map:
            return self.ref_map[ref_id]
        return elem
    
    def _parse_row(self, row_elem) -> Optional[ThreadSample]:
        """解析单个样本行"""
        try:
            # 查找必要元素（直接子元素）
            sample_time_elem = row_elem.find("sample-time")
            thread_elem = row_elem.find("thread")
            process_elem = row_elem.find("process")
            core_elem = row_elem.find("core")
            weight_elem = row_elem.find("weight")
            backtrace_elem = row_elem.find("backtrace")
            
            # 调试信息
            if sample_time_elem is None:
                return None
            if thread_elem is None:
                return None
            if process_elem is None:
                return None
            
            # 解析时间
            time_str = sample_time_elem.get("fmt", "0")
            sample_time = self._parse_time_string(time_str)
            
            # 解析线程信息（处理引用）
            thread_elem = self._resolve_ref(thread_elem)
            thread_fmt = thread_elem.get("fmt", "")
            thread_name = thread_fmt.split("(")[0].strip() if "(" in thread_fmt else thread_fmt
            
            # 解析进程信息（处理引用）
            process_elem = self._resolve_ref(process_elem)
            process_fmt = process_elem.get("fmt", "")
            process_name = process_fmt.split("(")[0].strip() if "(" in process_fmt else process_fmt
            
            # 解析核心（处理引用）
            core = 0
            if core_elem is not None:
                core_elem = self._resolve_ref(core_elem)
                core_fmt = core_elem.get("fmt", "")
                if "CPU" in core_fmt:
                    try:
                        core = int(core_fmt.split()[1])
                    except (IndexError, ValueError):
                        core = 0
            
            # 解析权重（处理引用）
            weight = 1.0  # 默认 1ms
            if weight_elem is not None:
                weight_elem = self._resolve_ref(weight_elem)
                weight_str = weight_elem.get("fmt", "1.00 ms")
                try:
                    weight = float(weight_str.split()[0]) / 1000000.0  # 转换为秒
                except (IndexError, ValueError):
                    weight = 1.0 / 1000000.0
            
            # 解析调用栈
            stack_frames = []
            if backtrace_elem is not None:
                for frame_elem in backtrace_elem.findall(".//frame"):
                    frame_elem = self._resolve_ref(frame_elem)
                    frame_name = frame_elem.get("name", "")
                    if frame_name and frame_name != "<deduplicated_symbol>":
                        stack_frames.append(frame_name)
            
            return ThreadSample(
                sample_time=sample_time,
                thread_name=thread_name,
                process_name=process_name,
                core=core,
                weight=weight,
                stack_frames=stack_frames
            )
            
        except Exception as e:
            return None
    
    def _parse_time_string(self, time_str: str) -> float:
        """解析时间字符串"""
        try:
            # 格式: "00:00.340.331" -> 提取秒数
            if "." in time_str:
                parts = time_str.split(".")
                if len(parts) >= 3:
                    # 取第二部分作为秒数
                    return float(parts[1]) + float(parts[2]) / 1000000.0
                else:
                    return float(time_str.split(".")[-1]) / 1000000.0
            else:
                return 0.0
        except:
            return 0.0
    
    def analyze_thread_cpu_time(self):
        """分析线程 CPU 时间"""
        print(f"\n=== 线程 CPU 时间分析 ===")
        print(f"总样本数: {len(self.samples)}")
        
        # 计算总时间
        total_time = sum(sample.weight for sample in self.samples)
        print(f"总采样时间: {total_time:.6f} 秒")
        
        # 按 CPU 时间排序线程
        sorted_threads = sorted(
            self.thread_stats.items(),
            key=lambda x: x[1]['total_time'],
            reverse=True
        )
        
        print(f"\n=== 线程 CPU 时间排名 (前20) ===")
        for i, (thread_name, stats) in enumerate(sorted_threads[:20]):
            percentage = (stats['total_time'] / total_time) * 100 if total_time > 0 else 0
            cores_str = ", ".join(map(str, sorted(stats['cores_used'])))
            
            print(f"{i+1:2d}. {thread_name}")
            print(f"    CPU 时间: {stats['total_time']:.6f} 秒 ({percentage:.2f}%)")
            print(f"    样本数: {stats['sample_count']}")
            print(f"    使用核心: {cores_str}")
            
            # 显示主要调用栈
            if stats['stack_frames']:
                top_frames = stats['stack_frames'].most_common(3)
                print(f"    主要函数: {', '.join([f'{frame}({count})' for frame, count in top_frames])}")
            print()
    
    def analyze_process_cpu_time(self):
        """分析进程 CPU 时间"""
        print(f"\n=== 进程 CPU 时间分析 ===")
        
        process_stats = defaultdict(lambda: {
            'total_time': 0.0,
            'sample_count': 0,
            'threads': set()
        })
        
        for sample in self.samples:
            process_stats[sample.process_name]['total_time'] += sample.weight
            process_stats[sample.process_name]['sample_count'] += 1
            process_stats[sample.process_name]['threads'].add(sample.thread_name)
        
        # 按 CPU 时间排序进程
        sorted_processes = sorted(
            process_stats.items(),
            key=lambda x: x[1]['total_time'],
            reverse=True
        )
        
        total_time = sum(sample.weight for sample in self.samples)
        
        for i, (process_name, stats) in enumerate(sorted_processes[:15]):
            percentage = (stats['total_time'] / total_time) * 100 if total_time > 0 else 0
            print(f"{i+1:2d}. {process_name}")
            print(f"    CPU 时间: {stats['total_time']:.6f} 秒 ({percentage:.2f}%)")
            print(f"    样本数: {stats['sample_count']}")
            print(f"    线程数: {len(stats['threads'])}")
            print()
    
    def export_to_json(self, output_file: str):
        """导出分析结果到 JSON"""
        data = {
            "summary": {
                "total_samples": len(self.samples),
                "total_time": sum(sample.weight for sample in self.samples),
                "thread_count": len(self.thread_stats)
            },
            "thread_stats": {
                thread: {
                    "total_time": stats['total_time'],
                    "sample_count": stats['sample_count'],
                    "process_name": stats['process_name'],
                    "cores_used": list(stats['cores_used']),
                    "top_functions": dict(stats['stack_frames'].most_common(10))
                }
                for thread, stats in self.thread_stats.items()
            }
        }
        
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        print(f"分析结果已导出到: {output_file}")
    
    def export_to_html(self, output_file: str):
        """导出分析结果到 HTML 可视化文件"""
        # 获取前20个线程的统计数据
        sorted_threads = sorted(
            self.thread_stats.items(),
            key=lambda x: x[1]['total_time'],
            reverse=True
        )[:20]
        
        # 准备图表数据
        thread_names = [thread[0][:50] + "..." if len(thread[0]) > 50 else thread[0] for thread in sorted_threads]
        thread_times = [thread[1]['total_time'] * 1000000 for thread in sorted_threads]  # 转换为微秒
        thread_samples = [thread[1]['sample_count'] for thread in sorted_threads]
        
        html_content = f"""
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>iOS 线程 CPU 时间分析</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            margin: 0;
            padding: 20px;
            background-color: #f5f5f7;
        }}
        .container {{
            max-width: 1200px;
            margin: 0 auto;
            background: white;
            border-radius: 12px;
            padding: 30px;
            box-shadow: 0 4px 6px rgba(0, 0, 0, 0.1);
        }}
        h1 {{
            color: #1d1d1f;
            text-align: center;
            margin-bottom: 30px;
        }}
        .summary {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }}
        .summary-card {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 20px;
            border-radius: 8px;
            text-align: center;
        }}
        .summary-card h3 {{
            margin: 0 0 10px 0;
            font-size: 14px;
            opacity: 0.9;
        }}
        .summary-card .value {{
            font-size: 24px;
            font-weight: bold;
        }}
        .chart-container {{
            margin: 30px 0;
        }}
        .chart-wrapper {{
            background: white;
            border-radius: 8px;
            padding: 20px;
            margin: 20px 0;
            box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
        }}
        .chart-title {{
            text-align: center;
            color: #1d1d1f;
            margin-bottom: 20px;
            font-size: 18px;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            margin: 20px 0;
            background: white;
            border-radius: 8px;
            overflow: hidden;
            box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
        }}
        th, td {{
            padding: 12px;
            text-align: left;
            border-bottom: 1px solid #e5e5e7;
        }}
        th {{
            background-color: #f5f5f7;
            font-weight: 600;
            color: #1d1d1f;
        }}
        tr:hover {{
            background-color: #f8f8f8;
        }}
        .percentage {{
            color: #007aff;
            font-weight: 600;
        }}
    </style>
</head>
<body>
    <div class="container">
        <h1>🔍 iOS 线程 CPU 时间分析报告</h1>
        
        <div class="summary">
            <div class="summary-card">
                <h3>总样本数</h3>
                <div class="value">{len(self.samples):,}</div>
            </div>
            <div class="summary-card">
                <h3>总采样时间</h3>
                <div class="value">{sum(sample.weight for sample in self.samples) * 1000000:.2f} μs</div>
            </div>
            <div class="summary-card">
                <h3>线程数量</h3>
                <div class="value">{len(self.thread_stats)}</div>
            </div>
        </div>
        
        <div class="chart-wrapper">
            <div class="chart-title">线程 CPU 时间分布 (前20)</div>
            <canvas id="cpuTimeChart" width="400" height="200"></canvas>
        </div>
        
        <div class="chart-wrapper">
            <div class="chart-title">线程样本数分布 (前20)</div>
            <canvas id="sampleCountChart" width="400" height="200"></canvas>
        </div>
        
        <div class="chart-wrapper">
            <div class="chart-title">详细线程统计</div>
            <table>
                <thead>
                    <tr>
                        <th>排名</th>
                        <th>线程名称</th>
                        <th>进程</th>
                        <th>CPU 时间</th>
                        <th>占比</th>
                        <th>样本数</th>
                        <th>使用核心</th>
                    </tr>
                </thead>
                <tbody>
"""
        
        total_time = sum(sample.weight for sample in self.samples)
        for i, (thread_name, stats) in enumerate(sorted_threads):
            percentage = (stats['total_time'] / total_time) * 100 if total_time > 0 else 0
            cores_str = ", ".join(map(str, sorted(stats['cores_used'])))
            html_content += f"""
                    <tr>
                        <td>{i+1}</td>
                        <td>{thread_name}</td>
                        <td>{stats['process_name']}</td>
                        <td>{stats['total_time'] * 1000000:.2f} μs</td>
                        <td class="percentage">{percentage:.2f}%</td>
                        <td>{stats['sample_count']}</td>
                        <td>{cores_str}</td>
                    </tr>
"""
        
        html_content += """
                </tbody>
            </table>
        </div>
    </div>
    
    <script>
        // CPU 时间图表
        const cpuTimeCtx = document.getElementById('cpuTimeChart').getContext('2d');
        new Chart(cpuTimeCtx, {
            type: 'bar',
            data: {
                labels: """ + json.dumps(thread_names) + """,
                datasets: [{
                    label: 'CPU 时间 (μs)',
                    data: """ + json.dumps(thread_times) + """,
                    backgroundColor: 'rgba(102, 126, 234, 0.8)',
                    borderColor: 'rgba(102, 126, 234, 1)',
                    borderWidth: 1
                }]
            },
            options: {
                responsive: true,
                scales: {
                    y: {
                        beginAtZero: true,
                        title: {
                            display: true,
                            text: 'CPU 时间 (微秒)'
                        }
                    },
                    x: {
                        title: {
                            display: true,
                            text: '线程名称'
                        }
                    }
                },
                plugins: {
                    title: {
                        display: true,
                        text: '线程 CPU 时间排名'
                    }
                }
            }
        });
        
        // 样本数图表
        const sampleCountCtx = document.getElementById('sampleCountChart').getContext('2d');
        new Chart(sampleCountCtx, {
            type: 'doughnut',
            data: {
                labels: """ + json.dumps(thread_names) + """,
                datasets: [{
                    data: """ + json.dumps(thread_samples) + """,
                    backgroundColor: [
                        '#FF6384', '#36A2EB', '#FFCE56', '#4BC0C0', '#9966FF',
                        '#FF9F40', '#FF6384', '#C9CBCF', '#4BC0C0', '#FF6384',
                        '#36A2EB', '#FFCE56', '#4BC0C0', '#9966FF', '#FF9F40',
                        '#FF6384', '#C9CBCF', '#4BC0C0', '#FF6384', '#36A2EB'
                    ]
                }]
            },
            options: {
                responsive: true,
                plugins: {
                    title: {
                        display: true,
                        text: '线程样本数分布'
                    },
                    legend: {
                        position: 'right'
                    }
                }
            }
        });
    </script>
</body>
</html>
"""
        
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(html_content)
        
        print(f"HTML 可视化文件已导出到: {output_file}")


def main():
    """主函数"""
    import sys
    
    print("🔍 增强版线程 CPU 时间分析器")
    print("=" * 50)
    
    # 获取命令行参数
    input_file = "time_profile_simple.xml"
    output_json = "thread_cpu_analysis.json"
    output_html = "thread_cpu_analysis.html"
    
    if len(sys.argv) > 1:
        input_file = sys.argv[1]
    if len(sys.argv) > 2:
        output_json = sys.argv[2]
        # 生成对应的 HTML 文件名
        if output_json.endswith('.json'):
            output_html = output_json[:-5] + '.html'
        else:
            output_html = output_json + '.html'
    
    print(f"📁 输入文件: {input_file}")
    print(f"📊 输出 JSON: {output_json}")
    print(f"📈 输出 HTML: {output_html}")
    print()
    
    # 分析指定的文件
    analyzer = EnhancedThreadCPUAnalyzer(input_file)
    
    try:
        # 解析数据
        analyzer.parse_time_profile()
        
        # 分析线程 CPU 时间
        analyzer.analyze_thread_cpu_time()
        
        # 分析进程 CPU 时间
        analyzer.analyze_process_cpu_time()
        
        # 导出结果
        analyzer.export_to_json(output_json)
        analyzer.export_to_html(output_html)
        
        print("✅ 分析完成！")
        print(f"📊 JSON 文件: {output_json}")
        print(f"📈 HTML 文件: {output_html}")
        
    except Exception as e:
        print(f"❌ 分析失败: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
