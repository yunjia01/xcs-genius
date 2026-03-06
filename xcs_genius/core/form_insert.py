# -*- coding: utf-8 -*-
"""表单插入工具 - 专用于"SMILES → 全字段表单 → 插入"流程

独立工具，与 smart_insert_record 互不干扰。
职责链：Token还原 → 标准化 → 重复检测 → 全字段表单 → 插入

设计原则：
- 参数简单：LLM 只需传 smiles（Token 或原始字符串均可）
- 自带 Token 还原：不依赖 protected_tools 链
- 流程清晰：三阶段一条线，每阶段只做一件事
- 零副作用：不影响 smart_insert_record / insert_record 现有逻辑
"""
import logging
from typing import Dict, Any
from agentscope.tool import ToolResponse
from agentscope.message import TextBlock

logger = logging.getLogger(__name__)


def form_insert_record(
    smiles: str,
    table: str = "quotation_records",
    confirm_duplicate: bool = False
) -> ToolResponse:
    """表单插入 - SMILES校验→重复检测→全字段表单→插入

    专用于用户提供SMILES后，通过全字段表单补全其余信息的场景。

    流程说明：
    1. 首次调用：传入SMILES → 标准化 → 重复检测
       - 有重复：返回重复警告，等用户确认
       - 无重复：直接弹出全字段表单
    2. 用户确认重复后：传入 confirm_duplicate=True → 弹出全字段表单
    3. 用户提交表单后：系统 Tool Interceptor 自动注入表单数据 → 执行插入

    Args:
        smiles: SMILES字符串（支持 Token 格式如 SMILES_47029b0a，也支持原始如 CCO）
        table: 目标表名（默认 quotation_records）
        confirm_duplicate: 是否已确认插入重复记录（默认 False）

    Returns:
        ToolResponse: 重复警告 / 全字段表单 / 插入成功
    """
    try:
        logger.info(f"[FORM_INSERT] ═══ 开始表单插入 ═══")
        logger.info(f"[FORM_INSERT] SMILES输入: {smiles[:50]}...")
        logger.info(f"[FORM_INSERT] 目标表: {table}")
        logger.info(f"[FORM_INSERT] 重复确认: {confirm_duplicate}")

        # AgentScope 参数序列化修复
        if isinstance(confirm_duplicate, str):
            confirm_duplicate = confirm_duplicate.lower() in ('true', '1', 'yes')

        # ── Phase 0: 表单提交检测（最高优先级） ──
        from xcs_genius.core import tool_interceptor
        if tool_interceptor._has_pending_form and tool_interceptor._cached_form_data:
            logger.info(f"[FORM_INSERT] 🔒 检测到表单提交，执行插入")
            form_data = dict(tool_interceptor._cached_form_data)
            tool_interceptor._has_pending_form = False
            tool_interceptor._cached_form_data = None
            return _do_insert(table, form_data)

        # ── Phase 1: Token 还原 ──
        real_smiles = _resolve_smiles_token(smiles)
        if real_smiles is None:
            return _err(f"SMILES 无效或 Token 已过期: {smiles}\n\n请重新提供 SMILES 字符串。")

        # ── Phase 2: 标准化 ──
        from xcs_genius.core.smiles_utils import canonicalize_smiles
        canonical, error = canonicalize_smiles(real_smiles)
        if not canonical:
            return _err(f"SMILES 格式无效: {error}\n\n请提供正确的 SMILES 字符串。")

        logger.info(f"[FORM_INSERT] 标准化完成: {real_smiles} → {canonical}")

        # ── Phase 3: 重复检测 ──
        if not confirm_duplicate:
            duplicates = _check_duplicates(table, canonical)
            if duplicates:
                from xcs_genius.core import operation_guard
                operation_guard.register(f"insert_dup:{table}")
                return _build_duplicate_warning(
                    real_smiles, canonical, duplicates, table  # ⭐ Phase 10: 传入 table 参数
                )
            logger.info(f"[FORM_INSERT] ✅ 无重复，直接生成表单")

        # ── Phase 4: 生成全字段表单 ──
        return _build_full_form(table, real_smiles, canonical)

    except Exception as e:
        logger.error(f"[FORM_INSERT] ❌ 异常: {e}", exc_info=True)
        return _err(f"表单插入流程出错: {str(e)}")


# ════════════════════ 内部函数 ════════════════════


def _resolve_smiles_token(smiles: str) -> str | None:
    """将 Token 还原为真实 SMILES，如果是原始 SMILES 则直接返回"""
    if not smiles or not smiles.strip():
        return None

    smiles = smiles.strip()

    if smiles.startswith("SMILES_"):
        from xcs_genius.core.token_store import create_token_store
        store = create_token_store()
        token_data = store.get(f"token:{smiles}")
        if token_data:
            real = token_data.get("canonical") or token_data.get("original")
            logger.info(f"[FORM_INSERT] Token 还原: {smiles} → {real}")
            return real
        logger.warning(f"[FORM_INSERT] Token 无效: {smiles}")
        return None

    return smiles


