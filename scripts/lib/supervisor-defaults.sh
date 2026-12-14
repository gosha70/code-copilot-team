#!/usr/bin/env bash
# Code-owned authority for automatic supervisor reconstruction.
#
# A run ledger records what happened, but it is not an operator-owned
# grant source. `routing tick --wake` may therefore reconstruct only
# these defaults. Runs started with non-default authority are resumed by
# an operator until a separate operator-owned wake policy exists.

CCT_SUPERVISOR_DEFAULT_MAX_ATTEMPTS=20
CCT_SUPERVISOR_DEFAULT_MAX_COOLDOWNS=12
CCT_SUPERVISOR_DEFAULT_COOLDOWN_SEC=300
CCT_SUPERVISOR_DEFAULT_MAX_WALL_SEC=86400
CCT_SUPERVISOR_DEFAULT_ON_INCOMPLETE=park

# What usage-limit evidence looks like (grep -iE). One definition for
# the supervisor, which reads it in a harness's output, and for
# auto-build-loop.sh, which reads it in a session's result (#586).
CCT_SUPERVISOR_DEFAULT_USAGE_PATTERN='usage limit|rate limit|rate-limit|quota|too many requests|429|overloaded|capacity|try again later|resets? at'
