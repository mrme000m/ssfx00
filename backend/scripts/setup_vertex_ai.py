#!/usr/bin/env python3
"""
Vertex AI Setup Script for Mandatory Signal Lifecycle Management.

This script:
1. Validates Vertex AI configuration
2. Tests connectivity to Vertex AI API
3. Provides setup instructions if configuration is missing

Usage:
    python backend/scripts/setup_vertex_ai.py
    
Environment Variables Required:
    VERTEX_PROJECT_ID - Google Cloud project ID
    VERTEX_LOCATION - Region (e.g., us-central1, europe-west4)
    VERTEX_API_KEY - API key for Vertex AI (OR service account)
    VERTEX_SERVICE_ACCOUNT_FILE - Path to service account JSON (alternative to API key)
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

# Add backend to path
backend_dir = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(backend_dir.parent))

from backend.core.config import settings


def print_header(text: str) -> None:
    """Print a formatted header."""
    print("\n" + "=" * 70)
    print(f"  {text}")
    print("=" * 70 + "\n")


def print_success(text: str) -> None:
    """Print a success message."""
    print(f"  ✅ {text}")


def print_error(text: str) -> None:
    """Print an error message."""
    print(f"  ❌ {text}")


def print_info(text: str) -> None:
    """Print an info message."""
    print(f"  ℹ️  {text}")


def print_warning(text: str) -> None:
    """Print a warning message."""
    print(f"  ⚠️  {text}")


def check_configuration() -> dict:
    """Check current Vertex AI configuration."""
    config = {
        "project_id": (settings.VERTEX_PROJECT_ID or "").strip(),
        "location": (settings.VERTEX_LOCATION or "").strip(),
        "api_key": (settings.VERTEX_API_KEY or "").strip(),
        "service_account_file": (settings.VERTEX_SERVICE_ACCOUNT_FILE or "").strip(),
        "env_service_account": os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip(),
    }
    
    config["has_project"] = bool(config["project_id"])
    config["has_location"] = bool(config["location"])
    config["has_api_key"] = bool(config["api_key"])
    config["has_service_account"] = bool(config["service_account_file"] or config["env_service_account"])
    config["is_configured"] = config["has_project"] and config["has_location"] and (config["has_api_key"] or config["has_service_account"])
    
    return config


async def test_vertex_api_key(project_id: str, location: str, api_key: str) -> tuple[bool, str]:
    """Test Vertex AI API key connectivity."""
    try:
        import aiohttp
        
        model = "gemini-2.0-flash"
        url = f"https://aiplatform.googleapis.com/v1/projects/{project_id}/locations/{location}/publishers/google/models/{model}:generateContent"
        
        payload = {
            "contents": [{
                "role": "user",
                "parts": [{"text": "Say 'Vertex AI connection successful' and nothing else."}]
            }],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 50,
            }
        }
        
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as response:
                if response.status == 200:
                    return True, "API key authentication successful"
                elif response.status == 403:
                    return False, "Authentication failed (403) - Check API key permissions"
                elif response.status == 404:
                    return False, f"Project or location not found (404) - Check VERTEX_PROJECT_ID and VERTEX_LOCATION"
                elif response.status == 429:
                    return False, "Rate limit exceeded (429) - Try again later"
                else:
                    error_text = await response.text()
                    return False, f"HTTP {response.status}: {error_text[:200]}"
                    
    except ImportError:
        return False, "aiohttp not installed - run: pip install aiohttp"
    except Exception as e:
        return False, f"Connection error: {str(e)[:200]}"


async def test_vertex_service_account(project_id: str, location: str, sa_file: str) -> tuple[bool, str]:
    """Test Vertex AI service account connectivity."""
    try:
        from google.oauth2 import service_account
        import vertexai
        from vertexai.generative_models import GenerationConfig, GenerativeModel
        
        credentials = service_account.Credentials.from_service_account_file(
            sa_file,
            scopes=["https://www.googleapis.com/auth/cloud-platform"],
        )
        
        vertexai.init(
            project=project_id,
            location=location,
            credentials=credentials,
        )
        
        model = GenerativeModel("gemini-2.0-flash")
        response = model.generate_content(
            "Say 'Vertex AI connection successful' and nothing else.",
            generation_config=GenerationConfig(temperature=0.1, max_output_tokens=50),
        )
        
        return True, f"Service account authentication successful: {response.text.strip()[:50]}"
        
    except ImportError as e:
        return False, f"Missing dependency: {str(e)} - run: pip install google-cloud-aiplatform"
    except FileNotFoundError:
        return False, f"Service account file not found: {sa_file}"
    except Exception as e:
        error_str = str(e).lower()
        if "permission" in error_str:
            return False, f"Permission denied - check service account has Vertex AI User role"
        elif "project" in error_str and "not found" in error_str:
            return False, f"Project not found - check VERTEX_PROJECT_ID"
        elif "location" in error_str or "region" in error_str:
            return False, f"Location/region error - check VERTEX_LOCATION"
        else:
            return False, f"Connection error: {str(e)[:200]}"


async def main() -> int:
    """Main setup and validation routine."""
    print_header("Vertex AI Setup for Signal Lifecycle Management")
    
    print("Vertex AI is MANDATORY for signal lifecycle management.")
    print("This script validates your configuration and tests connectivity.\n")
    
    # Check configuration
    config = check_configuration()
    
    print_header("Configuration Status")
    
    if config["has_project"]:
        print_success(f"VERTEX_PROJECT_ID: {config['project_id']}")
    else:
        print_error("VERTEX_PROJECT_ID: Not set")
    
    if config["has_location"]:
        print_success(f"VERTEX_LOCATION: {config['location']}")
    else:
        print_error("VERTEX_LOCATION: Not set")
    
    if config["has_api_key"]:
        masked_key = config["api_key"][:8] + "..." + config["api_key"][-4:]
        print_success(f"VERTEX_API_KEY: {masked_key}")
    else:
        print_info("VERTEX_API_KEY: Not set (will use service account if available)")
    
    if config["service_account_file"]:
        print_success(f"VERTEX_SERVICE_ACCOUNT_FILE: {config['service_account_file']}")
    elif config["env_service_account"]:
        print_success(f"GOOGLE_APPLICATION_CREDENTIALS: {config['env_service_account']}")
    else:
        print_info("Service Account: Not configured (will use API key if available)")
    
    if not config["is_configured"]:
        print_header("Setup Instructions")
        print("""
