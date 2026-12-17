"""A small MQTT broker in pure Python, so the demo needs nothing but pip.

Any MQTT broker works here. If Mosquitto is already running on the same ports,
run_demo.py uses that instead and no other line of code changes.
"""
import asyncio
import logging

from amqtt.broker import Broker

import config

CONFIG = {
    "listeners": {
        "default": {"type": "tcp", "bind": f"{config.HOST}:{config.PORT}"},
        "browser": {"type": "ws", "bind": f"{config.HOST}:{config.WS_PORT}"},
    },
    # Fine on localhost. A real broker needs TLS, logins and per-topic permissions.
    "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}},
}


class DemoBroker(Broker):
    """aMQTT 0.12.2 also sends retained messages to clients that did not subscribe to them.

    We found this while building the demo: Mosquitto does not do it, and the MQTT
    standard does not allow it. This method skips those extra messages.
    """

    async def _publish_retained_messages_for_subscription(self, subscription, session):
        subscribers = self._subscriptions.get(subscription[0], [])
        if any(subscriber is session for subscriber, _ in subscribers):
            await super()._publish_retained_messages_for_subscription(subscription, session)


async def main():
    await DemoBroker(CONFIG).start()
    await asyncio.Event().wait()         # run until stopped


if __name__ == "__main__":
    logging.basicConfig(level=logging.CRITICAL)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
