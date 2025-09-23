#!/usr/bin/env python3
"""
iOS设备 XCTrace 控制器 v2.0

使用模块化架构重构的版本，支持通过命令行启动、停止iOS设备的trace数据收集。
支持自动倒计时停止功能，验证trace文件生成完毕，并自动分析生成性能报告。

使用方法:
  python xctrace_controller_v2.py start --device <device_id> --output <output_path> [--duration <seconds>] [--template <template>]
  python xctrace_controller_v2.py stop [--device <device_id>]
  python xctrace_controller_v2.py analyze --trace <trace_path> [--process <process_name>]
  python xctrace_controller_v2.py status [--device <device_id>]
  python xctrace_controller_v2.py list-devices
  python xctrace_controller_v2.py list-templates

示例:
  # 启动trace收集，30秒后自动停止并分析
  python xctrace_controller_v2.py start --device "iPhone" --output "./my_trace.trace" --duration 30 --auto-analyze
  
  # 手动启动trace收集
  python xctrace_controller_v2.py start --device "iPhone" --output "./my_trace.trace"
  
  # 启动trace收集并启用自动分析
  python xctrace_controller_v2.py start --device "iPhone" --output "./my_trace.trace" --auto-analyze
  
  # 手动停止trace收集
  python xctrace_controller_v2.py stop --device "iPhone"
  
  # 分析现有trace文件 (推荐使用智能模式)
  python xctrace_controller_v2.py analyze --trace "./my_trace.trace" --process "MyApp" --smart
  
  # 分析trace文件并保留临时文件
  python xctrace_controller_v2.py analyze --trace "./my_trace.trace" --process "MyApp" --keep-temp
  
  # 分析trace文件并强制清理临时文件
  python xctrace_controller_v2.py analyze --trace "./my_trace.trace" --process "MyApp" --cleanup
  
  # 检查trace收集状态
  python xctrace_controller_v2.py status
  
  # 列出可用设备
  python xctrace_controller_v2.py list-devices
  
  # 列出可用模板
  python xctrace_controller_v2.py list-templates

依赖: macOS 上的 xcrun/xctrace, Python 3.x
"""

import argparse
import signal
import sys
import time
from pathlib import Path

from traceAnalysis import TraceController


