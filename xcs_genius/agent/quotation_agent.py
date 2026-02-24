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
        toolkit.register_tool_function(protected_tools.get_last_operation)
        toolkit.register_tool_function(extract_data_values)
        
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
            
            # ⭐ 注册Agent Skill（提供工作流指导）
            import os
            skill_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "skills", "quotation_management")
            if os.path.exists(skill_dir):
                toolkit.register_agent_skill(skill_dir)
                logger.info(f"[AGENT] Agent Skill已加载: {skill_dir}")
            else:
                logger.warning(f"[AGENT] Skill目录不存在: {skill_dir}")
        
        # 生成系统提示词
        system_prompt = generate_system_prompt()
        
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
        )
        
        logger.info("[AGENT] Agent初始化完成")
    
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
        
        # 调用Agent处理
        response = await self(masked_msg)
        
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
