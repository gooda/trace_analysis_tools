#!/usr/bin/env python3
"""
iOS设备 XCTrace 控制器

支持通过命令行启动、停止iOS设备的trace数据收集。
支持自动倒计时停止功能，验证trace文件生成完毕，并自动分析生成性能报告。

使用方法:
  python xctrace_controller.py start --device <device_id> --output <output_path> [--duration <seconds>] [--template <template>]
  python xctrace_controller.py stop [--device <device_id>]
  python xctrace_controller.py analyze --trace <trace_path> [--process <process_name>]
  python xctrace_controller.py status [--device <device_id>]
  python xctrace_controller.py list-devices
  python xctrace_controller.py list-templates

示例:
  # 启动trace收集，30秒后自动停止并分析
  python xctrace_controller.py start --device "iPhone" --output "./my_trace.trace" --duration 30 --auto-analyze
  
  # 手动启动trace收集
  python xctrace_controller.py start --device "iPhone" --output "./my_trace.trace"
  
  # 启动trace收集并启用自动分析
  python xctrace_controller.py start --device "iPhone" --output "./my_trace.trace" --auto-analyze
  
  # 手动停止trace收集
  python xctrace_controller.py stop --device "iPhone"
  
  # 分析现有trace文件
  python xctrace_controller.py analyze --trace "./my_trace.trace" --process "MyApp"
  
  # 检查trace收集状态
  python xctrace_controller.py status
  
  # 列出可用设备
  python xctrace_controller.py list-devices
  
  # 列出可用模板
  python xctrace_controller.py list-templates

依赖: macOS 上的 xcrun/xctrace, Python 3.x
"""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any