def _check_duplicates(table: str, canonical: str) -> list:
    """查询是否存在相同 canonical_smiles 的记录，返回完整字段"""
    from xcs_genius.schema_registry import get_all_tables
    if table not in get_all_tables():
        logger.warning(f"[FORM_INSERT] 拒绝非法表名: {table}")
        return []

    from xcs_genius.core.tools import _db_manager

    conn = _db_manager.get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(f"SELECT * FROM {table} WHERE canonical_smiles = ?", (canonical,))
        columns = [desc[0] for desc in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
        return rows
    finally:
        conn.close()


def _build_duplicate_warning(
    original: str, canonical: str, records: list, table: str = "quotation_records"  # ⭐ Phase 10: 增加 table 参数
) -> ToolResponse:
    """构建与查询结果一致的XCurve可视化重复警告"""
    import json as _json
    import os
    import re

    from xcs_genius.core.tools import FILE_FIELDS, FILE_FIELD_LABELS, _find_file_in_nfs

    try:
        from xcurve_protocol import build_multi_component_response, OutputMode
        use_xcurve = True
    except ImportError:
        use_xcurve = False

    if not use_xcurve or not records:
        return _build_duplicate_warning_fallback(original, canonical, records, table)  # ⭐ Phase 10: 传入 table

    components = []

    # ── 1. 标题区 ──
    title_md = f"## ⚠️ 重复检测结果\n\n"
    title_md += f"**表**: {table}  \n"  # ⭐ Phase 10: 显示表名
    title_md += f"**SMILES**: `{original}`  \n"
    if original != canonical:
        title_md += f"**标准化**: `{canonical}`  \n"
    title_md += f"**匹配记录**: {len(records)} 条  \n"

    components.append({"description": title_md, "type": "markdown", "data": {}})

    # ── 2. 数据表格（与查询结果格式一致） ──
    all_fields = list(records[0].keys())
    non_canonical = [f for f in all_fields if f != 'canonical_smiles']

    if 'smiles' in non_canonical:
        si = non_canonical.index('smiles')
        display_fields = (
            ['Row'] + non_canonical[:si + 1] + ['Structure'] + non_canonical[si + 1:]
        )
    else:
        display_fields = ['Row'] + non_canonical

    table_md = "### 📋 已存在记录\n\n"
    table_md += "| " + " | ".join(display_fields) + " |\n"
    table_md += "|" + "|".join(["---"] * len(display_fields)) + "|\n"

    for row_idx, rec in enumerate(records):
        row_vals = [str(row_idx + 1)]
        for field in non_canonical:
            if field == 'smiles':
                smi = rec.get('smiles', 'N/A')
                if smi and smi != 'N/A':
                    row_vals.append(f"`{smi}`")
                    cs = rec.get('canonical_smiles', smi)
                    if cs and cs != 'N/A':
                        row_vals.append(
                            f'```data {{"data_type": "smiles", "content": {{"value": "{cs}", "ui_size": "Medium"}}}}```'
                        )
                    else:
                        row_vals.append('N/A')
                else:
                    row_vals.append('N/A')
                    row_vals.append('N/A')
            elif field == 'is_deal':
                row_vals.append('✅' if rec.get(field) == 1 else '❌')
            elif field == 'synthesis_status':
                _sv = rec.get(field, 'N/A')
                row_vals.append('✅' if _sv == '已完成' else ('⏳' if _sv == '未合成' else 'N/A'))
            elif field in FILE_FIELDS:
                fj = rec.get(field, '[]')
                try:
                    fl = _json.loads(fj) if isinstance(fj, str) else fj
                    if fl and len(fl) > 0:
                        rid = rec.get('id', '')
                        uuid_pat = r'_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\.[a-zA-Z0-9]+)$'
                        links = []
                        for fname in fl:
                            fpath = _find_file_in_nfs(fname, rid)
                            dn = os.path.basename(fname)
                            m = re.search(uuid_pat, dn)
                            if m:
                                dn = dn[:m.start()] + m.group(1)
                            if fpath:
                                links.append(f'```data {{"data_type":"file_link","content":{{"label":"{dn}","link":"{fpath}","view":"outer"}}}}```')
                            else:
                                links.append(f"❌ {dn}")
                        row_vals.append("<br>".join(links))
                    else:
                        row_vals.append('[]')
                except Exception:
                    row_vals.append('[]')
            elif field == 'quotation_amount':
                v = rec.get(field)
                row_vals.append(f"¥{v:,.1f}" if isinstance(v, (int, float)) and v else 'N/A')
            else:
                v = rec.get(field, 'N/A')
                if v is None or v == '':
                    row_vals.append('N/A')
                elif isinstance(v, float):
                    row_vals.append(f"{v:.1f}")
                else:
                    vs = str(v)
                    if field in ('application_time', 'quotation_time', 'project_start_time') and len(vs) >= 10:
                        vs = vs[:10]
                    elif len(vs) > 30:
                        vs = vs[:27] + "..."
                    row_vals.append(vs)
        table_md += "| " + " | ".join(row_vals) + " |\n"

    components.append({"description": table_md, "type": "markdown", "data": {}})

    # 📥 Excel 下载链接（紧贴表格）
    try:
        from xcs_genius.core.tools import _export_query_to_excel
        export_result = _export_query_to_excel(records, all_fields, "quotation_records")
        if export_result:
            export_path, _ = export_result
            components.append({
                "description": "",
                "type": "file_link",
                "data": {
                    "label": f"📥 下载Excel ({len(records)}条记录)",
                    "link": export_path,
                    "view": "outer"
                }
            })
    except Exception as e:
        logger.warning(f"[FORM_INSERT] Excel导出失败: {e}")

    # 📦 附件打包下载
    try:
        from xcs_genius.core.tools import _export_attachments_zip
        zip_result = _export_attachments_zip(records)
        if zip_result:
            zip_path, _, file_count = zip_result
            components.append({
                "description": "",
                "type": "file_link",
                "data": {
                    "label": f"📦 下载附件 ({file_count}个文件)",
                    "link": zip_path,
                    "view": "outer"
                }
            })
    except Exception as e:
        logger.warning(f"[FORM_INSERT] 附件zip导出失败: {e}")

    components.append({
        "description": "\n如需继续插入，请回复 **确认**",
        "type": "markdown",
        "data": {}
    })

    logger.info(f"[FORM_INSERT] ⚠️ 检测到 {len(records)} 条重复记录 ({len(components)}个组件)")
    return build_multi_component_response(
        components=components,
        prefix_text=f"⚠️ 检测到 {len(records)} 条相同化学结构的记录",
        output_mode=OutputMode.RESPONSE,
    )


def _build_duplicate_warning_fallback(
    original: str, canonical: str, records: list, table: str = "quotation_records"  # ⭐ Phase 10: 增加 table 参数
) -> ToolResponse:
    """XCurve不可用时的纯文本回退"""
    text = f"⚠️ 检测到 **{len(records)}** 条相同化学结构的记录！\n\n"
    text += f"表: {table}\n"  # ⭐ Phase 10: 显示表名
    text += f"- SMILES: `{original}`\n\n"
    text += "| # | 流水号 | 需求方 | 报价金额 | 是否成单 |\n"
    text += "|---|--------|--------|----------|----------|\n"
    for idx, rec in enumerate(records, 1):
        deal = "是" if rec.get('is_deal') == 1 else "否"
        amt = rec.get('quotation_amount')
        text += f"| {idx} | {rec.get('id', '-')} | {rec.get('requester', '-')} | ¥{amt} | {deal} |\n"
    text += "\n如需继续插入，请回复 **确认**"
    return ToolResponse(content=[TextBlock(type="text", text=text)])


def _build_full_form(
    table: str, real_smiles: str, canonical: str
) -> ToolResponse:
    """生成包含所有可编辑字段的表单"""
    from xcs_genius.core.form_builder import QuotationFormBuilder
    from xcs_genius.core.response_builder import build_form_response

    provided = {"smiles": real_smiles, "canonical_smiles": canonical}
    form_fields = QuotationFormBuilder.build_full_insert_fields(
        table=table, provided_data=provided
    )

    logger.info(f"[FORM_INSERT] ✅ 全字段表单已生成: {len(form_fields)} 个字段")
    return build_form_response(
        fields=form_fields,
        action_type="chat",
        action_value=f"插入记录到{table}表",
        title="新增报价记录",
        description="请填写以下信息后提交。已知信息已自动填充，必填字段标有 * 号。",
        prefix_text="📝 请填写完整的报价记录信息",
    )


def _do_insert(table: str, form_data: Dict[str, Any]) -> ToolResponse:
    """使用表单数据执行实际插入"""
    from xcs_genius.core.tools import insert_record

    logger.info(f"[FORM_INSERT] 执行插入: {len(form_data)} 个字段")
    return insert_record(
        table=table,
        data=form_data,
        confirm_duplicate=True,
        use_form=False,
    )


def _err(msg: str) -> ToolResponse:
    return ToolResponse(content=[TextBlock(type="text", text=f"❌ {msg}")])
