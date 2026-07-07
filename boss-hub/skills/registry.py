"""Skill Registry - Local and remote skill management."""

import json
from pathlib import Path
from typing import Dict, List, Any, Optional
import subprocess
import asyncio
import httpx


class SkillRegistry:
    """Manages skills from ECC (local) and SkillX (remote).
    
    Skills are discoverable, installable capabilities that can be
    invoked by workers or the Boss Hub directly.
    """
    
    def __init__(
        self,
        ecc_path: str = "codes/everything-claude-code",
        skills_cache: str = "~/.boss-hub/skills",
        skillx_url: str = "https://skillx.sh/api"
    ):
        self.ecc_path = Path(ecc_path)
        self.skills_cache = Path(skills_cache).expanduser()
        self.skillx_url = skillx_url
        
        self._local_skills: Dict[str, Dict] = {}
        self._installed_skills: Dict[str, Dict] = {}
        self._index_path = self.skills_cache / "index.json"
    
    async def load_local_index(self) -> bool:
        """Load and index skills from ECC.
        
        ECC contains:
        - 48 agents
        - 182 skills
        - Rules, hooks, MCP configs
        """
        if not self.ecc_path.exists():
            print(f"ECC path not found: {self.ecc_path}")
            return False
        
        try:
            # Index agents
            agents_path = self.ecc_path / "agents"
            if agents_path.exists():
                for agent_file in agents_path.glob("**/*.md"):
                    skill_id = f"agent:{agent_file.stem}"
                    self._local_skills[skill_id] = {
                        "id": skill_id,
                        "type": "agent",
                        "name": agent_file.stem,
                        "path": str(agent_file),
                        "source": "ecc"
                    }
            
            # Index skills
            skills_path = self.ecc_path / "skills"
            if skills_path.exists():
                for skill_file in skills_path.glob("**/*.md"):
                    skill_id = f"skill:{skill_file.stem}"
                    self._local_skills[skill_id] = {
                        "id": skill_id,
                        "type": "skill",
                        "name": skill_file.stem,
                        "path": str(skill_file),
                        "source": "ecc"
                    }
            
            # Load cached index
            if self._index_path.exists():
                with open(self._index_path) as f:
                    cached = json.load(f)
                    self._installed_skills = cached.get("installed", {})
            
            return True
            
        except Exception as e:
            print(f"Error loading local index: {e}")
            return False
    
    async def search(
        self,
        query: str,
        source: str = "all",
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """Search for skills locally and/or remotely.
        
        Args:
            query: Search query
            source: 'local', 'remote', or 'all'
            limit: Maximum results
            
        Returns:
            List of matching skills
        """
        results = []
        query_lower = query.lower()
        
        # Search local
        if source in ["local", "all"]:
            for skill_id, skill in self._local_skills.items():
                if query_lower in skill.get("name", "").lower():
                    results.append(skill)
        
        # Search remote (SkillX)
        if source in ["remote", "all"]:
            remote_results = await self._search_skillx(query, limit)
            results.extend(remote_results)
        
        return results[:limit]
    
    async def _search_skillx(self, query: str, limit: int) -> List[Dict]:
        """Search SkillX marketplace."""
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    f"{self.skillx_url}/search",
                    json={"query": query, "limit": limit}
                )
                
                if response.status_code == 200:
                    data = response.json()
                    return [
                        {
                            "id": f"skillx:{s.get('slug')}",
                            "type": "skill",
                            "name": s.get("name", ""),
                            "description": s.get("description", ""),
                            "source": "skillx",
                            "rating": s.get("rating"),
                            "downloads": s.get("downloads")
                        }
                        for s in data.get("results", [])
                    ]
        except Exception as e:
            print(f"SkillX search error: {e}")
        
        return []
    
    async def install(self, skill_id: str) -> bool:
        """Install a skill from SkillX.
        
        Args:
            skill_id: Skill ID to install
            
        Returns:
            True if successful
        """
        if skill_id in self._local_skills:
            # Already available locally
            return True
        
        if not skill_id.startswith("skillx:"):
            return False
        
        slug = skill_id.replace("skillx:", "")
        
        try:
            # Use skillx CLI to install
            process = await asyncio.create_subprocess_exec(
                "skillx", "use", slug,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await process.communicate()
            
            if process.returncode == 0:
                self._installed_skills[skill_id] = {
                    "id": skill_id,
                    "installed_at": asyncio.get_event_loop().time()
                }
                await self._save_index()
                return True
            
        except Exception as e:
            print(f"Install error: {e}")
        
        return False
    
    async def validate(self, skill_id: str) -> Dict[str, Any]:
        """Validate a skill using ECC security-reviewer.
        
        Args:
            skill_id: Skill to validate
            
        Returns:
            Validation result
        """
        skill = self._local_skills.get(skill_id) or self._installed_skills.get(skill_id)
        
        if not skill:
            return {"valid": False, "error": "Skill not found"}
        
        # Run ECC security-reviewer agent
        skill_path = skill.get("path", "")
        
        try:
            process = await asyncio.create_subprocess_exec(
                "npx", "omc", "ask",
                f"Security review for skill at {skill_path}",
                "--agent", "security-reviewer",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            stdout, stderr = await process.communicate()
            
            return {
                "valid": process.returncode == 0,
                "output": stdout.decode(),
                "warnings": []
            }
            
        except Exception as e:
            return {"valid": False, "error": str(e)}
    
    async def get(self, skill_id: str) -> Optional[Dict[str, Any]]:
        """Get skill details by ID."""
        return self._local_skills.get(skill_id) or self._installed_skills.get(skill_id)
    
    async def list_installed(self) -> List[Dict[str, Any]]:
        """List all installed skills."""
        return list(self._installed_skills.values())
    
    async def list_local(self) -> List[Dict[str, Any]]:
        """List all local (ECC) skills."""
        return list(self._local_skills.values())
    
    async def uninstall(self, skill_id: str) -> bool:
        """Uninstall a skill."""
        if skill_id in self._installed_skills:
            del self._installed_skills[skill_id]
            await self._save_index()
            return True
        return False
    
    async def _save_index(self):
        """Save skill index to cache."""
        self.skills_cache.mkdir(parents=True, exist_ok=True)
        
        with open(self._index_path, 'w') as f:
            json.dump({
                "installed": self._installed_skills
            }, f, indent=2)
    
    def count_local(self) -> int:
        """Get count of local skills."""
        return len(self._local_skills)
    
    def count_installed(self) -> int:
        """Get count of installed skills."""
        return len(self._installed_skills)
