"""
Memory Monitor - Track and log memory usage for optimization.

MEMORY OPTIMIZATION: This module provides utilities to monitor memory usage
across the application and trigger cleanup when necessary.
"""

import logging
import os
import psutil
import asyncio
from typing import Dict, Optional
from datetime import datetime

logger = logging.getLogger(__name__)

class MemoryMonitor:
    """Monitor memory usage and trigger cleanup when needed."""
    
    def __init__(self, warning_threshold_mb: int = 1500, critical_threshold_mb: int = 1800):
        """
        Initialize memory monitor.
        
        Args:
            warning_threshold_mb: Memory usage in MB to trigger warning
            critical_threshold_mb: Memory usage in MB to trigger cleanup
        """
        self.warning_threshold = warning_threshold_mb * 1024 * 1024  # Convert to bytes
        self.critical_threshold = critical_threshold_mb * 1024 * 1024  # Convert to bytes
        self.process = psutil.Process(os.getpid())
        self.last_cleanup = datetime.now()
        
    def get_memory_usage(self) -> Dict[str, float]:
        """Get current memory usage statistics."""
        memory_info = self.process.memory_info()
        memory_percent = self.process.memory_percent()
        
        return {
            "rss_mb": memory_info.rss / 1024 / 1024,  # Resident Set Size
            "vms_mb": memory_info.vms / 1024 / 1024,  # Virtual Memory Size
            "percent": memory_percent,
            "available_mb": psutil.virtual_memory().available / 1024 / 1024,
            "total_mb": psutil.virtual_memory().total / 1024 / 1024
        }
    
    def check_memory_status(self) -> str:
        """Check current memory status and return warning level."""
        memory_info = self.process.memory_info()
        current_usage = memory_info.rss
        
        if current_usage > self.critical_threshold:
            return "CRITICAL"
        elif current_usage > self.warning_threshold:
            return "WARNING"
        else:
            return "OK"
    
    def log_memory_usage(self, context: str = ""):
        """Log current memory usage with context."""
        stats = self.get_memory_usage()
        status = self.check_memory_status()
        
        log_message = (
            f"Memory Usage [{context}]: "
            f"RSS={stats['rss_mb']:.1f}MB, "
            f"VMS={stats['vms_mb']:.1f}MB, "
            f"Usage={stats['percent']:.1f}%, "
            f"Available={stats['available_mb']:.1f}MB, "
            f"Status={status}"
        )
        
        if status == "CRITICAL":
            logger.error(log_message)
        elif status == "WARNING":
            logger.warning(log_message)
        else:
            logger.info(log_message)
    
    async def cleanup_if_needed(self, cleanup_callback=None) -> bool:
        """
        Check if cleanup is needed and execute if necessary.
        
        Args:
            cleanup_callback: Optional async function to call for cleanup
            
        Returns:
            True if cleanup was performed, False otherwise
        """
        status = self.check_memory_status()
        
        if status == "CRITICAL":
            logger.warning("Memory usage critical - triggering cleanup")
            
            if cleanup_callback:
                try:
                    await cleanup_callback()
                    logger.info("Cleanup callback executed successfully")
                except Exception as e:
                    logger.error(f"Error during cleanup callback: {e}")
            
            # Force garbage collection
            import gc
            gc.collect()
            
            self.last_cleanup = datetime.now()
            self.log_memory_usage("After cleanup")
            return True
        
        return False
    
    def get_memory_summary(self) -> Dict:
        """Get comprehensive memory summary for debugging."""
        stats = self.get_memory_usage()
        status = self.check_memory_status()
        
        return {
            "timestamp": datetime.now().isoformat(),
            "pid": os.getpid(),
            "memory_stats": stats,
            "status": status,
            "thresholds": {
                "warning_mb": self.warning_threshold / 1024 / 1024,
                "critical_mb": self.critical_threshold / 1024 / 1024
            },
            "last_cleanup": self.last_cleanup.isoformat()
        }

# Global memory monitor instance
memory_monitor = MemoryMonitor()

def log_memory(context: str = ""):
    """Convenience function to log memory usage."""
    memory_monitor.log_memory_usage(context)

async def check_and_cleanup(cleanup_callback=None) -> bool:
    """Convenience function to check and cleanup if needed."""
    return await memory_monitor.cleanup_if_needed(cleanup_callback)
