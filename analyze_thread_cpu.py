#!/usr/bin/env python3
"""
分析线程 CPU 时间
从 xctrace 导出的 time_profile 数据中提取线程 CPU 使用情况
"""

import xml.etree.ElementTree as ET
from collections import defaultdict, Counter
from dataclasses import dataclass
from typing import Dict, List, Optional
import json

@dataclass
class ThreadSample:
    """线程样本数据"""
    sample_time: float  # 采样时间（秒）
    thread_name: str    # 线程名称
    process_name: str   # 进程名称
    core: int          # CPU 核心
    weight: float      # 权重（毫秒）
    stack_frames: List[str]  # 调用栈


class ThreadCPUAnalyzer:
    """线程 CPU 分析器"""
    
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
                print(f"DEBUG: 缺少 sample-time 元素")
                return None
            if thread_elem is None:
                print(f"DEBUG: 缺少 thread 元素")
                return None
            if process_elem is None:
                print(f"DEBUG: 缺少 process 元素")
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
            print(f"DEBUG: 解析异常: {e}")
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


def main():
    """主函数"""
    print("🔍 线程 CPU 时间分析器")
    print("=" * 50)
    
    # 分析 time_profile_simple.xml
    analyzer = ThreadCPUAnalyzer("time_profile_simple.xml")
    
    try:
        # 解析数据
        analyzer.parse_time_profile()
        
        # 分析线程 CPU 时间
        analyzer.analyze_thread_cpu_time()
        
        # 分析进程 CPU 时间
        analyzer.analyze_process_cpu_time()
        
        # 导出结果
        analyzer.export_to_json("thread_cpu_analysis.json")
        
        print("✅ 分析完成！")
        
    except Exception as e:
        print(f"❌ 分析失败: {e}")


if __name__ == "__main__":
    main()
