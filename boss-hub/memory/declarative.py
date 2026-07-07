"""Declarative Memory Client - Interface to cavekit SPEC.md."""

from pathlib import Path
from typing import Dict, List, Any, Optional
import re


class DeclarativeMemoryClient:
    """Client for cavekit SPEC.md declarative memory.
    
    cavekit uses SPEC.md for spec-driven development:
    - §G: Goals
    - §C: Constraints
    - §I: Interfaces
    - §V: Invariants (hard constraints that cannot be violated)
    - §T: Tasks
    - §B: Bugs (backpropagated from test failures)
    """
    
    SECTION_PATTERN = re.compile(r'^§([GCITVB])\s+(.+)$', re.MULTILINE)
    TABLE_ROW_PATTERN = re.compile(r'^\|(.+)\|$', re.MULTILINE)
    
    def __init__(self, spec_path: str = "SPEC.md"):
        self.spec_path = Path(spec_path)
        self._spec: Dict[str, Any] = {
            "goals": [],
            "constraints": [],
            "interfaces": [],
            "invariants": [],
            "tasks": [],
            "bugs": []
        }
        self._loaded = False
    
    def is_loaded(self) -> bool:
        """Check if SPEC.md is loaded."""
        return self._loaded
    
    async def load(self) -> bool:
        """Load and parse SPEC.md file."""
        if not self.spec_path.exists():
            print(f"SPEC.md not found: {self.spec_path}")
            return False
        
        try:
            with open(self.spec_path) as f:
                content = f.read()
            
            # Parse sections
            self._spec = {
                "goals": self._parse_section(content, "G"),
                "constraints": self._parse_section(content, "C"),
                "interfaces": self._parse_section(content, "I"),
                "invariants": self._parse_section(content, "V"),
                "tasks": self._parse_table_section(content, "T"),
                "bugs": self._parse_table_section(content, "B")
            }
            
            self._loaded = True
            return True
            
        except Exception as e:
            print(f"Error loading SPEC.md: {e}")
            return False
    
    def _parse_section(self, content: str, section: str) -> List[str]:
        """Parse a list section from SPEC.md."""
        items = []
        
        # Find section header
        pattern = rf'^§{section}\s+.+$'
        matches = list(self.SECTION_PATTERN.finditer(content))
        
        for i, match in enumerate(matches):
            if match.group(1) == section:
                # Get content until next section or end
                start = match.end()
                end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
                section_content = content[start:end]
                
                # Parse list items
                for line in section_content.strip().split('\n'):
                    line = line.strip()
                    if line.startswith('- ') or line.startswith('* '):
                        items.append(line[2:])
                    elif line and not line.startswith('#') and not line.startswith('|'):
                        items.append(line)
        
        return items
    
    def _parse_table_section(self, content: str, section: str) -> List[Dict[str, str]]:
        """Parse a table section (pipe tables) from SPEC.md."""
        items = []
        
        matches = list(self.SECTION_PATTERN.finditer(content))
        
        for i, match in enumerate(matches):
            if match.group(1) == section:
                start = match.end()
                end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
                section_content = content[start:end]
                
                # Parse pipe table
                lines = section_content.strip().split('\n')
                headers = None
                
                for line in lines:
                    if line.startswith('|'):
                        cells = [c.strip() for c in line[1:-1].split('|')]
                        
                        # Skip separator lines
                        if all(set(c) <= {'-', ':'} for c in cells if c):
                            continue
                        
                        if headers is None:
                            headers = cells
                        else:
                            items.append({
                                headers[j]: cells[j] if j < len(cells) else ""
                                for j in range(len(headers))
                            })
        
        return items
    
    def get_goals(self) -> List[str]:
        """Get §G goals."""
        return self._spec.get("goals", [])
    
    def get_constraints(self) -> List[str]:
        """Get §C constraints."""
        return self._spec.get("constraints", [])
    
    def get_interfaces(self) -> List[str]:
        """Get §I interfaces."""
        return self._spec.get("interfaces", [])
    
    def get_invariants(self) -> List[str]:
        """Get §V invariants (hard constraints)."""
        return self._spec.get("invariants", [])
    
    def get_tasks(self) -> List[Dict[str, str]]:
        """Get §T tasks table."""
        return self._spec.get("tasks", [])
    
    def get_bugs(self) -> List[Dict[str, str]]:
        """Get §B bugs table."""
        return self._spec.get("bugs", [])
    
    def get_spec(self) -> Dict[str, Any]:
        """Get full spec."""
        return self._spec.copy()
    
    async def add_bug(
        self,
        description: str,
        source: str = "test_failure",
        status: str = "open"
    ) -> bool:
        """Add a bug entry to §B section."""
        # This would modify the SPEC.md file
        # For now, just add to in-memory spec
        self._spec["bugs"].append({
            "description": description,
            "source": source,
            "status": status
        })
        return True
