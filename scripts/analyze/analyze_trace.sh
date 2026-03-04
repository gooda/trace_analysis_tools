#!/bin/bash
# iOS Trace 文件一键分析脚本
# 用法: ./analyze_trace.sh [trace_file] [output_json]

set -e

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# 默认参数
TRACE_FILE=${1:-"tp_all.trace"}
OUTPUT_JSON=${2:-"thread_cpu_analysis.json"}

echo "🔍 iOS Trace 文件分析器"
echo "================================"
echo "输入文件: $TRACE_FILE"
echo "输出文件: $OUTPUT_JSON"
echo ""

# 检查输入文件
if [ ! -d "$TRACE_FILE" ] && [ ! -f "$TRACE_FILE" ]; then
    echo "❌ 错误: 找不到文件或目录 '$TRACE_FILE'"
    echo "请确保文件存在，或者指定正确的路径"
    exit 1
fi

# 检查 xcrun 是否可用
if ! command -v xcrun &> /dev/null; then
    echo "❌ 错误: 找不到 xcrun 命令"
    echo "请确保已安装 Xcode 命令行工具"
    exit 1
fi

echo "📋 步骤 1: 导出 time_profile 数据..."
if [ -d "$TRACE_FILE" ]; then
    # 如果是目录，直接导出
    xcrun xctrace export --input "$TRACE_FILE" --xpath '//table[@schema="time-profile"]' --output time_profile_simple.xml
else
    # 如果是文件，先检查是否是 .trace 文件
    if [[ "$TRACE_FILE" == *.trace ]]; then
        xcrun xctrace export --input "$TRACE_FILE" --xpath '//table[@schema="time-profile"]' --output time_profile_simple.xml
    else
        echo "❌ 错误: 不支持的文件格式，请使用 .trace 文件或目录"
        exit 1
    fi
fi

if [ ! -f "time_profile_simple.xml" ]; then
    echo "❌ 错误: 导出 time_profile 数据失败"
    exit 1
fi

echo "✅ 导出完成: time_profile_simple.xml"

echo ""
echo "📋 步骤 2: 分析线程 CPU 时间..."
python3 "$SCRIPT_DIR/analyze_thread_cpu_enhanced.py" time_profile_simple.xml "$OUTPUT_JSON"

if [ ! -f "$OUTPUT_JSON" ]; then
    echo "❌ 错误: 生成分析结果失败"
    exit 1
fi

echo ""
echo "🎉 分析完成！"
echo "📊 结果文件: $OUTPUT_JSON"
echo "📈 可视化文件: thread_cpu_analysis.html (如果生成了的话)"

# 显示文件大小
if [ -f "$OUTPUT_JSON" ]; then
    SIZE=$(du -h "$OUTPUT_JSON" | cut -f1)
    echo "📁 文件大小: $SIZE"
fi

echo ""
echo "💡 提示: 可以使用以下命令查看结果:"
echo "   cat $OUTPUT_JSON | jq '.'                    # 格式化显示 JSON"
echo "   cat $OUTPUT_JSON | jq '.summary'             # 查看摘要信息"
echo "   cat $OUTPUT_JSON | jq '.thread_stats | keys' # 查看所有线程"
