import os

import httpx
from dotenv import load_dotenv
from supabase import ClientOptions, create_client

load_dotenv()

_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
_HTTP_LIMITS = httpx.Limits(
    max_connections=20,
    max_keepalive_connections=10,
    keepalive_expiry=30.0,
)
_HTTPX_CLIENT = httpx.Client(http2=False, timeout=_TIMEOUT, limits=_HTTP_LIMITS)
_OPTIONS = ClientOptions(
    httpx_client=_HTTPX_CLIENT,
    postgrest_client_timeout=_TIMEOUT,
)

supabase = create_client(
    os.environ["SUPABASE_URL"],
    os.environ["SUPABASE_SERVICE_KEY"],
    options=_OPTIONS,
)

_LONG = httpx.Timeout(120.0, connect=5.0)
supabase_long = create_client(
    os.environ["SUPABASE_URL"],
    os.environ["SUPABASE_SERVICE_KEY"],
    options=ClientOptions(
        httpx_client=httpx.Client(http2=False, timeout=_LONG, limits=_HTTP_LIMITS),
        postgrest_client_timeout=_LONG,
    ),
)
