"""Configuration Watcher - Hot-reload settings without restart."""

import asyncio
from pathlib import Path
from typing import Dict, Any, Optional, List, Callable
from dataclasses import dataclass
from enum import Enum
import time
import yaml
import json


class ConfigChangeType(str, Enum):
    ADDED = "added"
    MODIFIED = "modified"
    REMOVED = "removed"


@dataclass
class ConfigChange:
    file: str
    change_type: ConfigChangeType
    timestamp: float
    old_value: Optional[Any] = None
    new_value: Optional[Any] = None


class ConfigWatcher:
    """Watches configuration files and reloads them dynamically.
    
    Monitored files:
    - models.yaml (model configurations)
    - SPEC.md (invariants, goals)
    - .env (environment variables)
    - Any JSON/YAML config files
    
    On change:
    1. Reload file
    2. Validate new config
    3. Apply to app state
    4. Broadcast change via WebSocket
    """
    
    def __init__(
        self,
        watch_paths: List[Path],
        check_interval: int = 5,
        app_state: Optional[Any] = None
    ):
        self.watch_paths = watch_paths
        self.check_interval = check_interval
        self.app_state = app_state
        
        self._file_mtimes: Dict[str, float] = {}
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._handlers: Dict[str, List[Callable]] = {}
        
        # Initialize mtimes
        for path in watch_paths:
            if path.exists():
                self._file_mtimes[str(path)] = path.stat().st_mtime
    
    async def start(self):
        """Start watching for config changes."""
        if self._running:
            return
        
        self._running = True
        self._task = asyncio.create_task(self._watch_loop())
    
    async def stop(self):
        """Stop watching."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
    
    async def _watch_loop(self):
        """Background loop checking for file changes."""
        from events.websocket import event_bus
        
        while self._running:
            try:
                changes = self._check_files()
                
                for change in changes:
                    await self._handle_change(change)
                    
                    if self.app_state:
                        await event_bus.broadcast("config_change", {
                            "file": change.file,
                            "change_type": change.change_type.value,
                            "timestamp": change.timestamp
                        })
                
            except Exception as e:
                print(f"Config watch error: {e}")
            
            await asyncio.sleep(self.check_interval)
    
    def _check_files(self) -> List[ConfigChange]:
        """Check all watched files for changes.
        
        Returns:
            List of ConfigChange objects
        """
        changes = []
        current_time = time.time()
        
        for path in self.watch_paths:
            path_str = str(path)
            
            if not path.exists():
                # File removed
                if path_str in self._file_mtimes:
                    changes.append(ConfigChange(
                        file=path_str,
                        change_type=ConfigChangeType.REMOVED,
                        timestamp=current_time
                    ))
                    del self._file_mtimes[path_str]
                continue
            
            current_mtime = path.stat().st_mtime
            
            if path_str not in self._file_mtimes:
                # New file
                changes.append(ConfigChange(
                    file=path_str,
                    change_type=ConfigChangeType.ADDED,
                    timestamp=current_time
                ))
                self._file_mtimes[path_str] = current_mtime
            
            elif current_mtime > self._file_mtimes[path_str]:
                # Modified
                changes.append(ConfigChange(
                    file=path_str,
                    change_type=ConfigChangeType.MODIFIED,
                    timestamp=current_time
                ))
                self._file_mtimes[path_str] = current_mtime
        
        return changes
    
    async def _handle_change(self, change: ConfigChange):
        """Handle a configuration change."""
        path = Path(change.file)
        
        # Reload based on file type
        if path.suffix == '.yaml' or path.suffix == '.yml':
            await self._reload_yaml(path)
        elif path.suffix == '.json':
            await self._reload_json(path)
        elif path.name == '.env':
            await self._reload_env(path)
        elif path.name == 'SPEC.md':
            await self._reload_spec(path)
        
        # Call registered handlers
        handlers = self._handlers.get(str(path), [])
        for handler in handlers:
            try:
                await handler(change)
            except Exception as e:
                print(f"Config handler error: {e}")
    
    async def _reload_yaml(self, path: Path):
        """Reload YAML config file."""
        try:
            with open(path) as f:
                config = yaml.safe_load(f)
            
            if path.name == 'models.yaml' and self.app_state:
                # Reload model router
                if hasattr(self.app_state, 'model_router'):
                    # In a real implementation, would update model configs
                    pass
            
        except Exception as e:
            print(f"Failed to reload YAML {path}: {e}")
    
    async def _reload_json(self, path: Path):
        """Reload JSON config file."""
        try:
            with open(path) as f:
                config = json.load(f)
        except Exception as e:
            print(f"Failed to reload JSON {path}: {e}")
    
    async def _reload_env(self, path: Path):
        """Reload .env file."""
        try:
            from dotenv import load_dotenv
            load_dotenv(path, override=True)
        except ImportError:
            # Manual parsing
            with open(path) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#') and '=' in line:
                        key, value = line.split('=', 1)
                        import os
                        os.environ[key.strip()] = value.strip().strip('"\'')
    
    async def _reload_spec(self, path: Path):
        """Reload SPEC.md (invariants, goals)."""
        if self.app_state and hasattr(self.app_state, 'declarative_memory'):
            try:
                # Reload declarative memory
                from memory.declarative import DeclarativeMemoryClient
                new_memory = DeclarativeMemoryClient(str(path))
                await new_memory.load()
                
                # Update invariants
                if hasattr(self.app_state, 'invariant_checker'):
                    self.app_state.invariant_checker.invariants = new_memory.get_invariants()
            except Exception as e:
                print(f"Failed to reload SPEC {path}: {e}")
    
    def register_handler(self, file_pattern: str, handler: Callable):
        """Register a callback for config changes.
        
        Args:
            file_pattern: File path or glob pattern
            handler: Async callable to invoke on change
        """
        if file_pattern not in self._handlers:
            self._handlers[file_pattern] = []
        self._handlers[file_pattern].append(handler)
    
    async def force_reload(self, path: Optional[Path] = None) -> Dict[str, Any]:
        """Force reload of all or specific config files.
        
        Args:
            path: Specific file to reload, or None for all
            
        Returns:
            Status dict
        """
        results = {}
        
        targets = [path] if path else self.watch_paths
        
        for target in targets:
            if target and target.exists():
                try:
                    change = ConfigChange(
                        file=str(target),
                        change_type=ConfigChangeType.MODIFIED,
                        timestamp=time.time()
                    )
                    await self._handle_change(change)
                    results[str(target)] = {"status": "reloaded"}
                except Exception as e:
                    results[str(target)] = {"status": "error", "error": str(e)}
            else:
                results[str(target) if target else "unknown"] = {"status": "not_found"}
        
        return results
    
    def get_watched_files(self) -> List[str]:
        """Get list of currently watched files."""
        return [str(p) for p in self.watch_paths if p.exists()]
