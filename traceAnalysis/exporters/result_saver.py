#!/usr/bin/env python3
"""
结果保存器模块

负责将分析结果保存为各种格式（JSON、CSV、HTML等）
"""

import json
import time
from pathlib import Path
from typing import Any, Dict, List


class ResultSaver:
    """结果保存器"""
    
    def __init__(self):
        pass
    
    def save_thread_analysis(self, thread_data: List[Dict[str, Any]], output_path: Path, target_process: str):
        """保存线程分析结果为JSON格式"""
        # 保存为JSON
        json_file = output_path.parent / f"{target_process}_thread_cpu_analysis.json"
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump({
                'target_process': target_process,
                'analysis_time': time.strftime('%Y-%m-%d %H:%M:%S'),
                'total_threads': len(thread_data),
                'threads': thread_data
            }, f, indent=2, ensure_ascii=False)
        
        print(f"📊 线程分析结果已保存:")
        print(f"  📄 JSON: {json_file}")
    
    def get_thread_display_name(self, thread: Dict[str, Any]) -> str:
        """获取线程的显示名称"""
        return thread['thread_name'] or f"Thread-{thread['thread_id']}"
