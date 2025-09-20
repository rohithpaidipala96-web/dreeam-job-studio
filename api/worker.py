#!/usr/bin/env python3
"""Background worker to pre-warm feed caches."""
import time
import logging
from apscheduler.schedulers.blocking import BlockingScheduler

import os
import importlib

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def job_tick():
    try:
        m = importlib.import_module('api.main')
        # Try warming a few known companies/boards from hints
        hints = getattr(m, 'COMPANY_SOURCE_HINTS', {})
        for k, v in list(hints.items())[:6]:
            if v.get('source') == 'greenhouse':
                try:
                    m.gh_fetch(v['board'])
                except Exception:
                    logger.exception('warm gh %s failed', v.get('board'))
            else:
                try:
                    m.lever_fetch(v['company'])
                except Exception:
                    logger.exception('warm lever %s failed', v.get('company'))
    except Exception:
        logger.exception('worker tick failed')

def main():
    sched = BlockingScheduler()
    # run every 5 minutes
    sched.add_job(job_tick, 'interval', minutes=5, next_run_time=time.time())
    logger.info('Worker started; warming caches every 5 minutes')
    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info('Worker stopping')

if __name__ == '__main__':
    main()
"""Lightweight scheduler to pre-warm feed caches."""
from apscheduler.schedulers.blocking import BlockingScheduler
import os
import logging
from .main import COMPANY_SOURCE_HINTS, gh_fetch, lever_fetch, logger

scheduler = BlockingScheduler()

@scheduler.scheduled_job('interval', minutes=int(os.environ.get('SYNC_INTERVAL_MIN', '5')))
def sync_all():
    logger.info("Starting scheduled sync of known companies")
    for org, hint in COMPANY_SOURCE_HINTS.items():
        try:
            if hint.get('source') == 'greenhouse':
                gh_fetch(hint['board'])
            else:
                lever_fetch(hint['company'])
        except Exception:
            logger.exception("Failed to sync %s", org)

if __name__ == '__main__':
    logger.info("Starting worker scheduler")
    scheduler.start()