def main():
    controller = TraceController()
    
    # 注册信号处理器，确保程序退出时清理资源
    def signal_handler(signum, frame):
        print("\n🛑 收到中断信号，正在清理...")
        controller.cleanup()
        sys.exit(0)
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    parser = argparse.ArgumentParser(
        description="iOS设备 XCTrace 控制器 v2.0",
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
    start_parser.add_argument('--smart-analyze', action='store_true',
                             help='自动分析时使用智能模式 (需要配合 --auto-analyze 使用)')
    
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
    analyze_parser.add_argument('--smart', action='store_true',
                               help='智能模式：使用 analyze_trace_smart.sh 脚本进行快速分析 (推荐)')
    analyze_parser.add_argument('--ultra-fast', action='store_true',
                               help='超快速模式：只导出time-profile schema (最快)')
    analyze_parser.add_argument('--fast', action='store_true',
                               help='快速模式：只导出线程CPU分析相关的schema (默认启用)')
    analyze_parser.add_argument('--full', action='store_true',
                               help='完整模式：导出所有可用的schema')
    analyze_parser.add_argument('--keep-temp', action='store_true',
                               help='保留临时文件，不自动清理')
    analyze_parser.add_argument('--cleanup', action='store_true',
                               help='强制清理临时文件（覆盖默认设置）')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    try:
        if args.command == 'list-devices':
            devices = controller.device_manager.list_devices()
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
            templates = controller.device_manager.list_templates()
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
                analyze_process=getattr(args, 'analyze_process', 'auto'),
                smart_mode=getattr(args, 'smart_analyze', False)
            )
            
            if success and args.duration:
                # 如果设置了duration，等待自动停止
                try:
                    while args.device in controller.process_manager.active_processes:
                        proc = controller.process_manager.active_processes[args.device]
                        # 检查子进程是否还活着
                        if proc.poll() is not None:
                            # 子进程已经结束，进行后续处理
                            print("✅ Trace收集进程已结束")
                            try:
                                controller.handle_trace_completion(args.device, args.output, proc)
                            except Exception as e:
                                print(f"⚠️ 处理trace完成时出错: {e}")
                            finally:
                                # 确保清理进程记录
                                if args.device in controller.process_manager.active_processes:
                                    del controller.process_manager.active_processes[args.device]
                            break
                        time.sleep(1)
                except KeyboardInterrupt:
                    print("\n🛑 收到中断信号，正在停止...")
                    controller.stop_trace(args.device, args.output)
            elif success and not args.duration:
                # 如果没有设置duration，等待用户手动停止
                try:
                    print("⏳ 按 Ctrl+C 停止trace收集...")
                    while args.device in controller.process_manager.active_processes:
                        proc = controller.process_manager.active_processes[args.device]
                        # 检查子进程是否还活着
                        if proc.poll() is not None:
                            # 子进程已经结束，进行后续处理
                            print("✅ Trace收集进程已结束")
                            try:
                                controller.handle_trace_completion(args.device, args.output, proc)
                            except Exception as e:
                                print(f"⚠️ 处理trace完成时出错: {e}")
                            finally:
                                # 确保清理进程记录
                                if args.device in controller.process_manager.active_processes:
                                    del controller.process_manager.active_processes[args.device]
                            break
                        time.sleep(1)
                except KeyboardInterrupt:
                    print("\n🛑 收到中断信号，正在停止...")
                    controller.stop_trace(args.device, args.output)
        
        elif args.command == 'stop':
            controller.stop_trace(args.device)
        
        elif args.command == 'status':
            # 先清理已死亡的进程
            controller.process_manager.check_and_cleanup_dead_processes()
            
            device_filter = getattr(args, 'device', None)
            
            # 检查内存中的活跃进程
            active_count = 0
            if device_filter:
                if device_filter in controller.process_manager.active_processes:
                    proc = controller.process_manager.active_processes[device_filter]
                    print(f"📱 设备 {device_filter}:")
                    print(f"  ✅ 状态: 活跃")
                    print(f"  🆔 PID: {proc.pid}")
                    active_count = 1
                else:
                    print(f"📱 设备 {device_filter}: ❌ 无活跃进程")
            else:
                if controller.process_manager.active_processes:
                    print(f"📊 活跃的trace收集进程 ({len(controller.process_manager.active_processes)} 个):")
                    for device_id, proc in controller.process_manager.active_processes.items():
                        print(f"  📱 {device_id}: PID {proc.pid}")
                        active_count += 1
                else:
                    print("📊 没有活跃的trace收集进程")
            
            # 检查系统中的xctrace进程
            system_processes = controller.process_manager.find_running_xctrace_processes(device_filter)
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
            
            # 确定分析模式
            smart_mode = getattr(args, 'smart', False)
            ultra_fast_mode = getattr(args, 'ultra_fast', False)
            fast_mode = not args.full and not ultra_fast_mode and not smart_mode  # 默认快速模式，除非指定其他模式
            
            if smart_mode:
                print(f"🧠 开始智能分析trace文件: {trace_path}")
            elif ultra_fast_mode:
                print(f"⚡ 开始超快速分析trace文件: {trace_path}")
            elif fast_mode:
                print(f"🔄 开始快速分析trace文件: {trace_path}")
            else:
                print(f"🔄 开始完整分析trace文件: {trace_path}")
                
            controller.auto_analyze_trace(
                trace_path, 
                args.process, 
                fast_mode=fast_mode,
                ultra_fast_mode=ultra_fast_mode,
                smart_mode=smart_mode,
                keep_temp=getattr(args, 'keep_temp', False),
                force_cleanup=getattr(args, 'cleanup', False)
            )
    
    finally:
        controller.cleanup()


if __name__ == '__main__':
    main()
