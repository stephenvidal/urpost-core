from __future__ import annotations

import itertools

from . import OutItem, PostProvider, ProviderError

_ids = itertools.count(1)


class TestProvider(PostProvider):
    """Sends nothing anywhere: records the post so a rehearsal can be checked end to end.
    secrets {"fail": "message"} makes it fail (add "retryable": false to make it final)."""

    __test__ = False  # not a pytest class
    key, label = "test", "Test (records only)"
    carries = frozenset({"text", "image", "video"})
    needs_login = False
    sent: list[OutItem] = []

    def send(self, ch, secrets, item: OutItem):  # noqa: ANN001
        if secrets.get("fail"):
            raise ProviderError(str(secrets["fail"]), retryable=bool(secrets.get("retryable", True)))
        type(self).sent.append(item)
        n = next(_ids)
        return {"external_id": f"test-{n}", "url": f"https://example.invalid/test/{n}"}
