"""Keep LiteLLM offline in tests. Must run before anything imports it."""

import os

# In its default mode, importing LiteLLM loads the developer's .env into os.environ.
os.environ["LITELLM_MODE"] = "PRODUCTION"
# Otherwise it downloads its model price list and header list from GitHub.
os.environ["LITELLM_OFFLINE_MODE"] = "true"
