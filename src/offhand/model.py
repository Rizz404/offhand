"""Client for the LM Studio server on the same machine."""

import http.client
import json
import re
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from offhand.config import ConfigError


class Unavailable(Exception):
    """The server or model is not ready. Wait; this is not the item's fault."""


class ItemError(Exception):
    """This request failed and counts as an attempt. split: a smaller request may work."""

    def __init__(self, message, retry=True, split=False):
        super().__init__(message)
        self.retry, self.split = retry, split


class Client:
    def __init__(self, config):
        if urlsplit(config["url"]).hostname not in ("127.0.0.1", "localhost", "::1"):
            raise ConfigError("url must point to localhost: model requests stay on this machine")
        if not config["model"]:
            raise ConfigError("no model is configured; run: offhand init --model <id>")
        self.config = config
        # No proxy: the token must not leave this machine.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _call(self, path, payload=None, timeout=30):
        request = urllib.request.Request(self.config["url"].rstrip("/") + path)
        if self.config["token"]:
            request.add_header("Authorization", "Bearer " + self.config["token"])
        if payload is not None:
            request.add_header("Content-Type", "application/json")
            request.data = json.dumps(payload).encode()
        try:
            with self.opener.open(request, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise ConfigError("LM Studio rejected the API token") from None
            detail = error.read(300).decode("utf-8", "replace")
            if self.config["token"]:
                detail = detail.replace(self.config["token"], "***")
            retry = error.code >= 500 or error.code == 429
            # The exact wording of an overflow error is not verified on real hardware.
            too_long = re.search(r"context|too (long|large)|n_ctx", detail, re.IGNORECASE)
            raise ItemError(f"HTTP {error.code}: {detail}", retry, bool(too_long)) from None
        except TimeoutError:
            raise ItemError(f"no reply within {timeout} seconds") from None
        except (OSError, http.client.HTTPException) as error:
            raise Unavailable(f"cannot reach LM Studio ({type(error).__name__})") from None
        except ValueError:
            raise ItemError("the server sent invalid JSON") from None

    def ready(self):
        """Return the loaded context length. Never triggers loading a model."""
        try:
            models = self._call("/api/v1/models")["models"]
        except (ItemError, KeyError, TypeError) as error:
            raise Unavailable(f"cannot list models ({error})") from None
        wanted = self.config["model"]
        known = False
        for model in models:
            for instance in model.get("loaded_instances") or []:
                if wanted in (instance.get("id"), model.get("key")):
                    return instance["config"]["context_length"]
            known = known or wanted == model.get("key")
        if known:
            raise Unavailable("the model is not loaded in LM Studio")
        raise Unavailable(f"LM Studio has no model with the ID {wanted!r}")

    def complete(self, messages, thinking, max_tokens, schema=None):
        payload = {
            "model": self.config["model"],
            "messages": messages,
            "temperature": self.config["temperature"],
            "max_tokens": max_tokens,
            "reasoning_effort": "medium" if thinking else "none",
            "stream": False,
        }
        if schema:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "reply", "strict": True, "schema": schema},
            }
        reply = self._call("/v1/chat/completions", payload, self.config["timeout"])
        try:
            choice = reply["choices"][0]
            message = choice["message"]
            finish = choice["finish_reason"]
        except (KeyError, IndexError, TypeError):
            raise ItemError("unexpected reply from the server") from None
        details = (reply.get("usage") or {}).get("completion_tokens_details") or {}
        if not thinking and (details.get("reasoning_tokens") or message.get("reasoning_content")):
            raise ConfigError("the model still reasons with reasoning turned off; check LM Studio")
        if finish == "length":
            raise ItemError("the reply was cut off at the output limit", split=True)
        if finish != "stop":
            raise ItemError(f"the reply ended unexpectedly ({finish})")
        content = message.get("content") or ""
        if not content.strip():
            raise ItemError("the reply was empty")
        return content
