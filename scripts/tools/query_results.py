#!/usr/bin/env python3
"""
快速查询分析结果
"""

import json
import sys
import argparse
from typing import Dict, Any

class ResultQuery:
    """结果查询器"""
    
    def __init__(self, json_file: str):
        self.json_file = json_file
        self.data = self._load_data()
    
    def _load_data(self) -> Dict[str, Any]:
        """加载 JSON 数据"""
        try:
            with open(self.json_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except FileNotFoundError:
            print(f"❌ 错误: 找不到文件 '{self.json_file}'")
            sys.exit(1)
        except json.JSONDecodeError:
            print(f"❌ 错误: JSON 文件格式错误")
            sys.exit(1)
    
    def show_summary(self):
        """显示摘要信息"""
        summary = self.data.get('summary', {})
        print("📊 分析摘要")
        print("=" * 40)
        print(f"总样本数: {summary.get('total_samples', 0):,}")
        print(f"总采样时间: {summary.get('total_time', 0) * 1000000:.2f} μs")
        print(f"线程数量: {summary.get('thread_count', 0)}")
        print()
    
    def show_top_threads(self, limit: int = 10):
        """显示前N个线程"""
        thread_stats = self.data.get('thread_stats', {})
        if not thread_stats:
            print("❌ 没有线程统计数据")
            return
        
        # 按 CPU 时间排序
        sorted_threads = sorted(
            thread_stats.items(),
            key=lambda x: x[1]['total_time'],
            reverse=True
        )[:limit]
        
        total_time = sum(stats['total_time'] for stats in thread_stats.values())
        
        print(f"🔥 前 {len(sorted_threads)} 个热点线程")
        print("=" * 60)
        for i, (thread_name, stats) in enumerate(sorted_threads):
            percentage = (stats['total_time'] / total_time) * 100 if total_time > 0 else 0
            cores_str = ", ".join(map(str, sorted(stats['cores_used'])))
            
            print(f"{i+1:2d}. {thread_name}")
            print(f"    CPU 时间: {stats['total_time'] * 1000000:.2f} μs ({percentage:.2f}%)")
            print(f"    样本数: {stats['sample_count']}")
            print(f"    使用核心: {cores_str}")
            
            # 显示主要函数
            top_functions = stats.get('top_functions', {})
            if top_functions:
                top_funcs = list(top_functions.items())[:3]
                func_str = ", ".join([f"{func}({count})" for func, count in top_funcs])
                print(f"    主要函数: {func_str}")
            print()
    
    def search_thread(self, keyword: str):
        """搜索线程"""
        thread_stats = self.data.get('thread_stats', {})
        if not thread_stats:
            print("❌ 没有线程统计数据")
            return
        
        found_threads = []
        for thread_name, stats in thread_stats.items():
            if keyword.lower() in thread_name.lower():
                found_threads.append((thread_name, stats))
        
        if not found_threads:
            print(f"🔍 没有找到包含 '{keyword}' 的线程")
            return
        
        print(f"🔍 找到 {len(found_threads)} 个匹配的线程")
        print("=" * 60)
        
        total_time = sum(stats['total_time'] for stats in thread_stats.values())
        for thread_name, stats in found_threads:
            percentage = (stats['total_time'] / total_time) * 100 if total_time > 0 else 0
            cores_str = ", ".join(map(str, sorted(stats['cores_used'])))
            
            print(f"📌 {thread_name}")
            print(f"    CPU 时间: {stats['total_time'] * 1000000:.2f} μs ({percentage:.2f}%)")
            print(f"    样本数: {stats['sample_count']}")
            print(f"    使用核心: {cores_str}")
            
            # 显示主要函数
            top_functions = stats.get('top_functions', {})
            if top_functions:
                top_funcs = list(top_functions.items())[:3]
                func_str = ", ".join([f"{func}({count})" for func, count in top_funcs])
                print(f"    主要函数: {func_str}")
            print()
    
    def show_process_summary(self):
        """显示进程摘要"""
        thread_stats = self.data.get('thread_stats', {})
        if not thread_stats:
            print("❌ 没有线程统计数据")
            return
        
        # 按进程分组
        process_stats = {}
        for thread_name, stats in thread_stats.items():
            process_name = stats['process_name']
            if process_name not in process_stats:
                process_stats[process_name] = {
                    'total_time': 0.0,
                    'sample_count': 0,
                    'threads': set()
                }
            
            process_stats[process_name]['total_time'] += stats['total_time']
            process_stats[process_name]['sample_count'] += stats['sample_count']
            process_stats[process_name]['threads'].add(thread_name)
        
        # 按 CPU 时间排序
        sorted_processes = sorted(
            process_stats.items(),
            key=lambda x: x[1]['total_time'],
            reverse=True
        )
        
        total_time = sum(stats['total_time'] for stats in thread_stats.values())
        
        print("🏭 进程 CPU 时间排名")
        print("=" * 50)
        for i, (process_name, stats) in enumerate(sorted_processes[:15]):
            percentage = (stats['total_time'] / total_time) * 100 if total_time > 0 else 0
            print(f"{i+1:2d}. {process_name}")
            print(f"    CPU 时间: {stats['total_time'] * 1000000:.2f} μs ({percentage:.2f}%)")
            print(f"    样本数: {stats['sample_count']}")
            print(f"    线程数: {len(stats['threads'])}")
            print()
    
    def export_filtered(self, output_file: str, keyword: str = None, top_n: int = None):
        """导出过滤后的结果"""
        thread_stats = self.data.get('thread_stats', {})
        if not thread_stats:
            print("❌ 没有线程统计数据")
            return
        
        # 过滤线程
        filtered_stats = {}
        if keyword:
            for thread_name, stats in thread_stats.items():
                if keyword.lower() in thread_name.lower():
                    filtered_stats[thread_name] = stats
        elif top_n:
            sorted_threads = sorted(
                thread_stats.items(),
                key=lambda x: x[1]['total_time'],
                reverse=True
            )[:top_n]
            filtered_stats = dict(sorted_threads)
        else:
            filtered_stats = thread_stats
        
        # 创建导出数据
        export_data = {
            "summary": {
                "total_samples": sum(stats['sample_count'] for stats in filtered_stats.values()),
                "total_time": sum(stats['total_time'] for stats in filtered_stats.values()),
                "thread_count": len(filtered_stats),
                "filter": {
                    "keyword": keyword,
                    "top_n": top_n
                }
            },
            "thread_stats": filtered_stats
        }
        
        # 导出到文件
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(export_data, f, indent=2, ensure_ascii=False)
        
        print(f"✅ 过滤结果已导出到: {output_file}")
        print(f"📊 包含 {len(filtered_stats)} 个线程")


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="iOS 线程 CPU 分析结果查询工具")
    parser.add_argument("json_file", help="JSON 结果文件路径")
    parser.add_argument("--summary", action="store_true", help="显示摘要信息")
    parser.add_argument("--top", type=int, metavar="N", help="显示前N个线程")
    parser.add_argument("--search", type=str, metavar="KEYWORD", help="搜索包含关键词的线程")
    parser.add_argument("--process", action="store_true", help="显示进程摘要")
    parser.add_argument("--export", type=str, metavar="FILE", help="导出过滤后的结果")
    parser.add_argument("--keyword", type=str, help="导出时使用的关键词过滤")
    parser.add_argument("--top-n", type=int, help="导出时使用的前N个线程")
    
    args = parser.parse_args()
    
    # 创建查询器
    query = ResultQuery(args.json_file)
    
    # 执行查询
    if args.summary:
        query.show_summary()
    
    if args.top:
        query.show_top_threads(args.top)
    
    if args.search:
        query.search_thread(args.search)
    
    if args.process:
        query.show_process_summary()
    
    if args.export:
        query.export_filtered(args.export, args.keyword, args.top_n)
    
    # 如果没有指定任何操作，显示默认信息
    if not any([args.summary, args.top, args.search, args.process, args.export]):
        query.show_summary()
        query.show_top_threads(10)


if __name__ == "__main__":
    main()
