#!/bin/bash
# 增强版 iOS Trace 文件一键分析脚本
# 用法: ./analyze_trace_enhanced.sh [trace_file] [output_json]

set -e

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# 默认参数
TRACE_FILE=${1:-"tp_all.trace"}
OUTPUT_JSON=${2:-"thread_cpu_analysis.json"}

echo "🔍 增强版 iOS Trace 文件分析器"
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

# 生成唯一的临时文件名
TEMP_XML="time_profile_$(date +%s).xml"

echo "📋 步骤 1: 导出 time_profile 数据..."
echo "使用临时文件: $TEMP_XML"

# 尝试导出数据
if [ -d "$TRACE_FILE" ]; then
    # 如果是目录，直接导出
    echo "检测到目录格式，直接导出..."
    xcrun xctrace export --input "$TRACE_FILE" --xpath '//table[@schema="time-profile"]' --output "$TEMP_XML"
elif [[ "$TRACE_FILE" == *.trace ]]; then
    # 如果是 .trace 文件
    echo "检测到 .trace 文件格式，导出中..."
    xcrun xctrace export --input "$TRACE_FILE" --xpath '//table[@schema="time-profile"]' --output "$TEMP_XML"
else
    echo "❌ 错误: 不支持的文件格式，请使用 .trace 文件或目录"
    exit 1
fi

# 检查导出是否成功
if [ ! -f "$TEMP_XML" ]; then
    echo "❌ 错误: 导出 time_profile 数据失败"
    exit 1
fi

# 检查文件大小
FILE_SIZE=$(du -h "$TEMP_XML" | cut -f1)
echo "✅ 导出完成: $TEMP_XML (大小: $FILE_SIZE)"

# 检查文件内容
if [ ! -s "$TEMP_XML" ]; then
    echo "❌ 错误: 导出的文件为空"
    rm -f "$TEMP_XML"
    exit 1
fi

echo ""
echo "📋 步骤 2: 分析线程 CPU 时间..."

# 修改分析器以使用正确的文件
if [ -f "$SCRIPT_DIR/analyze_thread_cpu_enhanced.py" ]; then
    # 创建临时分析脚本
    TEMP_ANALYZER="temp_analyzer_$(date +%s).py"
    
    # 复制分析器并修改文件名
    sed "s/time_profile_simple.xml/$TEMP_XML/g" "$SCRIPT_DIR/analyze_thread_cpu_enhanced.py" > "$TEMP_ANALYZER"
    
    # 运行分析器，传递输出文件名
    python3 "$TEMP_ANALYZER" "$TEMP_XML" "$OUTPUT_JSON"
    
    # 清理临时文件
    rm -f "$TEMP_ANALYZER"
else
    echo "❌ 错误: 找不到 analyze_thread_cpu_enhanced.py 文件"
    rm -f "$TEMP_XML"
    exit 1
fi

# 检查分析结果
if [ ! -f "$OUTPUT_JSON" ]; then
    echo "❌ 错误: 生成分析结果失败"
    rm -f "$TEMP_XML"
    exit 1
fi

echo ""
echo "🎉 分析完成！"
echo "📊 结果文件: $OUTPUT_JSON"

# 检查是否生成了 HTML 文件
if [ -f "thread_cpu_analysis.html" ]; then
    echo "📈 可视化文件: thread_cpu_analysis.html"
fi

# 显示文件大小
if [ -f "$OUTPUT_JSON" ]; then
    SIZE=$(du -h "$OUTPUT_JSON" | cut -f1)
    echo "📁 JSON 文件大小: $SIZE"
fi

# 清理临时文件
echo ""
echo "🧹 清理临时文件..."
rm -f "$TEMP_XML"
echo "✅ 临时文件已清理"

echo ""
echo "💡 提示: 可以使用以下命令查看结果:"
echo "   cat $OUTPUT_JSON | jq '.'                    # 格式化显示 JSON"
echo "   cat $OUTPUT_JSON | jq '.summary'             # 查看摘要信息"
echo "   cat $OUTPUT_JSON | jq '.thread_stats | keys' # 查看所有线程"
echo ""
echo "🔍 快速查询:"
echo "   python3 query_results.py $OUTPUT_JSON --summary  # 显示摘要"
echo "   python3 query_results.py $OUTPUT_JSON --top 10   # 显示前10个线程"
echo "   python3 query_results.py $OUTPUT_JSON --process  # 显示进程摘要"
