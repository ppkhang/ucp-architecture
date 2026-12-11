import httpx

from ucp.adapters.base import PlatformAdapter
from ucp.adapters.mock.client import MockPlatformAdapter
from ucp.adapters.medusa import client as medusa_client
from ucp.adapters.statix import client as statix_client
from ucp.common.config import get_settings
from ucp.common.errors import ErrorCode, UCPError

PLATFORMS = {"mock", "statix", "medusa"}


def get_adapter(platform_id: str, http: httpx.Client) -> PlatformAdapter:
    if platform_id not in PLATFORMS:
        raise UCPError(ErrorCode.NOT_FOUND, f"unknown platform {platform_id}")
    if platform_id == "statix":
        return statix_client.StatixAdapter(statix_client.HTTP, get_settings().statix_base_url)
    if platform_id == "medusa":
        s = get_settings()
        if not s.medusa_publishable_key:
            raise UCPError(ErrorCode.PLATFORM_UNAVAILABLE, "medusa is not set up on this UCP")
        return medusa_client.MedusaAdapter(medusa_client.HTTP, s.medusa_base_url, s.medusa_publishable_key)
    return MockPlatformAdapter(http, get_settings().mock_base_url)
