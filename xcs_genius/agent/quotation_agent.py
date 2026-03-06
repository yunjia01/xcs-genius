# -*- coding: utf-8 -*-
"""化学分子报价管理Agent封装（适配API调用）"""
import asyncio
import logging
import os
from typing import Optional

import agentscope
from agentscope.agent import ReActAgent
from agentscope.formatter import OpenAIChatFormatter
from agentscope.memory import InMemoryMemory
from agentscope.model import OpenAIChatModel
from agentscope.tool import Toolkit
from agentscope.message import Msg

# 导入SMILES保护器和结果拦截器
from xcs_genius.core.smiles_protector import SMILESProtector
from xcs_genius.core.result_interceptor import create_interceptor
import xcs_genius.core.protected_tools as protected_tools

# 导入Schema Registry
from xcs_genius.schema_registry import generate_system_prompt

# 导入数据提取工具
from xcs_genius.core.data_extractor import extract_data_values

logger = logging.getLogger(__name__)

# 禁用OpenTelemetry
os.environ["OTEL_SDK_DISABLED"] = "true"


class QuotationAgent(ReActAgent):
    """报价管理Agent封装（继承自ReActAgent）
    
    功能：
    1. 封装原有database_agent的Agent创建逻辑
    2. 适配API调用模式（非命令行对话）
    3. 支持流式输出
    4. 支持对话历史管理
    """
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model_name: Optional[str] = None,
        studio_url: Optional[str] = None,
        context_path: Optional[str] = None  # ⭐ 新增：上下文路径
    ):
        """初始化Agent
        
        Args:
            api_key: OpenAI API密钥
            base_url: API服务器地址
            model_name: 模型名称
            studio_url: AgentScope Studio地址
            context_path: 上下文目录路径（用于文件操作）
        """
        # 获取配置
        from xcs_genius.config import settings
        
        api_key = api_key or settings.OPENAI_API_KEY
        base_url = base_url or settings.OPENAI_BASE_URL
        model_name = model_name or settings.OPENAI_MODEL_NAME
        studio_url = studio_url or settings.STUDIO_URL
        
        if not api_key:
            raise RuntimeError("未设置 OpenAI_API_KEY")
        
        logger.info(f"[AGENT] 初始化Agent - 模型: {model_name}, 服务器: {base_url}")
        
        # ⭐ 双通道架构：用户数据队列（存储完整的XCurve数据，供前端使用）
        self._user_channel_queue = []
        
        # ⭐ 保存context_path（用于文件操作和相对路径）
        self.context_path = context_path
        if context_path:
            logger.info(f"[AGENT] 上下文目录: {context_path}")
        
        # 注意：AgentScope Studio功能已禁用，仅保留核心Agent功能
        # 如需启用Studio追踪，请在.env中设置 ENABLE_STUDIO=true
        
        # 🆕 初始化Token持久化存储
        token_store = None
        try:
            from xcs_genius.core.token_store import create_token_store
            import os
            redis_url = os.getenv("REDIS_URL")  # 例如: redis://localhost:6379/0
            token_store = create_token_store(redis_url)
            logger.info("[AGENT] ✅ Token持久化存储已初始化")
        except Exception as e:
            logger.warning(f"[AGENT] ⚠️  Token持久化初始化失败: {e}，使用内存存储")
        
        # 初始化SMILES保护器（带持久化支持）
        self.protector = SMILESProtector(debug=False, token_store=token_store)
        protected_tools.set_protector(self.protector)
        
        # 初始化结果拦截器（双通道输出）
        self.interceptor = create_interceptor(self.protector, enable_user_channel=True)
        protected_tools.set_interceptor(self.interceptor)
        
        # ⭐ 设置Agent实例的全局引用（供protected_tools访问队列和context_path）
        protected_tools.set_agent(self)
        
        logger.info("[AGENT] SMILES数据保护已启用")
        
        # 创建工具集
        toolkit = Toolkit()
        
        # 注册数据库工具（保护层）
        toolkit.register_tool_function(protected_tools.insert_record)
        toolkit.register_tool_function(protected_tools.query_records)
        toolkit.register_tool_function(protected_tools.query_from_cdxml)
        toolkit.register_tool_function(protected_tools.update_record)
        toolkit.register_tool_function(protected_tools.delete_records)
        toolkit.register_tool_function(protected_tools.delete_all_records)
        toolkit.register_tool_function(protected_tools.get_table_schema)
        toolkit.register_tool_function(protected_tools.insert_from_excel)
        toolkit.register_tool_function(protected_tools.undo_last_operation)
        toolkit.register_tool_function(protected_tools.check_undo_history)
        toolkit.register_tool_function(extract_data_values)
        
        # 🆕 注册智能插入工具（通过 protected_tools 包装，确保双通道输出）
        toolkit.register_tool_function(protected_tools.smart_insert_record)
        logger.info("[AGENT] ✅ 智能插入工具已注册（双通道）")
        
        # 🆕 注册表单插入工具（通过 protected_tools 包装，确保双通道输出）
        toolkit.register_tool_function(protected_tools.form_insert_record)
        logger.info("[AGENT] ✅ 表单插入工具已注册（双通道）")
        
        # ⭐ 如果提供了context_path，注册文件操作工具
        if context_path:
            import xcs_genius.core.protected_file_ops as protected_file_ops
            # 设置Agent引用，让文件工具能自动获取context_path
            protected_file_ops.set_agent(self)
            
            # 注册保护层包装的文件工具（LLM只需提供filename，无需context_path）
            toolkit.register_tool_function(protected_file_ops.list_files)
            toolkit.register_tool_function(protected_file_ops.read_file)
            toolkit.register_tool_function(protected_file_ops.search_files)
            logger.info("[AGENT] 文件操作工具已启用")
            
            # ⭐ 注册Agent Skills（使用验证器，提供工作流指导和规范）
            import os
            from pathlib import Path
            from xcs_genius.core.skill_validator import validate_and_register_skills
            
            skills_base_dir = Path(os.path.dirname(os.path.dirname(__file__))) / "skills"
            
            # 使用验证器注册 Skills（非严格模式，警告但不阻止启动）
            try:
                registered_count = validate_and_register_skills(
                    toolkit=toolkit,
                    skills_dir=skills_base_dir,
                    strict_mode=False  # 非严格模式：警告缺失工具，但继续启动
                )
                logger.info(f"[AGENT] ✅ Skills验证并注册完成: {registered_count} 个")
            except Exception as e:
                logger.error(f"[AGENT] ❌ Skills注册失败: {e}")
                # 非严格模式，失败也继续（保持向后兼容）
        
        # 生成系统提示词（基础Prompt）
        system_prompt = generate_system_prompt()
        
        # 🔧 不再追加Skills详细内容到System Prompt
        # AgentScope会通过toolkit.register_agent_skill()自动管理Skills
        # 避免System Prompt过长导致LLM被"压垮"
        logger.info(f"[AGENT] System Prompt长度: {len(system_prompt)} 字符")
        
        # 创建模型（with timeout）
        model = OpenAIChatModel(
            api_key=api_key,
            model_name=model_name,
            stream=True,
            client_kwargs={
                "base_url": base_url,
                "timeout": 300.0  # ⭐ 增加到5分钟超时（System Prompt较长）
            }
        )
        
        # 初始化ReActAgent
        super().__init__(
            name="智能数仓",
            sys_prompt=system_prompt,
            model=model,
            formatter=OpenAIChatFormatter(),
            toolkit=toolkit,
            memory=InMemoryMemory(),
            max_iters=3,
        )
        
        logger.info("[AGENT] Agent初始化完成")
    
    def _load_skills_content(self) -> str:
        """加载所有Skills的详细内容
        
        Returns:
            str: 所有Skills的Markdown内容
            
        Raises:
            RuntimeError: 如果关键Skills加载失败
        """
        import os
        
        skills_base_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "skills")
        
        # 🆕 优先加载操作级Skills（细粒度，高优先级）
        operation_skills = [
            "insert_single_record",  # 🆕 插入单条记录（细粒度）
            "insert_from_excel",     # 🆕 Excel批量导入（新增）
            "query_by_smiles",       # 🆕 SMILES查询（细粒度）
            "query_by_conditions",   # 🆕 条件查询（新增）
            "delete_by_conditions",  # 🆕 条件删除（新增）
            "record_update",         # 更新记录
            "record_deletion",       # 删除操作（清空表）
            "operation_history",     # 撤销操作
        ]
        
        # 辅助Skills（保持现有）
        auxiliary_skills = [
            "query_operations",      # 通用查询
            "quotation_management",  # 业务总览
        ]
        
        # 横向功能Skills（最后加载，作为参考）
        shared_skills = [
            "form_handling",         # 表单处理
            "data_validation",       # 数据验证
            "smiles_operations",     # SMILES处理
        ]
        
        # 合并加载顺序：操作级 > 辅助 > 共享
        skills_to_load = operation_skills + auxiliary_skills + shared_skills
        
        skills_content = "\n\n═══════════════════════════════════════════════════════════\n\n"
        skills_content += "📚 【Skills详细指南】- 渐进式细粒度架构\n\n"
        skills_content += "⚡ 核心操作Skills（优先查阅，分步指导）\n"
        skills_content += "🔧 辅助Skills（通用场景）\n"
        skills_content += "📖 共享手册（参考资料）\n\n"
        
        # 🆕 跟踪加载状态
        loaded_count = 0
        critical_skills = ["insert_single_record", "query_by_smiles", "form_handling"]  # 关键Skills
        failed_critical = []
        
        for skill_name in skills_to_load:
            skill_file = os.path.join(skills_base_dir, skill_name, "SKILL.md")
            if os.path.exists(skill_file):
                try:
                    with open(skill_file, 'r', encoding='utf-8') as f:
                        content = f.read()
                        # 跳过YAML front matter（前3-10行）
                        lines = content.split('\n')
                        if lines[0].strip() == '---':
                            # 找到第二个 ---
                            for i in range(1, min(len(lines), 15)):
                                if lines[i].strip() == '---':
                                    content = '\n'.join(lines[i+1:])
                                    break
                        skills_content += f"\n{'='*60}\n"
                        skills_content += f"## Skill: {skill_name}\n"
                        skills_content += f"{'='*60}\n\n"
                        skills_content += content.strip()
                        skills_content += "\n\n"
                        loaded_count += 1
                        logger.debug(f"[AGENT] ✅ Skill加载成功: {skill_name}")
                except Exception as e:
                    error_msg = f"[AGENT] ❌ 加载Skill失败 {skill_name}: {e}"
                    logger.error(error_msg)
                    if skill_name in critical_skills:
                        failed_critical.append(skill_name)
            else:
                error_msg = f"[AGENT] ❌ Skill文件不存在: {skill_file}"
                logger.error(error_msg)
                if skill_name in critical_skills:
                    failed_critical.append(skill_name)
        
        # 🆕 关键Skills加载失败时抛出异常
        if failed_critical:
            raise RuntimeError(
                f"关键Skills加载失败: {', '.join(failed_critical)}\n"
                f"这会导致Agent行为异常，无法启动。\n"
                f"请检查skills目录完整性。"
            )
        
        # 🆕 记录加载摘要
        logger.info(f"[AGENT] ✅ Skills加载完成: {loaded_count}/{len(skills_to_load)}")
        if loaded_count < len(skills_to_load):
            logger.warning(f"[AGENT] ⚠️ 部分Skills加载失败，可能影响功能")
        
        return skills_content
    
    async def process_message(self, user_message: str) -> Msg:
        """处理用户消息（带SMILES脱敏）
        
        Args:
            user_message: 用户消息
        
        Returns:
            Agent响应消息
        """
        # 输入脱敏：将SMILES替换为Token
        masked_input, detected = self.protector.mask_input(user_message)
        
        if detected:
            logger.info(f"[AGENT] 已保护 {len(detected)} 个SMILES数据")
            for item in detected:
                logger.debug(f"  {item['original'][:20]}... → {item['token']}")
        
        # 使用脱敏后的输入构造消息
        masked_msg = Msg(name="用户", content=masked_input, role="user")
        
        # 🆕 调试日志：打印LLM将接收的消息
        logger.info(f"[AGENT_DEBUG] 用户消息: {masked_input[:100]}...")
        logger.info(f"[AGENT_DEBUG] 当前内存消息数: {len(self.memory.get_memory()) if hasattr(self.memory, 'get_memory') else 'N/A'}")
        
        # 调用Agent处理
        response = await self(masked_msg)
        
        # 🆕 调试日志：打印LLM返回的响应
        logger.info(f"[AGENT_DEBUG] LLM响应类型: {type(response)}")
        logger.info(f"[AGENT_DEBUG] LLM响应有内容: {bool(response.content) if hasattr(response, 'content') else 'N/A'}")
        if hasattr(response, 'content'):
            content_preview = str(response.content)[:200] if response.content else "空"
            logger.info(f"[AGENT_DEBUG] LLM响应内容预览: {content_preview}")
        
        return response
    
    async def clear_memory(self):
        """清空Agent记忆（用于新会话）"""
        if hasattr(self, 'memory') and self.memory is not None:
            clear_result = self.memory.clear()
            if asyncio.iscoroutine(clear_result):
                await clear_result
            logger.debug("[AGENT] Agent记忆已清空")


def create_quotation_agent(
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    model_name: Optional[str] = None,
    studio_url: Optional[str] = None
) -> QuotationAgent:
    """创建报价管理Agent实例（便捷函数）
    
    Args:
        api_key: OpenAI API密钥
        base_url: API服务器地址
        model_name: 模型名称
        studio_url: AgentScope Studio地址
    
    Returns:
        QuotationAgent实例
    """
    return QuotationAgent(
        api_key=api_key,
        base_url=base_url,
        model_name=model_name,
        studio_url=studio_url
    )