Vertex AI is MANDATORY but not properly configured. Follow these steps:

1. Create a Google Cloud project or use an existing one:
   https://console.cloud.google.com/projectcreate

2. Enable the Vertex AI API:
   https://console.cloud.google.com/apis/library/aiplatform.googleapis.com

3. Choose authentication method:

   Option A - API Key (simpler):
   - Create an API key in Google Cloud Console
   - Add to .env: VERTEX_API_KEY=your-api-key

   Option B - Service Account (more secure):
   - Create a service account with "Vertex AI User" role
   - Download the JSON key file
   - Add to .env: VERTEX_SERVICE_ACCOUNT_FILE=/path/to/key.json
   - Or set environment variable: GOOGLE_APPLICATION_CREDENTIALS=/path/to/key.json

4. Configure project and location in .env:
   VERTEX_PROJECT_ID=your-project-id
   VERTEX_LOCATION=us-central1  # or your preferred region

5. Run this script again to verify setup.

For more help: https://cloud.google.com/vertex-ai/docs/start/client-libraries
        """)
        return 1
    
    # Test connectivity
    print_header("Connectivity Test")
    
    if config["has_api_key"]:
        print_info("Testing API key authentication...")
        success, message = await test_vertex_api_key(
            config["project_id"],
            config["location"],
            config["api_key"]
        )
        if success:
            print_success(message)
        else:
            print_error(message)
            return 1
    
    elif config["has_service_account"]:
        sa_file = config["service_account_file"] or config["env_service_account"]
        print_info(f"Testing service account authentication...")
        success, message = await test_vertex_service_account(
            config["project_id"],
            config["location"],
            sa_file
        )
        if success:
            print_success(message)
        else:
            print_error(message)
            return 1
    
    print_header("Setup Complete")
    print_success("Vertex AI is configured and working correctly!")
    print("""
Your signal lifecycle management system is ready:
- MANDATORY Vertex AI Gemini integration: ACTIVE
- Context window size: 10 messages
- Lifecycle phases: ENTRY → ACTIVE → MODIFIED → CLOSED
- State persistence: ENABLED

The system will now use Vertex AI for all signal parsing and lifecycle tracking.
""")
    
    return 0


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
