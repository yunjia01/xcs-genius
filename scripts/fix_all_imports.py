#!/usr/bin/env python3
"""
Fix all relative imports in XCS Genius project
"""
import re
from pathlib import Path

def fix_imports_in_file(file_path: Path) -> int:
    """Fix imports in a single file"""
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    original = content
    
    # Within core/ modules, fix relative imports to same-package imports
    if 'xcs_genius/core' in str(file_path):
        # Fix: from schema_registry import → from xcs_genius.schema_registry import
        content = re.sub(
            r'\bfrom schema_registry import',
            'from xcs_genius.schema_registry import',
            content
        )
        # Fix: from smiles_utils import → from xcs_genius.core.smiles_utils import  
        content = re.sub(
            r'\bfrom smiles_utils import',
            'from xcs_genius.core.smiles_utils import',
            content
        )
        # Fix: from cdxml_utils import → from xcs_genius.core.cdxml_utils import
        content = re.sub(
            r'\bfrom cdxml_utils import',
            'from xcs_genius.core.cdxml_utils import',
            content
        )
        # Fix: from file_operations import → from xcs_genius.core.file_operations import
        content = re.sub(
            r'\bfrom file_operations import',
            'from xcs_genius.core.file_operations import',
            content
        )
        # Fix: from protected_tools import → from xcs_genius.core.protected_tools import
        content = re.sub(
            r'\bfrom protected_tools import',
            'from xcs_genius.core.protected_tools import',
            content
        )
        # Fix: from smiles_protector import → from xcs_genius.core.smiles_protector import
        content = re.sub(
            r'\bfrom smiles_protector import',
            'from xcs_genius.core.smiles_protector import',
            content
        )
        # Fix: from datetime_utils import → from xcs_genius.core.datetime_utils import
        content = re.sub(
            r'\bfrom datetime_utils import',
            'from xcs_genius.core.datetime_utils import',
            content
        )
    
    # Within api/ modules
    if 'xcs_genius/api' in str(file_path):
        content = re.sub(
            r'\bfrom smiles_utils import',
            'from xcs_genius.core.smiles_utils import',
            content
        )
    
    # Within schema_registry.py
    if file_path.name == 'schema_registry.py':
        content = re.sub(
            r'\bfrom smiles_utils import',
            'from xcs_genius.core.smiles_utils import',
            content
        )
    
    if content != original:
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(content)
        return 1
    return 0

def main():
    project_root = Path('/home/fan/XCS_Genius')
    xcs_dir = project_root / 'xcs_genius'
    
    print("🔧 修复所有相对导入...")
    print("=" * 60)
    
    fixed_count = 0
    for py_file in xcs_dir.rglob('*.py'):
        if '__pycache__' in str(py_file):
            continue
        
        result = fix_imports_in_file(py_file)
        if result:
            print(f"✅ {py_file.relative_to(project_root)}")
            fixed_count += result
    
    print("=" * 60)
    print(f"✅ 修复了 {fixed_count} 个文件")

if __name__ == '__main__':
    main()