class XCTraceController:
    """XCTrace控制器类"""
    
    def __init__(self):
        self.active_processes: Dict[str, subprocess.Popen] = {}
        self.stop_timers: Dict[str, threading.Timer] = {}
        
    def run_cmd(self, cmd: List[str], timeout: Optional[int] = None, capture_output: bool = True) -> Tuple[int, str, str]:
        """执行命令并返回结果"""
        try:
            if capture_output:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, 
                                    encoding='utf-8', errors='ignore')
                return proc.returncode, proc.stdout, proc.stderr
            else:
                proc = subprocess.run(cmd, timeout=timeout)
                return proc.returncode, "", ""
        except subprocess.TimeoutExpired:
            return -1, "", "Command timeout"
        except Exception as e:
            return -1, "", str(e)
    
    def list_devices(self) -> List[Dict[str, str]]:
        """列出可用的iOS设备"""
        print("🔍 正在查找可用的iOS设备...")
        
        code, out, err = self.run_cmd(["xcrun", "xctrace", "list", "devices"])
        if code != 0:
            print(f"❌ 获取设备列表失败: {err}")
            return []
        
        devices = []
        lines = out.strip().split('\n')
        current_section = ""
        
        for line in lines:
            line = line.strip()
            if not line:
                continue
            
            # 跟踪当前部分
            if line.startswith('== ') and line.endswith(' =='):
                current_section = line.replace('==', '').strip()
                continue
            
            # 解析设备信息
            # 格式1: "Device Name (Version) (Device ID)" - 真实设备
            # 格式2: "Device Name (Device ID)" - Mac或无版本设备
            if '(' in line and ')' in line:
                try:
                    # 找到最后一个括号对，通常包含设备ID
                    last_paren_start = line.rfind('(')
                    last_paren_end = line.rfind(')')
                    
                    if last_paren_start != -1 and last_paren_end != -1:
                        device_id = line[last_paren_start+1:last_paren_end].strip()
                        name_and_version = line[:last_paren_start].strip()
                        
                        # 尝试提取版本信息（如果存在第二个括号）
                        version = "Unknown"
                        name = name_and_version
                        
                        if '(' in name_and_version and ')' in name_and_version:
                            # 有版本信息
                            version_start = name_and_version.rfind('(')
                            version_end = name_and_version.rfind(')')
                            if version_start != -1 and version_end != -1:
                                version = name_and_version[version_start+1:version_end].strip()
                                name = name_and_version[:version_start].strip()
                        
                        devices.append({
                            'name': name,
                            'version': version,
                            'device_id': device_id,
                            'full_name': line,
                            'section': current_section
                        })
                except Exception as e:
                    # 如果解析失败，至少保存原始行
                    devices.append({
                        'name': line,
                        'version': 'Unknown',
                        'device_id': line,
                        'full_name': line,
                        'section': current_section
                    })
        
        return devices
    
    def list_templates(self) -> List[str]:
        """列出可用的trace模板"""
        print("🔍 正在查找可用的trace模板...")
        
        code, out, err = self.run_cmd(["xcrun", "xctrace", "list", "templates"])
        if code != 0:
            print(f"❌ 获取模板列表失败: {err}")
            return []
        
        templates = []
        lines = out.strip().split('\n')
        
        for line in lines:
            line = line.strip()
            if not line or line.startswith('=='):
                continue
            templates.append(line)
        
        return templates
    
    def validate_trace_file(self, trace_path: Path, timeout: int = 60) -> bool:
        """验证trace文件是否生成完毕且有效"""
        print(f"🔍 验证trace文件: {trace_path}")
        
        start_time = time.time()
        while time.time() - start_time < timeout:
            if not trace_path.exists():
                time.sleep(1)
                continue
            
            # 检查trace目录结构
            required_files = ['form.template', 'open.creq']
            required_dirs = ['corespace', 'instrument_data', 'symbols']
            
            all_exists = True
            for req_file in required_files:
                if not (trace_path / req_file).exists():
                    all_exists = False
                    break
            
            if all_exists:
                for req_dir in required_dirs:
                    if not (trace_path / req_dir).exists():
                        all_exists = False
                        break
            
            if all_exists:
                # 额外检查是否还在写入中（通过文件大小变化）
                try:
                    initial_size = sum(f.stat().st_size for f in trace_path.rglob('*') if f.is_file())
                    time.sleep(2)
                    final_size = sum(f.stat().st_size for f in trace_path.rglob('*') if f.is_file())
                    
                    if initial_size == final_size:
                        print(f"✅ Trace文件验证成功: {trace_path}")
                        return True
                except:
                    pass
            
            time.sleep(1)
        
        print(f"⚠️ Trace文件验证超时或失败: {trace_path}")
        return False
    
    def start_trace(self, device_id: str, output_path: str, duration: Optional[int] = None, 
                   template: str = "Activity Monitor", target_mode: str = "all-processes", 
                   target_value: Optional[str] = None, auto_analyze: bool = False,
                   analyze_process: str = "auto") -> bool:
        """启动trace收集"""
        output_path_obj = Path(output_path)
        
        # 确保输出目录存在
        output_path_obj.parent.mkdir(parents=True, exist_ok=True)
        
        # 如果输出文件已存在，询问是否覆盖
        if output_path_obj.exists():
            response = input(f"⚠️ 输出文件 {output_path} 已存在，是否覆盖? (y/N): ")
            if response.lower() != 'y':
                print("❌ 操作已取消")
                return False
            
            # 删除现有文件/目录
            if output_path_obj.is_dir():
                import shutil
                shutil.rmtree(output_path_obj)
            else:
                output_path_obj.unlink()
        
        print(f"🚀 启动trace收集...")
        print(f"   设备: {device_id}")
        print(f"   输出: {output_path}")
        print(f"   模板: {template}")
        print(f"   目标: {target_mode}" + (f" ({target_value})" if target_value else ""))
        if duration:
            print(f"   持续时间: {duration}秒")
        
        # 构建xctrace命令
        cmd = [
            "xcrun", "xctrace", "record",
            "--template", template,
            "--device", device_id,
            "--output", output_path
        ]
        
        # 添加目标选项
        if target_mode == "all-processes":
            cmd.append("--all-processes")
        elif target_mode == "attach" and target_value:
            cmd.extend(["--attach", target_value])
        elif target_mode == "launch" and target_value:
            cmd.extend(["--launch", "--", target_value])
        else:
            # 默认使用all-processes
            cmd.append("--all-processes")
        
        # 添加时间限制
        if duration:
            cmd.extend(["--time-limit", f"{duration}s"])
        
        try:
            # 启动xctrace进程
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            
            self.active_processes[device_id] = proc
            
            # 保存分析参数
            if auto_analyze:
                setattr(proc, '_auto_analyze', True)
                setattr(proc, '_analyze_process', analyze_process)
            
            # 如果指定了duration，设置定时器
            if duration:
                def auto_stop():
                    print(f"\n⏰ {duration}秒倒计时结束，正在自动停止trace收集...")
                    self.stop_trace(device_id, output_path)
                
                timer = threading.Timer(duration, auto_stop)
                timer.start()
                self.stop_timers[device_id] = timer
                
                print(f"✅ Trace收集已启动，将在{duration}秒后自动停止")
                if auto_analyze:
                    print(f"🔄 完成后将自动分析进程: {analyze_process}")
                print("💡 您也可以随时按 Ctrl+C 或运行 stop 命令来手动停止")
            else:
                print("✅ Trace收集已启动")
                if auto_analyze:
                    print(f"🔄 完成后将自动分析进程: {analyze_process}")
                print("💡 运行 stop 命令或按 Ctrl+C 来停止收集")
            
            return True
            
        except Exception as e:
            print(f"❌ 启动trace收集失败: {e}")
            return False
    
    def find_running_xctrace_processes(self, device_id: Optional[str] = None) -> List[Dict[str, str]]:
        """查找正在运行的xctrace进程"""
        try:
            # 使用ps + grep查找xctrace record进程，避免pgrep的编码问题
            code, out, err = self.run_cmd(["ps", "aux"], timeout=10)
            
            if code != 0 or not out.strip():
                return []
            
            processes = []
            lines = out.strip().split('\n')
            
            for line in lines:
                if 'xctrace record' in line and 'grep' not in line:
                    # 解析ps aux的输出格式
                    # USER PID %CPU %MEM VSZ RSS TTY STAT START TIME COMMAND
                    parts = line.split(None, 10)  # 分割成最多11部分
                    if len(parts) >= 11:
                        proc_pid = parts[1]
                        command = parts[10]
                        
                        # 解析命令行参数以提取设备ID
                        proc_device_id = None
                        if '--device' in command:
                            try:
                                cmd_parts = command.split()
                                device_idx = cmd_parts.index('--device')
                                if device_idx + 1 < len(cmd_parts):
                                    proc_device_id = cmd_parts[device_idx + 1].strip('"')
                            except (ValueError, IndexError):
                                pass
                        
                        # 如果指定了device_id，只返回匹配的进程
                        if device_id is None or proc_device_id == device_id:
                            processes.append({
                                'pid': proc_pid,
                                'device_id': proc_device_id or 'unknown',
                                'command': command
                            })
            
            return processes
            
        except Exception as e:
            print(f"⚠️ 查找xctrace进程时出错: {e}")
            return []

    def stop_trace(self, device_id: Optional[str] = None, output_path: Optional[str] = None) -> bool:
        """停止trace收集"""
        if device_id and device_id in self.active_processes:
            proc = self.active_processes[device_id]
            
            print(f"🛑 正在停止设备 {device_id} 的trace收集...")
            
            # 取消定时器
            if device_id in self.stop_timers:
                self.stop_timers[device_id].cancel()
                del self.stop_timers[device_id]
            
            try:
                # 发送SIGINT信号优雅停止
                proc.send_signal(signal.SIGINT)
                
                # 等待进程结束
                try:
                    stdout, stderr = proc.communicate(timeout=60)  # 增加超时时间到60秒
                    
                    if proc.returncode == 0:
                        print("✅ Trace收集已成功停止")
                        
                        # 验证输出文件
                        if output_path:
                            trace_path = Path(output_path)
                            if self.validate_trace_file(trace_path):
                                print(f"✅ Trace文件已生成: {output_path}")
                                # 注意：自动分析由 _handle_trace_completion 处理，避免重复
                            else:
                                print(f"⚠️ Trace文件可能不完整: {output_path}")
                        
                        del self.active_processes[device_id]
                        return True
                    else:
                        print(f"⚠️ Trace停止时出现警告 (返回码: {proc.returncode})")
                        if stderr:
                            print(f"错误信息: {stderr}")
                        del self.active_processes[device_id]
                        return True
                        
                except subprocess.TimeoutExpired:
                    print("⚠️ 等待trace停止超时，强制终止进程...")
                    proc.kill()
                    proc.wait()
                    
                    # 即使超时，也要处理trace完成逻辑（如果有输出文件）
                    if output_path:
                        try:
                            self._handle_trace_completion(device_id, output_path, proc)
                        except Exception as e:
                            print(f"⚠️ 处理超时trace完成时出错: {e}")
                    
                    del self.active_processes[device_id]
                    return True
                    
            except Exception as e:
                print(f"❌ 停止trace收集时出错: {e}")
                return False
        else:
            # 如果内存中没有找到，尝试从系统中查找运行的xctrace进程
            print("🔍 在系统中查找正在运行的xctrace进程...")
            running_processes = self.find_running_xctrace_processes(device_id)
            
            if not running_processes:
                if device_id:
                    print(f"⚠️ 没有找到设备 {device_id} 的活跃trace收集进程")
                else:
                    print("⚠️ 没有找到活跃的trace收集进程")
                return False
            
            print(f"🔍 找到 {len(running_processes)} 个正在运行的xctrace进程:")
            for proc in running_processes:
                print(f"  📍 PID: {proc['pid']}, 设备: {proc['device_id']}")
            
            # 停止找到的进程
            success = True
            for proc in running_processes:
                try:
                    pid = int(proc['pid'])
                    print(f"🛑 正在停止PID {pid} 的trace收集...")
                    
                    # 发送SIGINT信号优雅停止
                    os.kill(pid, signal.SIGINT)
                    
                    # 等待进程结束
                    import time
                    for _ in range(30):  # 等待最多30秒
                        try:
                            # 检查进程是否还在运行
                            os.kill(pid, 0)  # 发送信号0检查进程是否存在
                            time.sleep(1)
                        except OSError:
                            # 进程已经结束
                            print(f"✅ PID {pid} 的trace收集已成功停止")
                            break
                    else:
                        # 超时，强制终止
                        print(f"⚠️ PID {pid} 停止超时，强制终止...")
                        try:
                            os.kill(pid, signal.SIGKILL)
                            print(f"✅ PID {pid} 已被强制终止")
                        except OSError:
                            print(f"⚠️ 无法终止PID {pid}")
                            success = False
                    
                except (ValueError, OSError) as e:
                    print(f"❌ 停止PID {proc['pid']} 时出错: {e}")
                    success = False
            
            return success
    
    def export_trace_schemas(self, trace_path: Path, output_dir: Optional[Path] = None, fast_mode: bool = True) -> Dict[str, Path]:
        """导出trace文件中的所有schema为XML文件"""
        if output_dir is None:
            output_dir = trace_path.parent / f"{trace_path.stem}_exports"
        
        output_dir.mkdir(parents=True, exist_ok=True)
        
        print(f"📤 正在导出trace schemas到: {output_dir}")
        
        # 1. 获取所有可用的schemas
        code, toc_out, err = self.run_cmd([
            "xcrun", "xctrace", "export", "--input", str(trace_path), "--toc"
        ], timeout=60)
        
        if code != 0:
            print(f"❌ 获取trace TOC失败: {err}")
            return {}
        
        # 解析TOC获取schema列表
        all_schemas = self._parse_schemas_from_toc(toc_out)
        
        if fast_mode:
            # 只导出对线程CPU分析有用的schema
            useful_schemas = [
                'time-profile',      # 核心：线程CPU采样数据（最重要！）
                'thread-info',       # 线程基本信息
                'process-info',      # 进程信息
                'time-sample',       # 时间采样数据（备用）
                'cpu-state',         # CPU状态信息
                'cpu-narrative',     # CPU叙述信息
                'thread-state-trace', # 线程状态跟踪
                'sampler',           # 采样器数据
                'time-profiler',     # 时间分析器
                'cpu-profiler'       # CPU分析器
            ]
            
            # 过滤出存在且有用的schema
            schemas = [s for s in all_schemas if s in useful_schemas]
            
            # 如果有用的schema太少，添加包含相关关键词的schema
            if len(schemas) < 3:
                additional_schemas = [s for s in all_schemas 
                                    if any(keyword in s.lower() for keyword in ['cpu', 'time', 'thread', 'profile', 'sample'])
                                    and s not in schemas]
                schemas.extend(additional_schemas[:5])  # 最多添加5个
                print(f"⚠️ 有用schema较少，自动添加相关schema")
            
            skipped_count = len(all_schemas) - len(schemas)
            
            print(f"🔍 发现 {len(all_schemas)} 个schemas，筛选出 {len(schemas)} 个有用的schemas")
            print(f"📋 将导出: {', '.join(schemas)}")
            if skipped_count > 0:
                print(f"⏭️ 跳过 {skipped_count} 个无关schema以节省时间")
        else:
            # 完整模式：导出所有schema
            schemas = all_schemas
            print(f"🔍 发现 {len(schemas)} 个schemas: {', '.join(schemas[:5])}{'...' if len(schemas) > 5 else ''}")
            print("📋 完整模式：将导出所有schema")
        
        # 2. 导出每个schema
        exported_files = {}
        for schema in schemas:
            xml_file = output_dir / f"{schema.replace(' ', '_').replace('-', '_')}_data.xml"
            
            print(f"  📄 导出 {schema}...")
            
            # 对于大型schema，增加重试机制
            max_retries = 3 if schema in ['time-profile', 'time-sample'] else 1
            retry_count = 0
            
            while retry_count < max_retries:
                code, xml_out, err = self.run_cmd([
                    "xcrun", "xctrace", "export",
                    "--input", str(trace_path),
                    "--xpath", f'//table[@schema="{schema}"]'
                ], timeout=300)  # 增加超时时间
                
                # 记录大型schema的导出状态
                if schema in ['time-profile', 'time-sample'] and (code != 0 or retry_count > 0):
                    print(f"  🔍 {schema} 导出状态 (尝试{retry_count+1}) - 返回码:{code}, 输出长度:{len(xml_out)}")
                
                if code == 0:
                    break
                elif code == -11:  # SIGSEGV
                    retry_count += 1
                    if retry_count < max_retries:
                        print(f"  ⚠️ {schema} 导出失败 (SIGSEGV)，等待2秒后重试 ({retry_count}/{max_retries})...")
                        import time
                        time.sleep(2)
                    else:
                        print(f"  ❌ {schema} 导出失败，已达到最大重试次数")
                else:
                    break
            
            if code == 0 and xml_out.strip():
                # 检查是否有实际数据内容或schema定义
                has_data_rows = any(tag in xml_out for tag in ["<row", "<data", "<entry", "<record"])
                has_schema = "<schema" in xml_out
                content_length = len(xml_out.strip())
                
                if has_data_rows or (has_schema and content_length > 100):
                    xml_file.write_text(xml_out, encoding='utf-8')
                    exported_files[schema] = xml_file
                    if has_data_rows:
                        print(f"    ✅ 已导出到 {xml_file.name}")
                    else:
                        print(f"    📋 已导出schema定义到 {xml_file.name}")
                else:
                    print(f"    ⚠️ {schema} 无有效数据内容")
            else:
                error_msg = err if err else "命令执行失败"
                print(f"    ❌ {schema} 导出失败: {error_msg}")
        
        print(f"✅ 成功导出 {len(exported_files)} 个schema文件")
        return exported_files
    
    def _parse_schemas_from_toc(self, toc_xml: str) -> List[str]:
        """从TOC XML中解析出所有schema名称"""
        try:
            root = ET.fromstring(toc_xml)
            schemas = []
            for table in root.findall('.//table'):
                schema = table.get('schema')
                if schema:
                    schemas.append(schema)
            # 去重并保持顺序
            return list(dict.fromkeys(schemas))
        except ET.ParseError:
            return []
    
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
                cpu_time_s = data['cpu_time_ns'] / 1_000_000_000.0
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
        """构建ID到值的映射表"""
        id_map = {}
        for elem in root.findall('.//*'):
            elem_id = elem.get('id')
            if elem_id:
                value = elem.get('fmt') if elem.get('fmt') is not None else (elem.text or "")
                id_map[elem_id] = value
        return id_map
    
    def _extract_row_dict_with_refs(self, row_elem: ET.Element, id_map: Dict[str, str]) -> Dict[str, Any]:
        """提取行数据，处理引用"""
        row_data = {}
        for child in row_elem:
            key = child.tag
            if child.get('ref'):
                ref_id = child.get('ref')
                row_data[key] = id_map.get(ref_id, "")
            else:
                row_data[key] = child.get('fmt') if child.get('fmt') is not None else (child.text or "")
        return row_data
    
    def _matches_target_process(self, row_data: Dict[str, Any], target_process: str) -> bool:
        """检查行数据是否匹配目标进程"""
        process_fields = ['process', 'process-name', 'processName', 'proc', 'thread']
        
        for field in process_fields:
            if field in row_data and row_data[field]:
                process_text = str(row_data[field]).lower()
                target_lower = target_process.lower()
                
                # 如果目标进程包含PID信息，进行精确匹配
                if 'pid:' in target_lower or '(pid:' in target_lower:
                    # 提取目标进程的PID
                    import re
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
        thread_fields = ['thread', 'thread-name', 'threadName', 'thread-id', 'tid']
        process_fields = ['process-name', 'process', 'processName']
        pid_fields = ['pid', 'process-id', 'processId']
        
        thread_name = ""
        thread_id = ""
        thread_key = ""
        
        # 提取线程名称和ID
        for field in thread_fields:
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
        for field in process_fields:
            if field in row_data and row_data[field]:
                process_name = str(row_data[field])
                break
        
        pid = ""
        for field in pid_fields:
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
        cpu_fields = [
            'weight', 'duration-on-core', 'cputime', 'cpu-time', 
            'duration', 'time-on-core', 'core-time'
        ]
        
        for field in cpu_fields:
            if field in row_data and row_data[field]:
                try:
                    value_str = str(row_data[field]).replace(',', '').strip()
                    
                    # 处理带单位的时间值，如 "1.00 ms"
                    if 'ms' in value_str.lower():
                        # 提取数值部分并转换为纳秒
                        num_str = value_str.lower().replace('ms', '').strip()
                        ms_value = float(num_str)
                        return ms_value * 1_000_000  # 毫秒转纳秒
                    elif 's' in value_str.lower() and 'ms' not in value_str.lower():
                        # 处理秒单位
                        num_str = value_str.lower().replace('s', '').strip()
                        s_value = float(num_str)
                        return s_value * 1_000_000_000  # 秒转纳秒
                    else:
                        # 假设已经是纳秒
                        return float(value_str)
                except (ValueError, TypeError):
                    continue
        
        return 0.0
    
    def save_thread_analysis(self, thread_data: List[Dict[str, Any]], output_path: Path, target_process: str):
        """保存线程分析结果"""
        # 保存为JSON
        json_file = output_path.parent / f"{target_process}_thread_cpu_analysis.json"
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump({
                'target_process': target_process,
                'analysis_time': time.strftime('%Y-%m-%d %H:%M:%S'),
                'total_threads': len(thread_data),
                'threads': thread_data
            }, f, indent=2, ensure_ascii=False)
        
        # 保存为CSV
        csv_file = output_path.parent / f"{target_process}_thread_cpu_analysis.csv"
        if thread_data:
            import csv
            with open(csv_file, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=thread_data[0].keys())
                writer.writeheader()
                writer.writerows(thread_data)
        
        # 生成HTML报告
        html_file = output_path.parent / f"{target_process}_thread_cpu_analysis.html"
        self._generate_html_report(thread_data, html_file, target_process)
        
        print(f"📊 线程分析结果已保存:")
        print(f"  📄 JSON: {json_file}")
        print(f"  📊 CSV: {csv_file}")
        print(f"  🌐 HTML: {html_file}")
    
    def _generate_html_report(self, thread_data: List[Dict[str, Any]], html_file: Path, target_process: str):
        """生成HTML分析报告"""
        if not thread_data:
            return
        
        # 准备图表数据
        top_threads = thread_data[:20]  # 取前20个线程
        labels = [t['thread_name'] or f"Thread-{t['thread_id']}" for t in top_threads]
        cpu_times = [t['cpu_time_s'] for t in top_threads]
        
        html_content = f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>{target_process} - 线程CPU时间分析</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 20px; }}
        .header {{ text-align: center; margin-bottom: 30px; }}
        .stats {{ display: flex; justify-content: space-around; margin: 20px 0; }}
        .stat-box {{ text-align: center; padding: 15px; background: #f5f5f5; border-radius: 8px; }}
        .chart-container {{ width: 100%; height: 600px; margin: 20px 0; }}
        .table-container {{ margin: 20px 0; }}
        table {{ width: 100%; border-collapse: collapse; }}
        th, td {{ padding: 8px 12px; text-align: left; border-bottom: 1px solid #ddd; }}
        th {{ background-color: #f8f9fa; font-weight: 600; }}
        .cpu-time {{ font-family: monospace; }}
    </style>
</head>
<body>
    <div class="header">
        <h1>{target_process} - 线程CPU时间分析</h1>
        <p>生成时间: {time.strftime('%Y-%m-%d %H:%M:%S')}</p>
    </div>
    
    <div class="stats">
        <div class="stat-box">
            <h3>总线程数</h3>
            <p style="font-size: 24px; margin: 0;">{len(thread_data)}</p>
        </div>
        <div class="stat-box">
            <h3>总CPU时间</h3>
            <p style="font-size: 24px; margin: 0;">{sum(t['cpu_time_s'] for t in thread_data):.3f}s</p>
        </div>
        <div class="stat-box">
            <h3>平均CPU时间</h3>
            <p style="font-size: 24px; margin: 0;">{sum(t['cpu_time_s'] for t in thread_data) / len(thread_data):.3f}s</p>
        </div>
    </div>
    
    <div class="chart-container">
        <canvas id="cpuChart"></canvas>
    </div>
    
    <div class="table-container">
        <h2>详细数据 (前50个线程)</h2>
        <table>
            <thead>
                <tr>
                    <th>排名</th>
                    <th>线程名称</th>
                    <th>线程ID</th>
                    <th>CPU时间(秒)</th>
                    <th>样本数</th>
                </tr>
            </thead>
            <tbody>
"""
        
        for i, thread in enumerate(thread_data[:50], 1):
            thread_name = thread['thread_name'] or f"Thread-{thread['thread_id']}"
            html_content += f"""
                <tr>
                    <td>{i}</td>
                    <td>{thread_name}</td>
                    <td>{thread['thread_id']}</td>
                    <td class="cpu-time">{thread['cpu_time_s']:.6f}</td>
                    <td>{thread['samples']}</td>
                </tr>
"""
        
        html_content += f"""
            </tbody>
        </table>
    </div>
    
    <script>
        const ctx = document.getElementById('cpuChart').getContext('2d');
        new Chart(ctx, {{
            type: 'bar',
            data: {{
                labels: {json.dumps(labels)},
                datasets: [{{
                    label: 'CPU时间 (秒)',
                    data: {json.dumps(cpu_times)},
                    backgroundColor: 'rgba(54, 162, 235, 0.8)',
                    borderColor: 'rgba(54, 162, 235, 1)',
                    borderWidth: 1
                }}]
            }},
            options: {{
                responsive: true,
                maintainAspectRatio: false,
                indexAxis: 'y',
                scales: {{
                    x: {{
                        title: {{
                            display: true,
                            text: 'CPU时间 (秒)'
                        }}
                    }},
                    y: {{
                        ticks: {{
                            autoSkip: false
                        }}
                    }}
                }},
                plugins: {{
                    title: {{
                        display: true,
                        text: '线程CPU时间排行 (Top 20)'
                    }},
                    legend: {{
                        display: false
                    }}
                }}
            }}
        }});
    </script>
</body>
</html>
"""
        
        html_file.write_text(html_content, encoding='utf-8')
    
    def auto_analyze_trace(self, trace_path: Path, target_process: str = "auto", fast_mode: bool = True):
        """自动分析trace文件"""
        print(f"\n🔄 开始自动分析trace文件: {trace_path}")
        
        try:
            # 1. 导出schemas为XML
            xml_files = self.export_trace_schemas(trace_path, fast_mode=fast_mode)
            
            if not xml_files:
                print("⚠️ 未能导出任何schema，跳过分析")
                return
            
            # 2. 如果target_process是auto，尝试自动检测主要进程
            if target_process == "auto":
                target_process = self._detect_main_process(xml_files)
                print(f"🎯 自动检测到主要进程: {target_process}")
            
            # 2.5. 查找所有匹配的进程实例
            matching_processes = self.find_all_matching_processes(xml_files, target_process)
            
            if len(matching_processes) > 1:
                print(f"\n🔍 发现 {len(matching_processes)} 个匹配的 '{target_process}' 进程实例:")
                for i, (key, info) in enumerate(matching_processes.items(), 1):
                    print(f"  {i}. {key} - 线程数: {info['thread_count']}, CPU时间: {info['cpu_time']:.3f}ns")
                
                # 选择线程数最多的进程
                best_process = max(matching_processes.items(), key=lambda x: x[1]['thread_count'])
                selected_process = f"{best_process[1]['process_name']} (pid: {best_process[1]['pid']})"
                print(f"🎯 选择线程数最多的进程: {selected_process}")
                target_process = selected_process
            elif len(matching_processes) == 1:
                selected_key = list(matching_processes.keys())[0]
                print(f"🎯 找到唯一匹配进程: {selected_key}")
                target_process = selected_key
            else:
                print(f"⚠️ 未找到匹配的进程 '{target_process}'，将使用原始名称继续")
            
            # 3. 解析线程CPU数据
            thread_data = self.parse_thread_cpu_data(xml_files, target_process)
            
            if not thread_data and fast_mode:
                print(f"⚠️ 快速模式未找到线程CPU数据，尝试完整模式...")
                # 尝试完整模式导出
                xml_files = self.export_trace_schemas(trace_path, fast_mode=False)
                if xml_files:
                    thread_data = self.parse_thread_cpu_data(xml_files, target_process)
                    # 如果完整模式成功，直接处理结果，避免重复分析
                    if thread_data:
                        print(f"✅ 完整模式成功找到 {len(thread_data)} 个线程的CPU数据")
            
            if not thread_data:
                print(f"⚠️ 未找到进程 '{target_process}' 的线程CPU数据")
                print(f"💡 可能的原因:")
                print(f"   - 进程名称不匹配，尝试使用: --process \"具体进程名\"")
                print(f"   - trace时间太短，没有足够的CPU采样数据")
                print(f"   - 目标进程在trace期间没有活动")
                return
            
            # 4. 保存分析结果
            self.save_thread_analysis(thread_data, trace_path, target_process)
            
            # 5. 显示摘要
            print(f"\n📊 分析摘要:")
            print(f"  🎯 目标进程: {target_process}")
            print(f"  🧵 线程总数: {len(thread_data)}")
            print(f"  ⏱️ 总CPU时间: {sum(t['cpu_time_s'] for t in thread_data):.3f}秒")
            print(f"  🏆 Top 5 线程:")
            for i, thread in enumerate(thread_data[:5], 1):
                thread_name = thread['thread_name'] or f"Thread-{thread['thread_id']}"
                print(f"    {i}. {thread_name}: {thread['cpu_time_s']:.6f}秒")
            
        except Exception as e:
            print(f"❌ 自动分析失败: {e}")
    
    def _detect_main_process(self, xml_files: Dict[str, Path]) -> str:
        """自动检测主要进程"""
        process_cpu_time = defaultdict(float)
        
        # 从time-profile或类似schema中统计各进程的CPU时间
        for schema, xml_file in xml_files.items():
            if any(keyword in schema.lower() for keyword in ['time', 'cpu', 'profile']):
                try:
                    xml_content = xml_file.read_text(encoding='utf-8')
                    root = ET.fromstring(xml_content)
                    id_map = self._build_id_value_map(root)
                    
                    for row in root.findall('.//row'):
                        row_data = self._extract_row_dict_with_refs(row, id_map)
                        
                        # 提取进程名
                        process_name = ""
                        for field in ['process-name', 'process', 'processName']:
                            if field in row_data and row_data[field]:
                                process_name = str(row_data[field])
                                if '(' in process_name:
                                    process_name = process_name.split('(')[0].strip()
                                break
                        
                        if process_name and process_name not in ['kernel_task', 'launchd']:
                            cpu_time = self._extract_cpu_time(row_data)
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
                    id_map = self._build_id_value_map(root)
                    
                    for row in root.findall('.//row'):
                        row_data = self._extract_row_dict_with_refs(row, id_map)
                        
                        # 检查是否匹配目标进程
                        if self._matches_target_process(row_data, target_process):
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
                    id_map = self._build_id_value_map(root)
                    
                    for row in root.findall('.//row'):
                        row_data = self._extract_row_dict_with_refs(row, id_map)
                        
                        # 检查是否匹配目标进程
                        if self._matches_target_process(row_data, target_process):
                            process_info = self._extract_process_info(row_data)
                            if process_info['process_name'] and process_info['pid']:
                                key = f"{process_info['process_name']} (pid: {process_info['pid']})"
                                if key in matching_processes:
                                    # 累计CPU时间
                                    cpu_time = self._extract_cpu_time(row_data)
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
                    import re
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

    def _handle_trace_completion(self, device_id: str, output_path: str, proc: subprocess.Popen):
        """处理 trace 收集完成后的逻辑"""
        trace_path = Path(output_path)
        
        # 防止重复处理
        if hasattr(proc, '_completion_handled') and proc._completion_handled:
            return
        proc._completion_handled = True
        
        # 取消定时器
        if device_id in self.stop_timers:
            self.stop_timers[device_id].cancel()
            del self.stop_timers[device_id]
        
        # 检查进程退出状态
        print("🔍 验证trace文件生成...")
        
        # 验证trace文件是否生成完毕
        if self.validate_trace_file(trace_path):
            print(f"✅ Trace文件已生成: {output_path}")
            
            if proc.returncode == 0:
                print("✅ Trace收集正常结束")
            else:
                print(f"⚠️ Trace收集异常结束 (返回码: {proc.returncode})，但文件有效")
            
            # 检查是否需要自动分析（无论进程如何结束，只要文件有效就分析）
            if hasattr(proc, '_auto_analyze') and proc._auto_analyze:
                analyze_process = getattr(proc, '_analyze_process', 'auto')
                print(f"🔄 开始自动分析进程: {analyze_process}")
                self.auto_analyze_trace(trace_path, analyze_process)
            else:
                # 提供分析建议
                print(f"💡 提示: 可以使用以下命令分析trace文件:")
                print(f"   python xctrace_controller.py analyze --trace \"{output_path}\" --process auto")
        else:
            print(f"⚠️ Trace文件可能不完整: {output_path}")
            if proc.returncode != 0:
                print(f"⚠️ Trace收集异常结束 (返回码: {proc.returncode})")
                # 尝试获取错误信息
                try:
                    stdout, stderr = proc.communicate(timeout=1)
                    if stderr:
                        print(f"错误信息: {stderr}")
                except:
                    pass

    def check_and_cleanup_dead_processes(self):
        """检查并清理已死亡的进程"""
        dead_devices = []
        for device_id, proc in self.active_processes.items():
            if proc.poll() is not None:
                # 进程已经结束
                dead_devices.append(device_id)
        
        # 清理已死亡的进程
        for device_id in dead_devices:
            print(f"🧹 清理已结束的进程: {device_id}")
            del self.active_processes[device_id]
            # 也清理对应的定时器
            if device_id in self.stop_timers:
                self.stop_timers[device_id].cancel()
                del self.stop_timers[device_id]
        
        return len(dead_devices) > 0

    def cleanup(self):
        """清理资源"""
        # 停止所有定时器
        for timer in self.stop_timers.values():
            timer.cancel()
        self.stop_timers.clear()
        
        # 停止所有活跃进程
        for device_id in list(self.active_processes.keys()):
            self.stop_trace(device_id)


def main():
    controller = XCTraceController()
    
    # 注册信号处理器，确保程序退出时清理资源
    def signal_handler(signum, frame):
        print("\n🛑 收到中断信号，正在清理...")
        controller.cleanup()
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    parser = argparse.ArgumentParser(
        description="iOS设备 XCTrace 控制器",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例用法:
  # 启动trace收集，30秒后自动停止
  %(prog)s start --device "iPhone" --output "./my_trace.trace" --duration 30
  
  # 手动启动trace收集
  %(prog)s start --device "iPhone" --output "./my_trace.trace"
  
  # 手动停止trace收集
  %(prog)s stop --device "iPhone"
  
  # 列出可用设备
  %(prog)s list-devices
  
  # 列出可用模板
  %(prog)s list-templates
        """
    )
    
    subparsers = parser.add_subparsers(dest='command', help='可用命令')
    
    # start命令
    start_parser = subparsers.add_parser('start', help='启动trace收集')
    start_parser.add_argument('--device', '-d', required=True, 
                             help='目标iOS设备ID或名称')
    start_parser.add_argument('--output', '-o', required=True,
                             help='输出trace文件路径 (例如: ./my_trace.trace)')
    start_parser.add_argument('--duration', '-t', type=int,
                             help='收集持续时间(秒)，指定后将自动停止')
    start_parser.add_argument('--template', default='Activity Monitor',
                             help='使用的trace模板 (默认: Activity Monitor)')
    start_parser.add_argument('--target-mode', dest='target_mode', choices=['all-processes', 'attach', 'launch'],
                             default='all-processes',
                             help='目标模式: all-processes(所有进程), attach(附加进程), launch(启动应用)')
    start_parser.add_argument('--target-value', dest='target_value',
                             help='目标值: 进程名/PID(attach模式) 或 应用路径(launch模式)')
    start_parser.add_argument('--auto-analyze', action='store_true',
                             help='trace收集完成后自动进行分析')
    start_parser.add_argument('--analyze-process', default='auto',
                             help='指定要分析的进程名称 (默认: auto自动检测)')
    
    # stop命令
    stop_parser = subparsers.add_parser('stop', help='停止trace收集')
    stop_parser.add_argument('--device', '-d',
                            help='目标iOS设备ID或名称 (可选，不指定则停止所有)')
    
    # list-devices命令
    subparsers.add_parser('list-devices', help='列出可用的iOS设备')
    
    # list-templates命令
    subparsers.add_parser('list-templates', help='列出可用的trace模板')
    
    # status命令
    status_parser = subparsers.add_parser('status', help='检查trace收集状态')
    status_parser.add_argument('--device', '-d',
                              help='检查指定设备的状态 (可选)')
    
    # analyze命令
    analyze_parser = subparsers.add_parser('analyze', help='分析现有的trace文件')
    analyze_parser.add_argument('--trace', '-t', required=True,
                               help='要分析的trace文件路径')
    analyze_parser.add_argument('--process', '-p', default='auto',
                               help='要分析的进程名称 (默认: auto自动检测)')
    analyze_parser.add_argument('--fast', action='store_true',
                               help='快速模式：只导出线程CPU分析相关的schema (默认启用)')
    analyze_parser.add_argument('--full', action='store_true',
                               help='完整模式：导出所有可用的schema')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    try:
        if args.command == 'list-devices':
            devices = controller.list_devices()
            if devices:
                # 按类型分组显示设备
                sections = {}
                for device in devices:
                    section = device.get('section', 'Unknown')
                    if section not in sections:
                        sections[section] = []
                    sections[section].append(device)
                
                print("\n📱 可用设备列表:")
                for section_name, section_devices in sections.items():
                    if section_name:
                        print(f"\n🔸 {section_name}:")
                    for i, device in enumerate(section_devices, 1):
                        if device['version'] != 'Unknown':
                            print(f"  {i}. {device['name']} ({device['version']}) [{device['device_id']}]")
                        else:
                            print(f"  {i}. {device['name']} [{device['device_id']}]")
                
                # 显示推荐设备
                online_devices = sections.get('Devices', [])
                if online_devices:
                    print(f"\n💡 推荐使用在线设备进行trace收集")
            else:
                print("❌ 未找到可用的iOS设备")
        
        elif args.command == 'list-templates':
            templates = controller.list_templates()
            if templates:
                print("\n📋 可用的trace模板:")
                for i, template in enumerate(templates, 1):
                    print(f"  {i}. {template}")
            else:
                print("❌ 未找到可用的trace模板")
        
        elif args.command == 'start':
            success = controller.start_trace(
                device_id=args.device,
                output_path=args.output,
                duration=args.duration,
                template=args.template,
                target_mode=getattr(args, 'target_mode', 'all-processes'),
                target_value=getattr(args, 'target_value', None),
                auto_analyze=getattr(args, 'auto_analyze', False),
                analyze_process=getattr(args, 'analyze_process', 'auto')
            )
            
            if success and args.duration:
                # 如果设置了duration，等待自动停止
                try:
                    while args.device in controller.active_processes:
                        proc = controller.active_processes[args.device]
                        # 检查子进程是否还活着
                        if proc.poll() is not None:
                            # 子进程已经结束，进行后续处理
                            print("✅ Trace收集进程已结束")
                            try:
                                controller._handle_trace_completion(args.device, args.output, proc)
                            except Exception as e:
                                print(f"⚠️ 处理trace完成时出错: {e}")
                            finally:
                                # 确保清理进程记录
                                if args.device in controller.active_processes:
                                    del controller.active_processes[args.device]
                            break
                        time.sleep(1)
                except KeyboardInterrupt:
                    print("\n🛑 收到中断信号，正在停止...")
                    controller.stop_trace(args.device, args.output)
            elif success and not args.duration:
                # 如果没有设置duration，等待用户手动停止
                try:
                    print("⏳ 按 Ctrl+C 停止trace收集...")
                    while args.device in controller.active_processes:
                        proc = controller.active_processes[args.device]
                        # 检查子进程是否还活着
                        if proc.poll() is not None:
                            # 子进程已经结束，进行后续处理
                            print("✅ Trace收集进程已结束")
                            try:
                                controller._handle_trace_completion(args.device, args.output, proc)
                            except Exception as e:
                                print(f"⚠️ 处理trace完成时出错: {e}")
                            finally:
                                # 确保清理进程记录
                                if args.device in controller.active_processes:
                                    del controller.active_processes[args.device]
                            break
                        time.sleep(1)
                except KeyboardInterrupt:
                    print("\n🛑 收到中断信号，正在停止...")
                    controller.stop_trace(args.device, args.output)
        
        elif args.command == 'stop':
            controller.stop_trace(args.device)
        
        elif args.command == 'status':
            # 先清理已死亡的进程
            controller.check_and_cleanup_dead_processes()
            
            device_filter = getattr(args, 'device', None)
            
            # 检查内存中的活跃进程
            active_count = 0
            if device_filter:
                if device_filter in controller.active_processes:
                    proc = controller.active_processes[device_filter]
                    print(f"📱 设备 {device_filter}:")
                    print(f"  ✅ 状态: 活跃")
                    print(f"  🆔 PID: {proc.pid}")
                    active_count = 1
                else:
                    print(f"📱 设备 {device_filter}: ❌ 无活跃进程")
            else:
                if controller.active_processes:
                    print(f"📊 活跃的trace收集进程 ({len(controller.active_processes)} 个):")
                    for device_id, proc in controller.active_processes.items():
                        print(f"  📱 {device_id}: PID {proc.pid}")
                        active_count += 1
                else:
                    print("📊 没有活跃的trace收集进程")
            
            # 检查系统中的xctrace进程
            system_processes = controller.find_running_xctrace_processes(device_filter)
            if system_processes:
                print(f"\n🔍 系统中的xctrace进程 ({len(system_processes)} 个):")
                for proc in system_processes:
                    print(f"  📍 PID: {proc['pid']}, 设备: {proc['device_id']}")
            else:
                print("\n🔍 系统中没有找到xctrace进程")
            
            # 总结
            if active_count > 0 or system_processes:
                print(f"\n✅ 总计: {active_count} 个受控进程, {len(system_processes)} 个系统进程")
            else:
                print(f"\n💤 所有trace收集都已停止")
        
        elif args.command == 'analyze':
            trace_path = Path(args.trace)
            if not trace_path.exists():
                print(f"❌ Trace文件不存在: {trace_path}")
                return
            
            # 确定是否使用快速模式
            fast_mode = not args.full  # 默认快速模式，除非指定--full
            
            print(f"🔄 开始分析trace文件: {trace_path}")
            controller.auto_analyze_trace(trace_path, args.process, fast_mode=fast_mode)
    
    finally:
        controller.cleanup()


if __name__ == '__main__':
    main()
