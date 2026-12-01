import httpx

from ucp.adapters.base import PlatformAdapter
from ucp.adapters.mock.client import MockPlatformAdapter
from ucp.adapters.statix import client as statix_client
from ucp.common.config import get_settings
from ucp.common.errors import ErrorCode, UCPError

PLATFORMS = {"mock", "statix"}


def get_adapter(platform_id: str, http: httpx.Client) -> PlatformAdapter:
    if platform_id not in PLATFORMS:
        raise UCPError(ErrorCode.NOT_FOUND, f"unknown platform {platform_id}")
    if platform_id == "statix":
        return statix_client.StatixAdapter(statix_client.HTTP, get_settings().statix_base_url)
    return MockPlatformAdapter(http, get_settings().mock_base_url)
