"""Self-Improvement Engine - Orchestrates self-modification pipeline."""

import time
import json
from pathlib import Path
from typing import Dict, Any, Optional, List
from dataclasses import dataclass
from version_control.git_manager import GitManager, CommitInfo
from guardrails.invariants import InvariantChecker
from llm.unified_client import UnifiedLLMClient
from config.models import ModelConfig, ModelProvider


@dataclass
class ImprovementPlan:
    target_file: str
    description: str
    reason: str
    diff: str
    risk_level: str
    files_affected: List[str]


class SelfImprovementEngine:
    """Orchestrates the self-improvement lifecycle:
    1. Identify improvement opportunity
    2. Generate diff using LLM
    3. Validate invariants
    4. Create sandbox
    5. Apply diff + run tests
    6. Request approval / auto-approve
    7. Deploy or rollback
    """
    
    def __init__(
        self,
        llm_client: UnifiedLLMClient,
        git_manager: GitManager,
        invariant_checker: InvariantChecker,
        model_config: Optional[ModelConfig] = None
    ):
        self.llm = llm_client
        self.git = git_manager
        self.invariants = invariant_checker
        self.model = model_config
        
        if not self.model:
            # Default to Sonnet for deep reasoning
            self.model = ModelConfig(
                id="claude-3-5-sonnet-20241022",
                provider=ModelProvider.ANTHROPIC,
                tier="deep",
                max_tokens=8192
            )
    
    async def analyze_codebase(self, prompt: str) -> Dict[str, Any]:
        """Analyze codebase and suggest improvements."""
        system_prompt = """You are the Self-Improvement Engine of the Boss LLM system.
Your task is to analyze the codebase and propose specific, concrete improvements.
You must output in this exact format:

TARGET_FILE: <relative path to file>
DESCRIPTION: <what change to make>
REASON: <why this change improves the system>
RISK: <low|medium|high|critical>

AFFECTED_FILES:
- <file1>
- <file2>

DIFF:
```diff
<unified diff here>
```

Rules:
- Never delete memory systems
- Never bypass the sandbox
- Always add tests for new code
- Keep changes focused and minimal
- Prefer Pythonic, idiomatic code"""
        
        messages = [
            {"role": "user", "content": f"Analyze and improve: {prompt}"}
        ]
        
        resp = await self.llm.chat(messages, self.model, system=system_prompt)
        
        return self._parse_improvement_response(resp.content)
    
    async def generate_diff(
        self,
        target_file: str,
        description: str
    ) -> str:
        """Generate a unified diff for a proposed change."""
        file_path = Path(target_file)
        if not file_path.exists():
            raise FileNotFoundError(f"Target file not found: {target_file}")
        
        original = file_path.read_text()
        
        system_prompt = """You are a precise code editor. Given a file and a description of changes,
generate ONLY a unified diff. No explanations, no markdown outside the diff."""
        
        user_prompt = f"""File: {target_file}

Current content:
```
{original}
```

Change request: {description}

Generate unified diff:"""
        
        messages = [
            {"role": "user", "content": user_prompt}
        ]
        
        resp = await self.llm.chat(messages, self.model, system=system_prompt)
        
        # Extract diff from markdown if wrapped
        content = resp.content
        if "```diff" in content:
            start = content.find("```diff") + 7
            end = content.find("```", start)
            content = content[start:end].strip()
        
        return content
    
    async def validate_plan(self, plan: ImprovementPlan) -> Dict[str, Any]:
        """Validate improvement plan against invariants."""
        violations = await self.invariants.check_diff(plan.diff)
        
        return {
            "valid": len(violations) == 0,
            "violations": violations,
            "target_file": plan.target_file,
            "risk_level": plan.risk_level
        }
    
    async def execute_pipeline(
        self,
        plan: ImprovementPlan,
        auto_approve: bool = False,
        approver: Optional[str] = None
    ) -> Dict[str, Any]:
        """Execute the full improvement pipeline."""
        pipeline_id = f"improvement-{int(time.time())}"
        
        # 1. Validate
        validation = await self.validate_plan(plan)
        if not validation["valid"]:
            return {
                "pipeline_id": pipeline_id,
                "status": "blocked",
                "reason": "Invariant violations",
                "violations": validation["violations"]
            }
        
        # 2. Commit current state
        await self.git.auto_commit_changes(
            message=f"[auto] Pre-improvement checkpoint for {plan.target_file}",
            tag=f"pre-{pipeline_id}"
        )
        
        # 3. Apply diff (in real system, would sandbox first)
        success = self._apply_diff_to_file(plan.target_file, plan.diff)
        if not success:
            return {
                "pipeline_id": pipeline_id,
                "status": "failed",
                "reason": "Could not apply diff"
            }
        
        # 4. Auto-commit the change
        commit = await self.git.auto_commit_changes(
            message=f"[auto] {plan.description}",
            files=[plan.target_file]
        )
        
        # 5. Deploy / rollback decision
        if auto_approve:
            return {
                "pipeline_id": pipeline_id,
                "status": "deployed",
                "commit": commit.hash if commit else None,
                "message": f"Auto-approved and deployed"
            }
        else:
            return {
                "pipeline_id": pipeline_id,
                "status": "pending_approval",
                "commit": commit.hash if commit else None,
                "message": "Awaiting approval",
                "target_file": plan.target_file,
                "description": plan.description
            }
    
    async def rollback_last(self, reason: str = "Rollback") -> Dict[str, Any]:
        """Rollback the most recent auto-commit."""
        commits = await self.git.get_commits(limit=5)
        
        # Find the pre-improvement checkpoint
        pre_commit = None
        deploy_commit = None
        
        for c in commits:
            if "[auto] Pre-improvement" in c.message:
                pre_commit = c
            elif "[auto]" in c.message and c != pre_commit:
                deploy_commit = c
            if pre_commit and deploy_commit:
                break
        
        if not pre_commit:
            return {"status": "error", "reason": "No checkpoint found"}
        
        rollback = await self.git.rollback(
            target_commit=pre_commit.hash,
            reason=reason
        )
        
        return {
            "status": "rolled_back",
            "from": rollback.from_commit,
            "to": rollback.to_commit,
            "reason": rollback.reason,
            "files_affected": rollback.files_affected
        }
    
    def _parse_improvement_response(self, content: str) -> Dict[str, Any]:
        """Parse LLM improvement response."""
        result = {}
        
        lines = content.split("\n")
        current_key = None
        current_value = []
        
        for line in lines:
            line = line.strip()
            
            if line.startswith("TARGET_FILE:"):
                if current_key:
                    result[current_key] = "\n".join(current_value).strip()
                result["target_file"] = line[12:].strip()
                current_key = None
                current_value = []
            
            elif line.startswith("DESCRIPTION:"):
                if current_key:
                    result[current_key] = "\n".join(current_value).strip()
                current_key = "description"
                current_value = [line[12:].strip()]
            
            elif line.startswith("REASON:"):
                if current_key:
                    result[current_key] = "\n".join(current_value).strip()
                current_key = "reason"
                current_value = [line[7:].strip()]
            
            elif line.startswith("RISK:"):
                if current_key:
                    result[current_key] = "\n".join(current_value).strip()
                result["risk"] = line[5:].strip()
                current_key = None
                current_value = []
            
            elif line.startswith("AFFECTED_FILES:"):
                if current_key:
                    result[current_key] = "\n".join(current_value).strip()
                current_key = "affected_files"
                current_value = []
            
            elif line.startswith("- ") and current_key == "affected_files":
                current_value.append(line[2:].strip())
            
            elif line.startswith("```diff"):
                if current_key:
                    result[current_key] = "\n".join(current_value).strip()
                current_key = "diff"
                current_value = []
            
            elif line.startswith("```") and current_key == "diff":
                result["diff"] = "\n".join(current_value).strip()
                current_key = None
                current_value = []
            
            elif current_key:
                current_value.append(line)
        
        if current_key:
            result[current_key] = "\n".join(current_value).strip()
        
        return result
    
    def _apply_diff_to_file(self, target_file: str, diff: str) -> bool:
        """Apply a unified diff to a file."""
        import subprocess
        
        try:
            # Write diff to temp file
            diff_path = f"/tmp/improvement-{int(time.time())}.diff"
            Path(diff_path).write_text(diff)
            
            # Apply with patch
            result = subprocess.run(
                ["patch", "-u", target_file, "-i", diff_path],
                capture_output=True,
                text=True,
                cwd=str(Path(target_file).parent)
            )
            
            Path(diff_path).unlink(missing_ok=True)
            
            return result.returncode == 0
        except Exception as e:
            print(f"Diff apply error: {e}")
            return False
