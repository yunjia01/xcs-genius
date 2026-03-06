"""Skill 依赖验证器

参考 xcurve-agent 的 skill_validator.py 设计，验证 Skills 的工具依赖。
"""

import logging
import yaml
from pathlib import Path
from typing import Dict, List, Set, Optional, Any
from agentscope.tool import Toolkit

logger = logging.getLogger(__name__)


class SkillValidator:
    """验证 Skills 的工具依赖是否满足"""
    
    # 核心工具（所有 Skills 都应该可以使用）
    REQUIRED_CORE_TOOLS = {
        'insert_record',
        'query_records',
        'update_record',
        'delete_records'
    }
    
    def __init__(self, toolkit: Toolkit):
        """初始化验证器
        
        Args:
            toolkit: AgentScope 的 Toolkit 实例
        """
        self.toolkit = toolkit
        self._available_tools = self._get_available_tools()
    
    def _get_available_tools(self) -> Set[str]:
        """获取已注册的工具列表
        
        Returns:
            Set[str]: 已注册的工具名称集合
        """
        if hasattr(self.toolkit, 'tools'):
            return set(self.toolkit.tools.keys())
        return set()
    
    def validate_skill(self, skill_dir: Path) -> Dict[str, Any]:
        """验证单个 Skill 的依赖
        
        Args:
            skill_dir: Skill 目录路径
            
        Returns:
            dict: 验证结果，包含以下字段:
                - valid: bool, 是否验证通过
                - skill_name: str, Skill 名称
                - skill_dir: Path, Skill 目录路径
                - missing_tools: list, 缺失的工具
                - allowed_tools: list, 声明的工具
                - message: str, 验证消息
        """
        skill_md = skill_dir / "SKILL.md"
        
        if not skill_md.exists():
            return {
                'valid': False,
                'skill_name': skill_dir.name,
                'skill_dir': skill_dir,
                'missing_tools': [],
                'allowed_tools': [],
                'message': f"SKILL.md not found in {skill_dir}"
            }
        
        # 解析 SKILL.md 的 YAML frontmatter
        try:
            with open(skill_md, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # 提取 YAML frontmatter
            if content.startswith('---'):
                parts = content.split('---', 2)
                if len(parts) >= 3:
                    frontmatter = yaml.safe_load(parts[1])
                else:
                    frontmatter = {}
            else:
                frontmatter = {}
            
            skill_name = frontmatter.get('name', skill_dir.name)
            allowed_tools = frontmatter.get('allowed-tools', [])
            version = frontmatter.get('version', 'N/A')
            
            # 转换为列表（支持逗号分隔的字符串）
            if isinstance(allowed_tools, str):
                allowed_tools = [t.strip() for t in allowed_tools.split(',')]
            
            # 检查 Skill 声明的工具是否都已注册
            missing_tools = []
            if allowed_tools:
                missing_tools = [t for t in allowed_tools if t not in self._available_tools]
                if missing_tools:
                    logger.warning(
                        f"Skill '{skill_name}' (v{version}) declares tools that are not available: "
                        f"{', '.join(missing_tools)}"
                    )
            
            # 验证是否有 version 字段
            if version == 'N/A':
                logger.warning(f"Skill '{skill_name}' missing version field in YAML frontmatter")
            
            return {
                'valid': True,  # 只要 SKILL.md 存在且可解析就算通过
                'skill_name': skill_name,
                'skill_dir': skill_dir,
                'missing_tools': missing_tools,
                'allowed_tools': allowed_tools,
                'version': version,
                'message': f"Skill '{skill_name}' (v{version}) dependencies satisfied" if not missing_tools 
                          else f"Skill '{skill_name}' (v{version}) has missing tools: {', '.join(missing_tools)}"
            }
            
        except yaml.YAMLError as e:
            return {
                'valid': False,
                'skill_name': skill_dir.name,
                'skill_dir': skill_dir,
                'missing_tools': [],
                'allowed_tools': [],
                'message': f"Error parsing YAML frontmatter: {e}"
            }
        except Exception as e:
            return {
                'valid': False,
                'skill_name': skill_dir.name,
                'skill_dir': skill_dir,
                'missing_tools': [],
                'allowed_tools': [],
                'message': f"Error validating skill: {e}"
            }
    
    def validate_all_skills(self, skills_dir: Path) -> Dict[str, Any]:
        """验证所有 Skills
        
        Args:
            skills_dir: Skills 目录路径
            
        Returns:
            dict: 验证结果，包含:
                - valid_skills: list, 有效的 Skills
                - invalid_skills: list, 无效的 Skills
                - skills_with_warnings: list, 有警告的 Skills
                - summary: str, 验证摘要
        """
        if not skills_dir.exists():
            return {
                'valid_skills': [],
                'invalid_skills': [],
                'skills_with_warnings': [],
                'summary': f"Skills directory not found: {skills_dir}"
            }
        
        valid_skills = []
        invalid_skills = []
        skills_with_warnings = []
        
        for skill_dir in sorted(skills_dir.iterdir()):
            if not skill_dir.is_dir():
                continue
            
            if not (skill_dir / "SKILL.md").exists():
                continue
            
            result = self.validate_skill(skill_dir)
            
            if result['valid']:
                valid_skills.append(result)
                # 检查是否有警告（缺失工具或缺少版本）
                if result.get('missing_tools') or result.get('version') == 'N/A':
                    skills_with_warnings.append(result)
            else:
                invalid_skills.append(result)
        
        # 生成摘要
        summary_parts = []
        summary_parts.append(f"✅ Valid skills: {len(valid_skills)}")
        summary_parts.append(f"❌ Invalid skills: {len(invalid_skills)}")
        summary_parts.append(f"⚠️  Skills with warnings: {len(skills_with_warnings)}")
        
        if invalid_skills:
            summary_parts.append("\nInvalid skills details:")
            for skill in invalid_skills:
                summary_parts.append(f"  - {skill['skill_name']}: {skill['message']}")
        
        if skills_with_warnings:
            summary_parts.append("\nSkills with warnings:")
            for skill in skills_with_warnings:
                if skill.get('missing_tools'):
                    summary_parts.append(
                        f"  - {skill['skill_name']}: Missing tools: {', '.join(skill['missing_tools'])}"
                    )
                if skill.get('version') == 'N/A':
                    summary_parts.append(f"  - {skill['skill_name']}: Missing version field")
        
        return {
            'valid_skills': valid_skills,
            'invalid_skills': invalid_skills,
            'skills_with_warnings': skills_with_warnings,
            'summary': '\n'.join(summary_parts)
        }


def validate_and_register_skills(
    toolkit: Toolkit,
    skills_dir: Path,
    strict_mode: bool = False
) -> int:
    """验证并注册 Skills
    
    Args:
        toolkit: Toolkit 实例
        skills_dir: Skills 目录
        strict_mode: 严格模式（任何失败都抛出异常）
    
    Returns:
        int: 成功注册的 Skills 数量
        
    Raises:
        RuntimeError: 如果 strict_mode=True 且有无效 Skills
    """
    validator = SkillValidator(toolkit)
    validation_result = validator.validate_all_skills(skills_dir)
    
    logger.info(validation_result['summary'])
    
    # 注册有效的 Skills
    registered_count = 0
    for skill in validation_result['valid_skills']:
        try:
            # 使用实际的目录路径
            skill_path = skill['skill_dir']
            toolkit.register_agent_skill(str(skill_path))
            logger.info(f"✅ Registered skill: {skill['skill_name']} (v{skill.get('version', 'N/A')})")
            registered_count += 1
        except Exception as e:
            logger.error(f"❌ Failed to register skill {skill['skill_name']}: {e}")
            if strict_mode:
                raise
    
    # 严格模式下，有任何无效 Skills 就失败
    if strict_mode and validation_result['invalid_skills']:
        raise RuntimeError(
            f"Failed to validate {len(validation_result['invalid_skills'])} skills. "
            f"See logs for details."
        )
    
    return registered_count
