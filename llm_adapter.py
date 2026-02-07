import json
import logging
import requests
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional

# Configure logging
logger = logging.getLogger(__name__)

class LLMAdapter(ABC):
    """
    Abstract base class for LLM interactions.
    Enforces the contract: text prompt -> structured JSON intent.
    NO business logic. NO file paths.
    """

    @abstractmethod
    def generate_intent(self, user_prompt: str, schema: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Translate a natural language prompt into a structured intent based on the provided schema.

        Args:
            user_prompt (str): The raw user request (e.g., "I want 90s hip hop").
            schema (Dict[str, Any]): The JSON schema the output must adhere to.

        Returns:
            Optional[Dict[str, Any]]: The parsed JSON intent, or None if generation failed.
        """
        pass

class OllamaAdapter(LLMAdapter):
    """
    Concrete implementation for a local Ollama server.
    """

    def __init__(self, model: str = "llama3", base_url: str = "http://localhost:11434"):
        """
        Initialize the Ollama adapter.

        Args:
            model (str): Name of the Ollama model to use.
            base_url (str): URL of the Ollama API.
        """
        self.model = model
        self.base_url = base_url.rstrip('/')
        self.api_endpoint = f"{self.base_url}/api/generate"

    def generate_intent(self, user_prompt: str, schema: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Generates structured intent using Ollama.
        """
        logger.info(f"Sending prompt to Ollama ({self.model})...")

        # Construct a strict system prompt to enforce JSON
        system_prompt = (
            "You are a music playlist intent extractor. "
            "Your ONLY output must be a valid JSON object matching the provided schema. "
            "Do not output markdown, explanations, or chat. "
            "If a field cannot be inferred, omit it or use defaults from the schema. "
            "NEVER invent file paths or filenames."
        )

        full_prompt = (
            f"Schema: {json.dumps(schema)}\n\n"
            f"User Prompt: {user_prompt}\n\n"
            "Output JSON:"
        )

        payload = {
            "model": self.model,
            "prompt": full_prompt,
            "system": system_prompt,
            "stream": False,
            "format": "json",  # Ollama supports 'json' mode
            "options": {
                "temperature": 0.2  # Low temperature for deterministic structure
            }
        }

        try:
            response = requests.post(self.api_endpoint, json=payload, timeout=30)
            response.raise_for_status()
            
            result = response.json()
            response_text = result.get("response", "")
            
            if not response_text:
                logger.error("Empty response from Ollama.")
                return None

            # Attempt to parse JSON
            intent = json.loads(response_text)
            
            # Basic validation: check if it's a dict
            if not isinstance(intent, dict):
                logger.error(f"Ollama returned non-object JSON: {type(intent)}")
                return None
                
            logger.info("Successfully generated intent.")
            return intent

        except requests.exceptions.RequestException as e:
            logger.error(f"Ollama API request failed: {e}")
            return None
        except json.JSONDecodeError as e:
            logger.error(f"Failed to decode JSON from Ollama: {e}. Raw: {response_text[:100]}...")
            return None

if __name__ == "__main__":
    # Local test
    logging.basicConfig(level=logging.INFO)
    
    # Mock schema for testing
    test_schema = {
        "type": "object",
        "properties": {
            "mood": {"type": "string"},
            "genres": {"type": "array", "items": {"type": "string"}}
        }
    }
    
    adapter = OllamaAdapter(model="llama3")  # Ensure you have a model loaded
    print("Testing adapter (dry run logic only if server offline)...")
    # Note: This will fail if Ollama isn't running, which is expected in this offline env. 
    # In a real run, we'd mock requests.post.
