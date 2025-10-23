#!/bin/bash
# 安全版 iOS Trace 文件分析脚本
# 处理大文件和段错误问题
# 用法: ./analyze_trace_safe.sh [trace_file] [output_json]

set -e

# 获取脚本所在目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# 默认参数
TRACE_FILE=${1:-"tp_all.trace"}
OUTPUT_JSON=${2:-"thread_cpu_analysis.json"}

echo "🔍 安全版 iOS Trace 文件分析器"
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
TEMP_XML="time_profile_safe_$(date +%s).xml"

echo "📋 步骤 1: 尝试安全导出 time_profile 数据..."
echo "使用临时文件: $TEMP_XML"

# 选择 timeout 命令：优先 gtimeout，其次 timeout；都不可用则不用超时包装，由外层 Python 控制总超时
TIMEOUT_CMD=""
if command -v gtimeout >/dev/null 2>&1; then
    TIMEOUT_CMD="gtimeout"
elif command -v timeout >/dev/null 2>&1; then
    TIMEOUT_CMD="timeout"
fi

# 导出辅助函数：带可选超时与重试
do_export() {
    local seconds="$1"
    local xpath="$2"
    if [ -n "$TIMEOUT_CMD" ] && [ -n "$seconds" ] && [ "$seconds" -gt 0 ] 2>/dev/null; then
        $TIMEOUT_CMD "$seconds" xcrun xctrace export --input "$TRACE_FILE" --xpath "$xpath" --output "$TEMP_XML"
    else
        xcrun xctrace export --input "$TRACE_FILE" --xpath "$xpath" --output "$TEMP_XML"
    fi
}

export_with_retry() {
    local seconds="$1"
    local xpath="$2"
    local attempts=0
    while [ $attempts -lt 2 ]; do
        attempts=$((attempts+1))
        echo "   🔁 尝试第${attempts}次导出 (xpath=${xpath}, timeout=${seconds}s, timeout_cmd=${TIMEOUT_CMD:-none})..."
        # 执行导出（保留标准错误以便诊断 segfault 等错误）
        if do_export "$seconds" "$xpath"; then
            if [ -f "$TEMP_XML" ] && [ -s "$TEMP_XML" ]; then
                return 0
            fi
        fi
        ec=$?
        if [ "$ec" = "124" ]; then
            echo "   ⏰ 导出超时 (${seconds}s)"
        else
            echo "   ⚠️ 导出失败（退出码 $ec）"
        fi
    done
    return 1
}

# 尝试多种导出策略
EXPORT_SUCCESS=false

# 策略 1: 尝试完整导出（优先使用 gtimeout/timeout）
echo "🔄 策略 1: 尝试完整导出..."
if export_with_retry 300 '//table[@schema="time-profile"]'; then
    echo "✅ 策略 1 成功: 完整导出"
    EXPORT_SUCCESS=true
fi

# 策略 2: 如果策略 1 失败，尝试更长的超时时间
if [ "$EXPORT_SUCCESS" = false ]; then
    echo "🔄 策略 2: 尝试更长的超时时间..."
    if export_with_retry 450 '//table[@schema="time-profile"]'; then
        echo "✅ 策略 2 成功: 使用更长超时时间"
        EXPORT_SUCCESS=true
    fi
fi

# 策略 3: 如果前两种策略都失败，尝试使用不同的 xpath（简化）
if [ "$EXPORT_SUCCESS" = false ]; then
    echo "🔄 策略 3: 尝试不同的 xpath..."
    if export_with_retry 120 '//table'; then
        echo "✅ 策略 3 成功: 使用简化 xpath"
        EXPORT_SUCCESS=true
    fi
fi

# 检查最终结果
if [ "$EXPORT_SUCCESS" = false ]; then
    echo "❌ 所有导出策略都失败了"
    echo ""
    echo "💡 建议:"
    echo "1. 检查 trace 文件是否损坏"
    echo "2. 尝试使用较小的 trace 文件"
    echo "3. 检查系统内存是否充足"
    echo "4. 尝试重启 Xcode 或系统"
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
        TEMP_ANALYZER="temp_analyzer_safe_$(date +%s).py"
        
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
