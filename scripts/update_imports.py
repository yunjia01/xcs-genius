#!/usr/bin/env python3
"""
Update imports to use xcs_genius package structure
"""
import os
import re
from pathlib import Path

# Import mapping rules
IMPORT_MAPPINGS = {
    # Top-level modules -> core modules
    r'^from schema_registry import': 'from xcs_genius.schema_registry import',
    r'^import schema_registry': 'import xcs_genius.schema_registry',
    r'^from config import': 'from xcs_genius.config import',
    r'^import config': 'import xcs_genius.config',
    
    # Core modules
    r'^from Tool import': 'from xcs_genius.core.tools import',
    r'^import Tool': 'import xcs_genius.core.tools',
    r'^from protected_tools import': 'from xcs_genius.core.protected_tools import',
    r'^import protected_tools': 'import xcs_genius.core.protected_tools',
    r'^from smiles_protector import': 'from xcs_genius.core.smiles_protector import',
    r'^from smiles_utils import': 'from xcs_genius.core.smiles_utils import',
    r'^from result_interceptor import': 'from xcs_genius.core.result_interceptor import',
    r'^from data_extractor import': 'from xcs_genius.core.data_extractor import',
    r'^from datetime_utils import': 'from xcs_genius.core.datetime_utils import',
    r'^from cdxml_utils import': 'from xcs_genius.core.cdxml_utils import',
    r'^from file_operations import': 'from xcs_genius.core.file_operations import',
    r'^from protected_file_ops import': 'from xcs_genius.core.protected_file_ops import',
    
    # API modules
    r'^from handler import': 'from xcs_genius.api.handler import',
    r'^from stream_handler import': 'from xcs_genius.api.stream_handler import',
    
    # Agent modules
    r'^from quotation_agent import': 'from xcs_genius.agent.quotation_agent import',
}

# Files within same directory can use relative imports
RELATIVE_IMPORT_EXCEPTIONS = {
    'xcs_genius/core': [
        'schema_registry', 'smiles_utils', 'smiles_protector', 
        'result_interceptor', 'data_extractor', 'datetime_utils',
        'cdxml_utils', 'file_operations', 'protected_file_ops', 'protected_tools'
    ],
}

def update_imports_in_file(file_path: Path):
    """Update imports in a single file"""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        original_content = content
        lines = content.split('\n')
        updated_lines = []
        
        for line in lines:
            updated_line = line
            
            # Check each import mapping
            for pattern, replacement in IMPORT_MAPPINGS.items():
                if re.match(pattern, line.strip()):
                    # Check if this is a same-directory import
                    parent_dir = file_path.parent.relative_to(file_path.parents[2])
                    module_name = line.strip().split()[1].split('.')[0]
                    
                    # Skip if it's in the same directory (use relative import)
                    exceptions = RELATIVE_IMPORT_EXCEPTIONS.get(str(parent_dir), [])
                    if module_name in exceptions:
                        # Keep as relative import (no xcs_genius prefix needed)
                        continue
                    
                    updated_line = re.sub(pattern, replacement, line)
                    if updated_line != line:
                        print(f"  {file_path.name}: {line.strip()} -> {updated_line.strip()}")
                    break
            
            updated_lines.append(updated_line)
        
        # Write back if changed
        new_content = '\n'.join(updated_lines)
        if new_content != original_content:
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(new_content)
            return True
        return False
    
    except Exception as e:
        print(f"  Error processing {file_path}: {e}")
        return False

def main():
    """Main function"""
    project_root = Path(__file__).parent.parent
    xcs_genius_dir = project_root / 'xcs_genius'
    
    print(f"🔄 Updating imports in {xcs_genius_dir}")
    print("=" * 60)
    
    updated_count = 0
    
    # Find all Python files
    for py_file in xcs_genius_dir.rglob('*.py'):
        if '__pycache__' in str(py_file):
            continue
        
        if update_imports_in_file(py_file):
            updated_count += 1
    
    print("=" * 60)
    print(f"✅ Updated {updated_count} files")

if __name__ == '__main__':
    main()
