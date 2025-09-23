#!/usr/bin/env python3
"""
Trace导出器模块

负责从trace文件中导出各种schema为XML格式
"""

import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from ..core.constants import Constants


class TraceExporter:
    """Trace导出器"""
    
    def __init__(self):
        pass
    
    def run_cmd(self, cmd: List[str], timeout: Optional[int] = None, capture_output: bool = True) -> Tuple[int, str, str]:
        """执行命令并返回结果"""
        timeout = timeout or Constants.DEFAULT_TIMEOUT
        try:
            if capture_output:
                proc = subprocess.run(
                    cmd, 
                    capture_output=True, 
                    text=True, 
                    timeout=timeout,
                    encoding='utf-8', 
                    errors='ignore'
                )
                return proc.returncode, proc.stdout, proc.stderr
            else:
                proc = subprocess.run(cmd, timeout=timeout)
                return proc.returncode, "", ""
        except subprocess.TimeoutExpired:
            return -1, "", "Command timeout"
        except Exception as e:
            return -1, "", str(e)
    
    def export_trace_schemas(self, trace_path: Path, output_dir: Optional[Path] = None, fast_mode: bool = True, ultra_fast_mode: bool = False) -> Dict[str, Path]:
        """导出trace文件中的所有schema为XML文件"""
        if output_dir is None:
            output_dir = trace_path.parent / f"{trace_path.stem}_exports"
        
        output_dir.mkdir(parents=True, exist_ok=True)
        
        print(f"📤 正在导出trace schemas到: {output_dir}")
        
        # 1. 获取所有可用的schemas
        code, toc_out, err = self.run_cmd([
            "xcrun", "xctrace", "export", "--input", str(trace_path), "--toc"
        ], timeout=Constants.DEFAULT_TIMEOUT)
        
        if code != 0:
            print(f"❌ 获取trace TOC失败: {err}")
            return {}
        
        # 解析TOC获取schema列表
        all_schemas = self._parse_schemas_from_toc(toc_out)
        
        if ultra_fast_mode:
            # 超快速模式：只导出最核心的schema
            schemas = [s for s in all_schemas if s in Constants.ULTRA_FAST_SCHEMAS]
            skipped_count = len(all_schemas) - len(schemas)
            print(f"⚡ 超快速模式：发现 {len(all_schemas)} 个schemas，只导出 {len(schemas)} 个核心schema")
            print(f"📋 将导出: {', '.join(schemas)}")
            print(f"🚀 跳过 {skipped_count} 个schema以获得最佳性能")
        elif fast_mode:
            schemas = self._select_useful_schemas(all_schemas)
            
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
            
            # 导出单个schema，带重试机制
            code, xml_out, err = self._export_single_schema(trace_path, schema)
            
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
            elif code == 10 and "Unexpected internal error" in err:
                # 处理xctrace内部错误
                print(f"    ⚠️ {schema} 导出遇到xctrace内部错误，跳过此schema")
                print(f"    💡 建议: 此schema可能包含损坏数据或与当前trace不兼容")
            else:
                error_msg = err if err else "命令执行失败"
                print(f"    ❌ {schema} 导出失败: {error_msg}")
        
        print(f"✅ 成功导出 {len(exported_files)} 个schema文件")
        return exported_files
    
    def _select_useful_schemas(self, all_schemas: List[str]) -> List[str]:
        """选择有用的schemas用于快速模式"""
        # 1. 优先选择可靠的schema
        reliable_schemas = [s for s in all_schemas if s in Constants.RELIABLE_SCHEMAS]
        
        # 2. 添加有用但可能不稳定的schema
        useful_schemas = [s for s in all_schemas if s in Constants.USEFUL_SCHEMAS and s not in reliable_schemas]
        
        # 3. 按优先级排序：可靠的schema在前
        schemas = reliable_schemas + useful_schemas
        
        # 4. 如果schema太少，添加包含相关关键词的schema（但排除已知有问题的）
        if len(schemas) < 3:
            additional_schemas = [
                s for s in all_schemas 
                if any(keyword in s.lower() for keyword in Constants.SCHEMA_KEYWORDS)
                and s not in schemas
                and s not in Constants.PROBLEMATIC_SCHEMAS  # 排除有问题的schema
            ]
            schemas.extend(additional_schemas[:5])  # 最多添加5个
            print(f"⚠️ 有用schema较少，自动添加相关schema（已排除已知有问题的schema）")
        
        # 5. 如果仍然包含有问题的schema，给出警告
        problematic_in_selection = [s for s in schemas if s in Constants.PROBLEMATIC_SCHEMAS]
        if problematic_in_selection:
            print(f"⚠️ 选择的schema中包含可能不稳定的: {', '.join(problematic_in_selection)}")
            print(f"💡 如果导出失败，这些schema将被自动跳过")
        
        return schemas
    
    def _export_single_schema(self, trace_path: Path, schema: str) -> Tuple[int, str, str]:
        """导出单个schema，带重试机制"""
        max_retries = Constants.MAX_RETRIES if schema in Constants.LARGE_SCHEMAS else 1
        
        for retry_count in range(max_retries):
            code, xml_out, err = self.run_cmd([
                "xcrun", "xctrace", "export",
                "--input", str(trace_path),
                "--xpath", f'//table[@schema="{schema}"]'
            ], timeout=Constants.EXPORT_TIMEOUT)
            
            # 记录大型schema的导出状态
            if schema in Constants.LARGE_SCHEMAS and (code != 0 or retry_count > 0):
                print(f"  🔍 {schema} 导出状态 (尝试{retry_count+1}) - 返回码:{code}, 输出长度:{len(xml_out)}")
            
            if code == 0:
                return code, xml_out, err
            elif code == -11 and retry_count < max_retries - 1:  # SIGSEGV且还有重试机会
                print(f"  ⚠️ {schema} 导出失败 (SIGSEGV)，等待{Constants.RETRY_DELAY}秒后重试 ({retry_count+1}/{max_retries})...")
                time.sleep(Constants.RETRY_DELAY)
            else:
                break
        
        if code != 0:
            print(f"  ❌ {schema} 导出失败，已达到最大重试次数")
        
        return code, xml_out, err
    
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
