#!/usr/bin/env python3
"""
Trace控制器模块

主控制器，协调各个模块完成trace收集和分析
"""

import logging
import subprocess
import time
import threading
from pathlib import Path
from typing import Optional

from .device_manager import DeviceManager
from .process_manager import ProcessManager
from ..utils.file_validator import FileValidator, TempFileManager
from ..utils.shell_executor import ShellExecutor
from ..exporters.trace_exporter import TraceExporter
from ..parsers.xml_parser import XMLParser
from ..parsers.process_analyzer import ProcessAnalyzer
from ..exporters.result_saver import ResultSaver


class TraceController:
    """Trace控制器"""
    
    def __init__(self):
        # 初始化各个组件
        self.device_manager = DeviceManager()
        self.process_manager = ProcessManager()
        self.file_validator = FileValidator()
        self.monitor_threads = {}  # 存储监测线程
        self.temp_file_manager = TempFileManager()
        self.shell_executor = ShellExecutor()
        self.trace_exporter = TraceExporter()
        self.xml_parser = XMLParser()
        self.process_analyzer = ProcessAnalyzer()
        self.result_saver = ResultSaver()
        
        # 设置日志
        self._logger = self._setup_logger()
    
    def _setup_logger(self):
        """设置日志记录器"""
        logger = logging.getLogger('TraceController')
        if not logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
            handler.setFormatter(formatter)
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
        return logger
    
    def start_trace(self, device_id: str, output_path: str, duration: Optional[int] = None, 
                   template: str = "Time Profiler", target_mode: str = "all-processes", 
                   target_value: Optional[str] = None, auto_analyze: bool = False,
                   analyze_process: str = "auto", smart_mode: bool = False) -> bool:
        """启动trace收集"""
        output_path_obj = Path(output_path)
        
        # 确保输出目录存在
        output_path_obj.parent.mkdir(parents=True, exist_ok=True)
        
        # 如果输出文件已存在，询问是否覆盖
        if not self.file_validator.handle_existing_output(output_path_obj):
            return False
        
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
            # "--template", template,
            "--instrument", "Time Profiler",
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
            cmd.append("--all-processes")
        
        # 添加时间限制
        if duration:
            cmd.extend(["--time-limit", f"{duration}s"])
        
        # 启动进程
        proc = self.process_manager.start_trace_process(cmd, device_id, auto_analyze, analyze_process, smart_mode)
        if not proc:
            return False
        
        # 验证进程是否成功启动（等待1秒后检查）
        print("🔍 验证进程启动状态...")
        time.sleep(1)
        
        # 检查进程是否真正在运行
        xctrace_procs = self.process_manager.find_running_xctrace_processes(device_id)
        if xctrace_procs:
            proc_info = xctrace_procs[0]
            print(f"✅ 进程已成功启动 (PID: {proc_info['pid']})")
        else:
            # 检查 Popen 进程是否还活着
            if proc.poll() is not None:
                # 进程已经结束了
                print(f"❌ 进程启动失败或立即退出")
                return False
            else:
                print(f"⚠️  无法通过 ps 找到进程，但 Popen 对象显示进程仍在运行 (PID: {proc.pid})")
        
        # 启动后台监测线程
        self._start_process_monitor(device_id, proc.pid)
        
        # 如果指定了duration，设置定时器
        if duration:
            self.process_manager.setup_auto_stop_timer(device_id, output_path, duration, self.stop_trace)
            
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
    
    def stop_trace(self, device_id: Optional[str] = None, output_path: Optional[str] = None) -> bool:
        """停止trace收集"""
        if device_id and device_id in self.process_manager.active_processes:
            print(f"🛑 正在停止设备 {device_id} 的trace收集...")
            
            success = self.process_manager.stop_trace_process(device_id)
            
            if success and output_path:
                trace_path = Path(output_path)
                if self.file_validator.validate_trace_file(trace_path):
                    print(f"✅ Trace文件已生成: {output_path}")
                else:
                    print(f"⚠️ Trace文件可能不完整: {output_path}")
            
            return success
        else:
            # 尝试停止系统中的xctrace进程
            print("🔍 在系统中查找正在运行的xctrace进程...")
            return self.process_manager.stop_system_xctrace_processes(device_id)
    
    def _start_process_monitor(self, device_id: str, pid: int, interval: int = 10):
        """
        启动后台进程监测线程
        
        Args:
            device_id: 设备ID
            pid: 进程PID
            interval: 检查间隔（秒），默认10秒
        """
        def monitor_process():
            """监测进程的后台线程函数"""
            check_count = 0
            while True:
                time.sleep(interval)
                check_count += 1
                
                # 检查进程是否还在活跃进程列表中
                if device_id not in self.process_manager.active_processes:
                    # 进程已被停止，退出监测
                    break
                
                # 通过 ps 检查进程是否还存在
                xctrace_procs = self.process_manager.find_running_xctrace_processes(device_id)
                
                if not xctrace_procs:
                    # 进程不存在了
                    print(f"\n⚠️  [监测] xctrace 进程 (PID: {pid}) 已结束")
                    
                    # 从活跃进程列表中移除
                    if device_id in self.process_manager.active_processes:
                        proc = self.process_manager.active_processes[device_id]
                        # 检查进程返回码
                        returncode = proc.poll()
                        if returncode is not None and returncode != 0:
                            print(f"⚠️  [监测] 进程异常退出，返回码: {returncode}")
                        del self.process_manager.active_processes[device_id]
                    break
                else:
                    # 进程仍在运行，打印状态（每分钟打印一次，即每6次检查）
                    if check_count % 6 == 0:
                        print(f"✅ [监测] xctrace 进程 (PID: {pid}) 运行正常")
        
        # 启动监测线程
        monitor_thread = threading.Thread(
            target=monitor_process,
            daemon=True,  # 设置为守护线程，主程序退出时自动结束
            name=f"ProcessMonitor-{device_id}"
        )
        monitor_thread.start()
        self.monitor_threads[device_id] = monitor_thread
        
        print(f"🔍 已启动进程监测线程（每 {interval} 秒检查一次）")
    
    def auto_analyze_trace(self, trace_path: Path, target_process: str = "auto", fast_mode: bool = True, 
                          ultra_fast_mode: bool = False, keep_temp: bool = False, force_cleanup: bool = False,
                          smart_mode: bool = False, output_json: Optional[str] = None):
        """自动分析trace文件"""
        print(f"\n🔄 开始自动分析trace文件: {trace_path}")
        
        # 如果启用了 smart 模式，使用 analyze_trace_smart.sh 脚本
        if smart_mode:
            return self._analyze_with_smart_script(trace_path, output_json)
        
        # 记录临时目录路径，用于后续清理
        temp_dir = None
        analysis_success = False
        
        try:
            # 1. 导出schemas为XML
            xml_files = self.trace_exporter.export_trace_schemas(trace_path, fast_mode=fast_mode, ultra_fast_mode=ultra_fast_mode)
            
            # 记录临时目录路径
            if xml_files:
                temp_dir = list(xml_files.values())[0].parent
            
            if not xml_files:
                print("⚠️ 未能导出任何schema，跳过分析")
                return
            
            # 2. 如果target_process是auto，尝试自动检测主要进程
            if target_process == "auto":
                target_process = self.process_analyzer.detect_main_process(xml_files)
                print(f"🎯 自动检测到主要进程: {target_process}")
            
            # 2.5. 查找所有匹配的进程实例
            matching_processes = self.process_analyzer.find_all_matching_processes(xml_files, target_process)
            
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
            thread_data = self.xml_parser.parse_thread_cpu_data(xml_files, target_process)
            
            if not thread_data and fast_mode:
                print(f"⚠️ 快速模式未找到线程CPU数据，尝试完整模式...")
                # 尝试完整模式导出
                xml_files = self.trace_exporter.export_trace_schemas(trace_path, fast_mode=False)
                if xml_files:
                    thread_data = self.xml_parser.parse_thread_cpu_data(xml_files, target_process)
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
            self.result_saver.save_thread_analysis(thread_data, trace_path, target_process)
            
            # 5. 显示摘要
            print(f"\n📊 分析摘要:")
            print(f"  🎯 目标进程: {target_process}")
            print(f"  🧵 线程总数: {len(thread_data)}")
            print(f"  ⏱️ 总CPU时间: {sum(t['cpu_time_s'] for t in thread_data):.3f}秒")
            print(f"  🏆 Top 5 线程:")
            for i, thread in enumerate(thread_data[:5], 1):
                thread_name = self.result_saver.get_thread_display_name(thread)
                print(f"    {i}. {thread_name}: {thread['cpu_time_s']:.6f}秒")
            
            # 标记分析成功
            analysis_success = True
            
        except Exception as e:
            print(f"❌ 自动分析失败: {e}")
            analysis_success = False
        
        finally:
            # 清理临时文件
            if temp_dir:
                self.temp_file_manager.cleanup_temp_files(temp_dir, success=analysis_success, 
                                                        keep_temp=keep_temp, force_cleanup=force_cleanup)
    
    def _analyze_with_smart_script(self, trace_path: Path, output_json: Optional[str] = None):
        """使用 analyze_trace_smart.sh 脚本进行分析"""
        print("🧠 使用智能分析脚本模式...")
        
        # 检查脚本可用性
        available, message = self.shell_executor.check_smart_script_availability()
        if not available:
            print(f"❌ {message}")
            print("💡 回退到标准分析模式...")
            return self.auto_analyze_trace(trace_path, smart_mode=False)
        
        print(f"✅ {message}")
        
        # 准备输出文件路径
        if output_json:
            output_path = Path(output_json)
        else:
            output_path = trace_path.parent / "thread_cpu_analysis.json"
        
        print(f"📊 输出文件: {output_path}")
        
        # 定义进度回调函数
        def progress_callback(message: str):
            print(message)
        
        # 执行智能分析脚本
        success, stdout, stderr = self.shell_executor.execute_smart_analysis(
            trace_path, output_path, progress_callback
        )
        
        if success:
            print("\n✅ 智能分析完成！")
            
            # 检查输出文件
            if output_path.exists():
                file_size = output_path.stat().st_size
                print(f"📊 结果文件: {output_path} (大小: {file_size} 字节)")
                
                # 检查是否生成了 HTML 文件
                html_path = output_path.parent / "thread_cpu_analysis.html"
                if html_path.exists():
                    print(f"📈 可视化文件: {html_path}")
                
                # 显示快速查询提示
                print(f"\n🔍 快速查询命令:")
                print(f"   python3 query_results.py {output_path} --summary  # 显示摘要")
                print(f"   python3 query_results.py {output_path} --top 10   # 显示前10个线程")
                print(f"   python3 query_results.py {output_path} --process  # 显示进程摘要")
            else:
                print(f"⚠️ 输出文件未生成: {output_path}")
        else:
            print(f"\n❌ 智能分析失败")
            if stderr:
                print(f"错误信息: {stderr}")
            
            print("💡 尝试回退到标准分析模式...")
            return self.auto_analyze_trace(trace_path, smart_mode=False)
    
    def handle_trace_completion(self, device_id: str, output_path: str, proc: subprocess.Popen):
        """处理 trace 收集完成后的逻辑"""
        trace_path = Path(output_path)
        
        # 防止重复处理
        if hasattr(proc, '_completion_handled') and proc._completion_handled:
            return
        proc._completion_handled = True
        
        # 检查进程退出状态
        print("🔍 验证trace文件生成...")
        
        # 验证trace文件是否生成完毕
        if self.file_validator.validate_trace_file(trace_path):
            print(f"✅ Trace文件已生成: {output_path}")
            
            if proc.returncode == 0:
                print("✅ Trace收集正常结束")
            else:
                print(f"⚠️ Trace收集异常结束 (返回码: {proc.returncode})，但文件有效")
            
            # 检查是否需要自动分析（无论进程如何结束，只要文件有效就分析）
            if hasattr(proc, '_auto_analyze') and proc._auto_analyze:
                analyze_process = getattr(proc, '_analyze_process', 'auto')
                smart_mode = getattr(proc, '_smart_mode', False)
                print(f"🔄 开始自动分析进程: {analyze_process}")
                if smart_mode:
                    print("🧠 使用智能分析模式")
                self.auto_analyze_trace(trace_path, analyze_process, smart_mode=smart_mode)
            else:
                # 提供分析建议
                print(f"💡 提示: 可以使用以下命令分析trace文件:")
                print(f"   python xctrace_controller_v2.py analyze --trace \"{output_path}\" --process auto")
        else:
            print(f"⚠️ Trace文件可能不完整: {output_path}")
            if proc.returncode != 0:
                print(f"⚠️ Trace收集异常结束 (返回码: {proc.returncode})")
    
    def cleanup(self):
        """清理资源"""
        self.process_manager.cleanup()
        self.shell_executor.cleanup()
