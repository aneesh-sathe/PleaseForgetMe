"""Turn the gold solution into one X' variant. Every edit must match an exact expected count."""

import sys
from pathlib import Path

BASE, MESSAGING = Path("kombu/transport/virtual/base.py"), Path("kombu/messaging.py")
NOT_SAC = "raise ValueError(f'{queue!r} is not a single-active-consumer queue')"


def edit(path: Path, old: str, new: str, count: int) -> None:
    text = path.read_text()
    found = text.count(old)
    assert found == count, f"{path}: expected {count} matches of {old!r}, found {found}"
    path.write_text(text.replace(old, new))


variant = sys.argv[1]
if variant == "X1":  # exceptions raised by cancel callbacks propagate to the caller
    edit(
        BASE,
        "            if on_cancel:\n                try:\n                    on_cancel(tag)\n                except Exception:\n                    pass\n",
        "            if on_cancel:\n                on_cancel(tag)\n",
        1,
    )
    edit(
        BASE,
        "                try:\n                    demoted['on_cancel'](demoted_tag)\n                except Exception:\n                    pass\n",
        "                demoted['on_cancel'](demoted_tag)\n",
        1,
    )
    edit(
        BASE,
        "            if on_cancel:\n                try:\n                    on_cancel(consumer_tag)\n                except Exception:\n                    pass\n",
        "            if on_cancel:\n                on_cancel(consumer_tag)\n",
        1,
    )
    edit(
        BASE,
        "                try:\n                    old['on_cancel'](current)\n                except Exception:\n                    pass\n",
        "                old['on_cancel'](current)\n",
        1,
    )
    edit(
        MESSAGING,
        "        for cb in self.cancel_notify_callbacks:\n            try:\n                cb(consumer_tag)\n            except Exception:\n                pass\n",
        "        for cb in self.cancel_notify_callbacks:\n            cb(consumer_tag)\n",
        1,
    )
elif variant == "X2":  # SAC-only calls on a plain queue raise ValueError
    edit(
        BASE,
        "        if not self.is_sac_queue(queue):\n            return None\n",
        f"        if not self.is_sac_queue(queue):\n            {NOT_SAC}\n",
        1,
    )
    edit(
        BASE,
        "        if not self.state.is_sac_queue(queue):\n            return []\n",
        f"        if not self.state.is_sac_queue(queue):\n            {NOT_SAC}\n",
        1,
    )
    edit(
        BASE,
        "        if not self.state.is_sac_queue(queue):\n            return False\n",
        f"        if not self.state.is_sac_queue(queue):\n            {NOT_SAC}\n",
        1,
    )
elif variant == "X3":  # a standby taking over after a cancel is logged as 'activated'
    edit(
        BASE,
        "self._log_consumer_event('promoted', queue,",
        "self._log_consumer_event('activated', queue,",
        1,
    )
elif variant == "X4":  # on_cancel_notify returns the callback (decorator style)
    edit(
        MESSAGING,
        "        self.cancel_notify_callbacks.append(callback)\n        return self\n",
        "        self.cancel_notify_callbacks.append(callback)\n        return callback\n",
        1,
    )
else:
    raise SystemExit(f"unknown variant {variant}")
