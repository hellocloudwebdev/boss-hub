"""Backup and restore utilities for memory systems.

Supports:
- Temporal memory (SQLite/ChromaDB) backup to tar.gz
- Structural memory (graph.json) backup
- Declarative memory (SPEC.md) backup
- Full system backup including all memory layers
- Restore from backup archive
- Scheduled backup with retention policy
"""

import json
import tarfile
import shutil
import time
import os
from pathlib import Path
from typing import Optional, Dict, Any, List
from datetime import datetime
import asyncio
import logging


logger = logging.getLogger("boss_hub.backup")


class MemoryBackup:
    """Handles backup and restore of all memory systems.
    
    Backup structure:
        backup_YYYYMMDD_HHMMSS/
            temporal/
                chroma/          # ChromaDB files
                observations.json  # Serialized observations
            structural/
                graph.json       # NetworkX graph
            declarative/
                SPEC.md          # Invariants and goals
            metadata.json         # Backup metadata
    """
    
    def __init__(
        self,
        temporal_path: Optional[str] = None,
        structural_path: Optional[str] = None,
        declarative_path: Optional[str] = None,
        backup_dir: str = "backups",
        retention_days: int = 30
    ):
        self.temporal_path = temporal_path
        self.structural_path = structural_path
        self.declarative_path = declarative_path
        self.backup_dir = Path(backup_dir)
        self.retention_days = retention_days
        
        self.backup_dir.mkdir(parents=True, exist_ok=True)
    
    async def backup(self, label: Optional[str] = None) -> Dict[str, Any]:
        """Create a full backup of all memory systems.
        
        Args:
            label: Optional label for the backup (e.g. "pre-upgrade")
            
        Returns:
            Backup metadata dict
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"backup_{timestamp}"
        if label:
            backup_name += f"_{label}"
        
        backup_path = self.backup_dir / backup_name
        backup_path.mkdir(parents=True, exist_ok=True)
        
        files_backed = []
        errors = []
        
        # Temporal memory
        temporal_dir = backup_path / "temporal"
        temporal_dir.mkdir(exist_ok=True)
        if self.temporal_path and Path(self.temporal_path).exists():
            try:
                temporal_src = Path(self.temporal_path)
                if temporal_src.is_dir():
                    shutil.copytree(temporal_src, temporal_dir / "data", dirs_exist_ok=True)
                else:
                    shutil.copy2(temporal_src, temporal_dir / temporal_src.name)
                files_backed.append("temporal")
            except Exception as e:
                errors.append(f"temporal: {e}")
                logger.error(f"Temporal backup failed: {e}")
        
        # Structural memory
        structural_dir = backup_path / "structural"
        structural_dir.mkdir(exist_ok=True)
        if self.structural_path and Path(self.structural_path).exists():
            try:
                shutil.copy2(self.structural_path, structural_dir / "graph.json")
                files_backed.append("structural")
            except Exception as e:
                errors.append(f"structural: {e}")
                logger.error(f"Structural backup failed: {e}")
        
        # Declarative memory
        declarative_dir = backup_path / "declarative"
        declarative_dir.mkdir(exist_ok=True)
        if self.declarative_path and Path(self.declarative_path).exists():
            try:
                shutil.copy2(self.declarative_path, declarative_dir / "SPEC.md")
                files_backed.append("declarative")
            except Exception as e:
                errors.append(f"declarative: {e}")
                logger.error(f"Declarative backup failed: {e}")
        
        # Metadata
        metadata = {
            "timestamp": time.time(),
            "datetime": timestamp,
            "label": label,
            "files_backed": files_backed,
            "errors": errors,
            "version": "1.0"
        }
        
        metadata_path = backup_path / "metadata.json"
        with open(metadata_path, "w") as f:
            json.dump(metadata, f, indent=2)
        
        # Create archive
        archive_path = self.backup_dir / f"{backup_name}.tar.gz"
        with tarfile.open(archive_path, "w:gz") as tar:
            tar.add(backup_path, arcname=backup_name)
        
        # Clean up temp dir
        shutil.rmtree(backup_path)
        
        # Clean old backups
        await self._cleanup_old_backups()
        
        logger.info(f"Backup created: {archive_path}")
        
        return {
            "archive": str(archive_path),
            "metadata": metadata,
            "size_bytes": archive_path.stat().st_size
        }
    
    async def restore(self, archive_path: str, dry_run: bool = False) -> Dict[str, Any]:
        """Restore memory systems from backup archive.
        
        Args:
            archive_path: Path to tar.gz backup archive
            dry_run: If True, only validate without restoring
            
        Returns:
            Restore result dict
        """
        archive = Path(archive_path)
        if not archive.exists():
            raise FileNotFoundError(f"Backup archive not found: {archive}")
        
        # Extract to temp
        temp_dir = self.backup_dir / f"restore_{int(time.time())}"
        temp_dir.mkdir(parents=True, exist_ok=True)
        
        restored = []
        errors = []
        
        try:
            with tarfile.open(archive, "r:gz") as tar:
                tar.extractall(temp_dir)
            
            # Find extracted directory
            extracted = list(temp_dir.iterdir())
            if not extracted:
                raise ValueError("Empty backup archive")
            
            backup_root = extracted[0]
            
            # Validate metadata
            metadata_path = backup_root / "metadata.json"
            if metadata_path.exists():
                with open(metadata_path) as f:
                    metadata = json.load(f)
            else:
                metadata = {"timestamp": 0}
            
            if dry_run:
                return {
                    "status": "validated",
                    "metadata": metadata,
                    "dry_run": True
                }
            
            # Restore temporal
            temporal_src = backup_root / "temporal"
            if temporal_src.exists() and self.temporal_path:
                try:
                    temporal_dst = Path(self.temporal_path)
                    temporal_dst.parent.mkdir(parents=True, exist_ok=True)
                    if temporal_src.is_dir():
                        if temporal_dst.exists():
                            shutil.rmtree(temporal_dst)
                        shutil.copytree(temporal_src, temporal_dst)
                    restored.append("temporal")
                except Exception as e:
                    errors.append(f"temporal: {e}")
            
            # Restore structural
            structural_src = backup_root / "structural" / "graph.json"
            if structural_src.exists() and self.structural_path:
                try:
                    shutil.copy2(structural_src, self.structural_path)
                    restored.append("structural")
                except Exception as e:
                    errors.append(f"structural: {e}")
            
            # Restore declarative
            declarative_src = backup_root / "declarative" / "SPEC.md"
            if declarative_src.exists() and self.declarative_path:
                try:
                    shutil.copy2(declarative_src, self.declarative_path)
                    restored.append("declarative")
                except Exception as e:
                    errors.append(f"declarative: {e}")
            
            logger.info(f"Restored: {restored}")
            
            return {
                "status": "restored",
                "restored": restored,
                "errors": errors,
                "metadata": metadata
            }
            
        finally:
            # Cleanup temp
            if temp_dir.exists():
                shutil.rmtree(temp_dir)
    
    async def list_backups(self) -> List[Dict[str, Any]]:
        """List available backups with metadata."""
        backups = []
        
        for archive in sorted(self.backup_dir.glob("backup_*.tar.gz"), reverse=True):
            stat = archive.stat()
            backups.append({
                "name": archive.stem,
                "path": str(archive),
                "size_bytes": stat.st_size,
                "created": stat.st_mtime,
                "date": datetime.fromtimestamp(stat.st_mtime).isoformat()
            })
        
        return backups
    
    async def _cleanup_old_backups(self):
        """Remove backups older than retention_days."""
        cutoff = time.time() - (self.retention_days * 24 * 3600)
        
        for archive in self.backup_dir.glob("backup_*.tar.gz"):
            if archive.stat().st_mtime < cutoff:
                archive.unlink()
                logger.info(f"Deleted old backup: {archive.name}")


class BackupScheduler:
    """Schedule automatic backups at intervals.
    
    Usage:
        scheduler = BackupScheduler(backup, interval_hours=24)
        await scheduler.start()
    """
    
    def __init__(
        self,
        backup: MemoryBackup,
        interval_hours: float = 24,
        label: str = "scheduled"
    ):
        self.backup = backup
        self.interval_seconds = interval_hours * 3600
        self.label = label
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._last_backup: Optional[Dict] = None
    
    async def start(self):
        """Start scheduled backups."""
        if self._running:
            return
        
        self._running = True
        self._task = asyncio.create_task(self._backup_loop())
        logger.info(f"Backup scheduler started (interval: {self.interval_seconds/3600:.1f}h)")
    
    async def stop(self):
        """Stop scheduled backups."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
    
    async def _backup_loop(self):
        """Background backup loop."""
        while self._running:
            try:
                result = await self.backup.backup(label=self.label)
                self._last_backup = result
                logger.info(f"Scheduled backup completed: {result['archive']}")
            except Exception as e:
                logger.error(f"Scheduled backup failed: {e}")
            
            # Wait for next interval
            await asyncio.sleep(self.interval_seconds)
    
    def get_status(self) -> Dict[str, Any]:
        """Get scheduler status."""
        return {
            "running": self._running,
            "interval_hours": self.interval_seconds / 3600,
            "last_backup": self._last_backup
        }
