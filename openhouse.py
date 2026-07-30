#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""OpenHouse - search for flats by crawling property portals, and receive telegram
   messages about them. This is the main command-line executable, for running on the
   console. To run as a webservice, look at main.py"""

import time
from datetime import time as dtime

from openhouse.argument_parser import parse
from openhouse.logging import logger, configure_logging
from openhouse.idmaintainer import IdMaintainer
from openhouse.hunter import Hunter
from openhouse.config import Config
from openhouse.heartbeat import Heartbeat
from openhouse.time_utils import get_random_time_jitter, wait_during_period

__author__ = "Jan Harrie"
__version__ = "1.2.0"
__maintainer__ = "Nody"
__email__ = "harrymcfly@protonmail.com"
__status__ = "Production"


def launch_flat_hunt(config, heartbeat: Heartbeat):
    """Starts the crawler / notification loop"""
    id_watch = IdMaintainer(f'{config.database_location()}/processed_ids.db')

    time_from = dtime.fromisoformat(config.loop_pause_from())
    time_till = dtime.fromisoformat(config.loop_pause_till())

    wait_during_period(time_from, time_till)

    hunter = Hunter(config, id_watch)
    try:
        hunter.hunt_flats()
    except Exception:
        import traceback
        logger.error("Initial crawl failed (will continue to loop):\n%s",
                    traceback.format_exc())
    counter = 0

    while config.loop_is_active():
        wait_during_period(time_from, time_till)

        counter += 1
        counter = heartbeat.send_heartbeat(counter)
        if config.random_jitter_enabled():
            sleep_period = get_random_time_jitter(config.loop_period_seconds())
        else:
            sleep_period = config.loop_period_seconds()
        time.sleep(sleep_period)
        try:
            hunter.hunt_flats()
        except Exception:
            import traceback
            logger.error("Crawl cycle failed (will retry next cycle):\n%s",
                        traceback.format_exc())



def main():
    """Processes command-line arguments, loads the config, launches the OpenHouse"""
    # load config
    args = parse()
    config_handle = args.config
    if config_handle is not None:
        config = Config(config_handle.name)
    else:
        config = Config()

    # setup logging
    configure_logging(config)

    # initialize search plugins for config
    config.init_searchers()

    # check config
    notifiers = config.notifiers()
    if 'mattermost' in notifiers \
            and not config.mattermost_webhook_url():
        logger.error("No Mattermost webhook configured. Starting like this would be pointless...")
        return
    if 'telegram' in notifiers:
        if not config.telegram_bot_token():
            logger.error(
                "No Telegram bot token configured. Starting like this would be pointless..."
            )
            return
        if len(config.telegram_receiver_ids()) == 0:
            logger.warning("No Telegram receivers configured - nobody will get notifications.")
    if 'apprise' in notifiers \
            and not config.get('apprise', {}):
        logger.error("No apprise url configured. Starting like this would be pointless...")
        return
    if 'slack' in notifiers \
            and not config.slack_webhook_url():
        logger.error("No Slack webhook url configured. Starting like this would be pointless...")
        return

    if len(config.target_urls()) == 0:
        logger.error("No URLs configured. Starting like this would be pointless...")
        return

    # get heartbeat instructions
    heartbeat_interval = args.heartbeat
    heartbeat = Heartbeat(config, heartbeat_interval)

    # start hunting for flats
    launch_flat_hunt(config, heartbeat)


if __name__ == "__main__":
    main()
