"""Git Manager - Auto-commit on every change + rollback capability."""

import subprocess
import os
import time
import json
from pathlib import Path
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, asdict
from datetime import datetime


@dataclass
class CommitInfo:
    """Information about a git commit."""
    hash: str
    message: str
    timestamp: float
    author: str
    files_changed: List[str]
    tags: List[str]
    branch: str


@dataclass
class RollbackInfo:
    """Information about a rollback operation."""
    from_commit: str
    to_commit: str
    reason: str
    timestamp: float
    files_affected: List[str]


class GitManager:
    """Manages git operations for auto-commit and rollback.
    
    Features:
    - Auto-commit on every file change
    - Tagged releases for upgrades
    - Rollback to any previous commit
    - Change history tracking
    - Diff generation for upgrades
    """
    
    def __init__(
        self,
        repo_path: str = ".",
        auto_commit: bool = True,
        commit_prefix: str = "[auto]",
        backup_branch: str = "backup"
    ):
        self.repo_path = Path(repo_path).resolve()
        self.auto_commit = auto_commit
        self.commit_prefix = commit_prefix
        self.backup_branch = backup_branch
        self._initialized = False
        self._last_commit_hash: Optional[str] = None
    
    async def initialize(self) -> bool:
        """Initialize git repository if not exists."""
        if self._check_git_repo():
            self._initialized = True
            self._last_commit_hash = self._get_head_hash()
            return True
        
        try:
            await self._run_git(["init"])
            await self._run_git(["config", "user.email", "boss@llm.ai"])
            await self._run_git(["config", "user.name", "Boss LLM"])
            
            # Create initial commit
            await self._run_git(["add", "."])
            await self._run_git(["commit", "-m", "Initial commit"])
            
            self._initialized = True
            self._last_commit_hash = self._get_head_hash()
            return True
            
        except Exception as e:
            print(f"Git initialization error: {e}")
            return False
    
    def _check_git_repo(self) -> bool:
        """Check if directory is a git repository."""
        git_dir = self.repo_path / ".git"
        return git_dir.exists()
    
    def _get_head_hash(self) -> Optional[str]:
        """Get current HEAD commit hash."""
        try:
            result = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=str(self.repo_path),
                capture_output=True,
                text=True,
                check=True
            )
            return result.stdout.strip()
        except subprocess.CalledProcessError:
            return None
    
    async def _run_git(self, args: List[str], check: bool = True) -> str:
        """Run a git command.
        
        Args:
            args: Git command arguments
            check: Whether to raise on error
            
        Returns:
            Command stdout
        """
        cmd = ["git"] + args
        result = subprocess.run(
            cmd,
            cwd=str(self.repo_path),
            capture_output=True,
            text=True,
            check=check
        )
        return result.stdout.strip()
    
    async def get_status(self) -> Dict[str, Any]:
        """Get repository status."""
        # Check for changes
        status_output = await self._run_git(["status", "--porcelain"])
        
        # Get branch
        branch = await self._run_git(["rev-parse", "--abbrev-ref", "HEAD"])
        
        # Get last commit
        last_commit = self._get_head_hash()
        
        # Parse status
        modified = []
        untracked = []
        
        for line in status_output.split("\n"):
            if line:
                status_code = line[:2]
                filename = line[3:].strip()
                
                if status_code == "??":
                    untracked.append(filename)
                else:
                    modified.append(filename)
        
        return {
            "branch": branch,
            "last_commit": last_commit,
            "modified_files": modified,
            "untracked_files": untracked,
            "is_clean": len(modified) == 0 and len(untracked) == 0,
            "auto_commit_enabled": self.auto_commit
        }
    
    async def auto_commit_changes(
        self,
        message: Optional[str] = None,
        tag: Optional[str] = None,
        files: Optional[List[str]] = None
    ) -> Optional[CommitInfo]:
        """Auto-commit all changes.
        
        Args:
            message: Commit message (auto-generated if None)
            tag: Optional tag to apply
            files: Specific files to commit (None = all)
            
        Returns:
            CommitInfo or None if no changes
        """
        if not self.auto_commit:
            return None
        
        status = await self.get_status()
        
        if status["is_clean"]:
            return None
        
        # Stage files
        if files:
            for f in files:
                await self._run_git(["add", f])
        else:
            await self._run_git(["add", "-A"])
        
        # Generate message
        if not message:
            changed = status["modified_files"] + status["untracked_files"]
            message = f"{self.commit_prefix} Changes to {len(changed)} files"
        
        # Commit
        await self._run_git(["commit", "-m", message])
        
        # Get commit info
        commit_hash = self._get_head_hash()
        
        # Tag if requested
        if tag:
            await self._run_git(["tag", "-a", tag, "-m", f"Tagged: {tag}"])
        
        # Update last commit
        self._last_commit_hash = commit_hash
        
        return CommitInfo(
            hash=commit_hash,
            message=message,
            timestamp=time.time(),
            author="Boss LLM",
            files_changed=status["modified_files"] + status["untracked_files"],
            tags=[tag] if tag else [],
            branch=status["branch"]
        )
    
    async def create_tag(self, tag_name: str, message: str) -> bool:
        """Create a git tag.
        
        Args:
            tag_name: Tag name
            message: Tag message
            
        Returns:
            True if successful
        """
        try:
            await self._run_git(["tag", "-a", tag_name, "-m", message])
            return True
        except Exception as e:
            print(f"Tag creation error: {e}")
            return False
    
    async def get_commits(
        self,
        limit: int = 50,
        branch: Optional[str] = None
    ) -> List[CommitInfo]:
        """Get commit history.
        
        Args:
            limit: Maximum commits to return
            branch: Branch to get commits from
            
        Returns:
            List of CommitInfo
        """
        try:
            format_str = "%H|%s|%ct|%an"
            cmd = ["log", f"--format={format_str}", f"-{limit}"]
            
            if branch:
                cmd.append(branch)
            
            output = await self._run_git(cmd)
            
            commits = []
            for line in output.split("\n"):
                if not line:
                    continue
                
                parts = line.split("|")
                if len(parts) >= 4:
                    commits.append(CommitInfo(
                        hash=parts[0],
                        message=parts[1],
                        timestamp=float(parts[2]),
                        author=parts[3],
                        files_changed=[],
                        tags=[],
                        branch=branch or "HEAD"
                    ))
            
            return commits
            
        except Exception as e:
            print(f"Get commits error: {e}")
            return []
    
    async def get_diff(
        self,
        from_commit: str,
        to_commit: str = "HEAD"
    ) -> str:
        """Get diff between two commits.
        
        Args:
            from_commit: Starting commit
            to_commit: Ending commit
            
        Returns:
            Unified diff string
        """
        try:
            return await self._run_git(
                ["diff", f"{from_commit}..{to_commit}"]
            )
        except Exception as e:
            print(f"Diff error: {e}")
            return ""
    
    async def rollback(
        self,
        target_commit: str,
        reason: str = "Rollback",
        create_backup: bool = True
    ) -> RollbackInfo:
        """Rollback to a previous commit.
        
        Args:
            target_commit: Commit hash to rollback to
            reason: Reason for rollback
            create_backup: Whether to create backup branch
            
        Returns:
            RollbackInfo
        """
        current_hash = self._get_head_hash()
        
        # Create backup branch
        if create_backup:
            backup_name = f"{self.backup_branch}-{int(time.time())}"
            await self._run_git(["branch", backup_name])
        
        # Get files that will be affected
        diff = await self.get_diff(target_commit, current_hash)
        files = self._parse_files_from_diff(diff)
        
        # Reset to target
        await self._run_git(["reset", "--hard", target_commit])
        
        # Record rollback
        rollback = RollbackInfo(
            from_commit=current_hash,
            to_commit=target_commit,
            reason=reason,
            timestamp=time.time(),
            files_affected=files
        )
        
        return rollback
    
    async def soft_rollback(
        self,
        target_commit: str,
        reason: str = "Soft rollback"
    ) -> RollbackInfo:
        """Soft rollback (keeps changes in working directory).
        
        Args:
            target_commit: Commit hash to rollback to
            reason: Reason for rollback
            
        Returns:
            RollbackInfo
        """
        current_hash = self._get_head_hash()
        
        # Get files that will be affected
        diff = await self.get_diff(target_commit, current_hash)
        files = self._parse_files_from_diff(diff)
        
        # Soft reset
        await self._run_git(["reset", "--soft", target_commit])
        
        return RollbackInfo(
            from_commit=current_hash,
            to_commit=target_commit,
            reason=reason,
            timestamp=time.time(),
            files_affected=files
        )
    
    async def get_commit_by_tag(self, tag: str) -> Optional[str]:
        """Get commit hash for a tag.
        
        Args:
            tag: Tag name
            
        Returns:
            Commit hash or None
        """
        try:
            return await self._run_git(["rev-list", "-n", "1", tag])
        except Exception:
            return None
    
    async def list_tags(self) -> List[str]:
        """List all tags.
        
        Returns:
            List of tag names
        """
        try:
            output = await self._run_git(["tag", "-l"])
            return [t for t in output.split("\n") if t]
        except Exception:
            return []
    
    async def stash(
        self,
        message: Optional[str] = None
    ) -> bool:
        """Stash current changes.
        
        Args:
            message: Stash message
            
        Returns:
            True if successful
        """
        try:
            cmd = ["stash", "push"]
            if message:
                cmd.extend(["-m", message])
            await self._run_git(cmd)
            return True
        except Exception as e:
            print(f"Stash error: {e}")
            return False
    
    async def pop_stash(self) -> bool:
        """Pop latest stash.
        
        Returns:
            True if successful
        """
        try:
            await self._run_git(["stash", "pop"])
            return True
        except Exception as e:
            print(f"Pop stash error: {e}")
            return False
    
    async def create_branch(self, name: str, from_commit: Optional[str] = None) -> bool:
        """Create a new branch.
        
        Args:
            name: Branch name
            from_commit: Starting commit (None = current)
            
        Returns:
            True if successful
        """
        try:
            cmd = ["branch", name]
            if from_commit:
                cmd.append(from_commit)
            await self._run_git(cmd)
            return True
        except Exception as e:
            print(f"Branch creation error: {e}")
            return False
    
    async def switch_branch(self, name: str) -> bool:
        """Switch to a branch.
        
        Args:
            name: Branch name
            
        Returns:
            True if successful
        """
        try:
            await self._run_git(["checkout", name])
            return True
        except Exception as e:
            print(f"Branch switch error: {e}")
            return False
    
    def _parse_files_from_diff(self, diff: str) -> List[str]:
        """Parse changed files from a diff."""
        files = set()
        for line in diff.split("\n"):
            if line.startswith("--- a/"):
                files.add(line[6:])
            elif line.startswith("+++ b/"):
                files.add(line[6:])
        return list(files)
    
    async def save_state(self, path: str) -> bool:
        """Save current repository state to JSON.
        
        Args:
            path: File path to save state
            
        Returns:
            True if successful
        """
        try:
            status = await self.get_status()
            commits = await self.get_commits(limit=10)
            tags = await self.list_tags()
            
            state = {
                "timestamp": time.time(),
                "status": status,
                "recent_commits": [asdict(c) for c in commits],
                "tags": tags
            }
            
            with open(path, "w") as f:
                json.dump(state, f, indent=2)
            
            return True
        except Exception as e:
            print(f"Save state error: {e}")
            return False
    
    def is_auto_commit_enabled(self) -> bool:
        """Check if auto-commit is enabled."""
        return self.auto_commit
