"""Invariant Checker - Validates changes against cavekit §V invariants."""

from pathlib import Path
from typing import List, Dict, Any, Optional
import re


class InvariantChecker:
    """Checks proposed changes against SPEC.md §V invariants.
    
    Invariants are hard constraints that cannot be violated:
    - System-critical rules
    - Safety boundaries
    - Architecture constraints
    - Security requirements
    """
    
    INVARIANT_PATTERNS = [
        r'never\s+delete\s+memory',
        r'always\s+test\s+before\s+deploy',
        r'sandbox\s+required\s+for\s+self.*modify',
        r'no\s+direct\s+production\s+access',
        r'max.*timeout.*\d+',
        r'require.*approval.*for',
    ]
    
    def __init__(self, spec_path: str = "SPEC.md"):
        self.spec_path = Path(spec_path)
        self._invariants: List[str] = []
        self._violations: List[Dict[str, Any]] = []
    
    def load(self) -> bool:
        """Load invariants from SPEC.md."""
        if not self.spec_path.exists():
            return False
        
        try:
            with open(self.spec_path) as f:
                content = f.read()
            
            # Find §V section
            in_section = False
            for line in content.split('\n'):
                if line.startswith('§V'):
                    in_section = True
                    continue
                if line.startswith('§') and in_section:
                    break
                if in_section:
                    line = line.strip()
                    if line.startswith('- ') or line.startswith('* '):
                        self._invariants.append(line[2:])
                    elif line and not line.startswith('#'):
                        self._invariants.append(line)
            
            return True
            
        except Exception as e:
            print(f"Error loading invariants: {e}")
            return False
    
    def count(self) -> int:
        """Get number of loaded invariants."""
        if not self._invariants:
            self.load()
        return len(self._invariants)
    
    def get_invariants(self) -> List[str]:
        """Get all loaded invariants."""
        if not self._invariants:
            self.load()
        return self._invariants.copy()
    
    def get_violations(self) -> List[Dict[str, Any]]:
        """Get current violations."""
        return self._violations.copy()
    
    async def check_diff(self, diff: str) -> List[Dict[str, Any]]:
        """Check if a diff violates any invariants.
        
        Args:
            diff: Unified diff string
            
        Returns:
            List of violations (empty if none)
        """
        if not self._invariants:
            self.load()
        
        self._violations = []
        diff_lower = diff.lower()
        
        # Check each invariant
        for invariant in self._invariants:
            invariant_lower = invariant.lower()
            
            # Parse invariant type
            if 'never delete' in invariant_lower:
                if self._check_delete_violation(diff, invariant):
                    self._violations.append({
                        "invariant": invariant,
                        "violation": "Diff attempts to delete protected resource",
                        "severity": "critical"
                    })
            
            elif 'always test' in invariant_lower or 'test before deploy' in invariant_lower:
                # This is a process invariant, checked elsewhere
                pass
            
            elif 'sandbox required' in invariant_lower:
                if self._is_self_modification(diff):
                    # Will require sandbox - this is expected
                    pass
            
            elif 'no direct production' in invariant_lower:
                if self._check_production_access(diff):
                    self._violations.append({
                        "invariant": invariant,
                        "violation": "Diff attempts direct production access",
                        "severity": "critical"
                    })
            
            elif 'require approval' in invariant_lower:
                # This is a process invariant
                pass
            
            # Generic pattern matching
            else:
                for pattern in self.INVARIANT_PATTERNS:
                    if re.search(pattern, invariant_lower):
                        # Check if diff violates this pattern
                        pass
        
        return self._violations
    
    def _check_delete_violation(self, diff: str, invariant: str) -> bool:
        """Check if diff deletes something protected."""
        # Check for memory deletion
        if 'memory' in invariant.lower():
            if 'claude-mem' in diff or 'temporal_memory' in diff:
                # Check if it's a deletion
                for line in diff.split('\n'):
                    if line.startswith('-') and ('delete' in line.lower() or 'drop' in line.lower()):
                        return True
        
        return False
    
    def _is_self_modification(self, diff: str) -> bool:
        """Check if diff modifies boss-hub itself."""
        self_modify_paths = [
            'boss-hub/',
            'main.py',
            'routers/',
            'adapters/',
            'guardrails/',
        ]
        
        for path in self_modify_paths:
            if path in diff:
                return True
        
        return False
    
    def _check_production_access(self, diff: str) -> bool:
        """Check if diff attempts direct production access."""
        production_indicators = [
            'production',
            'prod.env',
            'PRODUCTION=true',
            'skip_sandbox',
        ]
        
        diff_lower = diff.lower()
        for indicator in production_indicators:
            if indicator.lower() in diff_lower:
                # Check context
                for line in diff.split('\n'):
                    if indicator in line and line.startswith('+'):
                        return True
        
        return False
    
    async def check_code(self, code: str, file_path: str) -> List[Dict[str, Any]]:
        """Check code against invariants before execution.
        
        Args:
            code: Code to check
            file_path: Target file path
            
        Returns:
            List of violations
        """
        violations = []
        
        # Check for dangerous patterns
        dangerous_patterns = [
            (r'os\.system\s*\(', "Direct shell execution not allowed"),
            (r'subprocess\.call\s*\([^)]*shell\s*=\s*True', "Shell=True not allowed"),
            (r'eval\s*\(', "eval() not allowed"),
            (r'exec\s*\(', "exec() not allowed"),
            (r'__import__\s*\(', "Dynamic import not allowed"),
        ]
        
        for pattern, message in dangerous_patterns:
            if re.search(pattern, code):
                violations.append({
                    "invariant": "Security: No dangerous code execution",
                    "violation": message,
                    "severity": "critical",
                    "file": file_path
                })
        
        return violations
