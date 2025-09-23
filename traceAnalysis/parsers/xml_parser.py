#!/usr/bin/env python3
"""
XML解析器模块

负责解析导出的XML文件，提取线程和进程信息
"""

import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

from ..core.constants import Constants


class XMLParser:
    """XML解析器"""
    
    def __init__(self):
        pass
    
    def parse_thread_cpu_data(self, xml_files: Dict[str, Path], target_process: str) -> List[Dict[str, Any]]:
        """解析XML文件，提取目标进程的线程CPU时间数据"""
        print(f"🧮 正在解析目标进程 '{target_process}' 的线程CPU数据...")
        
        # 优先查找的schema，按重要性排序
        priority_schemas = [
            'time-profile',
            'thread-info', 
            'cpu-state',
            'cpu-narrative',
            'thread-state-trace'
        ]
        
        thread_data = defaultdict(lambda: {
            'thread_name': '',
            'thread_id': '',
            'cpu_time_ns': 0,
            'samples': 0,
            'process_name': '',
            'pid': ''
        })
        
        # 按优先级处理schema
        for schema in priority_schemas:
            if schema in xml_files:
                print(f"  📊 处理 {schema}...")
                self._parse_schema_for_threads(xml_files[schema], target_process, thread_data)
        
        # 处理其他可能包含线程信息的schema
        other_schemas = [s for s in xml_files.keys() if s not in priority_schemas]
        for schema in other_schemas:
            if any(keyword in schema.lower() for keyword in ['thread', 'cpu', 'time', 'profile']):
                print(f"  📊 处理 {schema}...")
                self._parse_schema_for_threads(xml_files[schema], target_process, thread_data)
        
        # 转换为列表并计算CPU时间差值
        result = []
        for thread_key, data in thread_data.items():
            if data['cpu_time_ns'] > 0:  # 只包含有CPU时间的线程
                cpu_time_s = data['cpu_time_ns'] / Constants.NS_PER_S
                result.append({
                    'thread_name': data['thread_name'] or thread_key,
                    'thread_id': data['thread_id'],
                    'cpu_time_s': round(cpu_time_s, 6),
                    'cpu_time_ns': data['cpu_time_ns'],
                    'samples': data['samples'],
                    'process_name': data['process_name'],
                    'pid': data['pid']
                })
        
        # 按CPU时间降序排序
        result.sort(key=lambda x: x['cpu_time_s'], reverse=True)
        
        print(f"✅ 解析完成，找到 {len(result)} 个线程的CPU数据")
        return result
    
    def _parse_schema_for_threads(self, xml_file: Path, target_process: str, thread_data: Dict):
        """解析单个schema XML文件中的线程数据"""
        try:
            xml_content = xml_file.read_text(encoding='utf-8')
            root = ET.fromstring(xml_content)
            
            # 构建ID映射表
            id_map = self._build_id_value_map(root)
            
            # 解析每一行数据
            for row in root.findall('.//row'):
                row_data = self._extract_row_dict_with_refs(row, id_map)
                
                # 检查是否匹配目标进程
                if not self._matches_target_process(row_data, target_process):
                    continue
                
                # 提取线程信息
                thread_info = self._extract_thread_info(row_data)
                if not thread_info['thread_key']:
                    continue
                
                # 累积CPU时间数据
                thread_key = thread_info['thread_key']
                if thread_key not in thread_data:
                    thread_data[thread_key] = {
                        'thread_name': thread_info['thread_name'],
                        'thread_id': thread_info['thread_id'],
                        'cpu_time_ns': 0,
                        'samples': 0,
                        'process_name': thread_info['process_name'],
                        'pid': thread_info['pid']
                    }
                # 累加CPU时间
                cpu_time = self._extract_cpu_time(row_data)
                if cpu_time > 0:
                    thread_data[thread_key]['cpu_time_ns'] += cpu_time
                    thread_data[thread_key]['samples'] += 1
                
        except Exception as e:
            print(f"    ⚠️ 解析 {xml_file.name} 时出错: {e}")
    
    def _build_id_value_map(self, root: ET.Element) -> Dict[str, str]:
        """构建ID到值的映射表。优化版本，减少内存使用。"""
        id_map = {}
        # 使用迭代器减少内存占用
        for elem in root.iter():
            elem_id = elem.get('id')
            if elem_id:
                # 优先使用 fmt 属性，其次使用 text
                value = elem.get('fmt') or elem.text or ""
                id_map[elem_id] = value
        return id_map
    
    def _extract_row_dict_with_refs(self, row_elem: ET.Element, id_map: Dict[str, str]) -> Dict[str, Any]:
        """提取行数据，处理引用。优化版本。"""
        row_data = {}
        for child in row_elem:
            key = child.tag
            ref_id = child.get('ref')
            if ref_id:
                row_data[key] = id_map.get(ref_id, "")
            else:
                # 优先使用 fmt 属性，其次使用 text
                row_data[key] = child.get('fmt') or child.text or ""
        return row_data
    
    def _matches_target_process(self, row_data: Dict[str, Any], target_process: str) -> bool:
        """检查行数据是否匹配目标进程"""
        for field in Constants.PROCESS_FIELDS:
            if field in row_data and row_data[field]:
                process_text = str(row_data[field]).lower()
                target_lower = target_process.lower()
                
                # 如果目标进程包含PID信息，进行精确匹配
                if 'pid:' in target_lower or '(pid:' in target_lower:
                    # 提取目标进程的PID
                    target_pid_match = re.search(r'pid:\s*(\d+)', target_lower)
                    if target_pid_match:
                        target_pid = target_pid_match.group(1)
                        # 检查进程文本中是否包含相同的PID
                        if f'({target_pid})' in process_text or f'pid: {target_pid}' in process_text:
                            # 进一步检查进程名是否匹配
                            target_name = target_lower.split('(')[0].strip()
                            # 对于线程字段，进程名可能在括号内
                            if 'pid:' in process_text:
                                # 格式: "Thread Name (processname, pid: 6411)"
                                bracket_content = process_text[process_text.find('('):process_text.rfind(')')+1]
                                if f'{target_name},' in bracket_content or f'{target_name} ' in bracket_content:
                                    return True
                            else:
                                # 格式: "processname (6411)"
                                process_name = process_text.split('(')[0].strip()
                                if target_name in process_name:
                                    return True
                    # 如果没有找到PID格式，尝试直接匹配
                    if target_lower in process_text:
                        return True
                else:
                    # 移除PID信息进行进程名匹配
                    if '(' in process_text:
                        process_name = process_text.split('(')[0].strip()
                    else:
                        process_name = process_text
                        
                    if ',' in process_name:
                        process_name = process_name.split(',')[0].strip()
                    
                    # 检查是否匹配进程名
                    if target_lower in process_name or target_lower in process_text:
                        return True
        
        return False
    
    def _extract_thread_info(self, row_data: Dict[str, Any]) -> Dict[str, str]:
        """提取线程信息"""
        
        thread_name = ""
        thread_id = ""
        thread_key = ""
        
        # 提取线程名称和ID
        for field in Constants.THREAD_FIELDS:
            if field in row_data and row_data[field]:
                value = str(row_data[field])
                if 'id' in field.lower() or field == 'tid':
                    thread_id = value
                else:
                    thread_name = value
                
                if not thread_key:
                    thread_key = value
        
        # 提取进程信息
        process_name = ""
        for field in Constants.PROCESS_FIELDS[:3]:  # 只使用进程相关字段
            if field in row_data and row_data[field]:
                process_name = str(row_data[field])
                break
        
        pid = ""
        for field in Constants.PID_FIELDS:
            if field in row_data and row_data[field]:
                pid = str(row_data[field])
                break
        
        return {
            'thread_key': thread_key,
            'thread_name': thread_name,
            'thread_id': thread_id,
            'process_name': process_name,
            'pid': pid
        }
    
    def _extract_cpu_time(self, row_data: Dict[str, Any]) -> float:
        """提取CPU时间（纳秒）"""
        for field in Constants.CPU_FIELDS:
            if field in row_data and row_data[field]:
                try:
                    value_str = str(row_data[field]).replace(',', '').strip()
                    
                    # 处理带单位的时间值，如 "1.00 ms"
                    if 'ms' in value_str.lower():
                        # 提取数值部分并转换为纳秒
                        num_str = value_str.lower().replace('ms', '').strip()
                        ms_value = float(num_str)
                        return ms_value * Constants.NS_PER_MS
                    elif 's' in value_str.lower() and 'ms' not in value_str.lower():
                        # 处理秒单位
                        num_str = value_str.lower().replace('s', '').strip()
                        s_value = float(num_str)
                        return s_value * Constants.NS_PER_S
                    else:
                        # 假设已经是纳秒
                        return float(value_str)
                except (ValueError, TypeError):
                    continue
        
        return 0.0
