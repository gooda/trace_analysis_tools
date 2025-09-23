#!/usr/bin/env python3
"""
进程分析器模块

负责分析和检测trace中的进程信息
"""

import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict

from ..core.constants import Constants
from .xml_parser import XMLParser


class ProcessAnalyzer:
    """进程分析器"""
    
    def __init__(self):
        self.xml_parser = XMLParser()
    
    def detect_main_process(self, xml_files: Dict[str, Path]) -> str:
        """自动检测主要进程"""
        process_cpu_time = defaultdict(float)
        
        # 从time-profile或类似schema中统计各进程的CPU时间
        for schema, xml_file in xml_files.items():
            if any(keyword in schema.lower() for keyword in ['time', 'cpu', 'profile']):
                try:
                    xml_content = xml_file.read_text(encoding='utf-8')
                    root = ET.fromstring(xml_content)
                    id_map = self.xml_parser._build_id_value_map(root)
                    
                    for row in root.findall('.//row'):
                        row_data = self.xml_parser._extract_row_dict_with_refs(row, id_map)
                        
                        # 提取进程名
                        process_name = ""
                        for field in ['process-name', 'process', 'processName']:
                            if field in row_data and row_data[field]:
                                process_name = str(row_data[field])
                                if '(' in process_name:
                                    process_name = process_name.split('(')[0].strip()
                                break
                        
                        if process_name and process_name not in Constants.SYSTEM_PROCESSES:
                            cpu_time = self.xml_parser._extract_cpu_time(row_data)
                            if cpu_time > 0:
                                process_cpu_time[process_name] += cpu_time
                
                except Exception:
                    continue
        
        # 返回CPU时间最多的进程（排除系统进程）
        if process_cpu_time:
            main_process = max(process_cpu_time.items(), key=lambda x: x[1])[0]
            return main_process
        
        return "Unknown"
    
    def find_all_matching_processes(self, xml_files: Dict[str, Path], target_process: str) -> Dict[str, Dict]:
        """找到所有匹配的进程实例，返回进程信息包括线程数"""
        matching_processes = {}
        
        # 从thread-info中收集线程信息，按进程分组
        for schema, xml_file in xml_files.items():
            if 'thread' in schema.lower():
                try:
                    xml_content = xml_file.read_text(encoding='utf-8')
                    root = ET.fromstring(xml_content)
                    id_map = self.xml_parser._build_id_value_map(root)
                    
                    for row in root.findall('.//row'):
                        row_data = self.xml_parser._extract_row_dict_with_refs(row, id_map)
                        
                        # 检查是否匹配目标进程
                        if self.xml_parser._matches_target_process(row_data, target_process):
                            # 提取进程信息
                            process_info = self._extract_process_info(row_data)
                            if process_info['process_name'] and process_info['pid']:
                                key = f"{process_info['process_name']} (pid: {process_info['pid']})"
                                if key not in matching_processes:
                                    matching_processes[key] = {
                                        'process_name': process_info['process_name'],
                                        'pid': process_info['pid'],
                                        'thread_count': 0,
                                        'cpu_time': 0.0
                                    }
                                
                                # 统计线程数
                                matching_processes[key]['thread_count'] += 1
                                
                except Exception as e:
                    continue
        
        # 从time-profile中收集CPU时间信息
        for schema, xml_file in xml_files.items():
            if 'time' in schema.lower() and 'profile' in schema.lower():
                try:
                    xml_content = xml_file.read_text(encoding='utf-8')
                    root = ET.fromstring(xml_content)
                    id_map = self.xml_parser._build_id_value_map(root)
                    
                    for row in root.findall('.//row'):
                        row_data = self.xml_parser._extract_row_dict_with_refs(row, id_map)
                        
                        # 检查是否匹配目标进程
                        if self.xml_parser._matches_target_process(row_data, target_process):
                            process_info = self._extract_process_info(row_data)
                            if process_info['process_name'] and process_info['pid']:
                                key = f"{process_info['process_name']} (pid: {process_info['pid']})"
                                if key in matching_processes:
                                    # 累计CPU时间
                                    cpu_time = self.xml_parser._extract_cpu_time(row_data)
                                    matching_processes[key]['cpu_time'] += cpu_time
                                
                except Exception as e:
                    continue
        
        return matching_processes
    
    def _extract_process_info(self, row_data: Dict[str, Any]) -> Dict[str, str]:
        """从行数据中提取进程信息"""
        process_info = {'process_name': '', 'pid': ''}
        
        # 提取进程名和PID
        for field in ['process', 'process-name', 'processName', 'thread']:
            if field in row_data and row_data[field]:
                text = str(row_data[field])
                
                # 解析格式如 "neteasemusic (6411)" 或 "Main Thread 0x11b108 (neteasemusic, pid: 6411)"
                if '(' in text and ')' in text:
                    # 提取括号内容
                    bracket_content = text[text.rfind('('):text.rfind(')')+1]
                    
                    # 查找PID
                    pid_match = re.search(r'pid:\s*(\d+)', bracket_content)
                    if pid_match:
                        process_info['pid'] = pid_match.group(1)
                    else:
                        # 如果没有"pid:"标识，尝试提取纯数字
                        number_match = re.search(r'\((\d+)\)', bracket_content)
                        if number_match:
                            process_info['pid'] = number_match.group(1)
                    
                    # 提取进程名
                    if 'pid:' in bracket_content:
                        # 格式: (neteasemusic, pid: 6411)
                        process_name = bracket_content.split(',')[0].strip('( ')
                        process_info['process_name'] = process_name
                    elif process_info['pid']:
                        # 格式: (6411) - 从主文本中提取进程名
                        main_text = text[:text.rfind('(')].strip()
                        if main_text:
                            # 尝试从线程名中提取进程名
                            words = main_text.split()
                            for word in reversed(words):
                                if not word.startswith('0x') and not word.isdigit():
                                    process_info['process_name'] = word
                                    break
                
                if process_info['process_name'] and process_info['pid']:
                    break
        
        return process_info
