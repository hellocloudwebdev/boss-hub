"""ECC Agent Discovery - Scans and catalogs agents from everything-claude-code."""

import json
from pathlib import Path
from typing import Dict, List, Any, Optional
import yaml
from dataclasses import dataclass


@dataclass
class AgentSpec:
    id: str
    name: str
    description: str
    path: Path
    roles: List[str]
    tools: List[str]
    compatibility: List[str]  # claude, codex, openagent, etc.
    prompt_template: Optional[str] = None
    tags: List[str] = None


class AgentDiscovery:
    """Discovers and catalogs ECC agents for runtime invocation.
    
    ECC agents are stored as .md files under:
    - agents/    (specialist personas)
    - hooks/     (pre/post action triggers)
    - skills/    (reusable capabilities)
    - rules/     (style and safety rules)
    """
    
    def __init__(self, ecc_path: str = "codes/everything-claude-code"):
        self.ecc_path = Path(ecc_path)
        self._agents: Dict[str, AgentSpec] = {}
        self._index_path = self.ecc_path / ".ecc-index.json"
    
    async def scan(self) -> Dict[str, List[AgentSpec]]:
        """Scan ECC repository for all agents.
        
        Returns:
            Dict keyed by category: agents, hooks, skills, rules
        """
        if not self.ecc_path.exists():
            print(f"ECC path not found: {self.ecc_path}")
            return {}
        
        result = {
            "agents": [],
            "hooks": [],
            "skills": [],
            "rules": []
        }
        
        # Scan agents directory
        agents_dir = self.ecc_path / "agents"
        if agents_dir.exists():
            for md_file in agents_dir.rglob("*.md"):
                spec = self._parse_agent_file(md_file)
                if spec:
                    self._agents[spec.id] = spec
                    result["agents"].append(spec)
        
        # Scan hooks
        hooks_dir = self.ecc_path / "hooks"
        if hooks_dir.exists():
            for md_file in hooks_dir.rglob("*.md"):
                spec = self._parse_agent_file(md_file, category="hook")
                if spec:
                    self._agents[spec.id] = spec
                    result["hooks"].append(spec)
        
        # Scan skills
        skills_dir = self.ecc_path / "skills"
        if skills_dir.exists():
            for md_file in skills_dir.rglob("*.md"):
                spec = self._parse_agent_file(md_file, category="skill")
                if spec:
                    self._agents[spec.id] = spec
                    result["skills"].append(spec)
        
        # Scan rules
        rules_dir = self.ecc_path / "rules"
        if rules_dir.exists():
            for md_file in rules_dir.rglob("*.md"):
                spec = self._parse_agent_file(md_file, category="rule")
                if spec:
                    self._agents[spec.id] = spec
                    result["rules"].append(spec)
        
        await self._save_index()
        
        return result
    
    def _parse_agent_file(
        self,
        file_path: Path,
        category: str = "agent"
    ) -> Optional[AgentSpec]:
        """Parse an ECC markdown file for agent specification."""
        content = file_path.read_text(encoding="utf-8")
        
        # Extract YAML frontmatter
        if content.startswith("---"):
            parts = content.split("---", 2)
            if len(parts) >= 3:
                try:
                    frontmatter = yaml.safe_load(parts[1])
                except yaml.YAMLError:
                    frontmatter = {}
                body = parts[2].strip()
            else:
                frontmatter = {}
                body = content
        else:
            frontmatter = {}
            body = content
        
        # Build ID from path
        rel_path = file_path.relative_to(self.ecc_path)
        agent_id = f"ecc:{category}:{file_path.stem}"
        
        return AgentSpec(
            id=agent_id,
            name=frontmatter.get("name", file_path.stem),
            description=frontmatter.get("description", ""),
            path=file_path,
            roles=frontmatter.get("roles", []),
            tools=frontmatter.get("tools", []),
            compatibility=frontmatter.get("compatibility", ["claude", "codex", "openagent"]),
            prompt_template=body,
            tags=frontmatter.get("tags", [])
        )
    
    async def _save_index(self):
        """Save agent index to JSON."""
        index = {
            agent_id: {
                "id": a.id,
                "name": a.name,
                "description": a.description,
                "roles": a.roles,
                "tools": a.tools,
                "compatibility": a.compatibility,
                "tags": a.tags,
                "path": str(a.path)
            }
            for agent_id, a in self._agents.items()
        }
        
        with open(self._index_path, "w") as f:
            json.dump(index, f, indent=2)
    
    def get(self, agent_id: str) -> Optional[AgentSpec]:
        """Get agent by ID."""
        return self._agents.get(agent_id)
    
    def find_by_role(self, role: str) -> List[AgentSpec]:
        """Find agents matching a role."""
        return [
            a for a in self._agents.values()
            if role.lower() in [r.lower() for r in a.roles]
        ]
    
    def find_by_tool(self, tool: str) -> List[AgentSpec]:
        """Find agents with a specific tool."""
        return [
            a for a in self._agents.values()
            if tool.lower() in [t.lower() for t in a.tools]
        ]
    
    def find_compatible(self, harness: str) -> List[AgentSpec]:
        """Find agents compatible with a harness."""
        return [
            a for a in self._agents.values()
            if harness.lower() in [c.lower() for c in a.compatibility]
        ]
    
    def get_prompt(self, agent_id: str, variables: Optional[Dict[str, str]] = None) -> str:
        """Get agent prompt template, optionally with variable substitution."""
        agent = self._agents.get(agent_id)
        if not agent:
            return ""
        
        prompt = agent.prompt_template or ""
        
        if variables:
            for key, value in variables.items():
                prompt = prompt.replace(f"{{{key}}}", value)
        
        return prompt
    
    def list_all(self) -> List[AgentSpec]:
        """List all discovered agents."""
        return list(self._agents.values())
    
    def count(self) -> int:
        """Count total agents."""
        return len(self._agents)
