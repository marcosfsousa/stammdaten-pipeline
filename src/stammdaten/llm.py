"""The Groq adapter (D14, D28): the only module on the LLM side of the package.
One hosted model behind a thin interface; no deterministic module imports it
(rule 2)."""

import urllib.request
