"""
LLM Manager - Singleton pattern to reuse ChatBedrock instances and reduce memory usage.

MEMORY OPTIMIZATION: This module prevents creating multiple instances of the same LLM model
which was happening across different services, causing significant memory overhead.
Each ChatBedrock instance loads model weights and tokenizers, so reusing instances
can save hundreds of MB per duplicate instance.
"""

import logging
from typing import Dict, Optional
from langchain_aws import ChatBedrock

logger = logging.getLogger(__name__)

class LLMManager:
    """Singleton manager for ChatBedrock instances to reduce memory usage."""
    
    _instance: Optional['LLMManager'] = None
    _llm_cache: Dict[str, ChatBedrock] = {}
    
    def __new__(cls) -> 'LLMManager':
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._llm_cache = {}
        return cls._instance
    
    def get_llm(
        self, 
        model_name: str, 
        temperature: float = 0, 
        max_tokens: int = 10000,
        region_name: str = "us-east-2"
    ) -> ChatBedrock:
        """
        Get or create a ChatBedrock instance with the specified parameters.
        
        MEMORY OPTIMIZATION: Returns cached instance if exists with same parameters,
        preventing duplicate model loading.
        """
        # Create a cache key based on model and parameters
        cache_key = f"{model_name}_{temperature}_{max_tokens}_{region_name}"
        
        if cache_key not in self._llm_cache:
            logger.info(f"Creating new LLM instance: {model_name}")
            self._llm_cache[cache_key] = ChatBedrock(
                provider="anthropic",
                model=model_name,
                temperature=temperature,
                max_tokens=max_tokens,
                region_name=region_name,
            )
        else:
            logger.info(f"Reusing cached LLM instance: {model_name}")
            
        return self._llm_cache[cache_key]
    
    def get_haiku_model(self, temperature: float = 0, max_tokens: int = 10000) -> ChatBedrock:
        """Get Claude 3.5 Haiku model instance."""
        return self.get_llm(
            "arn:aws:bedrock:us-east-2:528757829695:inference-profile/us.anthropic.claude-3-5-haiku-20241022-v1:0",
            temperature,
            max_tokens
        )
    
    def get_sonnet_model(self, temperature: float = 0, max_tokens: int = 10000) -> ChatBedrock:
        """Get Claude 3.7 Sonnet model instance."""
        return self.get_llm(
            "arn:aws:bedrock:us-east-2:528757829695:inference-profile/us.anthropic.claude-3-7-sonnet-20250219-v1:0",
            temperature,
            max_tokens
        )
    
    def clear_cache(self) -> None:
        """Clear all cached LLM instances to free memory."""
        logger.info("Clearing LLM cache")
        self._llm_cache.clear()
    
    def get_cache_info(self) -> Dict[str, int]:
        """Get information about cached instances."""
        return {
            "cached_instances": len(self._llm_cache),
            "cache_keys": list(self._llm_cache.keys())
        }

# Global singleton instance
llm_manager = LLMManager()
